// BSM AI extension popup: key, server, status and Stop.
const $ = (id) => document.getElementById(id);

async function refresh() {
  const s = await chrome.runtime.sendMessage({ type: "status" });
  $("status").textContent = s.status;
  $("server").value = s.server;
  $("key").placeholder = s.hasKey ? "Key daali hui hai (badalni ho to nayi daalo)" : "bsmcr_…";
  $("stop").classList.toggle("hidden", !s.active);
}

$("save").addEventListener("click", async () => {
  const current = await chrome.runtime.sendMessage({ type: "status" });
  const key = $("key").value.trim();
  if (!key && !current.hasKey) return ($("status").textContent = "Pehle key daalo.");
  const stored = await chrome.storage.local.get("key");
  await chrome.runtime.sendMessage({ type: "save", server: $("server").value, key: key || stored.key });
  $("key").value = "";
  setTimeout(refresh, 1500);
});

$("stop").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: "stop" });
  refresh();
});

refresh();
setInterval(refresh, 3000);
