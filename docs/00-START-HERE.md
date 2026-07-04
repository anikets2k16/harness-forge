# Start Here — HarnessForge explained with zero code

*This page is written for anyone: managers, teammates from non-technical
backgrounds, or you on day one. No programming knowledge needed.*

## The problem in one paragraph

AI models like Claude or Gemini are brilliant but unpredictable: ask the same
question twice and you may get two different answers. That's fine for chat.
It is **not** fine when the AI is doing real work — like configuring the
gateway that all your company's API traffic flows through. For real work you
need the AI system to be **repeatable** (same input → same result), **safe**
(bad inputs get stopped), and **auditable** (you can see exactly what happened
and why).

## The solution: a harness

Think of a Formula 1 car. The engine is powerful but useless and dangerous on
its own. The chassis, brakes, telemetry, and pit crew are what turn raw power
into race wins. In AI systems:

| Formula 1 | AI system | In this project |
|---|---|---|
| Engine | The AI model | `MockProvider` / Claude |
| Brakes & traction control | Guardrail policies | `PromptShield`, `PIIRedactor`, `RateLimiter` |
| Steering & pedals | Tools the AI may use | `analyze_spec`, `apigee_deploy`, … |
| Telemetry | Tracing & dashboards | the trace log + GCP monitoring |
| The rulebook | The pipeline definition | the JSON you build in the Studio |

The **harness** is everything except the engine. Building harnesses well is
called **harness engineering**, and it's what this project teaches.

## What the demo actually does

We give a team of four AI "agents" a plain-English description of an API
(e.g. *"a weather API with two endpoints, key-protected, backed by an AI
model"*). The agents then:

1. **Analyst** — reads the description and extracts the facts.
2. **Architect** — decides which protections the API gateway needs
   (rate limits, API keys, AI-safety screening).
3. **Builder** — generates the actual gateway configuration files.
4. **Deployer** — installs them into a (simulated) Apigee gateway.

Every run of this process produces the *identical* result — provably, via a
fingerprint (a "digest") computed over every decision made. And every prompt
passes through safety screening first, the same way Google Cloud's **Model
Armor** service screens AI traffic in production.

## Why "deterministic" matters so much

If you can't reproduce a result, you can't test it, review it, roll it back,
or explain it to an auditor. HarnessForge makes AI runs reproducible with a
simple trick: the first time the AI answers a question, we **record** the
answer; every later run **replays** the recording. Same input, same answer,
forever. (Details for the curious: `02-determinism.md`.)

## How to explore (no terminal needed)

Someone runs one command (`python3 server.py`) and sends you a link:

- **The landing page** explains the system visually.
- **The Studio** lets you drag agents onto a canvas, press **Run**, and watch
  every decision appear in a live timeline — including the moments where a
  guardrail screened an input.

## Where to go next

| You are… | Read next |
|---|---|
| Non-technical, curious | You're done! Try the Studio. |
| Learning to code AI systems | `01-harness-engineering.md` and onward, in order |
| An API/gateway person | `04-apigee-example.md`, `05-model-armor-ai-gateway.md` |
| Ops/SRE minded | `06-observability-gcp.md`, `07-production-deploy.md` |
