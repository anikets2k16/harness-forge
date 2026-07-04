"""
HarnessForge — a small, readable LLM harness you can learn from.

A "harness" is everything AROUND the model that turns raw text generation
into reliable software:

    user input
        │
        ▼
    ┌─────────── HARNESS ────────────────────────────────┐
    │  policies (inbound)  →  provider (the LLM)         │
    │        ▲                    │                      │
    │        │                    ▼                      │
    │  tracer/observability   tool calls → tool registry │
    │        │                    │                      │
    │        │                    ▼                      │
    │  policies (outbound) ←  final answer               │
    └────────────────────────────────────────────────────┘
        │
        ▼
    deterministic, audited output

Modules (read them in this order to learn):
    1. providers.py  — how we talk to a model (mock + real Claude)
    2. cache.py      — the replay cache that makes runs deterministic
    3. tools.py      — how agents get abilities beyond text
    4. policies.py   — the "AI gateway": guardrails on every request
    5. trace.py      — observability: every event recorded + hashable
    6. pipeline.py   — pipelines as data (what the Studio UI generates)
    7. engine.py     — the loop that ties it all together
"""

from .engine import Engine, RunResult
from .pipeline import Pipeline, Step, load_pipeline
from .providers import MockProvider, AnthropicProvider, get_provider
from .cache import ReplayCache
from .tools import tool, ToolRegistry, default_registry
from .policies import (
    Policy, PolicyChain, PolicyViolation,
    PromptShield, PIIRedactor, RateLimiter, OutputValidator,
)
from .trace import Tracer

__version__ = "0.1.0"
