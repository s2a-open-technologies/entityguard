// Läuft im Kontext der Chat-Seite (world: "MAIN"), damit fetch/XHR der Seite erreichbar sind.
// Sicherung gegen Klartext: Jede ausgehende Anfrage mit Body wird vorher vom Content-Skript
// (isolierte Welt) auf bekannte Klartextwerte geprüft. Treffer = Anfrage wird abgebrochen.
// Die Prüfung läuft über einen privaten MessageChannel, den Seitenskripte nicht erreichen,
// und antwortet nur mit ja/nein.
// Grenze: Eine Seite, die dieses Skript gezielt aushebeln will, kann das. Es fängt Versehen ab
// (z. B. "Nachricht bearbeiten" oder neue Sendewege), keinen böswilligen Anbieter.
(() => {
    const pending = new Map(); // id -> resolve
    let nextId = 0;
    let port = null; // privater Kanal zum Content-Skript; erst damit ist die Sicherung scharf

    // Der Handshake kommt vom Content-Skript (document_start, vor allen Seitenskripten).
    // Capture + stopImmediatePropagation: später registrierte Seitenskripte sehen ihn nicht.
    window.addEventListener("message", (e) => {
        if (port || e.source !== window || e.data?.channel !== "entityguard-tripwire-handshake" || !e.ports[0]) return;
        e.stopImmediatePropagation();
        port = e.ports[0];
        port.onmessage = (m) => {
            pending.get(m.data.id)?.(m.data.hit);
            pending.delete(m.data.id);
        };
    }, true);

    // Eingang: Text. Ausgang: Promise auf true (enthält Klartext) oder false.
    // Antwortet das Content-Skript nicht (z. B. Extension neu geladen): blockieren (fail-closed).
    function check(text) {
        if (!port || !text) return Promise.resolve(false);
        return new Promise((resolve) => {
            const id = ++nextId;
            const timer = setTimeout(() => {
                pending.delete(id);
                resolve(true);
            }, 3000);
            pending.set(id, (hit) => {
                clearTimeout(timer);
                resolve(hit);
            });
            port.postMessage({ id, text });
        });
    }

    // Eingang: beliebiger fetch/XHR-Body. Ausgang: lesbarer Text ("" bei Streams und großen Binärdaten).
    async function bodyText(body) {
        if (typeof body === "string") return body;
        if (body instanceof URLSearchParams) return body.toString();
        if (body instanceof FormData) {
            return [...body.entries()]
                .filter(([, v]) => typeof v === "string")
                .map(([k, v]) => `${k}=${v}`)
                .join("\n");
        }
        if (body instanceof Blob) return body.size < 5e6 ? await body.text() : "";
        if (body instanceof ArrayBuffer) body = new Uint8Array(body);
        if (ArrayBuffer.isView(body) && body.byteLength < 5e6) return new TextDecoder().decode(body);
        return "";
    }

    const origFetch = window.fetch;
    window.fetch = async function (input, init) {
        if (port) {
            let text = "";
            if (init?.body !== undefined) {
                text = await bodyText(init.body);
            } else if (input instanceof Request && !["GET", "HEAD"].includes(input.method)) {
                text = await input.clone().text().catch(() => "");
            }
            const hit = await check(text);
            if (hit) throw new TypeError("EntityGuard: Anfrage blockiert (Klartext erkannt)");
        }
        return origFetch.call(this, input, init);
    };

    const origSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.send = function (body) {
        if (!port) return origSend.call(this, body);
        bodyText(body)
            .then(check)
            .then((hit) => {
                if (hit) {
                    this.abort();
                    this.dispatchEvent(new ProgressEvent("error"));
                } else {
                    origSend.call(this, body);
                }
            });
    };
})();
