# 06 · Observability — from local trace to GCP dashboards

## The principle: one event stream, many consumers

The harness emits one stream of structured events (`harness/trace.py`).
Everything else is a *view* of that stream:

```
tracer.events ──┬──▶ Studio "RUN" tab            (live debugging)
                ├──▶ runs/<id>.jsonl             (local audit files)
                ├──▶ digest()                    (determinism proof)
                └──▶ stdout as structured JSON   (GCP Cloud Logging → metrics → dashboards → alerts)
```

Never instrument twice. If a fact matters, make it an event; every consumer
gets it for free.

## Event vocabulary

| type | meaning | fields to know |
|---|---|---|
| `run_started` / `run_finished` | pipeline lifecycle | `pipeline`, `ok` |
| `step_started` / `step_finished` | one agent's turn | `step`, `role`, `output_chars` |
| `llm_call` | one model invocation | `round`, `tool_calls`, `text_chars` |
| `tool_call` | harness executed a tool | `tool`, `ok`, `error` |
| `policy` | a screening decision | `policy`, `action` (pass/redact), `direction` |
| `policy_violation` | a policy stopped the run | `policy`, `reason` |

## How GCP ingestion works (the honest, simple version)

On **Cloud Run**, anything you print to stdout as a JSON object becomes a
structured log entry automatically — no agents, no client libraries:

```json
{"severity": "WARNING", "message": "harness.policy_violation",
 "logging.googleapis.com/labels": {"run_id": "1324c5", "event_type": "policy_violation"},
 "event": {"policy": "prompt_shield", "reason": "blocked: instruction override"}}
```

`Tracer.gcp_entry()` produces exactly this shape. The special keys:
- `severity` → log level in Logs Explorer.
- `logging.googleapis.com/labels` → indexed labels you can filter and,
  crucially, build **log-based metrics** on.

## Log-based metrics → the numbers that matter

Create counters from the event stream (Console: Logging → Log-based metrics,
or `gcloud`):

```bash
gcloud logging metrics create harness_policy_violations \
  --description="Guardrail blocks per minute" \
  --log-filter='labels.event_type="policy_violation"'

gcloud logging metrics create harness_llm_calls \
  --description="Model invocations (cost proxy)" \
  --log-filter='labels.event_type="llm_call"'

gcloud logging metrics create harness_tool_failures \
  --log-filter='labels.event_type="tool_call" AND jsonPayload.event.ok=false'
```

## The dashboard

`gcp/monitoring-dashboard.json` is an importable Cloud Monitoring dashboard
with four panels: run volume, policy violations, LLM call rate, tool
failures.

```bash
gcloud monitoring dashboards create \
  --config-from-file=gcp/monitoring-dashboard.json
```

## Alerts worth having (and why these four)

| Alert | Condition | Why this one |
|---|---|---|
| Guardrails under fire | `policy_violations > 5/min` | Either you're being probed or a prompt regressed — both need eyes |
| Cost runaway | `llm_calls` rate 3× its 1-hour baseline | Agent loops fail as *spend*, not errors |
| Tool breakage | any `tool_failures` sustained 5 min | Tools are your integration points; failures mean a downstream API changed |
| Silence | no `run_finished` for N minutes (if scheduled) | Absence of evidence is an incident too |

## Apigee's own telemetry (the other half)

Once proxies are deployed for real, Apigee emits per-proxy metrics
(latency, error rate, policy hits) into the same Cloud Monitoring project —
resource type `apigee.googleapis.com/Proxy*`. Add those widgets next to the
harness widgets and you can see the whole story on one screen: the agents
that *built* the gateway config and the gateway *running* it.

## Cloud Trace (when you outgrow logs)

When runs get long, export spans instead of/alongside log lines: one span
per step, child spans per llm_call/tool_call, `run_id` as the trace
attribute. The event stream already has everything a span needs
(`wall_ms` = duration). OpenTelemetry's GCP exporter is the standard path;
the mapping is mechanical because the tracer was designed with span-shaped
events from day one.

Next: `07-production-deploy.md`
