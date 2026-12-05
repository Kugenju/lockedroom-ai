"""Async script-generation jobs: start, track progress, collect results."""

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.core.llm.base import BaseChatModel
from app.core.scriptgen.artifacts import GenInput
from app.core.scriptgen.pipeline import GenResult, ScriptGenPipeline
from app.core.scriptgen.stages.common import StageError
from app.models.script import Script

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"


@dataclass
class ScriptGenJob:
    job_id: str
    script_id: str
    status: str = "running"  # running | done | failed
    progress: list[str] = field(default_factory=list)
    result: GenResult | None = None
    error: str | None = None
    created_at: float = field(default_factory=time.time)

    def snapshot(self) -> dict:
        return {
            "job_id": self.job_id,
            "script_id": self.script_id,
            "status": self.status,
            "progress": list(self.progress),
            "error": self.error,
        }


class ScriptGenJobStore:
    def __init__(self, llm: BaseChatModel, scripts_dir: Path | None = None):
        self._llm = llm
        self._dir = scripts_dir or _SCRIPTS_DIR
        self._jobs: dict[str, ScriptGenJob] = {}

    def start(self, gen: GenInput, script_id: str) -> ScriptGenJob:
        script_id = self._unique_id(script_id)
        job = ScriptGenJob(job_id=uuid.uuid4().hex[:12], script_id=script_id)
        self._jobs[job.job_id] = job
        asyncio.create_task(self._run(job, gen))
        return job

    def get(self, job_id: str) -> ScriptGenJob | None:
        return self._jobs.get(job_id)

    def _unique_id(self, base: str) -> str:
        existing = {p.stem for p in self._dir.glob("*.yaml")}
        if base not in existing:
            return base
        n = 2
        while f"{base}-{n}" in existing:
            n += 1
        return f"{base}-{n}"

    async def _run(self, job: ScriptGenJob, gen: GenInput) -> None:
        pipeline = ScriptGenPipeline(self._llm, on_progress=job.progress.append)
        try:
            result = await pipeline.run(gen, job.script_id)
        except StageError as e:
            job.status = "failed"
            job.error = str(e)
            return
        except (OSError, RuntimeError, ValueError) as e:  # LLM/network failures surface here
            job.status = "failed"
            job.error = f"{type(e).__name__}: {e}"
            return
        self._write_script(result.script)
        job.result = result
        job.status = "done"

    def _write_script(self, script: Script) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        out = self._dir / f"{script.id}.yaml"
        out.write_text(
            yaml.safe_dump(script.model_dump(), allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
