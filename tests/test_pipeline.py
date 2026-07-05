"""Pipeline + SSE plumbing test with mocked Claude calls (no API key needed)."""

import asyncio

import pytest

from app import pipeline
from app.models import (
    ClaimExtraction,
    Confidence,
    ExtractedClaim,
    VerdictOut,
    VerificationResult,
    Verdict,
)

DOC = (
    "The Eiffel Tower was completed in 1899. "
    "Honestly, I think modern skyscrapers are soulless."
)

FAKE_EXTRACTION = ClaimExtraction(
    claims=[
        ExtractedClaim(
            id=1,
            source_text="The Eiffel Tower was completed in 1899.",
            claim_type="factual",
            atomic_claim="The Eiffel Tower was completed in 1899.",
            check_rationale="Specific verifiable date.",
        ),
        ExtractedClaim(
            id=2,
            source_text="I think modern skyscrapers are soulless.",
            claim_type="opinion",
            atomic_claim="",
            check_rationale="Aesthetic judgment.",
        ),
    ]
)

FAKE_RESULT = VerificationResult(
    verdict=Verdict.contradicted,
    confidence=Confidence.high,
    reasoning="Multiple sources state 1889.",
    evidence=[],
    suggested_correction="The Eiffel Tower was completed in 1889.",
)


@pytest.fixture
def mocked_pipeline(monkeypatch, tmp_path):
    async def fake_extract(client, text):
        return FAKE_EXTRACTION

    async def fake_verify(client, claim):
        return VerdictOut(claim_id=claim.claim_id, result=FAKE_RESULT)

    monkeypatch.setattr(pipeline, "extract_claims", fake_extract)
    monkeypatch.setattr(pipeline, "verify_claim", fake_verify)
    monkeypatch.setattr(pipeline.cache, "CACHE_DIR", tmp_path / "verdicts")
    pipeline.JOBS.clear()


def test_pipeline_events_and_state(mocked_pipeline):
    async def run():
        job = pipeline.create_job(DOC)
        await pipeline.run_pipeline(job, client=None)
        return job

    job = asyncio.run(run())

    names = [name for name, _ in job.replay]
    assert names == ["claims", "verdict", "progress", "done"]

    claims_payload = job.replay[0][1]
    assert claims_payload["verify_count"] == 1
    assert len(claims_payload["claims"]) == 2
    factual, opinion = claims_payload["claims"]
    assert factual["span"]["match_quality"] == "exact"
    assert opinion["status"] == "skipped"

    verdict_payload = job.replay[1][1]
    assert verdict_payload["result"]["verdict"] == "contradicted"
    assert job.state == "done"


def test_second_run_hits_cache(mocked_pipeline):
    async def run():
        first = pipeline.create_job(DOC)
        await pipeline.run_pipeline(first, client=None)
        second = pipeline.create_job(DOC)
        await pipeline.run_pipeline(second, client=None)
        return second

    second = asyncio.run(run())
    verdict = second.verdicts[1]
    assert verdict.cached is True
    assert verdict.result.verdict == Verdict.contradicted


def test_api_surface(mocked_pipeline):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as tc:
        # validation: empty text rejected
        assert tc.post("/api/analyze", json={"text": ""}).status_code == 422
        assert tc.post("/api/analyze", json={"text": "x" * 50_001}).status_code == 422

        resp = tc.post("/api/analyze", json={"text": DOC})
        assert resp.status_code == 200
        job_id = resp.json()["job_id"]

        # SSE stream replays the full event history and terminates on done
        with tc.stream("GET", f"/api/analyze/{job_id}/events") as sse:
            body = "".join(sse.iter_text())
        assert "event: claims" in body
        assert "event: verdict" in body
        assert "event: done" in body

        snap = tc.get(f"/api/analyze/{job_id}").json()
        assert snap["state"] == "done"
        assert snap["verify_done"] == 1

        assert tc.get("/api/analyze/nope").status_code == 404
        assert tc.get("/").status_code == 200  # static frontend served
