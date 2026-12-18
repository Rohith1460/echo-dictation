/* Settings: a window over the current screen, with one section at a time. Also records the two-key shortcut. */
"use strict";

const PREFS = [["general", "General", "gear"], ["voice", "Voice", "mic"], ["models", "Speech models", "pulse"], ["windows", "Windows", "shield"], ["privacy", "History", "book"]];
const prefs = { tab: "general", back: null, recording: false };
const prefsOpen = () => !!$("#prefs") && !$("#prefs").hidden;

function openSettings() {
  let w = $("#prefs");
  if (!w) {
    w = document.createElement("div"); w.id = "prefs"; w.className = "prefs"; w.hidden = true;
    w.innerHTML = `<div class="prefs-box" role="dialog" aria-modal="true" aria-labelledby="prefs-title">
      <header><h2 id="prefs-title" class="title-lg">Settings</h2><button class="prefs-x" aria-label="Close settings">${ic("x")}</button></header>
      <nav aria-label="Settings sections"></nav><div class="prefs-body" id="prefs-body"></div></div>`;
    document.body.append(w);
    w.addEventListener("mousedown", e => { if (e.target === w) closeSettings(); });
    w.querySelector(".prefs-x").onclick = closeSettings;
  }
  if (w.hidden) prefs.back = document.activeElement;
  w.hidden = false;
  renderSettings();
  w.querySelector(".prefs-x").focus();
}
function closeSettings() {
  if (!prefsOpen()) return;
  $("#prefs").hidden = true; prefs.recording = false; prefs.back?.focus();
}
document.addEventListener("keydown", e => { if (e.key === "Escape" && !prefs.recording && !($("#modal") && !$("#modal").hidden)) closeSettings(); });

async function renderSettings() {
  if (!prefsOpen()) return;
  const s = S.settings;
  const sel = (id, opts, cur, label) => `<select id="${id}" aria-label="${label}">${opts.map(([v, l]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${l}</option>`).join("")}</select>`;
  const row = (l, d, ctl) => `<div class="set-row"><div><div class="l">${l}</div>${d ? `<div class="d">${d}</div>` : ""}</div><div class="ctl">${ctl}</div></div>`;
  const tog = (id, on, label) => `<button class="switch" role="switch" id="${id}" aria-checked="${on}" aria-label="${label}"></button>`;
  const tab = prefs.tab;
  $("#prefs nav").innerHTML = PREFS.map(([id, label, icon]) => `<button data-tab="${id}" ${id === tab ? 'aria-current="page"' : ""}>${ic(icon)}<span>${label}</span></button>`).join("");
  document.querySelectorAll("#prefs nav button").forEach(b => b.onclick = () => { prefs.tab = b.dataset.tab; prefs.recording = false; renderSettings(); $("#prefs-body").scrollTop = 0; });

  let html = "";
  if (tab === "general") {
    html = row("Shortcut", "Hold both keys to talk. Tap them twice for hands-free, Esc cancels", `${keysHTML(s.hotkey)}<button class="btn btn-secondary btn-sm" id="s-keys">Change</button>`)
      + `<div id="recorder" hidden></div>`
      + row("Cleanup", "Full fixes fillers, punctuation and corrections", sel("s-level", [["none", "Off"], ["light", "Light"], ["medium", "Full"]], s.level, "Cleanup"))
      + row("Insert into the app you’re using", "", tog("s-auto", !!s.auto_insert, "Insert automatically"));
  } else if (tab === "voice") {
    const voice = await echo.call("voice.status");
    html = row("Reduce background noise", "Leave off when other people are talking", tog("s-noise", s.noise_filter !== "off", "Reduce background noise"))
      + row("Only my voice", voice.enrolled ? "Ignores other speakers when you’re quiet" : "Read two sentences once", voice.enrolled ? `<button class="btn btn-quiet btn-sm" id="s-enroll">Record again</button><button class="btn btn-quiet btn-sm" id="s-forget">Forget</button>${tog("s-lock", s.voice_lock !== false, "Only my voice")}` : `<button class="btn btn-secondary btn-sm" id="s-enroll">${ic("mic")}Set up my voice</button>`);
  } else if (tab === "models") html = await speechHTML(s, row, sel);
  else if (tab === "windows") html = await systemHTML(s, row, tog);
  else html = row("Keep dictations for", "", sel("s-ret", [["7", "7 days"], ["30", "30 days"], ["365", "1 year"], ["0", "Forever"]], String(s.retention_days), "Keep history for"))
      + row("Delete all history", "This can’t be undone", `<button class="btn btn-danger btn-sm" id="s-wipe">${ic("trash")}Delete</button>`)
      + row("Setup guide", "", `<button class="btn btn-quiet btn-sm" id="s-ob">Run again</button>`);
  if (!prefsOpen() || prefs.tab !== tab) return;      // closed or switched while loading
  $("#prefs-body").innerHTML = `<h3 class="title-md">${PREFS.find(p => p[0] === tab)[1]}</h3>${html}`;

  const save = async patch => {
    try { S.settings = await echo.call("settings.set", { patch }); setStatus(S.status); toast("Saved"); } catch (e) { toast(e.message); }
  };
  const on = (id, event, fn) => { const el = $(id); if (el) el[event] = fn; };
  const flip = (id, fn) => on(id, "onclick", () => { const el = $(id), v = el.getAttribute("aria-checked") !== "true"; el.setAttribute("aria-checked", v); fn(v); });
  on("#s-keys", "onclick", () => recordShortcut(save));
  on("#s-level", "onchange", e => { S.level = e.target.value; save({ level: e.target.value }); });
  flip("#s-auto", v => save({ auto_insert: v }));
  flip("#s-noise", v => save({ noise_filter: v ? "auto" : "off" }));
  flip("#s-lock", v => save({ voice_lock: v }));
  on("#s-enroll", "onclick", async e => { await enrollVoice(e.currentTarget); renderSettings(); });
  on("#s-forget", "onclick", async () => { await echo.call("voice.forget"); renderSettings(); });
  on("#s-ret", "onchange", e => save({ retention_days: +e.target.value }));
  on("#s-wipe", "onclick", async () => { if (confirm("Delete every saved dictation? This cannot be undone.")) { await echo.call("history.delete", {}); await refreshHistory(); go(S.page); toast("History deleted"); } });
  on("#s-ob", "onclick", () => { closeSettings(); openOnboarding(0); });
  if (tab === "models") { on("#s-lang", "onchange", e => save({ language: e.target.value })); bindSpeech(save); }
  if (tab === "windows") bindSystem(save);
}

// ------------------------------------------------------------------ two-key shortcut recorder
const CODE_NAMES = { ControlLeft: "lctrl", ControlRight: "rctrl", AltLeft: "lalt", AltRight: "ralt", ShiftLeft: "lshift", ShiftRight: "rshift", MetaLeft: "lwin", MetaRight: "rwin" };
let onShortcut = null;
echo.on("shortcut.captured", r => onShortcut?.(r));

async function recordShortcut(save) {
  const box = $("#recorder");
  box.hidden = false; box.className = "recorder"; prefs.recording = true;
  box.innerHTML = `<p class="title-sm">Press two keys together</p><p class="d" role="alert" id="rec-why">Allowed: Win + Alt, Win + Shift or Ctrl + Alt. Esc cancels.</p>`;
  const desktop = S.status?.desktop;
  let stop = () => {};
  const finish = async r => {
    if (!prefs.recording) return;
    if (r.cancelled) { stop(); renderSettings(); return; }
    if (r.ok) { stop(); await save({ hotkey: r.keys }); renderSettings(); return; }
    $("#rec-why").textContent = `Not allowed: ${r.reason}. Try two other keys.`;
    $("#rec-why").classList.add("bad");
    if (desktop) setTimeout(() => prefs.recording && echo.call("shortcut.record"), 700);
  };
  const timer = setTimeout(() => { stop(); renderSettings(); }, 30000);
  stop = () => { prefs.recording = false; clearTimeout(timer); onShortcut = null; };
  if (desktop) { onShortcut = finish; await echo.call("shortcut.record"); return; }
  // in a browser (the demo) the keys are read from the page instead
  const held = [];
  const down = async e => {
    e.preventDefault(); e.stopPropagation();
    if (e.repeat) return;
    if (e.key === "Escape") return finish({ cancelled: true });
    held.push(CODE_NAMES[e.code] || e.key.toLowerCase());
    if (held.length === 2 || !CODE_NAMES[e.code]) { const keys = held.splice(0); finish(await echo.call("shortcut.check", { keys })); }
  };
  const up = () => { held.length = 0; };
  document.addEventListener("keydown", down, true); document.addEventListener("keyup", up, true);
  const end = stop; stop = () => { end(); document.removeEventListener("keydown", down, true); document.removeEventListener("keyup", up, true); };
}
