"""Stage B: verify one atomic claim, grounded by OpenRouter's web search plugin.

One call per claim. OpenRouter runs the web search server-side, injects the
results into the model's context, and returns a normal completion plus
`url_citation` annotations. We parse the model's JSON verdict and, if it
returned no evidence items, backfill from the citation annotations.
"""

from openai import AsyncOpenAI

from app.config import get_model
from app.models import (
    ClaimOut,
    EvidenceItem,
    EvidenceStance,
    VerdictOut,
    VerificationResult,
)
from app.parsing import extract_json
from app.prompts import VERIFICATION_SYSTEM
import datetime

WEB_SEARCH_MAX_RESULTS = 5

# OpenRouter web search plugin — grounds the model with live results and
# surfaces sources as url_citation annotations on the response message.
WEB_PLUGIN = {"plugins": [{"id": "web", "max_results": WEB_SEARCH_MAX_RESULTS}]}


def _build_user_message(claim: ClaimOut) -> str:
    today = datetime.date.today().isoformat()
    return (
        f"Today's date: {today}\n\n"
        f'Claim to verify: "{claim.atomic_claim}"\n'
        f'Original sentence it came from: "{claim.source_text}"'
    )


def _annotations_to_evidence(message) -> list[EvidenceItem]:
    """Backfill evidence from url_citation annotations if the model returned none."""
    items: list[EvidenceItem] = []
    for ann in getattr(message, "annotations", None) or []:
        cite = getattr(ann, "url_citation", None)
        if getattr(ann, "type", None) != "url_citation" or cite is None:
            continue
        items.append(
            EvidenceItem(
                url=getattr(cite, "url", "") or "",
                source_title=getattr(cite, "title", "") or getattr(cite, "url", "") or "source",
                quote=(getattr(cite, "content", "") or "")[:400],
                stance=EvidenceStance.context,
            )
        )
    return items[:WEB_SEARCH_MAX_RESULTS]


async def verify_claim(client: AsyncOpenAI, claim: ClaimOut) -> VerdictOut:
    try:
        resp = await client.chat.completions.create(
            model=get_model(),
            max_tokens=4000,
            messages=[
                {"role": "system", "content": VERIFICATION_SYSTEM},
                {"role": "user", "content": _build_user_message(claim)},
            ],
            extra_body=WEB_PLUGIN,
        )
        choice = resp.choices[0]
        if choice.finish_reason == "content_filter":
            return VerdictOut(claim_id=claim.claim_id, result=None, error="refused")

        content = choice.message.content or ""
        if not content.strip():
            return VerdictOut(
                claim_id=claim.claim_id,
                result=None,
                error=f"empty response (finish_reason={choice.finish_reason})",
            )

        result = VerificationResult.model_validate(extract_json(content))
        if not result.evidence:
            result.evidence = _annotations_to_evidence(choice.message)
        return VerdictOut(claim_id=claim.claim_id, result=result)
    except Exception as exc:  # isolate failures per claim; the pipeline keeps going
        return VerdictOut(claim_id=claim.claim_id, result=None, error=f"api_error: {exc}")


async def _main() -> None:
    """Manual smoke test: python -m app.verification"""
    from app.config import make_client
    from app.models import ClaimStatus, ClaimType

    claim = ClaimOut(
        claim_id=1,
        source_text="The Eiffel Tower, completed in 1899, remains Paris's most visited monument.",
        span=None,
        claim_type=ClaimType.factual,
        atomic_claim="The Eiffel Tower was completed in 1899.",
        check_rationale="Specific completion date, publicly verifiable.",
        status=ClaimStatus.pending,
    )
    client = make_client()
    verdict = await verify_claim(client, claim)
    print(verdict.model_dump_json(indent=2))


if __name__ == "__main__":
    import asyncio

    asyncio.run(_main())
