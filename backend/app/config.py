"""Runtime settings, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    comfy_url: str
    mock_comfy: bool
    presets_dir: Path
    workflows_dir: Path
    storage: str  # "local" | "s3"
    local_output_dir: Path
    s3_bucket: str | None
    s3_prefix: str
    max_variations: int
    max_upload_bytes: int
    frontend_dist: Path

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ.get
        return cls(
            comfy_url=env("COMFY_URL", "http://127.0.0.1:8188").rstrip("/"),
            mock_comfy=env("MOCK_COMFY", "1") == "1",
            presets_dir=Path(env("PRESETS_DIR", str(REPO_ROOT / "presets"))),
            workflows_dir=Path(env("WORKFLOWS_DIR", str(REPO_ROOT / "workflows"))),
            storage=env("STORAGE", "local"),
            local_output_dir=Path(env("LOCAL_OUTPUT_DIR", str(REPO_ROOT / "backend" / ".outputs"))),
            s3_bucket=env("S3_BUCKET"),
            s3_prefix=env("S3_PREFIX", "outputs/"),
            max_variations=int(env("MAX_VARIATIONS", "4")),
            max_upload_bytes=int(env("MAX_UPLOAD_MB", "20")) * 1024 * 1024,
            frontend_dist=Path(env("FRONTEND_DIST", str(REPO_ROOT / "frontend" / "dist"))),
        )
