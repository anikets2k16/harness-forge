"""
A local mock of the Apigee Management API.

Why mock it? Three reasons that generalize to ALL agent engineering:
  1. LEARN SAFELY  — agents that deploy infrastructure are scary to learn
                     on. The mock lets you watch the full lifecycle with
                     zero blast radius.
  2. DETERMINISM   — real APIs return timestamps, generated IDs, eventual
                     consistency. The mock is a pure function of its inputs.
  3. TESTABILITY   — CI can run the whole pipeline with no credentials.

The interface mirrors the real endpoints, so swapping in production is a
1:1 method mapping (docs/07 shows the real calls):

  import_proxy() → POST /v1/organizations/{org}/apis?action=import
  deploy()       → POST .../environments/{env}/apis/{api}/revisions/{rev}/deployments
  list_proxies() → GET  /v1/organizations/{org}/apis

Everything is written under .apigee_local/ so you can open and inspect the
exact bundle an agent produced — your "organization" is a folder.
"""

import json
import os


class MockApigee:
    def __init__(self, org_dir: str = ".apigee_local"):
        self.org_dir = org_dir
        os.makedirs(org_dir, exist_ok=True)

    # -- helpers -----------------------------------------------------------

    def _proxy_dir(self, name: str) -> str:
        return os.path.join(self.org_dir, "apis", name)

    def _meta_path(self, name: str) -> str:
        return os.path.join(self._proxy_dir(name), "meta.json")

    def _meta(self, name: str) -> dict:
        path = self._meta_path(name)
        if os.path.exists(path):
            with open(path) as f:
                return json.load(f)
        return {"name": name, "revisions": [], "deployments": {}}

    def _save_meta(self, name: str, meta: dict):
        with open(self._meta_path(name), "w") as f:
            json.dump(meta, f, indent=2, sort_keys=True)

    # -- "management API" --------------------------------------------------

    def import_proxy(self, name: str, files: dict) -> dict:
        """files: {relative_path: xml_content} — an exploded proxy bundle."""
        meta = self._meta(name)
        revision = len(meta["revisions"]) + 1
        rev_dir = os.path.join(self._proxy_dir(name), f"rev-{revision}")
        for rel_path, content in sorted(files.items()):
            full = os.path.join(rev_dir, rel_path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(content)
        meta["revisions"].append(revision)
        self._save_meta(name, meta)
        return {"proxy_name": name, "revision": revision,
                "files": sorted(files.keys())}

    def deploy(self, name: str, revision: int, environment: str) -> dict:
        meta = self._meta(name)
        if revision not in meta["revisions"]:
            raise ValueError(f"Revision {revision} of {name!r} was never imported")
        meta["deployments"][environment] = revision
        self._save_meta(name, meta)
        return {"proxy_name": name, "revision": revision,
                "environment": environment, "state": "DEPLOYED"}

    def list_proxies(self) -> list:
        apis_dir = os.path.join(self.org_dir, "apis")
        if not os.path.isdir(apis_dir):
            return []
        return [self._meta(n) for n in sorted(os.listdir(apis_dir))]
