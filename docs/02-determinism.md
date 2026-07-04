# 02 · Determinism — same input, same output, provably

## Why LLM systems are nondeterministic

1. **Sampling** — models pick tokens probabilistically. (And note: on the
   newest Claude models, `temperature` isn't even an accepted parameter —
   and even `temperature=0` never guaranteed identical outputs anyway.)
2. **Infrastructure** — batching, hardware, and model updates on the
   provider side can shift outputs between calls.
3. **Your own code** — unsorted dict serialization, timestamps, random IDs,
   set iteration order. These bite more often than the model does.

## The HarnessForge answer: record & replay

```
first run  ("record"):  request ──▶ model ──▶ response
                            │                    │
                            └── sha256(request) ─┴──▶ .forge_cache/<key>.json

later runs ("replay"):  request ──▶ sha256 ──▶ cache hit ──▶ same response
```

- The cache key covers **everything that could change the output**: system
  prompt, full conversation, tool list. Change any byte → new key → fresh call.
- Cache files are human-readable JSON containing both request and response —
  audit them, diff them, commit them to git so CI replays your exact runs.
- The `MockProvider` goes further: it's *computed* determinism (a pure
  function of the conversation), so you don't even need a first recording.

See `harness/cache.py` — it's 70 lines.

## Proving it: the trace digest

Claiming determinism is easy; proving it is a string comparison. Every event
the harness records (policy decisions, LLM calls, tool calls, outputs) is
hashed — minus wall-clock fields — into one digest:

```python
r1 = engine.run(pipeline, spec)
r2 = engine.run(pipeline, spec)
assert r1.digest == r2.digest      # ← tests/test_determinism.py does this
```

Equal digests mean the two runs made **identical decisions at every step**,
not just similar-looking final answers.

## The nondeterminism bug bestiary (memorize these)

| Bug | Symptom | Fix in this repo |
|---|---|---|
| `json.dumps(d)` without `sort_keys` | hash flaps randomly | `cache.canonical()` sorts keys |
| Python's `hash()` | differs per process | `_stable_hash()` uses sha256 |
| `time.time()` in logic | never replays | timestamps live only in volatile trace fields |
| `uuid4()` in prompts | every request unique | run_id excluded from digest; never in prompts |
| iterating a `set` | order varies | we sort everything before iterating |
| retry-on-error paths | different call counts | errors are values (`is_error` results), not retries |

## What determinism does NOT mean

- **Not frozen forever**: change the input spec or a system prompt and you
  *should* get a different (new, again-deterministic) result.
- **Not correctness**: a deterministic pipeline can be deterministically
  wrong. Determinism buys you *testability* — write asserts on outputs
  (see `test_pipeline_deploys_proxy`) and now wrongness can't hide.
- **Not a substitute for review**: it makes review *possible* — the run you
  approve is the run that ships.

Next: `03-agents-tools-policies.md`
