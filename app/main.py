"""FastAPI app: analyze endpoint, SSE event stream, snapshot, static frontend."""

import asyncio
import json
from pathlib import Path

from openai import AsyncOpenAI
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.config import make_client
from app.models import AnalyzeRequest, AnalyzeResponse, JobSnapshot
from app.pipeline import JOBS, create_job, run_pipeline

app = FastAPI(title="Factual Hygiene")

_client: AsyncOpenAI | None = None


def get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = make_client()  # OpenRouter, OPENROUTER_API_KEY from the environment
    return _client


@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    job = create_job(req.text)
    asyncio.create_task(run_pipeline(job, get_client()))
    return AnalyzeResponse(job_id=job.id)


@app.get("/api/analyze/{job_id}", response_model=JobSnapshot)
async def snapshot(job_id: str) -> JobSnapshot:
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="unknown job")
    return job.snapshot()


@app.get("/api/analyze/{job_id}/events")
async def events(job_id: str) -> StreamingResponse:
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="unknown job")

    async def stream():
        queue = job.subscribe()
        try:
            # Replay history first so late/reconnecting clients catch up,
            # then follow the live queue. Events emitted between these two
            # steps land in the queue (subscribed before replaying), and the
            # replay_len cursor skips the ones already replayed.
            replay_len = len(job.replay)
            for name, data in job.replay[:replay_len]:
                yield _sse(name, data)
                if name == "done":
                    return
            while True:
                name, data = await queue.get()
                yield _sse(name, data)
                if name == "done":
                    return
        finally:
            job.unsubscribe(queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _sse(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "static", html=True))
