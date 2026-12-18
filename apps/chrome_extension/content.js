// BSM AI extension: runs inside the tab BSM AI controls. Reads the page and acts on it, by ref (e12).
(function () {
  if (window.__bsmAgent) return;
  const L = globalThis.BSM_LIB;
  const MAX_TEXT = 15000;
  const MAX_ELEMENTS = 300;
  const SELECTOR = [
    "a[href]", "button", "input:not([type=hidden])", "textarea", "select", "summary",
    "[role=button]", "[role=link]", "[role=tab]", "[role=menuitem]", "[role=checkbox]", "[role=radio]",
    "[role=option]", "[role=combobox]", "[role=searchbox]", "[role=switch]", "[contenteditable=true]", "[onclick]",
  ].join(",");
  const state = { refs: new Map(), next: 1 };
  window.__bsmAgent = state;

  function visible(el) {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const s = getComputedStyle(el);
    return s.visibility !== "hidden" && s.display !== "none" && s.opacity !== "0";
  }

  function labelOf(el) {
    if (el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l) return l.innerText;
    }
    const wrap = el.closest("label");
    if (wrap) return wrap.innerText;
    const by = el.getAttribute("aria-labelledby");
    if (by) return by.split(/\s+/).map((i) => document.getElementById(i)?.innerText || "").join(" ");
    return "";
  }

  function nameOf(el) {
    return L.clip(el.getAttribute("aria-label") || labelOf(el) || el.innerText || el.value || el.getAttribute("placeholder")
      || el.getAttribute("title") || el.getAttribute("alt") || el.querySelector?.("img")?.getAttribute("alt") || "", 120);
  }

  function field(el) {
    return { type: el.getAttribute("type") || (el.tagName === "TEXTAREA" ? "textarea" : ""), autocomplete: el.getAttribute("autocomplete"),
             name: el.getAttribute("name"), id: el.id, label: labelOf(el) || el.getAttribute("aria-label"),
             placeholder: el.getAttribute("placeholder"), role: el.getAttribute("role") };
  }

  function finalInfo(el) {
    const form = el.form || el.closest("form");
    const hasSearch = !!form && [...form.querySelectorAll("input,textarea")].some((i) => L.isSearchField(field(i)));
    return { tag: el.tagName.toLowerCase(), type: (el.getAttribute("type") || "").toLowerCase(), text: nameOf(el),
             inForm: !!form, formHasSearch: hasSearch };
  }

  function describe(el, ref) {
    const tag = el.tagName.toLowerCase();
    const role = el.getAttribute("role") || (tag === "a" ? "link" : tag === "select" ? "dropdown" : tag === "textarea" ? "textbox"
      : tag === "input" ? (["checkbox", "radio", "submit", "button"].includes(el.type) ? el.type : "textbox") : tag);
    const d = { ref, role, name: nameOf(el) };
    if (tag === "input" || tag === "textarea") {
      const f = field(el);
      if (L.isSecretField(f)) d.secret = true;
      else if (el.value) d.value = L.clip(el.value, 80);
      if (el.type === "checkbox" || el.type === "radio") d.checked = el.checked;
    }
    if (tag === "select") {
      d.name = L.clip(el.getAttribute("aria-label") || labelOf(el) || el.getAttribute("name") || "", 120);
      d.selected = L.clip(el.options[el.selectedIndex]?.text, 40);
      d.options = [...el.options].slice(0, 30).map((o) => L.clip(o.text, 40));
    }
    if (tag === "a") d.href = L.clip(el.getAttribute("href"), 120);
    if (el.disabled) d.disabled = true;
    if (L.isFinal(finalInfo(el))) d.final = true;
    return d;
  }

  function read(args) {
    state.refs.clear();
    state.next = 1;
    const q = String(args.query || "").toLowerCase();
    const elements = [];
    for (const el of document.querySelectorAll(SELECTOR)) {
      if (elements.length >= MAX_ELEMENTS) break;
      if (!visible(el) || el.closest("#bsm-agent-bar")) continue;
      const ref = "e" + state.next++;
      state.refs.set(ref, el);
      const d = describe(el, ref);
      if (q && !JSON.stringify(d).toLowerCase().includes(q)) continue;
      elements.push(d);
    }
    return { url: location.href, title: document.title, text: L.clip(document.body?.innerText || "", MAX_TEXT), elements };
  }

  function element(ref) {
    const el = state.refs.get(ref);
    if (!el || !el.isConnected) throw new Error(`${ref} is out of date (the page changed). Run chrome_read again.`);
    el.scrollIntoView({ block: "center", inline: "center" });
    return el;
  }

  function click(args) {
    const el = element(args.ref);
    if (L.isFinal(finalInfo(el)))
      throw new Error(`'${nameOf(el)}' is a final-action button: press it with chrome_final_click (needs the user's approval).`);
    el.click();
    return { ok: true };
  }

  function finalClick(args) {
    const el = element(args.ref);
    if (!L.textMatches(nameOf(el), args.button_text))
      throw new Error(`The button now says '${nameOf(el)}', not '${args.button_text}'. Nothing was clicked; run chrome_read again.`);
    el.click();
    return { ok: true, clicked: nameOf(el) };
  }

  function setValue(el, value) {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function type(args) {
    const el = element(args.ref);
    if (L.isSecretField(field(el)))
      throw new Error("This is a password/OTP/PIN/card field: BSM AI never types in it. The user must fill it in.");
    el.focus();
    if (el.isContentEditable) {
      if (args.clear) document.execCommand("selectAll", false);
      document.execCommand("insertText", false, String(args.text));
    } else if (el.tagName === "INPUT" || el.tagName === "TEXTAREA") {
      setValue(el, (args.clear ? "" : el.value) + String(args.text));
    } else {
      throw new Error("Cannot type in this element.");
    }
    return { ok: true };
  }

  function select(args) {
    const el = element(args.ref);
    if (el.tagName !== "SELECT") throw new Error("This is not a dropdown; open it with chrome_click.");
    const want = String(args.value).trim().toLowerCase();
    const opt = [...el.options].find((o) => o.text.trim().toLowerCase() === want || o.value.toLowerCase() === want)
      || [...el.options].find((o) => o.text.toLowerCase().includes(want));
    if (!opt) throw new Error(`Option '${args.value}' not found.`);
    el.value = opt.value;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return { ok: true, chosen: opt.text };
  }

  function scroll(args) {
    const h = window.innerHeight * 0.8;
    if (args.direction === "top") window.scrollTo(0, 0);
    else if (args.direction === "bottom") window.scrollTo(0, document.body.scrollHeight);
    else window.scrollBy(0, args.direction === "up" ? -h : h);
    return { ok: true };
  }

  function key(args) {
    const el = document.activeElement || document.body;
    if (args.key === "Enter") {
      if (!L.isSearchField(field(el)))
        throw new Error("Enter only in search boxes. To submit a form, press its button with chrome_final_click.");
      for (const t of ["keydown", "keypress", "keyup"])
        el.dispatchEvent(new KeyboardEvent(t, { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true }));
      const form = el.form || el.closest?.("form");
      if (form) form.requestSubmit ? form.requestSubmit() : form.submit();
      return { ok: true };
    }
    if (args.key === "PageDown" || args.key === "PageUp") return scroll({ direction: args.key === "PageUp" ? "up" : "down" });
    for (const t of ["keydown", "keyup"]) el.dispatchEvent(new KeyboardEvent(t, { key: args.key, bubbles: true }));
    return { ok: true };
  }

  function bar(on) {
    let b = document.getElementById("bsm-agent-bar");
    if (!on) return b && b.remove();
    if (b) return;
    b = document.createElement("div");
    b.id = "bsm-agent-bar";
    b.setAttribute("style", "position:fixed;top:0;left:0;right:0;z-index:2147483647;background:#1d3a8a;color:#fff;" +
      "font:600 13px system-ui,sans-serif;padding:6px 12px;display:flex;gap:12px;align-items:center;justify-content:center;" +
      "box-shadow:0 2px 6px rgba(0,0,0,.25)");
    const t = document.createElement("span");
    t.textContent = "BSM AI is using this tab";
    const s = document.createElement("button");
    s.textContent = "Stop";
    s.setAttribute("style", "background:#fff;color:#1d3a8a;border:0;border-radius:4px;padding:3px 12px;font:700 13px system-ui;cursor:pointer");
    s.addEventListener("click", () => chrome.runtime.sendMessage({ type: "stop" }));
    b.append(t, s);
    document.documentElement.appendChild(b);
  }

  const ACTIONS = { read, click, final_click: finalClick, type, select, scroll, key };

  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (!msg || msg.from !== "bsm-background") return;
    try {
      if (msg.cmd === "bar") return reply({ ok: true, result: bar(!!msg.args.on) });
      if (L.isBlocked(location.href)) throw new Error("BSM AI does not work on this page.");
      const fn = ACTIONS[msg.cmd];
      if (!fn) throw new Error("Unknown action: " + msg.cmd);
      bar(true);
      reply({ ok: true, result: fn(msg.args || {}) });
    } catch (e) {
      reply({ ok: false, error: String(e && e.message ? e.message : e) });
    }
  });
})();
