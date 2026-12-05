"""HttpComfyClient against a fake ComfyUI (httpx.MockTransport)."""

from __future__ import annotations

import json

import httpx
import pytest

from app.comfy_client import ComfyError, HttpComfyClient


def make_client(handler) -> HttpComfyClient:
    return HttpComfyClient("http://comfy", transport=httpx.MockTransport(handler))


async def test_submit_sends_graph_and_returns_prompt_id():
    seen = {}

    def handler(req: httpx.Request):
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"prompt_id": "abc", "number": 1, "node_errors": {}})

    c = make_client(handler)
    assert await c.submit({"1": {"class_type": "X", "inputs": {}}}) == "abc"
    assert seen["body"]["prompt"]["1"]["class_type"] == "X"
    assert "client_id" in seen["body"]


async def test_submit_surfaces_node_errors():
    def handler(req):
        return httpx.Response(
            400,
            json={
                "error": {"message": "Prompt outputs failed validation"},
                "node_errors": {
                    "4": {
                        "class_type": "CheckpointLoaderSimple",
                        "errors": [{"message": "Value not in list", "details": "ckpt_name: 'x' not in []"}],
                    }
                },
            },
        )

    with pytest.raises(ComfyError, match=r"node 4 \(CheckpointLoaderSimple\): ckpt_name"):
        await make_client(handler).submit({})


async def test_poll_queued_running_done():
    state = {"phase": "pending"}

    def handler(req: httpx.Request):
        if req.url.path == "/history/p1":
            if state["phase"] != "done":
                return httpx.Response(200, json={})
            return httpx.Response(
                200,
                json={
                    "p1": {
                        "status": {"status_str": "success", "completed": True, "messages": []},
                        "outputs": {
                            "9": {
                                "images": [
                                    {"filename": "a.png", "subfolder": "studio", "type": "output"},
                                    {"filename": "t.png", "subfolder": "", "type": "temp"},
                                ]
                            }
                        },
                    }
                },
            )
        if req.url.path == "/queue":
            running = [[0, "p1", {}, {}, []]] if state["phase"] == "running" else []
            pending = [[0, "p1", {}, {}, []]] if state["phase"] == "pending" else []
            return httpx.Response(200, json={"queue_running": running, "queue_pending": pending})
        if req.url.path == "/view":
            assert req.url.params["filename"] == "a.png" and req.url.params["subfolder"] == "studio"
            return httpx.Response(200, content=b"PNGDATA")
        return httpx.Response(404)

    c = make_client(handler)
    assert (await c.poll("p1")).status == "queued"
    state["phase"] = "running"
    assert (await c.poll("p1")).status == "running"
    state["phase"] = "done"
    result = await c.poll("p1")
    assert result.status == "done" and result.images == [b"PNGDATA"]


async def test_poll_execution_error():
    def handler(req):
        return httpx.Response(
            200,
            json={
                "p1": {
                    "status": {
                        "status_str": "error",
                        "completed": False,
                        "messages": [
                            ["execution_start", {}],
                            ["execution_error", {"node_type": "KSampler", "exception_message": "CUDA out of memory"}],
                        ],
                    },
                    "outputs": {},
                }
            },
        )

    result = await make_client(handler).poll("p1")
    assert result.status == "error" and "CUDA out of memory" in result.error


async def test_poll_lost_job_is_an_error():
    def handler(req):
        if req.url.path == "/queue":
            return httpx.Response(200, json={"queue_running": [], "queue_pending": []})
        return httpx.Response(200, json={})

    result = await make_client(handler).poll("gone")
    assert result.status == "error"


async def test_upload_returns_subfolder_path():
    def handler(req):
        return httpx.Response(200, json={"name": "a.png", "subfolder": "studio", "type": "input"})

    assert await make_client(handler).upload_image("a.png", b"x") == "studio/a.png"
