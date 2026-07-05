"""Job orchestration: extraction -> anchoring -> parallel verification.

Each job owns a replay log of every SSE event emitted, so a client that
connects (or reconnects) late receives the full history before live events.
"""

import asyncio
import time
import uuid
from dataclasses import dataclass, field

from openai import AsyncOpenAI

from app import cache
from app.anchoring import anchor
from app.extraction import extract_claims
from app.models import ClaimOut, ClaimStatus, ClaimType, JobSnapshot, VerdictOut
from app.prompts import MAX_CLAIMS_VERIFY
from app.verification import verify_claim

VERIFY_CONCURRENCY = 4
JOB_TTL_SECONDS = 3600

Event = tuple[str, dict]  # (event name, JSON-serializable payload)


@dataclass
class Job:
    id: str
    text: str
    created_at: float = field(default_factory=time.time)
    state: str = "extracting"  # extracting | verifying | done | error
    error: str | None = None
    claims: list[ClaimOut] = field(default_factory=list)
    verdicts: dict[int, VerdictOut] = field(default_factory=dict)
    verify_total: int = 0
    verify_done: int = 0
    replay: list[Event] = field(default_factory=list)
    subscribers: list[asyncio.Queue] = field(default_factory=list)

    def emit(self, name: str, data: dict) -> None:
        event = (name, data)
        self.replay.append(event)
        for queue in self.subscribers:
            queue.put_nowait(event)

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self.subscribers.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        if queue in self.subscribers:
            self.subscribers.remove(queue)

    def snapshot(self) -> JobSnapshot:
        return JobSnapshot(
            job_id=self.id,
            state=self.state,
            text=self.text,
            claims=self.claims,
            verdicts=list(self.verdicts.values()),
            verify_total=self.verify_total,
            verify_done=self.verify_done,
            error=self.error,
        )


JOBS: dict[str, Job] = {}


def create_job(text: str) -> Job:
    _evict_stale()
    job = Job(id=uuid.uuid4().hex, text=text)
    JOBS[job.id] = job
    return job


def _evict_stale() -> None:
    cutoff = time.time() - JOB_TTL_SECONDS
    for job_id in [j for j, job in JOBS.items() if job.created_at < cutoff]:
        del JOBS[job_id]


async def run_pipeline(job: Job, client: AsyncOpenAI) -> None:
    try:
        extraction = await extract_claims(client, job.text)
    except Exception as exc:
        job.state = "error"
        job.error = str(exc)
        job.emit("error", {"stage": "extraction", "message": str(exc)})
        job.emit("done", {})
        return

    # Anchor spans and decide which claims get verified.
    used: list[tuple[int, int]] = []
    verified_count = 0
    for raw in extraction.claims:
        span = anchor(raw.source_text, job.text, used)
        if span is not None:
            used.append((span.start, span.end))
        checkable = raw.claim_type == ClaimType.factual and raw.atomic_claim.strip()
        if checkable and verified_count < MAX_CLAIMS_VERIFY:
            status = ClaimStatus.pending
            verified_count += 1
        else:
            status = ClaimStatus.skipped
        job.claims.append(
            ClaimOut(
                claim_id=raw.id,
                source_text=raw.source_text,
                span=span,
                claim_type=raw.claim_type,
                atomic_claim=raw.atomic_claim,
                check_rationale=raw.check_rationale,
                status=status,
            )
        )

    job.verify_total = verified_count
    job.state = "verifying"
    job.emit(
        "claims",
        {
            "claims": [c.model_dump(mode="json") for c in job.claims],
            "verify_count": verified_count,
        },
    )

    pending = [c for c in job.claims if c.status == ClaimStatus.pending]
    semaphore = asyncio.Semaphore(VERIFY_CONCURRENCY)

    async def settle(claim: ClaimOut) -> None:
        cached = cache.get(claim.atomic_claim)
        if cached is not None:
            verdict = VerdictOut(claim_id=claim.claim_id, result=cached, cached=True)
        else:
            async with semaphore:
                verdict = await verify_claim(client, claim)
            if verdict.result is not None:
                cache.put(claim.atomic_claim, verdict.result)
        claim.status = ClaimStatus.error if verdict.error else ClaimStatus.done
        job.verdicts[claim.claim_id] = verdict
        job.verify_done += 1
        job.emit("verdict", verdict.model_dump(mode="json"))
        job.emit("progress", {"done": job.verify_done, "total": job.verify_total})

    await asyncio.gather(*(settle(c) for c in pending))

    job.state = "done"
    job.emit("done", {})
