"""
Tracing — observability designed in, not bolted on.

Every meaningful thing the harness does becomes an EVENT:
    run_started, step_started, policy, llm_call, tool_call, step_finished, ...

Two consumers of the same event stream:

1. HUMANS / DASHBOARDS — events are written as JSON Lines to runs/<id>.jsonl
   and shaped so they drop straight into GCP Cloud Logging as structured
   logs (see gcp_entry()). From there, log-based metrics feed Cloud
   Monitoring dashboards and alerts. One instrumentation, all backends.

2. THE DETERMINISM CHECK — digest() hashes the *logical* content of a run
   (excluding wall-clock timestamps, which always differ). If two runs of
   the same input produce the same digest, the runs were byte-identical
   in every decision they made. This turns "is my pipeline deterministic?"
   from a philosophy debate into a string comparison.
"""

import hashlib
import json
import os
import time
import uuid

# Fields excluded from the determinism digest — they legitimately vary
# between identical runs.
VOLATILE_FIELDS = {"ts", "wall_ms", "run_id"}


class Tracer:
    def __init__(self, run_id: str = None, out_dir: str = "runs"):
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.events = []
        self.out_dir = out_dir
        self._t0 = time.time()
        os.makedirs(out_dir, exist_ok=True)

    def event(self, event_type: str, **fields):
        evt = {
            "seq": len(self.events),
            "type": event_type,
            "ts": round(time.time(), 3),
            "wall_ms": round((time.time() - self._t0) * 1000, 1),
            "run_id": self.run_id,
        }
        evt.update(fields)
        self.events.append(evt)
        return evt

    # ---- determinism ----------------------------------------------------

    def digest(self) -> str:
        """Hash of the run with volatile fields stripped. Equal digests
        ⇒ logically identical runs."""
        stable = [
            {k: v for k, v in e.items() if k not in VOLATILE_FIELDS}
            for e in self.events
        ]
        blob = json.dumps(stable, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    # ---- persistence / export -------------------------------------------

    def flush(self) -> str:
        path = os.path.join(self.out_dir, self.run_id + ".jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for e in self.events:
                f.write(json.dumps(e) + "\n")
        return path

    def gcp_entry(self, evt: dict) -> dict:
        """Shape one event as a GCP Cloud Logging structured entry.

        On Cloud Run, printing this JSON to stdout is ALL you need — the
        logging agent parses it, `severity` drives log levels, and the
        `logging.googleapis.com/labels` become filterable labels you can
        build log-based metrics from (e.g. count of policy blocks/minute).
        """
        return {
            "severity": "WARNING" if evt["type"] in ("policy_violation", "error") else "INFO",
            "message": f"harness.{evt['type']}",
            "logging.googleapis.com/labels": {
                "run_id": self.run_id,
                "event_type": evt["type"],
            },
            "event": evt,
        }

    def summary(self) -> dict:
        counts = {}
        for e in self.events:
            counts[e["type"]] = counts.get(e["type"], 0) + 1
        return {
            "run_id": self.run_id,
            "events": len(self.events),
            "by_type": counts,
            "digest": self.digest(),
        }
