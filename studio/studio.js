/* ============================================================
   HarnessForge Studio — drag-and-drop pipeline builder.

   The core idea (read this before the code):

     canvas nodes  ──serialize──▶  pipeline JSON  ──POST /api/run──▶ engine
          ▲                            │
          └────── two views of ────────┘
                 ONE artifact

   `state.nodes` is the single source of truth. Every mutation calls
   sync(), which re-renders the canvas edges, the JSON tab, and the
   Python tab. There is no hidden model — what you see is what runs.

   Execution order = left-to-right x-position. Dragging a node past
   another literally reorders the pipeline.
   ============================================================ */

"use strict";

/* ---------- agent templates (what the palette offers) ---------- */
const AGENT_TEMPLATES = [
  {
    role: "spec-analyst", title: "Spec Analyst", color: "var(--cyan)",
    tools: ["analyze_spec"],
    system: "You analyze API specifications. Use the analyze_spec tool, then report the structured analysis as JSON.",
  },
  {
    role: "policy-designer", title: "Policy Designer", color: "var(--violet)",
    tools: [],
    system: "You are an API gateway architect. Given an API analysis, choose Apigee policies (SpikeArrest, Quota, VerifyAPIKey, SanitizeUserPrompt for AI backends, CORS) with concrete values and a one-line 'why' for each. Output JSON only.",
  },
  {
    role: "bundle-builder", title: "Bundle Builder", color: "var(--lime)",
    tools: ["generate_bundle"],
    system: "You turn a policy design into an Apigee proxy bundle. Use the generate_bundle tool and report the file list.",
  },
  {
    role: "deployer", title: "Deployer", color: "var(--amber)",
    tools: ["apigee_import", "apigee_deploy"],
    system: "You deploy proxy bundles. Import the bundle, then deploy the returned revision to the test environment. Report the final deployment state.",
  },
  {
    role: "custom", title: "Custom Agent", color: "var(--rose)",
    tools: [],
    system: "Describe this agent's job in one or two sentences.",
  },
];

const ALL_POLICIES = ["prompt_shield", "pii_redactor", "rate_limiter", "output_validator"];

/* ---------- state: the single source of truth ---------- */
const state = {
  nodes: [],          // {uid, id, role, title, color, system, tools[], x, y}
  policies: [...ALL_POLICIES],
  selected: null,     // uid of selected node
  uidSeq: 1,
};

const $ = (sel) => document.querySelector(sel);
const canvas = $("#canvas");
const edgesSvg = $("#edges");

/* ============================================================
   Palette
   ============================================================ */
const paletteBox = $("#palette-agents");
for (const tpl of AGENT_TEMPLATES) {
  const el = document.createElement("div");
  el.className = "pal-item";
  el.draggable = true;
  el.innerHTML = `<span class="dot" style="background:${tpl.color}"></span>${tpl.title}`;
  el.addEventListener("dragstart", (e) =>
    e.dataTransfer.setData("text/role", tpl.role));
  // click-to-add for trackpads/touch: place after the rightmost node
  el.addEventListener("dblclick", () => addNode(tpl.role));
  paletteBox.appendChild(el);
}

canvas.addEventListener("dragover", (e) => e.preventDefault());
canvas.addEventListener("drop", (e) => {
  e.preventDefault();
  const role = e.dataTransfer.getData("text/role");
  if (!role) return;
  const rect = canvas.getBoundingClientRect();
  addNode(role, e.clientX - rect.left - 104, e.clientY - rect.top - 40);
});

function addNode(role, x, y) {
  const tpl = AGENT_TEMPLATES.find((t) => t.role === role);
  const n = state.nodes.length;
  const node = {
    uid: "n" + state.uidSeq++,
    id: uniqueId(role === "custom" ? "step" : role.split("-")[0]),
    role: tpl.role, title: tpl.title, color: tpl.color,
    system: tpl.system, tools: [...tpl.tools],
    x: x != null ? Math.max(8, x) : 60 + n * 240,
    y: y != null ? Math.max(8, y) : 120 + (n % 2) * 30,
  };
  state.nodes.push(node);
  select(node.uid);
  sync();
}

function uniqueId(base) {
  let id = base, i = 2;
  while (state.nodes.some((n) => n.id === id)) id = base + i++;
  return id;
}

/* ---------- policy chips ---------- */
const chipBox = $("#policy-chips");
for (const p of ALL_POLICIES) {
  const chip = document.createElement("button");
  chip.className = "chip on";
  chip.textContent = p;
  chip.onclick = () => {
    chip.classList.toggle("on");
    state.policies = [...chipBox.querySelectorAll(".chip.on")].map((c) => c.textContent);
    sync();
  };
  chipBox.appendChild(chip);
}

/* ---------- presets ---------- */
$("#load-apigee").onclick = () => {
  state.nodes = [];
  state.uidSeq = 1;
  ["spec-analyst", "policy-designer", "bundle-builder", "deployer"]
    .forEach((role, i) => {
      const tpl = AGENT_TEMPLATES.find((t) => t.role === role);
      state.nodes.push({
        uid: "n" + state.uidSeq++, id: ["analyze", "design", "build", "deploy"][i],
        role: tpl.role, title: tpl.title, color: tpl.color,
        system: tpl.system, tools: [...tpl.tools],
        x: 40 + i * 240, y: 130 + (i % 2) * 60,
      });
    });
  state.selected = null;
  sync();
};
$("#clear-canvas").onclick = () => {
  state.nodes = []; state.selected = null; sync();
};

/* ============================================================
   Canvas rendering + drag
   ============================================================ */
function orderedNodes() {
  // THE rule that makes the canvas meaningful: order = x position.
  return [...state.nodes].sort((a, b) => a.x - b.x);
}

function sync() {
  renderCanvas();
  renderJSON();
  renderPython();
  renderInspector();
  $("#canvas-hint").style.display = state.nodes.length ? "none" : "block";
}

function renderCanvas() {
  canvas.querySelectorAll(".node").forEach((el) => el.remove());
  const order = orderedNodes();

  for (const node of state.nodes) {
    const el = document.createElement("div");
    el.className = "node" + (state.selected === node.uid ? " selected" : "");
    el.style.left = node.x + "px";
    el.style.top = node.y + "px";
    el.dataset.uid = node.uid;
    const idx = order.indexOf(node) + 1;
    el.innerHTML = `
      <div class="order-badge">${idx}</div>
      <button class="n-del" title="delete">✕</button>
      <div class="n-head"><span class="dot" style="background:${node.color}"></span>
        <span class="n-title">${node.title}</span></div>
      <div class="n-role">id: ${node.id} · ${node.role}</div>
      <div class="n-tools">${node.tools.map((t) => `<span>${t}</span>`).join("") || "<span style='color:var(--text-2);border-color:var(--line)'>no tools</span>"}</div>`;
    el.querySelector(".n-del").onclick = (e) => {
      e.stopPropagation();
      state.nodes = state.nodes.filter((n) => n.uid !== node.uid);
      if (state.selected === node.uid) state.selected = null;
      sync();
    };
    el.addEventListener("pointerdown", (e) => startDrag(e, node, el));
    canvas.appendChild(el);
  }
  drawEdges(order);
}

function startDrag(e, node, el) {
  if (e.target.classList.contains("n-del")) return;
  select(node.uid);
  el.classList.add("dragging");
  el.setPointerCapture(e.pointerId);
  const offX = e.clientX - node.x, offY = e.clientY - node.y;

  const move = (ev) => {
    node.x = Math.max(4, ev.clientX - offX);
    node.y = Math.max(4, ev.clientY - offY);
    el.style.left = node.x + "px";
    el.style.top = node.y + "px";
    // live re-badge + re-edge while dragging (order can change mid-drag)
    const order = orderedNodes();
    canvas.querySelectorAll(".node").forEach((nEl) => {
      const n = state.nodes.find((s) => s.uid === nEl.dataset.uid);
      nEl.querySelector(".order-badge").textContent = order.indexOf(n) + 1;
    });
    drawEdges(order);
  };
  const up = () => {
    el.classList.remove("dragging");
    el.removeEventListener("pointermove", move);
    el.removeEventListener("pointerup", up);
    sync(); // final: rewrite JSON/Python with the new order
  };
  el.addEventListener("pointermove", move);
  el.addEventListener("pointerup", up);
}

function drawEdges(order) {
  const W = canvas.clientWidth, H = canvas.clientHeight;
  edgesSvg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  let html = `<defs><marker id="arr" viewBox="0 0 8 8" refX="7" refY="4"
      markerWidth="7" markerHeight="7" orient="auto">
      <path d="M0,0 L8,4 L0,8 z" fill="rgba(139,107,255,0.9)"/></marker></defs>`;
  for (let i = 0; i < order.length - 1; i++) {
    const a = order[i], b = order[i + 1];
    const x1 = a.x + 208, y1 = a.y + 44, x2 = b.x, y2 = b.y + 44;
    const mx = (x1 + x2) / 2;
    html += `<path d="M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}"
       fill="none" stroke="rgba(139,107,255,0.65)" stroke-width="2"
       stroke-dasharray="6 5" marker-end="url(#arr)">
       <animate attributeName="stroke-dashoffset" from="22" to="0" dur="1.2s" repeatCount="indefinite"/>
     </path>`;
  }
  edgesSvg.innerHTML = html;
}

function select(uid) {
  state.selected = uid;
  renderCanvas();
  renderInspector();
  switchTab("inspect");
}

/* ============================================================
   Serialization: canvas → pipeline JSON  (the real artifact)
   ============================================================ */
function toPipeline() {
  const order = orderedNodes();
  return {
    name: $("#pipeline-name").value.trim() || "pipeline",
    policies: state.policies,
    steps: order.map((n, i) => ({
      id: n.id,
      role: n.role,
      system: n.system,
      tools: n.tools,
      input: i === 0 ? "$pipeline.input" : `$${order[i - 1].id}.output`,
    })),
  };
}

function renderJSON() {
  $("#json-out").textContent = JSON.stringify(toPipeline(), null, 2);
}

function renderPython() {
  const p = toPipeline();
  const steps = p.steps.map((s) =>
`    Step(id=${JSON.stringify(s.id)}, role=${JSON.stringify(s.role)},
         system=${JSON.stringify(s.system)},
         tools=${JSON.stringify(s.tools)}, input=${JSON.stringify(s.input)}),`
  ).join("\n");
  $("#python-out").textContent =
`# Equivalent Python — same artifact as the JSON tab.
# Run it:  python3 this_file.py   (from the harness-forge repo root)

from harness import Engine, Pipeline, Step
import agents.apigee  # registers the Apigee tools

pipeline = Pipeline(
    name=${JSON.stringify(p.name)},
    policies=${JSON.stringify(p.policies)},
    steps=[
${steps}
    ],
)

engine = Engine()  # mock provider by default; FORGE_PROVIDER=anthropic for real Claude
result = engine.run(pipeline, pipeline_input=open("spec.json").read())

print("ok:", result.ok)
print("digest:", result.digest)   # identical across runs = deterministic
print(result.final_output)`;
}

/* ============================================================
   Inspector (edit the selected node)
   ============================================================ */
function renderInspector() {
  const box = $("#inspector");
  const node = state.nodes.find((n) => n.uid === state.selected);
  if (!node) return; // keep the intro text
  box.innerHTML = `
    <label>step id</label><input id="ins-id" value="${node.id}">
    <label>role</label><input id="ins-role" value="${node.role}">
    <label>system instructions</label>
    <textarea id="ins-system">${node.system}</textarea>
    <label>tools (comma-separated)</label>
    <input id="ins-tools" value="${node.tools.join(", ")}">
    <p class="pal-hint" style="margin-top:12px">Available tools: analyze_spec,
    generate_bundle, apigee_import, apigee_deploy</p>`;
  $("#ins-id").oninput = (e) => { node.id = e.target.value.trim(); renderJSON(); renderPython(); renderCanvas(); };
  $("#ins-role").oninput = (e) => { node.role = e.target.value.trim(); renderJSON(); renderPython(); renderCanvas(); };
  $("#ins-system").oninput = (e) => { node.system = e.target.value; renderJSON(); renderPython(); };
  $("#ins-tools").oninput = (e) => {
    node.tools = e.target.value.split(",").map((s) => s.trim()).filter(Boolean);
    renderJSON(); renderPython(); renderCanvas();
  };
}

/* ============================================================
   Tabs
   ============================================================ */
function switchTab(name) {
  document.querySelectorAll(".tabs button").forEach((b) =>
    b.classList.toggle("active", b.dataset.tab === name));
  for (const t of ["inspect", "json", "python", "trace"])
    $("#tab-" + t).hidden = t !== name;
}
document.querySelectorAll(".tabs button").forEach((b) =>
  b.onclick = () => switchTab(b.dataset.tab));

/* ============================================================
   Run: POST the pipeline to the local engine, render the trace
   ============================================================ */
$("#btn-run").onclick = async () => {
  const btn = $("#btn-run");
  btn.disabled = true; btn.textContent = "⏳ Running…";
  switchTab("trace");
  const out = $("#trace-out");
  out.innerHTML = "";
  try {
    const res = await fetch("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        pipeline: toPipeline(),
        input: $("#pipeline-input").value,
        provider: $("#provider").value,
      }),
    });
    const data = await res.json();
    if (data.error) throw new Error(data.error);

    const r = data.result;
    const banner = document.createElement("div");
    banner.className = "run-banner " + (r.ok ? "ok" : "fail");
    banner.textContent = r.ok
      ? `✓ run ${r.run_id} finished · digest ${r.digest.slice(0, 12)}… (identical every run)`
      : `✗ run ${r.run_id} stopped: ${r.error}`;
    out.appendChild(banner);

    // animate the trace events in, one by one
    data.trace.forEach((evt, i) => {
      const row = document.createElement("div");
      row.className = `trace-event et-${evt.type}`;
      row.style.animationDelay = Math.min(i * 60, 2400) + "ms";
      const detail = Object.entries(evt)
        .filter(([k]) => !["seq", "type", "ts", "wall_ms", "run_id"].includes(k))
        .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`)
        .join("  ");
      row.innerHTML = `<span class="et">${evt.type}</span><span class="ed">${detail}</span>`;
      out.appendChild(row);
    });

    if (r.ok) {
      const pre = document.createElement("pre");
      pre.style.marginTop = "14px";
      pre.textContent = "FINAL OUTPUT\n" + r.final_output;
      out.appendChild(pre);
    }
  } catch (err) {
    out.innerHTML = `<div class="run-banner fail">✗ ${err.message}
      <br><br>Is the engine running? Start it with:<br>
      <b>python3 server.py</b> &nbsp;then open http://localhost:8787/studio.html</div>`;
  } finally {
    btn.disabled = false; btn.textContent = "▶ Run";
  }
};

/* ---------- boot: start with the Apigee mission loaded ---------- */
$("#load-apigee").click();
window.addEventListener("resize", () => drawEdges(orderedNodes()));
