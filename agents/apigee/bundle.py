"""
Apigee proxy bundle generator.

An Apigee "API proxy" is a zip of XML files with a fixed layout:

    apiproxy/
      weather-api.xml            ← proxy manifest
      proxies/default.xml        ← ProxyEndpoint: how CLIENTS reach you
                                    (base path + request/response flows
                                     that attach policies in order)
      targets/default.xml        ← TargetEndpoint: how YOU reach the backend
      policies/*.xml             ← one file per policy

The agents don't hand-write XML — the model DESIGNS (which policies, what
rates, why) and this deterministic code RENDERS. That division of labor is
a core harness pattern: let the model make judgment calls, let plain code
do the mechanical work. Judgment is where models add value; rendering is
where they add typos.

Note SanitizeUserPrompt / SanitizeModelResponse: these are Apigee's real
policy types for Google Cloud Model Armor. When a proxy fronts an LLM
backend, these policies send each prompt/response to Model Armor for
screening (injection, PII, unsafe content) before it goes through — the
managed-cloud version of the PromptShield/PIIRedactor classes in
harness/policies.py.
"""

POLICY_TEMPLATES = {
    "SpikeArrest": """<?xml version="1.0" encoding="UTF-8"?>
<SpikeArrest name="SA-RateLimit">
  <DisplayName>Spike Arrest</DisplayName>
  <Rate>{rate}</Rate>
  <UseEffectiveCount>true</UseEffectiveCount>
</SpikeArrest>
""",
    "Quota": """<?xml version="1.0" encoding="UTF-8"?>
<Quota name="Q-DailyQuota">
  <DisplayName>Daily Quota</DisplayName>
  <Allow count="{limit}"/>
  <Interval>{interval}</Interval>
  <TimeUnit>{timeUnit}</TimeUnit>
  <Identifier ref="request.header.x-api-key"/>
  <Distributed>true</Distributed>
  <Synchronous>false</Synchronous>
</Quota>
""",
    "VerifyAPIKey": """<?xml version="1.0" encoding="UTF-8"?>
<VerifyAPIKey name="VK-VerifyKey">
  <DisplayName>Verify API Key</DisplayName>
  <APIKey ref="request.header.x-api-key"/>
</VerifyAPIKey>
""",
    "SanitizeUserPrompt": """<?xml version="1.0" encoding="UTF-8"?>
<SanitizeUserPrompt async="false" continueOnError="false" enabled="true" name="MA-SanitizePrompt">
  <DisplayName>Model Armor - Sanitize User Prompt</DisplayName>
  <ModelArmor>
    <TemplateName>projects/{{project}}/locations/{{location}}/templates/{template}</TemplateName>
  </ModelArmor>
  <UserPromptSource>{{jsonPath('$.messages[-1].content', request.content, true)}}</UserPromptSource>
</SanitizeUserPrompt>
""",
    "SanitizeModelResponse": """<?xml version="1.0" encoding="UTF-8"?>
<SanitizeModelResponse async="false" continueOnError="false" enabled="true" name="MA-SanitizeResponse">
  <DisplayName>Model Armor - Sanitize Model Response</DisplayName>
  <ModelArmor>
    <TemplateName>projects/{{project}}/locations/{{location}}/templates/{template}</TemplateName>
  </ModelArmor>
</SanitizeModelResponse>
""",
    "CORS": """<?xml version="1.0" encoding="UTF-8"?>
<CORS name="C-CORS">
  <DisplayName>CORS</DisplayName>
  <AllowOrigins>*</AllowOrigins>
  <AllowMethods>GET, POST, PUT, DELETE, OPTIONS</AllowMethods>
  <AllowHeaders>origin, x-requested-with, accept, content-type, x-api-key</AllowHeaders>
  <MaxAge>3628800</MaxAge>
</CORS>
""",
}

# Which policy name each type renders as, and where it attaches.
POLICY_META = {
    "SpikeArrest":           ("SA-RateLimit",       "request"),
    "Quota":                 ("Q-DailyQuota",       "request"),
    "VerifyAPIKey":          ("VK-VerifyKey",       "request"),
    "SanitizeUserPrompt":    ("MA-SanitizePrompt",  "request"),
    "SanitizeModelResponse": ("MA-SanitizeResponse","response"),
    "CORS":                  ("C-CORS",             "request"),
}


def build_bundle(design: dict) -> dict:
    """design (from the policy-designer agent):
        {"api_name": "weather-api",
         "policies": [{"type": "SpikeArrest", "rate": "30ps", "why": ...}, ...],
         "base_path": "/v1/weather",           (optional)
         "target_url": "https://backend..."}   (optional)

    Returns {relative_path: xml_content} — the exploded bundle.
    """
    name = design.get("api_name", "generated-api")
    base_path = design.get("base_path", f"/v1/{name}")
    target_url = design.get("target_url", "https://mocktarget.apigee.net")

    files = {}
    request_steps, response_steps = [], []

    for policy in design.get("policies", []):
        ptype = policy["type"]
        if ptype not in POLICY_TEMPLATES:
            continue  # unknown types are skipped, never guessed
        policy_name, flow = POLICY_META[ptype]
        xml = POLICY_TEMPLATES[ptype].format(**{
            "rate": policy.get("rate", "30ps"),
            "limit": policy.get("limit", 10000),
            "interval": policy.get("interval", "1"),
            "timeUnit": policy.get("timeUnit", "day"),
            "template": policy.get("template", "model-armor-default"),
        })
        files[f"apiproxy/policies/{policy_name}.xml"] = xml
        step = f"        <Step><Name>{policy_name}</Name></Step>"
        (request_steps if flow == "request" else response_steps).append(step)

    files[f"apiproxy/{name}.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<APIProxy name="{name}">\n'
        f'  <DisplayName>{name}</DisplayName>\n'
        f'  <Description>Generated by HarnessForge agents</Description>\n'
        '</APIProxy>\n'
    )

    files["apiproxy/proxies/default.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ProxyEndpoint name="default">\n'
        '  <PreFlow name="PreFlow">\n'
        '    <Request>\n' + "\n".join(request_steps) + '\n    </Request>\n'
        '    <Response>\n' + "\n".join(response_steps) + '\n    </Response>\n'
        '  </PreFlow>\n'
        '  <HTTPProxyConnection>\n'
        f'    <BasePath>{base_path}</BasePath>\n'
        '  </HTTPProxyConnection>\n'
        '  <RouteRule name="default">\n'
        '    <TargetEndpoint>default</TargetEndpoint>\n'
        '  </RouteRule>\n'
        '</ProxyEndpoint>\n'
    )

    files["apiproxy/targets/default.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<TargetEndpoint name="default">\n'
        '  <HTTPTargetConnection>\n'
        f'    <URL>{target_url}</URL>\n'
        '  </HTTPTargetConnection>\n'
        '</TargetEndpoint>\n'
    )

    return files
