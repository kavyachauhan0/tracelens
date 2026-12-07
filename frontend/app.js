/* Build-free UI. Untrusted text is escaped before insertion into HTML. */
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const number = value => typeof value === "number" ? new Intl.NumberFormat("en", {maximumFractionDigits:3}).format(value) : String(value ?? "null");
let apiBase = localStorage.getItem("tracelens-api") || window.APP_CONFIG?.apiBase || "";
let password = "", datasets = [], running = false, uploading = false, currentId = null, report = null;
let events = [], evidence = [], config = {max_steps:8,max_files:4,max_upload_bytes:5242880};
let streamController = null, receivedEvents = 0;

function endpoint(path) { return apiBase.replace(/\/$/, "") + path; }
async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (password) headers.set("X-Access-Token", password);
  const response = await fetch(endpoint(path), {...options, headers});
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try { const data = await response.json(); message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || message); } catch {}
    throw new Error(message);
  }
  return response;
}
function notice(message, error = false) { $("upload-status").textContent = message; $("upload-status").className = `notice ${error ? "error" : "success"}`; }
function setBusy(value) {
  running = value;
  $("ask-button").disabled = running || uploading || !datasets.length;
  $("file-input").disabled = running || uploading;
  document.querySelectorAll("[data-demo],.remove-file").forEach(button => button.disabled = running || uploading);
  document.querySelectorAll(".analysis-options select,#use-ai").forEach(el => el.disabled = running);
  $("open-settings").disabled = running;
  $("new-run").disabled = running;
}
async function connect() {
  try {
    config = await (await request("/config")).json();
    $("password-settings").classList.toggle("hidden", !config.password_required);
    $("access-password").disabled = !config.password_required;
    if (!config.password_required) { password = ""; $("access-password").value = ""; }
    $("connection-status").innerHTML = `<i class="dot"></i>${esc(config.provider === "mock" ? "Local analysis" : config.provider + " configured")}`;
    $("stat-steps").textContent = "0";
    $("mode-note").textContent = config.provider === "mock" ? "Local mode computes real results without API calls. Configure a provider to enable the AI investigator and critic." : `Data profiles and bounded results may be sent to ${config.provider}${config.fallback_provider ? " or fallback " + config.fallback_provider : ""}. Use non-sensitive demo data.`;
    $("use-ai").checked = config.provider !== "mock";
    await loadHistory();
    if (config.password_required && !password) notice("This workspace needs a demo password. Enter it in Settings.");
  } catch (error) {
    $("connection-status").textContent = "Backend unavailable";
    notice(`${error.message}. Check the backend URL in Settings. A free host may need a minute to wake up.`, true);
  }
}
function renderDatasets() {
  $("datasets").innerHTML = datasets.map(d => `<div class="file-card"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M5 3h9l5 5v13H5zM14 3v6h5M8 13h8M8 17h6"/></svg><div class="file-info"><strong title="${esc(d.filename)}">${esc(d.filename)}</strong><small>${number(d.profile.row_count)} rows · ${d.profile.columns.length} columns${datasets.length > 1 && datasets[0] === d ? " · primary" : ""}</small></div><button class="remove-file" data-remove="${esc(d.dataset_id)}" aria-label="Remove ${esc(d.filename)}">×</button></div>`).join("");
  $("stat-rows").textContent = datasets.length ? number(datasets.reduce((n,d) => n + d.profile.row_count,0)) : "—";
  $("schema-details").classList.toggle("hidden", !datasets.length);
  $("schema-list").innerHTML = datasets.map(d => `<strong style="font-size:10px">${esc(d.filename)}</strong>${d.profile.columns.map(c => `<div class="column-row"><span>${esc(c.name)}</span><span class="column-role">${esc(c.role.replaceAll("_"," "))}</span></div>`).join("")}`).join("");
  for (const [id, filter] of [["metric-select",c=>/^(U?BIGINT|U?INTEGER|HUGEINT|SMALLINT|TINYINT|FLOAT|DOUBLE|DECIMAL|REAL|BOOLEAN)/.test(c.duckdb_type)], ["group-select",c=>c.role !== "identifier"], ["control-select",c=>c.role === "categorical_dimension" && c.unique_count <= 20]]) {
    const select = $(id), previous = select.value;
    select.innerHTML = '<option value="">Auto from question / none</option>' + (datasets[0]?.profile.columns || []).filter(filter).map(c=>`<option value="${esc(c.name)}">${esc(c.name)}</option>`).join("");
    if ([...select.options].some(o=>o.value === previous)) select.value = previous;
  }
  setBusy(running);
}
async function uploadFiles(files) {
  if (running || uploading) return;
  if (datasets.length + files.length > config.max_files) return notice(`Use up to ${config.max_files} datasets in one investigation.`, true);
  uploading = true; setBusy(false);
  try {
    for (const file of files) {
      if (!file.name.toLowerCase().endsWith(".csv")) throw new Error("Choose a CSV file.");
      if (file.size > config.max_upload_bytes) throw new Error(`${file.name} exceeds ${number(config.max_upload_bytes / 1048576)} MB.`);
      notice(`Reading and profiling ${file.name}…`);
      const body = new FormData(); body.append("file", file);
      datasets.push(await (await request("/datasets", {method:"POST",body})).json());
      renderDatasets();
    }
    notice("Data ready. Ask a question below.");
  } catch (error) { notice(error.message, true); }
  finally { uploading = false; setBusy(false); $("file-input").value = ""; }
}
$("file-input").addEventListener("change", e => uploadFiles([...e.target.files]));
$("dropzone").addEventListener("dragover", e => {e.preventDefault(); $("dropzone").classList.add("dragging");});
$("dropzone").addEventListener("dragleave", () => $("dropzone").classList.remove("dragging"));
$("dropzone").addEventListener("drop", e => {e.preventDefault(); $("dropzone").classList.remove("dragging"); uploadFiles([...e.dataTransfer.files]);});
$("datasets").addEventListener("click", async e => {
  const id = e.target.closest("[data-remove]")?.dataset.remove;
  if (!id || running) return;
  try { await request(`/datasets/${encodeURIComponent(id)}`, {method:"DELETE"}); datasets = datasets.filter(d => d.dataset_id !== id); renderDatasets(); }
  catch (error) {notice(error.message,true);}
});
document.querySelectorAll("[data-demo]").forEach(button => button.addEventListener("click", async () => {
  if (running || uploading) return;

  uploading = true; setBusy(false); notice("Loading sample data…");
  try {
    const data = await (await request(`/demo/${button.dataset.demo}`, {method:"POST"})).json();
    if (report) resetWorkspace(); datasets = [data]; $("question-input").value = data.question; renderDatasets();
    notice("Sample loaded. Start the investigation when ready.");
  } catch (error) {notice(error.message,true);}
  finally {uploading = false;setBusy(false);}
}));
$("suggest-question").addEventListener("click", () => {
  const columns = datasets[0]?.profile.columns || [];
  const metric = columns.find(c => c.role === "numeric_measure")?.name;
  const dimension = columns.find(c => c.role === "categorical_dimension")?.name;
  $("question-input").value = metric ? dimension ? `How does ${metric} vary by ${dimension}, and what other factors could explain the differences?` : `What patterns and unusual values are present in ${metric}?` : "What can be learned from the available columns?";
  $("question-input").focus();
});
function switchTab(name) {
  for (const tab of document.querySelectorAll("[data-tab]")) {
    const active = tab.dataset.tab === name;
    tab.setAttribute("aria-selected", String(active)); tab.tabIndex = active ? 0 : -1;
    $("panel-" + tab.dataset.tab).classList.toggle("hidden", !active);
  }
}
document.querySelectorAll("[data-tab]").forEach(tab => {
  tab.addEventListener("click", () => switchTab(tab.dataset.tab));
  tab.addEventListener("keydown", e => {
    const names = ["report","evidence","activity"], index = names.indexOf(tab.dataset.tab);
    if (["ArrowRight","ArrowLeft","Home","End"].includes(e.key)) {
      e.preventDefault();
      const next = e.key === "Home" ? 0 : e.key === "End" ? 2 : (index + (e.key === "ArrowRight" ? 1 : 2)) % 3;
      switchTab(names[next]); $("tab-" + names[next]).focus();
    }
  });
});
function resetWorkspace() {
  events = []; evidence = []; report = null; currentId = null; receivedEvents = 0;
  for (const id of ["report-content","timeline","evidence-content","critic-content"]) $(id).replaceChildren();
  $("hypotheses").innerHTML = '<p class="muted">Waiting for the baseline and one follow-up decision.</p>';
  $("empty-state").classList.remove("hidden"); $("evidence-empty").classList.remove("hidden");
  $("run-bar").classList.add("hidden"); $("evidence-count").textContent = "0"; $("activity-count").textContent = "0";
  $("stat-claims").textContent = "0"; $("stat-steps").textContent = "0";
  $("workspace-state").textContent = "Ready to explore"; switchTab("report");
}
$("new-run").addEventListener("click", () => {if (!running) {resetWorkspace(); $("question-input").focus();}});
function progress(text, percent, terminal = false) {
  $("run-bar").classList.remove("hidden"); $("run-status").textContent = text;
  $("run-spinner").classList.toggle("hidden", terminal); $("run-percent").textContent = `${percent}%`;
  $("progress-fill").style.width = `${Math.max(0,Math.min(percent,100))}%`;
}
$("ask-button").addEventListener("click", async () => {
  const question = $("question-input").value.trim();
  if (running || !datasets.length) return;
  if (question.length < 3) {$("question-input").focus(); return notice("Enter a question with at least 3 characters.",true);}
  resetWorkspace(); setBusy(true); switchTab("activity"); progress("Planning the investigation",0);
  $("workspace-state").textContent = "Investigating";
  try {
    const result = await (await request("/investigations", {method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({dataset_id:datasets[0].dataset_id,dataset_ids:datasets.map(d=>d.dataset_id),question,metric:$("metric-select").value||null,group:$("group-select").value||null,control:$("control-select").value||null,use_ai:$("use-ai").checked})})).json();
    currentId = result.investigation_id;
    for (let attempt = 0; attempt < 3; attempt++) {
      try { await streamEvents(currentId); break; }
      catch (error) {
        if (attempt === 2) throw error;
        progress("Reconnecting to the running investigation...",40);
        await new Promise(resolve=>setTimeout(resolve,1000 * (attempt + 1)));
      }
    }
  } catch (error) {
    progress(error.message,0,true); $("workspace-state").textContent = "Interrupted";
    addActivity("Connection or investigation error", error.message);
    setBusy(false);
  }
});
async function streamEvents(id) {
  streamController?.abort(); streamController = new AbortController();
  const response = await request(`/investigations/${encodeURIComponent(id)}/events?after=${receivedEvents}`,{signal:streamController.signal});
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = "", finished = false;
  while (true) {
    const {value,done} = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), {stream:!done});
    let boundary;
    while ((boundary = buffer.indexOf("\n\n")) !== -1) {
      const packet = buffer.slice(0,boundary); buffer = buffer.slice(boundary + 2);
      const line = packet.split("\n").find(l => l.startsWith("data: "));
      if (line) {
        const event = JSON.parse(line.slice(6)); receivedEvents++; handleEvent(event);
        if (event.event === "FINISHED") {finished = true; await reader.cancel(); return;}
      }
    }
    if (done) break;
  }
  if (!finished) throw new Error("The stream ended before a final report. Check recent investigations to recover the run.");
}
function addActivity(title, text) {
  const item = document.createElement("div"); item.className = "timeline-item";
  const label = document.createElement("strong"), body = document.createElement("p");
  label.textContent = title; body.textContent = text; item.append(label,body); $("timeline").append(item);
  $("activity-count").textContent = $("timeline").children.length;
}
function handleEvent(event) {
  events.push(event);
  switch (event.event) {
    case "STARTED": addActivity("INVESTIGATION STARTED",`${event.provider || "Bounded"} investigator · critic ${event.critic_enabled ? "enabled" : "disabled"}`); break;
    case "PROFILED_DATA": addActivity("DATA PROFILED",`${number(event.row_count)} rows available for analysis.`); break;
    case "MAPPED_QUESTION": addActivity("QUESTION MAPPED", `${event.objective.objective} Metric: ${event.objective.target_metric_column || "not selected"}.`); break;
    case "GENERATING_HYPOTHESES": case "HYPOTHESIS_UPDATE": renderHypotheses(event.hypotheses); break;
    case "PROGRESS": progress(event.message || event.stage,event.percent || 40); break;
    case "PROVIDER_FALLBACK": addActivity("API FALLBACK",`${event.from_provider} unavailable; trying ${event.to_provider}.`); break;
    case "AI_UNAVAILABLE": addActivity("LOCAL RESULTS RETAINED",event.message); break;
    case "CACHE_HIT": addActivity("CACHED RESULT",event.message); break;
    case "ANALYSIS_CHOICE": $("hypotheses").innerHTML = `<p><strong>${esc(event.choice.action)}</strong> | ${esc(event.choice.column || "baseline sufficient")}</p><p class="muted">${esc(event.choice.reason)}</p>`; addActivity(event.ai_selected ? "AI FOLLOW-UP" : "LOCAL FOLLOW-UP",event.choice.reason); break;
    case "PROFILE": addActivity("DATA PROFILED",`${number(event.profile.row_count)} rows available.`); break;
    case "MAPPED": addActivity("ANALYSIS SCOPE",`${event.objective.target_metric_column || "Data quality"} by ${(event.objective.candidate_dimension_columns || []).join(", ") || "all rows"}`); break;
    case "REPORT_STARTED": addActivity("REPORTING EXISTING EVIDENCE",event.message || event.note); break;
    case "RATE_LIMIT_WAIT":
      progress(`Waiting about ${Math.ceil(event.seconds)}s for the free API allowance — will resume automatically`,parseInt($("run-percent").textContent,10)||0);
      addActivity("FREE API COOLDOWN",`${event.provider}: ${event.note}`); break;
    case "RATE_LIMIT_RESUMED":
      progress("Continuing investigation",parseInt($("run-percent").textContent,10)||0); break;
    case "TOOL_CALL": addActivity(`${event.cached ? "CACHED " : ""}${event.step_id} · ${event.tool}`,event.reasoning); break;
    case "TOOL_RESULT": evidence.push(event); renderEvidence(); addActivity(`${event.step_id} · ${event.success ? "RESULT" : "TOOL ERROR"}`,event.summary); break;
    case "TRACE_STEP": $("stat-steps").textContent = event.step_id.replace("s",""); break;
    case "CRITIC_REVIEW": renderCritic(event.reviews,event.enabled !== false); addActivity("CLAIM REVIEW",event.enabled !== false ? `${event.reviews.length} claims reviewed independently.` : "Critic disabled for this run."); break;
    case "FINISHED":
      report = event.report;
      if (["unsupported","needs_selection"].includes(report?.answer_status)) {
        progress(report.answer_status === "needs_selection" ? "Choose an analysis measure" : "Question outside supported scope",100,true);
        $("workspace-state").textContent = report.answer_status === "needs_selection" ? "Choose measure" : "Unsupported question";
        renderReport(report,event.metrics); addActivity("SCOPE CHECK",event.reason); setBusy(false); switchTab("report"); loadHistory(); break;
      }
      const inconclusive = event.status !== "finished" || report?.conclusion === "inconclusive";
      const partial = inconclusive && Boolean(report?.supporting_evidence?.length);
      progress(event.status === "failed" ? (event.reason || "Investigation failed") : partial ? "Investigation stopped — reviewed partial findings below" : inconclusive ? "Investigation inconclusive — see limitations" : "Investigation complete",100,true);
      $("workspace-state").textContent = report?.answer_status === "limited" ? "Limited comparison" : partial ? "Partial findings" : inconclusive ? "Inconclusive" : "Complete";
      if (report) renderReport(report,event.metrics);
      addActivity("FINISHED",event.reason || event.status); setBusy(false); switchTab("report"); loadHistory(); break;
  }
}
function renderHypotheses(items) {
  const statuses = new Set(["open","supported","refuted"]);
  $("hypotheses").innerHTML = items.map(h => `<div class="hypothesis"><span class="status status-${statuses.has(h.status)?h.status:"open"}">${esc(h.status)}</span><p>${esc(h.description)}</p><small class="muted">${esc(h.reason || "Awaiting evidence")}${h.evidence_ids?.length ? " · " + esc(h.evidence_ids.join(", ")) : ""}</small></div>`).join("");
}
function table(rows) {
  if (!rows?.length) return '<p class="muted">No rows returned.</p>';
  const columns = [...new Set(rows.flatMap(row => Object.keys(row)))];
  return `<div class="table-scroll"><table><thead><tr>${columns.map(c=>`<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${rows.map(row=>`<tr>${columns.map(c=>`<td>${esc(typeof row[c] === "object" && row[c] !== null ? JSON.stringify(row[c]) : number(row[c]))}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function groupChart(groups) {
  const max = Math.max(...groups.map(g=>Math.abs(g.mean)),1);
  return `<div class="chart" role="img" aria-label="Group values for the requested statistic; signs are shown in labels">${groups.slice(0,10).map(g=>`<div class="chart-row"><span class="chart-label" title="${esc(g.group)}">${esc(g.group)}</span><div class="bar-track"><div class="bar" style="width:${Math.max(1,Math.min(100,Math.abs(g.mean)/max*100))}%"></div></div><span>${esc(number(g.mean))}</span></div>`).join("")}</div>`;
}
function renderEvidence() {
  $("evidence-empty").classList.toggle("hidden",evidence.length>0); $("evidence-count").textContent = evidence.length;
  $("evidence-content").innerHTML = evidence.map(item => {
    const data = item.data || {}, call = events.find(e=>e.event==="TOOL_CALL" && e.step_id===item.step_id);
    let body = data.groups ? groupChart(data.groups) + table(data.groups) : data.rows ? table(data.rows) : `<pre>${esc(JSON.stringify(data,null,2))}</pre>`;
    if (data.url && /^\/plots\/plot_[a-f0-9]{12}\.png$/.test(data.url)) body = `<img data-plot="${esc(data.url)}" alt="Generated analysis chart">`;
    return `<article class="evidence-card" id="evidence-${esc(item.step_id)}"><div class="evidence-header"><span class="citation">${esc(item.step_id)}</span><strong>${esc(item.tool_name || call?.tool)}</strong><span class="status ${item.success?"status-supported":"status-refuted"}">${item.success?"success":"error"}</span></div><div class="evidence-body"><p>${esc(item.summary)}</p>${body}${data.note?`<p class="muted">${esc(data.note)}</p>`:""}${item.truncated?'<p class="error">Output capped or sampled. Check coverage before generalizing.</p>':""}<details><summary class="schema-toggle">View exact tool input</summary><pre>${esc(call?.parameters?.query || call?.parameters?.code || JSON.stringify(call?.parameters || {},null,2))}</pre></details></div></article>`;
  }).join("");
  for (const img of document.querySelectorAll("[data-plot]")) {
    request(img.dataset.plot).then(r=>r.blob()).then(blob=>{const url=URL.createObjectURL(blob);img.src=url;img.onload=()=>URL.revokeObjectURL(url);}).catch(()=>{img.alt="Chart could not be loaded";});
  }
}
function renderCritic(reviews, enabled) {
  const choices = new Set(["accept","reject","needs_more_evidence"]);
  $("critic-content").innerHTML = `<p class="report-section-title">AI review notes (advisory)</p>${!enabled ? '<p class="muted">Disabled for this run.</p>' : reviews.map(r=>`<div class="critic-item"><span class="status verdict-${choices.has(r.verdict)?r.verdict:"needs_more_evidence"}">${esc(r.verdict.replaceAll("_"," "))}</span> <strong>${esc(r.claim_id)}</strong><p>${esc(r.reason)}</p>${r.requested_analysis?`<p>${esc(r.requested_analysis)}</p>`:""}</div>`).join("") || '<p class="muted">No claims to review.</p>'}`;
}
function renderReport(value, metrics = {}) {
  if (config.workflow_version && value.workflow_version !== config.workflow_version) {
    $("empty-state").classList.add("hidden");
    $("report-content").innerHTML = `<h2>Previous version report</h2><p>This saved investigation used an older answer workflow. Run the question again to get the current calculated answer.</p><p class="answer-question">${esc(value.question)}</p>`;
    return;
  }
  $("empty-state").classList.add("hidden"); $("stat-claims").textContent = value.supporting_evidence?.length || 0;
  const cited = new Set((value.answer_sentences || []).flatMap(s=>s.finding_ids || []));
  const claims = [...(value.supporting_evidence || [])].sort((a,b)=>Number(cited.has(b.id))-Number(cited.has(a.id)));
  const citationButtons = ids => (ids || []).map(id=>`<button class="citation" data-cite="${esc(id)}">View evidence ${esc(id)}</button>`).join("");
  const paragraph = s => `<p>${esc(s.text)} ${citationButtons(s.evidence_ids)}</p>`;
  const direct = (value.answer_sentences || []).filter(s=>s.role !== "explanation");
  const explanation = (value.answer_sentences || []).filter(s=>s.role === "explanation");
  const answer = direct.length ? direct.map(paragraph).join("") : `<p>${esc(value.answer)}</p>`;
  const usedProviders = Object.entries(value.ai_usage || {}).map(([role,provider])=>`${role}: ${provider}`).join("; ");
  const aiStatus = usedProviders ? `${value.cached ? "Cached AI result" : "AI completed"} (${usedProviders})` : value.ai_status === "not_requested" ? "AI was not requested for this question." : "Local calculations; no successful AI stage recorded.";
  const findings = claims.map((c,i)=>`<article class="finding"><div class="finding-top"><span class="finding-number">${i+1}</span>${"Calculated from data"}${c.factor ? " | "+esc(c.factor.replaceAll("_"," ")) : ""}</div><p>${esc(c.claim)}</p>${citationButtons(c.evidence_ids)}</article>`).join("");
  const measurements = (value.measurements || []).map(m=>`<p class="report-section-title">${esc(m.operation)} | ${esc(m.step_id)}</p>${m.operation === "overview" && m.group ? groupChart(m.rows.filter(r=>!r.overall && r[m.statistic || "mean"] !== null).map(r=>({group:r.segment ?? "(missing)",mean:r[m.statistic || "mean"]}))) : ""}${table(m.rows)}${m.excluded_rows ? `<p class="muted">${number(m.excluded_rows)} rows excluded from this comparison.</p>` : ""}`).join("");
  $("report-content").innerHTML = `
    <div class="report-heading"><h2>Your answer</h2><span class="tag">${esc(value.cached ? "cached | " : "")}${esc(value.answer_source === "computed" ? "Calculated answer" : value.ai_status || "Previous report").replaceAll("_"," ")}</span></div>
    <p class="answer-question">${esc(value.question)}</p>
    <p class="ai-status-note muted" style="font-size:11px">${esc(aiStatus)}</p>
    <div class="answer natural-answer">${answer}</div>
    ${explanation.length ? `<div class="answer-explanation"><p class="report-section-title">How to understand this result</p>${explanation.map(paragraph).join("")}</div>` : ""}
    ${claims.length || value.answer_details?.length ? `<details class="measurement-details" id="answer-evidence"><summary>See supporting findings and exact numbers</summary>
      ${(value.answer_details || []).map(s=>`<p>${esc(s.text)} ${citationButtons(s.evidence_ids)}</p>`).join("")}
      ${findings}
    </details>` : `<p class="muted">${value.answer_source === 'scope_notice' ? 'No analysis was run for this request.' : 'No usable calculated findings were available.'}</p>`}
    ${value.measurements?.length ? `<details class="measurement-details"><summary>Explore calculations and data tables</summary>
      <p class="analysis-scope">Measure: <strong>${esc(value.analysis_scope?.metric || "Data quality")}</strong> | Initial comparison: <strong>${esc(value.analysis_scope?.group || "All rows")}</strong></p>
      ${measurements}
    </details>` : ""}
    ${value.analysis_notes?.length ? `<details class="measurement-details"><summary>Methods and excluded fields</summary><ul class="report-list">${value.analysis_notes.map(note=>`<li>${esc(note)}</li>`).join("")}</ul></details>` : ""}
    <details class="measurement-details" id="answer-limitations"><summary>How this answer was checked and its limits</summary>
      <p class="review-note">${esc(value.ai_note || "")}</p>
      <ul class="report-list">${(value.limitations || []).map(l=>`<li>${esc(l)}</li>`).join("")}</ul>
    </details>
    <p class="muted" style="font-size:10px">${number(metrics.tool_calls || 0)} analyses | ${number(metrics.llm_calls || 0)} provider attempts | ${number(metrics.tool_errors || 0)} tool errors</p>
    <div class="report-actions"><button class="ghost" id="download-trace">Download JSON trace</button><button class="ghost" id="download-report">Export report</button></div>`;
  $("download-trace").addEventListener("click", async()=>{try {const blob=await(await request(`/investigations/${encodeURIComponent(currentId)}/trace`)).blob();download(blob,`tracelens-trace-${currentId}.json`);}catch(error){notice(error.message,true);}});
  $("download-report").addEventListener("click",()=>download(new Blob([reportMarkdown(value)],{type:"text/markdown"}),"tracelens-report.md"));
}
$("report-content").addEventListener("click", e=>{const id=e.target.closest("[data-cite]")?.dataset.cite;if(id){switchTab("evidence");document.getElementById(`evidence-${id}`)?.scrollIntoView({behavior:"smooth",block:"start"});}});
function reportMarkdown(value) {
  return [`# Investigation report`,value.question,"",...(value.answer_sentences?.length ? value.answer_sentences.map(s=>`${s.text} [${(s.evidence_ids || []).join(", ")}]`) : [value.answer]),"",`AI status: ${value.ai_status || value.confidence}`,value.ai_note || "",`Analysis scope: ${JSON.stringify(value.analysis_scope || {})}`,"","## Calculation details",...(value.answer_details||[]).map(s=>`- ${s.text} [${(s.evidence_ids||[]).join(", ")}]`),"","## Findings",...(value.supporting_evidence||[]).map(c=>`- ${c.claim} [${c.evidence_ids.join(", ")}]`),"","## Refuted hypotheses",...(value.rejected_hypotheses||[]).map(h=>`- ${h}`),"","## Limitations",...(value.limitations||[]).map(l=>`- ${l}`),"","## Tools and queries",...(value.queries||[]).map(q=>`### ${q.step_id}: ${q.tool}\n\n\`\`\`\n${JSON.stringify(q.parameters,null,2)}\n\`\`\``)].join("\n");
}
function download(blob, filename) {const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
async function loadHistory() {
  try {
    const items=await(await request("/investigations")).json();
    $("history").innerHTML=items.length?items.slice(0,8).map(item=>`<button class="history-item" data-history="${esc(item.id)}">${esc(item.question.slice(0,75))}<small>${esc(item.status.replaceAll("_"," "))} · ${esc(new Date(item.created_at).toLocaleDateString())}</small></button>`).join(""):'<span class="side-note">Your investigations will appear here.</span>';
  } catch { $("history").innerHTML='<span class="side-note">Connect to view history.</span>'; }
}
document.addEventListener("click",async e=>{
  const id=e.target.closest("[data-history]")?.dataset.history;if(!id||running)return;
  $("history-dialog").close();
  try {const record=await(await request(`/investigations/${encodeURIComponent(id)}`)).json();resetWorkspace();currentId=id;
    for(const event of record.events||[])handleEvent(event);
    if(!report&&record.final_report){report=record.final_report;renderReport(report);}
    switchTab("report");
  }catch(error){notice(error.message,true);}
});
$("open-history").addEventListener("click",()=>{
  $("history-mobile").innerHTML=$("history").innerHTML;$("history-dialog").showModal();
});
$("close-history").addEventListener("click",()=>$("history-dialog").close());
$("open-settings").addEventListener("click",()=>{$("api-url").value=apiBase;$("access-password").value=password;$("settings-dialog").showModal();});
$("close-settings").addEventListener("click",()=>$("settings-dialog").close());
$("settings-form").addEventListener("submit",e=>{
  e.preventDefault();const value=$("api-url").value.trim().replace(/\/$/,"");
  if(value){try{const url=new URL(value);if(!["http:","https:"].includes(url.protocol))throw new Error();}catch{return notice("Use an HTTP or HTTPS backend URL.",true);}}
  apiBase=value;password=$("access-password").value;localStorage.setItem("tracelens-api",apiBase);$("settings-dialog").close();connect();
});
$("question-input").addEventListener("keydown",e=>{if((e.ctrlKey||e.metaKey)&&e.key==="Enter")$("ask-button").click();});
connect();
