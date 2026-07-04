"""
HarnessForge dev server — Python standard library only.

    python3 server.py            → http://localhost:8787

Why stdlib and not FastAPI/Flask? So there is literally nothing to install
to learn. When you productionize (docs/07), you can keep this file — it's
a real WSGI-free HTTP server — or lift the /api handlers into FastAPI in
about 20 lines. The API surface is intentionally tiny:

    GET  /api/pipelines           list bundled pipelines
    POST /api/run                 {"pipeline": <name|object>, "input": str,
                                   "provider": "mock"|"anthropic"}
    GET  /api/runs                past run summaries
    GET  /api/runs/<id>           full event trace for one run
    everything else               static files from studio/
"""

import json
import os
import sys
import traceback
from http.server import HTTPServer, SimpleHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harness import Engine, Pipeline, Tracer, load_pipeline
from harness.providers import get_provider
import agents.apigee  # noqa: F401 — registers the Apigee tools

ROOT = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.join(ROOT, "studio")
PIPELINES = os.path.join(ROOT, "pipelines")
RUNS = os.path.join(ROOT, "runs")
PORT = int(os.environ.get("PORT", "8787"))


def list_pipelines():
    out = []
    for fname in sorted(os.listdir(PIPELINES)):
        if fname.endswith(".json"):
            with open(os.path.join(PIPELINES, fname)) as f:
                out.append(json.load(f))
    return out


def run_pipeline(body: dict) -> dict:
    spec = body.get("pipeline", "apigee_proxy")
    if isinstance(spec, str):
        pipeline = load_pipeline(os.path.join(PIPELINES, spec + ".json"))
    else:
        pipeline = Pipeline.from_dict(spec)

    provider = get_provider(body.get("provider", "mock"))
    tracer = Tracer(out_dir=RUNS)
    engine = Engine(provider=provider, tracer=tracer)
    result = engine.run(pipeline, body.get("input", ""))

    # Ship the full trace back so the Studio can render a timeline.
    return {
        "result": result.to_dict(),
        "trace": tracer.events,
        "summary": tracer.summary(),
    }


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=STUDIO, **kwargs)

    def log_message(self, fmt, *args):
        # Structured logs on stdout — Cloud Logging parses these directly.
        print(json.dumps({"severity": "INFO",
                          "message": fmt % args,
                          "component": "http"}))

    def _send_json(self, payload, status=200):
        blob = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(blob)))
        self.end_headers()
        self.wfile.write(blob)

    def do_GET(self):
        if self.path == "/api/pipelines":
            return self._send_json(list_pipelines())
        if self.path == "/api/runs":
            runs = []
            if os.path.isdir(RUNS):
                for fname in sorted(os.listdir(RUNS), reverse=True)[:50]:
                    runs.append(fname.replace(".jsonl", ""))
            return self._send_json(runs)
        if self.path.startswith("/api/runs/"):
            run_id = os.path.basename(self.path)
            path = os.path.join(RUNS, run_id + ".jsonl")
            if not os.path.exists(path):
                return self._send_json({"error": "not found"}, 404)
            with open(path) as f:
                events = [json.loads(line) for line in f]
            return self._send_json(events)
        return super().do_GET()

    def do_POST(self):
        if self.path != "/api/run":
            return self._send_json({"error": "unknown endpoint"}, 404)
        length = int(self.headers.get("Content-Length", "0"))
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            return self._send_json(run_pipeline(body))
        except Exception as e:  # surfaced to the UI, never a silent 500
            traceback.print_exc()
            return self._send_json({"error": str(e)}, 400)


if __name__ == "__main__":
    print(f"HarnessForge Studio → http://localhost:{PORT}")
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
