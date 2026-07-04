"""
Tools — how agents act on the world.

A model can only emit text. A TOOL is a plain function the harness executes
on the model's behalf when the model asks for it. The model says
"call apigee_import with these args"; the HARNESS decides whether to allow
it, runs it, and feeds the result back.

This split is the single most important idea in agent engineering:
  - the model PROPOSES actions
  - the harness DISPOSES (validates, gates, executes, records)

That's why "harness engineering" matters more than prompt engineering for
production systems: the harness is where safety, auditability, and
determinism live.
"""

import inspect
from typing import Any, Callable, Dict


class ToolError(Exception):
    """Raised by a tool. The engine converts it to an is_error result the
    model can see and recover from, rather than crashing the run."""


class ToolRegistry:
    """Maps tool names → functions, plus the metadata (schema) the model
    needs to know how to call them."""

    def __init__(self):
        self._tools: Dict[str, dict] = {}

    def register(self, fn: Callable, name: str = None, description: str = None):
        tool_name = name or fn.__name__
        sig = inspect.signature(fn)
        params = [p for p in sig.parameters if p != "ctx"]
        self._tools[tool_name] = {
            "fn": fn,
            "name": tool_name,
            "description": description or (fn.__doc__ or "").strip(),
            "params": params,
        }
        return fn

    def schema(self) -> list:
        """What we show the model: names, descriptions, parameters.
        (With a real provider this becomes the `tools` array of the API call.)"""
        return [
            {"name": t["name"], "description": t["description"], "params": t["params"]}
            for t in self._tools.values()
        ]

    def names(self):
        return list(self._tools.keys())

    def execute(self, name: str, args: dict, ctx: dict) -> Any:
        if name not in self._tools:
            raise ToolError(f"Unknown tool: {name!r}. Available: {self.names()}")
        fn = self._tools[name]["fn"]
        # Pass the run context (trace id, shared state) if the tool wants it.
        if "ctx" in inspect.signature(fn).parameters:
            return fn(ctx=ctx, **args)
        return fn(**args)


# A module-level default registry so example agents can just use @tool.
default_registry = ToolRegistry()


def tool(fn: Callable = None, *, name: str = None, description: str = None):
    """Decorator: @tool turns a function into a registered agent ability.

        @tool
        def analyze_spec(spec: dict) -> dict:
            \"\"\"Extract endpoints and auth needs from an API spec.\"\"\"
            ...
    """
    def wrap(f):
        return default_registry.register(f, name=name, description=description)
    if fn is not None:
        return wrap(fn)
    return wrap
