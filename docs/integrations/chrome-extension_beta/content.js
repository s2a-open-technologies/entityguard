
const SITES = {
    "claude.ai": {
        input: '[data-testid="chat-input"]',
        send: '[data-testid="chat-input-send"]',
    },
    "chatgpt.com": {
        input: "#prompt-textarea",
        send: '[data-testid="send-button"]',
        },
    "chat.openai.com": {
        input: "#prompt-textarea",
        send: '[data-testid="send-button"]',
    },
    "webui.s2a-ot.digital": {
        input: "#chat-input",
        send: "#send-message-button",
    },
};

const site = SITES[location.hostname];
let bypass = false; // true, während die maskierte Nachricht abgesetzt wird

function getText(el) {
    return el.value !== undefined ? el.value : el.innerText;
}

function setText(el, text) {
    el.focus();
    if (el.value !== undefined) {
        // textarea: nativer Setter
        const setter = Object.getOwnPropertyDescriptor(
            HTMLTextAreaElement.prototype, "value"
        ).set;

        setter.call(el, text);
        el.dispatchEvent(new Event("input", { bubbles: true }));
    } else {
        // contenteditable
        document.execCommand("selectAll", false);
        document.execCommand("insertText", false, text);
    }
}

// Platzhalter wie [NAME_1] oder [ADRESSE/ORT_2], die schon im Text stehen
const PLACEHOLDER = /\[[^\[\]\n]{1,40}_\d+\]/g;

// Einstellungen aus den Optionen (Standard: beides an). Werden live nachgeladen.
let restoreInChat = true;
let tripwireOn = true;
chrome.storage.local.get(["restoreInChat", "tripwire"]).then((r) => {
    restoreInChat = r.restoreInChat !== false;
    tripwireOn = r.tripwire !== false;
});
chrome.storage.local.onChanged.addListener((c) => {
    if (c.restoreInChat) restoreInChat = c.restoreInChat.newValue !== false;
    if (c.tripwire) tripwireOn = c.tripwire.newValue !== false;
});

// Platzhalter -> Originalwert für alle Nachrichten dieser Browser-Sitzung.
// Liegt in chrome.storage.session (nur RAM, nur für die Extension lesbar).
let store = {};
// Aufbau in storage.session: { "claude.ai": { "[NAME_1]": "Max" }, "chatgpt.com": { ... } }.
// Jede Seite sieht nur ihren eigenen Teil, so bekommt chatgpt.com nie Werte aus claude.ai.
const ownPart = (all) => (all && typeof all[location.hostname] === "object" ? all[location.hostname] : {});
const storeLoaded = chrome.storage.session.get("mapping").then((r) => {
    store = ownPart(r.mapping);
    restoreIn(document.body);
});
chrome.storage.session.onChanged.addListener((changes) => {
    if (changes.mapping) {
        store = ownPart(changes.mapping.newValue);
        restoreIn(document.body);
    }
});

// EntityGuard nummeriert pro Anfrage neu ([NAME_1] kann in Nachricht 2 eine andere
// Person sein als in Nachricht 1). Hier werden die Nummern über alle Nachrichten eindeutig.
// Eingang: Text + mapping der Anfrage.
// Ausgang: Text mit angepassten Nummern, neuer Store, used = [[Platzhalter, Original], ...] dieser Nachricht.
function mergeMapping(text, mapping) {
    const merged = { ...store };
    const rename = {}; // alter Platzhalter -> neuer Platzhalter
    const nextNumber = (prefix) => {
        let max = 0;
        for (const key of [...Object.keys(merged), ...Object.keys(mapping)]) {
            const m = key.match(/^\[(.*)_(\d+)\]$/);
            if (m && m[1] === prefix) max = Math.max(max, Number(m[2]));
        }
        return max + 1;
    };

    for (const [ph, value] of Object.entries(mapping)) {
        const same = Object.keys(merged).find((k) => merged[k] === value && sameType(k, ph));
        if (same) {
            rename[ph] = same; // gleicher Wert wie früher: gleicher Platzhalter
        } else if (ph in merged) {
            const prefix = ph.match(/^\[(.*)_\d+\]$/)?.[1];
            if (prefix === undefined) throw new Error(`Platzhalter-Kollision: ${ph}`);
            rename[ph] = `[${prefix}_${nextNumber(prefix)}]`;
            merged[rename[ph]] = value;
        } else {
            merged[ph] = value;
        }
    }
    const out = text.replace(PLACEHOLDER, (m) => rename[m] ?? m);
    const used = Object.entries(mapping).map(([ph, value]) => [rename[ph] ?? ph, value]);
    return { out, merged, used };
}

function sameType(a, b) {
    const prefix = (k) => k.match(/^\[(.*)_\d+\]$/)?.[1];
    return prefix(a) === prefix(b);
}

// Ersetzt Platzhalter in angezeigten Texten (Antworten, eigene Nachrichten) durch die Originale.
// Das Eingabefeld bleibt unangetastet.
function restoreNode(node) {
    if (!restoreInChat) return;
    if (node.parentElement?.closest('[contenteditable="true"], textarea, script, style')) return;
    const text = node.nodeValue;
    const restored = text.replace(PLACEHOLDER, (m) => store[m] ?? m);
    if (restored !== text) node.nodeValue = restored;
}

function restoreIn(root) {
    if (!restoreInChat || !root || Object.keys(store).length === 0) return;
    if (root.nodeType === Node.TEXT_NODE) return restoreNode(root);
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) restoreNode(walker.currentNode);
}

new MutationObserver((mutations) => {
    for (const m of mutations) {
        if (m.type === "characterData") restoreNode(m.target);
        else m.addedNodes.forEach(restoreIn);
    }
}).observe(document.documentElement, { childList: true, subtree: true, characterData: true });

// Eingang: Text. Ausgang: Text mit buchstabenfreien Markern + Liste der geparkten Platzhalter.
// So maskiert EntityGuard bereits vorhandene Platzhalter nicht ein zweites Mal.
function parkPlaceholders(text) {
    const parked = [];
    const out = text.replace(PLACEHOLDER, (m) => {
        parked.push(m);
        return `=====#${parked.length - 1}=====`;
    });
    return { out, parked };
}

// Eingang: maskierter Text + geparkte Platzhalter. Ausgang: Text mit wieder eingesetzten Platzhaltern.
function restorePlaceholders(text, parked) {
    return text.replace(/=====#(\d+)=====/g, (_, i) => parked[Number(i)]);
}

// Kleines Einblendfenster unten rechts: zeigt, was in dieser Nachricht maskiert wurde.
// Closed Shadow DOM: Seiten-CSS stört nicht, Seiten-JS kann den Klartext darin nicht auslesen.
// Favicon von EntityGuard (48 px) als Data-URL: kein web_accessible_resource nötig,
// die Seite kann die Extension so nicht anhand der Datei erkennen.
const ICON = "data:image/png;base64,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";
const TOAST_MS = 20000;

let toastHost = null;
let toastTimer = null;

// Eingang: Titel, Zeilen [{ code, text }], Art ("ok" | "error" | "busy").
// Ausgang: Fenster im DOM. "busy" bleibt stehen, bis es ersetzt wird, sonst weg nach 20 s.
function showToast(titleText, rows = [], kind = "ok") {
    toastHost?.remove();
    clearTimeout(toastTimer);

    const color = kind === "error" ? "#b91c1c" : "#16a34a";
    toastHost = document.createElement("div");
    const root = toastHost.attachShadow({ mode: "closed" });

    const box = document.createElement("div");
    box.style.cssText =
        "position:fixed;right:20px;top:20px;z-index:2147483647;width:420px;max-width:calc(100vw - 40px);" +
        `background:#fff;color:#111;border:2px solid ${color};border-radius:12px;` +
        "box-shadow:0 8px 28px rgba(0,0,0,.3);padding:16px 18px;font:15px/1.45 system-ui,sans-serif;cursor:pointer";

    const head = document.createElement("div");
    head.style.cssText = "display:flex;align-items:center;gap:10px;margin-bottom:8px";
    const img = document.createElement("img");
    img.src = ICON;
    img.style.cssText = "width:28px;height:28px";
    const title = document.createElement("div");
    title.style.cssText = `font-weight:600;font-size:16px;color:${color}`;
    title.textContent = titleText;
    head.append(img, title);
    box.append(head);

    for (const { code, text } of rows) {
        const row = document.createElement("div");
        row.style.cssText = "word-break:break-word;padding:2px 0";
        if (code) {
            const c = document.createElement("code");
            c.style.color = color;
            c.textContent = code;
            row.append(c, " ");
        }
        row.append(text); // textContent-Semantik: kein HTML aus dem Chat
        box.append(row);
    }

    box.addEventListener("click", () => toastHost?.remove());
    root.append(box);
    document.documentElement.append(toastHost);
    if (kind !== "busy") toastTimer = setTimeout(() => toastHost?.remove(), TOAST_MS);
}

async function maskAndSend() {
  const input = document.querySelector(site.input);
  const text = input && getText(input).trim();
  if (!text) return;

  const { out, parked } = parkPlaceholders(text);
  const res = await chrome.runtime.sendMessage({ type: "sanitize", text: out });
  if (!res || !res.ok) {
    alert(`EntityGuard: Nachricht NICHT gesendet.\n${res ? res.error : "keine Antwort"}`);
    return; // fail-closed
  }

  // fail-closed: jeder geparkte Marker muss unverändert zurückgekommen sein
  const markers = out.match(/=====#\d+=====/g) || [];
  if (!markers.every((m) => res.sanitized.includes(m))) {
    alert("EntityGuard: Nachricht NICHT gesendet.\nPlatzhalter-Marker wurden verändert.");
    return;
  }

  let merged;
  let outText;
  let used;
  try {
    ({ out: outText, merged, used } = mergeMapping(res.sanitized, res.mapping));
  } catch (e) {
    alert(`EntityGuard: Nachricht NICHT gesendet.\n${e.message}`);
    return; // fail-closed
  }
  const all = (await chrome.storage.session.get("mapping")).mapping || {};
  store = merged; // sofort scharf für die Anfragen-Sicherung, nicht erst nach dem Storage-Event
  await chrome.storage.session.set({ mapping: { ...all, [location.hostname]: merged } });
  showToast(
    used.length ? `EntityGuard: ${used.length} Wert(e) maskiert` : "EntityGuard: nichts Sensibles gefunden",
    used.map(([platzhalter, wert]) => ({ code: platzhalter, text: `← ${wert}` })),
  );

  setText(input, restorePlaceholders(outText, parked));
  setTimeout(() => {
    bypass = true;
    document.querySelector(site.send)?.click();
    bypass = false;
  }, 100); // der Button wird erst nach dem Input-Event aktiv
}

if (site) {
  // Enter (ohne Shift) im Eingabefeld
  document.addEventListener("keydown", (e) => {
    if (bypass || e.key !== "Enter" || e.shiftKey || e.isComposing) return;
    if (!e.target.matches?.(site.input) && !e.target.closest?.(site.input)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    maskAndSend();
  }, true);

  // Klick auf den Senden-Button
  document.addEventListener("click", (e) => {
    if (bypass || !e.target.closest?.(site.send)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    maskAndSend();
  }, true);
}

// ---------------------------------------------------------------------------
// Dateien (PDF, Bilder): vor dem Anhängen über EntityGuard maskieren.
// Gilt für alle drei Wege: Dateiauswahl, Drag & Drop, Einfügen (Strg+V).
// ---------------------------------------------------------------------------
const DOC_TYPES = ["application/pdf", "image/png", "image/jpeg", "image/webp"];
const DOC_MAX_BYTES = 30 * 1024 * 1024; // Nachrichten zwischen Content-Skript und Service Worker sind auf ~64 MB begrenzt (base64)
let fileBypass = false; // true, während wir die maskierten Dateien selbst einspeisen

// Eingang: File. Ausgang: reiner base64-String (ohne "data:...,"-Präfix).
function fileToBase64(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(",")[1]);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
    });
}

function base64ToFile(b64, mime, name) {
    const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
    return new File([bytes], name, { type: mime });
}

// Eingang: File[]. Ausgang: maskierte File[] (oder die Originale bei docMode "off").
// Wirft bei jedem Problem: dann wird nichts angehängt (fail-closed).
async function maskFiles(files) {
    const { docMode = "redact" } = await chrome.storage.local.get("docMode");
    if (docMode === "off") return files;
    if (docMode === "block") throw new Error("Datei-Uploads sind in den Einstellungen gesperrt.");

    const masked = [];
    for (const f of files) {
        if (!DOC_TYPES.includes(f.type)) {
            throw new Error(`„${f.name}“: Dateityp ${f.type || "unbekannt"} wird nicht unterstützt (nur PDF, PNG, JPEG, WebP).`);
        }
        if (f.size > DOC_MAX_BYTES) {
            throw new Error(`„${f.name}“ ist größer als ${DOC_MAX_BYTES / 1024 / 1024} MB.`);
        }
        showToast(`EntityGuard: maskiere „${f.name}“ …`, [], "busy");
        const res = await chrome.runtime.sendMessage({
            type: "sanitize-document",
            name: f.name,
            mime: f.type,
            dataBase64: await fileToBase64(f),
        });
        if (!res || !res.ok) throw new Error(`„${f.name}“: ${res ? res.error : "keine Antwort"}`);

        const ext = res.mime === "application/pdf" ? "pdf" : "png";
        masked.push(base64ToFile(res.dataBase64, res.mime, `${f.name.replace(/\.[^.]+$/, "")}-maskiert.${ext}`));
    }
    return masked;
}

// Eingang: Originaldateien, deliver(maskierteDateien) speist sie ein, abort() räumt bei Fehlern auf.
async function handleFiles(files, deliver, abort) {
    try {
        const masked = await maskFiles(files);
        deliver(masked);
        showToast(
            `EntityGuard: ${masked.length} Datei(en) maskiert`,
            files.map((f, i) => ({ code: f.name, text: `→ ${masked[i].name}` })),
        );
    } catch (e) {
        abort?.();
        showToast("EntityGuard: Datei NICHT angehängt", [{ code: "", text: e.message }], "error");
    }
}

function toDataTransfer(files) {
    const dt = new DataTransfer();
    files.forEach((f) => dt.items.add(f));
    return dt;
}

if (site) {
    // Dateiauswahl (Büroklammer-Button): change/input der versteckten <input type=file>
    for (const type of ["input", "change"]) {
        document.addEventListener(type, (e) => {
            const input = e.target;
            if (fileBypass || !(input instanceof HTMLInputElement) || input.type !== "file") return;
            if (!input.files.length) return;
            e.stopImmediatePropagation();
            if (type === "input") return; // verarbeitet wird einmal, beim change
            handleFiles(
                [...input.files],
                (masked) => {
                    input.files = toDataTransfer(masked).files;
                    fileBypass = true;
                    input.dispatchEvent(new Event("input", { bubbles: true }));
                    input.dispatchEvent(new Event("change", { bubbles: true }));
                    fileBypass = false;
                },
                () => { input.value = ""; },
            );
        }, true);
    }

    // Drag & Drop auf das Chatfenster
    document.addEventListener("drop", (e) => {
        if (fileBypass || !e.dataTransfer?.files?.length) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        const { target, clientX, clientY } = e;
        handleFiles([...e.dataTransfer.files], (masked) => {
            fileBypass = true;
            target.dispatchEvent(new DragEvent("drop", {
                bubbles: true, cancelable: true, clientX, clientY, dataTransfer: toDataTransfer(masked),
            }));
            fileBypass = false;
        });
    }, true);

    // Einfügen (Strg+V), z. B. Screenshots. Reiner Text hat keine Dateien und bleibt unberührt.
    document.addEventListener("paste", (e) => {
        if (fileBypass || !e.clipboardData?.files?.length) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        const target = e.target;
        handleFiles([...e.clipboardData.files], (masked) => {
            fileBypass = true;
            target.dispatchEvent(new ClipboardEvent("paste", {
                bubbles: true, cancelable: true, clipboardData: toDataTransfer(masked),
            }));
            fileBypass = false;
        });
    }, true);
}


// ---------------------------------------------------------------------------
// Sicherung gegen Klartext in ausgehenden Anfragen (Gegenstück zu tripwire.js)
// ---------------------------------------------------------------------------
// Eingang: Text einer ausgehenden Anfrage. Ausgang: Platzhalter des ersten gefundenen
// Klartextwerts oder null. Werte unter 4 Zeichen werden ignoriert (zu viele Fehlalarme).
function findLeak(text) {
    for (const [platzhalter, wert] of Object.entries(store)) {
        if (typeof wert !== "string" || wert.length < 4) continue;
        const varianten = [wert, JSON.stringify(wert).slice(1, -1), encodeURIComponent(wert)];
        if (varianten.some((v) => text.includes(v))) return platzhalter;
    }
    return null;
}

// Privater Kanal zu tripwire.js: Ein MessageChannel statt window.postMessage, damit Skripte der
// Seite die Prüfung nicht selbst anfragen können (sonst könnten sie Klartextwerte erraten:
// "enthält dieser Text einen bekannten Wert?"). tripwire.js nimmt den Port als Erstes entgegen
// und stoppt das Event; beide Skripte laufen bei document_start vor den Seitenskripten.
const channel = new MessageChannel();
channel.port1.onmessage = async (e) => {
    const { id, text } = e.data;
    await storeLoaded;
    const hit = tripwireOn && typeof text === "string" ? findLeak(text) : null;
    if (hit) {
        showToast(
            "EntityGuard: Anfrage mit Klartext blockiert",
            [{ code: hit, text: "kam unmaskiert im Request vor. Nachricht bitte neu im Hauptfeld schreiben." }],
            "error",
        );
    }
    channel.port1.postMessage({ id, hit: Boolean(hit) }); // nur ja/nein, nie Platzhalter oder Wert
};
window.postMessage({ channel: "entityguard-tripwire-handshake" }, "*", [channel.port2]);
