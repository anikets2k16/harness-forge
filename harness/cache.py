"""
Replay cache — the heart of determinism.

LLMs are probabilistic: the same prompt can produce different answers.
That's unacceptable when you're deploying API proxies — you want the run
you tested to be the run that ships.

The trick: content-addressed caching.
  key   = sha256(model + prompt + params)     ← everything that affects output
  value = the model's response

First run  ("record"): call the real model, store the response.
Later runs ("replay"): same inputs → same key → same stored response.
The pipeline becomes a pure function: input → output, byte-for-byte.

This is the same idea behind VCR cassettes in testing, Bazel build caches,
and Nix — applied to LLM calls.
"""

import hashlib
import json
import os
from typing import Any, Optional


def canonical(obj: Any) -> str:
    """Serialize deterministically: sorted keys, no whitespace drift.

    json.dumps with unsorted keys is a classic silent nondeterminism bug —
    dict order can vary across processes, which would change the hash of
    identical logical content.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def content_key(obj: Any) -> str:
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


class ReplayCache:
    """A tiny file-backed key/value store. One JSON file per cached call.

    Files live in .forge_cache/ — commit them to git and your teammates
    (and your CI) replay the exact same model outputs you recorded.
    """

    def __init__(self, cache_dir: str = ".forge_cache"):
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)
        self.hits = 0
        self.misses = 0

    def _path(self, key: str) -> str:
        return os.path.join(self.cache_dir, key + ".json")

    def get(self, request: Any) -> Optional[dict]:
        path = self._path(content_key(request))
        if os.path.exists(path):
            self.hits += 1
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        self.misses += 1
        return None

    def put(self, request: Any, response: dict) -> None:
        path = self._path(content_key(request))
        with open(path, "w", encoding="utf-8") as f:
            # Store the request too, so cache files are self-describing
            # and auditable ("what prompt produced this?").
            json.dump({"request": request, "response": response}, f,
                      indent=2, sort_keys=True)

    def get_response(self, request: Any) -> Optional[dict]:
        entry = self.get(request)
        return entry["response"] if entry else None
