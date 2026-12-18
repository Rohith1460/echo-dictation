/* Speech models, API service, Windows options, the microphone prompt and the update popup. */
"use strict";

const PC = { calib: null, percent: {} };
const MODEL_NAMES = { "tiny.en": "Tiny", "base.en": "Base", "small.en": "Small", "small": "Small, any language", "medium.en": "Medium" };
const mbText = mb => mb >= 1000 ? (mb / 1024).toFixed(1) + " GB" : mb + " MB";

async function speechHTML(s, row, sel) {
  const source = row("Where speech is recognised", s.asr_provider === "api" ? "Your audio is sent to the service below" : "Nothing leaves this computer",
    sel("x-provider", [["local", "On this PC"], ["api", "API service"]], s.asr_provider, "Where speech is recognised"));
  const lang = row("Language", "Other languages are experimental", sel("s-lang", [["en", "English"], ["auto", "Detect"]], s.language, "Language"));
  if (s.asr_provider === "api") {
    const field = (id, val, label, type = "text", hint = "") => `<input id="${id}" type="${type}" value="${esc(val)}" aria-label="${label}" placeholder="${esc(hint)}" autocomplete="off" spellcheck="false">`;
    return source
      + row("Address", "OpenAI or any compatible server, for example on another computer: http://192.168.1.20:8000/v1", field("x-url", s.api_url, "Address"))
      + row("API key", s.api_key_set ? "Saved, encrypted for your Windows account" : "Leave empty if your server needs none", field("x-key", "", "API key", "password", s.api_key_set ? "••••••••" : ""))
      + row("Speech model", "", field("x-asr-model", s.api_asr_model, "Speech model"))
      + row("Cleanup model", "Leave empty to keep Echo’s own cleanup on this PC", field("x-clean-model", s.api_clean_model, "Cleanup model"))
      + row("Check the connection", "", `<button class="btn btn-secondary btn-sm" id="x-test">Test</button>`)
      + lang;
  }
  const list = await echo.call("models.list");
  const rec = PC.calib?.recommended;
  const rows = list.models.map(m => {
    const timed = PC.calib?.models.find(r => r.name === m.name);
    const note = [m.note, mbText(m.mb), timed ? `about ${timed.seconds} s for a 5 s sentence${timed.measured ? "" : " (estimate)"}: ${timed.verdict}` : ""].filter(Boolean).join(" · ");
    const pct = PC.percent[m.name];
    const ctl = m.name === list.current ? `<span class="pill ok">${ic("check")}In use</span>`
      : m.installed ? `<button class="btn btn-secondary btn-sm" data-use="${m.name}">Use</button>`
      : list.downloading === m.name ? `<span class="badge badge-pill">Downloading</span>`
      : `<button class="btn btn-quiet btn-sm" data-get="${m.name}" ${list.downloading ? "disabled" : ""}>Download</button>`;
    return row(`${MODEL_NAMES[m.name] || m.name}${m.name === rec ? ' <span class="pill ok">Recommended</span>' : ""}`, note, ctl);
  }).join("");
  const hw = PC.calib?.hardware;
  return source
    + row("Which model suits this PC?", hw ? `${hw.cores} cores · ${hw.ram_gb} GB memory · ${hw.gpu ? "NVIDIA graphics" : "no NVIDIA graphics"}` : "Times a short clip on your computer. Takes a few seconds", `<button class="btn btn-secondary btn-sm" id="x-calibrate">Test my PC</button>`)
    + rows + lang;
}

function bindSpeech(save) {
  const set = async patch => { await save(patch); renderSettings(); };
  $("#x-provider").onchange = e => set({ asr_provider: e.target.value });
  const input = (id, key) => { const el = $(id); if (el) el.onchange = () => set({ [key]: el.value.trim() }); };
  input("#x-url", "api_url"); input("#x-asr-model", "api_asr_model"); input("#x-clean-model", "api_clean_model");
  const k = $("#x-key"); if (k) k.onchange = () => k.value && set({ api_key: k.value });
  const t = $("#x-test"); if (t) t.onclick = async () => { t.disabled = true; t.textContent = "Testing"; const r = await echo.call("service.test"); toast(r.ok ? "Connected" : r.reason); t.disabled = false; t.textContent = "Test"; };
  const c = $("#x-calibrate"); if (c) c.onclick = async () => {
    c.disabled = true; c.textContent = "Testing";
    try { PC.calib = await echo.call("models.calibrate"); } catch (e) { toast(e.message); }
    renderSettings();
  };
  document.querySelectorAll("[data-get]").forEach(b => b.onclick = async () => { const r = await echo.call("models.download", { name: b.dataset.get }); if (!r.ok) toast(r.reason); renderSettings(); });
  document.querySelectorAll("[data-use]").forEach(b => b.onclick = async () => { await save({ asr_model: b.dataset.use }); toast("Loading the model"); });
}

const MOODS = ["Tuning in", "Warming up the ears", "Catching every word", "Untangling the ums", "Polishing sentences", "Echoing along"];
const mood = () => MOODS[Math.floor(Date.now() / 2600) % MOODS.length] + "…";
function dock(name, pct) {
  let d = $("#dock");
  if (!d) { d = document.createElement("div"); d.id = "dock"; d.className = "dock"; d.setAttribute("role", "status"); document.body.append(d); }
  d.hidden = false;
  d.innerHTML = `<span class="mood">${mood()}</span><span class="what">Downloading ${esc(name)} · ${pct}%</span><progress max="100" value="${pct}"></progress>`;
}
echo.on("models.download", d => {
  PC.percent[d.name] = d.percent || 0;
  if (d.error) toast("Download failed: " + d.error);
  if (d.done) toast(`${MODEL_NAMES[d.name] || d.name} is ready to use`);
  if (d.done || d.error) { if ($("#dock")) $("#dock").hidden = true; }
  else dock(MODEL_NAMES[d.name] || d.name, d.percent || 0);
  // the list only changes when a download starts or ends
  if (prefsOpen() && prefs.tab === "models" && (d.done || d.error)) renderSettings();
});

async function systemHTML(s, row, tog) {
  const mic = (await echo.call("system.mic")).state;
  const text = { ok: "Echo listens only while you hold your shortcut", blocked: "Windows is blocking the microphone", missing: "No microphone found" }[mic];
  return row("Start Echo when Windows starts", "It waits in the system tray", tog("x-startup", !!s.startup, "Start with Windows"))
    + row("Use the microphone", text, `${mic === "blocked" ? `<button class="btn btn-quiet btn-sm" id="x-mic">Windows settings</button>` : ""}${tog("s-mic", s.mic_consent === "allow", "Use the microphone")}`)
    + row("Check for updates", "Asks GitHub for the newest version when Echo opens", tog("x-updates", s.check_updates !== false, "Check for updates"))
    + row("Version", "", `<span class="muted" id="x-version">${esc(S.status?.version || "")}</span><button class="btn btn-quiet btn-sm" id="x-check">Check now</button>`);
}

function bindSystem(save) {
  const flip = (id, fn) => { const el = $(id); el.onclick = () => { const on = el.getAttribute("aria-checked") !== "true"; el.setAttribute("aria-checked", on); fn(on); }; };
  flip("#x-startup", async on => { S.settings = await echo.call("system.startup", { on }); toast("Saved"); });
  flip("#x-updates", on => save({ check_updates: on }));
  if ($("#x-mic")) $("#x-mic").onclick = () => echo.call("system.mic_settings");
  $("#s-mic").onclick = () => { const v = $("#s-mic").getAttribute("aria-checked") !== "true"; $("#s-mic").setAttribute("aria-checked", v); save({ mic_consent: v ? "allow" : "deny" }); };
  $("#x-check").onclick = async () => { const u = await echo.call("update.check"); if (u.available) askUpdate(u); else toast(u.latest ? "You have the latest version" : "This build does not check for updates"); };
}

// ------------------------------------------------------------------ prompts that stay on screen
function prompt2(title, text, primary, secondary, onPrimary, onSecondary) {
  let m = $("#modal");
  if (!m) { m = document.createElement("div"); m.id = "modal"; m.className = "modal"; m.setAttribute("role", "alertdialog"); document.body.append(m); }
  m.innerHTML = `<div class="card"><h2 class="title-lg">${esc(title)}</h2><p>${esc(text)}</p><div class="ob-actions"><button class="btn btn-primary" id="m-yes">${esc(primary)}</button><button class="btn btn-secondary" id="m-no">${esc(secondary)}</button></div></div>`;
  m.hidden = false;
  $("#m-yes").onclick = onPrimary;
  $("#m-no").onclick = () => { m.hidden = true; onSecondary?.(); };
  $("#m-yes").focus();
}

function askUpdate(u) {
  prompt2("A new version is ready", `Echo ${u.latest} is available. You have ${u.current}. Your settings and history stay.`, "Update now", "Later", async () => {
    $("#m-yes").disabled = true; $("#m-yes").textContent = "Downloading";
    const r = await echo.call("update.run");
    if (!r.ok) { toast("The update could not start"); $("#modal").hidden = true; }
  });
}

function askMicConsent() {
  const answer = async mic_consent => { S.settings = await echo.call("settings.set", { patch: { mic_consent } }); $("#modal").hidden = true; renderSettings(); };
  prompt2("Use your microphone?", "Echo listens only while you hold your shortcut.", "Allow", "Don’t allow", () => answer("allow"), () => answer("deny"));
}
echo.on("mic.ask", askMicConsent);

async function startupChecks() {
  if (!S.status?.desktop) return;
  if (!S.settings.mic_consent) askMicConsent();
  else if (S.settings.mic_consent === "allow" && (await echo.call("system.mic")).state === "blocked")
    prompt2("Windows is blocking the microphone", "Turn microphone access on for desktop apps, then try again.", "Open settings", "Not now", () => echo.call("system.mic_settings"));
  if (S.settings.check_updates !== false) { const u = await echo.call("update.check"); if (u.available) askUpdate(u); }
}
