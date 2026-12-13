"use strict";
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const STATUS = {
  scheduled: ["Scheduled", ""], joining: ["Joining", "live"], waiting_room: ["In waiting room", "live"],
  recording: ["Taking notes", "live"], transcribing: ["Transcribing", "work"], writing_minutes: ["Writing minutes", "work"],
  done: ["Notes ready", "done"], failed: ["Couldn't join", "bad"], missed: ["Missed", "bad"],
  skipped: ["Notetaker off", ""], cancelled: ["Cancelled", ""],
};
const LIVE = ["joining", "waiting_room", "recording"];
const WORKING = ["transcribing", "writing_minutes"];

let meetings = [];
let openId = null;
let tab = "minutes";
let lastDetail = null;

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!res.ok) {
    let msg = res.statusText;
    try { const j = await res.json(); msg = typeof j.detail === "string" ? j.detail : msg; } catch {}
    throw new Error(msg);
  }
  const type = res.headers.get("content-type") || "";
  return type.includes("json") ? res.json() : res.text();
}

function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 2600);
}

function fmtTime(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}
function fmtDur(sec) {
  if (!sec) return "";
  const m = Math.round(sec / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
}

// ---- tiny Markdown renderer (headings, lists, tables, bold) ----
function md(text) {
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/(^|\W)\*(\S.*?)\*(?=\W|$)/g, "$1<em>$2</em>");
  const lines = String(text || "").split(/\r?\n/);
  let html = "", list = null, i = 0;
  const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
  while (i < lines.length) {
    const line = lines[i];
    if (/^\s*\|.*\|\s*$/.test(line)) {
      closeList();
      const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(lines[i++]);
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const body = rows.filter((r) => !/^\s*\|[\s:|-]+\|\s*$/.test(r));
      if (!body.length) continue;
      html += "<table><thead><tr>" + cells(body[0]).map((c) => `<th>${inline(c)}</th>`).join("") + "</tr></thead><tbody>";
      body.slice(1).forEach((r) => { html += "<tr>" + cells(r).map((c) => `<td>${inline(c)}</td>`).join("") + "</tr>"; });
      html += "</tbody></table>";
      continue;
    }
    let m;
    if ((m = line.match(/^\s*#{1,6}\s+(.*)$/))) { closeList(); html += `<h3>${inline(m[1])}</h3>`; }
    else if ((m = line.match(/^\s*[-*•]\s+(.*)$/))) { if (list !== "ul") { closeList(); html += "<ul>"; list = "ul"; } html += `<li>${inline(m[1])}</li>`; }
    else if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) { if (list !== "ol") { closeList(); html += "<ol>"; list = "ol"; } html += `<li>${inline(m[1])}</li>`; }
    else if (/^\s*(---+|\*\*\*+)\s*$/.test(line)) { closeList(); html += "<hr>"; }
    else if (line.trim() === "") { closeList(); }
    else { closeList(); html += `<p>${inline(line)}</p>`; }
    i++;
  }
  closeList();
  return html;
}

// ---- list ----
function row(m) {
  const [label, cls] = STATUS[m.status] || [m.status, ""];
  const live = LIVE.includes(m.status);
  const working = WORKING.includes(m.status);
  const when = m.start_at ? fmtTime(m.start_at) : (m.joined_at ? fmtTime(m.joined_at) : "Join right away");
  const canToggle = m.status === "scheduled" || live;
  const actions = [];
  if (canToggle) {
    actions.push(`<label class="switch-row" title="Send the notetaker to this meeting">
      <input type="checkbox" role="switch" data-act="toggle" data-id="${m.id}" ${m.notetaker_on ? "checked" : ""}
        aria-label="Notetaker for ${esc(m.title)}">
      <span class="switch" aria-hidden="true"></span><span>${m.notetaker_on ? "On" : "Off"}</span></label>`);
  }
  if (live) actions.push(`<button class="ghost small" data-act="stop" data-id="${m.id}">Leave now</button>`);
  else if (m.status === "scheduled") actions.push(`<button class="ghost small" data-act="join" data-id="${m.id}">Join now</button>`);
  else if (["failed", "missed", "skipped", "cancelled"].includes(m.status)) actions.push(`<button class="ghost small" data-act="join" data-id="${m.id}">Try again</button>`);
  if (m.has_transcript || m.status === "done" || m.status === "failed" || live) {
    actions.push(`<button class="${m.status === "done" ? "primary" : "ghost"} small" data-act="open" data-id="${m.id}">${m.status === "done" ? "Open notes" : "Details"}</button>`);
  }
  if (!live && !working) actions.push(`<button class="danger small" data-act="delete" data-id="${m.id}" aria-label="Delete ${esc(m.title)}">Delete</button>`);
  const detail = m.error && m.status !== "done" ? m.error : (m.status_detail || "");
  return `<li class="item">
    <span class="plat ${m.platform}">${m.platform === "meet" ? "Meet" : "Teams"}</span>
    <div><div class="t">${esc(m.title)}</div><div class="m">${esc(when)}${m.duration_sec ? " · " + fmtDur(m.duration_sec) : ""}</div></div>
    <div class="actions">${actions.join("")}</div>
    <div class="status"><span class="pill ${cls}">${live ? '<span class="dot"></span> ' : ""}${esc(label)}</span><span class="m">${esc(detail)}</span></div>
  </li>`;
}

function renderList() {
  const now = meetings.filter((m) => LIVE.includes(m.status) || WORKING.includes(m.status));
  const up = meetings.filter((m) => m.status === "scheduled").sort((a, b) => (a.start_at || "").localeCompare(b.start_at || ""));
  const past = meetings.filter((m) => !now.includes(m) && !up.includes(m));
  $("#nowSection").hidden = !now.length;
  $("#nowList").innerHTML = now.map(row).join("");
  $("#upList").innerHTML = up.map(row).join("");
  $("#pastList").innerHTML = past.map(row).join("");
  $("#upEmpty").hidden = !!up.length;
  $("#pastEmpty").hidden = !!past.length;
}

async function refresh() {
  try { meetings = await api("/api/meetings"); renderList(); } catch {}
  if (openId) {
    const m = meetings.find((x) => x.id === openId);
    if (m && lastDetail && (m.status !== lastDetail.status || m.status_detail !== lastDetail.status_detail)) loadDetail(openId);
  }
}

async function refreshHealth() {
  try {
    const s = await api("/api/status");
    const o = s.ollama;
    const ai = !o.running ? `<span class="chip warn" title="Open the Ollama app so minutes can be written">Minutes AI: not running</span>`
      : !o.model_ready ? `<span class="chip warn" title="It downloads automatically after your first meeting">Minutes AI: model not downloaded yet</span>`
      : `<span class="chip ok">Minutes AI: ready</span>`;
    $("#health").innerHTML = `${ai}<span class="chip">${s.live_meetings}/${s.max_parallel} bots in calls</span><span class="chip">${s.data_dir_free_gb} GB free</span>`;
    window.__status = s;
  } catch { $("#health").innerHTML = `<span class="chip warn">Can't reach the Notetaker app</span>`; }
}

// ---- add form ----
$("#addForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = $("#formMsg"); msg.className = "form-msg"; msg.textContent = "";
  const start = $("#startAt").value;
  const body = {
    url: $("#url").value, title: $("#title").value,
    start_at: start ? new Date(start).toISOString() : null,
    notetaker_on: $("#sendBot").checked,
  };
  $("#addBtn").disabled = true;
  try {
    const m = await api("/api/meetings", { method: "POST", body: JSON.stringify(body) });
    $("#url").value = ""; $("#title").value = ""; $("#startAt").value = "";
    msg.className = "form-msg ok";
    msg.textContent = !m.notetaker_on ? "Added. The notetaker is switched off for this one."
      : m.start_at ? `Added. The notetaker will join at ${fmtTime(m.start_at)}.` : "Added. The notetaker is joining now…";
    refresh();
  } catch (err) { msg.textContent = err.message; }
  finally { $("#addBtn").disabled = false; }
});

// ---- list actions ----
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button[data-act]");
  if (!b) return;
  const id = Number(b.dataset.id);
  try {
    if (b.dataset.act === "join") { await api(`/api/meetings/${id}/join-now`, { method: "POST" }); toast("Sending the notetaker now…"); }
    if (b.dataset.act === "stop") { await api(`/api/meetings/${id}/stop`, { method: "POST" }); toast("The notetaker is leaving. Notes will follow."); }
    if (b.dataset.act === "open") openDetail(id);
    if (b.dataset.act === "delete") {
      const m = meetings.find((x) => x.id === id);
      if (!confirm(`Delete “${m?.title}” and its recording, transcript and minutes? This can't be undone.`)) return;
      await api(`/api/meetings/${id}`, { method: "DELETE" }); toast("Deleted.");
    }
    refresh();
  } catch (err) { toast(err.message); }
});
document.addEventListener("change", async (e) => {
  const t = e.target;
  if (t.dataset?.act !== "toggle") return;
  const id = Number(t.dataset.id);
  try {
    const live = LIVE.includes(meetings.find((x) => x.id === id)?.status);
    await api(`/api/meetings/${id}`, { method: "PATCH", body: JSON.stringify({ notetaker_on: t.checked }) });
    toast(t.checked ? "Notetaker on for this meeting." : live ? "Notetaker off: it's leaving the call." : "Notetaker off for this meeting.");
    refresh();
  } catch (err) { t.checked = !t.checked; toast(err.message); }
});

// ---- detail dialog ----
async function openDetail(id) {
  openId = id; tab = "minutes";
  await loadDetail(id);
  if (!$("#detail").open) $("#detail").showModal();
}
async function loadDetail(id) {
  const m = await api(`/api/meetings/${id}`);
  lastDetail = m;
  $("#dTitle").textContent = m.title;
  const [label] = STATUS[m.status] || [m.status];
  $("#dMeta").textContent = [m.platform === "meet" ? "Google Meet" : "Teams", fmtTime(m.joined_at || m.start_at || m.created_at), fmtDur(m.duration_sec), label].filter(Boolean).join(" · ");
  $("#dError").hidden = !m.error; $("#dError").textContent = m.error || "";
  renderTab();
  const a = [];
  if (m.minutes) a.push(`<button class="ghost" id="copyMin">Copy minutes</button>`);
  if (m.transcript) a.push(`<button class="ghost" id="copyCopilot" title="The minutes prompt plus the transcript, to paste into Microsoft Copilot">Copy for Copilot</button>`);
  if (m.minutes || m.transcript) a.push(`<a class="btn ghost" href="/api/meetings/${m.id}/download.md">Download notes</a>`);
  if (m.has_audio) a.push(`<a class="btn ghost" href="/api/meetings/${m.id}/audio" download>Download recording</a>`);
  const busy = LIVE.includes(m.status) || WORKING.includes(m.status);
  if (m.transcript && !busy) a.push(`<button class="ghost" id="rewrite">Write minutes again</button>`);
  if (m.has_audio && !busy) a.push(`<button class="ghost" id="retrans">Transcribe again</button>`);
  $("#dActions").innerHTML = a.join("");
  $("#copyMin")?.addEventListener("click", () => copy(m.minutes, "Minutes copied."));
  $("#copyCopilot")?.addEventListener("click", async () => copy(await api(`/api/meetings/${m.id}/copilot`), "Copied. Paste it into Copilot."));
  $("#rewrite")?.addEventListener("click", async () => { try { await api(`/api/meetings/${m.id}/rewrite-minutes`, { method: "POST" }); toast("Writing minutes again…"); loadDetail(m.id); } catch (err) { toast(err.message); } });
  $("#retrans")?.addEventListener("click", async () => { try { await api(`/api/meetings/${m.id}/retranscribe`, { method: "POST" }); toast("Transcribing again…"); loadDetail(m.id); } catch (err) { toast(err.message); } });
}
function renderTab() {
  const m = lastDetail; if (!m) return;
  for (const [id, name] of [["#tabMinutes", "minutes"], ["#tabTranscript", "transcript"], ["#tabScreen", "screen"]]) $(id).setAttribute("aria-selected", String(tab === name));
  const body = $("#dBody");
  const busy = LIVE.includes(m.status) || WORKING.includes(m.status);
  if (tab === "minutes") {
    body.innerHTML = m.minutes ? `<div class="md">${md(m.minutes)}</div>`
      : `<p class="empty">${busy ? esc(m.status_detail || "Working on it…") : m.transcript ? "No minutes yet. Check the message above, then click “Write minutes again”." : "No minutes for this meeting."}</p>`;
  } else if (tab === "transcript") {
    body.innerHTML = m.transcript ? `<pre class="transcript">${esc(m.transcript)}</pre>` : `<p class="empty">${busy ? esc(m.status_detail || "Working on it…") : "No transcript."}</p>`;
  } else {
    body.innerHTML = m.has_screenshot ? `<p class="m">The last thing the notetaker's browser showed. Useful when it couldn't join.</p><img class="shot" alt="Screenshot of the notetaker's browser" src="/api/meetings/${m.id}/screenshot?t=${Date.now()}">`
      : `<p class="empty">No screenshot yet.</p>`;
  }
}
$("#tabMinutes").onclick = () => { tab = "minutes"; renderTab(); };
$("#tabTranscript").onclick = () => { tab = "transcript"; renderTab(); };
$("#tabScreen").onclick = () => { tab = "screen"; renderTab(); };
async function copy(text, msg) {
  try { await navigator.clipboard.writeText(text); toast(msg); }
  catch { const ta = document.createElement("textarea"); ta.value = text; document.body.append(ta); ta.select(); document.execCommand("copy"); ta.remove(); toast(msg); }
}
document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
$("#detail").addEventListener("close", () => { openId = null; lastDetail = null; });

// ---- settings ----
$("#settingsBtn").addEventListener("click", async () => {
  await refreshHealth();
  const s = window.__status || { settings: {} };
  $("#botName").value = s.settings.bot_name || "Notetaker";
  $("#defaultOn").checked = s.settings.default_on === "1";
  const o = s.ollama || {};
  $("#sysInfo").innerHTML = `Speech-to-text model: <strong>${esc(s.whisper_model)}</strong><br>
    Minutes AI: <strong>${esc(o.model || "")}</strong> — ${o.running ? (o.model_ready ? "ready" : "downloads automatically after your first meeting") : "the Ollama app isn't running"}<br>
    Free space for recordings: <strong>${esc(s.data_dir_free_gb)} GB</strong><br>
    Other options (language, storage folder, model sizes) are in the <code>.env</code> file.`;
  $("#settings").showModal();
});
$("#settingsForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/settings", { method: "PUT", body: JSON.stringify({ bot_name: $("#botName").value, default_on: $("#defaultOn").checked }) });
    $("#settings").close(); toast("Settings saved."); refreshHealth();
  } catch (err) { toast(err.message); }
});

(async function init() {
  try {
    const s = await api("/api/status");
    $("#sendBot").checked = s.settings.default_on === "1";
  } catch {}
  refresh(); refreshHealth();
  setInterval(refresh, 3000);
  setInterval(refreshHealth, 15000);
})();
