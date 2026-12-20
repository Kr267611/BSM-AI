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

  function siteAllowed(url, sites) {
    const h = hostOf(url);
    return !!h && (sites || []).some((s) => under(h, s));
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

  // Same page, ignoring a trailing slash and the #part (opening it again would reload the person's tab).
  function sameAddress(a, b) {
    const norm = (u) => String(u || "").split("#")[0].replace(/\/+$/, "");
    return norm(a) === norm(b);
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

  const lib = { hostOf, isBlocked, siteAllowed, isSecretField, isFinal, textMatches, isSearchField, clip, tokens, serverSays,
    tabInfo, sameAddress, needsPairing, pairAnswer, PAIR_FAILED };
  if (typeof module !== "undefined" && module.exports) module.exports = lib;
  root.BSM_LIB = lib;
})(typeof globalThis !== "undefined" ? globalThis : this);
