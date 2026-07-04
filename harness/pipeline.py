"""
Pipelines as data.

A pipeline is a JSON document, not code. This is what makes the drag-and-drop
Studio possible: the UI edits the same JSON the engine executes, so the
visual canvas and the code view can never drift apart — they're two views
of one artifact.

Shape:

{
  "name": "apigee_proxy",
  "policies": ["prompt_shield", "pii_redactor", "rate_limiter"],
  "steps": [
    {
      "id": "analyze",
      "role": "spec-analyst",                  ← who this agent is
      "system": "You analyze API specs...",    ← its instructions
      "tools": ["analyze_spec"],               ← abilities it may use
      "input": "$pipeline.input"               ← where its input comes from
    },
    { "id": "design", "role": "policy-designer", "input": "$analyze.output", ... }
  ]
}

`$stepid.output` references wire steps together — a tiny dataflow language.
"""

import json
import re
from typing import List, Optional


class Step:
    def __init__(self, id: str, role: str, system: str,
                 tools: Optional[List[str]] = None, input: str = "$pipeline.input"):
        self.id = id
        self.role = role
        self.system = system
        self.tools = tools or []
        self.input = input

    @classmethod
    def from_dict(cls, d: dict) -> "Step":
        return cls(
            id=d["id"], role=d["role"], system=d.get("system", ""),
            tools=d.get("tools", []), input=d.get("input", "$pipeline.input"),
        )

    def to_dict(self) -> dict:
        return {"id": self.id, "role": self.role, "system": self.system,
                "tools": self.tools, "input": self.input}


class Pipeline:
    def __init__(self, name: str, steps: List[Step],
                 policies: Optional[List[str]] = None):
        self.name = name
        self.steps = steps
        self.policies = policies if policies is not None else [
            "prompt_shield", "pii_redactor", "rate_limiter", "output_validator",
        ]

    @classmethod
    def from_dict(cls, d: dict) -> "Pipeline":
        return cls(
            name=d["name"],
            steps=[Step.from_dict(s) for s in d["steps"]],
            policies=d.get("policies"),
        )

    def to_dict(self) -> dict:
        return {"name": self.name, "policies": self.policies,
                "steps": [s.to_dict() for s in self.steps]}

    def resolve_input(self, step: Step, pipeline_input: str, outputs: dict) -> str:
        """Turn '$analyze.output' / '$pipeline.input' references into text."""
        ref = step.input.strip()
        m = re.fullmatch(r"\$([a-zA-Z0-9_-]+)\.(output|input)", ref)
        if not m:
            return ref  # literal text is allowed too
        source = m.group(1)
        if source == "pipeline":
            return pipeline_input
        if source not in outputs:
            raise ValueError(
                f"Step {step.id!r} references ${source}.output but "
                f"{source!r} has not run yet. Check step order."
            )
        return outputs[source]


def load_pipeline(path: str) -> Pipeline:
    with open(path, "r", encoding="utf-8") as f:
        return Pipeline.from_dict(json.load(f))
