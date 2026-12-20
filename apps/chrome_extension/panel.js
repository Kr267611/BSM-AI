// BSM AI side panel: the website's chat in a frame, plus status, Stop and settings (they were the popup).
// It tells the chat which tab is open beside it; blocked pages (bank, payment, account ...) are sent as null.
const L = globalThis.BSM_LIB;
const $ = (id) => document.getElementById(id);
const frame = $("chat");
let website = "";
let windowId = null;
let pairing = null; // {timer} while waiting for the chat to hand over a key
let pairProblem = ""; // why the last "Connect this Chrome" failed, shown beside the button until the next try
const PAIR_WAIT_MS = 15000;
const PAIR_NOTE = "Connect once and BSM AI can work in this Chrome.";
const NO_ANSWER = "The chat did not answer. Click ⟳, sign in with Google in the chat, then try again.";

function origin() {
  try { return new URL(website).origin; } catch (e) { return ""; }
}

function loadChat() {
  frame.src = website + "/?panel=1";
}

async function refresh() {
  const s = await chrome.runtime.sendMessage({ type: "status" });
  if (!pairing) $("status").textContent = s.status;
  $("dot").classList.toggle("on", s.status.startsWith("Connected"));
  $("server").value = $("server").value || s.server;
  $("key").placeholder = s.hasKey ? "A key is saved (enter a new one to change it)" : "bsmcr_…";
  $("stop").classList.toggle("hidden", !s.active);
  if (!pairing) $("pair").classList.toggle("hidden", !pairProblem && !L.needsPairing(s.status, s.hasKey));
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

// Ends a "Connect this Chrome" attempt; a reason it failed stays beside the button until the next try.
function endPairing(problem) {
  clearTimeout(pairing?.timer);
  pairing = null;
  pairProblem = problem || "";
  $("connect").disabled = $("again").disabled = false;
  $("pairnote").textContent = pairProblem || PAIR_NOTE;
  refresh();
}

// The chat below is signed in: it makes a key for this person and hands it only to this extension.
async function savePairedKey(key) {
  const s = await chrome.runtime.sendMessage({ type: "status" });
  await chrome.runtime.sendMessage({ type: "save", server: s.server, website: s.website, key });
  endPairing();
}

// The chat says it is ready (its listener is in place) after every load: answer with the open tab.
// It also answers "Connect this Chrome" with a key, or with why it could not make one.
window.addEventListener("message", (e) => {
  if (e.source !== frame.contentWindow || e.origin !== origin()) return;
  if (e.data?.type === "bsm-ready") return sendTab();
  const answer = pairing && L.pairAnswer(e.data, e.origin, website);
  if (!answer) return;
  if (answer.key) savePairedKey(answer.key);
  else endPairing(answer.error);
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
// "Connect this Chrome": at the top when there is no usable key, and in settings to change the account.
function startPairing() {
  if (pairing || !origin() || !frame.contentWindow) return;
  $("connect").disabled = $("again").disabled = true;
  $("pair").classList.remove("hidden");
  $("pairnote").textContent = PAIR_NOTE;
  $("status").textContent = "Connecting this Chrome…";
  pairing = { timer: setTimeout(() => endPairing(NO_ANSWER), PAIR_WAIT_MS) };
  frame.contentWindow.postMessage({ type: "bsm-pair" }, origin());
}
$("connect").addEventListener("click", startPairing);
$("again").addEventListener("click", startPairing);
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
