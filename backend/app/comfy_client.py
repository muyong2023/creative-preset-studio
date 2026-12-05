"""Thin async client for the ComfyUI HTTP API, plus an offline mock.

ComfyUI endpoints used:
  POST /prompt            {"prompt": <api graph>, "client_id": ...} -> {"prompt_id": ...}
  GET  /history/{id}      {} until finished, then {id: {"outputs": ..., "status": ...}}
  GET  /queue             {"queue_running": [[n, id, ...]], "queue_pending": [...]}
  GET  /view              raw image bytes for (filename, subfolder, type)
  POST /upload/image      multipart "image" -> {"name", "subfolder", "type"}
"""

from __future__ import annotations

import hashlib
import io
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx
from PIL import Image, ImageDraw, ImageFont

Status = Literal["queued", "running", "done", "error"]


class ComfyError(RuntimeError):
    pass


@dataclass
class PollResult:
    status: Status
    images: list[bytes] = field(default_factory=list)
    error: str | None = None


class ComfyClient(Protocol):
    async def upload_image(self, filename: str, data: bytes) -> str: ...
    async def submit(self, workflow: dict[str, Any]) -> str: ...
    async def poll(self, prompt_id: str) -> PollResult: ...
    async def health(self) -> bool: ...
    async def aclose(self) -> None: ...


class HttpComfyClient:
    def __init__(self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None, timeout: float = 30.0):
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport)
        self._client_id = uuid.uuid4().hex

    async def aclose(self) -> None:
        await self._client.aclose()

    async def health(self) -> bool:
        try:
            r = await self._client.get("/system_stats")
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def upload_image(self, filename: str, data: bytes) -> str:
        r = await self._client.post(
            "/upload/image",
            files={"image": (filename, data, "application/octet-stream")},
            data={"overwrite": "true"},
        )
        _raise_for(r, "upload")
        body = r.json()
        # Inputs that live in a subfolder are referenced as "subfolder/name".
        return f"{body['subfolder']}/{body['name']}" if body.get("subfolder") else body["name"]

    async def submit(self, workflow: dict[str, Any]) -> str:
        r = await self._client.post("/prompt", json={"prompt": workflow, "client_id": self._client_id})
        if r.status_code == 400:
            raise ComfyError(_describe_validation_error(r))
        _raise_for(r, "submit")
        return r.json()["prompt_id"]

    async def poll(self, prompt_id: str) -> PollResult:
        entry = await self._history(prompt_id)
        if entry is None:
            queued = await self._queue_status(prompt_id)
            if queued is not None:
                return PollResult(status=queued)
            # Not queued: it either finished between the two calls, or ComfyUI
            # lost it (e.g. restarted). Re-check history once to tell them apart.
            entry = await self._history(prompt_id)
            if entry is None:
                return PollResult(status="error", error="ComfyUI no longer knows this job (was it restarted?)")

        status = entry.get("status", {})
        if status.get("status_str") == "error":
            return PollResult(status="error", error=_describe_execution_error(status))
        if not status.get("completed", True):
            return PollResult(status="running")

        images: list[bytes] = []
        for node_out in entry.get("outputs", {}).values():
            for img in node_out.get("images", []):
                if img.get("type") != "output":
                    continue  # skip previews/temp images
                v = await self._client.get(
                    "/view",
                    params={"filename": img["filename"], "subfolder": img.get("subfolder", ""), "type": "output"},
                )
                _raise_for(v, "view")
                images.append(v.content)
        return PollResult(status="done", images=images)

    async def _history(self, prompt_id: str) -> dict[str, Any] | None:
        r = await self._client.get(f"/history/{prompt_id}")
        _raise_for(r, "history")
        return r.json().get(prompt_id)

    async def _queue_status(self, prompt_id: str) -> Status | None:
        r = await self._client.get("/queue")
        _raise_for(r, "queue")
        q = r.json()
        if any(item[1] == prompt_id for item in q.get("queue_running", [])):
            return "running"
        if any(item[1] == prompt_id for item in q.get("queue_pending", [])):
            return "queued"
        return None


def _raise_for(r: httpx.Response, what: str) -> None:
    if r.status_code >= 400:
        raise ComfyError(f"ComfyUI {what} failed: HTTP {r.status_code} {r.text[:300]}")


def _describe_validation_error(r: httpx.Response) -> str:
    try:
        body = r.json()
    except ValueError:
        return f"ComfyUI rejected the workflow: {r.text[:300]}"
    parts = [body.get("error", {}).get("message", "invalid workflow")]
    for node_id, info in (body.get("node_errors") or {}).items():
        for err in info.get("errors", []):
            parts.append(f"node {node_id} ({info.get('class_type')}): {err.get('details') or err.get('message')}")
    return "ComfyUI rejected the workflow: " + "; ".join(parts)


def _describe_execution_error(status: dict[str, Any]) -> str:
    for kind, data in status.get("messages", []):
        if kind == "execution_error":
            return f"{data.get('node_type', 'node')}: {data.get('exception_message', 'execution failed')}".strip()
    return "Generation failed"


# --------------------------------------------------------------------------- #
# Mock client: lets the whole app (and the tests) run without a GPU.
# --------------------------------------------------------------------------- #

class MockComfyClient:
    """Renders a labelled placeholder instead of running diffusion.

    It reads the same graph a real ComfyUI would receive, so the placeholder
    shows exactly which prompt/seed/size the preset produced.
    """

    def __init__(self) -> None:
        self.uploads: dict[str, bytes] = {}
        self.submitted: dict[str, dict[str, Any]] = {}

    async def aclose(self) -> None:
        return None

    async def health(self) -> bool:
        return True

    async def upload_image(self, filename: str, data: bytes) -> str:
        self.uploads[filename] = data
        return filename

    async def submit(self, workflow: dict[str, Any]) -> str:
        prompt_id = uuid.uuid4().hex
        self.submitted[prompt_id] = workflow
        return prompt_id

    async def poll(self, prompt_id: str) -> PollResult:
        wf = self.submitted.get(prompt_id)
        if wf is None:
            return PollResult(status="error", error="unknown prompt id")
        return PollResult(status="done", images=[self._render(wf)])

    def _render(self, wf: dict[str, Any]) -> bytes:
        by_type: dict[str, list[dict[str, Any]]] = {}
        for node in wf.values():
            by_type.setdefault(node.get("class_type", ""), []).append(node.get("inputs", {}))

        sampler = (by_type.get("KSampler") or [{}])[0]
        seed = int(sampler.get("seed", 0))
        latent = (by_type.get("EmptyLatentImage") or [{}])[0]
        w, h = int(latent.get("width", 768)), int(latent.get("height", 768))
        scale = 512 / max(w, h)
        size = (max(64, int(w * scale)), max(64, int(h * scale)))

        load = (by_type.get("LoadImage") or [{}])[0]
        if load.get("image") in self.uploads:
            img = Image.open(io.BytesIO(self.uploads[load["image"]])).convert("RGB")
            img.thumbnail((512, 512))
            size = img.size
            img = Image.blend(img, Image.new("RGB", size, _seed_color(seed)), 0.35)
        else:
            img = _gradient(size, seed)

        prompts = [n.get("text", "") for n in by_type.get("CLIPTextEncode", [])]
        lines = ["MOCK RENDER", f"seed {seed}  cfg {sampler.get('cfg', '-')}  denoise {sampler.get('denoise', '-')}"]
        if prompts:
            lines += _wrap(prompts[0], 48)[:8]
        draw = ImageDraw.Draw(img)
        font = _font(14)
        y = 12
        for line in lines:
            draw.text((13, y + 1), line, fill=(0, 0, 0), font=font)
            draw.text((12, y), line, fill=(255, 255, 255), font=font)
            y += 18

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


def _seed_color(seed: int) -> tuple[int, int, int]:
    d = hashlib.sha256(str(seed).encode()).digest()
    return d[0], d[1], d[2]


def _gradient(size: tuple[int, int], seed: int) -> Image.Image:
    a = _seed_color(seed)
    b = _seed_color(seed + 7919)
    w, h = size
    img = Image.new("RGB", size)
    px = img.load()
    for y in range(h):
        t = y / max(1, h - 1)
        row = tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))
        for x in range(w):
            px[x, y] = row
    return img


def _wrap(text: str, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        if len(cur) + len(word) + 1 > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        lines.append(cur)
    return lines


def _font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()
