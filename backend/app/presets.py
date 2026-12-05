"""Presets: the layer that turns a ComfyUI graph into a simple, guided form.

A preset is a YAML file that points at a ComfyUI workflow (API format JSON),
declares the handful of user-facing params a creative should touch, and binds
those params onto specific node inputs. Everything else in the graph (model,
sampler, steps, negative prompt...) stays locked, which is what makes outputs
consistent and predictable across a team.

Binding values are templates evaluated against a context of resolved params
and preset constants:

    "{creativity}"                  -> the raw typed value (float, int, ...)
    "{subject}, {style.prompt}"     -> string interpolation
    "{aspect.width}"                -> attribute of the selected option
"""

from __future__ import annotations

import copy
import json
import random
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

MAX_TEXT_LEN = 600
SEED_MAX = 2**32 - 1

_FULL_REF = re.compile(r"^\{([A-Za-z_][A-Za-z0-9_.]*)\}$")
_ANY_REF = re.compile(r"\{([A-Za-z_][A-Za-z0-9_.]*)\}")


class PresetError(ValueError):
    """User input does not satisfy the preset (maps to HTTP 422)."""

    def __init__(self, field: str | None, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


class PresetConfigError(RuntimeError):
    """A preset/workflow file on disk is invalid (a bug for engineers, not users)."""


class Option(BaseModel):
    # Extra keys (prompt fragments, width/height, ...) are allowed and are
    # available to bindings, but never sent to the browser.
    model_config = ConfigDict(extra="allow")
    value: str
    label: str
    help: str | None = None


class Param(BaseModel):
    id: str
    label: str
    type: Literal["text", "textarea", "select", "slider", "image", "seed"]
    help: str | None = None
    required: bool = False
    default: Any = None
    options: list[Option] = Field(default_factory=list)
    min: float | None = None
    max: float | None = None
    step: float | None = None


class Binding(BaseModel):
    node: str
    input: str
    value: Any


class Preset(BaseModel):
    id: str
    name: str
    description: str
    category: str = "Image"
    workflow: str
    params: list[Param]
    constants: dict[str, Any] = Field(default_factory=dict)
    bindings: list[Binding]

    def public(self) -> dict[str, Any]:
        """What the browser is allowed to see: no prompt engineering, no graph."""
        params = []
        for p in self.params:
            d = p.model_dump(exclude={"options"}, exclude_none=True)
            if p.options:
                d["options"] = [
                    {k: v for k, v in {"value": o.value, "label": o.label, "help": o.help}.items() if v is not None}
                    for o in p.options
                ]
            params.append(d)
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "params": params,
        }


# --------------------------------------------------------------------------- #
# Param resolution (user input -> typed context)
# --------------------------------------------------------------------------- #

def resolve_params(preset: Preset, raw: dict[str, Any]) -> dict[str, Any]:
    """Validate raw user input and return the binding context."""
    unknown = set(raw) - {p.id for p in preset.params}
    if unknown:
        raise PresetError(sorted(unknown)[0], f"Unknown field: {sorted(unknown)[0]}")

    ctx: dict[str, Any] = dict(preset.constants)
    for p in preset.params:
        value = raw.get(p.id, p.default)
        ctx[p.id] = _resolve_one(p, value)
    return ctx


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _resolve_one(p: Param, value: Any) -> Any:
    if p.type == "seed":
        if _is_blank(value) or value == -1:
            return random.randint(0, SEED_MAX)
        try:
            seed = int(value)
        except (TypeError, ValueError):
            raise PresetError(p.id, f"{p.label} must be a whole number")
        if not 0 <= seed <= SEED_MAX:
            raise PresetError(p.id, f"{p.label} must be between 0 and {SEED_MAX}")
        return seed

    if _is_blank(value):
        if p.required:
            raise PresetError(p.id, f"{p.label} is required")
        return "" if p.type in ("text", "textarea", "image") else None

    if p.type in ("text", "textarea"):
        if not isinstance(value, str):
            raise PresetError(p.id, f"{p.label} must be text")
        value = " ".join(value.split())  # collapse newlines/whitespace for prompts
        if len(value) > MAX_TEXT_LEN:
            raise PresetError(p.id, f"{p.label} must be at most {MAX_TEXT_LEN} characters")
        return value

    if p.type == "image":
        if not isinstance(value, str) or "/" in value or "\\" in value or value.startswith("."):
            raise PresetError(p.id, f"{p.label} is not a valid uploaded image")
        return value

    if p.type == "select":
        for opt in p.options:
            if opt.value == value:
                return opt.model_dump()
        raise PresetError(p.id, f"{value!r} is not a valid choice for {p.label}")

    if p.type == "slider":
        try:
            num = float(value)
        except (TypeError, ValueError):
            raise PresetError(p.id, f"{p.label} must be a number")
        if (p.min is not None and num < p.min) or (p.max is not None and num > p.max):
            raise PresetError(p.id, f"{p.label} must be between {p.min} and {p.max}")
        return num

    raise PresetConfigError(f"Unsupported param type {p.type}")  # pragma: no cover


# --------------------------------------------------------------------------- #
# Templating + workflow building
# --------------------------------------------------------------------------- #

def _lookup(ctx: dict[str, Any], path: str) -> Any:
    cur: Any = ctx
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise PresetConfigError(f"Template reference {{{path}}} cannot be resolved")
        cur = cur[part]
    return cur


def render(value: Any, ctx: dict[str, Any]) -> Any:
    if not isinstance(value, str):
        return value
    full = _FULL_REF.match(value)
    if full:
        return _lookup(ctx, full.group(1))
    rendered = _ANY_REF.sub(lambda m: str(_lookup(ctx, m.group(1))), value)
    # Tidy prompts when optional fragments were empty: "a, , b" -> "a, b"
    rendered = re.sub(r"(,\s*)+,", ",", rendered)
    return rendered.strip().strip(",").strip()


def build_workflow(preset: Preset, workflow: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """Return a new ComfyUI API-format graph with the preset bindings applied."""
    graph = copy.deepcopy(workflow)
    for b in preset.bindings:
        node = graph.get(b.node)
        if node is None:
            raise PresetConfigError(f"Preset {preset.id}: node {b.node} not in workflow")
        node.setdefault("inputs", {})[b.input] = render(b.value, ctx)
    return graph


# --------------------------------------------------------------------------- #
# Loading from disk
# --------------------------------------------------------------------------- #

class PresetRegistry:
    def __init__(self, presets: dict[str, Preset], workflows: dict[str, dict[str, Any]]):
        self._presets = presets
        self._workflows = workflows

    @classmethod
    def load(cls, presets_dir: Path, workflows_dir: Path) -> "PresetRegistry":
        presets: dict[str, Preset] = {}
        workflows: dict[str, dict[str, Any]] = {}
        for path in sorted(presets_dir.glob("*.yaml")):
            if path.name.startswith("_"):
                continue  # e.g. _guardrails.yaml
            try:
                preset = Preset.model_validate(yaml.safe_load(path.read_text()))
            except Exception as exc:  # noqa: BLE001 - surface file name
                raise PresetConfigError(f"{path.name}: {exc}") from exc
            if preset.id in presets:
                raise PresetConfigError(f"Duplicate preset id {preset.id}")
            if preset.workflow not in workflows:
                wf_path = workflows_dir / preset.workflow
                if not wf_path.is_file():
                    raise PresetConfigError(f"{path.name}: workflow {preset.workflow} not found")
                workflows[preset.workflow] = json.loads(wf_path.read_text())
            _validate_preset(preset, workflows[preset.workflow])
            presets[preset.id] = preset
        return cls(presets, workflows)

    def list(self) -> list[Preset]:
        return list(self._presets.values())

    def get(self, preset_id: str) -> Preset | None:
        return self._presets.get(preset_id)

    def workflow_for(self, preset: Preset) -> dict[str, Any]:
        return self._workflows[preset.workflow]


def _validate_preset(preset: Preset, workflow: dict[str, Any]) -> None:
    """Catch broken presets at startup instead of at a creative's first click."""
    param_ids = {p.id for p in preset.params}
    if len(param_ids) != len(preset.params):
        raise PresetConfigError(f"{preset.id}: duplicate param ids")
    known_roots = param_ids | set(preset.constants)
    for p in preset.params:
        if p.type == "select" and not p.options:
            raise PresetConfigError(f"{preset.id}.{p.id}: select needs options")
        if p.type == "select" and p.default is not None and p.default not in {o.value for o in p.options}:
            raise PresetConfigError(f"{preset.id}.{p.id}: default not among options")
    for b in preset.bindings:
        if b.node not in workflow:
            raise PresetConfigError(f"{preset.id}: binding targets missing node {b.node}")
        if b.input not in workflow[b.node].get("inputs", {}):
            raise PresetConfigError(f"{preset.id}: node {b.node} has no input {b.input!r}")
        if isinstance(b.value, str):
            for ref in _ANY_REF.findall(b.value):
                root = ref.split(".")[0]
                if root not in known_roots:
                    raise PresetConfigError(f"{preset.id}: binding references unknown {{{ref}}}")
                if "." in ref:
                    _check_option_attr(preset, ref)


def _check_option_attr(preset: Preset, ref: str) -> None:
    root, attr = ref.split(".", 1)
    param = next((p for p in preset.params if p.id == root), None)
    if param is None or param.type != "select":
        return  # constants may be nested dicts; resolved at render time
    for opt in param.options:
        if attr not in opt.model_dump():
            raise PresetConfigError(f"{preset.id}: option {opt.value!r} of {root} lacks {attr!r}")
