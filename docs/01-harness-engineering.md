# 01 · Harness Engineering — the discipline

## Definition

**Harness engineering** is designing and building the software *around* an
LLM so that its raw text generation becomes reliable, safe, observable
behavior. The model proposes; the harness disposes.

```
              ┌──────────────── THE HARNESS ────────────────┐
 user input → │ policies → engine loop ⇄ tools → policies   │ → output
              │              │                              │
              │           tracer (records everything)      │
              └─────────────────────────────────────────────┘
```

## The five responsibilities (and the file that owns each)

| # | Responsibility | Question it answers | File |
|---|---|---|---|
| 1 | **Provider boundary** | How do we talk to a model, swappably? | `harness/providers.py` |
| 2 | **Capability control** | What can the model *do* beyond text? | `harness/tools.py` |
| 3 | **Policy enforcement** | What is never allowed in or out? | `harness/policies.py` |
| 4 | **Orchestration** | In what order, with what limits? | `harness/engine.py` |
| 5 | **Observability** | What happened, exactly, and can we prove it? | `harness/trace.py` |

Read them in that order — each is under 200 lines and heavily commented.

## The single most important idea

> **The model proposes actions. The harness validates, gates, executes,
> and records them.**

When the Deployer agent "deploys a proxy", the model never touches Apigee.
It emits a *request* — `{"name": "apigee_deploy", "args": {...}}` — and the
harness decides what happens next. Because of this split:

- You can cap what any agent can ever do (allowlist of tools per step).
- You can test agents against mocks (our `MockApigee`).
- You can log every action for audit (the tracer sees every tool call).
- A prompt injection can, at worst, *request* something — the harness's
  rules still apply.

## Why this beats prompt engineering for production

A prompt improves the *average* behavior of a run. A harness bounds the
*worst case*:

| Failure mode | Prompt fix | Harness fix |
|---|---|---|
| Model loops forever calling tools | "please be efficient" 🤞 | `MAX_ROUNDS` + `RateLimiter` — hard stop |
| PII leaks into logs | "don't repeat emails" 🤞 | `PIIRedactor` rewrites text before the model or logs see it |
| Injection hijacks the agent | "ignore malicious input" 🤞 | `PromptShield` blocks the request entirely |
| Output differs run-to-run | temperature=0 (never sufficient) | `ReplayCache` — byte-identical replay |

## Exercises (do these — they're the actual learning)

1. **Add a tool.** Write `@tool def lint_bundle(...)` in
   `agents/apigee/crew.py` that checks the generated XML for a `<BasePath>`.
   Add it to the builder step in the Studio and watch it appear in the trace.
2. **Add a policy.** Create a `ProfanityFilter(Policy)` in
   `harness/policies.py`, register it in `POLICY_FACTORY`, add its chip in
   `studio/studio.js` (`ALL_POLICIES`). One string in three files — notice
   how the pieces connect.
3. **Break determinism on purpose.** Add `time.time()` into a tool's return
   value, run the test suite, and watch `test_two_runs_identical` fail.
   Now you know exactly what the digest protects you from.

Next: `02-determinism.md`
