// Läuft im Kontext der Chat-Seite (world: "MAIN"), damit fetch/XHR der Seite erreichbar sind.
// Sicherung gegen Klartext: Jede ausgehende Anfrage mit Body wird vorher vom Content-Skript
// (isolierte Welt) auf bekannte Klartextwerte geprüft. Treffer = Anfrage wird abgebrochen.
// Der Body stammt von der Seite selbst, über postMessage wird also nichts Neues preisgegeben.
// Grenze: Eine Seite, die dieses Skript gezielt aushebeln will, kann das. Es fängt Versehen ab
// (z. B. "Nachricht bearbeiten" oder neue Sendewege), keinen böswilligen Anbieter.
(() => {
    const CH = "entityguard-tripwire";
    const pending = new Map(); // id -> resolve
    let nextId = 0;
    let ready = false; // erst scharf, wenn das Content-Skript sich gemeldet hat

    window.addEventListener("message", (e) => {
        if (e.source !== window || !e.data) return;
        if (e.data.channel === `${CH}-ready`) ready = true;
        if (e.data.channel === `${CH}-reply`) {
            pending.get(e.data.id)?.(e.data.hit);
            pending.delete(e.data.id);
        }
    });

    // Eingang: Text. Ausgang: Promise auf den Platzhalter des Treffers oder null.
    // Antwortet das Content-Skript nicht (z. B. Extension neu geladen): blockieren (fail-closed).
    function check(text) {
        if (!ready || !text) return Promise.resolve(null);
        return new Promise((resolve) => {
            const id = ++nextId;
            const timer = setTimeout(() => {
                pending.delete(id);
                resolve("keine Antwort der Extension");
            }, 3000);
            pending.set(id, (hit) => {
                clearTimeout(timer);
                resolve(hit);
            });
            window.postMessage({ channel: `${CH}-check`, id, text }, "*");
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
        if (ready) {
            let text = "";
            if (init?.body !== undefined) {
                text = await bodyText(init.body);
            } else if (input instanceof Request && !["GET", "HEAD"].includes(input.method)) {
                text = await input.clone().text().catch(() => "");
            }
            const hit = await check(text);
            if (hit) throw new TypeError(`EntityGuard: Anfrage blockiert (${hit})`);
        }
        return origFetch.call(this, input, init);
    };

    const origSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.send = function (body) {
        if (!ready) return origSend.call(this, body);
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
