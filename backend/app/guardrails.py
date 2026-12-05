"""Lightweight content guardrails applied before anything reaches the GPU.

This is a policy hook, not a safety model: a studio would plug in its legal /
brand list (talent names it has no rights to, competitor IP, etc.) here.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml


class Guardrails:
    def __init__(self, blocked_terms: list[str], message: str):
        self.message = message
        self._patterns = [
            (term, re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)) for term in blocked_terms if term.strip()
        ]

    @classmethod
    def load(cls, path: Path) -> "Guardrails":
        if not path.is_file():
            return cls([], "")
        data = yaml.safe_load(path.read_text()) or {}
        return cls(data.get("blocked_terms", []), data.get("message", "This request uses a blocked term."))

    def check(self, values: dict[str, Any]) -> tuple[str, str] | None:
        """Return (field, message) for the first violation, else None."""
        for field, value in values.items():
            if not isinstance(value, str):
                continue
            for term, pattern in self._patterns:
                if pattern.search(value):
                    return field, f"{self.message} (\"{term}\")"
        return None
