"""Stage A: one call that extracts and classifies claims (via OpenRouter)."""

import sys

from openai import AsyncOpenAI

from app.config import get_model
from app.models import ClaimExtraction
from app.parsing import extract_json
from app.prompts import EXTRACTION_SYSTEM


class ExtractionRefused(Exception):
    pass


async def extract_claims(client: AsyncOpenAI, text: str) -> ClaimExtraction:
    resp = await client.chat.completions.create(
        model=get_model(),
        max_tokens=8000,
        messages=[
            {"role": "system", "content": EXTRACTION_SYSTEM},
            {"role": "user", "content": text},
        ],
    )
    choice = resp.choices[0]
    if choice.finish_reason == "content_filter":
        raise ExtractionRefused("claim extraction was blocked by a content filter")
    content = choice.message.content or ""
    if not content.strip():
        raise ValueError(f"extraction returned empty output (finish_reason={choice.finish_reason})")
    return ClaimExtraction.model_validate(extract_json(content))


async def _main() -> None:
    """Manual smoke test: python -m app.extraction [file]"""
    from app.anchoring import anchor
    from app.config import make_client

    path = sys.argv[1] if len(sys.argv) > 1 else "tests/sample_texts/known_errors.txt"
    text = open(path).read()
    client = make_client()
    extraction = await extract_claims(client, text)

    used: list[tuple[int, int]] = []
    exact = 0
    for claim in extraction.claims:
        span = anchor(claim.source_text, text, used)
        quality = span.match_quality.value if span else "UNANCHORED"
        if span:
            used.append((span.start, span.end))
            if quality == "exact":
                exact += 1
        print(f"[{claim.id}] {claim.claim_type.value:8s} {quality:11s} {claim.source_text!r}")
        if claim.atomic_claim:
            print(f"     -> {claim.atomic_claim}")
    print(f"\n{exact}/{len(extraction.claims)} anchored exact")


if __name__ == "__main__":
    import asyncio

    asyncio.run(_main())
