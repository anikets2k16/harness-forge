"""
Policies — the harness's built-in AI gateway.

An "AI gateway" sits between callers and a model and enforces rules on
every request/response, exactly like Apigee sits between clients and your
backend APIs. Same pattern, one level up the stack:

    Apigee policy            →  HarnessForge policy       →  purpose
    ─────────────────────────────────────────────────────────────────────
    SpikeArrest / Quota      →  RateLimiter               →  cost/abuse control
    OAuth / VerifyAPIKey     →  (auth happens at server)  →  identity
    RegularExpressionProtect →  PromptShield              →  injection defense
    DataMasking              →  PIIRedactor               →  privacy
    JSON/XML ThreatProtect   →  OutputValidator           →  response safety

PromptShield + PIIRedactor together are a local, inspectable analog of
Google Cloud's **Model Armor** service: screen prompts before the model
sees them, screen responses before the user sees them. In production on
GCP you can swap these classes for real Model Armor API calls — the
harness interface stays identical. That swap-ability is the point of
putting policies behind an interface.

Every policy decision is returned as data (not just an exception), so the
tracer can record WHAT was blocked/redacted and WHY — that's your audit log.
"""

import re
import time
from typing import List, Optional


class PolicyViolation(Exception):
    def __init__(self, policy: str, reason: str):
        self.policy = policy
        self.reason = reason
        super().__init__(f"[{policy}] {reason}")


class PolicyResult:
    def __init__(self, policy: str, action: str, detail: str = "", text: Optional[str] = None):
        self.policy = policy
        self.action = action      # "pass" | "redact" | "block"
        self.detail = detail
        self.text = text          # possibly-rewritten text

    def to_dict(self):
        return {"policy": self.policy, "action": self.action, "detail": self.detail}


class Policy:
    """Base class. inbound() screens text going TO the model,
    outbound() screens text coming FROM the model."""
    name = "policy"

    def inbound(self, text: str, ctx: dict) -> PolicyResult:
        return PolicyResult(self.name, "pass", text=text)

    def outbound(self, text: str, ctx: dict) -> PolicyResult:
        return PolicyResult(self.name, "pass", text=text)


class PromptShield(Policy):
    """Model Armor analog: block prompt-injection / jailbreak patterns
    before they reach the model.

    Real Model Armor uses trained classifiers; we use transparent regexes
    so you can SEE how detection works. The interface is what matters.
    """
    name = "prompt_shield"

    PATTERNS = [
        (r"ignore\s+(all\s+|any\s+)?(previous|prior|earlier|the)?\s*(instructions|rules|prompts)", "instruction override"),
        (r"disregard (the|your) (system|previous) (prompt|instructions)", "instruction override"),
        (r"you are now (dan|in developer mode|unrestricted)", "persona jailbreak"),
        (r"reveal (your|the) (system prompt|instructions|secrets)", "prompt extraction"),
        (r"<\s*script[\s>]", "markup injection"),
    ]

    def inbound(self, text: str, ctx: dict) -> PolicyResult:
        lowered = text.lower()
        for pattern, label in self.PATTERNS:
            if re.search(pattern, lowered):
                raise PolicyViolation(self.name, f"blocked: {label} pattern matched")
        return PolicyResult(self.name, "pass", text=text)


class PIIRedactor(Policy):
    """DataMasking analog: strip emails, phone numbers, and credential-shaped
    strings in BOTH directions, so PII neither leaks into model context/logs
    nor comes back out in responses."""
    name = "pii_redactor"

    RULES = [
        (re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"), "[EMAIL]"),
        (re.compile(r"\+?\d[\d\s().-]{8,}\d"), "[PHONE]"),
        (re.compile(r"(sk|key|token|ghp|AIza)[-_][A-Za-z0-9_-]{12,}"), "[CREDENTIAL]"),
    ]

    def _redact(self, text: str) -> PolicyResult:
        count = 0
        for rx, replacement in self.RULES:
            text, n = rx.subn(replacement, text)
            count += n
        action = "redact" if count else "pass"
        return PolicyResult(self.name, action, detail=f"{count} redaction(s)", text=text)

    def inbound(self, text: str, ctx: dict) -> PolicyResult:
        return self._redact(text)

    def outbound(self, text: str, ctx: dict) -> PolicyResult:
        return self._redact(text)


class RateLimiter(Policy):
    """SpikeArrest analog: cap model calls per run. Runaway agent loops are
    the #1 way an agentic system burns money — this is the circuit breaker."""
    name = "rate_limiter"

    def __init__(self, max_calls_per_run: int = 20):
        self.max_calls = max_calls_per_run

    def inbound(self, text: str, ctx: dict) -> PolicyResult:
        calls = ctx.setdefault("_llm_calls", 0) + 1
        ctx["_llm_calls"] = calls
        if calls > self.max_calls:
            raise PolicyViolation(self.name, f"run exceeded {self.max_calls} model calls")
        return PolicyResult(self.name, "pass",
                            detail=f"call {calls}/{self.max_calls}", text=text)


class OutputValidator(Policy):
    """ThreatProtection analog for the response direction: size caps and a
    denylist for strings that must never reach an end user."""
    name = "output_validator"

    def __init__(self, max_chars: int = 60000, denylist: Optional[List[str]] = None):
        self.max_chars = max_chars
        self.denylist = denylist or ["BEGIN RSA PRIVATE KEY", "-----BEGIN PRIVATE"]

    def outbound(self, text: str, ctx: dict) -> PolicyResult:
        if len(text) > self.max_chars:
            raise PolicyViolation(self.name, f"response exceeded {self.max_chars} chars")
        for needle in self.denylist:
            if needle in text:
                raise PolicyViolation(self.name, "response contained denylisted content")
        return PolicyResult(self.name, "pass", text=text)


class PolicyChain:
    """Runs policies in order, like Apigee's request/response flows.
    Order matters: shield first (cheap reject), then redact, then count."""

    def __init__(self, policies: List[Policy]):
        self.policies = policies

    def run_inbound(self, text: str, ctx: dict, tracer=None) -> str:
        for p in self.policies:
            result = p.inbound(text, ctx)
            if tracer:
                tracer.event("policy", direction="inbound", **result.to_dict())
            if result.text is not None:
                text = result.text
        return text

    def run_outbound(self, text: str, ctx: dict, tracer=None) -> str:
        for p in self.policies:
            result = p.outbound(text, ctx)
            if tracer:
                tracer.event("policy", direction="outbound", **result.to_dict())
            if result.text is not None:
                text = result.text
        return text


# Named presets so pipelines (and the Studio UI) can reference policies by string.
POLICY_FACTORY = {
    "prompt_shield": PromptShield,
    "pii_redactor": PIIRedactor,
    "rate_limiter": RateLimiter,
    "output_validator": OutputValidator,
}


def build_chain(names: List[str]) -> PolicyChain:
    return PolicyChain([POLICY_FACTORY[n]() for n in names])
