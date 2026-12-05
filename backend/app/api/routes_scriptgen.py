"""Script-generation API: start jobs, poll status, stream progress (SSE)."""

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.scriptgen_jobs import ScriptGenJobStore
from app.core.scriptgen.artifacts import GenInput

router = APIRouter(prefix="/api/scriptgen", tags=["scriptgen"])


def get_job_store(request: Request) -> ScriptGenJobStore:
    return request.app.state.scriptgen_jobs


class StartGenRequest(BaseModel):
    theme: str = Field(min_length=1)
    players: int = Field(default=5, ge=2, le=8)
    mode: str = "roleplay"
    difficulty: str = "medium"
    duration_hint: str = ""
    title_hint: str = ""
    script_id: str | None = None


class StartGenResponse(BaseModel):
    job_id: str
    script_id: str


@router.post("")
async def start_generation(
    req: StartGenRequest, jobs: ScriptGenJobStore = Depends(get_job_store)
) -> StartGenResponse:
    import re
    import time

    script_id = req.script_id or re.sub(r"[^a-z0-9]+", "-", req.theme.lower()).strip("-")
    if not script_id:
        script_id = f"gen-{int(time.time())}"
    gen = GenInput(
        theme=req.theme,
        players=req.players,
        mode=req.mode,
        difficulty=req.difficulty,
        duration_hint=req.duration_hint,
        title_hint=req.title_hint,
    )
    job = jobs.start(gen, script_id)
    return StartGenResponse(job_id=job.job_id, script_id=job.script_id)


def _result_payload(job) -> dict:
    if job.result is None:
        return {}
    r = job.result
    s = r.script
    return {
        "script": {
            "id": s.id,
            "title": s.title,
            "characters": len(s.characters),
            "facts": len(s.facts),
            "clues": len(s.clues),
            "killer_id": s.evaluation.killer_id,
            "player_selectable": s.player_selectable,
        },
        "repair_rounds": r.repair_rounds,
        "critic": r.critic.model_dump() if r.critic else None,
        "playtest": r.playtest.model_dump() if r.playtest else None,
        "warnings": r.warnings,
    }


@router.get("/{job_id}")
def get_generation(job_id: str, jobs: ScriptGenJobStore = Depends(get_job_store)) -> dict:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"job {job_id} not found")
    return {**job.snapshot(), "result": _result_payload(job)}


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/{job_id}/stream")
async def stream_generation(
    job_id: str, jobs: ScriptGenJobStore = Depends(get_job_store)
) -> StreamingResponse:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"job {job_id} not found")

    async def gen() -> AsyncIterator[str]:
        sent = 0
        while True:
            while sent < len(job.progress):
                yield _sse("progress", {"line": job.progress[sent]})
                sent += 1
            if job.status != "running":
                yield _sse(
                    "done",
                    {
                        "status": job.status,
                        "error": job.error,
                        "result": _result_payload(job),
                    },
                )
                return
            await asyncio.sleep(0.3)

    return StreamingResponse(gen(), media_type="text/event-stream")
