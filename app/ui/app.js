/* Echo UI. Talks to the engine through window.echo (fetch /rpc + SSE /events). Same code runs in the desktop window and in a browser. */
"use strict";

// ------------------------------------------------------------------ bridge
const echo = {
  async call(method, params = {}) {
    const r = await fetch("/rpc", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ method, params }) });
    const j = await r.json();
    if (j.error) throw new Error(j.error.message);
    return j.result;
  },
  handlers: {},
  on(ev, fn) { (this.handlers[ev] = this.handlers[ev] || []).push(fn); },
  connect() {
    const es = new EventSource("/events");
    ["session.state", "audio.level", "result.final", "engine.ready", "models.progress", "models.download", "shortcut.captured", "mic.ask", "error", "session.warn"].forEach(ev =>
      es.addEventListener(ev, e => { if (e.data === undefined) return; (this.handlers[ev] || []).forEach(f => f(JSON.parse(e.data))); }));
  },
};

// ------------------------------------------------------------------ helpers
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ICON = {
  home: '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  lab: '<path d="M10 2v6.5L4.5 18a2 2 0 0 0 1.8 3h11.4a2 2 0 0 0 1.8-3L14 8.5V2"/><path d="M8.5 2h7M7 14h10"/>',
  book: '<path d="M4 19.5V5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2 2 2 0 0 0 2 2h13"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  pulse: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  mic: '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 11v6M14 11v6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  shield: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  rotate: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
};
const ic = (n, cls = "") => `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[n] || ""}</svg>`;

// Echo, the clay mascot: soft shaded forms, no flat fills
function mascot(body = "#b8a4ed", id = "m") {
  return `<svg viewBox="0 0 200 200" class="mascot" aria-hidden="true">
  <defs>
    <radialGradient id="${id}b" cx="35%" cy="28%" r="78%"><stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset=".38" stop-color="${body}"/><stop offset="1" stop-color="#000" stop-opacity=".28"/></radialGradient>
    <radialGradient id="${id}c" cx="38%" cy="30%" r="80%"><stop offset="0" stop-color="#fff" stop-opacity=".5"/><stop offset=".5" stop-color="#ffb084"/><stop offset="1" stop-color="#000" stop-opacity=".22"/></radialGradient>
    <filter id="${id}s" x="-50%" y="-150%" width="200%" height="400%"><feGaussianBlur stdDeviation="6"/></filter>
  </defs>
  <ellipse cx="100" cy="176" rx="58" ry="10" fill="#000" opacity=".28" filter="url(#${id}s)"/>
  <path d="M100 26c40 0 66 30 66 68 0 36-22 70-66 70s-66-34-66-70c0-38 26-68 66-68z" fill="url(#${id}b)"/>
  <path d="M168 110c18-6 28 8 20 22-6 10-20 10-26 2z" fill="url(#${id}c)" opacity=".95"/>
  <ellipse cx="78" cy="92" rx="9" ry="12" fill="#0a0a0a"/><ellipse cx="122" cy="92" rx="9" ry="12" fill="#0a0a0a"/>
  <ellipse cx="75.5" cy="87" rx="3" ry="4" fill="#fff"/><ellipse cx="119.5" cy="87" rx="3" ry="4" fill="#fff"/>
  <path d="M82 124q18 16 36 0" stroke="#0a0a0a" stroke-width="6" fill="none" stroke-linecap="round"/>
  <path d="M30 70q-12 14 0 30M20 62q-20 24 0 46" stroke="#0a0a0a" stroke-opacity=".35" stroke-width="5" fill="none" stroke-linecap="round"/>
  </svg>`;
}

function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 2600);
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); } catch { const a = document.createElement("textarea"); a.value = text; document.body.append(a); a.select(); document.execCommand("copy"); a.remove(); }
  toast("Copied");
}
const fmtTime = ts => new Date(ts * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const fmtDay = ts => { const d = new Date(ts * 1000), n = new Date(); return d.toDateString() === n.toDateString() ? "Today" : d.toLocaleDateString([], { month: "short", day: "numeric" }); };

// word diff between what was heard and what we output
function diffHTML(raw, out) {
  const norm = w => w.toLowerCase().replace(/[^a-z0-9']/g, "");
  const a = raw.split(/\s+/).filter(Boolean), b = out.split(/(\s+)/);
  const bw = b.filter(x => x.trim());
  const A = a.map(norm), B = bw.map(norm);
  const dp = Array.from({ length: A.length + 1 }, () => new Int16Array(B.length + 1));
  for (let i = A.length - 1; i >= 0; i--) for (let j = B.length - 1; j >= 0; j--) dp[i][j] = A[i] && A[i] === B[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  let i = 0, j = 0, html = [];
  // keep newlines from the output
  const seps = []; for (let k = 0, w = 0; k < b.length; k++) { if (b[k].trim()) w++; else seps[w] = b[k]; }
  const sep = idx => (seps[idx] && seps[idx].includes("\n")) ? seps[idx] : " ";
  while (i < A.length || j < B.length) {
    if (i < A.length && j < B.length && A[i] === B[j] && A[i]) { html.push(esc(bw[j]) + sep(j + 1)); i++; j++; }
    else if (j < B.length && (i >= A.length || dp[i][j + 1] >= dp[i + 1][j])) { if (B[j]) html.push(`<span class="ins">${esc(bw[j])}</span>` + sep(j + 1)); else html.push(esc(bw[j]) + sep(j + 1)); j++; }
    else { if (A[i]) html.push(`<span class="del">${esc(a[i])}</span> `); i++; }
  }
  return html.join("").replace(/ (\n)/g, "$1");
}

// ------------------------------------------------------------------ state
const S = { page: "home", status: null, settings: null, history: [], level: "medium", view: localStorage.getItem("echo.view") || "clean", recording: false, mediaRec: null, levelBars: [], lastResult: null, practice: false };
const HOLD_LABEL = { "win,alt": ["Win", "Alt"], "win,shift": ["Win", "Shift"], "ctrl,alt": ["Ctrl", "Alt"] };
const keyset = k => (HOLD_LABEL[(k || []).join(",")] || k || []);
const keysHTML = k => `<span class="keys">${keyset(k).map(x => `<kbd>${esc(x)}</kbd>`).join("")}</span>`;

const PAGES = [["home", "Home", "home"], ["lab", "Try it", "lab"], ["dict", "Dictionary", "book"], ["insights", "Insights", "pulse"]];
const FOOT = [["settings", "Settings", "gear"]];

function renderNav() {
  const btn = ([id, label, icon]) => `<button data-p="${id}" title="${label}" ${S.page === id ? 'aria-current="page"' : ""}>${ic(icon)}<span>${label}</span></button>`;
  $("#nav").innerHTML = PAGES.map(btn).join("");
  $("#nav-foot").innerHTML = FOOT.map(btn).join("");
  document.querySelectorAll(".nav button").forEach(b => b.onclick = () => go(b.dataset.p));
}
function go(p) {
  if (p === "settings") return openSettings();
  S.page = p;
  if (!["home", "lab", "dict", "insights"].includes(p)) p = S.page = "home";
  renderNav();
  document.querySelectorAll(".page").forEach(x => x.classList.toggle("active", x.id === "p-" + p));
  ({ home: renderHome, lab: renderLab, dict: renderDict, insights: renderInsights })[p]();
  $("#main").scrollTo(0, 0);
}

// ------------------------------------------------------------------ recording
async function startRec() {
  if (S.status?.desktop) { const r = await echo.call("session.start"); if (!r.ok && r.state) toast("Echo is busy"); return; }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false } });
    const rec = new MediaRecorder(stream); const chunks = [];
    rec.ondataavailable = e => chunks.push(e.data);
    // level meter from the browser stream
    const ac = new AudioContext(), src = ac.createMediaStreamSource(stream), an = ac.createAnalyser(); an.fftSize = 512; src.connect(an);
    const buf = new Float32Array(an.fftSize); S.meterTimer = setInterval(() => { an.getFloatTimeDomainData(buf); let s = 0; for (const v of buf) s += v * v; onLevel(Math.min(1, Math.sqrt(s / buf.length) * 6)); }, 60);
    rec.onstop = async () => {
      clearInterval(S.meterTimer); stream.getTracks().forEach(t => t.stop()); ac.close();
      const blob = new Blob(chunks, { type: rec.mimeType });
      const b64 = await new Promise(r => { const fr = new FileReader(); fr.onload = () => r(fr.result.split(",")[1]); fr.readAsDataURL(blob); });
      setBusy("Cleaning up");
      try { const res = await echo.call("transcribe.audio", { data: b64, level: S.settings.level }); handleResult(res); } catch (e) { toast(e.message); }
      setBusy(null);
    };
    rec.start(); S.mediaRec = rec; setRecording(true);
  } catch (e) { toast("Microphone unavailable: " + e.message); }
}
async function stopRec() {
  if (S.status?.desktop) { await echo.call("session.stop"); return; }
  if (S.mediaRec) { S.mediaRec.stop(); S.mediaRec = null; setRecording(false); }
}
function setRecording(on) {
  S.recording = on;
  document.querySelectorAll("[data-rec]").forEach(b => { b.innerHTML = on ? `${ic("stop")}Stop` : `${ic("mic")}Start dictating`; });
  if (!on) onLevel(0);
}
function setBusy(msg) { document.querySelectorAll("[data-busy]").forEach(e => e.textContent = msg || e.dataset.idle || ""); }
function onLevel(v) {
  document.querySelectorAll(".meter i, .big-meter i").forEach((b, i, all) => {
    const maxH = b.parentElement.classList.contains("big-meter") ? 64 : 36;
    const phase = Math.abs(Math.sin(performance.now() / 160 + i * 0.7));
    b.style.height = Math.max(6, v * maxH * (0.45 + 0.55 * phase)) + "px";
  });
}
function handleResult(res) {
  if (res.status === "silence") return toast("No speech detected, nothing was inserted");
  if (res.status === "tap") return toast("Too short, nothing was inserted");
  if (res.status === "error") return toast("That did not work. Please try again.");
  if (res.status === "cancelled") return;
  S.lastResult = res; refreshHistory().then(() => { if (S.page === "home") renderHome(); });
  if (S.practice) practiceShow(res);
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-rec]"); if (b) { S.recording ? stopRec() : startRec(); }
});

const APP_NAMES = { python: "Echo", pythonw: "Echo", claude: "Claude", chrome: "Chrome", msedge: "Edge", brave: "Brave", firefox: "Firefox", code: "VS Code", winword: "Word", excel: "Excel", outlook: "Outlook", slack: "Slack", teams: "Teams", "ms-teams": "Teams", whatsapp: "WhatsApp", notepad: "Notepad", windowsterminal: "Terminal", explorer: "File Explorer" };
const appName = a => { if (!a || ["file", "browser"].includes(a)) return ""; const k = a.replace(/\.exe$/i, ""); return APP_NAMES[k.toLowerCase()] || k.replace(/^\w/, c => c.toUpperCase()); };

// one view setting for every cleaned text: the result alone, or the edits marked
const viewHTML = (raw, out) => S.view === "changes" ? diffHTML(raw, out) : esc(out);
const viewSwitch = () => `<div class="seg" role="group" aria-label="View">${[["clean", "Clean"], ["changes", "Changes"]].map(([v, l]) => `<button data-view="${v}" aria-pressed="${S.view === v}">${l}</button>`).join("")}</div>`;
document.addEventListener("click", e => {
  const b = e.target.closest("[data-view]"); if (!b) return;
  S.view = b.dataset.view; localStorage.setItem("echo.view", S.view);
  document.querySelectorAll("[data-view]").forEach(x => x.setAttribute("aria-pressed", x.dataset.view === S.view));
  document.querySelectorAll("[data-raw]").forEach(x => x.innerHTML = viewHTML(x.dataset.raw, x.dataset.out));
});
const shown = (raw, out, cls) => `<div class="${cls}" data-raw="${esc(raw)}" data-out="${esc(out)}">${viewHTML(raw, out)}</div>`;

// ------------------------------------------------------------------ Home
function renderHome() {
  const hold = keysHTML(S.settings.hotkey);
  const rows = S.history.map(h => `<div class="row" data-id="${h.id}">
      <div class="t num">${fmtDay(h.ts)}<br>${fmtTime(h.ts)}</div>
      <div>${shown(h.raw_text, h.final_text, "final")}${appName(h.app) ? `<div class="from">${esc(appName(h.app))}</div>` : ""}</div>
      <div class="acts"><button class="btn btn-quiet btn-icon" data-act="copy" title="Copy" aria-label="Copy">${ic("copy")}</button><button class="btn btn-quiet btn-icon" data-act="lab" title="Open in Try it" aria-label="Open in Try it">${ic("lab")}</button><button class="btn btn-quiet btn-icon" data-act="del" title="Delete" aria-label="Delete">${ic("trash")}</button></div></div>`).join("");
  $("#p-home").innerHTML = `
    <div class="feature f-teal on-color hero">
      <div>
        <h1 class="display-sm">Hold ${hold} and talk</h1>
        <p class="sub" data-busy data-idle="Clean text appears where your cursor is">Clean text appears where your cursor is</p>
        <div class="rec"><button class="btn btn-on-color" data-rec>${ic("mic")}Start dictating</button>
          <div class="meter" aria-hidden="true">${Array.from({ length: 16 }, () => "<i></i>").join("")}</div></div>
      </div>
      ${mascot("#b8a4ed", "h")}
    </div>
    <div class="section-head"><h2 class="title-lg">History</h2>
      <div class="tools">${viewSwitch()}<div class="searchbar">${ic("search")}<input type="text" id="hist-q" placeholder="Search" aria-label="Search history"></div></div></div>
    <div class="card list-card"><div class="list" id="hist">${rows || `<div class="empty">${mascot("#ffb084", "e")}<p class="title-sm">No dictations yet</p><p>Hold ${hold} and speak</p></div>`}</div></div>`;
  $("#hist").onclick = async e => {
    const b = e.target.closest("[data-act]"); if (!b) return; const id = +b.closest(".row").dataset.id; const h = S.history.find(x => x.id === id);
    if (b.dataset.act === "copy") copy(h.final_text);
    else if (b.dataset.act === "lab") { S.labText = h.raw_text; go("lab"); }
    else { await echo.call("history.delete", { id }); await refreshHistory(); renderHome(); }
  };
  $("#hist-q").oninput = async e => { S.history = await echo.call("history.list", { q: e.target.value }); const keep = e.target.value; renderHome(); const q = $("#hist-q"); q.value = keep; q.focus(); };
  setRecording(S.recording);
}

// ------------------------------------------------------------------ Lab
const SAMPLES = [
  ["Fillers", "um so i think we should meet john at two actually three tomorrow"],
  ["Punctuation", "hey priya comma can you send me the the report before five p m question mark"],
  ["Repeats", "i i want to to buy twenty five apples and uh a dozen eggs from the market"],
  ["New line", "the weather in london is great today new line lets go for a walk"],
];
const CHECKS = [["Numbers match", ["new number", "numbers dropped"]], ["Every “not” kept", ["negation"]], ["No names added", ["new name"]], ["Nothing left out", ["coverage", "length"]], ["Questions stay questions", ["unfinished", "instruction", "question"]]];
function renderLab() {
  const text = S.labText ?? SAMPLES[0][1];
  $("#p-lab").innerHTML = `
    <div class="page-head"><h1 class="display-md">Try it</h1>
      <div class="seg" role="group" aria-label="Cleanup level">${["none", "light", "medium"].map(l => `<button data-l="${l}" aria-pressed="${S.level === l}">${{ none: "Off", light: "Light", medium: "Full" }[l]}</button>`).join("")}</div></div>
    <div class="lab">
      <div class="pane"><div class="pane-head"><label class="title-sm" for="lab-in">You said</label></div>
        <textarea id="lab-in" spellcheck="false" placeholder="Type or paste something messy">${esc(text)}</textarea>
        <div class="chips">${SAMPLES.map(([l], i) => `<button class="chip" data-s="${i}">${l}</button>`).join("")}</div></div>
      <div class="pane"><div class="pane-head"><span class="title-sm">Echo wrote</span>${viewSwitch()}</div>
        <div class="lab-out" id="lab-out" aria-live="polite"></div>
        <div class="actions"><button class="btn btn-primary" id="lab-run">${ic("arrow")}Clean it</button><button class="btn btn-secondary" id="lab-copy">${ic("copy")}Copy</button><span class="pill" id="lab-pill" hidden></span></div></div>
    </div>
    <details class="more" id="lab-more"><summary>Meaning check and levels</summary>
      <div class="checks" id="lab-verdict"></div><div class="compare" id="lab-cmp"></div></details>`;
  document.querySelectorAll("[data-l]").forEach(b => b.onclick = () => { S.level = b.dataset.l; document.querySelectorAll("[data-l]").forEach(x => x.setAttribute("aria-pressed", x.dataset.l === S.level)); run(); });
  document.querySelectorAll("[data-s]").forEach(b => b.onclick = () => { $("#lab-in").value = SAMPLES[+b.dataset.s][1]; run(); });
  $("#lab-run").onclick = run; $("#lab-copy").onclick = () => copy(S.labOut || "");
  $("#lab-in").addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) run(); });
  $("#lab-more").ontoggle = () => compare();
  let last = "";
  async function compare() {
    if (!$("#lab-more").open || !last) return;
    const raw = last, [light, full] = await Promise.all(["light", "medium"].map(level => echo.call("phrase.run", { text: raw, level })));
    const box = $("#lab-cmp"); if (!box || raw !== last) return;
    box.innerHTML = [["Light", light.text], ["Full", full.text]].map(([t, x]) => `<div class="card"><span class="caption">${t}</span><p class="out">${esc(x)}</p></div>`).join("");
  }
  async function run() {
    const raw = $("#lab-in").value.trim(); S.labText = raw; if (!raw) return;
    $("#lab-out").removeAttribute("data-raw"); $("#lab-out").innerHTML = `<span class="muted">Cleaning</span>`;
    try {
      const r = await echo.call("phrase.run", { text: raw, level: S.level });
      const out = $("#lab-out"); if (!out) return;
      S.labOut = r.text; last = raw;
      out.dataset.raw = raw; out.dataset.out = r.text; out.innerHTML = viewHTML(raw, r.text);
      const v = r.verdict || { ok: true, reasons: [] }, has = k => (v.reasons || []).some(x => x.startsWith(k));
      const pill = $("#lab-pill"); pill.hidden = S.level !== "medium"; pill.className = "pill " + (v.ok ? "ok" : "bad"); pill.innerHTML = ic(v.ok ? "check" : "x") + (v.ok ? "Meaning kept" : "Kept your words");
      $("#lab-verdict").innerHTML = CHECKS.map(([label, keys]) => { const ok = !keys.some(has); return `<span class="check ${ok ? "ok" : "bad"}">${ic(ok ? "check" : "x")}${label}</span>`; }).join("");
      compare();
    } catch (e) { $("#lab-out").textContent = e.message; }
  }
  run();
}

// ------------------------------------------------------------------ Dictionary
async function renderDict() {
  const words = await echo.call("dictionary.list");
  $("#p-dict").innerHTML = `
    <div class="page-head"><div><h1 class="display-md">Dictionary</h1><p>Names and terms Echo should always spell your way</p></div></div>
    <div class="feature f-mint"><form class="add-word" id="dict-form">
      <label>Write<input type="text" id="d-term" placeholder="Kubernetes" maxlength="60" required></label>
      <label>When it hears<input type="text" id="d-from" placeholder="cooper nettys (optional)" maxlength="60"></label>
      <button class="btn btn-primary" type="submit">${ic("plus")}Add word</button></form></div>
    <div class="card list-card"><div class="list">${words.map(w => `<div class="row word" data-id="${w.id}"><div class="term">${esc(w.term)}</div><div class="muted">${w.correction_from ? "hears “" + esc(w.correction_from) + "”" : ""}</div><button class="btn btn-quiet btn-icon" title="Delete" aria-label="Delete ${esc(w.term)}">${ic("trash")}</button></div>`).join("") || `<div class="empty">${mascot("#a4d4c5", "d")}<p class="title-sm">No words yet</p><p>Add a name or term above</p></div>`}</div></div>`;
  $("#dict-form").onsubmit = async e => { e.preventDefault(); await echo.call("dictionary.upsert", { term: $("#d-term").value, correction_from: $("#d-from").value }); toast("Added"); renderDict(); };
  $("#p-dict").querySelectorAll(".row button").forEach(b => b.onclick = async () => { await echo.call("dictionary.delete", { id: +b.closest(".row").dataset.id }); renderDict(); });
}


// ------------------------------------------------------------------ Insights
async function renderInsights() {
  const s = await echo.call("insights.get");
  const cards = [["f-ochre", "Words written", s.words], ["f-peach", "Dictations", s.dictations], ["f-mint", "Cleaned up", s.model_edits], ["f-lavender", "Days used", s.days]];
  const by = {}; for (const [a, n] of Object.entries(s.apps || {})) { const k = appName(a) || "Other"; by[k] = (by[k] || 0) + n; }
  const apps = Object.entries(by).sort((a, b) => b[1] - a[1]).slice(0, 6), max = apps[0]?.[1] || 1;
  $("#p-insights").innerHTML = `<div class="page-head"><h1 class="display-md">Insights</h1></div>
    <div class="grid g-stats">${cards.map(([c, l, v]) => `<div class="feature stat ${c}"><span class="v">${v.toLocaleString()}</span><span class="title-sm">${l}</span></div>`).join("")}</div>
    <div class="section-head"><h2 class="title-lg">Where you dictate</h2></div>
    <div class="card">${apps.length ? apps.map(([a, n]) => `<div class="app-row"><span>${esc(a)}</span><span class="track"><i style="width:${(n / max) * 100}%"></i></span><span class="num">${n}</span></div>`).join("") : `<p class="muted">Dictate in any app and it appears here</p>`}</div>`;
}

// ------------------------------------------------------------------ voice enrolment
const ENROLL_LINE = "Echo should type only what I say. I am reading this sentence in my normal voice, at my normal speed, in the room where I usually work.";
async function enrollVoice(button) {
  const line = document.createElement("p"); line.className = "enroll-line"; line.textContent = `Read aloud: “${ENROLL_LINE}”`;
  (button.closest(".set-row") || button.parentElement).after(line);
  button.disabled = true; button.textContent = "Listening 9 s";
  let params = { seconds: 9 };
  try {
    if (!S.status?.desktop) {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true }), rec = new MediaRecorder(stream), chunks = [];
      rec.ondataavailable = e => chunks.push(e.data); rec.start(); await new Promise(r => setTimeout(r, 9000));
      await new Promise(r => { rec.onstop = r; rec.stop(); }); stream.getTracks().forEach(t => t.stop());
      params = { data: await new Promise(r => { const f = new FileReader(); f.onload = () => r(f.result.split(",")[1]); f.readAsDataURL(new Blob(chunks)); }) };
    }
    const res = await echo.call("voice.enroll", params);
    toast(res.ok ? "Echo knows your voice now" : res.reason);
  } catch { toast("Echo could not hear the microphone"); }
  line.remove(); button.disabled = false; button.textContent = "Set up my voice";
}

// ------------------------------------------------------------------ Onboarding
let obStep = 0;
function openOnboarding(n = 0) { obStep = n; $("#ob").classList.add("show"); renderOb(); }
function closeOb() { $("#ob").classList.remove("show"); localStorage.setItem("echo.onboarded", "1"); S.practice = false; go("home"); }
function renderOb() {
  const st = S.status || {}, s = S.settings;
  const steps = [
    { title: "Welcome to Echo", lead: "Hold a key, talk, and get clean text where your cursor is", card: "f-lavender",
      body: `<h3 class="title-md">Your computer</h3>
        <div class="check ok">${ic("check")}<span>Listening: ${st.asr?.ready ? "ready" : "getting ready"}</span></div>
        <div class="check ${st.phraser?.ready ? "ok" : "bad"}">${ic(st.phraser?.ready ? "check" : "x")}<span>Cleanup: ${st.phraser?.ready ? "ready" : "basic only"}</span></div>
        <div class="check ok">${ic("shield")}<span>No account, no cloud</span></div>${mascot("#b8a4ed", "o1")}` },
    { title: "Check your microphone", lead: "Say a few words and watch the bars", card: "f-peach",
      body: `<h3 class="title-md">Microphone</h3><div class="big-meter" aria-hidden="true">${Array.from({ length: 28 }, () => "<i></i>").join("")}</div><div><button class="btn btn-primary" data-rec>${ic("mic")}Start dictating</button></div><p class="sub" id="ob-mic">Press the button, speak, press Stop.</p>` },
    { title: "Learn the shortcut", lead: `Hold ${keyset(s.hotkey).join(" + ")}, speak, let go. Esc cancels`, card: "f-mint",
      body: `<h3 class="title-md">Try it now</h3><div style="font-size:18px">${keysHTML(s.hotkey)}</div><p class="sub" id="ob-key">${st.desktop ? "Waiting for you to hold the keys…" : "Open the desktop app to use the global shortcut. You can still dictate with the button."}</p>` },
    { title: "Practice", lead: "Try saying “um, meet at two, actually three”", card: "f-ochre",
      body: `<h3 class="title-md">Practice</h3><div><button class="btn btn-primary" data-rec>${ic("mic")}Start dictating</button></div><div id="ob-res" class="lab-out" style="min-height:96px;background:rgba(255,255,255,.55)">Your result appears here.</div>` },
  ];
  const cur = steps[obStep];
  $("#ob").innerHTML = `<div class="ob-in"><div><div class="steps">${steps.map((_, i) => `<i class="${i <= obStep ? "on" : ""}"></i>`).join("")}</div>
    <h1 class="display-md">${cur.title}</h1><p class="lead">${cur.lead}</p>
    <div class="ob-actions"><button class="btn btn-primary" id="ob-next">${obStep === steps.length - 1 ? "Finish" : "Continue"}</button>${obStep > 0 ? `<button class="btn btn-secondary" id="ob-back">Back</button>` : ""}<button class="link" id="ob-skip">Skip setup</button></div></div>
    <div class="feature ob-card ${cur.card}">${cur.body}</div></div>`;
  S.practice = obStep === 3;
  $("#ob-next").onclick = () => obStep === steps.length - 1 ? closeOb() : (obStep++, renderOb());
  $("#ob-back")?.addEventListener("click", () => { obStep--; renderOb(); });
  $("#ob-skip").onclick = closeOb;
  setRecording(S.recording);
}
function practiceShow(res) { const e = $("#ob-res"); if (e) e.innerHTML = diffHTML(res.raw, res.text); }

// ------------------------------------------------------------------ boot
async function refreshHistory() { S.history = await echo.call("history.list", { limit: 100 }); }
function setStatus(st) {
  S.status = st;
  const ok = st.asr?.ready;
  $("#st-hold").innerHTML = st.desktop && S.settings ? `Hold ${keysHTML(S.settings.hotkey)}` : "";
}
echo.on("engine.ready", st => { setStatus(st); renderSettings(); });
echo.on("audio.level", d => onLevel(d.level));
echo.on("session.state", d => {
  const rec = d.state === "recording"; if (rec !== S.recording && S.status?.desktop) setRecording(rec);
  if (rec) { const k = $("#ob-key"); if (k) k.textContent = "Heard it. Keep speaking, then release."; }
  const b = document.querySelectorAll("[data-busy]"); b.forEach(e => e.textContent = ({ transcribing: "Transcribing", editing: "Cleaning up", inserting: "Inserting" })[d.state] || e.dataset.idle || "");
});
echo.on("result.final", r => handleResult(r));
echo.on("error", e => toast(e.message));

if (location.search.includes("still")) document.documentElement.classList.add("still");
(async function boot() {
  $("#brand-mark").innerHTML = mascot("#b8a4ed", "br");
  if (!location.search.includes("still")) echo.connect();
  S.settings = await echo.call("settings.get");
  S.level = S.settings.level;
  setStatus(await echo.call("app.hello"));
  await refreshHistory();
  go("home");
  if (location.hash) go(location.hash.slice(1));
  if (!localStorage.getItem("echo.onboarded") && !location.hash) openOnboarding(0);
  startupChecks();
  setInterval(async () => { if (!S.status?.asr?.ready) setStatus(await echo.call("status.get")); }, 3000);
})();
window.addEventListener("hashchange", () => go(location.hash.slice(1) || "home"));
