const $ = (id) => document.getElementById(id);

// Eingang: gespeicherte Werte. Ausgang: gefüllte Formularfelder (mit Standardwerten).
chrome.storage.local.get(["url", "apiKey", "docMode", "docTimeout", "tripwire", "restoreInChat"]).then((s) => {
    $("url").value = s.url || "http://localhost:9500";
    $("apiKey").value = s.apiKey || "";
    $("docMode").value = s.docMode || "redact";
    $("docTimeout").value = s.docTimeout || 300;
    $("tripwire").checked = s.tripwire !== false;
    $("restoreInChat").checked = s.restoreInChat !== false;
});

$("save").addEventListener("click", async () => {
    await chrome.storage.local.set({
        url: $("url").value.replace(/\/$/, ""),
        apiKey: $("apiKey").value,
        docMode: $("docMode").value,
        docTimeout: Number($("docTimeout").value) || 300,
        tripwire: $("tripwire").checked,
        restoreInChat: $("restoreInChat").checked,
    });
    $("status").textContent = "Gespeichert.";
});

$("test").addEventListener("click", async () => {
    try {
        const res = await fetch(`${$("url").value}/health`);
        $("status").textContent = res.ok ? "Erreichbar." : `HTTP ${res.status}`;
    } catch (e) {
        $("status").textContent = `Nicht erreichbar: ${e}`;
    }
});
