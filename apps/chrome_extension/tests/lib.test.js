// The extension's safety rules, tested without a browser: node --test tests
const test = require("node:test");
const assert = require("node:assert/strict");
const lib = require("../lib.js");

test("hostOf drops www and handles junk", () => {
  assert.equal(lib.hostOf("https://www.IndiaMART.com/leads?x=1"), "indiamart.com");
  assert.equal(lib.hostOf("not a url"), "");
});

test("blocked: BSM AI itself, browser pages, Google account, banks, payments", () => {
  for (const u of [
    "https://bsm-ai-rho.vercel.app/chat",
    "https://bsm-ai.onrender.com/api",
    "chrome://settings",
    "edge://extensions",
    "chrome-extension://abc/popup.html",
    "https://chromewebstore.google.com/detail/x",
    "https://accounts.google.com/signin",
    "https://myaccount.google.com/security",
    "https://netbanking.hdfcbank.com/",
    "https://retail.onlinesbi.sbi/",
    "https://www.paytm.com/",
    "file:///C:/secret.txt",
  ]) assert.equal(lib.isBlocked(u), true, u);
  for (const u of ["https://seller.indiamart.com/", "https://www.gst.gov.in/", "https://mail.google.com/"])
    assert.equal(lib.isBlocked(u), false, u);
});

test("siteAllowed: approved site and its subdomains only", () => {
  assert.equal(lib.siteAllowed("https://seller.indiamart.com/x", ["indiamart.com"]), true);
  assert.equal(lib.siteAllowed("https://indiamart.com.evil.io/", ["indiamart.com"]), false);
  assert.equal(lib.siteAllowed("https://example.com/", ["indiamart.com"]), false);
});

test("isSecretField: passwords, OTP, PIN, card numbers", () => {
  const yes = [
    { type: "password" },
    { type: "text", autocomplete: "one-time-code" },
    { type: "text", autocomplete: "cc-number" },
    { type: "tel", name: "otp" },
    { type: "text", id: "txtPassword" },
    { type: "text", label: "Enter your 4 digit PIN" },
    { type: "text", name: "cvv" },
    { type: "text", label: "Card number" },
    { type: "text", placeholder: "Enter OTP" },
  ];
  for (const f of yes) assert.equal(lib.isSecretField(f), true, JSON.stringify(f));
  const no = [{ type: "text", name: "q" }, { type: "email", label: "Email" }, { type: "text", label: "Company name" },
              { type: "text", name: "spinner_count" }, { type: "text", label: "Opinion" }];
  for (const f of no) assert.equal(lib.isSecretField(f), false, JSON.stringify(f));
});

test("isFinal: send/submit/pay/delete/save and Hinglish words; plain links are not final", () => {
  for (const t of ["Send", "Submit", "Pay now", "Delete", "Remove", "Post", "Publish", "Place order", "Buy",
                   "Confirm", "Save", "Save changes", "Apply", "Approve", "Transfer", "Bhejo", "Jama karo", "Reply"])
    assert.equal(lib.isFinal({ tag: "button", type: "button", text: t }), true, t);
  for (const t of ["Search", "Next", "View details", "Leads", "Sent items", "Saved reports", "Filter", "Payment history"])
    assert.equal(lib.isFinal({ tag: "a", type: "", text: t }), false, t);
  assert.equal(lib.isFinal({ tag: "button", type: "submit", text: "Go", inForm: true, formHasSearch: false }), true);
  assert.equal(lib.isFinal({ tag: "button", type: "submit", text: "Go", inForm: true, formHasSearch: true }), false);
});

test("textMatches: the approved button text must still be on the button", () => {
  assert.equal(lib.textMatches("  Send   reply ", "send reply"), true);
  assert.equal(lib.textMatches("Send", "SEND"), true);
  assert.equal(lib.textMatches("Delete account", "Send"), false);
  assert.equal(lib.textMatches("Send", ""), false);
});

test("isSearchField: Enter allowed only in search boxes", () => {
  assert.equal(lib.isSearchField({ type: "search" }), true);
  assert.equal(lib.isSearchField({ type: "text", role: "searchbox" }), true);
  assert.equal(lib.isSearchField({ type: "text", name: "q" }), true);
  assert.equal(lib.isSearchField({ type: "text", placeholder: "Search products" }), true);
  assert.equal(lib.isSearchField({ type: "text", name: "message" }), false);
});

test("clip keeps text short", () => {
  assert.equal(lib.clip("a   b\n\nc", 10), "a b c");
  assert.equal(lib.clip("x".repeat(50), 10).length, 10);
});

test("the zip on the website matches the extension files (run: node make-zip.js)", () => {
  const fs = require("node:fs");
  const { build, OUT } = require("../make-zip.js");
  assert.ok(fs.existsSync(OUT), "apps/web/public/bsm-ai-chrome.zip missing");
  assert.ok(build().equals(fs.readFileSync(OUT)), "zip is out of date: run node make-zip.js");
});

test("serverSays: connected only after the server's welcome; bye says why and whether to retry", () => {
  assert.deepEqual(lib.serverSays({ type: "welcome", name: "Office Chrome" }), { ok: true, retry: true, status: "Connected (Office Chrome)" });
  const bad = lib.serverSays({ type: "bye", reason: "bad_key" });
  assert.equal(bad.ok, false); assert.equal(bad.retry, false); assert.match(bad.status, /wrong or was removed/);
  const rep = lib.serverSays({ type: "bye", reason: "replaced" });
  assert.equal(rep.retry, false); assert.match(rep.status, /another Chrome/);
  const other = lib.serverSays({ type: "bye", reason: "no_hello" });
  assert.equal(other.ok, false); assert.equal(other.retry, true);
  assert.equal(lib.serverSays({ type: "pong" }), null);
  assert.equal(lib.serverSays({ type: "call", id: "1" }), null);
});

test("tabInfo: a web page is kept; blocked and browser pages give null", () => {
  assert.deepEqual(lib.tabInfo({ id: 5, url: "https://seller.indiamart.com/leads", title: "Leads" }),
    { id: 5, url: "https://seller.indiamart.com/leads", title: "Leads" });
  assert.equal(lib.tabInfo({ id: 5, url: "https://www.hdfcbank.com/", title: "Bank" }), null);
  assert.equal(lib.tabInfo({ id: 5, url: "chrome://extensions", title: "" }), null);
  assert.equal(lib.tabInfo({ id: 5, url: "https://bsm-ai-rho.vercel.app/", title: "BSM AI" }), null);
  assert.equal(lib.tabInfo(undefined), null);
  const long = lib.tabInfo({ id: 5, url: "https://a.com/" + "x".repeat(900), title: "t".repeat(900) });
  assert.equal(long.url.length, 500);
  assert.equal(long.title.length, 300);
});

test("sameAddress ignores a trailing slash and the #part", () => {
  assert.equal(lib.sameAddress("https://a.com/x/", "https://a.com/x#top"), true);
  assert.equal(lib.sameAddress("https://a.com/x", "https://a.com/y"), false);
  assert.equal(lib.sameAddress("https://a.com/x?q=1", "https://a.com/x?q=2"), false);
});

test("needsPairing: no key, or a key the server refused", () => {
  assert.equal(lib.needsPairing("Not connected yet: click Connect this Chrome", false), true);
  assert.equal(lib.needsPairing("The key is wrong or was removed. Get a new key from the Connectors page.", true), true);
  assert.equal(lib.needsPairing("This key is now in use in another Chrome.", true), true);
  assert.equal(lib.needsPairing("Connected (Office Chrome)", true), false);
  assert.equal(lib.needsPairing("Not connected (retrying)", true), false); // the server is waking up: the key is fine
  assert.equal(lib.needsPairing("Checking the key…", true), false);
});

test("pairAnswer: a key only from the website's own frame", () => {
  const site = "https://bsm-ai-rho.vercel.app";
  const key = "bsmcr_" + "a".repeat(43);
  assert.deepEqual(lib.pairAnswer({ type: "bsm-key", key }, site, site + "/"), { key });
  assert.equal(lib.pairAnswer({ type: "bsm-key", key }, "https://evil.example", site), null);
  assert.equal(lib.pairAnswer({ type: "bsm-tab", key }, site, site), null);
  assert.equal(lib.pairAnswer(null, site, site), null);
  assert.deepEqual(lib.pairAnswer({ type: "bsm-key", error: "Sign in with Google to connect Chrome." }, site, site),
    { error: "Sign in with Google to connect Chrome." });
  assert.deepEqual(lib.pairAnswer({ type: "bsm-key", key: "not-a-key" }, site, site), { error: lib.PAIR_FAILED });
  assert.equal(lib.pairAnswer({ type: "bsm-key", error: "x".repeat(500) }, site, site).error.length, 200);
});

test("manifest: version 1.4.0 with a fixed ID key", () => {
  const manifest = require("../manifest.json");
  assert.equal(manifest.version, "1.4.0");
  assert.match(manifest.key, /^[A-Za-z0-9+/=]{300,}$/);
});

// Google Sheets, Docs and similar apps ignore key presses a page script makes (isTrusted=false), so the extension
// types through Chrome's debugger as a real keyboard would: these are the commands it sends.
test("keyStrokes: each key as a real key press, other letters as inserted text", () => {
  const down = (key, code, vk, text, shift) => ({ method: "Input.dispatchKeyEvent", params: {
    type: "keyDown", key, code, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk, text, unmodifiedText: text,
    modifiers: shift ? 8 : 0 } });
  const up = (key, code, vk, shift) => ({ method: "Input.dispatchKeyEvent", params: {
    type: "keyUp", key, code, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk, modifiers: shift ? 8 : 0 } });
  assert.deepEqual(lib.keyStrokes("aB1 "), [
    down("a", "KeyA", 65, "a"), up("a", "KeyA", 65),
    down("B", "KeyB", 66, "B", true), up("B", "KeyB", 66, true),
    down("1", "Digit1", 49, "1"), up("1", "Digit1", 49),
    down(" ", "Space", 32, " "), up(" ", "Space", 32),
  ]);
  assert.deepEqual(lib.keyStrokes("@"), [down("@", "Digit2", 50, "@", true), up("@", "Digit2", 50, true)]);
  assert.deepEqual(lib.keyStrokes("."), [down(".", "Period", 190, "."), up(".", "Period", 190)]);
  // Not on an English keyboard (rupee sign, Hindi): inserted as text, neighbours joined into one command.
  assert.deepEqual(lib.keyStrokes("₹नमस्ते"), [{ method: "Input.insertText", params: { text: "₹नमस्ते" } }]);
  // A new line never presses Enter (Enter can send a form or a message): it is inserted as text.
  assert.deepEqual(lib.keyStrokes("x\ny").map((c) => c.params.text ?? null),
    ["x", null, "\n", "y", null]);
  assert.deepEqual(lib.keyStrokes(""), []);
});

test("keyPress: the keys BSM AI may press, as real key presses", () => {
  assert.deepEqual(lib.keyPress("Tab"), [
    { method: "Input.dispatchKeyEvent", params: { type: "rawKeyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9, modifiers: 0 } },
    { method: "Input.dispatchKeyEvent", params: { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9, modifiers: 0 } },
  ]);
  assert.equal(lib.keyPress("Enter")[0].params.type, "keyDown");
  assert.equal(lib.keyPress("Enter")[0].params.text, "\r");
  assert.equal(lib.keyPress("ArrowDown")[0].params.windowsVirtualKeyCode, 40);
  assert.equal(lib.keyPress("Escape")[0].params.windowsVirtualKeyCode, 27);
  assert.equal(lib.keyPress("F12"), null);
  assert.equal(lib.keyPress("PageDown"), null); // scrolls the page instead
});

test("manifest: the debugger permission (real key presses) is there", () => {
  assert.ok(require("../manifest.json").permissions.includes("debugger"));
});

test("openIn: the person's own tab is never sent to another page; other pages open in a BSM AI tab", () => {
  const sheet = "https://docs.google.com/spreadsheets/d/SAMPLE/edit#gid=0";
  assert.equal(lib.openIn({ tabId: 9, ownTab: true }, sheet, "https://docs.google.com/spreadsheets/d/SAMPLE/edit"), "read");
  assert.equal(lib.openIn({ tabId: 9, ownTab: true }, sheet, "https://docs.google.com/spreadsheets/d/OTHER/edit"), "new");
  assert.equal(lib.openIn({ tabId: 9, ownTab: true }, sheet, "https://www.indiamart.com/"), "new");
  assert.equal(lib.openIn({ tabId: 3, ownTab: false }, "https://www.indiamart.com/", "https://www.indiamart.com/x"), "update");
  assert.equal(lib.openIn({ tabId: null, ownTab: false }, "", "https://www.indiamart.com/"), "new");
});

test("siteAllowed: '*' (Permission mode Auto) allows every site except blocked ones", () => {
  assert.equal(lib.siteAllowed("https://en.wikipedia.org/wiki/Silk", ["*"]), true);
  assert.equal(lib.siteAllowed("https://docs.google.com/spreadsheets/d/x", ["*"]), true);
  assert.equal(lib.siteAllowed("https://netbanking.hdfcbank.com/", ["*"]), false);
  assert.equal(lib.siteAllowed("https://bsm-ai-rho.vercel.app/", ["*"]), false);
  assert.equal(lib.siteAllowed("chrome://settings", ["*"]), false);
});

test("cleanSites: keeps '*' and allowed hosts, drops blocked ones", () => {
  assert.deepEqual(lib.cleanSites(["*"]), ["*"]);
  assert.deepEqual(lib.cleanSites(["indiamart.com", "paytm.com", "docs.google.com"]), ["indiamart.com", "docs.google.com"]);
  assert.deepEqual(lib.cleanSites(null), []);
});

test("tabRows: blocked and browser pages show no address or title; marks BSM AI's tabs and the current one", () => {
  const s = { tabId: 5, opened: [5] };
  const rows = lib.tabRows([
    { id: 5, url: "https://seller.indiamart.com/leads", title: "Leads", active: true },
    { id: 6, url: "https://netbanking.hdfcbank.com/", title: "Bank", active: false },
    { id: 7, url: "chrome://settings", title: "Settings" },
    { id: 8, url: "https://docs.google.com/spreadsheets/d/x", title: "Stock", active: false },
  ], s);
  assert.deepEqual(rows, [
    { id: 5, url: "https://seller.indiamart.com/leads", title: "Leads", active: true, current: true, bsm: true },
    { id: 6, url: "", title: "", active: false, current: false, bsm: false },
    { id: 7, url: "", title: "", active: false, current: false, bsm: false },
    { id: 8, url: "https://docs.google.com/spreadsheets/d/x", title: "Stock", active: false, current: false, bsm: false },
  ]);
});

test("canCloseTab: only tabs BSM AI opened in this session", () => {
  assert.equal(lib.canCloseTab({ opened: [5, 9] }, 9), true);
  assert.equal(lib.canCloseTab({ opened: [5, 9] }, 8), false);
  assert.equal(lib.canCloseTab({}, 5), false);
});

test("toCss: a point on the screenshot becomes a point on the page, or null outside it", () => {
  const shot = { width: 2560, height: 1440 }; // a 2x screen
  assert.deepEqual(lib.toCss(640, 360, shot, { width: 1280, height: 720 }), { x: 320, y: 180 });
  assert.equal(lib.toCss(2600, 10, shot, { width: 1280, height: 720 }), null);
  assert.equal(lib.toCss(10, 10, null, { width: 1280, height: 720 }), null);
});

test("mouseClicks / mouseMove / mouseDrag: real mouse events at the point", () => {
  const one = lib.mouseClicks(10, 20, false);
  assert.deepEqual(one.map((c) => [c.params.type, c.params.clickCount || 0]),
    [["mouseMoved", 0], ["mousePressed", 1], ["mouseReleased", 1]]);
  assert.ok(one.every((c) => c.method === "Input.dispatchMouseEvent" && c.params.x === 10 && c.params.y === 20));
  const two = lib.mouseClicks(10, 20, true);
  assert.deepEqual(two.map((c) => [c.params.type, c.params.clickCount || 0]),
    [["mouseMoved", 0], ["mousePressed", 1], ["mouseReleased", 1], ["mousePressed", 2], ["mouseReleased", 2]]);
  assert.deepEqual(lib.mouseMove(5, 6), [{ method: "Input.dispatchMouseEvent", params: { type: "mouseMoved", x: 5, y: 6 } }]);
  const drag = lib.mouseDrag({ x: 0, y: 0 }, { x: 100, y: 50 });
  assert.equal(drag[0].params.type, "mouseMoved");
  assert.equal(drag[1].params.type, "mousePressed");
  assert.equal(drag.at(-1).params.type, "mouseReleased");
  assert.deepEqual([drag.at(-1).params.x, drag.at(-1).params.y], [100, 50]);
  assert.ok(drag.filter((c) => c.params.type === "mouseMoved").length >= 5); // moves in steps, so pages see a drag
});
