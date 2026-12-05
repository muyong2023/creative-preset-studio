# Adding a Preset

A preset = **a ComfyUI workflow** + **a YAML file** that decides which few
inputs a creative may change.

## 1. Build and export the workflow

1. Build the graph in ComfyUI and get it producing good results with fixed values.
2. Enable *Settings → Dev mode*, then **Export (API)**. Save to `workflows/<name>.json`.
3. Keep the `StudioWatermark` node before `SaveImage`.
4. Note the node ids you'll bind to (the JSON keys, e.g. `"6"` for the positive prompt).

Lock everything you can: model, sampler, steps, scheduler, negative prompt.
Each knob you expose is a source of inconsistency and a support question.

## 2. Write the preset

```yaml
id: my-preset                 # URL-safe, unique
name: Human Friendly Name
category: Image               # groups presets in the sidebar
description: One or two sentences on when to use it.
workflow: my_workflow.json

params:                       # what the form shows, in order
  - id: subject
    label: What's in the shot?
    type: textarea            # text | textarea | select | slider | image | seed
    required: true
    help: Example-driven hint text.
  - id: look
    label: Look
    type: select
    default: a
    options:                  # extra keys (prompt, width...) stay server-side
      - { value: a, label: Option A, prompt: "prompt fragment for A" }
  - id: strength
    label: How much to change
    type: slider
    min: 0.2
    max: 0.8
    step: 0.05
    default: 0.5
  - id: seed
    label: Seed
    type: seed                # empty = random; the used seed is reported back

constants:                    # fixed values usable in bindings
  negative: "lowres, blurry"

bindings:                     # node id + input name + template
  - { node: "6", input: text, value: "{subject}, {look.prompt}" }   # string interpolation
  - { node: "3", input: denoise, value: "{strength}" }               # whole ref keeps the type (float)
  - { node: "3", input: seed, value: "{seed}" }
  - { node: "7", input: text, value: "{negative}" }
```

Template rules:

- `"{x}"` alone: the raw typed value (float, int, string).
- `"{x}, {y.prompt}"`: string interpolation. Empty optional fields are tidied
  out (no `", ,"` in prompts).
- `{param.attr}` reads an extra key from the selected option. Every option of
  that param must define it.
- Variations override `{seed}` with `seed`, `seed+1`, and so on.

## 3. Check it

```bash
cd backend && uv run pytest tests/test_presets.py
```

`test_shipped_presets_load_and_validate` loads every preset. Startup
validation fails on:

- a missing workflow file
- a binding to a node or input that doesn't exist
- a reference to an unknown param or constant
- an option missing an attribute that a binding uses
- a select default that isn't one of its options

Then run in mock mode and look at the placeholder. It prints the exact prompt,
seed, cfg and denoise that ComfyUI would receive.

## Writing for creatives

- Labels are questions or plain nouns ("What's in the shot?", "Look"), not
  parameter names ("prompt", "cfg").
- Help text gives an example, not a definition.
- Prefer 3 to 5 named options over a free-text style field.
