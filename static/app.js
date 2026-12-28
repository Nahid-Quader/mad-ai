// MAD AI prototype front end: plain JavaScript, no build step.
const $ = (id) => document.getElementById(id);
const state = { user: null, equipment: null, caseId: null, photos: [],
                lang: localStorage.getItem("madai_lang") === "en" ? "en" : "bn" };

// ---------- One language for the whole app: Bangla (default) or English ----------
// Screens, messages, the microphone and MAD AI's answers all follow it. The server reads the cookie.
const L = (bn, en) => (state.lang === "en" ? en : bn);
document.cookie = `madai_lang=${state.lang}; path=/; max-age=31536000; samesite=lax`;
document.documentElement.lang = state.lang;
if (state.lang === "en") {
  for (const el of document.querySelectorAll("[data-en]")) el.innerHTML = el.dataset.en;  // fixed text of index.html
  for (const el of document.querySelectorAll("[data-en-ph]")) el.placeholder = el.dataset.enPh;
  for (const el of document.querySelectorAll("[data-en-title]")) el.title = el.dataset.enTitle;
}
for (const el of document.querySelectorAll("[data-en-title]")) el.ariaLabel = el.title;

// Changing it loads the page again, so nothing stays in the old language. An open case comes back
// with its question translated (resumeCase); older messages stay as they were written.
async function setLang(l) {
  if (l === state.lang) return;
  if (!$("viewEnd").hidden) return toast(L("আগে এই পাতা শেষ করুন, তারপর ভাষা বদলান।", "Finish this page first, then change the language."));
  if (!$("viewState").hidden) return toast(L("আগে চ্যাটে যান বা হোমে ফিরুন, তারপর ভাষা বদলান।", "Go to the chat or back to Home first, then change the language."));
  if (!$("viewChat").hidden) {
    if (!$("typing").hidden) return toast(L("MAD AI-এর উত্তর আসা পর্যন্ত অপেক্ষা করুন।", "Wait until MAD AI has answered."));
    if (state.photos.length) return toast(L("আগে ছবি পাঠান বা সরান।", "Send or remove the photos first."));
    sessionStorage.setItem("madai_draft", $("textInput").value);
  }
  localStorage.setItem("madai_lang", l);
  // Kept with the account too, so a new phone starts in the same language.
  if (state.user) await postJson("/api/me", { language: l }).catch(() => {});
  window.location.reload();
}

function show(view) {
  for (const e of document.querySelectorAll(".formerror")) e.hidden = true;  // from an earlier visit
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
  opts.headers = Object.assign({ "X-Pinggy-No-Screen": "1" }, opts.headers || {});
  const res = await fetch(path, opts).catch(() => {
    throw new Error(L("MAD AI-এর সাথে সংযোগ নেই। ইন্টারনেট দেখে আবার চেষ্টা করুন।", "No connection to MAD AI. Check the internet and try again."));
  });
  if (res.status === 401) {
    // Logged out (30 days not used, password changed, or switched off). An open case stays
    // remembered on this phone and continues after the login.
    notBusy();
    const was = state.user;
    state.user = null;
    if (was || $("viewLogin").hidden) showLogin(was ? L("আবার লগইন করুন; আপনার কেস যেখানে ছিল সেখান থেকেই চলবে।", "Please log in again: your case continues where it was.") : "");
    throw new Error(L("লগইন করুন।", "Please log in."));
  }
  const data = await res.json().catch(() => null);
  if (res.status === 403 && data && data.detail === "password_change_required") {
    showPassword(true);
    throw new Error(L("আগে নিজের পাসওয়ার্ড দিন।", "Choose your own password first."));
  }
  if (!res.ok) throw Object.assign(new Error((data && typeof data.detail === "string" && data.detail) || `Error ${res.status}`), { status: res.status });
  // Not our JSON (a page from the link service or the network): say so instead of breaking.
  if (data === null) throw new Error(L("সংযোগে সমস্যা: উত্তর আসেনি। পেজটি reload করে আবার চেষ্টা করুন।", "Connection problem: no answer. Reload the page and try again."));
  return data;
}

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// Very small Markdown: paragraphs, **bold**, numbered and bullet lists, citation marks [n].
function renderMarkdown(md) {
  const lines = esc(md).split("\n");
  let html = "", list = null;
  const inline = (s) => s
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .replace(/\[(\d+)\]/g, `<button type="button" class="cite" data-n="$1" aria-label="${L("ম্যানুয়াল", "Manual")} $1">$1</button>`);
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
  if (meta.mode) {  // the mode was changed here: a line between the messages
    $("messages").append(modeLine(text));
    return showMode(meta.mode);
  }
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  if (role === "assistant") {
    // With a question card (or possible causes) only the statement is text; the rest is drawn below.
    div.innerHTML = renderMarkdown(meta.say ?? text);
    if (meta.likely?.length) div.appendChild(likelyCauses(meta.likely));
    if (meta.say != null && meta.ask && !meta.asks) div.insertAdjacentHTML("beforeend", renderMarkdown(meta.ask.text));
    div.refs = citations;  // used when a reference number is tapped
    // Show the page on each reference button ("p. 197"), so it is clear where it points.
    for (const b of div.querySelectorAll(".cite")) {
      const ref = citations.find((c) => String(c.n) === b.dataset.n);
      if (ref) b.textContent = `${L("পৃ.", "p.")} ${ref.pages}`;
    }
    if (citations.length) {
      const src = document.createElement("div");
      src.className = "sources";
      src.innerHTML = `<b>${L("ম্যানুয়াল রেফারেন্স (চাপুন):", "Manual pages (tap):")}</b> ` + citations.map((c) =>
        `<button type="button" class="srcbtn" data-n="${c.n}">${c.n} · ${L("পৃষ্ঠা", "page")} ${esc(c.pages)}</button>`).join(" ");
      div.appendChild(src);
    }
    if (window.speechSynthesis) {
      const say = document.createElement("button");
      say.type = "button"; say.className = "saybtn"; say.textContent = L("🔊 শুনুন", "🔊 Listen");
      say.onclick = () => speak(text, say);
      div.appendChild(say);
    }
    if (meta.asks) {
      div.classList.add("hascard");
      div.appendChild(drawCard(meta, meta.waiting));
      if (meta.waiting) $("textInput").blur();  // the keyboard and the big message box would cover the card
    } else if (meta.ask) {
      div.appendChild(askTools(meta.ask, meta.waiting));
    }
    if (meta.stage === "escalate") div.append(emailButton(), reportButton());
  } else if (role === "user") {
    if (meta.answers) fillCard($("messages"), meta.answers, meta.result);
    if (meta.card) return;  // the answers are on their card, not in a bubble of their own
    div.textContent = text;
    if (photoCount) div.appendChild(messagePhotos(photoCount, meta.blobs, meta.id));
  } else {
    div.textContent = text;
  }
  $("messages").appendChild(div);
  // The message box lies over the bottom of the page: the answer buttons must end above it.
  div.style.scrollMarginBottom = `${document.querySelector(".dock").offsetHeight + 10}px`;
  div.style.scrollMarginTop = `${document.querySelector("header").offsetHeight + 8}px`;
  div.scrollIntoView({ behavior: "smooth", block: meta.asks && meta.waiting ? "start" : "end" });  // a card: from its first question
}

// ---------- Answering the AI's questions with one tap ----------
// A single question or instruction (facts needed together: questionCard below). The technician answers with a tap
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
      + btn("inconclusive", L("? অনিশ্চিত", "? Inconclusive")) + btn("na", L("প্রযোজ্য নয়", "Not applicable"));
    else if (ask.answer_type === "number") {
      // A normal text box with its own 🎤: number boxes and number pads refuse Bangla digits, and
      // number pads have no microphone. The server reads "২৩০", "২৩০ ভোল্ট" and "230" (app/i18n.py).
      row.innerHTML = `<input maxlength="40" autocomplete="off" enterkeyhint="send" placeholder="${L("সংখ্যা, যেমন ২৩০", "Number, e.g. 230")}">
        <span class="unit">${esc(ask.unit || "")}</span>${voiceOk() ? '<button type="button" class="iconbtn mic">🎤</button>' : ""}
        <button type="button" class="yes num">${L("পাঠান", "Send")}</button>`;
      const input = row.querySelector("input"), mic = row.querySelector(".mic");
      if (mic) {
        mic.title = mic.ariaLabel = L("সংখ্যাটি বলুন", "Say the number");
        mic.onclick = () => { if (!voice.rec) input.value = ""; toggleVoice(input, mic); };
      }
      row.querySelector(".num").onclick = () => {
        const text = input.value.trim();
        if ((text.match(NUMBERS) || []).length !== 1) {
          toast(L("একটি সংখ্যা লিখুন বা বলুন, যেমন ২৩০।", "Type or say one number, for example 230."));
          return;
        }
        stopVoice(true);
        answer(text);
      };
      input.onkeydown = (e) => { if (e.key === "Enter") row.querySelector(".num").click(); };
    } else {
      row.innerHTML = `<p class="hint">${ask.answer_type === "photo"
        ? L("📷 দিয়ে ছবি তুলে পাঠান।", "Take a photo with 📷 and send it.")
        : L("নিচে লিখে" + (voiceOk() ? " বা 🎤 বলে" : "") + " উত্তর দিন।",
            "Type" + (voiceOk() ? " or 🎤 speak" : "") + " your answer below.")}</p>`;
    }
    row.insertAdjacentHTML("beforeend", ask.answer_type === "test"
      ? btn("not_tested", L("পরীক্ষা করা যায়নি", "Not tested"), "unknown")
      : btn("unknown", L("জানি না / পারছি না", "Don't know / can't check"), "unknown"));
    for (const b of row.querySelectorAll("button[data-v]")) b.onclick = () => answer(b.dataset.v);
    box.appendChild(row);
  }
  box.append(askHelp(ask));
  return box;
}

// "How to check" (a small window that can be closed) and "Why?" under a question.
function askHelp(ask) {
  const box = document.createElement("div");
  box.className = "askhelp";
  if (ask.how) {
    const how = document.createElement("button");
    how.type = "button"; how.className = "why"; how.textContent = ask.solution ? L("🔍 কীভাবে করব", "🔍 How to do it") : L("🔍 কীভাবে দেখব", "🔍 How to check");
    how.onclick = () => {
      $("howTitle").textContent = ask.text;
      $("howText").innerHTML = renderMarkdown(ask.how);
      $("howDialog").showModal();
    };
    box.append(how);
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

function likelyCauses(list) {
  const box = document.createElement("div");
  box.className = "likely";
  box.innerHTML = `<b>${L("সম্ভাব্য কারণ", "Possible causes")}</b><ul>${list.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  return box;
}

// ---------- A card: 2 to 5 facts the AI needs together ----------
// Every answered question turns green with a ✓ and can still be changed; one button sends them all.
// Answers not sent yet are kept on the phone, so a call or a reload does not lose them.
const CARD_KEY = "madai_card";
const NUMBERS = /\p{Nd}[\p{Nd},.]*/gu;

function questionCard(asks, waiting, id) {
  const card = document.createElement("div");
  card.className = "qcard";
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(CARD_KEY)) || {}; } catch (e) { /* nothing kept */ }
  const values = asks.map((_, i) => (waiting && saved.id === id && saved.values?.[i]) || null);
  card.innerHTML = `<div class="qhead"><b></b><span class="qcount"></span></div><div class="qbar"><i></i></div>`;
  const send = document.createElement("button");
  send.type = "button"; send.className = "primary qsend";

  const refresh = () => {
    const done = values.filter((v) => v !== null).length;
    card.querySelector(".qhead b").textContent = waiting ? L("এই তথ্যগুলো দিন", "Please fill in") : L("তথ্য", "Information");
    card.querySelector(".qcount").textContent = `${localDigits(done)}/${localDigits(asks.length)}`;
    card.querySelector(".qbar i").style.width = `${100 * done / asks.length}%`;
    [...card.querySelectorAll(".q")].forEach((q, i) => {
      q.classList.toggle("done", values[i] !== null);
      q.querySelector(".qn").textContent = values[i] !== null ? "✓" : localDigits(i + 1);
    });
    send.disabled = done < asks.length;
    send.textContent = done < asks.length
      ? L(`আরও ${localDigits(asks.length - done)}টি উত্তর বাকি`, `${asks.length - done} more to answer`)
      : L("✓ উত্তর পাঠান", "✓ Send the answers");
  };
  const set = (i, value) => {
    values[i] = value;
    localStorage.setItem(CARD_KEY, JSON.stringify({ id, values }));
    refresh();
  };

  asks.forEach((ask, i) => {
    const q = document.createElement("div");
    q.className = "q";
    q.innerHTML = `<span class="qn"></span><div class="qbody"><p class="qtext">${esc(ask.text)}</p></div>`;
    const body = q.lastChild;
    const help = askHelp(ask);
    if (waiting) {
      const row = cardAnswer(ask, values[i], (v) => set(i, v));
      body.append(row);
      help.prepend(row.querySelector(".qskip"));  // "Don't know" beside "Why?": a shorter card
    }
    body.append(help);
    card.append(q);
  });
  if (waiting) {
    send.onclick = () => { stopVoice(); sendCard(card, values); };
    card.append(send);
    card.values = values;  // a typed message takes the answers given so far along
  }
  refresh();
  return card;
}

// ---------- The solution: every step, the test after the repair, and what came of it ----------
// Steps can be marked in any order, only the steps after a lockout wait until the lockout is done.
// guess: in Auto mode the number of this likely solution.
function solutionCard(asks, waiting, id, guess) {
  const steps = asks.slice(0, -1), test = asks[asks.length - 1];
  const card = document.createElement("div");
  card.className = "qcard solution";
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(CARD_KEY)) || {}; } catch (e) { /* nothing kept */ }
  const values = steps.map((_, i) => (waiting && saved.id === id && saved.values?.[i]) || null);
  card.innerHTML = `<div class="qhead"><b>${guess ? L(`⚡ সম্ভাব্য সমাধান ${localDigits(guess)}`, `⚡ Likely solution ${guess}`) : L("🔧 সমাধান", "🔧 Solution")}</b><span class="qcount"></span></div><div class="qbar"><i></i></div>`;
  const refresh = () => {
    const done = values.filter((v) => v !== null).length;
    card.querySelector(".qcount").textContent = `${localDigits(done)}/${localDigits(steps.length)}`;
    card.querySelector(".qbar i").style.width = steps.length ? `${100 * done / steps.length}%` : "0";
    let closed = false;
    [...card.querySelectorAll(".q")].forEach((q, i) => {
      const bad = ["problem", "fail"].includes(values[i]);
      q.classList.toggle("done", values[i] !== null && !bad);
      q.classList.toggle("bad", bad);
      q.classList.toggle("locked", waiting && closed);
      q.querySelector(".qn").textContent = waiting && closed ? "🔒" : bad ? "✗" : values[i] !== null ? "✓" : localDigits(i + 1);
      for (const el of q.querySelectorAll(".qanswer button, .qanswer input, .qskip")) el.disabled = closed;
      closed ||= !!steps[i].lock && values[i] !== "done";
    });
    const note = card.querySelector(".locknote");
    if (note) note.hidden = !closed;
  };
  steps.forEach((ask, i) => {
    const q = document.createElement("div");
    q.className = "q" + (ask.lock ? " lockout" : "");
    q.innerHTML = `<span class="qn"></span><div class="qbody"><p class="qtext">${esc(ask.text)}</p></div>`;
    const body = q.lastChild, help = askHelp(ask);
    if (waiting) {
      const row = cardAnswer(ask, values[i], (v) => {
        values[i] = v;
        localStorage.setItem(CARD_KEY, JSON.stringify({ id, values }));
        refresh();
      });
      body.append(row);
      help.prepend(row.querySelector(".qskip"));
    }
    body.append(help);
    card.append(q);
    if (waiting && ask.lock && i < steps.length - 1) {
      card.insertAdjacentHTML("beforeend", `<p class="locknote">${L("🔒 উপরের lockout শেষ হলে পরের ধাপ খুলবে।", "🔒 The next steps open when the lockout above is done.")}</p>`);
    }
  });
  card.insertAdjacentHTML("beforeend", `<div class="qtest"><b>${L("শেষে পরীক্ষা করুন", "Then test it")}</b><p>${esc(test.text)}</p></div>`);
  if (test.how) card.lastChild.append(askHelp(test));
  if (waiting) {
    const row = document.createElement("div");
    row.className = "results";
    for (const [result, label] of [["solved", L("✓ সমাধান হয়েছে", "✓ Problem solved")], ["not_solved", L("✗ সমাধান হয়নি", "✗ Not solved")],
      ["new_error", L("⚠ নতুন error", "⚠ New error")]]) {
      const b = document.createElement("button");
      b.type = "button"; b.className = `result ${result}`; b.textContent = label;
      b.onclick = () => { stopVoice(); card.classList.add("sending"); postResult(result, values); };
      row.append(b);
    }
    card.append(row);
    card.values = values;
  }
  refresh();
  return card;
}

const drawCard = (m, waiting) => (m.solution ? solutionCard : questionCard)(m.asks, waiting, m.id, m.guess);
const OUTCOME = { solved: L("✓ সমস্যার সমাধান হয়েছে", "✓ Problem solved"), not_solved: L("✗ সমাধান হয়নি", "✗ Not solved"),
  new_error: L("⚠ নতুন error এসেছে", "⚠ New error") };

async function postResult(result, values) {
  if (result === "not_solved") thinking(true); $("sendBtn").disabled = true;
  try {
    const r = await postJson(`/api/cases/${state.caseId}/result`, { result, values });
    localStorage.removeItem(CARD_KEY);
    showReplies(r.messages);
    if (r.solved) openRating();
    else if (result === "new_error") $("textInput").focus();
  } catch (e) {
    await resumeCase(state.caseId);  // after an AI error the result is kept: "Try again" sends it
    addMessage("error", "⚠ " + e.message);
  } finally {
    thinking(false); $("sendBtn").disabled = false;
  }
}

// While MAD AI makes an answer: moving dots, and after a while a word that it still works.
function thinking(on) {
  clearTimeout(thinking.timer);
  const box = $("typing"), more = $("typingMore");
  box.hidden = !on;
  if (!on) return;
  $("typingText").textContent = L("MAD AI ভাবছে…", "MAD AI is thinking…");
  more.textContent = L("আপনার তথ্য মিলিয়ে দেখা হচ্ছে", "Working through your information");
  thinking.timer = setTimeout(() => {
    more.textContent = L("এখনো কাজ চলছে, একটু অপেক্ষা করুন", "Still working, please wait a little longer");
  }, 15000);
  box.style.scrollMarginBottom = `${document.querySelector(".dock").offsetHeight + 10}px`;
  setTimeout(() => box.scrollIntoView({ behavior: "smooth", block: "end" }), 50);  // after the answers are drawn
}

const localDigits = (n) => L(String(n).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]), String(n));

// The answer buttons or box of one question on a card. give(value or null) keeps the answer.
function cardAnswer(ask, value, give) {
  const row = document.createElement("div");
  row.className = "qanswer";
  const options = {
    yes_no: [["yes", L("হ্যাঁ", "Yes")], ["no", L("না", "No")]],
    done: [["done", L("✓ হয়েছে", "✓ Done")], ["problem", L("✗ সমস্যা", "✗ Problem")]],
    test: [["pass", "PASS"], ["fail", "FAIL"], ["inconclusive", L("অনিশ্চিত", "Not sure")], ["na", L("প্রযোজ্য নয়", "Not applicable")]],
    choice: (ask.options || []).map((o, i) => [String(i), o]),
  }[ask.answer_type];
  const buttons = [];
  const mark = (v) => { for (const b of buttons) { b.classList.toggle("on", b.dataset.v === v); b.setAttribute("aria-pressed", b.dataset.v === v); } };
  const add = (v, label, cls, onto) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = cls; b.dataset.v = v; b.textContent = label;
    b.onclick = () => { if (input) { stopVoice(); input.value = ""; } mark(v); give(v); };
    buttons.push(b); onto.append(b);
  };
  let input = null;
  if (options) {
    const grid = document.createElement("div");
    grid.className = "qopts" + (options.some(([, l]) => l.length > 16) ? " long" : "");
    for (const [v, label] of options) add(v, label, "qopt", grid);
    row.append(grid);
  } else {
    const number = ask.answer_type === "number";
    const line = document.createElement("div");
    line.className = "qline";
    line.innerHTML = `<input maxlength="${number ? 40 : 500}" autocomplete="off" enterkeyhint="done" placeholder="${
      number ? L("সংখ্যা", "Number") : L("উত্তর লিখুন", "Type the answer")}">${number && ask.unit ? `<span class="unit">${esc(ask.unit)}</span>` : ""}`;
    input = line.querySelector("input");
    input.setAttribute("aria-label", ask.text);
    if (voiceOk()) {
      const mic = document.createElement("button");
      mic.type = "button"; mic.className = "iconbtn mic"; mic.textContent = "🎤";
      mic.title = mic.ariaLabel = L("বলে উত্তর দিন", "Say the answer");
      mic.onclick = () => { if (!voice.rec && number) input.value = ""; toggleVoice(input, mic); };
      line.append(mic);
    }
    const read = () => {
      const text = input.value.trim();
      const ok = number ? (text.match(NUMBERS) || []).length === 1 : !!text;
      line.classList.toggle("bad", !!text && !ok);
      if (text) mark(null);
      give(ok ? text : buttons.some((b) => b.classList.contains("on")) ? "unknown" : null);
    };
    input.oninput = read;  // voice sends the same event (listen)
    input.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); input.blur(); } };
    row.append(line);
  }
  if (ask.answer_type === "test") add("not_tested", L("পরীক্ষা করা যায়নি", "Not tested"), "qskip", row);
  else add("unknown", L("জানি না / পারছি না", "Don't know"), "qskip", row);
  if (value !== null) {
    if (buttons.some((b) => b.dataset.v === value)) mark(value);
    else if (input) input.value = value;
  }
  return row;
}

async function sendCard(card, values) {
  card.classList.add("sending");  // the server's reply (or resumeCase after an error) draws the card again
  card.querySelector(".qsend").textContent = L("✓ উত্তর পাঠানো হয়েছে", "✓ Answers sent");
  await postAnswer({ values });
}

// The answers on the newest card: green, with a ✓, no longer to be changed.
function fillCard(box, answers, result) {
  const card = [...box.querySelectorAll(".qcard")].pop();
  if (!card) return;
  card.classList.remove("sending");
  delete card.values;
  for (const el of card.querySelectorAll(".qsend, .results, .locknote")) el.remove();
  if (result) card.insertAdjacentHTML("beforeend", `<p class="outcome ${result}">${OUTCOME[result]}</p>`);
  let done = 0;
  const items = [...card.querySelectorAll(".q")];
  for (const q of items) {
    const found = answers.find((a) => a.q === q.querySelector(".qtext").textContent);
    for (const el of q.querySelectorAll(".qanswer, .askhelp")) el.remove();
    const bad = /✗/.test(found?.a);
    q.classList.toggle("done", !!found && !bad);
    q.classList.toggle("bad", bad);
    q.classList.remove("locked");
    q.querySelector(".qn").textContent = found ? (bad ? "✗" : "✓") : "–";
    if (!found) continue;
    done += 1;
    q.querySelector(".qtext").insertAdjacentHTML("afterend", `<p class="qgiven">${esc(found.a)}</p>`);
  }
  if (!card.classList.contains("solution")) card.querySelector(".qhead b").textContent = L("তথ্য দেওয়া হয়েছে", "Information given");
  card.querySelector(".qcount").textContent = `${localDigits(done)}/${localDigits(items.length)}`;
  card.querySelector(".qbar i").style.width = `${items.length ? 100 * done / items.length : 0}%`;
}

// Only the newest question takes answers: older answer buttons are removed.
function clearAnswerButtons() {
  for (const el of document.querySelectorAll(".asktools .answer, .retry, #messages .qanswer, .qskip, .qsend, .results, .locknote")) el.remove();
}

function showReplies(messages) {
  for (const m of messages) {
    if (m.role === "assistant") {
      addMessage("assistant", m.text, m.citations || [], 0, { ...m, waiting: !!m.ask });
    } else if (m.role === "user") {
      addMessage("user", m.text, [], 0, m);
    }
  }
}

async function answer(value) {
  clearAnswerButtons();
  await postAnswer({ value });
}

async function postAnswer(body) {
  thinking(true); $("sendBtn").disabled = true;
  try {
    const r = await api(`/api/cases/${state.caseId}/answer`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    localStorage.removeItem(CARD_KEY);
    showReplies(r.messages);
  } catch (e) {
    await resumeCase(state.caseId);  // show what was saved (the answer is kept even if the AI failed)
    addMessage("error", "⚠ " + e.message);
  } finally {
    thinking(false); $("sendBtn").disabled = false;
  }
}

// After an AI error the tap answers are saved; this sends them again.
function retryButton() {
  const b = document.createElement("button");
  b.type = "button"; b.className = "primary retry"; b.textContent = L("↻ আবার চেষ্টা করুন", "↻ Try again");
  b.onclick = async () => {
    b.disabled = true; thinking(true);
    try {
      const r = await api(`/api/cases/${state.caseId}/continue`, { method: "POST" });
      b.remove();
      showReplies(r.messages);
    } catch (e) { toast(e.message); b.disabled = false; }
    finally { thinking(false); }
  };
  $("messages").appendChild(b);
}

// ---------- Mode: Auto (the likely solutions first) or Diagnostic (step by step) ----------
const MODES = {
  auto: { name: L("⚡ অটো", "⚡ Auto"), note: L("সরাসরি সবচেয়ে সম্ভাব্য সমাধান, কাজ না হলে পরেরটি।", "The most likely solution at once; if it does not work, the next one.") },
  diagnostic: { name: L("🔍 ডায়াগনস্টিক", "🔍 Diagnostic"), note: L("ধাপে ধাপে প্রশ্ন ও পরীক্ষা করে কারণ খুঁজে তারপর সমাধান।", "Questions and checks step by step, then the solution.") },
};
state.startMode = localStorage.getItem("madai_mode") === "diagnostic" ? "diagnostic" : "auto";  // for new cases

function modeLine(text) {
  const p = document.createElement("p");
  p.className = "modeline"; p.textContent = text;
  return p;
}
function showMode(mode) {  // of the open case
  state.mode = mode;
  const [icon, name] = MODES[mode].name.split(" ");
  $("chatMode").textContent = `${icon} ▾`;  // only the icon: a narrow row; the name is in the window it opens
  $("chatMode").ariaLabel = L(`মোড: ${name}। বদলান`, `Mode: ${name}. Change it`);
}
function pickStartMode(mode) {
  state.startMode = mode;
  localStorage.setItem("madai_mode", mode);
  for (const b of $("modePick").children) { b.classList.toggle("on", b.dataset.mode === mode); b.setAttribute("aria-pressed", b.dataset.mode === mode); }
  $("modeNote").textContent = MODES[mode].note;
}
pickStartMode(state.startMode);
for (const b of $("modePick").children) b.onclick = () => pickStartMode(b.dataset.mode);

const inChat = () => !$("viewChat").hidden;
function openModes() {
  const now = inChat() ? state.mode : state.startMode;
  for (const b of $("modeDialog").querySelectorAll("[data-mode]")) { b.classList.toggle("selected", b.dataset.mode === now); b.setAttribute("aria-pressed", b.dataset.mode === now); }
  $("modeDialog").showModal();
}
$("modeInfo").onclick = $("chatMode").onclick = openModes;
$("modeClose").onclick = () => $("modeDialog").close();
for (const b of $("modeDialog").querySelectorAll("[data-mode]")) {
  b.onclick = () => {
    $("modeDialog").close();
    if (inChat()) changeMode(b.dataset.mode); else pickStartMode(b.dataset.mode);
  };
}

// In an open case: with a question or a solution on the screen MAD AI answers again in the new mode.
async function changeMode(mode) {
  if (mode === state.mode) return;
  if (!$("typing").hidden) return toast(L("MAD AI-এর উত্তর আসা পর্যন্ত অপেক্ষা করুন।", "Wait until MAD AI has answered."));
  stopVoice();
  const card = [...document.querySelectorAll("#messages .qcard")].pop();
  card?.classList.add("sending");
  thinking(true); $("sendBtn").disabled = true;
  try {
    const r = await postJson(`/api/cases/${state.caseId}/mode`, { mode, filled: card?.values || [] });
    if (r.messages.length) {
      localStorage.removeItem(CARD_KEY);
      clearAnswerButtons();
      showReplies(r.messages);
    } else toast(`${MODES[mode].name}: ${MODES[mode].note}`);
    showMode(r.mode);
  } catch (e) {
    await resumeCase(state.caseId).catch(() => {});  // nothing was changed: the question is back
    addMessage("error", "⚠ " + e.message);
  } finally {
    card?.classList.remove("sending");
    thinking(false); $("sendBtn").disabled = false;
  }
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
    b.innerHTML = `<b>${esc(m.icon || "")} ${esc(m.name)}</b>`;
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
  fillEmergency();
  localStorage.setItem("madai_module", id);
  loadProjects().then(() => { showProjectNote(); if (document.activeElement === $("siteInput")) showProjectSuggestions(); });
  for (const c of $("moduleList").children) c.classList.toggle("selected", c.dataset.id === id);
  $("startNotice").innerHTML = m.notice;
  $("siteInput").placeholder = m.site_placeholder;
  state.equipment = null;
  $("startBtn").disabled = true;
  // Numbered machines (generators: Product Number)
  state.unit = null;
  $("unitBox").hidden = !m.units;
  if (m.units) {
    $("unitTitle").textContent = m.units.title;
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
    ? L("এই প্রজেক্টে এখনো কোনো জেনারেটর নেই। Product Number জানা থাকলে নিচে যোগ করুন, না জানলে খালি রাখুন।", "This project has no generator yet. Add one below if you know its Product Number, or leave it empty.")
    : L("Product Number জানা থাকলে নিচে লিখুন, না জানলে খালি রাখুন।", "Enter the Product Number below if you know it, or leave it empty.")}</p>`;
  for (const u of list.slice(0, 12)) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "card"; b.dataset.id = u.unit_id;
    const rec = u.record || {};
    const what = [rec.generator_brand, rec.engine_model, rec.prime_kva && rec.prime_kva.value + " kVA"]
      .map((x) => (x && x.value) || x).filter(Boolean).join(" · ");
    const mt = u.maintenance || {};
    const badge = mt.overdue ? `<span class="badge overdue">🔧 ${mt.overdue} ${L("সময় পার", "overdue")}</span>`
      : mt.soon ? `<span class="badge soon">🔧 ${mt.soon} ${L("শীঘ্রই", "due soon")}</span>` : "";
    b.innerHTML = `<b>${esc(u.unit_id)}</b> ${esc(u.name || "")} ${badge}
      <div class="meta">${esc(what || L("রেকর্ড খালি", "record empty"))} · ${L("কেস", "cases")}: ${u.cases}${project ? "" : " · " + esc(u.project)}</div>`;
    b.onclick = () => {  // a second tap takes the choice back (the Product Number is optional)
      if (state.unit !== u.unit_id) return selectUnit(u.unit_id);
      state.unit = null;
      markUnit();
    };
    box.appendChild(b);
  }
  if (state.unit) markUnit();
}

function markUnit() {
  for (const c of $("unitList").children) c.classList && c.classList.toggle("selected", c.dataset.id === state.unit);
  $("unitSel").hidden = !state.unit;
  if (state.unit) $("unitSel").querySelector("span").textContent = `${L("বাছাই", "Chosen")}: ${state.unit}`;
}

function selectUnit(id) {
  state.unit = unitKey(id);
  const u = (state.units || []).find((x) => x.unit_id === state.unit);
  if (u && u.project && !$("siteInput").value.trim()) { $("siteInput").value = u.project; showProjectNote(); }
  markUnit();
}

$("unitAdd").onclick = async () => {
  const id = unitKey($("unitInput").value);
  if (!id) { toast(L("Product Number ঐচ্ছিক। জানা না থাকলে খালি রেখে নিচে \"কেস শুরু করুন\" চাপুন।", "The Product Number is optional. If you do not know it, leave it empty and tap \"Start the case\" below.")); return; }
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
        ${item.source === "technician" ? `<span class="src">${L("টেকনিশিয়ান", "technician")}</span>` : ""}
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
    toast(L("রেকর্ড সংরক্ষণ হয়েছে।", "The record is saved."));
    loadUnits();
  } catch (e) { toast(e.message); }
};
$("unitClose").onclick = () => $("unitDialog").close();

// ---------- Preventive maintenance of the chosen machine (M4) ----------
const DUE_TEXT = { overdue: L("⚠ সময় পার", "⚠ Overdue"), soon: L("শীঘ্রই", "Due soon"), ok: L("ঠিক আছে", "OK"),
                   never: L("আগের সার্ভিসের রেকর্ড নেই", "No service recorded"), as_needed: L("যখন দরকার", "When required"),
                   unknown: L("অজানা: running hours লেখা নেই", "Unknown: running hours not recorded") };
// Today in the phone's own time zone (toISOString is UTC: before 6 am in Bangladesh it gave yesterday).
const localDate = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const unitPath = () => `/api/units/${encodeURIComponent(state.module)}/${encodeURIComponent(state.unit)}`;

function renderMaint(r) {
  $("maintSchedules").innerHTML = r.schedules.length
    ? r.schedules.map((s) => `${esc(s.title)}${s.policy ? ` · <b>${L("company policy (maker-এর নয়)", "company policy (not the maker's)")}</b>` : ""}`
        + (s.status === "verified" ? "" : L(" · যাচাই বাকি", " · needs review")) + ` · <i>${esc(s.source || "")}</i>`).join("<br>")
    : L("এই জেনারেটরের ইঞ্জিনের maintenance schedule এখনো নেই। রেকর্ডে engine brand ও model লিখুন; schedule না থাকলে manual থেকে যোগ করতে হবে।",
        "There is no maintenance schedule for this generator's engine yet. Fill in the engine brand and model in the record; if there is still none, it must be added from the manual.");
  $("maintDue").innerHTML = r.due.map((d) => `<label class="due ${d.status}">
      <input type="checkbox" value="${esc(d.task)}">
      <span class="what"><b>${esc(d.item)}</b> · ${esc(d.operation_text || d.operation)}
        <span class="when"><br>${d.interval_text ? esc(d.interval_text)
          : [d.hours ? L(`প্রতি ${d.hours} h`, `every ${d.hours} h`) : "", d.months ? L(`প্রতি ${d.months} মাস`, `every ${d.months} months`) : "",
             d.days ? L(`প্রতি ${d.days} দিন`, `every ${d.days} days`) : ""]
              .filter(Boolean).join(L(" বা ", " or ")) + (d.hours && (d.months || d.days) ? L(" (যেটা আগে)", " (whichever is first)") : "")} · ${DUE_TEXT[d.status]}
        ${d.next_hours ? ` · ${L("পরের", "next")}: ${d.next_hours} h` : ""}${d.next_date ? ` · ${esc(d.next_date)}` : ""}
        ${d.last_date ? ` · ${L("শেষ", "last")}: ${esc(d.last_date)}` : ""}${d.page ? ` · ${L("পৃ.", "p.")} ${esc(d.page)}` : ""}</span></span></label>`).join("");
  $("maintHours").placeholder = r.running_hours ? L(`এখন রেকর্ডে: ${r.running_hours} h`, `Now in the record: ${r.running_hours} h`) : L("যেমন: ১২৫০", "For example: 1250");
  $("maintHistory").innerHTML = r.services.length ? r.services.map((v) =>
    `<p>${esc(v.date)}${v.hours != null ? ` · ${v.hours} h` : ""} · ${esc(v.tasks.map((t) => (r.due.find((d) => d.task === t) || {}).item || t).join(", "))}
     ${v.parts ? ` · parts: ${esc(v.parts)}` : ""}${v.notes ? ` · ${esc(v.notes)}` : ""}${v.technician ? ` · ${esc(v.technician)}` : ""}</p>`).join("")
    : L("এখনো কোনো সার্ভিস লেখা হয়নি।", "No services yet.");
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
                             parts: $("maintParts").value, notes: $("maintNotes").value }) });
    renderMaint(r);
    $("maintHours").value = ""; $("maintParts").value = ""; $("maintNotes").value = "";
    toast(L("সার্ভিস সংরক্ষণ হয়েছে।", "The service is saved."));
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
    // The Android app shows the same help when it cannot reach MAD AI.
    window.MadAiApp?.keep(JSON.stringify({ lang: state.lang, number: state.emergencyNumber, steps: $("sosList").innerHTML }));
  }
}

async function loadEquipment(module) {
  const list = await api("/api/equipment" + (module ? `?module=${encodeURIComponent(module)}` : ""));
  const box = $("equipmentList");
  box.innerHTML = "";
  if (!list.length) box.innerHTML = `<p class="muted">${L("কোনো যন্ত্র পাওয়া যায়নি। manuals/ ফোল্ডারে যোগ করুন।", "No equipment found. Add it in the manuals/ folder.")}</p>`;
  for (const eq of list) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "card";
    b.innerHTML = `<b>${esc(eq.name)}</b> ${eq.is_sample ? '<span class="tag">SAMPLE</span>' : ""}
      <div class="meta">${esc([eq.category, eq.brand, eq.model].filter(Boolean).join(" · "))}</div>
      <div class="meta">📄 ${esc(eq.manuals.join(", ") || (eq.general ? L("যেকোনো মডেল", "any model") : L("ম্যানুয়াল নেই", "no manual")))}</div>`;
    b.onclick = () => {
      state.equipment = eq;
      for (const c of box.children) c.classList.remove("selected");
      b.classList.add("selected");
      $("startBtn").disabled = false;
    };
    box.appendChild(b);
  }
  $("equipmentBox").hidden = list.length === 1;  // only one machine: nothing to choose
  // ...but say which machine it is for: a manual of one controller does not fit another one.
  const only = list.length === 1 && !list[0].general ? list[0] : null;
  $("equipmentOnly").hidden = !only;
  if (only) $("equipmentOnly").textContent = `${L("যন্ত্র", "Equipment")}: ${only.name}`;
  if (list.length === 1) box.firstChild.click();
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
  $("projectHistory").hidden = !(p && p.mine);  // colleagues' cases help the AI but are not listed
  if (p) $("projectNote").querySelector("span").textContent = L(`এই প্রজেক্টে আগের কেস: ${p.cases}টি। MAD AI সেগুলোর ফলাফল দেখবে।`,
    `Earlier cases of this project: ${p.cases}. MAD AI looks at their results.`);
}
$("siteInput").oninput = () => {
  showProjectNote(); showProjectSuggestions();
  clearTimeout(loadUnits.t); loadUnits.t = setTimeout(loadUnits, 400);  // this project's generators
};
$("siteInput").onfocus = showProjectSuggestions;
$("siteInput").onblur = () => setTimeout(() => { $("projectSuggest").hidden = true; }, 150);

$("startBtn").onclick = async () => {
  if (!$("siteInput").value.trim()) {
    toast(L("প্রজেক্টের নাম লিখুন।", "Enter the project name."));
    $("siteInput").focus();
    return;
  }
  const mod = (state.modules || {})[state.equipment.module];
  // A number typed but not added yet counts too (the server adds the new machine).
  const unit = mod && mod.units ? state.unit || unitKey($("unitInput").value) : "";
  if (mod && mod.units && mod.units.required && !unit) {
    toast(L(`${mod.units.label} বাছুন বা যোগ করুন।`, `Choose or add the ${mod.units.label}.`));
    $("unitInput").focus();
    return;
  }
  if (mod && mod.start_situation) return openSituation();
  await startCase(unit);
};

// situation: what the elevator's screen asked; message: sent to MAD AI at once as the first message.
async function startCase(unit = "", situation = {}, message = "") {
  if (startCase.busy) return;  // a second tap must not make a second case
  startCase.busy = true;
  try {
    const r = await postJson("/api/cases", { equipment_id: state.equipment.id, site: $("siteInput").value,
      unit_id: unit, language: state.lang, situation: { ...situation, current: message }, mode: state.startMode });
    openCase(r.case_id, state.equipment.name, $("siteInput").value, state.equipment.id, state.equipment.module, unit, r.situation, message);
    showMode(state.startMode);
    $("unitInput").value = "";
    if (message) { $("textInput").value = message; $("composer").requestSubmit(); $("textInput").blur(); }
  } catch (e) { toast(e.message); }
  finally { startCase.busy = false; }
}

// ---------- Elevator: the situation, before the chat ----------
const EARLIER_MAX = 5;
const earlier = [];  // the earlier errors on the screen: { row, error, changes }

// One of several choices is open at a time; its form shows under it.
function pick(button, box, others = []) {
  for (const [b, x] of others) { b.classList.remove("selected"); b.setAttribute("aria-expanded", false); x.hidden = true; }
  button.classList.add("selected"); button.setAttribute("aria-expanded", true);
  box.hidden = false;
}
const unpick = (...pairs) => pairs.forEach(([b, x]) => { b.classList.remove("selected"); b.setAttribute("aria-expanded", false); x.hidden = true; });

function openSituation() {
  $("sitWhere").textContent = `🔧 ${state.equipment.name} · ${$("siteInput").value.trim()}`;
  unpick([$("sitRun"), $("sitRunBox")], [$("sitFirst"), $("sitFirstForm")], [$("sitOther"), $("sitOtherForm")]);
  $("sitFirstForm").reset(); $("sitOtherForm").reset();
  $("sitEarlier").innerHTML = ""; earlier.length = 0; addEarlier();
  $("sitCurrentBox").hidden = $("sitStart").hidden = true;
  $("sitCurrentBtn").hidden = false;
  show("viewState");
}

function refreshEarlier() {
  earlier.forEach((e, i) => {
    const done = !!e.error.value.trim();
    e.row.classList.toggle("done", done);
    e.row.querySelector(".qn").textContent = done ? "✓" : localDigits(i + 1);
    e.row.querySelector(".etitle").textContent = L(`${localDigits(i + 1)} নম্বর error ও subcode`, `Error ${i + 1} and its subcode`);
    e.row.querySelector(".eremove").hidden = earlier.length === 1;
  });
  $("sitAdd").hidden = earlier.length >= EARLIER_MAX;
}

function addEarlier() {
  const row = document.createElement("div"), id = `earlier${Date.now()}`;
  row.className = "q";
  row.innerHTML = `<span class="qn"></span><div class="qbody"><div class="ehead"><label class="etitle" for="${id}"></label>
    <button type="button" class="eremove" aria-label="${L("এই error সরান", "Remove this error")}">✕</button></div>
    <input id="${id}" maxlength="200" autocomplete="off" placeholder="E13, subcode 6">
    <label for="${id}c">${L("কোন parameter বদলে এটি ঠিক হয়েছে?", "Which parameter changes solved it?")}</label></div>`;
  const changes = voiceField(L("যেমন: P04-29 = 1", "For example: P04-29 = 1"));
  changes.box.id = id + "c"; changes.box.maxLength = 500;
  row.lastChild.append(changes.wrap);
  const e = { row, error: row.querySelector("input"), changes: changes.box };
  e.error.oninput = refreshEarlier;
  row.querySelector(".eremove").onclick = () => { stopVoice(); earlier.splice(earlier.indexOf(e), 1); row.remove(); refreshEarlier(); };
  earlier.push(e); $("sitEarlier").append(row);
  refreshEarlier();
  return e;
}
// Every earlier error on the screen needs its code or name; the changes may stay empty.
function earlierComplete() {
  const empty = earlier.find((e) => !e.error.value.trim());
  if (!empty) return true;
  toast(L("আগের error-টি লিখুন।", "Enter the earlier error."));
  empty.error.focus();
  return false;
}

// "E13" becomes "Error code: E13"; words ("the door does not open") are sent as they are.
const errorText = (code, sub = "") => (/\d/.test(code) && code.length <= 40 ? `Error code: ${code}` : code) + (sub ? `, subcode ${sub}` : "");

$("sitBack").onclick = () => { stopVoice(); show("viewStart"); };
$("sitChat").onclick = () => { stopVoice(); startCase(); };
$("sitNew").onclick = () => startCase("", { kind: "new_installation" });
$("sitRun").onclick = () => { pick($("sitRun"), $("sitRunBox")); $("sitFirst").scrollIntoView({ block: "center", behavior: "smooth" }); };
$("sitFirst").onclick = () => { pick($("sitFirst"), $("sitFirstForm"), [[$("sitOther"), $("sitOtherForm")]]); $("sitCode").focus(); };
$("sitOther").onclick = () => { pick($("sitOther"), $("sitOtherForm"), [[$("sitFirst"), $("sitFirstForm")]]); earlier[0].error.focus(); };
$("sitUnknown").onclick = () => startCase("", { kind: "first_time" });
$("sitFirstForm").onsubmit = (ev) => {
  ev.preventDefault();
  const code = $("sitCode").value.trim();
  if (!code) { toast(L("Error code লিখুন, অথবা “জানি না” চাপুন।", "Enter the error code, or press “Don't know”.")); return $("sitCode").focus(); }
  startCase("", { kind: "first_time" }, errorText(code));
};
$("sitAdd").onclick = () => { if (earlierComplete()) { stopVoice(); addEarlier().error.focus(); } };
$("sitCurrentBtn").onclick = () => {
  if (!earlierComplete()) return;
  stopVoice();
  $("sitCurrentBtn").hidden = true;
  $("sitCurrentBox").hidden = $("sitStart").hidden = false;
  $("sitCurrent").focus();
};
$("sitOtherForm").onsubmit = (ev) => {
  ev.preventDefault();
  if ($("sitStart").hidden) return $("sitCurrentBtn").click();  // Enter on the keyboard
  if (!earlierComplete()) return;
  const now = $("sitCurrent").value.trim();
  if (!now) { toast(L("বর্তমান error বা সমস্যাটি লিখুন।", "Enter the current error or problem.")); return $("sitCurrent").focus(); }
  stopVoice();
  startCase("", { kind: "after_other", earlier: earlier.map((e) => ({ error: e.error.value, changes: e.changes.value })) },
    errorText(now, $("sitSub").value.trim()));
};

// The chosen situation, as the first lines of the chat (and in the history).
function situationBox(lines) {
  const box = document.createElement("div");
  box.className = "situation";
  box.innerHTML = `<b>🛗 ${esc(lines[0])}</b>` + lines.slice(1).map((x) => `<p>${esc(x)}</p>`).join("");
  return box;
}

function openCase(caseId, equipmentName, site, equipmentId, module, unitId, situation = [], current = "") {
  state.caseId = caseId;
  state.equipmentId = equipmentId;
  state.caseModule = module || "lift"; fillEmergency();
  localStorage.setItem("madai_case", caseId);
  $("messages").innerHTML = "";
  $("caseBar").textContent = `${state.practice ? L("🧪 অনুশীলন · ", "🧪 Practice · ") : ""}🔧 ${unitId || equipmentName}${site ? " · " + site : ""} · ${L("কেস", "Case")} ${caseId}`;
  if (situation.length) $("messages").append(situationBox(situation));
  if (current) addMessage("assistant", L("**কাজ শুরুর আগে নিশ্চিত করুন যে এলাকা নিরাপদ।**", "**Make sure the area is safe before you start.**"));
  else addMessage("assistant", L(
    "সমস্যাটি বলুন: কী হচ্ছে, display-এ কোনো **fault code** আছে কিনা, কখন থেকে শুরু হয়েছে, আর কী কী চেষ্টা করেছেন। " +
    "Nameplate বা fault display-এর ছবিও পাঠাতে পারেন: 📷 ক্যামেরা, 🖼️ গ্যালারি।\n\n**কাজ শুরুর আগে নিশ্চিত করুন যে এলাকা নিরাপদ।**",
    "Describe the problem: what happens, whether a **fault code** is shown, since when, and what you have tried. " +
    "You can also send a photo of the nameplate or the fault display: 📷 camera, 🖼️ gallery.\n\n**Make sure the area is safe before you start.**"));
  show("viewChat");
  $("textInput").focus();
}

// The language box shows only the language in use; a tap opens the list.
for (const box of document.querySelectorAll(".langpick")) {
  const select = box.querySelector("select");
  select.value = state.lang;
  select.onchange = async () => {
    await setLang(select.value);
    select.value = state.lang;  // not changed now (for example while MAD AI is answering)
  };
  box.onclick = (e) => e.stopPropagation();  // keep the ⋮ menu open while choosing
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
    img.onerror = () => reject(new Error(L("এই ছবিটি খোলা যায়নি।", "This picture could not be opened.")));
    img.src = URL.createObjectURL(file);
  });
}

// 📷 takes a new photo with the camera, 🖼️ picks from the gallery; both add to the same message.
async function addPhotos(ev) {
  for (const f of ev.target.files) {
    if (state.photos.length >= 4) { toast(L("একবারে সর্বোচ্চ ৪টি ছবি", "At most 4 photos at once")); break; }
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
  label.textContent = L(`পাঠানোর জন্য ${state.photos.length}টি ছবি · সরাতে ✕`, `${state.photos.length} photo(s) ready to send · ✕ removes one`);
  box.appendChild(label);
  state.photos.forEach((b, i) => {
    const t = document.createElement("div");
    t.className = "thumb";
    const img = document.createElement("img");
    img.src = URL.createObjectURL(b);
    img.alt = `${L("ছবি", "Photo")} ${i + 1}`;
    const x = document.createElement("button");
    x.type = "button"; x.textContent = "✕"; x.ariaLabel = L("ছবি সরান", "Remove the photo");
    x.onclick = () => { state.photos.splice(i, 1); renderPreviews(); };
    t.append(img, x);
    box.appendChild(t);
  });
}

// Photos inside a sent message. Just sent: from the phone's copy. Reopened case: fetched from the
// server. Tap one to see it big.
function messagePhotos(count, blobs, messageId, caseId = state.caseId) {
  const grid = document.createElement("div");
  grid.className = "pics" + (count === 1 ? " one" : "");
  for (let n = 0; n < count; n++) {
    const img = document.createElement("img");
    img.alt = `${L("ছবি", "Photo")} ${n + 1}`;
    img.onclick = () => { $("photoBig").src = img.src; $("photoDialog").showModal(); };
    if (blobs && blobs[n]) img.src = URL.createObjectURL(blobs[n]);
    else if (messageId) photoUrl(messageId, n, caseId).then((u) => { if (u) img.src = u; });
    grid.appendChild(img);
  }
  return grid;
}

async function photoUrl(messageId, n, caseId = state.caseId) {
  try {
    const res = await fetch(`/api/cases/${caseId}/messages/${messageId}/photos/${n}`);
    return res.ok ? URL.createObjectURL(await res.blob()) : "";
  } catch (e) { return ""; }
}
$("photoClose").onclick = () => $("photoDialog").close();

// ---------- Voice: speech to text, done by the phone's browser (free) ----------
// Chrome on Android has built-in speech recognition (Google's speech service, the same one
// behind voice typing). The words go into the message box so the technician can check them,
// especially fault codes, before sending. Nothing is sent to the AI until they press send.
const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
// iPhone: every browser there uses Apple's speech recognition, and Apple does not offer Bangla
// (not even in the keyboard's dictation). The 🎤 could only fail there, so it is not shown.
// English works on iPhone too.
const voiceOk = () => !!Speech && (state.lang === "en" || !micDevice().startsWith("ios"));
function updateVoiceUI() {
  $("micBtn").hidden = !voiceOk();
  $("textInput").placeholder = voiceOk()
    ? L("সমস্যা লিখুন বা 🎤 চেপে বলুন: fault code, কী হচ্ছে…", "Type or press 🎤 and speak: fault code, what happens…")
    : L("সমস্যা লিখুন: fault code, কী হচ্ছে…", "Type the problem: fault code, what happens…");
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
  if (window.MadAiApp) return "app";
  const ua = navigator.userAgent;
  const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  if (ios) return /CriOS|EdgiOS|FxiOS/.test(ua) ? "ios-other" : "ios-safari";
  if (/Android/.test(ua)) return "android";
  if (/Safari/.test(ua) && !/Chrome|Chromium|Edg/.test(ua)) return "mac-safari";
  return "desktop";
}

const MIC_HELP = {
  "app": ["Android · MAD AI", L([
    "ফোনের <b>Settings</b> → <b>Apps</b> → <b>MAD AI</b> → <b>Permissions</b> → <b>Microphone</b> → <b>Allow</b>।",
    "MAD AI-তে ফিরে আবার 🎤 চাপুন।"], [
    "The phone's <b>Settings</b> → <b>Apps</b> → <b>MAD AI</b> → <b>Permissions</b> → <b>Microphone</b> → <b>Allow</b>.",
    "Go back to MAD AI and press 🎤 again."])],
  "ios-safari": ["iPhone · Safari", L([
    "ঠিকানার ঘরের <b>aA</b> (বা <b>⋯</b>) চিহ্নে চাপুন → <b>Website Settings</b> → <b>Microphone</b> → <b>Allow</b>।",
    "তবুও না হলে iPhone-এর <b>Settings</b> → (<b>Apps</b> →) <b>Safari</b> → <b>Microphone</b> → <b>Allow</b>।",
    "ভয়েসের জন্য Dictation চালু থাকতে হবে: <b>Settings</b> → <b>General</b> → <b>Keyboard</b> → <b>Enable Dictation</b>।",
    "Safari-তে ফিরে পাতাটি reload করে আবার 🎤 চাপুন।"], [
    "Tap <b>aA</b> (or <b>⋯</b>) in the address bar → <b>Website Settings</b> → <b>Microphone</b> → <b>Allow</b>.",
    "Still not working: the iPhone's <b>Settings</b> → (<b>Apps</b> →) <b>Safari</b> → <b>Microphone</b> → <b>Allow</b>.",
    "Voice needs Dictation: <b>Settings</b> → <b>General</b> → <b>Keyboard</b> → <b>Enable Dictation</b>.",
    "Go back to Safari, reload the page and press 🎤 again."])],
  "ios-other": ["iPhone · Chrome", L([
    "iPhone-এর <b>Settings</b> → (<b>Apps</b> →) <b>Chrome</b> → <b>Microphone</b> চালু করুন।",
    "Chrome-এ ফিরে পাতাটি reload করে আবার 🎤 চাপুন।",
    "তবুও কাজ না করলে লিংকটি <b>Safari</b>-তে খুলুন।"], [
    "The iPhone's <b>Settings</b> → (<b>Apps</b> →) <b>Chrome</b> → switch <b>Microphone</b> on.",
    "Go back to Chrome, reload the page and press 🎤 again.",
    "Still not working: open the link in <b>Safari</b>."])],
  "android": ["Android · Chrome", L([
    "ঠিকানার বাঁ পাশের চিহ্নে (🔒 বা ⚙) চাপুন → <b>Permissions</b> → <b>Microphone</b> চালু করুন।",
    "তবুও না হলে ফোনের <b>Settings</b> → <b>Apps</b> → <b>Chrome</b> → <b>Permissions</b> → <b>Microphone</b> → <b>Allow</b>।",
    "পাতাটি reload করে আবার 🎤 চাপুন।"], [
    "Tap the sign left of the address (🔒 or ⚙) → <b>Permissions</b> → switch <b>Microphone</b> on.",
    "Still not working: the phone's <b>Settings</b> → <b>Apps</b> → <b>Chrome</b> → <b>Permissions</b> → <b>Microphone</b> → <b>Allow</b>.",
    "Reload the page and press 🎤 again."])],
  "mac-safari": ["Mac · Safari", L([
    "উপরের মেনুতে <b>Safari</b> → <b>Settings for This Website…</b> → <b>Microphone</b> → <b>Allow</b>।",
    "পাতাটি reload করে আবার 🎤 চাপুন।"], [
    "In the top menu: <b>Safari</b> → <b>Settings for This Website…</b> → <b>Microphone</b> → <b>Allow</b>.",
    "Reload the page and press 🎤 again."])],
  "desktop": [L("কম্পিউটার · Chrome", "Computer · Chrome"), L([
    "ঠিকানার বাঁ পাশের চিহ্নে (🔒 বা ⚙) ক্লিক করুন → <b>Site settings</b> → <b>Microphone</b> → <b>Allow</b>।",
    "Windows-এ তবুও না হলে: <b>Settings</b> → <b>Privacy & security</b> → <b>Microphone</b> → মাইক্রোফোন ও Chrome-এর অনুমতি চালু করুন।",
    "পাতাটি reload করে আবার 🎤 চাপুন।"], [
    "Click the sign left of the address (🔒 or ⚙) → <b>Site settings</b> → <b>Microphone</b> → <b>Allow</b>.",
    "Windows, still not working: <b>Settings</b> → <b>Privacy & security</b> → <b>Microphone</b> → allow the microphone, also for Chrome.",
    "Reload the page and press 🎤 again."])],
};

// Permission is given but the phone's speech service still refuses (on iPhone: Dictation off, or
// Bangla not offered by Apple's speech recognition). Then the keyboard's own 🎤 is the way.
const VOICE_UNAVAILABLE = {
  app: L(["Play Store থেকে <b>Google</b> অ্যাপ (Speech Recognition) ইনস্টল বা আপডেট করুন, তারপর আবার 🎤 চাপুন।",
          "অথবা বার্তার ঘরে চাপ দিয়ে <b>কীবোর্ডের 🎤</b> চেপে বলুন।"],
         ["Install or update the <b>Google</b> app from the Play Store, then press 🎤 again.",
          "Or tap the message box and use the <b>keyboard's 🎤</b>."]),
  ios: L(["iPhone-এ <b>Settings</b> → <b>General</b> → <b>Keyboard</b> → <b>Enable Dictation</b> চালু আছে কিনা দেখুন, তারপর পাতাটি reload করুন।",
          "Safari-তে <b>aA</b> (বা <b>⋯</b>) → <b>Website Settings</b> → <b>Microphone</b> → <b>Allow</b> রাখুন (Ask নয়)।",
          "তবুও না হলে: বার্তার ঘরে চাপ দিন, তারপর <b>কীবোর্ডের 🎤</b> চেপে বলুন। কথা লেখা হয়ে যাবে।"],
         ["Check that <b>Settings</b> → <b>General</b> → <b>Keyboard</b> → <b>Enable Dictation</b> is on, then reload the page.",
          "In Safari: <b>aA</b> (or <b>⋯</b>) → <b>Website Settings</b> → <b>Microphone</b> → <b>Allow</b> (not Ask).",
          "Still not working: tap the message box and use the <b>keyboard's 🎤</b>."]),
  other: L(["এই ব্রাউজারে অ্যাপের ভেতরে বাংলা ভয়েস চালু করা যাচ্ছে না। <b>Google Chrome</b> ব্যবহার করুন।",
            "অথবা বার্তার ঘরে চাপ দিয়ে <b>কীবোর্ডের 🎤</b> চেপে বলুন।"],
           ["Voice does not work inside the app in this browser. Use <b>Google Chrome</b>.",
            "Or tap the message box and use the <b>keyboard's 🎤</b>."]),
};

function showMicHelp(code = "", unavailable = false) {
  if ($("micDialog").open) return;  // one box at a time
  let [device, steps] = MIC_HELP[micDevice()];
  if (unavailable) steps = VOICE_UNAVAILABLE[window.MadAiApp ? "app" : micDevice().startsWith("ios") ? "ios" : "other"];
  $("micDialog").querySelector("h2").textContent =
    unavailable ? L("🎤 এখানে অ্যাপের ভয়েস কাজ করছে না", "🎤 Voice does not work here") : L("🎤 মাইক্রোফোন চালু করুন", "🎤 Switch the microphone on");
  $("micDevice").textContent = device + (code ? ` · error: ${code}` : "");
  $("micSteps").innerHTML = steps.map((s) => `<li>${s}</li>`).join("");  // fixed text, not user input
  $("micDialog").showModal();
}
$("micOk").onclick = () => $("micDialog").close();

const VOICE_ERRORS = {
  "service-not-allowed": L("এই ব্রাউজারে ভয়েস চালু নেই। Chrome ব্যবহার করুন।", "This browser has no voice input. Use Chrome."),
  "no-speech": L("কোনো কথা শোনা যায়নি। আবার 🎤 চেপে বলুন।", "Nothing was heard. Press 🎤 and speak again."),
  "audio-capture": L("মাইক্রোফোন পাওয়া যায়নি।", "No microphone found."),
  "network": L("ভয়েসের জন্য ইন্টারনেট দরকার।", "Voice needs the internet."),
  "language-not-supported": L("এই ফোনে বাংলা ভয়েস চিনতে পারছে না। কিবোর্ডের 🎤 ব্যবহার করুন।", "This phone does not recognise speech in this language. Use the keyboard's 🎤."),
};

// Speech recognition alone does not always show Chrome's "Allow microphone" popup (it can fail
// at once with "not-allowed"). Asking for the microphone directly always shows the popup the
// first time; the stream is closed at once, only the permission is needed.
async function askForMicrophone() {
  if (window.MadAiApp) {
    if (await madaiAskMic()) return (voice.micOk = true);
    showMicHelp("denied");
    return false;
  }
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

// A text box with its own 🎤 button next to it (only where the browser can do voice in the app's language).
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
    btn.title = btn.ariaLabel = L("বাংলায় বলুন", "Speak in English");
    btn.onclick = () => toggleVoice(box, btn);
    wrap.appendChild(btn);
  }
  return { wrap, box };
}

// Speech recognition refused. Show the permission steps only if the microphone is really blocked;
// otherwise the phone's speech service refused (on iPhone: Dictation off, or Bangla not offered).
async function micRefused(code) {
  if (window.MadAiApp) return showMicHelp(code, voice.micOk);
  let blocked = !voice.micOk && code === "not-allowed";
  try {
    const status = await navigator.permissions.query({ name: "microphone" });
    blocked = status.state === "denied";
  } catch (e) { /* browser cannot tell: keep the guess above */ }
  showMicHelp(code, !blocked);
}

async function startVoice(box = $("textInput"), btn = $("micBtn")) {
  if (!window.isSecureContext && !window.MadAiApp) {
    // Browsers only allow the microphone on https (or localhost).
    toast(L("ভয়েস শুধু https লিংকে কাজ করে। এখন কিবোর্ডের 🎤 দিয়ে বলুন।", "Voice works only on an https link. Use the keyboard's 🎤 now."));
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
  rec.lang = L("bn-BD", "en-US");
  rec.interimResults = true;   // show words while the technician is still speaking
  rec.continuous = false;
  voice.before = box.value.trim() ? box.value.trimEnd() + " " : "";
  rec.onresult = (e) => {
    let said = "";
    for (const r of e.results) said += r[0].transcript;
    box.value = voice.before + said;
    if (box.oninput) box.oninput();  // a question card: the answer is there (no real event: that would stop the voice)
    voice.lastHeard = Date.now();
    voice.heard = true;
  };
  rec.onstart = () => { voice.micOk = true; };  // listening began: the microphone is allowed
  rec.onerror = (e) => {
    if (e.error === "no-speech" || e.error === "aborted") return;  // a pause: "end" decides what next
    // "not-allowed" with the microphone already allowed means the speech service itself refused
    // (iPhone: Dictation off or Bangla not offered), so the permission steps would not help.
    if (e.error === "not-allowed" || e.error === "service-not-allowed") micRefused(e.error);
    else toast(VOICE_ERRORS[e.error] || L("ভয়েস সমস্যা: ", "Voice problem: ") + e.error);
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
    toast(L("ভয়েস চালু করা যায়নি।", "Voice could not be started."));
    voiceEnded();
    return;
  }
  voice.rec = rec;
}

$("howClose").onclick = () => $("howDialog").close();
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
  const card = [...document.querySelectorAll("#messages .qcard")].pop();
  if (card?.values?.some((v) => v !== null)) {  // answers given on the card so far go along
    form.append("filled", JSON.stringify(card.values));
  }
  clearAnswerButtons();  // a typed message answers (or replaces) the question on screen
  addMessage("user", text, [], state.photos.length, { blobs: state.photos });
  const sentPhotos = state.photos;
  $("textInput").value = ""; state.photos = []; renderPreviews();
  $("sendBtn").disabled = true; thinking(true);
  try {
    const r = await api(`/api/cases/${state.caseId}/messages`, { method: "POST", body: form });
    const own = r.messages.find((m) => m.role === "user");
    if (own?.answers) fillCard($("messages"), own.answers);
    if (!r.off_topic) localStorage.removeItem(CARD_KEY);
    showReplies(r.messages.filter((m) => m.role !== "user"));  // own bubble is already shown
  } catch (e) {
    // Nothing was saved: redraw the case as it was (with its answer buttons), keep the text to resend.
    $("textInput").value = text; state.photos = sentPhotos; renderPreviews();
    await resumeCase(state.caseId).catch(() => {});
    addMessage("error", "⚠ " + e.message + L(" — আবার পাঠান।", " — Send it again."));
  } finally {
    $("sendBtn").disabled = false; thinking(false);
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
    $("newCaseBtn").textContent = L("মতামত ছাড়াই নতুন কেস", "New case without feedback");
    setupFeedbackForm();
    show("viewEnd");
  } catch (e) { toast(e.message); }
  finally { $("finishBtn").disabled = false; notBusy(); }
};

// End-of-case feedback: the two text boxes get a 🎤, so technicians can speak the real cause.
for (const slot of document.querySelectorAll("#feedbackForm [data-voice]")) {
  const f = voiceField(L(slot.dataset.placeholder, slot.dataset.placeholderEn));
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
    $("newCaseBtn").textContent = L("নতুন কেস", "New case");
    localStorage.removeItem("madai_case");
  } catch (e) { toast(e.message); }
};

// G9: a module with its own case statuses (generator) asks for one of them and whether the
// repair was tested afterwards, instead of Yes / Partly / No.
function setupFeedbackForm() {
  const m = (state.modules || {})[state.caseModule] || {};
  const statuses = (m.case_statuses || []).filter((s) => s.fixed !== "yes");  // "solved" is the question above
  $("partly").hidden = !!statuses.length;  // it is one of the statuses
  $("methodBox").hidden = !statuses.length;
  const choose = () => {
    const fixed = $("feedbackForm").elements.fixed.value;
    $("verifyBox").hidden = !statuses.length || fixed !== "yes";
    $("statusBox").hidden = !statuses.length || fixed !== "no";
    for (const i of $("verifyBox").querySelectorAll("input")) { i.required = !$("verifyBox").hidden; if ($("verifyBox").hidden) i.checked = false; }
    for (const i of $("statusList").querySelectorAll("input")) { i.required = !$("statusBox").hidden; if ($("statusBox").hidden) i.checked = false; }
  };
  $("fixedBox").onchange = choose;
  $("statusList").innerHTML = statuses.map((s) =>
    `<label><input type="radio" name="status" value="${esc(s.value)}"> ${esc(s.label)}</label>`).join("");
  $("verifyQuestion").textContent = m.verify_question || "";
  $("newMethodQuestion").textContent = m.new_method_question || "";
  choose();
}

// G9: the printable case report, made by the server from the case record (no AI call).
// Opened as a real page in a new tab, straight from the tap: on iPhone a blank tab filled in later
// never got the report (the app tab pauses as soon as the new tab shows) and ended on the start screen.
function reportButton() {
  const b = document.createElement("button");
  b.type = "button"; b.className = "secondary"; b.textContent = L("📄 পুরো রিপোর্ট / PDF", "📄 Full report / PDF");
  b.onclick = $("reportBtn").onclick;
  return b;
}

$("reportBtn").onclick = () => {
  const url = `/report/${encodeURIComponent(state.caseId)}`;
  if (!window.open(url, "_blank")) toast(L("Pop-up বন্ধ: ব্রাউজারে pop-up চালু করুন।", "Pop-ups are blocked: allow them in the browser."));
};

// ---------- Leaving an open case: it stays open, with what was not sent yet, until it is continued from 🕘 ----------
const LEFT_KEY = "madai_left";  // {case id: {draft, card}}
function leftCases() {
  try { return JSON.parse(localStorage.getItem(LEFT_KEY)) || {}; } catch (e) { return {}; }
}
// False (and says why) when the case cannot be left just now: a late answer would land in the next case.
function setAside() {
  if (!state.caseId) return true;
  if (!$("typing").hidden) { toast(L("MAD AI-এর উত্তর আসা পর্যন্ত অপেক্ষা করুন।", "Wait until MAD AI has answered.")); return false; }
  if (state.photos.length) { toast(L("আগে ছবি পাঠান বা সরান।", "Send or remove the photos first.")); return false; }
  stopVoice(true);
  stopSpeaking();
  const left = leftCases(), draft = $("textInput").value, card = localStorage.getItem(CARD_KEY);
  delete left[state.caseId];
  if (draft.trim() || card) left[state.caseId] = { draft, card };
  localStorage.setItem(LEFT_KEY, JSON.stringify(left));
  $("textInput").value = "";
  localStorage.removeItem(CARD_KEY);
  return true;
}
// Before the case is drawn again: its unsent text and answers are back.
function takeBack(caseId) {
  const left = leftCases(), mine = left[caseId];
  if (!mine) return;
  $("textInput").value ||= mine.draft || "";
  if (mine.card) localStorage.setItem(CARD_KEY, mine.card);
  delete left[caseId];
  localStorage.setItem(LEFT_KEY, JSON.stringify(left));
}
// Home: from any screen, also the name at the top left. Not before the login or a forced new password.
$("homeBtn").onclick = $("chatBack").onclick = () => {
  if ($("menuBtn").hidden) return;
  if (!state.caseId) { stopVoice(); return show("viewStart"); }
  const open = $("viewEnd").hidden && $("viewRate").hidden;  // not finished yet
  if (!setAside()) return;
  leaveCase();
  if (open) toast(L("কেসটি সংরক্ষিত আছে। যেকোনো সময় 🕘 থেকে আবার চালিয়ে যেতে পারবেন।", "The case is kept. Continue it any time from 🕘."));
};

function leaveCase() {
  loadProjects();
  localStorage.removeItem("madai_case");
  $("feedbackForm").reset();
  state.caseId = null;
  state.caseModule = null; fillEmergency();  // the red button follows the start screen's module again
  show("viewStart");
}
$("newCaseBtn").onclick = leaveCase;

// ---------- After "Problem Solved": the case is saved already; stars and the real cause, then History ----------
let stars = 0;
const rateCause = voiceField(L("যেমন: contact নোংরা ছিল", "For example: dirty contact"));
$("rateCause").replaceWith(rateCause.wrap);
function setStars(n) {
  stars = n;
  for (const b of $("stars").children) {
    b.classList.toggle("on", +b.dataset.n <= n);
    b.setAttribute("aria-pressed", +b.dataset.n === n);
  }
}
for (let n = 1; n <= 5; n++) {
  const b = document.createElement("button");
  b.type = "button"; b.dataset.n = n; b.textContent = "★";
  b.ariaLabel = L(`৫-এর মধ্যে ${localDigits(n)}`, `${n} of 5`);
  b.onclick = () => setStars(n);
  $("stars").append(b);
}
function openRating() {
  localStorage.removeItem("madai_case");
  setStars(0); rateCause.box.value = "";
  show("viewRate");
}
$("rateDone").onclick = async () => {
  stopVoice();
  const cause = rateCause.box.value.trim(), module = state.caseModule;
  $("rateDone").disabled = true;
  try {
    if (stars || cause) {
      await postJson(`/api/cases/${state.caseId}/feedback`, { fixed: "yes", verified: "yes", rating: stars, real_cause: cause });
    }
    leaveCase();
    openHistory("", module);
  } catch (e) { toast(e.message); }
  finally { $("rateDone").disabled = false; }
};

// ---------- Email to the manufacturer (client's stage 11) ----------
// The AI drafts it from the case record; the technician checks, edits and sends it from their own
// email app (or shares it, for example on WhatsApp). The app never sends anything by itself.
function emailButton() {
  const b = document.createElement("button");
  b.type = "button"; b.className = "secondary"; b.textContent = L("📧 Manufacturer-কে ইমেইল", "📧 Email the manufacturer");
  b.onclick = openEmail;
  return b;
}

// The draft takes 10-20 seconds: the box opens at once with a "writing" note and moving dots,
// and its buttons stay off until the draft is there.
async function openEmail(ev) {
  const btn = ev && ev.currentTarget;
  const label = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = L("⏳ ইমেইল তৈরি হচ্ছে…", "⏳ Writing the email…"); }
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
    if (!ok) { $("emailBody").select(); toast(L("লেখাটি select করা হয়েছে: Ctrl+C চাপুন", "The text is selected: press Ctrl+C")); return; }
  }
  $("emailCopy").textContent = L("✓ কপি হয়েছে", "✓ Copied");
  setTimeout(() => { $("emailCopy").textContent = L("📋 কপি করুন", "📋 Copy"); }, 2500);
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
const RESULT = { yes: L("✅ সমাধান হয়েছে", "✅ solved"), partly: L("◐ আংশিক", "◐ partly"), no: L("❌ সমাধান হয়নি", "❌ not solved") };
const OPEN = L("🟢 চলছে", "🟢 open"), FINISHED = L("শেষ", "finished");

async function openHistory(project = "", module = "") {
  const current = [...document.querySelectorAll(".view")].find((v) => !v.hidden);
  if (current && !["viewHistory", "viewPast"].includes(current.id)) {
    hist.from = current.id;
    // Only one type's cases: the open case's type in a case, else the type chosen on the start screen.
    hist.module = current.id === "viewChat" ? state.caseModule : state.module;
  }
  if (module) hist.module = module;
  const m = (state.modules || {})[hist.module];
  $("histType").textContent = m ? ` · ${m.icon || ""} ${m.name}` : "";
  $("histFilter").value = project;
  show("viewHistory");
  await loadHistory();
}

async function loadHistory() {
  const box = $("histList");
  box.innerHTML = `<p class="muted">${L("লোড হচ্ছে…", "Loading…")}</p>`;
  try {
    const cases = await api(`/api/history?project=${encodeURIComponent($("histFilter").value.trim())}`
                            + `&module=${encodeURIComponent(hist.module || "")}`);
    box.innerHTML = cases.length ? "" : `<p class="muted">${L("কোনো কেস পাওয়া যায়নি।", "No cases found.")}</p>`;
    for (const c of cases) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "histitem";
      const status = c.status === "open" ? OPEN : (RESULT[c.fixed] || FINISHED);
      b.innerHTML = `<div class="top"><b>${esc(c.site || "-")}${state.user && state.user.role === "admin" && c.technician ? " · 👤 " + esc(c.technician) : ""}</b><span>${esc(c.created_at.slice(0, 16).replace("T", " "))}</span></div>
        <div class="meta">${c.unit_id ? "⚡ " + esc(c.unit_id) : esc(c.equipment_name)}${c.fault_code ? " · " + esc(c.fault_code) : ""} · ${status} · ${c.message_count} ${L("বার্তা", "messages")}</div>
        <div class="first">${esc((c.first_message || L("(কোনো বার্তা নেই)", "(no messages)")).slice(0, 120))}</div>`;
      b.onclick = () => openPast(c.id);
      box.appendChild(b);
    }
  } catch (e) { box.innerHTML = `<p class="muted">${esc(e.message)}</p>`; }
}

async function openPast(caseId) {
  hist.caseId = caseId;
  const { case: c, messages } = await api(`/api/cases/${caseId}`);
  $("pastBar").textContent = `🔧 ${c.unit_id || c.equipment_name} · ${c.site || "-"} · ${c.created_at.slice(0, 10)} · `
    + (c.status === "open" ? OPEN : FINISHED);
  const box = $("pastMessages");
  box.innerHTML = "";
  if (c.situation.length) box.append(situationBox(c.situation));
  for (const m of messages) {
    if (m.mode) { box.append(modeLine(m.text)); continue; }
    const div = document.createElement("div");
    div.className = `msg ${m.role}`;
    if (m.role === "assistant") {
      div.innerHTML = renderMarkdown(m.asks ? m.say : m.text);
      if (m.asks) {
        if (m.likely?.length) div.append(likelyCauses(m.likely));
        div.classList.add("hascard");
        div.append(drawCard(m, false));
      }
    } else {
      if (m.answers) fillCard(box, m.answers, m.result);
      if (m.card) continue;
      div.textContent = m.text;
      if (m.photo_count) div.appendChild(messagePhotos(m.photo_count, null, m.id, caseId));
    }
    box.appendChild(div);
  }
  if (!messages.length) box.innerHTML = `<p class="muted">${L("এই কেসে কোনো বার্তা নেই।", "This case has no messages.")}</p>`;
  $("pastSummary").hidden = !c.summary;
  if (c.summary) $("pastSummary").innerHTML = `<h3>${L("কেস সারাংশ", "Case summary")}</h3>` + renderMarkdown(c.summary);
  $("pastContinue").textContent = c.status === "open" ? L("এই কেস চালিয়ে যান", "Continue this case")
    : L("এই কেস আবার চালু করুন", "Reopen and continue this case");
  show("viewPast");
}

$("historyBtn").onclick = () => openHistory();
$("projectHistory").onclick = () => openHistory($("siteInput").value.trim());
$("histFilter").oninput = () => { clearTimeout(loadHistory.t); loadHistory.t = setTimeout(loadHistory, 300); };
$("histBack").onclick = () => show(hist.from || "viewStart");
$("pastBack").onclick = () => show("viewHistory");
$("pastContinue").onclick = async () => {
  if (!setAside()) return;  // another case can still be open behind the history
  try {
    await api(`/api/cases/${hist.caseId}/reopen`, { method: "POST" });  // nothing to do if open
    localStorage.setItem("madai_case", hist.caseId);
    await resumeCase(hist.caseId);
  } catch (e) { toast(e.message); }
};

// ---------- Emergency ----------
$("sosBtn").onclick = () => { fillEmergency(); $("sosDialog").showModal(); };
$("sosClose").onclick = () => $("sosDialog").close();

// ---------- Login, account and the ⋮ menu (server side: app/accounts.py) ----------
const postJson = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" },
                                             body: JSON.stringify(body) });
const START_VIEWS = ["viewLogin", "viewRegister", "viewForgot", "viewReset", "viewPassword", "viewProfile"];

// Every password box gets a show / hide button.
for (const input of document.querySelectorAll('input[type="password"]')) {
  const wrap = document.createElement("div");
  wrap.className = "pwfield";
  input.replaceWith(wrap);
  const eye = document.createElement("button");
  eye.type = "button"; eye.textContent = "👁"; eye.title = eye.ariaLabel = L("পাসওয়ার্ড দেখুন", "Show the password");
  eye.onclick = () => { input.type = input.type === "password" ? "text" : "password"; eye.classList.toggle("on"); };
  wrap.append(input, eye);
}

function showLogin(note = "") {
  for (const d of document.querySelectorAll("dialog[open]")) if (d.id !== "sosDialog") d.close();
  $("menuBtn").hidden = $("historyBtn").hidden = true;
  $("menu").hidden = true;
  $("loginNote").hidden = !note;
  $("loginNote").textContent = note;
  $("loginPw").value = "";
  show("viewLogin");
}

function loggedIn(user) {
  state.user = user;
  $("menuBtn").hidden = $("historyBtn").hidden = user.must_change;  // first choose a password
  $("menuName").textContent = user.name;
  $("menuAdmin").hidden = $("menuNews").hidden = user.role !== "admin";
  showWaiting(user.waiting);
}

// Admins: a red number on ⋮ when people wait for approval or for a new password.
function showWaiting(n) {
  for (const el of document.querySelectorAll(".count")) { el.hidden = !n; el.textContent = n || ""; }
}
async function checkWaiting() {
  if (document.hidden || !state.user || state.user.role !== "admin") return;
  try { showWaiting((await api("/api/me")).waiting); } catch (e) { /* no connection: try again later */ }
}
document.addEventListener("visibilitychange", checkWaiting);  // back in the app
setInterval(checkWaiting, 60000);

// Runs a form's request with its button switched off, so a double tap does not send it twice.
// What went wrong stays in red above the button until the person types again.
function onForm(id, work) {
  const form = $(id), btn = form.querySelector('button[type="submit"]');
  const error = document.createElement("p");
  error.className = "formerror"; error.hidden = true; error.setAttribute("role", "alert");
  btn.before(error);
  const clear = () => { error.hidden = true; form.classList.remove("wrong"); };
  form.addEventListener("input", clear);
  form.onsubmit = async (ev) => {
    ev.preventDefault();
    clear();
    btn.disabled = true;
    try { await work(); } catch (e) {
      error.textContent = e.message;
      error.hidden = false;
      form.classList.toggle("wrong", e.status === 400);
    } finally { btn.disabled = false; }
  };
}

onForm("loginForm", async () => {
  await postJson("/api/login", { login: $("loginName").value, password: $("loginPw").value });
  $("loginPw").value = "";
  localStorage.removeItem("madai_news");  // an admin sees "What's new" after every login
  await boot();
});

const same = (a, b) => {
  if ($(a).value !== $(b).value) throw new Error(L("দুটি পাসওয়ার্ড মিলছে না।", "The two passwords are different."));
};

onForm("registerForm", async () => {
  same("regPw", "regPw2");
  const r = await postJson("/api/register", { name: $("regName").value, email: $("regEmail").value, username: $("regUser").value, phone: $("regPhone").value,
    password: $("regPw").value, country: $("regCountry").value, language: state.lang });
  $("loginName").value = $("regEmail").value;
  $("registerForm").reset();
  showLogin(NOTES[r.next === "verify" ? "verify" : "waiting"]);
});

onForm("forgotForm", async () => {
  await postJson("/api/forgot", { email: $("forgotEmail").value });
  showLogin(state.mail
    ? L("✓ এই ইমেইলের অ্যাকাউন্ট থাকলে একটি লিংক পাঠানো হয়েছে। ইনবক্স (ও Spam) দেখুন।", "✓ If there is an account with this email, we sent a link. Look in your inbox (and spam folder).")
    : L("✓ অ্যাডমিনকে জানানো হয়েছে। তিনি আপনাকে অস্থায়ী পাসওয়ার্ড দেবেন।", "✓ If there is an account with this email, the admin sees your request and gives you a temporary password."));
});

onForm("resetForm", async () => {
  same("resetPw", "resetPw2");
  const r = await postJson("/api/reset", { token: state.resetToken, new: $("resetPw").value });
  $("resetForm").reset();
  showLogin(r.status === "active" ? L("✓ নতুন পাসওয়ার্ড সংরক্ষিত হয়েছে। এখন লগইন করুন।", "✓ Your new password is saved. Log in now.")
    : NOTES[r.status === "suspended" ? "off" : "waiting"]);
});

onForm("passwordForm", async () => {
  same("pwNew", "pwNew2");
  loggedIn(await postJson("/api/password", { old: $("pwOld").value, new: $("pwNew").value, email: $("pwEmail").value }));
  const forced = !$("pwForced").hidden;
  $("passwordForm").reset();
  toast(L("✓ পাসওয়ার্ড বদলানো হয়েছে।", "✓ The password is changed."));
  if (forced) await boot(); else goBack();
});

function showPassword(forced = false) {
  $("pwForced").hidden = !forced;
  const askOld = !forced && state.user.has_password;  // somebody from Google etc. has none yet
  $("pwOldBox").hidden = !askOld;
  $("pwOld").required = askOld;
  const askEmail = !!(state.user && state.user.needs_email);
  $("pwEmailBox").hidden = !askEmail;
  $("pwEmail").required = askEmail;
  $("pwBack").hidden = forced;
  $("passwordForm").reset();
  openFromMenu("viewPassword");
}

// Screens opened from the menu return to the screen that was open before.
let menuFrom = "viewStart";
function openFromMenu(view) {
  const current = [...document.querySelectorAll(".view")].find((v) => !v.hidden);
  if (current && !START_VIEWS.includes(current.id)) menuFrom = current.id;
  show(view);
}
const goBack = () => show(menuFrom);

$("toRegister").onclick = () => { $("regCountry").value ||= state.country || ""; show("viewRegister"); };
$("toForgot").onclick = () => { 
  $("forgotEmail").value = $("loginName").value;
  $("forgotText").textContent = state.mail
    ? L("আপনার ইমেইল বা ইউজারনেম লিখুন। নতুন পাসওয়ার্ড দেওয়ার একটি লিংক ইমেইলে পাঠানো হবে।", "Enter your email or username. We email you a link to choose a new password.")
    : L("আপনার ইমেইল বা ইউজারনেম লিখুন। অ্যাডমিন আপনাকে একটি অস্থায়ী পাসওয়ার্ড দেবেন।", "Enter your email or username. The admin gives you a temporary password.");
  show("viewForgot");
 };
for (const b of document.querySelectorAll(".toLogin")) b.onclick = () => showLogin();
$("pwBack").onclick = $("profileBack").onclick = goBack;

$("menuBtn").onclick = (ev) => {
  ev.stopPropagation();
  $("menu").hidden = !$("menu").hidden;
};
document.addEventListener("click", () => { $("menu").hidden = true; });  // a tap anywhere closes it
$("menuHistory").onclick = () => openHistory();
$("menuServer").hidden = !window.MadAiApp;
$("menuServer").onclick = () => window.MadAiApp.changeServer();
$("menuPassword").onclick = () => showPassword();
// "What's new" for admins: after a login, once after an update for who is still logged in, and from the menu.
async function showNews(asked) {
  if (state.user.role !== "admin") return;
  let news;
  try { news = await api("/api/whats-new"); } catch (e) { if (asked) toast(e.message); return; }
  if (!asked && (!news.changes.length || localStorage.getItem("madai_news") === news.version)) return;
  const line = (c) => `<span>${c.icon}</span><div><b>${esc(c.title)}</b><p>${esc(c.text)}</p></div>`;
  $("newsVersion").textContent = L(`ভার্সন ${news.version}`, `Version ${news.version}`);
  $("newsNotice").innerHTML = line(news.notice);
  $("newsList").innerHTML = news.changes.map((c) => `<li>${line(c)}</li>`).join("");
  const seen = () => localStorage.setItem("madai_news", news.version);
  $("newsDialog").onclose = seen;  // also with the back button
  $("newsOk").onclick = () => { seen(); $("newsDialog").close(); };
  if (!$("newsDialog").open) $("newsDialog").showModal();
  $("newsDialog").scrollTop = 0;
}
$("menuNews").onclick = () => showNews(true);
$("menuAdmin").onclick = () => { window.location.href = "/admin"; };
$("menuProfile").onclick = () => {
  const u = state.user;
  $("profName").value = u.name; $("profUser").value = u.username; $("profPhone").value = u.phone;
  $("profileInfo").innerHTML = [[L("ইমেইল", "Email"), u.login], [L("ধরন", "Role"), u.role === "admin" ? L("অ্যাডমিন", "Admin") : L("ইউজার", "User")],
    [L("দেশ", "Country"), u.country || "-"], [L("শুরু", "Since"), u.created_at.slice(0, 10)]]
    .map(([k, v]) => `<p><span class="muted">${k}</span><br><b>${esc(v)}</b></p>`).join("");
  openFromMenu("viewProfile");
};
onForm("profileForm", async () => {
  loggedIn(await postJson("/api/me", { name: $("profName").value, username: $("profUser").value, phone: $("profPhone").value }));
  toast(L("✓ সংরক্ষিত হয়েছে।", "✓ Saved."));
  goBack();
});
$("menuLogout").onclick = async () => {
  try {
    await api("/api/logout", { method: "POST" });
  } catch (e) { toast(e.message); return; }  // no connection: still logged in, so say so
  localStorage.removeItem("madai_case");  // the next person on this phone starts fresh
  localStorage.removeItem(LEFT_KEY);
  window.location.reload();
};

// ---------- Manual page viewer: tap a reference number to check the step in the manual ----------
// Shows a picture of the real page (Bangla app: the translation first, the original one tap away)
// with yellow boxes over the lines that best match the step. The match is a simple word
// comparison done by our server, so it costs nothing; the whole page is shown to verify.
const viewer = { doc: "", page: 1, lang: state.lang, text: "", n: "" };
const pictures = {};  // page pictures already downloaded

async function pagePicture(doc, lang, page) {
  const key = `${doc}|${lang}|${page}`;
  if (!pictures[key]) {
    const q = new URLSearchParams({ doc, lang, page });
    const res = await fetch(`/api/manual/${state.equipmentId}/page?${q}`);
    if (!res.ok) throw new Error(L("পৃষ্ঠার ছবি পাওয়া যায়নি", "There is no picture of this page"));
    pictures[key] = URL.createObjectURL(await res.blob());
  }
  return pictures[key];
}

async function showPage() {
  const v = viewer;
  $("pvTitle").textContent = `${v.lang === "bn" ? "বাংলা ম্যানুয়াল" : L("ইংরেজি ম্যানুয়াল", "Manual")} · ${L("পৃষ্ঠা", "page")} ${v.page}`;
  $("pvRef").textContent = v.n ? `${L("রেফারেন্স", "Reference")} ${v.n}` : "";
  $("pvBn").classList.toggle("on", v.lang === "bn");
  $("pvEn").classList.toggle("on", v.lang === "en");
  const box = $("pvPage");
  box.innerHTML = `<p class="muted">${L("লোড হচ্ছে…", "Loading…")}</p>`;
  try {
    const [src, hl] = await Promise.all([
      pagePicture(v.doc, v.lang, v.page),
      api(`/api/manual/${state.equipmentId}/highlight`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ doc: v.doc, lang: v.lang, page: v.page, text: v.text }),
      }),
    ]);
    $("pvBn").hidden = $("pvEn").hidden = !hl.has_bangla || state.lang === "en";
    box.innerHTML = `<img src="${src}" alt="Manual page ${v.page}">` + hl.boxes.map(([x0, y0, x1, y1]) =>
      `<span class="hl" style="left:${x0 * 100 - 0.6}%;top:${y0 * 100 - 0.3}%;width:${(x1 - x0) * 100 + 1.2}%;height:${(y1 - y0) * 100 + 0.6}%"></span>`).join("");
    $("pvNote").textContent = hl.boxes.length
      ? L("হলুদ অংশ: ধাপের সাথে সবচেয়ে মিল থাকা লাইন। পুরো পৃষ্ঠা পড়ে যাচাই করুন।", "Yellow: the lines that fit the step best. Read the whole page to check it.")
      : L("এই পৃষ্ঠা থেকে তথ্য নেওয়া হয়েছে। পুরো পৃষ্ঠা পড়ে যাচাই করুন।", "The information comes from this page. Read the whole page to check it.");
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
  Object.assign(viewer, { doc: ref.document, page: parseInt(ref.pages, 10), lang: state.lang, text: stepText, n });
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

// ---------- Read the answer aloud with the phone's own voice (free) ----------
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
  const want = /[\u0980-\u09ff]/.test(clean) ? "bn" : "en";  // an older message can be in the other language
  const voice = synth.getVoices().find((v) => v.lang.toLowerCase().replace("_", "-").startsWith(want));
  if (!voice && want === "bn") toast(L("বাংলা ভয়েস না থাকলে: Settings → Text-to-speech → Google → Bangla ইনস্টল করুন।", "No Bangla voice on this phone: Settings → Text-to-speech → Google → install Bangla."));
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
  let r = await api(`/api/cases/${caseId}`);
  if (r.case.status !== "open") return false;
  takeBack(caseId);
  // The app's language was changed: the user's own case follows (an admin looking into somebody
  // else's case does not change it).
  if (r.case.language !== state.lang && r.case.user_id === state.user.id) {
    if (r.waiting) busy(L("প্রশ্নটি বাংলায় অনুবাদ হচ্ছে…", "Translating the question…"));
    try {
      await postJson(`/api/cases/${caseId}/language`, { language: state.lang });
      r = await api(`/api/cases/${caseId}`);
    } finally { notBusy(); }
  }
  const { case: c, messages, waiting, retry } = r;
  openCase(c.id, c.equipment_name, c.site, c.equipment_id, c.module, c.unit_id, c.situation, c.current);
  messages.forEach((m, i) => addMessage(m.role, m.text, m.citations, m.photo_count, {
    ...m,
    waiting: waiting && i === messages.length - 1,  // only the newest question takes answers
  }));
  showMode(r.mode);
  if (retry) retryButton();
  $("textInput").value ||= sessionStorage.getItem("madai_draft") || "";  // typed before a language change
  sessionStorage.removeItem("madai_draft");
  return true;
}

// Notes on the login screen. The server sends some of them by name (/#msg=..., app/social.py).
const NOTES = {
  verify: L("✓ আপনার ইমেইলে একটি লিংক পাঠানো হয়েছে। ইনবক্স (ও Spam) দেখুন এবং লিংকে চেপে ইমেইল নিশ্চিত করুন।",
            "✓ We sent a link to your email. Look in your inbox (and spam folder) and open it to confirm your address."),
  waiting: L("✓ অ্যাকাউন্ট তৈরি হয়েছে। অ্যাডমিন অনুমোদন করলে লগইন করতে পারবেন।", "✓ Your account is made. You can log in once the admin approves it."),
  off: L("এই অ্যাকাউন্ট বন্ধ আছে। অ্যাডমিনের সাথে কথা বলুন।", "This account is switched off. Talk to your admin."),
  exists: L("এই ইমেইলে আগেই অ্যাকাউন্ট আছে। ইমেইল ও পাসওয়ার্ড দিয়ে লগইন করুন।", "There is already an account with this email. Log in with your email and password."),
  later: L("এখন নতুন অ্যাকাউন্ট খোলা যাচ্ছে না। পরে চেষ্টা করুন।", "New accounts cannot be created right now. Try again later."),
  "no-email": L("ওই অ্যাকাউন্টে কোনো ইমেইল নেই। ইমেইল দিয়ে নতুন অ্যাকাউন্ট খুলুন।", "That account has no email address. Create an account with your email instead."),
  "social-failed": L("লগইন হয়নি। আবার চেষ্টা করুন, অথবা ইমেইল দিয়ে লগইন করুন।", "The login did not work. Try again, or log in with your email."),
};

// Links from emails and from the Google / Microsoft / Facebook login: /#verify=..., /#reset=..., /#msg=...
// Returns the note for the login screen, or null when a page of its own is shown.
async function openedByLink() {
  const link = new URLSearchParams(window.location.hash.slice(1));
  if (link.get("lang") && !localStorage.getItem("madai_lang") && link.get("lang") !== state.lang) {
    localStorage.setItem("madai_lang", link.get("lang"));  // a new phone: the language of the email
    window.location.reload();
    return null;
  }
  if ((link.get("verify") || link.get("reset")) && !link.get("here") && !window.MadAiApp && /Android/.test(navigator.userAgent)) {
    // Android normally opens these links in the app by itself. If it did not: ask, before the link is used.
    const here = `${window.location.origin}/${window.location.hash}&here=1`;
    $("inApp").href = `intent://open?link=${encodeURIComponent(window.location.origin + "/" + window.location.hash)}#Intent;scheme=madai;`
      + `package=com.madai.diagnostics;S.browser_fallback_url=${encodeURIComponent(here)};end`;
    $("inBrowser").onclick = () => { window.location.href = here; };  // reloads: hashchange below
    show("viewInApp");
    return null;
  }
  history.replaceState(null, "", "/");  // a reload must not use the link twice
  if (link.get("reset")) {
    state.resetToken = link.get("reset");
    show("viewReset");
    return null;
  }
  if (link.get("verify")) {
    try {
      const { status } = await postJson("/api/verify", { token: link.get("verify") });
      return L("✓ ইমেইল নিশ্চিত হয়েছে। ", "✓ Your email is confirmed. ") + (status === "active" ? "" :
        L("অ্যাডমিন অনুমোদন করলে লগইন করতে পারবেন।", "You can log in once the admin approves your account."));
    } catch (e) { return e.message; }
  }
  return NOTES[link.get("msg")] || "";
}
window.addEventListener("hashchange", () => { if (window.location.hash.length > 1) window.location.reload(); });

// The companies' own logos, in their own colours.
const LOGOS = {
  google: '<path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.27-4.74 3.27-8.1Z"/>'
    + '<path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84A11 11 0 0 0 12 23Z"/>'
    + '<path fill="#FBBC05" d="M5.84 14.1a6.6 6.6 0 0 1 0-4.2V7.06H2.18a11 11 0 0 0 0 9.88l3.66-2.84Z"/>'
    + '<path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15A11 11 0 0 0 2.18 7.06l3.66 2.84C6.71 7.31 9.14 5.38 12 5.38Z"/>',
  microsoft: '<path fill="#F25022" d="M2 2h9.5v9.5H2z"/><path fill="#7FBA00" d="M12.5 2H22v9.5h-9.5z"/>'
    + '<path fill="#00A4EF" d="M2 12.5h9.5V22H2z"/><path fill="#FFB900" d="M12.5 12.5H22V22h-9.5z"/>',
  meta: '<circle cx="12" cy="12" r="11" fill="#1877F2"/><path fill="#fff" d="M13.7 23v-8h2.6l.5-3.2h-3.1V9.7c0-.9.4-1.7 1.8-1.7h1.4V5.3s-1.3-.2-2.5-.2c-2.6 0-4.2 1.5-4.2 4.3v2.4H7.3V15h2.9v8Z"/>',
};

function socialButtons(providers) {
  if (window.MadAiApp) providers = [];  // later: Google refuses logins inside an app, they need the phone's browser
  for (const box of document.querySelectorAll(".social")) {
    box.hidden = !providers.length;
    box.innerHTML = `<p class="or"><span>${L("অথবা এগুলো দিয়ে চালিয়ে যান", "or continue with")}</span></p><div class="logos">`
      + providers.map((p) => `<a class="socialbtn" href="/auth/${esc(p.id)}" title="${esc(p.name)}" aria-label="${
        esc(L(`${p.name} দিয়ে চালিয়ে যান`, `Continue with ${p.name}`))}"><svg viewBox="0 0 24 24" aria-hidden="true">${LOGOS[p.id]}</svg></a>`).join("") + "</div>";
  }
}

async function boot() {
  try {
    const cfg = await api("/api/config");
    for (const p of document.querySelectorAll(".version")) p.textContent = cfg.version ? L(`ভার্সন ${cfg.version}`, `Version ${cfg.version}`) : "";
    $("mockNote").hidden = !cfg.mock;
    $("practiceNote").hidden = !cfg.practice;
    state.practice = cfg.practice;
    // The server's emergency number (the page itself says 999, Bangladesh, so the red button
    // still works if this request fails).
    state.emergencyNumber = cfg.emergency_number;
    fillEmergency();
    state.country = cfg.country;
    state.mail = cfg.mail;
    socialButtons(cfg.providers);
    localStorage.removeItem("madai_code");  // the old shared access code
    const note = await openedByLink();
    if (note === null) return;
    let user;
    try {
      user = await api("/api/me");  // not logged in: api() shows the login screen
    } catch (e) { if (note && !state.user) showLogin(note); throw e; }
    if (!localStorage.getItem("madai_lang")) {  // a new phone: the account's language
      localStorage.setItem("madai_lang", user.language);
      if (user.language !== state.lang) return window.location.reload();
    }
    loggedIn(user);
    if (note) toast(note);
    if (user.must_change) return showPassword(true);
    showNews();
    await loadModules();
    loadProjects();
    const open = localStorage.getItem("madai_case");
    if (open && (await resumeCase(open).catch(() => false))) return;
    show("viewStart");
  } catch (e) { if (state.user || $("viewLogin").hidden) toast(e.message); }
}
boot();
