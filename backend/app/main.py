"""HTTP API for the Creative Preset Studio.

Run with:  uvicorn --factory app.main:create_app --reload
"""

from __future__ import annotations

import io
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field

from .comfy_client import ComfyClient, ComfyError, HttpComfyClient, MockComfyClient
from .config import Settings
from .guardrails import Guardrails
from .jobs import JobService
from .presets import PresetConfigError, PresetError, PresetRegistry, resolve_params
from .storage import LocalStorage, S3Storage, Storage

ALLOWED_UPLOAD_FORMATS = {"PNG", "JPEG", "WEBP"}


class JobRequest(BaseModel):
    preset_id: str
    params: dict[str, Any] = Field(default_factory=dict)
    variations: int = Field(default=1, ge=1)


def create_app(
    settings: Settings | None = None,
    comfy: ComfyClient | None = None,
    storage: Storage | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    registry = PresetRegistry.load(settings.presets_dir, settings.workflows_dir)
    guardrails = Guardrails.load(settings.presets_dir / "_guardrails.yaml")
    comfy = comfy or (MockComfyClient() if settings.mock_comfy else HttpComfyClient(settings.comfy_url))
    if storage is None:
        if settings.storage == "s3":
            if not settings.s3_bucket:
                raise PresetConfigError("STORAGE=s3 requires S3_BUCKET")
            storage = S3Storage(settings.s3_bucket, settings.s3_prefix)
        else:
            storage = LocalStorage(settings.local_output_dir)
    jobs = JobService(comfy, storage)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await comfy.aclose()

    app = FastAPI(title="Creative Preset Studio", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(PresetError)
    async def _preset_error(_, exc: PresetError):
        return JSONResponse(status_code=422, content={"detail": {"field": exc.field, "message": exc.message}})

    @app.exception_handler(ComfyError)
    async def _comfy_error(_, exc: ComfyError):
        return JSONResponse(status_code=502, content={"detail": {"field": None, "message": str(exc)}})

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "mock": settings.mock_comfy, "comfy_reachable": await comfy.health()}

    @app.get("/api/presets")
    async def list_presets() -> list[dict[str, Any]]:
        return [p.public() for p in registry.list()]

    @app.post("/api/uploads")
    async def upload(file: UploadFile = File(...)) -> dict[str, str]:
        data = await file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise PresetError("image", f"Image is larger than {settings.max_upload_bytes // (1024 * 1024)} MB")
        try:
            with Image.open(io.BytesIO(data)) as img:
                fmt = img.format
                img.verify()
        except (UnidentifiedImageError, OSError):
            raise PresetError("image", "That file is not a readable image")
        if fmt not in ALLOWED_UPLOAD_FORMATS:
            raise PresetError("image", "Please upload a PNG, JPEG or WebP image")
        # Never trust the client filename: it ends up inside a ComfyUI graph.
        name = f"studio_{uuid.uuid4().hex[:12]}.{fmt.lower().replace('jpeg', 'jpg')}"
        return {"name": await comfy.upload_image(name, data)}

    @app.post("/api/jobs", status_code=201)
    async def create_job(req: JobRequest) -> dict[str, Any]:
        preset = registry.get(req.preset_id)
        if preset is None:
            raise HTTPException(404, detail={"field": "preset_id", "message": "Unknown preset"})
        if req.variations > settings.max_variations:
            raise PresetError("variations", f"At most {settings.max_variations} variations per run")
        ctx = resolve_params(preset, req.params)
        violation = guardrails.check({p.id: ctx.get(p.id) for p in preset.params})
        if violation:
            raise PresetError(*violation)
        job = await jobs.create(preset, registry.workflow_for(preset), ctx, req.params, req.variations)
        return jobs.to_dict(job)

    @app.get("/api/jobs")
    async def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
        return [jobs.to_dict(j) for j in jobs.list()[: max(1, min(limit, 100))]]

    @app.get("/api/jobs/{job_id}")
    async def get_job(job_id: str) -> dict[str, Any]:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, detail={"field": None, "message": "Job not found"})
        return jobs.to_dict(await jobs.refresh(job))

    if isinstance(storage, LocalStorage):
        local = storage

        @app.get("/api/files/{key:path}")
        async def get_file(key: str):
            try:
                path = local.path(key)
            except ValueError:
                raise HTTPException(404)
            if not path.is_file():
                raise HTTPException(404)
            return FileResponse(path, media_type="image/png")

    # In the container the built React app is served from the same origin.
    if settings.frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="frontend")

    app.state.registry = registry
    app.state.jobs = jobs
    app.state.comfy = comfy
    return app
