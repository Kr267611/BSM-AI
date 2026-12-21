// BSM AI extension: background worker. Dials in to the BSM AI server and runs its calls in the session's tab only:
// the "BSM AI" tab it opens, or the person's own tab when they asked from the side panel and approved its site.
importScripts("lib.js");
const L = globalThis.BSM_LIB;

const VERSION = chrome.runtime.getManifest().version;
const DEFAULT_SERVER = "https://bsm-ai.onrender.com";
const DEFAULT_WEBSITE = "https://bsm-ai-rho.vercel.app";
const PAGE_WAIT_MS = 30000;
const REVOKED = 4401;
const WELCOME_WAIT_MS = 15000; // no welcome by then = the server didn't take us; close and try again

let ws = null;
let welcomed = false;
let pinger = null;
let retryMs = 2000;
let status = "Not connected";
let session = null; // {id, sites, tabId, groupId, ownTab, stopped}

// ---- settings and state ---------------------------------------------------------

async function settings() {
  const s = await chrome.storage.local.get(["server", "key", "website"]);
  return { server: (s.server || DEFAULT_SERVER).replace(/\/+$/, ""), key: s.key || "",
           website: (s.website || DEFAULT_WEBSITE).replace(/\/+$/, "") };
}

async function loadSession() {
  if (session) return session;
  session = (await chrome.storage.session.get("session")).session || null;
  return session;
}

async function saveSession() {
  await chrome.storage.session.set({ session });
}

function setStatus(text) {
  status = text;
  chrome.action.setBadgeText({ text: welcomed && ws && ws.readyState === WebSocket.OPEN ? "" : "!" });
  chrome.action.setBadgeBackgroundColor({ color: "#b91c1c" });
}

// ---- connection ---------------------------------------------------------------

async function connect() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  const { server, key } = await settings();
  if (!key) return setStatus("Not connected yet: click Connect this Chrome");
  const url = server.replace(/^http/, "ws") + "/api/chrome/connect";
  setStatus("Connecting…");
  const sock = new WebSocket(url);
  ws = sock;
  welcomed = false;
  let bye = null; // what the server said before closing, if anything
  let waitTimer = null;
  sock.onopen = () => {
    const brand = (navigator.userAgentData?.brands || []).find((b) => /Chrome|Edge/.test(b.brand));
    sock.send(JSON.stringify({ type: "hello", key, version: VERSION,
                               browser: brand ? `${brand.brand} ${brand.version}` : "Chrome" }));
    setStatus("Checking the key…");
    waitTimer = setTimeout(() => {
      if (ws === sock && !welcomed) sock.close();
    }, WELCOME_WAIT_MS);
  };
  sock.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch (e) { return; }
    const says = L.serverSays(msg);
    if (says && says.ok) {
      clearTimeout(waitTimer);
      welcomed = ws === sock;
      retryMs = 2000;
      setStatus(says.status);
      clearInterval(pinger);
      pinger = setInterval(() => sock.readyState === WebSocket.OPEN && sock.send(JSON.stringify({ type: "ping" })), 20000);
      return;
    }
    if (says) { bye = says; sock.close(); return; }
    if (msg.type === "call") answer(sock, msg);
  };
  sock.onclose = (ev) => {
    clearTimeout(waitTimer);
    if (ws !== sock) return; // an older socket; a newer one is in charge
    clearInterval(pinger);
    ws = null;
    welcomed = false;
    if (ev.code === REVOKED) bye = bye || L.serverSays({ type: "bye", reason: "bad_key" });
    if (ev.code === 4000) bye = bye || L.serverSays({ type: "bye", reason: "replaced" });
    if (bye && !bye.retry) return setStatus(bye.status);
    setStatus(bye ? bye.status : "Not connected (retrying)");
    setTimeout(connect, retryMs);
    retryMs = Math.min(retryMs * 2, 60000);
  };
}

async function answer(sock, msg) {
  let reply;
  try {
    reply = { type: "result", id: msg.id, result: await run(msg.tool, msg.args || {}) };
  } catch (e) {
    reply = { type: "error", id: msg.id, error: String(e && e.message ? e.message : e).slice(0, 500) };
  }
  if (sock.readyState === WebSocket.OPEN) sock.send(JSON.stringify(reply));
}

// ---- the session tab -------------------------------------------------------------

function waitForLoad(tabId) {
  return new Promise((resolve) => {
    const done = () => { chrome.tabs.onUpdated.removeListener(on); clearTimeout(timer); resolve(); };
    const on = (id, info) => { if (id === tabId && info.status === "complete") done(); };
    const timer = setTimeout(done, PAGE_WAIT_MS);
    chrome.tabs.onUpdated.addListener(on);
    chrome.tabs.get(tabId).then((t) => t.status === "complete" && done()).catch(done);
  });
}

async function sessionTab() {
  const s = await loadSession();
  if (!s || !s.tabId) throw new Error("BSM AI's tab is not open: open a site with chrome_open first.");
  try {
    return await chrome.tabs.get(s.tabId);
  } catch (e) {
    s.tabId = null;
    await saveSession();
    throw new Error("BSM AI's tab was closed. Open it again with chrome_open.");
  }
}

// The tab may have moved on (a clicked link, a redirect): act only on a page of an approved, unblocked site.
async function checkPage(tab) {
  const s = await loadSession();
  if (L.isBlocked(tab.url || "")) throw new Error("BSM AI does not work on this page (banking, payment, account or BSM AI).");
  if (!L.siteAllowed(tab.url || "", s.sites))
    throw new Error(`The tab is now on ${L.hostOf(tab.url) || "an unknown page"}, which was not on the approval card. Go back to an approved site with chrome_open, or ask for this one with chrome_allow_site.`);
}

async function inPage(cmd, args) {
  const tab = await sessionTab();
  await checkPage(tab);
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["lib.js", "content.js"] });
  const out = await chrome.tabs.sendMessage(tab.id, { from: "bsm-background", cmd, args });
  if (!out || !out.ok) throw new Error((out && out.error) || "The page did not respond.");
  return out.result;
}

// ---- real key presses ------------------------------------------------------------------
// Google Sheets, Docs and many web apps ignore keys a page script makes, so BSM AI presses keys through Chrome's
// debugger, like a keyboard. Only on the session tab, only Input commands, and only after inPage() has checked the
// page and the field. Chrome shows its own "debugging this browser" bar meanwhile; its Cancel stops BSM AI.
let debugTab = null;
let debugIdle = null;
const DEBUG_IDLE_MS = 30000;

async function press(commands) {
  const tab = await sessionTab();
  await checkPage(tab);
  const target = { tabId: tab.id };
  if (debugTab !== tab.id) {
    await letGo();
    try {
      await chrome.debugger.attach(target, "1.3");
    } catch (e) {
      if (!/already attached/i.test(String(e && e.message))) throw new Error("Chrome did not let BSM AI type in this tab: " + (e && e.message));
    }
    debugTab = tab.id;
    await chrome.debugger.sendCommand(target, "Emulation.setFocusEmulationEnabled", { enabled: true }).catch(() => {});
  }
  clearTimeout(debugIdle);
  try {
    for (const c of commands) await chrome.debugger.sendCommand(target, c.method, c.params);
  } catch (e) {
    debugTab = null;
    throw new Error("Typing stopped: " + (e && e.message ? e.message : e) + " (another debugger or DevTools may be using this tab).");
  } finally {
    debugIdle = setTimeout(letGo, DEBUG_IDLE_MS);
  }
}

async function letGo() {
  clearTimeout(debugIdle);
  if (debugTab == null) return;
  const tabId = debugTab;
  debugTab = null;
  await chrome.debugger.detach({ tabId }).catch(() => {});
}

chrome.debugger.onDetach.addListener((source, reason) => {
  if (source.tabId === debugTab) debugTab = null;
  if (reason === "canceled_by_user") stop(true); // Cancel on Chrome's debugging bar
});

async function afterAction(result) {
  const tab = await sessionTab();
  await new Promise((r) => setTimeout(r, 600)); // a click may start loading a page
  await waitForLoad(tab.id);
  const now = await chrome.tabs.get(tab.id);
  return { ...result, url: now.url, title: now.title };
}

async function open(url) {
  const s = await loadSession();
  if (L.isBlocked(url)) throw new Error("BSM AI does not open this site (banking, payment, account or BSM AI).");
  if (!L.siteAllowed(url, s.sites)) throw new Error("This site was not on the approval card.");
  const now = s.tabId ? await chrome.tabs.get(s.tabId).catch(() => null) : null;
  // The person's own tab is only read when it is already on this page (opening it again would reload it and wipe
  // what they typed); any other page opens in a BSM AI tab, so their own sheet or form is never replaced.
  const where = L.openIn(now ? s : { tabId: null }, now ? now.url : "", url);
  if (where === "read") return inPage("read", {});
  let tabId = where === "update" ? s.tabId : null;
  if (tabId) {
    try { await chrome.tabs.update(tabId, { url, active: true }); } catch (e) { tabId = null; }
  }
  if (!tabId) return newTab(url);
  s.tabId = tabId;
  await saveSession();
  await waitForLoad(tabId);
  return inPage("read", {});
}

// A new tab in the "BSM AI" group; it becomes the session tab.
async function newTab(url) {
  const s = await loadSession();
  if (L.isBlocked(url)) throw new Error("BSM AI does not open this site (banking, payment, account or BSM AI).");
  if (!L.siteAllowed(url, s.sites)) throw new Error("This site was not on the approval card.");
  const tab = await chrome.tabs.create({ url, active: true });
  await joinGroup(s, tab.id);
  s.opened = [...(s.opened || []), tab.id];
  s.tabId = tab.id;
  s.ownTab = false;
  await saveSession();
  await waitForLoad(tab.id);
  return inPage("read", {});
}

async function joinGroup(s, tabId) {
  if (s.groupId != null) {
    try { await chrome.tabs.group({ tabIds: [tabId], groupId: s.groupId }); return; } catch (e) { /* group closed */ }
  }
  s.groupId = await chrome.tabs.group({ tabIds: [tabId] });
  await chrome.tabGroups.update(s.groupId, { title: "BSM AI", color: "blue" });
}

async function listTabs() {
  const s = await loadSession();
  return { tabs: L.tabRows(await chrome.tabs.query({ windowType: "normal" }), s) };
}

// Work moves to another open tab. A tab BSM AI did not open is the person's own: it is read and acted on, but never
// sent to another page.
async function switchTab(tabId) {
  const s = await loadSession();
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (!tab) throw new Error("There is no tab " + tabId + ". Run chrome_tabs again.");
  if (L.isBlocked(tab.url || "")) throw new Error("BSM AI does not work on this tab (banking, payment, account or browser page).");
  if (!L.siteAllowed(tab.url || "", s.sites))
    throw new Error(`${L.hostOf(tab.url)} is not an approved site. Ask for it with chrome_allow_site first.`);
  if (s.tabId && s.tabId !== tabId)
    chrome.tabs.sendMessage(s.tabId, { from: "bsm-background", cmd: "bar", args: { on: false } }).catch(() => {});
  s.tabId = tabId;
  s.ownTab = !(s.opened || []).includes(tabId);
  await saveSession();
  await chrome.tabs.update(tabId, { active: true });
  await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
  return inPage("read", {});
}

async function closeTab(tabId) {
  const s = await loadSession();
  if (!L.canCloseTab(s, tabId)) throw new Error("BSM AI closes only the tabs it opened, never the person's own.");
  await chrome.tabs.remove(tabId).catch(() => {});
  s.opened = s.opened.filter((id) => id !== tabId);
  if (s.tabId === tabId) s.tabId = null;
  await saveSession();
  return { ok: true, closed: tabId, note: s.tabId ? "" : "Pick the next tab with chrome_switch_tab or chrome_new_tab." };
}

// Back / Forward in a BSM AI tab. The person's own tab is never sent to another page, so not there.
async function history(forward) {
  const s = await loadSession();
  const tab = await sessionTab();
  if (s.ownTab) throw new Error("This is the person's own tab: BSM AI does not move it to another page. Use chrome_new_tab.");
  await (forward ? chrome.tabs.goForward(tab.id) : chrome.tabs.goBack(tab.id)).catch(() => {
    throw new Error(forward ? "There is no next page." : "There is no previous page.");
  });
  await new Promise((r) => setTimeout(r, 600));
  await waitForLoad(tab.id);
  return inPage("read", {});
}

async function screenshot() {
  const tab = await sessionTab();
  await checkPage(tab);
  await chrome.tabs.update(tab.id, { active: true });
  await chrome.windows.update(tab.windowId, { focused: true });
  const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "jpeg", quality: 60 });
  const blob = await (await fetch(dataUrl)).blob();
  const bmp = await createImageBitmap(blob);
  const scale = Math.min(1, 480 / bmp.width);
  const canvas = new OffscreenCanvas(Math.round(bmp.width * scale), Math.round(bmp.height * scale));
  canvas.getContext("2d").drawImage(bmp, 0, 0, canvas.width, canvas.height);
  const thumbBlob = await canvas.convertToBlob({ type: "image/jpeg", quality: 0.6 });
  const thumb = await new Promise((r) => { const f = new FileReader(); f.onload = () => r(f.result); f.readAsDataURL(thumbBlob); });
  const s = await loadSession();
  s.shot = { tabId: tab.id, width: bmp.width, height: bmp.height };
  await saveSession();
  return { image: dataUrl.split(",")[1], thumb: String(thumb).split(",")[1], width: bmp.width, height: bmp.height, url: tab.url };
}

// A point of the last screenshot as a point on the page; the page checks what is there before the mouse moves.
async function pagePoint(x, y, checkFinal) {
  const s = await loadSession();
  const tab = await sessionTab();
  if (!s.shot || s.shot.tabId !== tab.id) throw new Error("Take a chrome_screenshot of this tab first; x and y are pixels on it.");
  const css = L.toCss(Number(x), Number(y), s.shot, await inPage("viewport", {}));
  if (!css) throw new Error("That point is outside the last screenshot.");
  const at = await inPage("point", { x: css.x, y: css.y, check_final: checkFinal });
  return { ...css, at: at.at };
}

async function pointer(tool, args) {
  if (tool === "drag") {
    const a = await pagePoint(args.from_x, args.from_y, true);
    const b = await pagePoint(args.to_x, args.to_y, false);
    await press(L.mouseDrag(a, b));
    return afterAction({ ok: true, from: a.at, to: b.at });
  }
  const p = await pagePoint(args.x, args.y, true);
  if (tool === "hover") {
    await press(L.mouseMove(p.x, p.y));
    return { ok: true, at: p.at };
  }
  await press(L.mouseClicks(p.x, p.y, !!args.double));
  return afterAction({ ok: true, clicked: p.at });
}

async function stop(tellServer) {
  const s = await loadSession();
  if (!s) return;
  s.stopped = true;
  await saveSession();
  await letGo();
  if (s.tabId) chrome.tabs.sendMessage(s.tabId, { from: "bsm-background", cmd: "bar", args: { on: false } }).catch(() => {});
  if (tellServer && ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "stopped", session: s.id }));
}

// ---- calls from the server -----------------------------------------------------------

// The tab the side panel was beside, if it still exists, is not a blocked page and its site is on the card.
async function ownTab(tabId, sites) {
  if (typeof tabId !== "number") return null;
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  return tab && L.tabInfo(tab) && L.siteAllowed(tab.url, sites) ? tab : null;
}

async function run(tool, args) {
  if (tool === "start") {
    const sites = L.cleanSites(args.sites);
    const own = await ownTab(args.tab, sites);
    session = { id: args.session, sites, tabId: own ? own.id : null, groupId: null, ownTab: !!own, opened: [], stopped: false };
    await saveSession();
    return { ok: true, sites, tab: own ? own.id : null };
  }
  const s = await loadSession();
  if (!s || s.id !== args.session) throw new Error("This Chrome session is no longer running.");
  if (s.stopped) throw new Error("The user clicked Stop. Chrome work has stopped.");
  switch (tool) {
    case "open": return open(String(args.url || ""));
    case "read": return inPage("read", { query: args.query || "" });
    case "click": return afterAction(await inPage("click", { ref: args.ref }));
    case "final_click": return afterAction(await inPage("final_click", { ref: args.ref, button_text: args.button_text }));
    case "type": {
      await inPage("type", { ref: args.ref || "", clear: !!args.clear });
      await press(L.keyStrokes(String(args.text || "")));
      return { ok: true };
    }
    case "select": return inPage("select", { ref: args.ref, value: args.value });
    case "scroll": return inPage("scroll", { direction: args.direction });
    case "key": {
      const keys = L.keyPress(String(args.key || ""));
      const checked = await inPage("key", { key: args.key });
      if (!checked.scrolled) {
        if (!keys) throw new Error("BSM AI does not press this key.");
        await press(keys);
      }
      return afterAction(checked);
    }
    case "screenshot": return screenshot();
    case "click_at": case "hover": case "drag": return pointer(tool, args);
    case "tabs": return listTabs();
    case "new_tab": return newTab(String(args.url || ""));
    case "switch_tab": return switchTab(Number(args.tab));
    case "close_tab": return closeTab(Number(args.tab));
    case "back": return history(false);
    case "forward": return history(true);
    case "add_sites": {
      s.sites = L.cleanSites(args.sites);
      await saveSession();
      return { ok: true, sites: s.sites };
    }
    case "stop": await stop(false); return { ok: true };
    default: throw new Error("Unknown action: " + tool);
  }
}

// A page the BSM AI tab opens (target=_blank) becomes the session tab and joins the group.
chrome.tabs.onCreated.addListener(async (tab) => {
  const s = await loadSession();
  if (!s || s.stopped || !s.tabId || tab.openerTabId !== s.tabId) return;
  s.tabId = tab.id;
  s.opened = [...(s.opened || []), tab.id];
  s.ownTab = false;
  if (s.groupId != null) chrome.tabs.group({ tabIds: [tab.id], groupId: s.groupId }).catch(() => {});
  await saveSession();
});

// ---- side panel and Stop bar -------------------------------------------------------------

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  (async () => {
    if (msg.type === "stop") { await stop(true); return { ok: true }; }
    if (msg.type === "status") {
      const s = await loadSession();
      const { server, key, website } = await settings();
      return { status, server, website, hasKey: !!key, active: !!(s && !s.stopped && s.tabId) };
    }
    if (msg.type === "save" && !sender.tab) { // only from the side panel, never from a page
      await chrome.storage.local.set({ server: String(msg.server || DEFAULT_SERVER).trim(), key: String(msg.key || "").trim(),
                                       website: String(msg.website || DEFAULT_WEBSITE).trim() });
      if (ws) ws.close();
      ws = null;
      await connect();
      return { ok: true };
    }
    return { ok: false };
  })().then(reply);
  return true;
});

chrome.alarms.create("bsm-keepalive", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener(() => connect());
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
// The toolbar icon opens the BSM AI chat in Chrome's side panel.
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
connect();
