"""
Providers — the ONLY place the harness touches a model.

Everything else (engine, policies, tools, tracing) is model-agnostic.
Swap the provider and nothing else changes. That boundary is what makes
the system testable, portable, and deterministic.

Two providers ship out of the box:

  MockProvider      — a fully deterministic "model" that behaves like a
                      competent agent for the Apigee scenario. No network,
                      no API key, same output every single time. This is
                      what makes local dev + CI free and reproducible.

  AnthropicProvider — real Claude (claude-opus-4-8) via the official SDK.
                      First run records into the ReplayCache; every run
                      after that replays deterministically from disk.

The neutral message format used between engine and provider:

  {"role": "user",      "content": "..."}
  {"role": "assistant", "content": "...", "tool_calls": [{"id","name","args"}]}
  {"role": "tool",      "call_id": "...", "name": "...", "content": "<result json>"}

Providers translate this to/from their own wire format.
"""

import hashlib
import json
import os
import re
from typing import Optional

from .cache import ReplayCache


class Provider:
    name = "provider"

    def complete(self, request: dict) -> dict:
        """request  = {model, system, messages, tools}
        response = {"text": str, "tool_calls": [{"id","name","args"}]}"""
        raise NotImplementedError


class CachedProvider(Provider):
    """Decorator-pattern wrapper: any provider + ReplayCache = determinism.

    The cache key is the full request (model, system, messages, tools), so
    any change to the conversation produces a fresh call, while identical
    conversations always replay identically.
    """

    def __init__(self, inner: Provider, cache: Optional[ReplayCache] = None):
        self.inner = inner
        self.cache = cache or ReplayCache()
        self.name = f"cached({inner.name})"

    def complete(self, request: dict) -> dict:
        cached = self.cache.get_response(request)
        if cached is not None:
            return cached
        response = self.inner.complete(request)
        self.cache.put(request, response)
        return response


def _stable_hash(text: str) -> int:
    """Deterministic across processes — unlike Python's built-in hash(),
    which is randomized per process (PYTHONHASHSEED)."""
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:8], 16)


class MockProvider(Provider):
    """A scripted, deterministic stand-in for an LLM.

    It reads the agent's role from the system prompt ("[ROLE:x]" marker)
    and follows the same decision pattern a real agent would:
    look at the conversation → if work remains, call a tool → once tool
    results are in, write a final answer derived from them.

    Because every output is a pure function of the conversation, the whole
    pipeline is reproducible without any network access. This is also how
    you unit-test harnesses in real production systems.
    """
    name = "mock"

    def complete(self, request: dict) -> dict:
        role = self._role(request.get("system", ""))
        messages = request["messages"]
        tools = request.get("tools", [])
        tool_results = [m for m in messages if m["role"] == "tool"]
        user_input = next((m["content"] for m in messages if m["role"] == "user"), "")
        call_id = f"call_{len(messages):03d}"

        handler = {
            "spec-analyst": self._spec_analyst,
            "policy-designer": self._policy_designer,
            "bundle-builder": self._bundle_builder,
            "deployer": self._deployer,
        }.get(role, self._generic)
        return handler(user_input, tool_results, tools, call_id)

    @staticmethod
    def _role(system: str) -> str:
        m = re.search(r"\[ROLE:([a-z-]+)\]", system)
        return m.group(1) if m else "generic"

    @staticmethod
    def _tool_call(call_id, name, args):
        return {"text": "", "tool_calls": [{"id": call_id, "name": name, "args": args}]}

    @staticmethod
    def _last_result(tool_results):
        return json.loads(tool_results[-1]["content"])

    # ---- role behaviors --------------------------------------------------

    def _spec_analyst(self, user_input, tool_results, tools, call_id):
        if not tool_results and "analyze_spec" in tools:
            return self._tool_call(call_id, "analyze_spec", {"spec_text": user_input})
        analysis = self._last_result(tool_results)
        return {"text": json.dumps(analysis, sort_keys=True), "tool_calls": []}

    def _policy_designer(self, user_input, tool_results, tools, call_id):
        # Derive a policy design deterministically from the analysis.
        try:
            analysis = json.loads(user_input)
        except (ValueError, TypeError):
            analysis = {"api_name": "api", "endpoints": [], "auth": "apikey"}
        n_endpoints = max(1, len(analysis.get("endpoints", [])))
        design = {
            "api_name": analysis.get("api_name", "api"),
            "policies": [
                {"type": "SpikeArrest", "rate": f"{min(30 * n_endpoints, 120)}ps",
                 "why": f"{n_endpoints} endpoint(s); protect the backend from bursts"},
                {"type": "Quota", "limit": 10000, "interval": "1", "timeUnit": "day",
                 "why": "per-app daily budget for cost control"},
                {"type": "VerifyAPIKey", "why": "spec requires authenticated callers"}
                if analysis.get("auth", "apikey") != "none" else None,
                {"type": "SanitizeUserPrompt", "template": "model-armor-default",
                 "why": "AI-facing route: screen prompts/responses with Model Armor"}
                if analysis.get("ai_backend") else None,
                {"type": "CORS", "why": "browser clients allowed"},
            ],
        }
        design["policies"] = [p for p in design["policies"] if p]
        return {"text": json.dumps(design, sort_keys=True), "tool_calls": []}

    def _bundle_builder(self, user_input, tool_results, tools, call_id):
        if not tool_results and "generate_bundle" in tools:
            return self._tool_call(call_id, "generate_bundle", {"design_json": user_input})
        result = self._last_result(tool_results)
        return {"text": json.dumps(result, sort_keys=True), "tool_calls": []}

    def _deployer(self, user_input, tool_results, tools, call_id):
        if not tool_results and "apigee_import" in tools:
            return self._tool_call(call_id, "apigee_import", {"bundle_json": user_input})
        if len(tool_results) == 1 and "apigee_deploy" in tools:
            imported = self._last_result(tool_results)
            return self._tool_call(call_id, "apigee_deploy", {
                "proxy_name": imported["proxy_name"],
                "revision": imported["revision"],
                "environment": "test",
            })
        deployed = self._last_result(tool_results)
        return {"text": json.dumps({"status": "deployed", **deployed}, sort_keys=True),
                "tool_calls": []}

    def _generic(self, user_input, tool_results, tools, call_id):
        h = _stable_hash(user_input) % 3
        opener = ["Summary:", "Result:", "Analysis:"][h]
        return {"text": f"{opener} {user_input[:400]}", "tool_calls": []}


class AnthropicProvider(Provider):
    """Real Claude. Requires `pip install anthropic` and either
    ANTHROPIC_API_KEY set or an `ant auth login` profile.

    Notes for learners:
      * claude-opus-4-8 does not accept temperature — determinism comes
        from the ReplayCache wrapper, not from sampling params. This is
        the more honest approach anyway: even temperature=0 never
        guaranteed identical outputs.
      * Our loose tool metadata is converted into the JSON-Schema format
        the Messages API expects.
    """
    name = "anthropic"
    MODEL = "claude-opus-4-8"

    def __init__(self, model: str = None):
        import anthropic  # deferred so the mock path needs no install
        self.client = anthropic.Anthropic()
        self.model = model or self.MODEL

    def complete(self, request: dict) -> dict:
        tools = [
            {
                "name": t["name"],
                "description": t["description"],
                "input_schema": {
                    "type": "object",
                    "properties": {p: {"type": "string"} for p in t["params"]},
                    "required": t["params"],
                },
            }
            for t in request.get("tool_schemas", [])
        ]
        messages = self._to_anthropic(request["messages"])
        kwargs = dict(
            model=self.model,
            max_tokens=16000,
            system=request.get("system", ""),
            messages=messages,
        )
        if tools:
            kwargs["tools"] = tools
        response = self.client.messages.create(**kwargs)

        text_parts, tool_calls = [], []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append({"id": block.id, "name": block.name,
                                   "args": dict(block.input)})
        return {"text": "\n".join(text_parts), "tool_calls": tool_calls}

    @staticmethod
    def _to_anthropic(messages: list) -> list:
        """Translate the neutral format into Messages API content blocks."""
        out = []
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            elif m["role"] == "assistant":
                content = []
                if m.get("content"):
                    content.append({"type": "text", "text": m["content"]})
                for tc in m.get("tool_calls", []):
                    content.append({"type": "tool_use", "id": tc["id"],
                                    "name": tc["name"], "input": tc["args"]})
                out.append({"role": "assistant", "content": content or m.get("content", "")})
            elif m["role"] == "tool":
                out.append({"role": "user", "content": [{
                    "type": "tool_result",
                    "tool_use_id": m["call_id"],
                    "content": m["content"],
                }]})
        return out


def get_provider(name: str = None, cached: bool = True) -> Provider:
    """Factory: pick a provider by name or FORGE_PROVIDER env var.
    Defaults to the mock — you should never need a key or network just
    to learn or develop."""
    name = name or os.environ.get("FORGE_PROVIDER", "mock")
    inner = AnthropicProvider() if name == "anthropic" else MockProvider()
    return CachedProvider(inner) if cached else inner
