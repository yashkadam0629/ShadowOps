const $ = (s) => document.querySelector(s);
const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const f3 = (x) => (x === null || x === undefined ? "–" : Number(x).toFixed(3));
const NICE = { billing_check: "Billing check", campaign_review: "Campaign review", placement_health: "Placement health" };
let RUN = null;

async function api(path, opts) {
  const r = await fetch(path, opts);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || r.statusText);
  return j;
}

document.querySelectorAll("#tabs button").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x === b));
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.id === b.dataset.tab));
    if (b.dataset.tab === "sme") loadSME();
    if (b.dataset.tab === "promote") loadGates();
  })
);

function metricTable(rows) {
  return `<table><tr><th>System</th><th class="num">Accuracy</th><th class="num">Detection recall</th><th class="num">Correct fix</th><th class="num">False actions</th><th class="num">Escalated</th></tr>
  ${rows.map(([n, s]) => `<tr><td>${esc(n)}</td><td class="num">${f3(s.accuracy)}</td><td class="num">${f3(s.detection_recall)}</td><td class="num">${f3(s.correct_fix_rate)}</td><td class="num">${f3(s.false_action_rate)}</td><td class="num">${f3(s.escalation_rate)}</td></tr>`).join("")}</table>`;
}

async function loadBenchmark() {
  try {
    const b = await api("/api/benchmark");
    $("#bm-config").textContent = `${b.config.seeds} simulated two-week exchanges · ${b.config.cases.toLocaleString()} review cases · guard blocked ${(b.guard.catch_rate * 100).toFixed(1)}% of injected agent failures (grounding alone: ${(b.guard.grounding_only_catch_rate * 100).toFixed(1)}%) with ${(b.guard_clean.false_block_rate * 100).toFixed(2)}% of correct decisions blocked.`;
    $("#bm-table").innerHTML = metricTable([
      ["Rules engine", b.overall.rules], ["Agent (skills)", b.overall.agent],
      ["Unreliable agent, no guard", b.overall.faulty_raw], ["Unreliable agent + guard", b.overall.faulty_guarded],
    ]);
  } catch (e) { $("#bm-config").textContent = "No benchmark yet: run python scripts/run_benchmark.py"; }
}

async function loadRuns(select) {
  const runs = await api("/api/runs");
  $("#runs").innerHTML = runs.map((r) => `<option value="${r.run_id}">#${r.run_id} · seed ${r.seed} · ${esc(r.agent)} · ${r.n} cases</option>`).join("");
  if (select) $("#runs").value = select;
  if (runs.length) { RUN = +$("#runs").value; await showRun(); }
}

async function showRun() {
  const d = await api(`/api/runs/${RUN}`);
  const types = Object.keys(d.by_type.agent);
  let h = `<p class="muted">${d.faults_in_world} cases in this world had a real fault. Guard blocked ${d.guard.caught} of ${d.guard.corrupted} corrupted decisions; ${f3(d.guard.false_block_rate)} of clean decisions were blocked.</p>`;
  h += `<div class="cards">` + types.map((t) => `<div class="card"><h3>${NICE[t]}</h3>${metricTable([["Rules", d.by_type.rules[t]], ["Agent", d.by_type.agent[t]], ["Agent after guard", d.by_type.executed[t]]])}</div>`).join("") + `</div>`;
  $("#run-metrics").innerHTML = h;
  await showRecords();
}

async function showRecords() {
  const rows = await api(`/api/runs/${RUN}/records?filter=${$("#filter").value}&limit=300`);
  if (!rows.length) { $("#records").innerHTML = `<p class="muted">Nothing here.</p>`; return; }
  $("#records").innerHTML = `<table><tr><th>Case</th><th>Day</th><th>Truth</th><th>Rules</th><th>Agent</th><th>Guard</th></tr>
    ${rows.map((r) => `<tr class="click" data-case="${esc(r.case_id)}"><td>${esc(r.case_id)}</td><td>${r.day}</td><td>${esc(r.truth_action)}</td>
      <td class="${r.rule_action === r.truth_action ? "ok" : "bad"}">${esc(r.rule_action)}</td>
      <td class="${r.agent_action === r.truth_action ? "ok" : "bad"}">${esc(r.agent_action)}</td>
      <td>${r.guard_ok ? '<span class="pill ok">pass</span>' : `<span class="pill bad">${esc(r.guard_codes)}</span>`}</td></tr>`).join("")}</table>`;
  document.querySelectorAll("#records tr.click").forEach((tr) => tr.addEventListener("click", () => openCase(tr.dataset.case)));
}

async function openCase(caseId) {
  const r = await api(`/api/runs/${RUN}/cases/${encodeURIComponent(caseId)}`);
  document.querySelector('#tabs button[data-tab="replay"]').click();
  const t = r.trace || {};
  const issues = t.guard || [];
  const bad = new Set(issues.filter((i) => i.claim !== undefined).map((i) => i.claim));
  let h = `<div class="card"><div class="kv">
    <b>Case</b><span>${esc(r.case_id)} — ${esc(t.brief)}</span>
    <b>Ground truth</b><span>${esc(r.truth_action)} (${esc(r.truth_cause)})</span>
    <b>Rules engine</b><span class="${r.rule_action === r.truth_action ? "ok" : "bad"}">${esc(r.rule_action)} ${r.rule_fired ? "· " + esc(r.rule_fired) : ""}</span>
    <b>Agent</b><span class="${r.agent_action === r.truth_action ? "ok" : "bad"}">${esc(r.agent_action)} ${r.corruption ? `<span class="pill warn">injected: ${esc(r.corruption)}</span>` : ""}</span>
    <b>Would execute (act mode)</b><span>${esc(r.executed_action)}</span></div></div>`;
  (t.calls || []).forEach((c, i) => {
    h += `<div class="step"><b>Step ${i + 1} · ${esc(c.id)} · ${esc(c.tool)}</b> <span class="muted">${esc(JSON.stringify(c.args))} · ${c.ms} ms</span><pre>${esc(JSON.stringify(c.result, null, 1))}</pre></div>`;
  });
  const dec = t.decision || {};
  h += `<div class="step decision"><b>Decision: ${esc(dec.action)}</b> ${dec.params && Object.keys(dec.params).length ? esc(JSON.stringify(dec.params)) : ""}
    <p>${esc(dec.summary)}</p><table><tr><th>#</th><th>Claim</th><th>Value</th><th>Source</th><th></th></tr>
    ${(dec.claims || []).map((c, i) => `<tr><td>${i}</td><td>${esc(c.statement)}</td><td class="num">${esc(JSON.stringify(c.value))}</td>
      <td>${c.op ? `${esc(c.op)}(${c.inputs.join(", ")})` : `${esc(c.call_id)} → ${esc(c.path)}`}${c.key ? ` <span class="pill">${esc(c.key)}</span>` : ""}</td><td>${bad.has(i) ? '<span class="bad">✗</span>' : '<span class="ok">✓</span>'}</td></tr>`).join("")}</table></div>`;
  h += issues.length
    ? `<div class="step guard-bad"><b>Guard blocked this decision</b><ul>${issues.map((i) => `<li><code>${esc(i.code)}</code> ${esc(i.msg)}</li>`).join("")}</ul></div>`
    : `<div class="step guard-ok"><b>Guard: every claim traced to a tool result</b></div>`;
  $("#trace").innerHTML = h;
}

async function loadSME() {
  if (!RUN) return;
  const d = await api(`/api/runs/${RUN}/disagreements`);
  $("#sme-table").innerHTML = `<table><tr><th>Area</th><th>Rules did</th><th>Agent did</th><th class="num">Cases</th><th class="num">Agent right</th><th class="num">Rules right</th><th>Rule</th><th>Example</th></tr>
    ${d.map((x) => `<tr><td>${NICE[x.case_type]}</td><td>${esc(x.rule_action)}</td><td>${esc(x.agent_action)}</td><td class="num">${x.count}</td><td class="num">${x.agent_right}</td><td class="num">${x.rule_right}</td><td>${esc(x.rule_fired || "–")}</td>
      <td><button class="small" data-case="${esc(x.examples[0])}">replay</button></td></tr>`).join("")}</table>`;
  document.querySelectorAll("#sme-table button").forEach((b) => b.addEventListener("click", () => openCase(b.dataset.case)));
}

async function loadGates() {
  if (!RUN) { $("#gates").innerHTML = `<p class="muted">Run a shadow evaluation first.</p>`; return; }
  const g = await api(`/api/runs/${RUN}/promotion`);
  $("#gates").innerHTML = `<div class="cards">` + Object.entries(g).map(([ct, e]) => `<div class="card">
    <h3>${esc(e.skill)} <span class="pill">${esc(e.stage)}</span></h3>
    <table>${e.checks.map((c) => `<tr><td>${c.pass ? '<span class="ok">✓</span>' : '<span class="bad">✗</span>'} ${esc(c.gate)}</td><td class="muted">${esc(c.detail)}</td></tr>`).join("")}</table>
    <button class="primary" data-skill="${esc(e.skill)}" ${e.eligible && e.stage !== "act" ? "" : "disabled"}>${e.stage === "act" ? "At act" : e.eligible ? "Approve promotion" : "Gates not met"}</button>
    <button class="small" data-demote="${esc(e.skill)}">Demote to shadow</button>
    ${e.history.length ? `<pre>${esc(e.history.map((h) => `${h.at} ${h.from} → ${h.to} by ${h.by}${h.note ? " · " + h.note : ""}`).join("\n"))}</pre>` : ""}
  </div>`).join("") + `</div>`;
  document.querySelectorAll("#gates button[data-skill]").forEach((b) => b.addEventListener("click", async () => {
    const approver = $("#approver").value.trim();
    if (!approver) { alertBox("Enter your name: promotion needs a named approver."); return; }
    try {
      await api(`/api/promotion/${b.dataset.skill}/promote`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ run_id: RUN, approver }) });
    } catch (e) { alertBox(e.message); }
    loadGates();
  }));
  document.querySelectorAll("#gates button[data-demote]").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/promotion/${b.dataset.demote}/demote?reason=manual`, { method: "POST" });
    loadGates();
  }));
}

function alertBox(msg) {
  const p = document.createElement("p");
  p.className = "bad";
  p.textContent = msg;
  $("#gates").prepend(p);
}

async function loadSkills() {
  const s = await api("/api/skills");
  $("#skill-list").innerHTML = s.map((k) => `<div class="card" style="margin-bottom:14px">
    <h3>${esc(k.name)} <span class="pill">${esc(k.stage)}</span></h3><p class="muted">${esc(k.description)}</p>
    <div class="kv"><b>Tools</b><span>${k.tools.map(esc).join(", ")}</span>
    <b>Actions</b><span>${Object.keys(k.actions).map((a) => `<span class="pill ${k.risk[a] === "high" ? "bad" : ""}">${esc(a)}</span>`).join(" ")}</span>
    <b>Replaces rules</b><span>${k.legacy_rules.map(esc).join("<br>")}</span></div>
    <details><summary>Procedure (system prompt for an LLM)</summary><div class="md">${esc(k.body)}</div></details></div>`).join("");
}

$("#go").addEventListener("click", async () => {
  $("#run-status").textContent = "Running…";
  try {
    const r = await api("/api/runs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seed: +$("#seed").value, worlds: +$("#worlds").value, agent: $("#agent").value, fault_rate: +$("#frate").value }) });
    $("#run-status").textContent = `Run #${r.run_id} done.`;
    await loadRuns(r.run_id);
  } catch (e) { $("#run-status").textContent = e.message; }
});
$("#runs").addEventListener("change", async () => { RUN = +$("#runs").value; await showRun(); });
$("#filter").addEventListener("change", showRecords);

loadBenchmark();
loadSkills();
loadRuns();
