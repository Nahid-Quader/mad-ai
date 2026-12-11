// MAD AI prototype front end: plain JavaScript, no build step.
const $ = (id) => document.getElementById(id);
const state = { code: localStorage.getItem("madai_code") || "", equipment: null, caseId: null, photos: [] };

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
  opts.headers = Object.assign({ "X-Access-Code": state.code }, opts.headers || {});
  const res = await fetch(path, opts);
  if (res.status === 401) { show("viewCode"); throw new Error("ভুল অ্যাক্সেস কোড"); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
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

// ---------- 👍 / 👎 on each answer ----------
// Technicians say whether an answer helped. Bad answers (with their comment) are exported as
// new test cases, so the AI's instructions can be improved where it actually went wrong.
function ratingRow(messageId, saved) {
  const row = document.createElement("div");
  row.className = "rate";
  row.innerHTML = `<span>উত্তরটি কেমন?</span>
    <button type="button" data-r="good">👍 ঠিক আছে</button>
    <button type="button" data-r="bad">👎 ভুল / কাজে লাগেনি</button>
    <div class="ratebox" hidden>
      <label>কী ভুল ছিল? <span class="en">(What was wrong)</span></label>
      <label>সঠিক উত্তর কী? <span class="en">(The right answer: what really fixed it)</span></label>
      <button type="button" class="primary">পাঠান</button>
    </div>
    <span class="rated" hidden></span>`;
  const box = row.querySelector(".ratebox"), done = row.querySelector(".rated");
  const [wrongLabel, rightLabel] = box.querySelectorAll("label");
  const wrong = voiceField("যেমন: কারণটি ভুল ছিল, ধাপগুলো কাজ করেনি (ঐচ্ছিক)");
  const right = voiceField("যেমন: door lock contactor বদলানোর পর ঠিক হয়েছে");
  wrongLabel.after(wrong.wrap);
  rightLabel.after(right.wrap);
  const show = (rating) => {
    for (const b of row.querySelectorAll("button[data-r]")) b.classList.toggle("on", b.dataset.r === rating);
    done.hidden = false;
    done.textContent = rating === "good" ? "ধন্যবাদ!" : "ধন্যবাদ, আমরা এটি ঠিক করব।";
  };
  const send = async (rating, comment = "", correct_answer = "") => {
    stopVoice();
    try {
      await api(`/api/cases/${state.caseId}/messages/${messageId}/rating`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rating, comment, correct_answer }),
      });
      box.hidden = true;
      show(rating);
    } catch (e) { toast(e.message); }
  };
  row.querySelector('[data-r="good"]').onclick = () => send("good");
  row.querySelector('[data-r="bad"]').onclick = () => {
    box.hidden = false; done.hidden = true;
    wrong.box.focus();
  };
  box.querySelector(".primary").onclick = () => send("bad", wrong.box.value, right.box.value);
  if (saved) {
    show(saved.rating);
    wrong.box.value = saved.comment || "";
    right.box.value = saved.correct_answer || "";
  }
  return row;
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
      say.type = "button"; say.className = "saybtn"; say.textContent = "🔊 শুনুন";
      say.onclick = () => speak(text, say);
      div.appendChild(say);
    }
    if (meta.id) div.appendChild(ratingRow(meta.id, meta.rating));
  } else if (role === "user") {
    div.textContent = text;
    if (photoCount) {
      const p = document.createElement("div");
      p.className = "photos";
      p.textContent = `📷 ${photoCount}টি ছবি`;
      div.appendChild(p);
    }
  } else {
    div.textContent = text;
  }
  $("messages").appendChild(div);
  div.scrollIntoView({ behavior: "smooth", block: "end" });
}

// ---------- Start screen ----------
async function loadEquipment() {
  const list = await api("/api/equipment");
  const box = $("equipmentList");
  box.innerHTML = "";
  if (!list.length) box.innerHTML = '<p class="muted">কোনো যন্ত্র পাওয়া যায়নি। manuals/ ফোল্ডারে যোগ করুন।</p>';
  for (const eq of list) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "card";
    b.innerHTML = `<b>${esc(eq.name)}</b> ${eq.is_sample ? '<span class="tag">SAMPLE</span>' : ""}
      <div class="meta">${esc([eq.category, eq.brand, eq.model].filter(Boolean).join(" · "))}</div>
      <div class="meta">📄 ${esc(eq.manuals.join(", ") || "no manual")}</div>`;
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

$("startBtn").onclick = async () => {
  try {
    const { case_id } = await api("/api/cases", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ equipment_id: state.equipment.id, site: $("siteInput").value, technician: $("techInput").value }),
    });
    openCase(case_id, state.equipment.name, $("siteInput").value, state.equipment.id);
  } catch (e) { toast(e.message); }
};

function openCase(caseId, equipmentName, site, equipmentId) {
  state.caseId = caseId;
  state.equipmentId = equipmentId;
  localStorage.setItem("madai_case", caseId);
  $("messages").innerHTML = "";
  $("caseBar").textContent = `🔧 ${equipmentName}${site ? " · " + site : ""} · কেস ${caseId}`;
  addMessage("assistant",
    "সমস্যাটি বলুন: কী হচ্ছে, display-এ কোনো **fault code** আছে কিনা, কখন থেকে শুরু হয়েছে, আর কী কী চেষ্টা করেছেন। " +
    "Nameplate বা fault display-এর ছবিও পাঠাতে পারেন 📷।\n\n**কাজ শুরুর আগে নিশ্চিত করুন যে এলাকা নিরাপদ।**");
  show("viewChat");
  $("textInput").focus();
}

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

$("photoInput").onchange = async (ev) => {
  for (const f of ev.target.files) {
    if (state.photos.length >= 4) { toast("একবারে সর্বোচ্চ ৪টি ছবি"); break; }
    try { state.photos.push(await shrinkImage(f)); } catch (e) { toast(e.message); }
  }
  ev.target.value = "";
  renderPreviews();
};

function renderPreviews() {
  const box = $("photoPreview");
  box.innerHTML = "";
  state.photos.forEach((b, i) => {
    const img = document.createElement("img");
    img.src = URL.createObjectURL(b);
    img.title = "সরাতে ট্যাপ করুন";
    img.onclick = () => { state.photos.splice(i, 1); renderPreviews(); };
    box.appendChild(img);
  });
}

// ---------- Voice: Bangla speech to text, done by the phone's browser (free) ----------
// Chrome on Android has built-in speech recognition (Google's speech service, the same one
// behind voice typing). The words go into the message box so the technician can check them,
// especially fault codes, before sending. Nothing is sent to the AI until they press send.
const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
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

const MIC_BLOCKED =
  "মাইক্রোফোন বন্ধ করা আছে। ঠিকানার বাঁ পাশের 🔒 চিহ্নে চাপুন → Permissions / Site settings → " +
  "Microphone → Allow, তারপর পাতাটি reload করুন। (Microphone is blocked for this site.)";

const VOICE_ERRORS = {
  "not-allowed": MIC_BLOCKED,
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
    if (status.state === "granted") return true;
    if (status.state === "denied") { toast(MIC_BLOCKED); return false; }
  } catch (e) { /* older browsers: just ask */ }
  if (!navigator.mediaDevices?.getUserMedia) return true;  // let speech recognition ask itself
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((t) => t.stop());
    return true;
  } catch (e) {
    toast(e.name === "NotFoundError" ? VOICE_ERRORS["audio-capture"] : MIC_BLOCKED);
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
  wrap.appendChild(box);
  if (Speech) {
    const btn = document.createElement("button");
    btn.type = "button"; btn.className = "iconbtn mic"; btn.textContent = "🎤";
    btn.title = btn.ariaLabel = "বাংলায় বলুন (Speak in Bangla)";
    btn.onclick = () => toggleVoice(box, btn);
    wrap.appendChild(btn);
  }
  return { wrap, box };
}

async function startVoice(box = $("textInput"), btn = $("micBtn")) {
  if (!window.isSecureContext) {
    // Browsers only allow the microphone on https (or localhost).
    toast("ভয়েস শুধু https লিংকে কাজ করে। এখন কিবোর্ডের 🎤 দিয়ে বলুন। (Voice needs https.)");
    return;
  }
  if (voice.asking) return;  // the permission popup is already open
  voice.asking = true;
  const allowed = await askForMicrophone();
  voice.asking = false;
  if (!allowed) return;

  const rec = new Speech();
  rec.lang = "bn-BD";          // Bangla (Bangladesh)
  rec.interimResults = true;   // show words while the technician is still speaking
  rec.continuous = false;      // stop after a pause; on Android, continuous mode repeats words
  voice.before = box.value.trim() ? box.value.trimEnd() + " " : "";
  rec.onresult = (e) => {
    let said = "";
    for (const r of e.results) said += r[0].transcript;
    box.value = voice.before + said;
  };
  rec.onerror = (e) => {
    if (e.error !== "aborted") toast(VOICE_ERRORS[e.error] || "ভয়েস সমস্যা: " + e.error);
    if (voice.rec === rec) voiceEnded();
  };
  rec.onend = () => { if (voice.rec === rec) voiceEnded(); };
  try {
    rec.start();
  } catch (e) {
    toast("ভয়েস চালু করা যায়নি।");
    return;
  }
  voice.rec = rec;
  voice.btn = btn;
  btn.classList.add("listening");
  $("micStatus").hidden = false;
}

if (Speech) {
  $("micBtn").hidden = false;
  $("micBtn").onclick = () => toggleVoice($("textInput"), $("micBtn"));
}

// ---------- Chat ----------
$("composer").onsubmit = async (ev) => {
  ev.preventDefault();
  stopVoice(true);
  const text = $("textInput").value.trim();
  if (!text && !state.photos.length) return;
  const form = new FormData();
  form.append("text", text);
  state.photos.forEach((b, i) => form.append("photos", b, `photo${i}.jpg`));
  addMessage("user", text, [], state.photos.length);
  const sentPhotos = state.photos;
  $("textInput").value = ""; state.photos = []; renderPreviews();
  $("sendBtn").disabled = true; $("typing").hidden = false;
  try {
    const r = await api(`/api/cases/${state.caseId}/messages`, { method: "POST", body: form });
    addMessage("assistant", r.text, r.citations, 0, { id: r.message_id });
  } catch (e) {
    addMessage("error", "⚠ " + e.message + " — আবার পাঠান।");
    $("textInput").value = text; state.photos = sentPhotos; renderPreviews();
    $("messages").lastChild.previousSibling?.remove(); // remove the unsent user bubble
  } finally {
    $("sendBtn").disabled = false; $("typing").hidden = true;
  }
};

// The browser's own confirm() box appears wherever the browser likes (often a corner),
// so we use our own centred dialog instead.
$("finishBtn").onclick = () => $("finishDialog").showModal();
$("finishNo").onclick = () => $("finishDialog").close();

$("finishYes").onclick = async () => {
  $("finishDialog").close();
  $("finishBtn").disabled = true; $("typing").hidden = false;
  try {
    const r = await api(`/api/cases/${state.caseId}/close`, { method: "POST" });
    $("summary").innerHTML = renderMarkdown(r.summary);
    $("feedbackForm").hidden = false; $("thanks").hidden = true;
    show("viewEnd");
  } catch (e) { toast(e.message); }
  finally { $("finishBtn").disabled = false; $("typing").hidden = true; }
};

$("feedbackForm").onsubmit = async (ev) => {
  ev.preventDefault();
  const body = Object.fromEntries(new FormData(ev.target).entries());
  try {
    await api(`/api/cases/${state.caseId}/feedback`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    ev.target.hidden = true; $("thanks").hidden = false;
    localStorage.removeItem("madai_case");
  } catch (e) { toast(e.message); }
};

$("newCaseBtn").onclick = () => {
  localStorage.removeItem("madai_case");
  $("feedbackForm").reset();
  state.caseId = null;
  show("viewStart");
};

// ---------- Emergency ----------
$("sosBtn").onclick = () => $("sosDialog").showModal();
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
  if (reading.btn) reading.btn.textContent = "🔊 শুনুন";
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
  const voice = synth.getVoices().find((v) => v.lang.toLowerCase().replace("_", "-").startsWith("bn"));
  if (!voice) toast("বাংলা ভয়েস না থাকলে: Settings → Text-to-speech → Google → Bangla ইনস্টল করুন।");
  reading.btn = btn;
  btn.textContent = "⏹ থামান";
  for (const part of parts) {
    const u = new SpeechSynthesisUtterance(part);
    u.lang = "bn-BD";
    if (voice) u.voice = voice;
    synth.speak(u);
  }
  // Finished reading (or the phone gave up): put the button back.
  reading.timer = setInterval(() => { if (!synth.speaking && !synth.pending) stopSpeaking(); }, 700);
}
if (window.speechSynthesis) speechSynthesis.getVoices();  // start loading the voice list early

async function resumeCase(caseId) {
  const { case: c, messages } = await api(`/api/cases/${caseId}`);
  if (c.status !== "open") return false;
  openCase(c.id, c.equipment_name, c.site, c.equipment_id);
  for (const m of messages) addMessage(m.role, m.text, m.citations, m.photo_count, { id: m.id, rating: m.rating });
  return true;
}

async function boot() {
  try {
    const cfg = await api("/api/config");
    $("mockNote").hidden = !cfg.mock;
    await loadEquipment();
    const open = localStorage.getItem("madai_case");
    if (open && (await resumeCase(open).catch(() => false))) return;
    show("viewStart");
  } catch (e) { toast(e.message); }
}
boot();
