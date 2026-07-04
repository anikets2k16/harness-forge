# 04 · The Apigee mission — APIs, proxies, and gateways from zero

*New to API management? Start at the top. Already an Apigee user? Skip to
"What the agents generate".*

## APIs and gateways in three paragraphs

An **API** is a contract for programs to talk to each other: *send a GET to
`/forecast?city=pune`, receive JSON weather back.* Companies expose dozens to
thousands of these.

Putting every API directly on the internet means re-implementing security,
rate limiting, key management, logging, and versioning in every single
service. Instead you put an **API gateway** in front of all of them — one
front door where those concerns are handled once, as configuration.

**Apigee** is Google Cloud's API gateway product. Its unit of configuration
is the **API proxy**: a package that says "traffic arriving at this base
path passes through these policies, then goes to that backend."

## Anatomy of an Apigee proxy (what our agents build)

```
apiproxy/
  weather-api.xml            manifest (name, description)
  proxies/default.xml        ProxyEndpoint — the CLIENT side:
                               <BasePath>/v1/weather-api</BasePath>
                               PreFlow request steps  = policy order IN
                               PreFlow response steps = policy order OUT
  targets/default.xml        TargetEndpoint — the BACKEND side (target URL)
  policies/
    SA-RateLimit.xml         SpikeArrest  — burst protection ("30ps")
    Q-DailyQuota.xml         Quota        — per-key daily budget
    VK-VerifyKey.xml         VerifyAPIKey — authentication
    MA-SanitizePrompt.xml    SanitizeUserPrompt — Model Armor (see doc 05)
    C-CORS.xml               CORS         — browser access rules
```

Run the pipeline once, then open `.apigee_local/apis/weather-api/rev-1/` and
read every one of these files — the agents just wrote them for you.

## The four agents, mapped to a real API team

| Agent | Human equivalent | Input → Output |
|---|---|---|
| spec-analyst | The intake engineer | prose/JSON spec → structured facts |
| policy-designer | The gateway architect | facts → policy list with values + rationale |
| bundle-builder | The config author | design → `apiproxy/**` XML files |
| deployer | The release engineer | bundle → imported revision → deployed to `test` |

The important design choice: **the model never writes XML.** The designer
outputs a JSON *decision* ("SpikeArrest at 60ps because 2 endpoints");
`agents/apigee/bundle.py` renders it with templates. Deterministic rendering,
judgment-only prompting.

## From mock to real Apigee

`MockApigee` mirrors the real management API 1:1:

| Mock method | Real Apigee call |
|---|---|
| `import_proxy(name, files)` | `POST https://apigee.googleapis.com/v1/organizations/{org}/apis?action=import&name={name}` (zipped bundle body) |
| `deploy(name, rev, env)` | `POST .../environments/{env}/apis/{name}/revisions/{rev}/deployments` |
| `list_proxies()` | `GET .../organizations/{org}/apis` |

To go real: create a `RealApigee` class with those three methods using
`google-auth` for a bearer token, and swap the `_apigee` instance in
`agents/apigee/crew.py`. Nothing else in the system changes — that's the
payoff of putting the boundary behind tools.

```python
# sketch of the real client (needs: pip install google-auth requests)
import google.auth, google.auth.transport.requests, requests, io, zipfile

class RealApigee:
    def __init__(self, org):
        self.org = org
        creds, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"])
        creds.refresh(google.auth.transport.requests.Request())
        self.headers = {"Authorization": f"Bearer {creds.token}"}

    def import_proxy(self, name, files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for path, content in files.items():
                z.writestr(path, content)
        r = requests.post(
            f"https://apigee.googleapis.com/v1/organizations/{self.org}/apis",
            params={"action": "import", "name": name},
            headers=self.headers, data=buf.getvalue())
        r.raise_for_status()
        return {"proxy_name": name, "revision": int(r.json()["revision"]),
                "files": sorted(files)}
```

**Do this only after** the deterministic mock run looks exactly right —
that's the whole workflow this project teaches: prove the run, then point it
at production.

Next: `05-model-armor-ai-gateway.md`
