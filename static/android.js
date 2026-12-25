// Only inside the Android app (android/): gives app.js the browser features Android's web window
// does not have (speech to text, read aloud, sharing, printing, a second window), done by the
// phone itself. In a normal browser this file does nothing. The Java side: AppBridge.java.
(() => {
  const app = window.MadAiApp;
  if (!app) return;

  // ---------- Speech to text: looks like the browser's SpeechRecognition ----------
  let current = null;
  window.SpeechRecognition = class {
    start() { current = this; app.listen(this.lang); }
    stop() { app.stopListening(); }  // words still on their way arrive as a last result
    abort() { if (current === this) current = null; app.cancelListening(); }
  };
  window.madaiVoice = (kind, value) => {  // called by the app
    const rec = current;
    if (!rec) return;
    if (kind === "start") rec.onstart?.();
    if (kind === "words") rec.onresult?.({ results: [[{ transcript: value }]] });
    if (kind === "error") rec.onerror?.({ error: value });
    if (kind === "end") { current = null; rec.onend?.(); }
  };

  // Android asks for the microphone once; the answer comes back here.
  let micAnswer = null;
  window.madaiAskMic = () => new Promise((resolve) => { micAnswer = resolve; app.askMicrophone(); });
  window.madaiMic = (ok) => { micAnswer?.(ok); micAnswer = null; };

  // ---------- Read aloud: looks like the browser's speechSynthesis ----------
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  Object.defineProperty(window, "speechSynthesis", { configurable: true, value: {
    getVoices: () => app.voices().split(",").filter(Boolean).map((lang) => ({ lang })),
    speak: (u) => app.speak(u.text, u.lang),
    cancel: () => app.stopSpeaking(),
    get speaking() { return app.speaking(); },
    pending: false,
  } });

  // ---------- Second window (the case report) and sharing ----------
  window.open = (url) => { app.openPage(new URL(url, window.location.href).href); return window; };
  navigator.share = async ({ title, text }) => app.share(title || "", text || "");

  // ---------- The phone's back button: true = something was closed ----------
  window.madaiBack = () => {
    const open = [...document.querySelectorAll("dialog[open]")].pop();
    if (open) { if (open.id !== "busyDialog") open.close(); return true; }
    if (!document.getElementById("menu").hidden) { document.getElementById("menu").hidden = true; return true; }
    const view = [...document.querySelectorAll(".view")].find((v) => !v.hidden);
    const back = view && view.querySelector("#histBack, #sitBack, #chatBack, #pastBack, #pwBack, #profileBack, .toLogin, #rateDone");
    if (back && !back.hidden) { back.click(); return true; }
    return false;
  };
})();
