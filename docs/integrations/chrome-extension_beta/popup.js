const tabelle = document.getElementById("tabelle");
const leer = document.getElementById("leer");

// Eingang: { "claude.ai": { "[NAME_1]": "Max Mustermann" }, ... }. Ausgang: Tabelle je Seite.
function render(mapping) {
    tabelle.replaceChildren();
    let anzahl = 0;
    for (const [host, werte] of Object.entries(mapping || {})) {
        if (typeof werte !== "object") continue;
        const kopf = document.createElement("tr");
        const th = document.createElement("th");
        th.colSpan = 2;
        th.textContent = host;
        kopf.append(th);
        tabelle.append(kopf);
        for (const [platzhalter, wert] of Object.entries(werte)) {
            anzahl++;
            const tr = document.createElement("tr");
            for (const text of [platzhalter, wert]) {
                const td = document.createElement("td");
                td.textContent = text; // textContent statt innerHTML: keine HTML-Injektion
                tr.append(td);
            }
            tabelle.append(tr);
        }
    }
    leer.hidden = anzahl > 0;
}

chrome.storage.session.get("mapping").then((r) => render(r.mapping));
chrome.storage.session.onChanged.addListener((changes) => {
    if (changes.mapping) render(changes.mapping.newValue);
});

document.getElementById("clear").addEventListener("click", () => {
    chrome.storage.session.set({ mapping: {} });
});
