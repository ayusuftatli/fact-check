"""Pydantic schemas.

Two families:
- LLM-facing models are sent to the Claude API as structured-output schemas,
  so they must stay within structured-output limits (no recursion, no
  numeric/length constraints).
- API-facing models are the wire format between server and browser.
"""

from enum import Enum

from pydantic import BaseModel, Field

# ---------- LLM-facing: Stage A (extraction) ----------


class ClaimType(str, Enum):
    factual = "factual"  # checkable against external sources
    opinion = "opinion"  # value judgment / preference
    vague = "vague"  # too imprecise to verify ("many people say...")


class ExtractedClaim(BaseModel):
    id: int  # 1-based, assigned by the model in order of appearance
    source_text: str  # verbatim span copied from the input
    claim_type: ClaimType
    atomic_claim: str  # self-contained restatement; "" for opinion/vague
    check_rationale: str  # one sentence: why checkable / why not


class ClaimExtraction(BaseModel):
    claims: list[ExtractedClaim]


# ---------- LLM-facing: Stage B (verification) ----------


class Verdict(str, Enum):
    supported = "supported"  # reliable sources agree with the claim
    contradicted = "contradicted"  # reliable sources disagree with the claim
    disputed = "disputed"  # credible sources genuinely conflict with each other
    unclear = "unclear"  # insufficient/low-quality evidence found
    not_checkable = "not_checkable"  # unverifiable (future, private, subjective)


class Confidence(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


class EvidenceStance(str, Enum):
    supports = "supports"
    contradicts = "contradicts"
    context = "context"


class EvidenceItem(BaseModel):
    url: str
    source_title: str
    quote: str  # short verbatim-or-close quote from the source
    stance: EvidenceStance


class VerificationResult(BaseModel):
    verdict: Verdict
    confidence: Confidence
    reasoning: str  # 2-4 sentences: how the evidence leads to the verdict
    evidence: list[EvidenceItem]  # may be empty for unclear/not_checkable
    suggested_correction: str  # corrected wording if contradicted, else ""


# ---------- API-facing (server <-> browser) ----------


class MatchQuality(str, Enum):
    exact = "exact"
    normalized = "normalized"
    fuzzy = "fuzzy"


class Span(BaseModel):
    start: int  # char offset into the original text
    end: int
    match_quality: MatchQuality


class ClaimStatus(str, Enum):
    skipped = "skipped"  # opinion/vague, or over the per-run verification cap
    pending = "pending"
    done = "done"
    error = "error"


class ClaimOut(BaseModel):
    claim_id: int
    source_text: str
    span: Span | None  # None if anchoring failed entirely
    claim_type: ClaimType
    atomic_claim: str
    check_rationale: str
    status: ClaimStatus


class VerdictOut(BaseModel):
    claim_id: int
    result: VerificationResult | None
    error: str | None = None  # e.g. "refused", "api_error: ..."
    cached: bool = False


class AnalyzeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=50_000)


class AnalyzeResponse(BaseModel):
    job_id: str


class JobSnapshot(BaseModel):
    job_id: str
    state: str  # "extracting" | "verifying" | "done" | "error"
    text: str
    claims: list[ClaimOut]
    verdicts: list[VerdictOut]
    verify_total: int
    verify_done: int
    error: str | None = None
