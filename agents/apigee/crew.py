"""
The Apigee crew — tools + wiring for a 4-agent pipeline.

Importing this module registers four tools with the harness. The pipeline
(pipelines/apigee_proxy.json) then declares four agents that use them:

  spec-analyst    → analyze_spec      reads a plain-English/JSON API spec
  policy-designer → (no tools)        pure judgment: which gateway policies?
  bundle-builder  → generate_bundle   renders the Apigee proxy XML bundle
  deployer        → apigee_import,    pushes to the (mock) management API
                    apigee_deploy

Note what the tools do and don't do: parsing, rendering, and API calls are
deterministic CODE. The agents only contribute decisions. When you later
switch FORGE_PROVIDER=anthropic, the decisions come from a real model but
flow through exactly the same tools, policies, and traces.
"""

import json
import re

from harness.tools import tool
from .bundle import build_bundle
from .mock_apigee import MockApigee

_apigee = MockApigee()


@tool
def analyze_spec(spec_text: str) -> dict:
    """Extract api_name, endpoints, auth style, and whether the backend is
    an AI/LLM service from an API spec (JSON or plain English)."""
    # Accept structured JSON specs directly.
    try:
        spec = json.loads(spec_text)
        return {
            "api_name": spec.get("name", "generated-api"),
            "endpoints": spec.get("endpoints", []),
            "auth": spec.get("auth", "apikey"),
            "ai_backend": bool(spec.get("ai_backend", False)),
            "target_url": spec.get("target_url", "https://mocktarget.apigee.net"),
        }
    except ValueError:
        pass

    # Otherwise do a transparent, rule-based reading of the prose.
    text = spec_text.lower()
    name_match = re.search(r"(?:called|named|for (?:the|an?)?)\s+([a-z][a-z0-9-]{2,30})", text)
    endpoints = re.findall(r"(?:get|post|put|delete)\s+(/[\w/{}-]*)", text)
    return {
        "api_name": (name_match.group(1).strip("-") if name_match else "generated-api"),
        "endpoints": sorted(set(endpoints)) or ["/"],
        "auth": "none" if "no auth" in text or "public" in text else "apikey",
        "ai_backend": any(w in text for w in ("llm", "model", "ai backend", "gemini", "claude", "vertex")),
        "target_url": "https://mocktarget.apigee.net",
    }


@tool
def generate_bundle(design_json: str, ctx: dict = None) -> dict:
    """Render an Apigee proxy bundle (XML files) from a policy design."""
    design = json.loads(design_json)
    files = build_bundle(design)
    # Stash the actual file contents in run state so the deployer's import
    # tool can reach them without pushing kilobytes of XML through the model.
    if ctx is not None:
        ctx["state"]["bundle_files"] = files
        ctx["state"]["api_name"] = design.get("api_name", "generated-api")
    return {
        "api_name": design.get("api_name", "generated-api"),
        "files": sorted(files.keys()),
        "policy_count": sum(1 for f in files if "/policies/" in f),
    }


@tool
def apigee_import(bundle_json: str, ctx: dict = None) -> dict:
    """Import the generated bundle into the (mock) Apigee organization."""
    info = json.loads(bundle_json)
    name = info.get("api_name") or (ctx or {}).get("state", {}).get("api_name", "generated-api")
    files = (ctx or {}).get("state", {}).get("bundle_files")
    if not files:
        # Deployer ran without a builder step — import a minimal bundle so
        # the failure mode is visible instead of mysterious.
        files = build_bundle({"api_name": name, "policies": []})
    return _apigee.import_proxy(name, files)


@tool
def apigee_deploy(proxy_name: str, revision: str, environment: str) -> dict:
    """Deploy an imported proxy revision to an environment (test/prod)."""
    return _apigee.deploy(proxy_name, int(revision), environment)
