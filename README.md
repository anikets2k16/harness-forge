# ⚡ HarnessForge

**A learn-by-building LLM harness: deterministic agent pipelines, a drag-and-drop
studio that stays synced with real code, and a production path to Google Cloud.**

Built as a hands-on course in **harness engineering** — the discipline of
building everything *around* a model (tools, guardrails, tracing, replay,
deployment) that turns raw text generation into trustworthy software.

```
studio (drag & drop) ⇄ pipeline JSON ⇄ Python — three views of ONE artifact
                              │
                              ▼
   input → [policy gateway] → engine loop ⇄ tools → [policy gateway] → output
                              │
                     tracer → digest (determinism proof) + GCP-shaped logs
```

## Quick start (zero installs, zero API keys)

```bash
python3 server.py
# → open http://localhost:8787          (landing page)
# → open http://localhost:8787/studio.html   (the builder)
```

Press **▶ Run** in the Studio. Four agents will analyze an API spec, design
gateway policies, generate a real Apigee proxy bundle (XML), and deploy it to
a local mock of the Apigee management API. Inspect the result in
`.apigee_local/`. Run it again — the digest in the green banner is identical.
That's the whole thesis.

```bash
python3 -m tests.test_determinism   # proof, as a test suite
```

## What's inside

| Path | What it is |
|---|---|
| `harness/` | The harness engine — 7 small, heavily-commented files. **Read them in the order listed in `harness/__init__.py`.** |
| `agents/apigee/` | The example mission: 4 agents that ship Apigee API proxies (mocked management API, real bundle XML, Model Armor policy included) |
| `pipelines/` | Pipelines as JSON — what the Studio edits and the engine runs |
| `studio/` | Landing page + drag-and-drop builder (vanilla HTML/CSS/JS, no build step) |
| `docs/` | The learning path, `00` (non-technical) → `07` (production) |
| `gcp/` | Dockerfile, Cloud Build pipeline (tests as a deploy gate), Cloud Monitoring dashboard |
| `tests/` | Determinism + policy tests |
| `server.py` | Stdlib-only dev server with the `/api/run` endpoint |

## The three big ideas

1. **Determinism via record & replay.** A content-addressed cache
   (`harness/cache.py`) makes every pipeline a pure function; a trace digest
   (`harness/trace.py`) proves two runs were identical. `temperature=0` was
   never enough — this is.
2. **The model proposes, the harness disposes.** Agents emit tool *requests*;
   the harness validates, gates, executes, and records them
   (`harness/engine.py`, `harness/tools.py`).
3. **Gateway thinking, twice.** Apigee policies protect APIs; harness
   policies (`PromptShield`, `PIIRedactor`, `RateLimiter`) protect AI traffic —
   the local analog of Google Cloud **Model Armor**, which the generated
   proxies also enforce via `SanitizeUserPrompt`.

## Using a real model

```bash
pip install anthropic
export ANTHROPIC_API_KEY=sk-ant-...
FORGE_PROVIDER=anthropic python3 server.py     # claude-opus-4-8 + replay cache
```

First run records; later runs replay deterministically from `.forge_cache/`.

## Learning path

| Doc | For | Topic |
|---|---|---|
| [00-START-HERE](docs/00-START-HERE.md) | everyone (no code) | what a harness is and why |
| [01-harness-engineering](docs/01-harness-engineering.md) | builders | the 5 responsibilities + exercises |
| [02-determinism](docs/02-determinism.md) | builders | record/replay, digests, the bug bestiary |
| [03-agents-tools-policies](docs/03-agents-tools-policies.md) | builders | the agent loop demystified |
| [04-apigee-example](docs/04-apigee-example.md) | API folks | proxies, bundles, mock→real swap |
| [05-model-armor-ai-gateway](docs/05-model-armor-ai-gateway.md) | API/security folks | Model Armor at 3 enforcement points |
| [06-observability-gcp](docs/06-observability-gcp.md) | ops | Cloud Logging → metrics → dashboards → alerts |
| [07-production-deploy](docs/07-production-deploy.md) | ops | Cloud Run, IAM, hardening, extensions |

## Extending it (it's a platform, not a demo)

- Register a new `@tool`, drop a Custom Agent on the canvas, type the tool's
  name — you've extended the platform without touching the engine.
- New provider (Vertex/Gemini): subclass `Provider`, ~40 lines.
- New guardrail: subclass `Policy`, add one entry to `POLICY_FACTORY`.
- New mission: new tools + a new pipeline JSON. The Studio and engine are
  domain-agnostic.

---
*Python 3.9+ · standard library only · real-model + GCP integrations optional*
