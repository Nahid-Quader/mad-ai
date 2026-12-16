// MAD AI prototype front end: plain JavaScript, no build step.
const $ = (id) => document.getElementById(id);
const state = { code: localStorage.getItem("madai_code") || "", equipment: null, caseId: null, photos: [],
                lang: localStorage.getItem("madai_lang") === "en" ? "en" : "bn", caseLang: null };
// G3: the language of the open case (or of the start screen): Bangla by default, or English.
const lang = () => state.caseLang || state.lang;
const L = (bn, en) => (lang() === "en" ? en : bn);

function show(view) {
  for (const v of document.querySelectorAll(".view")) v.hidden = v.id !== view;
  window.scrollTo(0, 0);
}

function toast(msg) {
  const t = $("toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast.timer);
  // Long messages (like how to unblock the microphone) stay longer so they can be read.
  toast.timer = setTimeout(() => (t.hidden = true), Math.max(5000, msg.length * 70));
}

async function api(path, opts = {}) {
  // X-Pinggy-No-Screen: a free test-link service puts its own warning page in front of browser
  // requests (16 Dec: a reply came back as that page); the header skips it, other links ignore it.
  opts.headers = Object.assign({ "X-Access-Code": state.code, "X-Pinggy-No-Screen": "1" }, opts.headers || {});
  const res = await fetch(path, opts);
  if (res.status === 401) {
    // A code that worked before: the app was started again with a new code (Nahid, 16 Dec).
    $("codeChanged").hidden = !state.codeOk;
    $("codeInput").value = "";
    notBusy();
    show("viewCode");
    throw new Error("ভুল অ্যাক্সেস কোড");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error((data && data.detail) || `Error ${res.status}`);
  // Not our JSON (a page from the link service or the network): say so instead of breaking.
  if (data === null) throw new Error("সংযোগে সমস্যা: উত্তর আসেনি (connection problem). পেজটি reload করে আবার চেষ্টা করুন।");
  state.codeOk = true;  // this code has worked: a later 401 means it was changed
  return data;
}

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// Very small Markdown: paragraphs, **bold**, numbered and bullet lists, citation marks [n].
function renderMarkdown(md) {
  const lines = esc(md).split("\n");
  let html = "", list = null;
  const inline = (s) => s
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .replace(/\[(\d+)\]/g, '<button type="button" class="cite" data-n="$1" aria-label="ম্যানুয়াল পৃষ্ঠা $1">$1</button>');
  const close = () => { if (list) { html += `</${list}>`; list = null; } };
  for (const raw of lines) {
    const line = raw.trimEnd();
    let m;
    if ((m = line.match(/^\s*\d+[.)]\s+(.*)/))) {
      if (list !== "ol") { close(); html += "<ol>"; list = "ol"; }
      html += `<li>${inline(m[1])}</li>`;
    } else if ((m = line.match(/^\s*[-*•]\s+(.*)/))) {
      if (list !== "ul") { close(); html += "<ul>"; list = "ul"; }
      html += `<li>${inline(m[1])}</li>`;
    } else if (!line.trim()) {
      close();
    } else {
      close();
      const h = line.match(/^#+\s+(.*)/);
      html += `<p>${h ? `<b>${inline(h[1])}</b>` : inline(line)}</p>`;
    }
  }
  close();
  return html;
}

function addMessage(role, text, citations = [], photoCount = 0, meta = {}) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  if (role === "assistant") {
    div.innerHTML = renderMarkdown(text);
    div.refs = citations;  // used when a reference number is tapped
    // Show the page on each reference button ("পৃ. 197"), so it is clear where it points.
    for (const b of div.querySelectorAll(".cite")) {
      const ref = citations.find((c) => String(c.n) === b.dataset.n);
      if (ref) b.textContent = `পৃ. ${ref.pages}`;
    }
    if (citations.length) {
      const src = document.createElement("div");
      src.className = "sources";
      src.innerHTML = "<b>ম্যানুয়াল রেফারেন্স (চাপুন):</b> " + citations.map((c) =>
        `<button type="button" class="srcbtn" data-n="${c.n}">${c.n} · পৃষ্ঠা ${esc(c.pages)}</button>`).join(" ");
      div.appendChild(src);
    }
    if (window.speechSynthesis) {
      const say = document.createElement("button");
      say.type = "button"; say.className = "saybtn"; say.textContent = L("🔊 শুনুন", "🔊 Listen");
      say.onclick = () => speak(text, say);
      div.appendChild(say);
    }
    if (meta.ask) div.appendChild(askTools(meta.ask, meta.waiting));
    if (meta.stage === "escalate") div.appendChild(emailButton());
  } else if (role === "user") {
    div.textContent = text;
    if (photoCount) div.appendChild(messagePhotos(photoCount, meta.blobs, meta.id));
  } else {
    div.textContent = text;
  }
  $("messages").appendChild(div);
  div.scrollIntoView({ behavior: "smooth", block: "end" });
}

// ---------- Answering the AI's questions with one tap ----------
// The AI asks one question or gives one instruction at a time. The technician answers with a tap
// (Yes / No, a number, Done / Problem) or says they cannot. The server then shows the next
// question itself, or asks the AI when the answer changes the plan. Typing or speaking a message
// always works as well.
function askTools(ask, waiting) {
  const box = document.createElement("div");
  box.className = "asktools";
  if (waiting) {
    const row = document.createElement("div");
    row.className = "answer";
    const btn = (value, label, cls = "") =>
      `<button type="button" class="${cls}" data-v="${value}">${label}</button>`;
    if (ask.answer_type === "yes_no") row.innerHTML = btn("yes", L("হ্যাঁ", "Yes"), "yes") + btn("no", L("না", "No"), "no");
    else if (ask.answer_type === "done") row.innerHTML = btn("done", L("✓ হয়েছে", "✓ Done"), "yes") + btn("problem", L("✗ সমস্যা", "✗ Problem"), "no");
    // A component test's result (generator): PASS / FAIL / INCONCLUSIVE / NOT APPLICABLE / NOT TESTED
    else if (ask.answer_type === "test") row.innerHTML = btn("pass", "✓ PASS", "yes") + btn("fail", "✗ FAIL", "no")
      + btn("inconclusive", L("? অনিশ্চিত (Inconclusive)", "? Inconclusive")) + btn("na", L("প্রযোজ্য নয় (N/A)", "Not applicable"));
    else if (ask.answer_type === "number") {
      row.innerHTML = `<input type="number" inputmode="decimal" step="any" placeholder="${L("সংখ্যা", "Number")}">
        <span class="unit">${esc(ask.unit || "")}</span><button type="button" class="yes num">${L("পাঠান", "Send")}</button>`;
      const input = row.querySelector("input");
      row.querySelector(".num").onclick = () => { if (input.value.trim()) answer(input.value.trim(), box); };
      input.onkeydown = (e) => { if (e.key === "Enter") row.querySelector(".num").click(); };
    } else {
      row.innerHTML = `<p class="hint">${ask.answer_type === "photo"
        ? L("📷 দিয়ে ছবি তুলে পাঠান।", "Take a photo with 📷 and send it.")
        : L("নিচে লিখে" + (voiceOk() ? " বা 🎤 বলে" : "") + " উত্তর দিন।",
            "Type" + (voiceOk() ? " or 🎤 speak" : "") + " your answer below.")}</p>`;
    }
    row.insertAdjacentHTML("beforeend", ask.answer_type === "test"
      ? btn("not_tested", L("পরীক্ষা করা যায়নি (Not tested)", "Not tested"), "unknown")
      : btn("unknown", L("জানি না / পারছি না", "Don't know / can't check"), "unknown"));
    for (const b of row.querySelectorAll("button[data-v]")) b.onclick = () => answer(b.dataset.v, box);
    box.appendChild(row);
  }
  if (ask.why) {
    const why = document.createElement("button");
    why.type = "button"; why.className = "why"; why.textContent = L("কেন?", "Why?");
    const text = document.createElement("p");
    text.className = "whytext"; text.hidden = true; text.textContent = ask.why;
    why.onclick = () => { text.hidden = !text.hidden; };
    box.append(why, text);
  }
  return box;
}

// Only the newest question takes answers: older answer buttons are removed.
function clearAnswerButtons() {
  for (const el of document.querySelectorAll(".asktools .answer, .retry")) el.remove();
}

function showReplies(messages) {
  for (const m of messages) {
    if (m.role === "assistant") {
      addMessage("assistant", m.text, m.citations || [], 0, { id: m.id, ai: m.ai, ask: m.ask, stage: m.stage, waiting: !!m.ask });
    } else if (m.role === "user") {
      addMessage("user", m.text);
    }
  }
}

async function answer(value, box) {
  clearAnswerButtons();
  $("typing").hidden = false; $("sendBtn").disabled = true;
  try {
    const r = await api(`/api/cases/${state.caseId}/answer`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ value }),
    });
    showReplies(r.messages);
  } catch (e) {
    await resumeCase(state.caseId);  // show what was saved (the answer is kept even if the AI failed)
    addMessage("error", "⚠ " + e.message);
  } finally {
    $("typing").hidden = true; $("sendBtn").disabled = false;
  }
}

// After an AI error the tap answers are saved; this sends them again.
function retryButton() {
  const b = document.createElement("button");
  b.type = "button"; b.className = "primary retry"; b.textContent = "↻ আবার চেষ্টা করুন (Try again)";
  b.onclick = async () => {
    b.disabled = true; $("typing").hidden = false;
    try {
      const r = await api(`/api/cases/${state.caseId}/continue`, { method: "POST" });
      b.remove();
      showReplies(r.messages);
    } catch (e) { toast(e.message); b.disabled = false; }
    finally { $("typing").hidden = true; }
  };
  $("messages").appendChild(b);
}

// ---------- Start screen ----------
// Modules (Elevator, Generator, ...): each has its own equipment, safety notice and emergency text.
async function loadModules() {
  const list = await api("/api/modules");
  state.modules = Object.fromEntries(list.map((m) => [m.id, m]));
  const box = $("moduleList");
  box.innerHTML = "";
  for (const m of list) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "card"; b.dataset.id = m.id;
    b.innerHTML = `<b>${esc(m.icon || "")} ${esc(m.name)}</b> <span class="en">(${esc(m.name_en)})</span>`;
    b.onclick = () => selectModule(m.id);
    box.appendChild(b);
  }
  $("moduleBox").hidden = list.length < 2;  // only one module: nothing to choose
  const last = localStorage.getItem("madai_module");
  await selectModule(state.modules[last] ? last : (list[0] || {}).id);
}

async function selectModule(id) {
  const m = (state.modules || {})[id];
  if (!m) return loadEquipment("");
  state.module = id;
  localStorage.setItem("madai_module", id);
  loadProjects().then(() => { showProjectNote(); if (document.activeElement === $("siteInput")) showProjectSuggestions(); });
  for (const c of $("moduleList").children) c.classList.toggle("selected", c.dataset.id === id);
  if (m.notice) $("startNotice").innerHTML = m.notice;
  if (m.site_placeholder) $("siteInput").placeholder = m.site_placeholder;
  state.equipment = null;
  $("startBtn").disabled = true;
  // Numbered machines (generators: Product Number)
  state.unit = null;
  $("unitBox").hidden = !m.units;
  if (m.units) {
    $("unitTitle").textContent = m.units.label_bn || m.units.label;
    $("unitInput").placeholder = m.units.placeholder || m.units.label;
    loadUnits();
  }
  await loadEquipment(id);
}

// ---------- Machines (generators by Product Number) and their record (G2) ----------
const unitKey = (s) => s.trim().split(/\s+/).join(" ").toUpperCase();

async function loadUnits() {
  const m = state.modules[state.module];
  if (!m || !m.units) return;
  const project = $("siteInput").value.trim();
  let list = [];
  try {
    list = await api(`/api/units?module=${encodeURIComponent(state.module)}&project=${encodeURIComponent(project)}`);
  } catch (e) { toast(e.message); }
  state.units = list;
  const box = $("unitList");
  box.innerHTML = list.length ? "" : `<p class="muted">${project
    ? "এই প্রজেক্টে এখনো কোনো জেনারেটর নেই। নিচে Product Number লিখে যোগ করুন।"
    : "প্রজেক্টের নাম লিখুন, অথবা নিচে Product Number লিখুন।"}</p>`;
  for (const u of list.slice(0, 12)) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "card"; b.dataset.id = u.unit_id;
    const rec = u.record || {};
    const what = [rec.generator_brand, rec.engine_model, rec.prime_kva && rec.prime_kva.value + " kVA"]
      .map((x) => (x && x.value) || x).filter(Boolean).join(" · ");
    const mt = u.maintenance || {};
    const badge = mt.overdue ? `<span class="badge overdue">🔧 ${mt.overdue} overdue</span>`
      : mt.soon ? `<span class="badge soon">🔧 ${mt.soon} due soon</span>` : "";
    b.innerHTML = `<b>${esc(u.unit_id)}</b> ${esc(u.name || "")} ${badge}
      <div class="meta">${esc(what || "রেকর্ড খালি (record empty)")} · কেস: ${u.cases}${project ? "" : " · " + esc(u.project)}</div>`;
    b.onclick = () => selectUnit(u.unit_id);
    box.appendChild(b);
  }
  if (state.unit) markUnit();
}

function markUnit() {
  for (const c of $("unitList").children) c.classList && c.classList.toggle("selected", c.dataset.id === state.unit);
  $("unitSel").hidden = !state.unit;
  if (state.unit) $("unitSel").querySelector("span").textContent = `বাছাই: ${state.unit}`;
}

function selectUnit(id) {
  state.unit = unitKey(id);
  const u = (state.units || []).find((x) => x.unit_id === state.unit);
  if (u && u.project && !$("siteInput").value.trim()) { $("siteInput").value = u.project; showProjectNote(); }
  markUnit();
}

$("unitAdd").onclick = async () => {
  const id = unitKey($("unitInput").value);
  if (!id) { toast("Product Number লিখুন। (Enter the Product Number.)"); $("unitInput").focus(); return; }
  try {
    const exists = await api(`/api/units/${encodeURIComponent(state.module)}/${encodeURIComponent(id)}`).catch(() => null);
    if (!exists) {
      await api("/api/units", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ module: state.module, unit_id: id, project: $("siteInput").value }) });
    }
    $("unitInput").value = "";
    await loadUnits();
    selectUnit(id);
    if (!exists) openUnitRecord();  // a new generator: fill in what is known
  } catch (e) { toast(e.message); }
};
$("unitInput").onkeydown = (e) => { if (e.key === "Enter") $("unitAdd").click(); };
$("unitEdit").onclick = () => openUnitRecord();

async function openUnitRecord() {
  const m = state.modules[state.module];
  if (!state.unit || !m) return;
  let unit;
  try {
    unit = await api(`/api/units/${encodeURIComponent(state.module)}/${encodeURIComponent(state.unit)}`);
  } catch (e) { toast(e.message); return; }
  $("unitDlgId").textContent = unit.unit_id;
  $("unitName").value = unit.name || "";
  const box = $("unitFields");
  box.innerHTML = "";
  for (const g of m.record || []) {
    box.insertAdjacentHTML("beforeend", `<h3>${esc(g.title)}</h3>`);
    for (const f of g.fields) {
      const item = unit.record[f.key] || {};
      const list = f.options && f.options.length ? `dl-${f.key}` : "";
      box.insertAdjacentHTML("beforeend", `<label>${esc(f.label)}${f.unit ? " (" + esc(f.unit) + ")" : ""}
        ${item.source === "technician" ? '<span class="src">টেকনিশিয়ান</span>' : ""}
        <input data-key="${esc(f.key)}" value="${esc(item.value || "")}" maxlength="200" ${list ? `list="${list}"` : ""} autocomplete="off">
        ${list ? `<datalist id="${list}">${f.options.map((o) => `<option value="${esc(o)}">`).join("")}</datalist>` : ""}</label>`);
    }
  }
  // The key for the yellow label only when a field has it (Nahid, 16 Dec: confusing otherwise).
  $("unitSrcKey").hidden = !Object.values(unit.record || {}).some((i) => i && i.source === "technician");
  $("unitDialog").showModal();
}

$("unitSave").onclick = async () => {
  const values = {};
  for (const i of $("unitFields").querySelectorAll("input[data-key]")) values[i.dataset.key] = i.value;
  try {
    await api("/api/units", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ module: state.module, unit_id: state.unit, project: $("siteInput").value,
                             name: $("unitName").value, values }) });
    $("unitDialog").close();
    toast("রেকর্ড সংরক্ষণ হয়েছে। (Saved.)");
    loadUnits();
  } catch (e) { toast(e.message); }
};
$("unitClose").onclick = () => $("unitDialog").close();

// ---------- Preventive maintenance of the chosen machine (M4) ----------
const DUE_TEXT = { overdue: "⚠ সময় পার (Overdue)", soon: "শীঘ্রই (Due soon)", ok: "ঠিক আছে (OK)",
                   never: "আগের সার্ভিসের রেকর্ড নেই (No service recorded)", as_needed: "যখন দরকার (When required)",
                   unknown: "অজানা: running hours লেখা নেই (Hours not recorded)" };
// Today in the phone's own time zone (toISOString is UTC: before 6 am in Bangladesh it gave yesterday).
const localDate = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const unitPath = () => `/api/units/${encodeURIComponent(state.module)}/${encodeURIComponent(state.unit)}`;

function renderMaint(r) {
  $("maintSchedules").innerHTML = r.schedules.length
    ? r.schedules.map((s) => `${esc(s.title)}${s.policy ? " · <b>company policy (maker-এর নয়)</b>" : ""}`
        + (s.status === "verified" ? "" : " · যাচাই বাকি (needs review)") + ` · <i>${esc(s.source || "")}</i>`).join("<br>")
    : "এই জেনারেটরের ইঞ্জিনের maintenance schedule এখনো নেই। রেকর্ডে engine brand ও model লিখুন; "
      + "schedule না থাকলে manual থেকে যোগ করতে হবে। (No schedule for this engine yet.)";
  $("maintDue").innerHTML = r.due.map((d) => `<label class="due ${d.status}">
      <input type="checkbox" value="${esc(d.task)}">
      <span class="what"><b>${esc(d.item)}</b> · ${esc(d.operation_text || d.operation)}
        <span class="when"><br>${d.interval_text ? esc(d.interval_text)
          : [d.hours ? `প্রতি ${d.hours} h` : "", d.months ? `প্রতি ${d.months} মাস` : "", d.days ? `প্রতি ${d.days} দিন` : ""]
              .filter(Boolean).join(" বা ") + (d.hours && (d.months || d.days) ? " (যেটা আগে)" : "")} · ${DUE_TEXT[d.status]}
        ${d.next_hours ? ` · পরের: ${d.next_hours} h` : ""}${d.next_date ? ` · ${esc(d.next_date)}` : ""}
        ${d.last_date ? ` · শেষ: ${esc(d.last_date)}` : ""}${d.page ? ` · পৃ. ${esc(d.page)}` : ""}</span></span></label>`).join("");
  $("maintHours").placeholder = r.running_hours ? `এখন রেকর্ডে: ${r.running_hours} h` : "যেমন: 1250";
  $("maintHistory").innerHTML = r.services.length ? r.services.map((v) =>
    `<p>${esc(v.date)}${v.hours != null ? ` · ${v.hours} h` : ""} · ${esc(v.tasks.map((t) => (r.due.find((d) => d.task === t) || {}).item || t).join(", "))}
     ${v.parts ? ` · parts: ${esc(v.parts)}` : ""}${v.notes ? ` · ${esc(v.notes)}` : ""}${v.technician ? ` · ${esc(v.technician)}` : ""}</p>`).join("")
    : "এখনো কোনো সার্ভিস লেখা হয়নি। (No services yet.)";
}

$("maintBtn").onclick = async () => {
  if (!state.unit) return;
  try {
    const r = await api(unitPath() + "/maintenance");
    $("maintId").textContent = state.unit;
    $("maintDate").value = localDate();
    $("maintHours").value = ""; $("maintParts").value = ""; $("maintNotes").value = "";
    renderMaint(r);
    $("maintDialog").showModal();
  } catch (e) { toast(e.message); }
};
$("maintSave").onclick = async () => {
  const tasks = [...$("maintDue").querySelectorAll("input:checked")].map((i) => i.value);
  try {
    const r = await api(unitPath() + "/service", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ date: $("maintDate").value, hours: $("maintHours").value, tasks,
                             parts: $("maintParts").value, notes: $("maintNotes").value, technician: $("techInput").value }) });
    renderMaint(r);
    $("maintHours").value = ""; $("maintParts").value = ""; $("maintNotes").value = "";
    toast("সার্ভিস সংরক্ষণ হয়েছে। (Saved.)");
    loadUnits();
  } catch (e) { toast(e.message); }
};
$("maintClose").onclick = () => $("maintDialog").close();

// The red button's text follows the open case's module (or the one chosen on the start screen).
// The page itself holds the lift text, so the button works even if the server cannot be reached.
function fillEmergency() {
  const m = (state.modules || {})[state.caseModule || state.module];
  if (m && m.emergency && m.emergency.length) {
    $("sosList").innerHTML = m.emergency.map((t) => `<li>${t}</li>`).join("");
  }
  if (state.emergencyNumber) {
    document.querySelectorAll(".sosNumber").forEach((el) => { el.textContent = state.emergencyNumber; });
    $("sosCall").href = "tel:" + state.emergencyNumber;
  }
}

async function loadEquipment(module) {
  const list = await api("/api/equipment" + (module ? `?module=${encodeURIComponent(module)}` : ""));
  const box = $("equipmentList");
  box.innerHTML = "";
  if (!list.length) box.innerHTML = '<p class="muted">কোনো যন্ত্র পাওয়া যায়নি। manuals/ ফোল্ডারে যোগ করুন।</p>';
  for (const eq of list) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "card";
    b.innerHTML = `<b>${esc(eq.name)}</b> ${eq.is_sample ? '<span class="tag">SAMPLE</span>' : ""}
      <div class="meta">${esc([eq.category, eq.brand, eq.model].filter(Boolean).join(" · "))}</div>
      <div class="meta">📄 ${esc(eq.manuals.join(", ") || (eq.general ? "যেকোনো মডেল (any model)" : "no manual"))}</div>`;
    b.onclick = () => {
      state.equipment = eq;
      for (const c of box.children) c.classList.remove("selected");
      b.classList.add("selected");
      $("startBtn").disabled = false;
    };
    box.appendChild(b);
  }
  if (list.length === 1) box.firstChild.click();  // only one machine: nothing to choose
}

// Project names used before: suggestions while typing, and how many earlier cases a project has
// (the AI sees those cases' results, so the same name should be used every time).
async function loadProjects() {
  try {
    // Only the chosen type's projects: a lift project is not a generator project.
    state.projects = await api("/api/projects?module=" + encodeURIComponent(state.module || ""));
  } catch (e) { state.projects = []; }
}
const projectKey = (s) => s.trim().split(/\s+/).join(" ").toLowerCase();

// Earlier project names as small buttons under the box (the browser's own suggestion list
// appears in the wrong place on some computers). Tap one to use the same name again.
function showProjectSuggestions() {
  const typed = projectKey($("siteInput").value);
  const box = $("projectSuggest");
  const list = (state.projects || []).filter((p) => projectKey(p.name).includes(typed)
                                              && projectKey(p.name) !== typed).slice(0, 6);
  box.innerHTML = "";
  for (const p of list) {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = p.name;
    b.onpointerdown = (e) => e.preventDefault();  // keep the box focused until the tap is done
    b.onclick = () => { $("siteInput").value = p.name; showProjectNote(); box.hidden = true; loadUnits(); };
    box.appendChild(b);
  }
  box.hidden = !list.length;
}
function showProjectNote() {
  const p = (state.projects || []).find((x) => projectKey(x.name) === projectKey($("siteInput").value));
  $("projectNote").hidden = !p;
  if (p) $("projectNote").querySelector("span").textContent = `এই প্রজেক্টে আগের কেস: ${p.cases}টি। MAD AI সেগুলোর ফলাফল দেখবে।`;
}
$("siteInput").oninput = () => {
  showProjectNote(); showProjectSuggestions();
  clearTimeout(loadUnits.t); loadUnits.t = setTimeout(loadUnits, 400);  // this project's generators
};
$("siteInput").onfocus = showProjectSuggestions;
$("siteInput").onblur = () => setTimeout(() => { $("projectSuggest").hidden = true; }, 150);

$("startBtn").onclick = async () => {
  if (!$("siteInput").value.trim()) {
    toast("প্রজেক্টের নাম লিখুন। (Enter the project name.)");
    $("siteInput").focus();
    return;
  }
  const mod = (state.modules || {})[state.equipment.module];
  if (mod && mod.units && mod.units.required && !state.unit) {
    toast(`${mod.units.label_bn || mod.units.label} বাছুন বা যোগ করুন। (Choose or add the ${mod.units.label}.)`);
    $("unitInput").focus();
    return;
  }
  try {
    const { case_id } = await api("/api/cases", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ equipment_id: state.equipment.id, site: $("siteInput").value,
                             technician: $("techInput").value, unit_id: mod && mod.units ? state.unit || "" : "",
                             language: state.lang }),
    });
    openCase(case_id, state.equipment.name, $("siteInput").value, state.equipment.id, state.equipment.module,
             mod && mod.units ? state.unit : "", state.lang);
  } catch (e) { toast(e.message); }
};

function openCase(caseId, equipmentName, site, equipmentId, module, unitId, language) {
  state.caseLang = language === "en" ? "en" : "bn";
  updateVoiceUI(); updateLangBtn();
  state.caseId = caseId;
  state.equipmentId = equipmentId;
  state.caseModule = module || "lift";
  localStorage.setItem("madai_case", caseId);
  $("messages").innerHTML = "";
  $("caseBar").textContent = `${state.practice ? "🧪 অনুশীলন · " : ""}🔧 ${unitId || equipmentName}${site ? " · " + site : ""} · কেস ${caseId}`;
  addMessage("assistant", L(
    "সমস্যাটি বলুন: কী হচ্ছে, display-এ কোনো **fault code** আছে কিনা, কখন থেকে শুরু হয়েছে, আর কী কী চেষ্টা করেছেন। " +
    "Nameplate বা fault display-এর ছবিও পাঠাতে পারেন: 📷 ক্যামেরা, 🖼️ গ্যালারি।\n\n**কাজ শুরুর আগে নিশ্চিত করুন যে এলাকা নিরাপদ।**",
    "Describe the problem: what happens, whether a **fault code** is shown, since when, and what you have tried. " +
    "You can also send a photo of the nameplate or the fault display: 📷 camera, 🖼️ gallery.\n\n**Make sure the area is safe before you start.**"));
  show("viewChat");
  $("textInput").focus();
}

// ---------- Answer language (G3) ----------
function updateLangSwitch() {
  for (const b of document.querySelectorAll(".langswitch button")) b.classList.toggle("on", b.dataset.lang === state.lang);
}
for (const b of document.querySelectorAll(".langswitch button")) {
  b.onclick = () => {
    state.lang = b.dataset.lang === "en" ? "en" : "bn";
    localStorage.setItem("madai_lang", state.lang);
    updateLangSwitch(); updateVoiceUI();
  };
}
updateLangSwitch();

// In a case: switch the language MAD AI answers in from the next reply on.
function updateLangBtn() {
  $("langBtn").textContent = state.caseLang === "en" ? "বাংলায় উত্তর চান?" : "Answer in English?";
}
$("langBtn").onclick = async () => {
  const want = state.caseLang === "en" ? "bn" : "en";
  try {
    await api(`/api/cases/${state.caseId}/language`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: want }) });
    state.caseLang = want;
    updateLangBtn(); updateVoiceUI();
    toast(want === "en" ? "MAD AI will answer in English from the next reply." : "পরের উত্তর থেকে MAD AI বাংলায় লিখবে।");
  } catch (e) { toast(e.message); }
};

// ---------- Photos: shrink on the phone before upload (saves data and AI cost) ----------
function shrinkImage(file, maxSide = 1568) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * scale); c.height = Math.round(img.height * scale);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      c.toBlob((b) => (b ? resolve(b) : reject(new Error("image error"))), "image/jpeg", 0.85);
      URL.revokeObjectURL(img.src);
    };
    img.onerror = () => reject(new Error("এই ছবিটি খোলা যায়নি"));
    img.src = URL.createObjectURL(file);
  });
}

// 📷 takes a new photo with the camera, 🖼️ picks from the gallery; both add to the same message.
async function addPhotos(ev) {
  for (const f of ev.target.files) {
    if (state.photos.length >= 4) { toast("একবারে সর্বোচ্চ ৪টি ছবি"); break; }
    try { state.photos.push(await shrinkImage(f)); } catch (e) { toast(e.message); }
  }
  ev.target.value = "";
  renderPreviews();
}
$("photoInput").onchange = addPhotos;
$("cameraInput").onchange = addPhotos;

function renderPreviews() {
  const box = $("photoPreview");
  box.innerHTML = "";
  if (!state.photos.length) return;
  const label = document.createElement("div");
  label.className = "label";
  label.textContent = `পাঠানোর জন্য ${state.photos.length}টি ছবি (Ready to send) · সরাতে ✕`;
  box.appendChild(label);
  state.photos.forEach((b, i) => {
    const t = document.createElement("div");
    t.className = "thumb";
    const img = document.createElement("img");
    img.src = URL.createObjectURL(b);
    img.alt = `ছবি ${i + 1}`;
    const x = document.createElement("button");
    x.type = "button"; x.textContent = "✕"; x.ariaLabel = "ছবি সরান (Remove)";
    x.onclick = () => { state.photos.splice(i, 1); renderPreviews(); };
    t.append(img, x);
    box.appendChild(t);
  });
}

// Photos inside a sent message. Just sent: from the phone's copy. Reopened case: fetched from the
// server (with the access code, which a plain <img> link could not send). Tap one to see it big.
function messagePhotos(count, blobs, messageId, caseId = state.caseId) {
  const grid = document.createElement("div");
  grid.className = "pics" + (count === 1 ? " one" : "");
  for (let n = 0; n < count; n++) {
    const img = document.createElement("img");
    img.alt = `ছবি ${n + 1}`;
    img.onclick = () => { $("photoBig").src = img.src; $("photoDialog").showModal(); };
    if (blobs && blobs[n]) img.src = URL.createObjectURL(blobs[n]);
    else if (messageId) photoUrl(messageId, n, caseId).then((u) => { if (u) img.src = u; });
    grid.appendChild(img);
  }
  return grid;
}

async function photoUrl(messageId, n, caseId = state.caseId) {
  try {
    const res = await fetch(`/api/cases/${caseId}/messages/${messageId}/photos/${n}`,
                            { headers: { "X-Access-Code": state.code } });
    return res.ok ? URL.createObjectURL(await res.blob()) : "";
  } catch (e) { return ""; }
}
$("photoClose").onclick = () => $("photoDialog").close();

// ---------- Voice: Bangla speech to text, done by the phone's browser (free) ----------
// Chrome on Android has built-in speech recognition (Google's speech service, the same one
// behind voice typing). The words go into the message box so the technician can check them,
// especially fault codes, before sending. Nothing is sent to the AI until they press send.
const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
// iPhone: every browser there uses Apple's speech recognition, and Apple does not offer Bangla
// (not even in the keyboard's dictation). The 🎤 could only fail there, so it is not shown.
// English (G3) works on iPhone too.
const voiceOk = () => !!Speech && (lang() === "en" || !micDevice().startsWith("ios"));
function updateVoiceUI() {
  $("micBtn").hidden = !voiceOk();
  $("micBtn").title = $("micBtn").ariaLabel = L("বাংলায় বলুন (Speak in Bangla)", "Speak in English");
  $("textInput").placeholder = voiceOk()
    ? L("সমস্যা লিখুন বা 🎤 চেপে বলুন: fault code, কী হচ্ছে…", "Type or press 🎤 and speak: fault code, what happens…")
    : L("সমস্যা লিখুন: fault code, কী হচ্ছে…", "Type the problem: fault code, what happens…");
  $("micStatus").textContent = L("🔴 শুনছি… বাংলায় বলুন। একটু থামলেও শুনতে থাকবে; শেষ হলে 🎤 আবার চাপুন। (Listening)",
    "🔴 Listening… speak in English. Press 🎤 again when you are done.");
}
const voice = { rec: null, before: "" };

// discard=true (used when sending): throw away words that arrive late, so the text that was just
// sent does not come back into the empty message box.
function stopVoice(discard = false) {
  const rec = voice.rec;
  if (!rec) return;
  if (discard) {
    rec.onresult = null;
    rec.abort();
  } else {
    rec.stop();  // words still on their way are kept (onresult stays)
  }
  voiceEnded();  // reset the button now: after an error some phones never send "end"
}

function voiceEnded() {
  voice.rec = null;
  if (voice.btn) voice.btn.classList.remove("listening");
  $("micStatus").hidden = true;
}

// Where the microphone switch is differs by phone and browser, so the help shows the steps for
// the device in hand. Menu names stay in English: that is what the phone shows.
function micDevice() {
  const ua = navigator.userAgent;
  const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  if (ios) return /CriOS|EdgiOS|FxiOS/.test(ua) ? "ios-other" : "ios-safari";
  if (/Android/.test(ua)) return "android";
  if (/Safari/.test(ua) && !/Chrome|Chromium|Edg/.test(ua)) return "mac-safari";
  return "desktop";
}

const MIC_HELP = {
  "ios-safari": ["iPhone · Safari", [
    "ঠিকানার ঘরের <b>aA</b> (বা <b>⋯</b>) চিহ্নে চাপুন → <b>Website Settings</b> → <b>Microphone</b> → <b>Allow</b>।",
    "তবুও না হলে iPhone-এর <b>Settings</b> → (<b>Apps</b> →) <b>Safari</b> → <b>Microphone</b> → <b>Allow</b>।",
    "ভয়েসের জন্য Dictation চালু থাকতে হবে: <b>Settings</b> → <b>General</b> → <b>Keyboard</b> → <b>Enable Dictation</b>।",
    "Safari-তে ফিরে পাতাটি reload করে আবার 🎤 চাপুন।"]],
  "ios-other": ["iPhone · Chrome", [
    "iPhone-এর <b>Settings</b> → (<b>Apps</b> →) <b>Chrome</b> → <b>Microphone</b> চালু করুন।",
    "Chrome-এ ফিরে পাতাটি reload করে আবার 🎤 চাপুন।",
    "তবুও কাজ না করলে লিংকটি <b>Safari</b>-তে খুলুন।"]],
  "android": ["Android · Chrome", [
    "ঠিকানার বাঁ পাশের চিহ্নে (🔒 বা ⚙) চাপুন → <b>Permissions</b> → <b>Microphone</b> চালু করুন।",
    "তবুও না হলে ফোনের <b>Settings</b> → <b>Apps</b> → <b>Chrome</b> → <b>Permissions</b> → <b>Microphone</b> → <b>Allow</b>।",
    "পাতাটি reload করে আবার 🎤 চাপুন।"]],
  "mac-safari": ["Mac · Safari", [
    "উপরের মেনুতে <b>Safari</b> → <b>Settings for This Website…</b> → <b>Microphone</b> → <b>Allow</b>।",
    "পাতাটি reload করে আবার 🎤 চাপুন।"]],
  "desktop": ["কম্পিউটার · Chrome", [
    "ঠিকানার বাঁ পাশের চিহ্নে (🔒 বা ⚙) ক্লিক করুন → <b>Site settings</b> → <b>Microphone</b> → <b>Allow</b>।",
    "Windows-এ তবুও না হলে: <b>Settings</b> → <b>Privacy & security</b> → <b>Microphone</b> → মাইক্রোফোন ও Chrome-এর অনুমতি চালু করুন।",
    "পাতাটি reload করে আবার 🎤 চাপুন।"]],
};

// Permission is given but the phone's speech service still refuses (on iPhone: Dictation off, or
// Bangla not offered by Apple's speech recognition). Then the keyboard's own 🎤 is the way.
const VOICE_UNAVAILABLE = {
  ios: ["iPhone-এ <b>Settings</b> → <b>General</b> → <b>Keyboard</b> → <b>Enable Dictation</b> চালু আছে কিনা দেখুন, তারপর পাতাটি reload করুন।",
        "Safari-তে <b>aA</b> (বা <b>⋯</b>) → <b>Website Settings</b> → <b>Microphone</b> → <b>Allow</b> রাখুন (Ask নয়)।",
        "তবুও না হলে: বার্তার ঘরে চাপ দিন, তারপর <b>কীবোর্ডের 🎤</b> চেপে বলুন। কথা লেখা হয়ে যাবে।"],
  other: ["এই ব্রাউজারে অ্যাপের ভেতরে বাংলা ভয়েস চালু করা যাচ্ছে না। <b>Google Chrome</b> ব্যবহার করুন।",
          "অথবা বার্তার ঘরে চাপ দিয়ে <b>কীবোর্ডের 🎤</b> চেপে বলুন।"],
};

function showMicHelp(code = "", unavailable = false) {
  if ($("micDialog").open) return;  // one box at a time
  let [device, steps] = MIC_HELP[micDevice()];
  if (unavailable) steps = VOICE_UNAVAILABLE[micDevice().startsWith("ios") ? "ios" : "other"];
  $("micDialog").querySelector("h2").textContent =
    unavailable ? "🎤 এখানে অ্যাপের ভয়েস কাজ করছে না" : "🎤 মাইক্রোফোন চালু করুন";
  $("micDevice").textContent = device + (code ? ` · error: ${code}` : "");
  $("micSteps").innerHTML = steps.map((s) => `<li>${s}</li>`).join("");  // fixed text, not user input
  $("micDialog").showModal();
}
$("micOk").onclick = () => $("micDialog").close();

const VOICE_ERRORS = {
  "service-not-allowed": "এই ব্রাউজারে ভয়েস চালু নেই। Chrome ব্যবহার করুন।",
  "no-speech": "কোনো কথা শোনা যায়নি। আবার 🎤 চেপে বলুন।",
  "audio-capture": "মাইক্রোফোন পাওয়া যায়নি।",
  "network": "ভয়েসের জন্য ইন্টারনেট দরকার।",
  "language-not-supported": "এই ফোনে বাংলা ভয়েস চিনতে পারছে না। কিবোর্ডের 🎤 ব্যবহার করুন।",
};

// Speech recognition alone does not always show Chrome's "Allow microphone" popup (it can fail
// at once with "not-allowed"). Asking for the microphone directly always shows the popup the
// first time; the stream is closed at once, only the permission is needed.
async function askForMicrophone() {
  try {
    const status = await navigator.permissions.query({ name: "microphone" });
    if (status.state === "granted") return (voice.micOk = true);
    if (status.state === "denied") { showMicHelp("denied"); return false; }
  } catch (e) { /* older browsers: just ask */ }
  if (!navigator.mediaDevices?.getUserMedia) return true;  // let speech recognition ask itself
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((t) => t.stop());
    return (voice.micOk = true);
  } catch (e) {
    if (e.name === "NotFoundError") toast(VOICE_ERRORS["audio-capture"]);
    else showMicHelp(e.name);
    return false;
  }
}

// box: the text box the words go into; btn: the 🎤 button that shows "listening".
// One tap starts, the next tap stops. Tapping another 🎤 while one is listening just stops it.
function toggleVoice(box, btn) {
  if (voice.rec) stopVoice();
  else startVoice(box, btn);
}

// A text box with its own 🎤 button next to it (only where the browser can do Bangla voice).
function voiceField(placeholder) {
  const wrap = document.createElement("div");
  wrap.className = "voicefield";
  const box = document.createElement("textarea");
  box.rows = 2; box.placeholder = placeholder;
  box.spellcheck = false;  // Chrome checks spelling as English and marks every Bangla word
  wrap.appendChild(box);
  if (voiceOk()) {
    const btn = document.createElement("button");
    btn.type = "button"; btn.className = "iconbtn mic"; btn.textContent = "🎤";
    btn.title = btn.ariaLabel = L("বাংলায় বলুন (Speak in Bangla)", "Speak in English");
    btn.onclick = () => toggleVoice(box, btn);
    wrap.appendChild(btn);
  }
  return { wrap, box };
}

// Speech recognition refused. Show the permission steps only if the microphone is really blocked;
// otherwise the phone's speech service refused (on iPhone: Dictation off, or Bangla not offered).
async function micRefused(code) {
  let blocked = !voice.micOk && code === "not-allowed";
  try {
    const status = await navigator.permissions.query({ name: "microphone" });
    blocked = status.state === "denied";
  } catch (e) { /* browser cannot tell: keep the guess above */ }
  showMicHelp(code, !blocked);
}

async function startVoice(box = $("textInput"), btn = $("micBtn")) {
  if (!window.isSecureContext) {
    // Browsers only allow the microphone on https (or localhost).
    toast("ভয়েস শুধু https লিংকে কাজ করে। এখন কিবোর্ডের 🎤 দিয়ে বলুন। (Voice needs https.)");
    return;
  }
  // iPhone (every browser there is Safari underneath) only lets voice start right inside the tap:
  // waiting for a permission check first makes it refuse with "not-allowed". Safari asks for
  // the microphone itself. Elsewhere (Chrome) asking first is what makes the popup appear.
  if (!micDevice().startsWith("ios")) {
    if (voice.asking) return;  // the permission popup is already open
    voice.asking = true;
    const allowed = await askForMicrophone();
    voice.asking = false;
    if (!allowed) return;
  }

  voice.box = box;
  voice.btn = btn;
  guardBox(box);
  voice.startedAt = voice.lastHeard = Date.now();
  voice.heard = false;
  btn.classList.add("listening");
  $("micStatus").hidden = false;
  listen();
}

// Chrome stops listening after a short pause and a web page cannot make that pause longer. So when
// it stops by itself, listening starts again at once and the words keep adding to the same text,
// until the technician taps 🎤 again, stays silent for SILENCE_MS, or MAX_LISTEN_MS has passed.
// (Chrome's own "continuous" mode is not used: on Android it repeats words.)
// Tapping into the text or typing while voice is on means the technician wants to fix the words by
// hand: stop listening (keeping the words), so voice does not keep rewriting what they type.
function guardBox(box) {
  if (box.dataset.voiceGuard) return;
  box.dataset.voiceGuard = "1";
  const stopIfListening = () => { if (voice.rec && voice.box === box) stopVoice(); };
  box.addEventListener("pointerdown", stopIfListening);
  box.addEventListener("input", stopIfListening);
}

const SILENCE_MS = 8000;
const MAX_LISTEN_MS = 120000;

function listen() {
  const box = voice.box;
  const rec = new Speech();
  rec.lang = lang() === "en" ? "en-US" : "bn-BD";  // Bangla (Bangladesh), or English (G3)
  rec.interimResults = true;   // show words while the technician is still speaking
  rec.continuous = false;
  voice.before = box.value.trim() ? box.value.trimEnd() + " " : "";
  rec.onresult = (e) => {
    let said = "";
    for (const r of e.results) said += r[0].transcript;
    box.value = voice.before + said;
    voice.lastHeard = Date.now();
    voice.heard = true;
  };
  rec.onstart = () => { voice.micOk = true; };  // listening began: the microphone is allowed
  rec.onerror = (e) => {
    if (e.error === "no-speech" || e.error === "aborted") return;  // a pause: "end" decides what next
    // "not-allowed" with the microphone already allowed means the speech service itself refused
    // (iPhone: Dictation off or Bangla not offered), so the permission steps would not help.
    if (e.error === "not-allowed" || e.error === "service-not-allowed") micRefused(e.error);
    else toast(VOICE_ERRORS[e.error] || "ভয়েস সমস্যা: " + e.error);
    if (voice.rec === rec) voiceEnded();
  };
  rec.onend = () => {
    if (voice.rec !== rec) return;  // the technician tapped 🎤 to stop, or an error ended it
    const now = Date.now();
    if (now - voice.lastHeard < SILENCE_MS && now - voice.startedAt < MAX_LISTEN_MS) {
      listen();  // only a short pause: keep listening
    } else {
      if (!voice.heard) toast(VOICE_ERRORS["no-speech"]);
      voiceEnded();
    }
  };
  try {
    rec.start();
  } catch (e) {
    toast("ভয়েস চালু করা যায়নি।");
    voiceEnded();
    return;
  }
  voice.rec = rec;
}

$("micBtn").onclick = () => toggleVoice($("textInput"), $("micBtn"));
updateVoiceUI();

// ---------- Chat ----------
$("composer").onsubmit = async (ev) => {
  ev.preventDefault();
  stopVoice(true);
  const text = $("textInput").value.trim();
  if (!text && !state.photos.length) return;
  const form = new FormData();
  form.append("text", text);
  state.photos.forEach((b, i) => form.append("photos", b, `photo${i}.jpg`));
  clearAnswerButtons();  // a typed message answers (or replaces) the question on screen
  addMessage("user", text, [], state.photos.length, { blobs: state.photos });
  const sentPhotos = state.photos;
  $("textInput").value = ""; state.photos = []; renderPreviews();
  $("sendBtn").disabled = true; $("typing").hidden = false;
  try {
    const r = await api(`/api/cases/${state.caseId}/messages`, { method: "POST", body: form });
    showReplies(r.messages.filter((m) => m.role !== "user"));  // own bubble is already shown
  } catch (e) {
    // Nothing was saved: redraw the case as it was (with its answer buttons), keep the text to resend.
    $("textInput").value = text; state.photos = sentPhotos; renderPreviews();
    await resumeCase(state.caseId).catch(() => {});
    addMessage("error", "⚠ " + e.message + " — আবার পাঠান।");
  } finally {
    $("sendBtn").disabled = false; $("typing").hidden = true;
  }
};

// The browser's own confirm() box appears wherever the browser likes (often a corner),
// so we use our own centred dialog instead.
$("finishBtn").onclick = () => $("finishDialog").showModal();
$("finishNo").onclick = () => $("finishDialog").close();

// A window with a spinner while something slow runs, so the app never looks frozen.
function busy(text) {
  $("busyText").textContent = text;
  if (!$("busyDialog").open) $("busyDialog").showModal();
}
const notBusy = () => { if ($("busyDialog").open) $("busyDialog").close(); };
$("busyDialog").oncancel = (e) => e.preventDefault();  // the phone's back / Esc must not hide it

$("finishYes").onclick = async () => {
  $("finishDialog").close();
  $("finishBtn").disabled = true;
  busy(L("কেস শেষ হচ্ছে: MAD AI সারাংশ লিখছে…", "Finishing the case: MAD AI is writing the summary…"));
  try {
    const r = await api(`/api/cases/${state.caseId}/close`, { method: "POST" });
    $("summary").innerHTML = renderMarkdown(r.summary);
    $("feedbackForm").hidden = false; $("thanks").hidden = true; $("feedbackForm").reset();
    $("newCaseBtn").textContent = "মতামত ছাড়াই নতুন কেস (Skip feedback)";
    setupFeedbackForm();
    show("viewEnd");
  } catch (e) { toast(e.message); }
  finally { $("finishBtn").disabled = false; notBusy(); }
};

// End-of-case feedback: the two text boxes get a 🎤, so technicians can speak the real cause.
for (const slot of document.querySelectorAll("#feedbackForm [data-voice]")) {
  const f = voiceField(slot.dataset.placeholder || "");
  f.box.name = slot.dataset.voice;
  slot.replaceWith(f.wrap);
}

$("feedbackForm").onsubmit = async (ev) => {
  ev.preventDefault();
  const body = Object.fromEntries(new FormData(ev.target).entries());
  try {
    await api(`/api/cases/${state.caseId}/feedback`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    ev.target.hidden = true; $("thanks").hidden = false;
    $("newCaseBtn").textContent = "নতুন কেস (New case)";
    localStorage.removeItem("madai_case");
  } catch (e) { toast(e.message); }
};

// G9: a module with its own case statuses (generator) asks for one of them and whether the
// repair was tested afterwards, instead of Yes / Partly / No.
function setupFeedbackForm() {
  const m = (state.modules || {})[state.caseModule] || {};
  const statuses = m.case_statuses || [];
  $("fixedBox").hidden = !!statuses.length;
  for (const i of $("fixedBox").querySelectorAll("input")) i.required = !statuses.length;
  $("statusBox").hidden = !statuses.length;
  $("statusList").innerHTML = statuses.map((s, i) =>
    `<label><input type="radio" name="status" value="${esc(s.value)}" ${i === 0 ? "required" : ""}> ${esc(s.label)}</label>`).join("");
  $("verifyQuestion").textContent = m.verify_question || "";
  $("newMethodQuestion").textContent = m.new_method_question || "";
}

// G9: the printable case report, made by the server from the case record (no AI call).
// Opened as a real page in a new tab, straight from the tap: on iPhone a blank tab filled in later
// never got the report (the app tab pauses as soon as the new tab shows) and ended on the start screen.
$("reportBtn").onclick = () => {
  const url = `/report/${encodeURIComponent(state.caseId)}?code=${encodeURIComponent(state.code || "")}`;
  if (!window.open(url, "_blank")) toast("Pop-up বন্ধ: ব্রাউজারে pop-up চালু করুন। (Allow pop-ups.)");
};

$("newCaseBtn").onclick = () => {
  loadProjects();
  localStorage.removeItem("madai_case");
  $("feedbackForm").reset();
  state.caseId = null;
  state.caseModule = null;  // the red button follows the start screen's module again
  state.caseLang = null; updateVoiceUI();
  show("viewStart");
};

// ---------- Email to the manufacturer (client's stage 11) ----------
// The AI drafts it from the case record; the technician checks, edits and sends it from their own
// email app (or shares it, for example on WhatsApp). The app never sends anything by itself.
function emailButton() {
  const b = document.createElement("button");
  b.type = "button"; b.className = "secondary"; b.textContent = "📧 Manufacturer-কে ইমেইল (Email the manufacturer)";
  b.onclick = openEmail;
  return b;
}

// The draft takes 10-20 seconds: the box opens at once with a "writing" note and moving dots,
// and its buttons stay off until the draft is there.
async function openEmail(ev) {
  const btn = ev && ev.currentTarget;
  const label = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = "⏳ ইমেইল তৈরি হচ্ছে… (Drafting)"; }
  const fields = ["emailTo", "emailSubject", "emailBody", "emailCopy", "emailOpen", "emailShare"];
  fields.forEach((id) => { $(id).disabled = true; });
  $("emailTo").value = ""; $("emailSubject").value = ""; $("emailBody").value = "";
  $("emailWait").hidden = false;
  $("emailDialog").showModal();
  $("emailDialog").scrollTop = 0;  // open at the top, with the "writing" note in view
  try {
    const r = await api(`/api/cases/${state.caseId}/escalation`, { method: "POST" });
    $("emailTo").value = r.to || ""; $("emailSubject").value = r.subject; $("emailBody").value = r.body;
  } catch (e) {
    $("emailDialog").close();
    toast(e.message);
  } finally {
    $("emailWait").hidden = true;
    fields.forEach((id) => { $(id).disabled = false; });
    if (btn) { btn.disabled = false; btn.textContent = label; }
  }
}

$("emailOpen").onclick = () => {
  const q = new URLSearchParams({ subject: $("emailSubject").value, body: $("emailBody").value });
  window.location.href = `mailto:${encodeURIComponent($("emailTo").value.trim())}?${q.toString().replace(/\+/g, "%20")}`;
};
// One click copies the subject and the whole email (to paste into Gmail, WhatsApp, ...).
$("emailCopy").onclick = async () => {
  const text = `Subject: ${$("emailSubject").value}\n\n${$("emailBody").value}`;
  try {
    await navigator.clipboard.writeText(text);
  } catch (e) {
    // No clipboard access (for example on a plain http link): copy the old way.
    const t = document.createElement("textarea");
    t.value = text; document.body.appendChild(t); t.select();
    const ok = document.execCommand("copy");
    t.remove();
    if (!ok) { $("emailBody").select(); toast("লেখাটি select করা হয়েছে: Ctrl+C চাপুন"); return; }
  }
  $("emailCopy").textContent = "✓ কপি হয়েছে (Copied)";
  setTimeout(() => { $("emailCopy").textContent = "📋 কপি করুন (Copy)"; }, 2500);
};
$("emailShare").hidden = !navigator.share;  // phones: share straight to WhatsApp or email
$("emailShare").onclick = async () => {
  try {
    await navigator.share({ title: $("emailSubject").value, text: $("emailBody").value });
  } catch (e) { /* cancelled */ }
};
$("emailClose").onclick = () => $("emailDialog").close();
$("endEmailBtn").onclick = openEmail;

// Back to the diagnosis of a finished case: it opens again with the whole conversation.
$("backToChatBtn").onclick = async () => {
  try {
    await api(`/api/cases/${state.caseId}/reopen`, { method: "POST" });
    localStorage.setItem("madai_case", state.caseId);
    await resumeCase(state.caseId);
  } catch (e) { toast(e.message); }
};

// ---------- History: every earlier case, open or finished, and its whole chat ----------
const hist = { from: "viewStart", caseId: null };
const RESULT = { yes: "✅ সমাধান হয়েছে", partly: "◐ আংশিক", no: "❌ সমাধান হয়নি" };

async function openHistory(project = "") {
  const current = [...document.querySelectorAll(".view")].find((v) => !v.hidden);
  if (current && !["viewHistory", "viewPast"].includes(current.id)) {
    hist.from = current.id;
    // Only one type's cases: the open case's type in a case, else the type chosen on the start screen.
    hist.module = current.id === "viewChat" ? state.caseModule : state.module;
  }
  const m = (state.modules || {})[hist.module];
  $("histType").textContent = m ? ` · ${m.icon || ""} ${m.name}` : "";
  $("histFilter").value = project;
  show("viewHistory");
  await loadHistory();
}

async function loadHistory() {
  const box = $("histList");
  box.innerHTML = '<p class="muted">লোড হচ্ছে…</p>';
  try {
    const cases = await api(`/api/history?project=${encodeURIComponent($("histFilter").value.trim())}`
                            + `&module=${encodeURIComponent(hist.module || "")}`);
    box.innerHTML = cases.length ? "" : '<p class="muted">কোনো কেস পাওয়া যায়নি। (No cases.)</p>';
    for (const c of cases) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "histitem";
      const status = c.status === "open" ? "🟢 চলছে (open)" : (RESULT[c.fixed] || "শেষ (finished)");
      b.innerHTML = `<div class="top"><b>${esc(c.site || "-")}</b><span>${esc(c.created_at.slice(0, 16).replace("T", " "))}</span></div>
        <div class="meta">${c.unit_id ? "⚡ " + esc(c.unit_id) : esc(c.equipment_name)}${c.fault_code ? " · " + esc(c.fault_code) : ""} · ${status} · ${c.message_count} বার্তা</div>
        <div class="first">${esc((c.first_message || "(কোনো বার্তা নেই)").slice(0, 120))}</div>`;
      b.onclick = () => openPast(c.id);
      box.appendChild(b);
    }
  } catch (e) { box.innerHTML = `<p class="muted">${esc(e.message)}</p>`; }
}

async function openPast(caseId) {
  hist.caseId = caseId;
  const { case: c, messages } = await api(`/api/cases/${caseId}`);
  $("pastBar").textContent = `🔧 ${c.unit_id || c.equipment_name} · ${c.site || "-"} · ${c.created_at.slice(0, 10)} · `
    + (c.status === "open" ? "চলছে (open)" : "শেষ (finished)");
  const box = $("pastMessages");
  box.innerHTML = "";
  for (const m of messages) {
    const div = document.createElement("div");
    div.className = `msg ${m.role}`;
    if (m.role === "assistant") div.innerHTML = renderMarkdown(m.text);
    else {
      div.textContent = m.text;
      if (m.photo_count) div.appendChild(messagePhotos(m.photo_count, null, m.id, caseId));
    }
    box.appendChild(div);
  }
  if (!messages.length) box.innerHTML = '<p class="muted">এই কেসে কোনো বার্তা নেই।</p>';
  $("pastSummary").hidden = !c.summary;
  if (c.summary) $("pastSummary").innerHTML = "<h3>কেস সারাংশ (Summary)</h3>" + renderMarkdown(c.summary);
  $("pastContinue").textContent = c.status === "open" ? "এই কেস চালিয়ে যান (Continue this case)"
    : "এই কেস আবার চালু করুন (Reopen and continue)";
  show("viewPast");
}

$("historyBtn").onclick = () => openHistory();
$("projectHistory").onclick = () => openHistory($("siteInput").value.trim());
$("histFilter").oninput = () => { clearTimeout(loadHistory.t); loadHistory.t = setTimeout(loadHistory, 300); };
$("histBack").onclick = () => show(hist.from || "viewStart");
$("pastBack").onclick = () => show("viewHistory");
$("pastContinue").onclick = async () => {
  try {
    await api(`/api/cases/${hist.caseId}/reopen`, { method: "POST" });  // nothing to do if open
    localStorage.setItem("madai_case", hist.caseId);
    await resumeCase(hist.caseId);
  } catch (e) { toast(e.message); }
};

// ---------- Emergency ----------
$("sosBtn").onclick = () => { fillEmergency(); $("sosDialog").showModal(); };
$("sosClose").onclick = () => $("sosDialog").close();

// ---------- Access code and start-up ----------
$("codeBtn").onclick = async () => {
  state.code = $("codeInput").value.trim();
  localStorage.setItem("madai_code", state.code);
  boot();
};

// ---------- Manual page viewer: tap a reference number to check the step in the manual ----------
// Shows a picture of the real page (Bangla translation first, English original one tap away)
// with yellow boxes over the lines that best match the step. The match is a simple word
// comparison done by our server, so it costs nothing; the whole page is shown to verify.
const viewer = { doc: "", page: 1, lang: "bn", text: "", n: "" };
const pictures = {};  // page pictures already downloaded

async function pagePicture(doc, lang, page) {
  const key = `${doc}|${lang}|${page}`;
  if (!pictures[key]) {
    const q = new URLSearchParams({ doc, lang, page });
    const res = await fetch(`/api/manual/${state.equipmentId}/page?${q}`, { headers: { "X-Access-Code": state.code } });
    if (!res.ok) throw new Error("পৃষ্ঠার ছবি পাওয়া যায়নি");
    pictures[key] = URL.createObjectURL(await res.blob());
  }
  return pictures[key];
}

async function showPage() {
  const v = viewer;
  $("pvTitle").textContent = `${v.lang === "bn" ? "বাংলা ম্যানুয়াল" : "English manual"} · পৃষ্ঠা ${v.page}`;
  $("pvRef").textContent = v.n ? `রেফারেন্স ${v.n}` : "";
  $("pvBn").classList.toggle("on", v.lang === "bn");
  $("pvEn").classList.toggle("on", v.lang === "en");
  const box = $("pvPage");
  box.innerHTML = '<p class="muted">লোড হচ্ছে…</p>';
  try {
    const [src, hl] = await Promise.all([
      pagePicture(v.doc, v.lang, v.page),
      api(`/api/manual/${state.equipmentId}/highlight`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ doc: v.doc, lang: v.lang, page: v.page, text: v.text }),
      }),
    ]);
    $("pvBn").hidden = !hl.has_bangla;
    box.innerHTML = `<img src="${src}" alt="Manual page ${v.page}">` + hl.boxes.map(([x0, y0, x1, y1]) =>
      `<span class="hl" style="left:${x0 * 100 - 0.6}%;top:${y0 * 100 - 0.3}%;width:${(x1 - x0) * 100 + 1.2}%;height:${(y1 - y0) * 100 + 0.6}%"></span>`).join("");
    $("pvNote").textContent = hl.boxes.length
      ? "হলুদ অংশ: ধাপের সাথে সবচেয়ে মিল থাকা লাইন। পুরো পৃষ্ঠা পড়ে যাচাই করুন।"
      : "এই পৃষ্ঠা থেকে তথ্য নেওয়া হয়েছে। পুরো পৃষ্ঠা পড়ে যাচাই করুন।";
    const first = box.querySelector(".hl");
    if (first) setTimeout(() => first.scrollIntoView({ block: "center" }), 50);
  } catch (e) {
    if (v.lang === "bn") { v.lang = "en"; return showPage(); }  // no Bangla page: show the English one
    box.innerHTML = `<p class="muted">${esc(e.message)}</p>`;
  }
}

function openPage(msgDiv, n, stepText) {
  const ref = (msgDiv.refs || []).find((c) => String(c.n) === String(n));
  if (!ref) return;
  Object.assign(viewer, { doc: ref.document, page: parseInt(ref.pages, 10), lang: "bn", text: stepText, n });
  $("pageDialog").showModal();
  showPage();
}

$("messages").addEventListener("click", (e) => {
  const b = e.target.closest(".cite, .srcbtn");
  if (!b) return;
  const msg = b.closest(".msg");
  // The step the technician tapped: its paragraph or list item. A tap on the list of references
  // at the bottom uses the first step that carries the same number.
  let step = b.classList.contains("cite") ? b.closest("li, p") : msg.querySelector(`.cite[data-n="${b.dataset.n}"]`)?.closest("li, p");
  openPage(msg, b.dataset.n, step ? step.textContent : "");
});
$("pvBn").onclick = () => { viewer.lang = "bn"; showPage(); };
$("pvEn").onclick = () => { viewer.lang = "en"; showPage(); };
$("pvPrev").onclick = () => { if (viewer.page > 1) { viewer.page--; viewer.text = ""; showPage(); } };
$("pvNext").onclick = () => { viewer.page++; viewer.text = ""; showPage(); };
$("pvClose").onclick = () => $("pageDialog").close();

// ---------- Read the answer aloud with the phone's own Bangla voice (free) ----------
// Android Chrome does not always report when reading stops, so the button is reset by us:
// when stopped, and by a small check that notices when the phone has finished reading.
const reading = { btn: null, timer: null };

function stopSpeaking() {
  window.speechSynthesis.cancel();
  clearInterval(reading.timer);
  if (reading.btn) reading.btn.textContent = L("🔊 শুনুন", "🔊 Listen");
  reading.btn = null;
}

function speak(text, btn) {
  const synth = window.speechSynthesis;
  const sameButton = reading.btn === btn;
  stopSpeaking();                 // stop anything already being read, and reset its button
  if (sameButton) return;         // a second tap on the same button just stops
  const clean = text.replace(/\*\*/g, "").replace(/\[\d+\]/g, "").replace(/^\s*[-•]\s+/gm, "");
  // Short pieces: phones stop reading long texts in one go.
  const parts = clean.split(/(?<=[।?!])\s+|\n+/).map((s) => s.trim()).filter(Boolean);
  const want = lang() === "en" ? "en" : "bn";
  const voice = synth.getVoices().find((v) => v.lang.toLowerCase().replace("_", "-").startsWith(want));
  if (!voice && want === "bn") toast("বাংলা ভয়েস না থাকলে: Settings → Text-to-speech → Google → Bangla ইনস্টল করুন।");
  reading.btn = btn;
  btn.textContent = L("⏹ থামান", "⏹ Stop");
  for (const part of parts) {
    const u = new SpeechSynthesisUtterance(part);
    u.lang = want === "en" ? "en-US" : "bn-BD";
    if (voice) u.voice = voice;
    synth.speak(u);
  }
  // Finished reading (or the phone gave up): put the button back.
  reading.timer = setInterval(() => { if (!synth.speaking && !synth.pending) stopSpeaking(); }, 700);
}
if (window.speechSynthesis) speechSynthesis.getVoices();  // start loading the voice list early

async function resumeCase(caseId) {
  const { case: c, messages, waiting, retry } = await api(`/api/cases/${caseId}`);
  if (c.status !== "open") return false;
  openCase(c.id, c.equipment_name, c.site, c.equipment_id, c.module, c.unit_id, c.language);
  messages.forEach((m, i) => addMessage(m.role, m.text, m.citations, m.photo_count, {
    id: m.id, ai: m.ai, ask: m.ask, stage: m.stage,
    waiting: waiting && i === messages.length - 1,  // only the newest question takes answers
  }));
  if (retry) retryButton();
  return true;
}

async function boot() {
  try {
    const cfg = await api("/api/config");
    $("mockNote").hidden = !cfg.mock;
    $("practiceNote").hidden = !cfg.practice;
    state.practice = cfg.practice;
    // The server's emergency number (the page itself says 999, Bangladesh, so the red button
    // still works if this request fails).
    state.emergencyNumber = cfg.emergency_number;
    fillEmergency();
    await loadModules();
    loadProjects();
    const open = localStorage.getItem("madai_case");
    if (open && (await resumeCase(open).catch(() => false))) return;
    show("viewStart");
  } catch (e) { toast(e.message); }
}
boot();
