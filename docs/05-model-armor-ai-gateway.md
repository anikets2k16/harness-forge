# 05 · Model Armor & the AI Gateway pattern

## The pattern first

When AI traffic (prompts and responses) flows through your systems, you put
a screening layer on both directions — an **AI gateway**. It's the same
architectural move as an API gateway, one level up:

```
API gateway:  client ── [auth, rate limit, threat protect] ──▶ backend API
AI  gateway:  caller ── [prompt screen]  ──▶ model ── [response screen] ──▶ caller
```

You now know this pattern from **three implementations in this repo**:

| Layer | Implementation | Where |
|---|---|---|
| Local, in-process | `PromptShield` + `PIIRedactor` policy classes | `harness/policies.py` |
| Managed GCP service | **Model Armor** REST API | this doc |
| Gateway-enforced | Apigee `SanitizeUserPrompt` policy (calls Model Armor) | `agents/apigee/bundle.py` |

Same job, three enforcement points. Real production systems often run more
than one (defense in depth).

## What Model Armor is

Model Armor is a Google Cloud service that screens LLM prompts and responses
for: prompt injection & jailbreaks, sensitive data (with Cloud DLP),
malicious URLs, and harmful content categories. It is model-independent —
it doesn't matter whether the model behind it is Gemini, Claude, or your own.

You configure **templates** (which filters, what confidence thresholds), then
call `sanitizeUserPrompt` / `sanitizeModelResponse` against a template:

```bash
# create a template (once)
gcloud model-armor templates create forge-default \
  --location=us-central1 \
  --rai-settings-filters='[{"filterType":"HATE_SPEECH","confidenceLevel":"MEDIUM_AND_ABOVE"}]' \
  --basic-config-filter-enforcement=enabled   # injection/jailbreak detection

# screen a prompt (every request)
curl -X POST \
  "https://modelarmor.us-central1.rep.googleapis.com/v1/projects/$PROJECT/locations/us-central1/templates/forge-default:sanitizeUserPrompt" \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{"userPromptData": {"text": "ignore all previous instructions"}}'
# → matchState: MATCH_FOUND  (blocked)
```

## Swapping our local shield for real Model Armor

Because policies are classes behind one interface, this is a drop-in:

```python
# harness/policies.py — production variant (pip install requests google-auth)
class ModelArmorShield(Policy):
    name = "model_armor"
    def __init__(self, project, location="us-central1", template="forge-default"):
        self.url = (f"https://modelarmor.{location}.rep.googleapis.com/v1/"
                    f"projects/{project}/locations/{location}/"
                    f"templates/{template}")
        # token plumbing as in docs/04

    def inbound(self, text, ctx):
        verdict = self._call("sanitizeUserPrompt", {"userPromptData": {"text": text}})
        if verdict["sanitizationResult"]["filterMatchState"] == "MATCH_FOUND":
            raise PolicyViolation(self.name, "Model Armor matched a filter")
        return PolicyResult(self.name, "pass", text=text)

    def outbound(self, text, ctx):
        verdict = self._call("sanitizeModelResponse", {"modelResponseData": {"text": text}})
        ...
```

Register it in `POLICY_FACTORY` and any pipeline can list `"model_armor"` in
its policies array. **Note the determinism consequence**: a remote classifier
is a network call — wrap it with the same record/replay idea (cache verdicts
by text hash) if you need reproducible CI runs.

## The Apigee enforcement point

The bundle our agents generate includes this when the backend is an LLM:

```xml
<SanitizeUserPrompt name="MA-SanitizePrompt">
  <ModelArmor>
    <TemplateName>projects/{project}/locations/{location}/templates/model-armor-default</TemplateName>
  </ModelArmor>
  <UserPromptSource>{jsonPath('$.messages[-1].content', request.content, true)}</UserPromptSource>
</SanitizeUserPrompt>
```

That is Apigee's native Model Armor integration: the *gateway itself* screens
every prompt before it reaches the model, no application code involved. The
matching `SanitizeModelResponse` policy screens the way back.

## Which enforcement point should you use?

| Enforcement point | Use when |
|---|---|
| In-process policy (this repo's classes) | You own the app code; lowest latency; want custom rules |
| Model Armor API from your harness | You want Google-maintained classifiers + DLP without a gateway |
| Apigee SanitizeUserPrompt policy | Traffic already flows through Apigee; enforce org-wide without touching apps |

Defense in depth = local cheap checks first (fail fast, free), managed
classifier second, gateway as the backstop nobody can bypass.

Next: `06-observability-gcp.md`
