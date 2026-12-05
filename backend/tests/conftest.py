from __future__ import annotations

import io
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.comfy_client import MockComfyClient
from app.config import REPO_ROOT, Settings
from app.main import create_app
from app.presets import PresetRegistry


@pytest.fixture
def registry() -> PresetRegistry:
    return PresetRegistry.load(REPO_ROOT / "presets", REPO_ROOT / "workflows")


@pytest.fixture
def settings(tmp_path) -> Settings:
    return replace(
        Settings.from_env(),
        mock_comfy=True,
        storage="local",
        local_output_dir=tmp_path / "outputs",
        frontend_dist=tmp_path / "no-frontend",
    )


@pytest.fixture
def mock_comfy() -> MockComfyClient:
    return MockComfyClient()


@pytest.fixture
def client(settings, mock_comfy):
    with TestClient(create_app(settings, comfy=mock_comfy)) as c:
        yield c


def png_bytes(size=(64, 48), color=(200, 30, 30), fmt="PNG") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format=fmt)
    return buf.getvalue()
