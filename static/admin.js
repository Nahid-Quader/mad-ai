// Behaviour of the admin pages (app/admin_ui.py). Without this file they still work.
(() => {
  const body = document.body;

  // "Are you sure?" in our own window, then every form shows that it is working.
  const dialog = document.createElement("dialog");
  dialog.innerHTML = '<p></p><div class="buttons"><button type="button"></button><button type="button" class="go"></button></div>';
  body.append(dialog);
  const [cancel, ok] = dialog.querySelectorAll("button");
  cancel.textContent = body.dataset.cancel;
  ok.textContent = body.dataset.ok;
  cancel.onclick = () => dialog.close();
  dialog.onclick = (ev) => { if (ev.target === dialog) dialog.close(); };
  document.addEventListener("submit", (ev) => {
    const form = ev.target;
    if (form.dataset.ask && !form.dataset.sure) {
      ev.preventDefault();
      dialog.querySelector("p").textContent = form.dataset.ask;
      ok.classList.toggle("danger", !!form.querySelector(".danger"));
      ok.onclick = () => { dialog.close(); form.dataset.sure = "1"; form.requestSubmit(); };
      dialog.showModal();
      return;
    }
    const button = form.querySelector("button:not([type=button])");
    if (button && form.method === "post") {
      setTimeout(() => { button.disabled = true; if (button.dataset.wait) button.textContent = button.dataset.wait; });
    }
  });
  // Back from the next page: the browser may show this page as it was left.
  window.addEventListener("pageshow", (ev) => { if (ev.persisted) window.location.reload(); });

  // A tap beside an open "⋯" menu closes it.
  const menus = () => [...document.querySelectorAll(".more[open]")];
  document.addEventListener("click", (ev) => { for (const m of menus()) if (!m.contains(ev.target)) m.open = false; });

  // Tables: the column names for the cards on a phone.
  for (const table of document.querySelectorAll("table")) {
    const heads = [...table.querySelectorAll("thead th")].map((th) => th.textContent);
    for (const row of table.tBodies[0]?.rows || []) [...row.cells].forEach((td, i) => { td.dataset.label = heads[i] || ""; });
  }

  for (const b of document.querySelectorAll("[data-copy]")) b.onclick = async () => {
    try { await navigator.clipboard.writeText(b.dataset.copy); } catch (e) {
      const box = Object.assign(document.createElement("textarea"), { value: b.dataset.copy });
      body.append(box); box.select(); document.execCommand("copy"); box.remove();
    }
    b.classList.add("go"); b.textContent = "✓ " + b.dataset.copied;
  };
  for (const b of document.querySelectorAll("[data-share]")) {
    b.hidden = !navigator.share;
    b.onclick = () => navigator.share({ title: "MAD AI", text: b.dataset.share }).catch(() => {});
  }
  // A manual that is being read (app/manual_admin.py): its progress every 2 seconds, then the finished page.
  const live = document.querySelector("[data-live]");
  if (live) setInterval(async () => {
    if (document.hidden || dialog.open) return;
    try {
      const r = await fetch(window.location.pathname);
      const now = new DOMParser().parseFromString(await r.text(), "text/html").querySelector("[data-live]");
      if (!now) window.location.reload();
      else live.querySelector(".steps").replaceWith(now.querySelector(".steps"));
    } catch (e) { /* no connection for a moment */ }
  }, 2000);

  // The Android app can offer only one kind of file: then all files; the server checks the kind.
  if (window.MadAiApp) for (const f of document.querySelectorAll("input[type=file]")) f.removeAttribute("accept");

  for (const f of document.querySelectorAll(".file input")) f.onchange = () => {
    const text = f.closest(".file").querySelector(".chosen");
    text.textContent = f.files.length > 1 ? `${f.files.length} ${text.dataset.many}` : f.files[0]?.name || "-";
  };

  // The case report: a window of its own, in the app too (static/android.js).
  for (const a of document.querySelectorAll("a[data-window]")) a.onclick = (ev) => { ev.preventDefault(); window.open(a.href); };

  // A finished action is in the address (?done=...): a reload must not say it again.
  if (new URLSearchParams(window.location.search).has("done")) history.replaceState(null, "", window.location.pathname);

  // The phone's back button in the Android app: close what is open, else one level up.
  window.madaiBack = () => {
    if (dialog.open) dialog.close();
    else if (menus().length) for (const m of menus()) m.open = false;
    else window.location.href = body.dataset.back;
    return true;
  };
})();
