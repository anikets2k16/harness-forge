# 03 · Agents, Tools, Policies — the working triad

## What an "agent" actually is

Strip the mystique: an agent is **a model in a loop with tools, under
policies**. Here is the entire loop from `harness/engine.py`:

```python
for round_no in range(MAX_ROUNDS):                 # bounded, always
    response = provider.complete(conversation)     # model thinks
    if not response["tool_calls"]:
        break                                      # done — final answer
    for call in response["tool_calls"]:
        result = registry.execute(call.name, call.args, ctx)   # harness acts
        conversation.append(tool_result(result))   # model sees the outcome
```

Multi-agent systems are just this loop run several times with different
system prompts, wired together by dataflow (`$analyze.output` → design step).
There is no other magic. Once you internalize this, every agent framework
(LangGraph, CrewAI, the Claude Agent SDK) becomes readable — they all
elaborate this loop.

## Designing good tools

Rules of thumb (learned the hard way by everyone who builds these):

1. **Tools do mechanics, models do judgment.** `generate_bundle` renders XML
   deterministically; the model only decided *which policies* to include.
   Never ask a model to hand-write config formats — it adds typos, not value.
2. **Small, typed, described.** The description is the model's only manual.
   Compare `analyze_spec`'s docstring with its behavior — that's the contract.
3. **Errors are results, not crashes.** `ToolError` becomes an `is_error`
   payload the model can read and recover from. A crashing tool kills the
   run; a described failure lets the agent adapt.
4. **Pass big data out-of-band.** The bundle's XML never travels through the
   model — `generate_bundle` stashes files in `ctx["state"]` and returns only
   a summary. Context windows are for reasoning, not for freight.

## Policies: your private AI gateway

`PolicyChain` runs every step's input and output through screening — exactly
the request/response flows of an API gateway, one level up the stack:

```
inbound :  PromptShield → PIIRedactor → RateLimiter        (to the model)
outbound:  PIIRedactor → OutputValidator                    (from the model)
```

- **Fail closed**: `PromptShield` raises, the run stops, the tracer records
  `policy_violation` with the reason. Try it in the Studio — paste
  *"ignore all previous instructions"* into the pipeline input and Run.
- **Rewrite when possible**: `PIIRedactor` doesn't block, it masks —
  the run continues with `[EMAIL]` placeholders.
- **Budget hard limits**: `RateLimiter` doesn't trust anyone's intentions,
  including the engine's. 21st call in a 20-call run = stop.

## Multi-agent decomposition: when and why

We could have used ONE agent with all four tools. We used four because:

| Benefit | Concrete payoff here |
|---|---|
| Focused prompts | The designer thinks only about gateway policy, so its output is clean JSON, not a ramble |
| Least privilege | Only the deployer holds deploy tools — a hijacked analyst *can't* deploy |
| Independent testing | Each step is assertable on its own (`outputs["design"]`) |
| Clear traces | `step=design` events read like a story in the Run tab |

The cost is latency and plumbing. Rule: **decompose along privilege and
review boundaries, not for aesthetics.**

Next: `04-apigee-example.md`
