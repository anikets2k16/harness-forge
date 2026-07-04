"""
The Engine — the loop that turns a model into an agent.

Read this file slowly; it is the whole trick. An "agentic AI agent" is
nothing more mystical than this loop:

    for each step in the pipeline:
        input  = output of an earlier step (dataflow)
        input  = inbound policies(input)          ← gateway screening
        repeat (bounded!):
            response = provider.complete(conversation)
            if response asks for tools:
                run each tool, append results     ← the agent "acting"
            else:
                break                             ← the agent is done
        output = outbound policies(final text)    ← gateway screening
        record everything in the tracer

Boundedness is non-negotiable: MAX_ROUNDS caps the model↔tool loop and the
RateLimiter policy caps total model calls. Unbounded agent loops are how
systems melt down.
"""

import json
from typing import Optional

from .pipeline import Pipeline
from .policies import PolicyChain, PolicyViolation, build_chain
from .providers import Provider, get_provider
from .tools import ToolRegistry, ToolError, default_registry
from .trace import Tracer

MAX_ROUNDS = 6  # model↔tool exchanges allowed per step


class RunResult:
    def __init__(self, run_id: str, ok: bool, outputs: dict,
                 final_output: str, digest: str, error: str = None):
        self.run_id = run_id
        self.ok = ok
        self.outputs = outputs          # step_id -> output text
        self.final_output = final_output
        self.digest = digest            # determinism fingerprint
        self.error = error

    def to_dict(self):
        return {
            "run_id": self.run_id, "ok": self.ok, "outputs": self.outputs,
            "final_output": self.final_output, "digest": self.digest,
            "error": self.error,
        }


class Engine:
    def __init__(self, provider: Optional[Provider] = None,
                 registry: Optional[ToolRegistry] = None,
                 tracer: Optional[Tracer] = None):
        self.provider = provider or get_provider()
        self.registry = registry or default_registry
        self.tracer = tracer or Tracer()

    def run(self, pipeline: Pipeline, pipeline_input: str) -> RunResult:
        t = self.tracer
        policies = build_chain(pipeline.policies)
        ctx = {"run_id": t.run_id, "state": {}}  # shared scratch space for tools
        outputs = {}

        t.event("run_started", pipeline=pipeline.name,
                policies=pipeline.policies, provider=self.provider.name)
        try:
            for step in pipeline.steps:
                raw_input = pipeline.resolve_input(step, pipeline_input, outputs)
                outputs[step.id] = self._run_step(step, raw_input, policies, ctx)
            final = outputs[pipeline.steps[-1].id] if pipeline.steps else ""
            t.event("run_finished", ok=True)
            t.flush()
            return RunResult(t.run_id, True, outputs, final, t.digest())

        except PolicyViolation as v:
            t.event("policy_violation", policy=v.policy, reason=v.reason)
            t.event("run_finished", ok=False)
            t.flush()
            return RunResult(t.run_id, False, outputs, "", t.digest(),
                             error=f"Policy '{v.policy}' stopped the run: {v.reason}")

    def _run_step(self, step, raw_input: str, policies: PolicyChain, ctx: dict) -> str:
        t = self.tracer
        t.event("step_started", step=step.id, role=step.role)

        # 1. Gateway screening on the way IN.
        safe_input = policies.run_inbound(raw_input, ctx, tracer=t)

        # 2. The agent loop: converse until the model stops asking for tools.
        messages = [{"role": "user", "content": safe_input}]
        available = [name for name in step.tools if name in self.registry.names()]
        tool_schemas = [s for s in self.registry.schema() if s["name"] in available]

        final_text = ""
        for round_no in range(MAX_ROUNDS):
            request = {
                "model": "pipeline",
                "system": f"[ROLE:{step.role}] {step.system}",
                "messages": messages,
                "tools": available,
                "tool_schemas": tool_schemas,
            }
            response = self.provider.complete(request)
            t.event("llm_call", step=step.id, round=round_no,
                    tool_calls=[c["name"] for c in response["tool_calls"]],
                    text_chars=len(response["text"]))

            messages.append({"role": "assistant", "content": response["text"],
                             "tool_calls": response["tool_calls"]})

            if not response["tool_calls"]:
                final_text = response["text"]
                break

            # 3. Execute what the model asked for — the harness disposes.
            for call in response["tool_calls"]:
                try:
                    result = self.registry.execute(call["name"], call["args"], ctx)
                    payload = json.dumps(result, sort_keys=True, default=str)
                    t.event("tool_call", step=step.id, tool=call["name"], ok=True)
                except ToolError as e:
                    payload = json.dumps({"error": str(e)})
                    t.event("tool_call", step=step.id, tool=call["name"],
                            ok=False, error=str(e))
                messages.append({"role": "tool", "call_id": call["id"],
                                 "name": call["name"], "content": payload})
        else:
            t.event("max_rounds_hit", step=step.id)
            final_text = response["text"] or "(step exhausted its tool budget)"

        # 4. Gateway screening on the way OUT.
        safe_output = policies.run_outbound(final_text, ctx, tracer=t)
        t.event("step_finished", step=step.id, output_chars=len(safe_output))
        return safe_output
