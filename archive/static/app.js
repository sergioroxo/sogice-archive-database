// The researcher interface: keyboard-first answering, saving without a reload. No framework.
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];

  // ------------------------------------------------------------ messages
  let toastTimer;
  function toast(message, bad = false) {
    const t = $("#toast");
    if (!t) return;
    t.textContent = message;
    t.classList.toggle("bad", bad);
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("show"), bad ? 6000 : 1800);
  }

  // A question in the page's own dialog; with a reason field when one is asked for. Resolves to the reason
  // ("" when none is asked), or null when cancelled.
  function ask(text, { reason = null, ok = "OK" } = {}) {
    const dialog = $("#ask");
    const input = $("input[name=reason]", dialog);
    $(".ask-text", dialog).textContent = text;
    input.classList.toggle("hidden", reason === null);
    input.value = reason || "";
    $("button[value=ok]", dialog).textContent = ok;
    dialog.returnValue = "";
    dialog.showModal();
    if (reason === null) $("button[value=ok]", dialog).focus(); else { input.focus(); input.select(); }
    return new Promise((resolve) => {
      dialog.addEventListener("close", () => {
        if (dialog.returnValue !== "ok") { resolve(null); return; }
        resolve(reason === null ? "" : (input.value.trim() || reason));
      }, { once: true });
    });
  }

  async function post(url, body) {
    const response = await fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    let data = {};
    try { data = await response.json(); } catch (_) { /* not JSON */ }
    if (!response.ok) throw new Error(data.error || `The server answered ${response.status}`);
    return data;
  }

  // ------------------------------------------------------------ items (weekly sample, packets)
  const items = () => $$("article.item");
  let current = null;

  function markRail() {
    $$(".item-grid a").forEach((a) => {
      const art = document.getElementById("item-" + a.dataset.n);
      a.classList.toggle("current", !!current && current === art);
      a.classList.toggle("done", !!art && art.classList.contains("answered"));
    });
  }

  function setCurrent(el, scroll = true) {
    if (!el) return;
    if (current && current !== el) current.classList.remove("current");
    current = el;
    el.classList.add("current");
    if (scroll) el.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    if (el.id && items().length > 1) history.replaceState(null, "", "#" + el.id);
    markRail();
  }

  function move(step) {
    const list = items();
    if (!list.length) return;
    const i = list.indexOf(current);
    setCurrent(list[i < 0 ? 0 : Math.max(0, Math.min(list.length - 1, i + step))]);
  }

  function nextOpen(from) {
    const list = items();
    const i = list.indexOf(from);
    return list.slice(i + 1).find((x) => x.classList.contains("open")) || list.find((x) => x.classList.contains("open"));
  }

  function updateProgress() {
    const list = items();
    const done = list.filter((x) => x.classList.contains("answered")).length;
    const bar = $("#progress");
    if (bar) {
      bar.value = done;
      bar.max = list.length;
      $("#progress-text").textContent = `${done} of ${list.length}`;
    }
    markRail();
  }

  function replace(old, html) {
    const t = document.createElement("template");
    t.innerHTML = html.trim();
    const fresh = t.content.firstElementChild;
    old.replaceWith(fresh);
    if (current === old) { current = fresh; fresh.classList.add("current"); }
    return fresh;
  }

  function visibleForm(art) {
    const form = art && $("form.answer", art);
    return form && !form.classList.contains("hidden") ? form : null;
  }

  function collect(form) {
    const fields = {};
    $$(".fields [name]", form).forEach((f) => {
      if (f.value !== (f.dataset.original ?? "")) fields[f.name] = f.value;
    });
    return {
      ...form.dataset,
      verdict: ($("input[type=radio]:checked", form) || {}).value,
      note: ($("textarea[name=note]", form) || {}).value || "",
      fields,
      except: $$("input[name=except]:checked", form).map((x) => x.value),
    };
  }

  async function save(form) {
    const art = form.closest("article.item");
    const body = collect(form);
    if (!body.verdict) { toast("Choose an answer first (1–4).", true); return; }
    form.classList.add("busy");
    try {
      const data = await post("/api/answer", body);
      const fresh = replace(art, data.html);
      updateProgress();
      toast("Saved — recorded as your decision.");
      const next = fresh.dataset.n ? nextOpen(fresh) : null;
      if (next) setCurrent(next); else setCurrent(fresh, false);
    } catch (err) {
      toast(err.message, true);
    } finally {
      form.classList.remove("busy");
    }
  }

  function edit(art) {
    const form = $("form.answer", art);
    if (!form) return;
    form.classList.remove("hidden");
    const shown = $(".answer-shown", art);
    if (shown) shown.classList.add("hidden");
    ($("input[type=radio]:checked", form) || $("input[type=radio]", form))?.focus();
  }

  // ------------------------------------------------------------ clicks
  document.addEventListener("submit", (event) => {
    const form = event.target.closest("form.answer");
    if (form) { event.preventDefault(); save(form); }
    const page = event.target.closest("form.page-confirm");
    if (page) { event.preventDefault(); confirmPage(page); }
    const dates = event.target.closest("form.dates-settle");
    if (dates) { event.preventDefault(); settleDates(dates); }
  });

  // ------------------------------------------------------------ dates and authors (rule printed/v1)
  function datesBody(form) {
    const answered = $$("input[name=answer]:checked", form).map((x) => x.value);
    const group = (g) => $('fieldset[data-group="' + g + '"]', form);
    const body = { source: form.dataset.source, reason: form.elements.reason.value.trim() };
    if (answered.includes("date")) {
      const f = group("date");
      body.date = {
        value: $("input[name=date]", f).value.trim(),
        certainty: $("select[name=certainty]", f).value,
        none: $("input[name=none-date]", f).checked,
        dates: $$("tr.date-row", f).filter((r) => !($("input[name=drop]", r) || {}).checked)
          .map((r) => ({ ...JSON.parse(r.dataset.extra || "{}"), kind: $("select[name=kind]", r).value,
                         value: $("input[name=value]", r).value.trim() }))
          .filter((x) => x.value),
      };
    }
    if (answered.includes("author")) {
      const f = group("author");
      body.author = { value: $("input[name=author]", f).value.trim(), none: $("input[name=none-author]", f).checked };
    }
    if (answered.includes("publisher")) body.publisher = { value: $("input[name=publisher]", group("publisher")).value.trim() };
    return body;
  }

  async function settleDates(form) {
    const body = datesBody(form);
    if (!body.date && !body.author && !body.publisher) { toast("Tick what you answer first.", true); return; }
    if (!body.reason) { toast("Write a reason first.", true); form.elements.reason.focus(); return; }
    form.classList.add("busy");
    try {
      await post("/api/dates", body);
      toast("Saved — recorded as your decision.");
      setTimeout(() => { location.href = form.dataset.next; }, 500);
    } catch (err) {
      toast(err.message, true);
    } finally {
      form.classList.remove("busy");
    }
  }

  document.addEventListener("change", (event) => {
    const t = event.target;
    if (t.matches("form.dates-settle input[name=answer]")) t.closest("fieldset").disabled = !t.checked;
    if (t.matches("form.dates-settle input[name=none-date]") && t.checked) t.form.elements.date.value = "";
    if (t.matches("form.dates-settle input[name=none-author]") && t.checked) t.form.elements.author.value = "";
  });

  // ------------------------------------------------------------ pages to settle (transcription)
  async function confirmPage(form) {
    const choice = ($("input[name=choice]:checked", form) || {}).value;
    const text = form.elements.text.value;
    const reason = form.elements.reason.value.trim();
    if (!choice) { toast("Choose the copy that is right, or type the page.", true); return; }
    if (choice === "typed" && !text.trim()) { toast("Type the page first.", true); form.elements.text.focus(); return; }
    if (!reason) { toast("Write a reason first.", true); form.elements.reason.focus(); return; }
    form.classList.add("busy");
    try {
      await post("/api/page", { version: form.dataset.version, page: Number(form.dataset.page), choice,
                                text: choice === "typed" ? text : null, reason });
      toast("Saved: the copy is stored again in your name and waits to be read again.");
      setTimeout(() => { location.href = "/transcription"; }, 900);
    } catch (err) {
      toast(err.message, true);
    } finally {
      form.classList.remove("busy");
    }
  }

  document.addEventListener("input", (event) => {
    const area = event.target.closest("form.page-confirm textarea[name=text]");
    if (area) { const typed = $("input[value=typed]", area.form); if (typed) typed.checked = true; }
  });

  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action]");
    const art = event.target.closest("article.item");
    if (!button) {
      if (art && art !== current) setCurrent(art, false);
      const link = event.target.closest(".item-grid a");
      if (link) setCurrent(document.getElementById("item-" + link.dataset.n));
      return;
    }
    const action = button.dataset.action;
    if (action === "help") { $("#help").showModal(); return; }
    if (action === "start-from") {
      const form = button.closest("form.page-confirm");
      const text = $("pre.copy-text", button.closest(".copy"));
      if (!form || !text) return;
      form.elements.text.value = text.textContent;
      $("input[value=typed]", form).checked = true;
      form.elements.text.focus();
      form.elements.text.setSelectionRange(0, 0);
      form.elements.text.scrollTop = 0;
      return;
    }
    if (action === "edit") { edit(art); return; }
    if (action === "cancel") {
      $("form.answer", art).classList.add("hidden");
      $(".answer-shown", art)?.classList.remove("hidden");
      return;
    }
    if (action === "clear") {
      const form = $("form.answer", art);
      if (!form) return;
      if (await ask("Clear this answer? The rulings it made are set back; the undo is recorded.", { ok: "Clear" }) === null) return;
      try {
        const data = await post("/api/clear", { key: form.dataset.key });
        setCurrent(replace(art, data.html), false);
        updateProgress();
        toast("Answer cleared.");
      } catch (err) { toast(err.message, true); }
      return;
    }
    if (action === "undo") {
      const reason = await ask("Undo this decision? The record gets its earlier state back. Why (recorded with the undo):",
        { reason: "Undone in the interface.", ok: "Undo" });
      if (reason === null) return;
      try {
        await post("/api/undo", { decision: button.dataset.decision, reason });
        toast("Undone.");
        setTimeout(() => location.reload(), 400);
      } catch (err) { toast(err.message, true); }
      return;
    }
    if (action === "rule") {
      const form = button.closest("form.record-actions");
      const reason = form.elements.reason.value.trim();
      if (!reason) { toast("Write a reason first.", true); form.elements.reason.focus(); return; }
      try {
        await post("/api/rule", { table: form.dataset.table, id: form.dataset.id, action: button.dataset.rule, reason });
        toast("Recorded.");
        setTimeout(() => location.reload(), 400);
      } catch (err) { toast(err.message, true); }
    }
  });

  document.addEventListener("change", (event) => {
    const radio = event.target;
    if (!radio.matches(".verdicts input")) return;
    const art = radio.closest("article.item");
    if (art && art !== current) setCurrent(art, false);
    if (radio.value === "correct") $(".fields input, .fields select", art)?.focus();
  });

  // ------------------------------------------------------------ keyboard
  let pendingG = false;
  document.addEventListener("keydown", (event) => {
    const t = event.target;
    const typing = t.matches && t.matches("input[type=text], textarea, select");
    if ($("#help")?.open || $("#ask")?.open) return;
    if (typing) {
      if (event.key === "Escape") { t.blur(); return; }
      const form = t.closest("form.answer");
      if (form && event.key === "Enter" && (event.metaKey || event.ctrlKey || t.matches("input[type=text]"))) {
        event.preventDefault();
        save(form);
      }
      return;
    }
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    if (pendingG) {
      pendingG = false;
      const to = { o: "/", w: "/week", p: "/packets", d: "/decisions", t: "/dates" }[event.key];
      if (to) { event.preventDefault(); location.href = to; }
      return;
    }
    const form = visibleForm(current);
    switch (event.key) {
      case "g": pendingG = true; setTimeout(() => { pendingG = false; }, 1200); break;
      case "?": event.preventDefault(); $("#help").showModal(); break;
      case "j": event.preventDefault(); move(1); break;
      case "k": event.preventDefault(); move(-1); break;
      case "1": case "2": case "3": case "4": {
        if (!form) return;
        const radio = $$(".verdicts input", form)[Number(event.key) - 1];
        if (!radio) return;
        event.preventDefault();
        radio.checked = true;
        radio.focus({ preventScroll: true });
        radio.dispatchEvent(new Event("change", { bubbles: true }));
        break;
      }
      case "n": if (form) { event.preventDefault(); $("textarea[name=note]", form).focus(); } break;
      case "e": if (current && current.classList.contains("answered") && !form) { event.preventDefault(); edit(current); } break;
      case "Enter": if (form && $("input[type=radio]:checked", form)) { event.preventDefault(); save(form); } break;
      default: break;
    }
  });

  window.addEventListener("hashchange", () => {
    const el = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (el && el.matches("article.item") && el !== current) setCurrent(el);
  });

  // ------------------------------------------------------------ charts (the training-data comparison)
  // The page sets no inline style (the policy forbids it); the bars get their widths here.
  document.documentElement.classList.add("js");
  $$("[data-w]").forEach((el) => { el.style.width = el.dataset.w + "%"; });
  $$("form[data-autosubmit]").forEach((form) => form.addEventListener("change", () => form.requestSubmit()));

  // ------------------------------------------------------------ start
  const fromHash = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  const start = (fromHash && fromHash.matches("article.item") && fromHash)
    || items().find((x) => x.classList.contains("open")) || items()[0];
  if (start) setCurrent(start, !!fromHash || items().indexOf(start) > 0);
  updateProgress();
})();
