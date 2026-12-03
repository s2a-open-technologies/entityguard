// Spricht mit EntityGuard.
// Eingang: { type: "sanitize", text: string }
// Ausgang: { ok: true, sanitized: string, mapping: {Platzhalter: Original} }
//          oder { ok: false, error: string }

// storage.session liegt nur im RAM und ist für Content-Skripte standardmäßig gesperrt.
// Die Seite selbst kommt auch so nicht heran (isolierte Welt der Extension).
chrome.storage.session.setAccessLevel({ accessLevel: "TRUSTED_AND_UNTRUSTED_CONTEXTS" });

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    let work;
    if (msg.type === "sanitize") {
        work = sanitize(msg.text).then(({ sanitized, mapping }) => ({ sanitized, mapping }));
    } else if (msg.type === "sanitize-document") {
        work = sanitizeDocument(msg);
    } else {
        return;
    }

    work
        .then((result) => sendResponse({ ok: true, ...result }))
        .catch((err) => sendResponse({ ok: false, error: err.message || String(err) }));

    return true; // Antwort kommt asynchron
});

// Gibt { sanitized, mapping } zurück oder wirft einen Fehler (wie `error` in Go).
async function sanitize(text) {
    const { url, apiKey } = await chrome.storage.local.get(["url", "apiKey"]);
    if (!url || !apiKey) throw new Error("URL oder API-Key fehlt (Einstellungen)");

    const res = await fetch(`${url}/api/v1/sanitize`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${apiKey}`,
        },
        body: JSON.stringify({ text, reuse_placeholders: true }),
        signal: AbortSignal.timeout(10000),
    });
    if (!res.ok) throw new Error(`EntityGuard antwortet mit HTTP ${res.status}`);

    const data = await res.json();
    return { sanitized: data.sanitized_text, mapping: data.mapping };
}

// Eingang: { name, mime, dataBase64 }. Ausgang: { mime, dataBase64 } der maskierten Datei.
// PDF -> maskiertes PDF; Bild -> maskiertes PNG (eine Seite). Fehler = nichts zurückgeben.
async function sanitizeDocument({ name, mime, dataBase64 }) {
    const { url, apiKey, docTimeout } = await chrome.storage.local.get(["url", "apiKey", "docTimeout"]);
    if (!url || !apiKey) throw new Error("URL oder API-Key fehlt (Einstellungen)");

    const isPdf = mime === "application/pdf";
    const blob = await (await fetch(`data:${mime};base64,${dataBase64}`)).blob();
    const form = new FormData();
    form.append("file", blob, name);
    form.append("output", isPdf ? "pdf" : "images");

    const res = await fetch(`${url}/api/v1/sanitize/documents`, {
        method: "POST",
        headers: { Authorization: `Bearer ${apiKey}` }, // Content-Type setzt fetch (multipart) selbst
        body: form,
        signal: AbortSignal.timeout((docTimeout || 300) * 1000),
    });
    if (!res.ok) throw new Error(`EntityGuard antwortet mit HTTP ${res.status}`);

    if (isPdf) {
        return { mime: "application/pdf", dataBase64: toBase64(await res.arrayBuffer()) };
    }
    const data = await res.json();
    const png = data.pages?.[0]?.sanitized_image_base64;
    if (!png) throw new Error("EntityGuard lieferte kein maskiertes Bild");
    return { mime: "image/png", dataBase64: png };
}

// Eingang: ArrayBuffer. Ausgang: base64-String (in Stücken, sonst läuft der Stack bei großen Dateien über).
function toBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
        binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    }
    return btoa(binary);
}
