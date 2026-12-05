from __future__ import annotations

import json

import pytest

from app.presets import (
    Preset,
    PresetConfigError,
    PresetError,
    PresetRegistry,
    build_workflow,
    render,
    resolve_params,
)


def test_shipped_presets_load_and_validate(registry):
    ids = {p.id for p in registry.list()}
    assert {"key-art", "storyboard-frame", "restyle"} <= ids


def test_public_view_hides_prompt_engineering(registry):
    public = registry.get("key-art").public()
    look = next(p for p in public["params"] if p["id"] == "look")
    assert set(look["options"][0]) <= {"value", "label", "help"}
    assert "bindings" not in public and "workflow" not in public and "constants" not in public
    assert "anamorphic" not in json.dumps(public)


def test_build_key_art_workflow(registry):
    preset = registry.get("key-art")
    wf = registry.workflow_for(preset)
    ctx = resolve_params(preset, {"subject": "a lone astronaut\n on a dune", "look": "noir", "format": "banner", "seed": 42})
    graph = build_workflow(preset, wf, ctx)

    assert graph["6"]["inputs"]["text"].startswith("a lone astronaut on a dune, neo-noir")
    assert graph["5"]["inputs"]["width"] == 1344 and graph["5"]["inputs"]["height"] == 768
    assert graph["3"]["inputs"]["seed"] == 42
    assert graph["3"]["inputs"]["cfg"] == 6.0  # slider default, typed as a number
    assert graph["7"]["inputs"]["text"].startswith("text, watermark")
    # links between nodes untouched, original graph not mutated
    assert graph["3"]["inputs"]["model"] == ["4", 0]
    assert wf["6"]["inputs"]["text"] == "" and wf["3"]["inputs"]["seed"] == 0


def test_empty_optional_text_leaves_clean_prompt(registry):
    preset = registry.get("restyle")
    ctx = resolve_params(preset, {"reference": "studio_abc.png", "look": "watercolor"})
    graph = build_workflow(preset, registry.workflow_for(preset), ctx)
    assert graph["6"]["inputs"]["text"] == "loose watercolor painting, soft washes, paper texture"
    assert graph["1"]["inputs"]["image"] == "studio_abc.png"
    assert graph["3"]["inputs"]["denoise"] == 0.55


@pytest.mark.parametrize(
    "params, field",
    [
        ({}, "subject"),
        ({"subject": "   "}, "subject"),
        ({"subject": "x", "look": "vaporwave"}, "look"),
        ({"subject": "x", "adherence": 42}, "adherence"),
        ({"subject": "x", "adherence": "lots"}, "adherence"),
        ({"subject": "x", "seed": -5}, "seed"),
        ({"subject": "x" * 601}, "subject"),
        ({"subject": "x", "steps": 80}, "steps"),
    ],
)
def test_invalid_input_names_the_field(registry, params, field):
    with pytest.raises(PresetError) as exc:
        resolve_params(registry.get("key-art"), params)
    assert exc.value.field == field


@pytest.mark.parametrize("name", ["../etc/passwd", "a/b.png", ".hidden.png"])
def test_image_param_rejects_paths(registry, name):
    with pytest.raises(PresetError):
        resolve_params(registry.get("restyle"), {"reference": name})


def test_missing_seed_is_randomised(registry):
    preset = registry.get("key-art")
    seeds = {resolve_params(preset, {"subject": "x"})["seed"] for _ in range(5)}
    assert len(seeds) > 1


def test_render_keeps_types_for_full_references():
    ctx = {"n": 7.5, "opt": {"width": 832, "prompt": "p"}, "s": "hi"}
    assert render("{n}", ctx) == 7.5
    assert render("{opt.width}", ctx) == 832
    assert render("{s} and {opt.prompt}", ctx) == "hi and p"
    assert render(5, ctx) == 5


def _write(tmp_path, preset: dict, workflow: dict):
    (tmp_path / "p").mkdir()
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / "wf.json").write_text(json.dumps(workflow))
    import yaml

    (tmp_path / "p" / "x.yaml").write_text(yaml.safe_dump(preset))
    return tmp_path / "p", tmp_path / "w"


BASE = {
    "id": "x",
    "name": "X",
    "description": "d",
    "workflow": "wf.json",
    "params": [{"id": "a", "label": "A", "type": "text"}],
    "bindings": [{"node": "1", "input": "text", "value": "{a}"}],
}
WF = {"1": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}}}


@pytest.mark.parametrize(
    "patch, message",
    [
        ({"bindings": [{"node": "99", "input": "text", "value": "{a}"}]}, "missing node"),
        ({"bindings": [{"node": "1", "input": "nope", "value": "{a}"}]}, "no input"),
        ({"bindings": [{"node": "1", "input": "text", "value": "{zzz}"}]}, "unknown"),
        ({"workflow": "missing.json"}, "not found"),
        (
            {
                "params": [{"id": "a", "label": "A", "type": "select", "options": [{"value": "v", "label": "V"}]}],
                "bindings": [{"node": "1", "input": "text", "value": "{a.prompt}"}],
            },
            "lacks",
        ),
    ],
)
def test_broken_presets_fail_at_load_time(tmp_path, patch, message):
    pdir, wdir = _write(tmp_path, {**BASE, **patch}, WF)
    with pytest.raises(PresetConfigError, match=message):
        PresetRegistry.load(pdir, wdir)


def test_preset_model_roundtrip():
    assert Preset.model_validate(BASE).public()["params"][0]["id"] == "a"
