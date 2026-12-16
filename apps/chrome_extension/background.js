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
let status = "Juda nahi";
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
  if (!key) return setStatus("Key nahi daali (BSM AI ke Connectors page se lo)");
  const url = server.replace(/^http/, "ws") + "/api/chrome/connect";
  setStatus("Jud raha hai…");
  const sock = new WebSocket(url);
  ws = sock;
  welcomed = false;
  let bye = null; // what the server said before closing, if anything
  let waitTimer = null;
  sock.onopen = () => {
    const brand = (navigator.userAgentData?.brands || []).find((b) => /Chrome|Edge/.test(b.brand));
    sock.send(JSON.stringify({ type: "hello", key, version: VERSION,
                               browser: brand ? `${brand.brand} ${brand.version}` : "Chrome" }));
    setStatus("Key jaanch raha hai…");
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
    setStatus(bye ? bye.status : "Juda nahi (dobara koshish ho rahi hai)");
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
  if (!s || !s.tabId) throw new Error("BSM AI ka tab khula nahi hai: pehle chrome_open se site kholo.");
  try {
    return await chrome.tabs.get(s.tabId);
  } catch (e) {
    s.tabId = null;
    await saveSession();
    throw new Error("BSM AI ka tab band ho gaya. chrome_open se dobara kholo.");
  }
}

// The tab may have moved on (a clicked link, a redirect): act only on a page of an approved, unblocked site.
async function checkPage(tab) {
  const s = await loadSession();
  if (L.isBlocked(tab.url || "")) throw new Error("Is page pe BSM AI kaam nahi karta (bank, payment, account ya BSM AI).");
  if (!L.siteAllowed(tab.url || "", s.sites))
    throw new Error(`Tab ab ${L.hostOf(tab.url) || "anjaan page"} pe hai, jo approval card mein nahi tha. chrome_open se approved site pe wapas jao ya nayi approval lo.`);
}

async function inPage(cmd, args) {
  const tab = await sessionTab();
  await checkPage(tab);
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["lib.js", "content.js"] });
  const out = await chrome.tabs.sendMessage(tab.id, { from: "bsm-background", cmd, args });
  if (!out || !out.ok) throw new Error((out && out.error) || "Page ne jawab nahi diya.");
  return out.result;
}

async function afterAction(result) {
  const tab = await sessionTab();
  await new Promise((r) => setTimeout(r, 600)); // a click may start loading a page
  await waitForLoad(tab.id);
  const now = await chrome.tabs.get(tab.id);
  return { ...result, url: now.url, title: now.title };
}

async function open(url) {
  const s = await loadSession();
  if (L.isBlocked(url)) throw new Error("Ye site BSM AI nahi kholta (bank, payment, account ya BSM AI).");
  if (!L.siteAllowed(url, s.sites)) throw new Error("Ye site approval card mein nahi thi.");
  let tabId = s.tabId;
  if (tabId && s.ownTab) {
    // The person's own tab: opening the page it is already on would reload it and wipe what they typed.
    const now = await chrome.tabs.get(tabId).catch(() => null);
    if (now && L.sameAddress(now.url, url)) return inPage("read", {});
  }
  if (tabId) {
    try { await chrome.tabs.update(tabId, { url, active: true }); } catch (e) { tabId = null; }
  }
  if (!tabId) {
    const tab = await chrome.tabs.create({ url, active: true });
    tabId = tab.id;
    const groupId = await chrome.tabs.group({ tabIds: [tabId] });
    await chrome.tabGroups.update(groupId, { title: "BSM AI", color: "blue" });
    s.groupId = groupId;
  }
  s.tabId = tabId;
  await saveSession();
  await waitForLoad(tabId);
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
  return { image: dataUrl.split(",")[1], thumb: String(thumb).split(",")[1], width: bmp.width, height: bmp.height, url: tab.url };
}

async function stop(tellServer) {
  const s = await loadSession();
  if (!s) return;
  s.stopped = true;
  await saveSession();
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
    const sites = (args.sites || []).filter((h) => !L.isBlocked("https://" + h));
    const own = await ownTab(args.tab, sites);
    session = { id: args.session, sites, tabId: own ? own.id : null, groupId: null, ownTab: !!own, stopped: false };
    await saveSession();
    return { ok: true, sites, tab: own ? own.id : null };
  }
  const s = await loadSession();
  if (!s || s.id !== args.session) throw new Error("Ye Chrome session ab chalu nahi hai.");
  if (s.stopped) throw new Error("User ne Stop dabaya. Chrome ka kaam band hai.");
  switch (tool) {
    case "open": return open(String(args.url || ""));
    case "read": return inPage("read", { query: args.query || "" });
    case "click": return afterAction(await inPage("click", { ref: args.ref }));
    case "final_click": return afterAction(await inPage("final_click", { ref: args.ref, button_text: args.button_text }));
    case "type": return inPage("type", { ref: args.ref, text: args.text, clear: !!args.clear });
    case "select": return inPage("select", { ref: args.ref, value: args.value });
    case "scroll": return inPage("scroll", { direction: args.direction });
    case "key": return afterAction(await inPage("key", { key: args.key }));
    case "screenshot": return screenshot();
    case "stop": await stop(false); return { ok: true };
    default: throw new Error("Anjaan kaam: " + tool);
  }
}

// A page the BSM AI tab opens (target=_blank) becomes the session tab and joins the group.
chrome.tabs.onCreated.addListener(async (tab) => {
  const s = await loadSession();
  if (!s || s.stopped || !s.tabId || tab.openerTabId !== s.tabId) return;
  s.tabId = tab.id;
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
