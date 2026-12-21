// BSM AI extension: the safety rules, as plain functions (used by background.js, content.js and the Node tests).
(function (root) {
  const BLOCKED = [
    "bsm-ai-rho.vercel.app", "bsm-ai.onrender.com", "vercel.app", "onrender.com",
    "accounts.google.com", "myaccount.google.com", "passwords.google.com", "pay.google.com",
    "chromewebstore.google.com", "chrome.google.com",
    "onlinesbi.sbi", "sbi.co.in", "hdfcbank.com", "icicibank.com", "axisbank.com", "kotak.com",
    "pnbindia.in", "bankofbaroda.in", "canarabank.com", "unionbankofindia.co.in", "idfcfirstbank.com",
    "yesbank.in", "indusind.com", "paytm.com", "phonepe.com", "razorpay.com", "paypal.com",
    "billdesk.com", "payu.in", "cashfree.com", "npci.org.in",
  ];
  const FINAL_WORDS = ["send", "submit", "pay", "delete", "remove", "post", "publish", "order", "buy", "purchase",
    "confirm", "save", "apply", "approve", "transfer", "bhejo", "bhejein", "jama", "reply", "checkout", "sign"];
  const SECRET_TOKENS = ["password", "passwd", "pwd", "passcode", "otp", "pin", "mpin", "tpin", "cvv", "cvc"];
  const CARD_WORDS = ["number", "no", "cvv", "expiry", "exp"];

  function hostOf(url) {
    try {
      const u = new URL(url);
      if (!/^https?:$/.test(u.protocol)) return "";
      const h = u.hostname.toLowerCase();
      return h.startsWith("www.") ? h.slice(4) : h;
    } catch (e) {
      return "";
    }
  }

  function under(host, site) {
    return host === site || host.endsWith("." + site);
  }

  // Never act here: anything not http(s), the BSM AI site itself, Google account pages, banks, payments.
  function isBlocked(url) {
    const h = hostOf(url);
    if (!h) return true;
    return BLOCKED.some((b) => under(h, b));
  }

  // The sites a session may use, as the server sent them: "*" (Permission mode Auto) or hosts that are not blocked.
  function cleanSites(sites) {
    return (Array.isArray(sites) ? sites : []).filter((h) => h === "*" || !isBlocked("https://" + h));
  }

  // "*" is Permission mode Auto: every web page that is not blocked.
  function siteAllowed(url, sites) {
    const h = hostOf(url);
    if (!h) return false;
    if ((sites || []).includes("*")) return !isBlocked(url);
    return (sites || []).some((s) => under(h, s));
  }

  function tokens(text) {
    return String(text || "")
      .replace(/([a-z])([A-Z])/g, "$1 $2")
      .toLowerCase()
      .split(/[^a-z0-9]+/)
      .filter(Boolean);
  }

  // A field the AI must never type into.
  function isSecretField(f) {
    f = f || {};
    if (String(f.type || "").toLowerCase() === "password") return true;
    const ac = String(f.autocomplete || "").toLowerCase();
    if (ac.includes("one-time-code") || ac.includes("cc-") || ac.includes("password")) return true;
    const words = tokens([f.name, f.id, f.label, f.placeholder].join(" "));
    if (words.some((w) => SECRET_TOKENS.includes(w))) return true;
    return words.includes("card") && words.some((w) => CARD_WORDS.includes(w));
  }

  // A button whose click does something that sticks (sends, pays, deletes, saves ...).
  function isFinal(el) {
    el = el || {};
    const words = tokens(el.text);
    if (words.some((w) => FINAL_WORDS.includes(w))) return true;
    const type = String(el.type || "").toLowerCase();
    return type === "submit" && !!el.inForm && !el.formHasSearch;
  }

  function norm(text) {
    return String(text || "").replace(/\s+/g, " ").trim().toLowerCase();
  }

  // The button text on the approval card must still be on the button being clicked.
  function textMatches(actual, expected) {
    const e = norm(expected);
    return !!e && norm(actual).includes(e);
  }

  function isSearchField(f) {
    f = f || {};
    if (String(f.type || "").toLowerCase() === "search" || String(f.role || "").toLowerCase() === "searchbox") return true;
    const words = tokens([f.name, f.id, f.placeholder, f.label].join(" "));
    return words.includes("search") || words.includes("q") || words.includes("query") || words.includes("khojo");
  }

  function clip(text, n) {
    return String(text || "").replace(/\s+/g, " ").trim().slice(0, n);
  }

  // What a welcome or bye from the server means for the popup. The close code alone can't be trusted:
  // Render's proxy may drop the close frame, so the server says why in a plain message first.
  function serverSays(msg) {
    msg = msg || {};
    if (msg.type === "welcome") return { ok: true, retry: true, status: "Connected" + (msg.name ? ` (${clip(msg.name, 60)})` : "") };
    if (msg.type !== "bye") return null;
    if (msg.reason === "bad_key") return { ok: false, retry: false, status: "The key is wrong or was removed. Get a new key from the Connectors page." };
    if (msg.reason === "replaced") return { ok: false, retry: false, status: "This key is now in use in another Chrome." };
    return { ok: false, retry: true, status: "The server closed the connection (retrying)" };
  }

  // What the side panel may tell BSM AI about a tab: nothing at all for blocked and browser pages.
  function tabInfo(tab) {
    if (!tab || typeof tab.id !== "number" || isBlocked(tab.url || "")) return null;
    return { id: tab.id, url: String(tab.url).slice(0, 500), title: String(tab.title || "").slice(0, 300) };
  }

  // The tab list for chrome_tabs. Blocked and browser pages keep only their id, so a bank's address or title never
  // leaves Chrome; "bsm" marks tabs BSM AI opened, "current" the tab it works in now.
  function tabRows(tabs, session) {
    const s = session || {};
    return (tabs || []).filter((t) => t && typeof t.id === "number").slice(0, 60).map((t) => {
      const ok = !!tabInfo(t) && /^https?:/i.test(String(t.url || ""));
      return { id: t.id, url: ok ? String(t.url).slice(0, 500) : "", title: ok ? String(t.title || "").slice(0, 200) : "",
               active: ok && !!t.active, current: ok && t.id === s.tabId, bsm: ok && (s.opened || []).includes(t.id) };
    });
  }

  // A point on the last screenshot (image pixels) as a point on the page (CSS pixels); null when outside it.
  function toCss(x, y, shot, viewport) {
    if (!shot || !shot.width || !shot.height || !viewport || !viewport.width) return null;
    if (x < 0 || y < 0 || x >= shot.width || y >= shot.height) return null;
    return { x: Math.round(x * viewport.width / shot.width), y: Math.round(y * viewport.height / shot.height) };
  }

  // Real mouse events through Chrome's debugger, like keys (pages ignore clicks a script makes on canvas and maps).
  function mouse(type, x, y, clickCount) {
    const params = { type, x, y };
    if (clickCount) Object.assign(params, { button: "left", clickCount });
    return { method: "Input.dispatchMouseEvent", params };
  }

  function mouseMove(x, y) {
    return [mouse("mouseMoved", x, y)];
  }

  function mouseClicks(x, y, double) {
    const out = [mouse("mouseMoved", x, y), mouse("mousePressed", x, y, 1), mouse("mouseReleased", x, y, 1)];
    if (double) out.push(mouse("mousePressed", x, y, 2), mouse("mouseReleased", x, y, 2));
    return out;
  }

  function mouseDrag(a, b) {
    const steps = 8;
    const out = [mouse("mouseMoved", a.x, a.y), mouse("mousePressed", a.x, a.y, 1)];
    for (let i = 1; i <= steps; i++) {
      const p = mouse("mouseMoved", Math.round(a.x + (b.x - a.x) * i / steps), Math.round(a.y + (b.y - a.y) * i / steps));
      p.params.buttons = 1;
      out.push(p);
    }
    out.push(mouse("mouseReleased", b.x, b.y, 1));
    return out;
  }

  // BSM AI closes only the tabs it opened in this session, never the person's own.
  function canCloseTab(session, tabId) {
    return !!session && Array.isArray(session.opened) && session.opened.includes(tabId);
  }

  // Same page, ignoring a trailing slash and the #part (opening it again would reload the person's tab).
  function sameAddress(a, b) {
    const norm = (u) => String(u || "").split("#")[0].replace(/\/+$/, "");
    return norm(a) === norm(b);
  }

  // Where chrome_open opens a page: "read" (the person's own tab is already on it), "update" (BSM AI's own tab) or
  // "new" (a new BSM AI tab). The person's own tab is never sent to another page, so their sheet or form stays.
  function openIn(session, currentUrl, url) {
    if (!session || !session.tabId) return "new";
    if (!session.ownTab) return "update";
    return sameAddress(currentUrl, url) ? "read" : "new";
  }

  // Show "Connect this Chrome" when there is no key, or the server refused the one we have (not while it is waking up).
  function needsPairing(status, hasKey) {
    if (!hasKey) return true;
    const s = String(status || "");
    return s.startsWith("The key is wrong") || s.startsWith("This key is now in use");
  }

  const PAIR_FAILED = "The chat could not make a key. Sign in with Google in the chat below, then try again.";

  // The chat frame's answer to "bsm-pair": a key, or why not. Only from the website this panel loaded.
  function pairAnswer(data, origin, website) {
    let site = "";
    try { site = new URL(website).origin; } catch (e) { return null; }
    if (!data || origin !== site || data.type !== "bsm-key") return null;
    if (typeof data.key === "string" && /^bsmcr_[A-Za-z0-9_-]{20,}$/.test(data.key)) return { key: data.key };
    return { error: data.error ? clip(data.error, 200) : PAIR_FAILED };
  }

  // ---- real key presses (sent through Chrome's debugger) -----------------------------------------------------
  // Google Sheets, Docs and similar apps ignore keys a page script makes, so BSM AI types like a keyboard does.

  // An English (US) keyboard: character -> [code, key code, needs Shift].
  const KEYS = {};
  for (const c of "abcdefghijklmnopqrstuvwxyz") {
    KEYS[c] = ["Key" + c.toUpperCase(), c.toUpperCase().charCodeAt(0), false];
    KEYS[c.toUpperCase()] = ["Key" + c.toUpperCase(), c.toUpperCase().charCodeAt(0), true];
  }
  for (const [plain, shifted, code, vk] of [
    ["1", "!", "Digit1", 49], ["2", "@", "Digit2", 50], ["3", "#", "Digit3", 51], ["4", "$", "Digit4", 52],
    ["5", "%", "Digit5", 53], ["6", "^", "Digit6", 54], ["7", "&", "Digit7", 55], ["8", "*", "Digit8", 56],
    ["9", "(", "Digit9", 57], ["0", ")", "Digit0", 48], [";", ":", "Semicolon", 186], ["=", "+", "Equal", 187],
    [",", "<", "Comma", 188], ["-", "_", "Minus", 189], [".", ">", "Period", 190], ["/", "?", "Slash", 191],
    ["`", "~", "Backquote", 192], ["[", "{", "BracketLeft", 219], ["\\", "|", "Backslash", 220],
    ["]", "}", "BracketRight", 221], ["'", "\"", "Quote", 222],
  ]) {
    KEYS[plain] = [code, vk, false];
    KEYS[shifted] = [code, vk, true];
  }
  KEYS[" "] = ["Space", 32, false];

  function keyEvent(type, key, code, vk, shift, text) {
    const params = { type, key, code, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk };
    if (text !== undefined) Object.assign(params, { text, unmodifiedText: text });
    params.modifiers = shift ? 8 : 0;
    return { method: "Input.dispatchKeyEvent", params };
  }

  // The debugger commands that type `text`. A new line is inserted as text, never as Enter (Enter can send a form).
  function keyStrokes(text) {
    const out = [];
    for (const ch of String(text || "")) {
      const k = KEYS[ch];
      if (k) {
        out.push(keyEvent("keyDown", ch, k[0], k[1], k[2], ch), keyEvent("keyUp", ch, k[0], k[1], k[2]));
      } else {
        const last = out[out.length - 1];
        if (last && last.method === "Input.insertText") last.params.text += ch;
        else out.push({ method: "Input.insertText", params: { text: ch } });
      }
    }
    return out;
  }

  const PRESS = { Enter: 13, Tab: 9, Escape: 27, ArrowLeft: 37, ArrowUp: 38, ArrowRight: 39, ArrowDown: 40 };

  // The debugger commands that press one named key, or null for a key BSM AI does not press this way.
  function keyPress(name) {
    const vk = PRESS[name];
    if (!vk) return null;
    const down = name === "Enter" ? keyEvent("keyDown", name, name, vk, false, "\r") : keyEvent("rawKeyDown", name, name, vk, false);
    return [down, keyEvent("keyUp", name, name, vk, false)];
  }

  const lib = { hostOf, isBlocked, siteAllowed, isSecretField, isFinal, textMatches, isSearchField, clip, tokens, serverSays,
    tabInfo, sameAddress, openIn, cleanSites, tabRows, canCloseTab, toCss, mouseMove, mouseClicks, mouseDrag, needsPairing, pairAnswer, PAIR_FAILED, keyStrokes, keyPress };
  if (typeof module !== "undefined" && module.exports) module.exports = lib;
  root.BSM_LIB = lib;
})(typeof globalThis !== "undefined" ? globalThis : this);
