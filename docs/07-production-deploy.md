# 07 · Productionizing — local → Cloud Run, mock → real

## The promotion ladder

```
Stage 0  laptop, MockProvider            free, offline, deterministic   ← you are here
Stage 1  laptop, AnthropicProvider       real model + replay cache
Stage 2  Cloud Run, mock integrations    the harness in prod shape, still zero blast radius
Stage 3  Cloud Run, real Apigee + Model Armor + real model
```

Promote one axis at a time. Never jump from 0 to 3.

## Stage 1: real model, still deterministic

```bash
pip install anthropic
export ANTHROPIC_API_KEY=...        # or `ant auth login`
FORGE_PROVIDER=anthropic python3 server.py
```

First run records into `.forge_cache/`; every rerun replays. Commit the cache
for runs you've reviewed — they are now regression tests: if a prompt change
alters behavior, the cache misses and CI notices.

## Stage 2: containerize

`gcp/Dockerfile` is intentionally boring — stdlib app, slim base, non-root:

```bash
# local check
docker build -t harness-forge -f gcp/Dockerfile .
docker run -p 8787:8787 harness-forge

# ship it (Cloud Build → Artifact Registry → Cloud Run)
gcloud builds submit --config gcp/cloudbuild.yaml
```

`cloudbuild.yaml` runs the determinism tests **before** building the image —
a failing digest check fails the deploy. That's determinism earning rent.

Cloud Run specifics that matter here:
- **Stateless containers.** `runs/`, `.forge_cache/`, `.apigee_local/` are
  ephemeral in a container. For persistence: mount a GCS bucket
  (Cloud Run volume mounts) or accept that prod caches are per-revision.
- **Concurrency.** The stdlib server is single-threaded; set
  `--concurrency=1` and scale out with instances, or swap in FastAPI/uvicorn
  when you need more (the /api handlers port over almost line-for-line).
- Logs land in Cloud Logging automatically (doc 06).

## Stage 3: real integrations — the swap checklist

| Mock (learning) | Real (production) | Change surface |
|---|---|---|
| `MockProvider` | `AnthropicProvider` (or a Vertex AI provider you write) | env var `FORGE_PROVIDER` |
| `MockApigee` | `RealApigee` (docs/04 sketch) | one instance in `agents/apigee/crew.py` |
| `PromptShield`/`PIIRedactor` | `ModelArmorShield` (docs/05) | `POLICY_FACTORY` entry + pipeline `policies` list |
| local `runs/*.jsonl` | Cloud Logging + dashboard (docs/06) | none — same events |

Each swap is one seam, because every integration lives behind an interface.
When you design your own systems, this is the property to copy.

### IAM for stage 3 (least privilege)

Give the Cloud Run service account only:
- `roles/apigee.apiAdminV2` (import/deploy proxies)
- `roles/modelarmor.user` (call sanitize endpoints)
- `roles/logging.logWriter` (usually present by default)

And gate the *deployer agent's* real deploy tool behind an environment
allowlist — e.g. tools refuse `environment="prod"` unless
`FORGE_ALLOW_PROD=1`. Agents get capabilities; the harness keeps the keys.

## Hardening checklist before real traffic

- [ ] Auth on the server endpoints (Cloud Run's built-in IAM auth, or IAP)
- [ ] `RateLimiter` limits tuned to your budget; alert on the cost metric
- [ ] `OutputValidator` denylist extended for your org's secrets patterns
- [ ] Determinism tests + a golden-run digest in CI
- [ ] A human approval step between `build` and `deploy` for prod
      environments (the pipeline is data — insert a step that requires a
      signed input to proceed)
- [ ] Rollback story: Apigee keeps every imported revision; redeploying
      revision N-1 is one management-API call

## Extending the platform (this is yours now)

- **New mission**: write tools + a pipeline JSON for BigQuery report
  generation, Terraform review, or incident summarization. The Studio picks
  up any tools you register.
- **New provider**: subclass `Provider` for Vertex AI/Gemini — ~40 lines.
- **Human-in-the-loop**: add an `approval` policy that pauses the run and
  waits for `POST /api/approve/<run_id>`.
- **Training/evals**: because runs are deterministic and traces are
  structured, you can build an eval set from `runs/*.jsonl` — replay,
  perturb inputs, diff digests.
