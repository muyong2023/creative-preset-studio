"""Job tracking: one job = one preset run with N seed variations.

State is in memory, which is fine for a single-instance pilot. The interface is
small on purpose so it can move to DynamoDB/Redis without touching the API.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from .comfy_client import ComfyClient, ComfyError
from .presets import SEED_MAX, Preset, build_workflow
from .storage import Storage

TERMINAL = {"done", "error"}


@dataclass
class Variation:
    seed: int
    prompt_id: str | None = None
    status: str = "queued"
    outputs: list[str] = field(default_factory=list)  # storage keys
    error: str | None = None


@dataclass
class Job:
    id: str
    preset_id: str
    preset_name: str
    params: dict[str, Any]
    created_at: float
    variations: list[Variation]

    @property
    def status(self) -> str:
        states = {v.status for v in self.variations}
        if states <= TERMINAL:
            return "error" if states == {"error"} else "done"
        return "running" if "running" in states or "done" in states else "queued"


class JobService:
    def __init__(self, comfy: ComfyClient, storage: Storage, max_jobs: int = 500):
        self._comfy = comfy
        self._storage = storage
        self._jobs: dict[str, Job] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._max_jobs = max_jobs

    async def create(
        self,
        preset: Preset,
        workflow: dict[str, Any],
        ctx: dict[str, Any],
        raw_params: dict[str, Any],
        variations: int,
    ) -> Job:
        base_seed = int(ctx.get("seed", 0))
        job = Job(
            id=uuid.uuid4().hex[:12],
            preset_id=preset.id,
            preset_name=preset.name,
            params={**raw_params, "seed": base_seed} if "seed" in ctx else dict(raw_params),
            created_at=time.time(),
            variations=[],
        )
        for i in range(variations):
            seed = (base_seed + i) % (SEED_MAX + 1)
            var = Variation(seed=seed)
            graph = build_workflow(preset, workflow, {**ctx, "seed": seed})
            try:
                var.prompt_id = await self._comfy.submit(graph)
            except ComfyError as exc:
                if i == 0:
                    raise  # nothing was queued: surface the error directly
                var.status, var.error = "error", str(exc)
            job.variations.append(var)

        self._jobs[job.id] = job
        self._evict()
        return job

    def list(self) -> list[Job]:
        return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    async def refresh(self, job: Job) -> Job:
        """Poll ComfyUI for unfinished variations and persist finished images."""
        if job.status in TERMINAL:
            return job
        lock = self._locks.setdefault(job.id, asyncio.Lock())
        async with lock:
            for idx, var in enumerate(job.variations):
                if var.status in TERMINAL or var.prompt_id is None:
                    continue
                try:
                    result = await self._comfy.poll(var.prompt_id)
                except ComfyError as exc:
                    var.error = str(exc)  # transient; keep status and retry next poll
                    continue
                var.status, var.error = result.status, result.error
                if result.status == "done":
                    if not result.images:
                        var.status, var.error = "error", "Workflow finished without saving an image"
                    for n, data in enumerate(result.images):
                        key = f"{job.id}/{idx}_{n}"
                        self._storage.save(f"{key}.png", data)
                        var.outputs.append(f"{key}.png")
        if job.status in TERMINAL:
            self._locks.pop(job.id, None)
        return job

    def to_dict(self, job: Job) -> dict[str, Any]:
        return {
            "id": job.id,
            "preset_id": job.preset_id,
            "preset_name": job.preset_name,
            "params": job.params,
            "created_at": job.created_at,
            "status": job.status,
            "variations": [
                {
                    **{k: v for k, v in asdict(var).items() if k not in ("outputs", "prompt_id")},
                    "images": [self._storage.url(k) for k in var.outputs],
                }
                for var in job.variations
            ],
        }

    def _evict(self) -> None:
        if len(self._jobs) <= self._max_jobs:
            return
        for job in sorted(self._jobs.values(), key=lambda j: j.created_at)[: len(self._jobs) - self._max_jobs]:
            self._jobs.pop(job.id, None)
            self._locks.pop(job.id, None)
