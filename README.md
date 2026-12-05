# Creative Preset Studio

**A guided front door to ComfyUI for non-technical creative teams.**

Editors, designers and producers pick a *preset* ("Key Art Explorations",
"Storyboard Frame", "Restyle a Reference"), fill in a short form, and get
consistent, on-brand variations, without ever seeing a node graph, a sampler
name or a negative prompt.

> Demo GIF: `docs/demo.gif` (TODO: record against a real GPU)

## Why

ComfyUI is the most flexible way to build diffusion pipelines, and the
hardest to hand to a creative team. Every exposed knob is a way to get
inconsistent results, and every shared `.json` workflow drifts. This project
separates the two jobs:

| Who | Owns | Lives in |
|---|---|---|
| Creative technologist / engineer | The **workflow**: models, samplers, ControlNets, custom nodes | `workflows/*.json` (ComfyUI API format) |
| Creative lead + engineer | The **preset**: which 3 to 5 knobs a user may touch, wording, style options, guardrails | `presets/*.yaml` |
| Creatives | Their **intent**: subject, look, format, reference image | The web form |

One workflow can power many presets (`key-art` and `storyboard-frame` share a
graph), so engineering effort compounds.

## Features

- **Preset engine**: YAML presets bind form fields onto node inputs of a locked
  ComfyUI graph. Typed values (sliders become floats, format options become
  width and height), and prompt fragments hidden from the browser.
- **Validated at startup**: a preset that points at a missing node, input or
  option attribute fails at boot with a clear message, not at a user's first
  click.
- **Seed workflow for creatives**: N variations on consecutive seeds, "Use
  seed" to refine a variation you like, "Reuse settings" from history.
- **Guardrails**: a policy blocklist (`presets/_guardrails.yaml`) checked before
  anything reaches the GPU.
- **Custom ComfyUI node**: `StudioWatermark` stamps every output "INTERNAL
  DRAFT" so AI drafts can't be mistaken for approved art (`comfy_nodes/`).
- **Mock mode**: the whole app runs without a GPU (`MOCK_COMFY=1`), rendering
  labelled placeholders that show the exact prompt, seed and size the preset
  produced. This is useful for demos, front-end work and CI.
- **AWS deployment**: CDK stack with a GPU instance (Deep Learning AMI), a
  private S3 bucket for outputs with presigned URLs and a 30-day lifecycle, SSM
  access instead of SSH, and ComfyUI never exposed publicly.

## Architecture

```mermaid
flowchart LR
  U[Creative in browser] -->|form values| S[Studio API<br/>FastAPI]
  S -->|validate + guardrails| P[(presets/*.yaml)]
  S -->|bind params into graph| W[(workflows/*.json)]
  S -->|POST /prompt, poll /history| C[ComfyUI + studio custom nodes<br/>GPU]
  C -->|images| S
  S -->|save| B[(S3 / local disk)]
  U -->|presigned URL| B
```

## Quick start (no GPU needed)

```bash
# backend, mock mode
cd backend
uv sync
uv run uvicorn --factory app.main:create_app --reload --port 8000

# frontend (in another shell)
cd frontend
npm install
npm run dev            # http://localhost:5173 (proxies /api to :8000)
```

Or build the UI once (`npm run build`) and just open http://localhost:8000:
the API serves `frontend/dist` when it exists.

## Running against a real ComfyUI

1. Install ComfyUI and copy or symlink `comfy_nodes/studio_nodes` into
   `ComfyUI/custom_nodes/`.
2. Put `sd_xl_base_1.0.safetensors` in `ComfyUI/models/checkpoints/`.
3. Start ComfyUI, then the backend with `MOCK_COMFY=0 COMFY_URL=http://127.0.0.1:8188`.

Or on a GPU box: `docker compose up -d --build` (see `docker-compose.yml`).

## Deploying to AWS

```bash
cd infra && npm install
npx cdk deploy -c allowedCidr=<your-vpn-cidr> -c repoUrl=<this repo's git url>
# upload checkpoints to the ModelsBucket output under checkpoints/ before first boot
```

See the stack for what it creates: `infra/lib/studio-stack.ts`.

## Tests

```bash
cd backend && uv run pytest     # preset engine, API, ComfyUI client, watermark node
cd frontend && npm run build    # type-check + build
cd infra && npm run typecheck && npm run synth
```

The ComfyUI client is tested against a fake ComfyUI (`httpx.MockTransport`)
covering queued, running, done, execution errors (e.g. CUDA OOM), validation
errors and jobs lost on restart.

## Docs

- [User guide for creative teams](docs/USER_GUIDE.md)
- [Adding a preset (for engineers)](docs/ADDING_PRESETS.md)

## Roadmap

- [ ] ControlNet / IP-Adapter presets for character-consistent key art
- [ ] Video presets via FAL (image-to-video) next to the ComfyUI backend
- [ ] SQS queue + autoscaling GPU workers; DynamoDB job store
- [ ] SSO (Cognito / corporate IdP) and per-team preset visibility
- [ ] Websocket progress (`/ws`) instead of polling
