// BSM AI side panel: the website's chat in a frame, plus status, Stop and settings (they were the popup).
// It tells the chat which tab is open beside it; blocked pages (bank, payment, account ...) are sent as null.
const L = globalThis.BSM_LIB;
const $ = (id) => document.getElementById(id);
const frame = $("chat");
let website = "";
let windowId = null;

function origin() {
  try { return new URL(website).origin; } catch (e) { return ""; }
}

function loadChat() {
  frame.src = website + "/?panel=1";
}

async function refresh() {
  const s = await chrome.runtime.sendMessage({ type: "status" });
  $("status").textContent = s.status;
  $("dot").classList.toggle("on", s.status.startsWith("Connected"));
  $("server").value = $("server").value || s.server;
  $("key").placeholder = s.hasKey ? "A key is saved (enter a new one to change it)" : "bsmcr_…";
  $("stop").classList.toggle("hidden", !s.active);
  if (s.website !== website) {
    website = s.website;
    $("website").value = website;
    loadChat();
  }
}

async function sendTab() {
  if (!origin() || windowId == null) return;
  const [tab] = await chrome.tabs.query({ active: true, windowId });
  frame.contentWindow?.postMessage({ type: "bsm-tab", tab: L.tabInfo(tab) }, origin());
}

// The chat says it is ready (its listener is in place) after every load: answer with the open tab.
window.addEventListener("message", (e) => {
  if (e.source === frame.contentWindow && e.origin === origin() && e.data?.type === "bsm-ready") sendTab();
});
frame.addEventListener("load", sendTab);
chrome.tabs.onActivated.addListener((info) => info.windowId === windowId && sendTab());
chrome.tabs.onUpdated.addListener((id, info, tab) => {
  if (tab.active && tab.windowId === windowId && (info.url || info.title || info.status === "complete")) sendTab();
});

$("gear").addEventListener("click", () => {
  const open = $("settings").classList.toggle("hidden") === false;
  $("gear").setAttribute("aria-expanded", String(open));
});
$("reload").addEventListener("click", loadChat);
$("stop").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: "stop" });
  refresh();
});
$("save").addEventListener("click", async () => {
  const current = await chrome.runtime.sendMessage({ type: "status" });
  const key = $("key").value.trim();
  if (!key && !current.hasKey) return ($("status").textContent = "Enter a key first.");
  const stored = await chrome.storage.local.get("key");
  await chrome.runtime.sendMessage({ type: "save", server: $("server").value, website: $("website").value,
                                     key: key || stored.key });
  $("key").value = "";
  setTimeout(refresh, 1500);
});

chrome.windows.getCurrent().then((w) => { windowId = w.id; sendTab(); });
refresh();
setInterval(refresh, 3000);
