# OpenWebUI-Filter (Text + Bilder)

Fertiger Filter für OpenWebUI. Er maskiert den ganzen Chat-Kontext in einem
Aufruf und behandelt zusätzlich Bilder über `/api/v1/sanitize/documents`.

## Installation

1. In OpenWebUI: **Settings → Functions → + Add Function → Create a new function**.
2. Inhalt von [`entityguard_filter.py`](entityguard_filter.py) einfügen und speichern.
3. Filter global oder pro Modell aktivieren.
4. Valves konfigurieren:

| Valve | Beschreibung | Beispiel |
|-------|--------------|----------|
| `api_url` | Text-Endpunkt | `http://entityguard:9500/api/v1/sanitize` |
| `documents_api_url` | Dokument-Endpunkt (für Bilder, Multipart-Upload) | `http://entityguard:9500/api/v1/sanitize/documents` |
| `api_key` | API-Key aus EntityGuard | `eg_…` |
| `image_mode` | `block` (fail-closed) oder `redact` | `redact` für Bild-Chats |
| `timeout` | Text-Timeout in Sekunden | `5` |
| `image_timeout` | OCR-Timeout in Sekunden | `30` |
| `restore_mapping` | Platzhalter in der Antwort zurücksetzen | `true` |

## Verhalten

- **Text:** alle Textteile des Verlaufs werden mit `=====#N=====` verbunden,
  gemeinsam maskiert und anschließend wieder aufgeteilt.
- **Bilder:** `image_mode=block` bricht die Anfrage ab, sobald ein Bild
  enthalten ist. `image_mode=redact` schickt das Bild an EntityGuard, ersetzt
  es durch das redigierte PNG und zeigt es dem LLM nur geschwärzt.
- **Fail-Closed:** Dienst nicht erreichbar, ungültiger Key, OCR-Fehler,
  Timeout oder veränderte Trennmarken stoppen die Anfrage.
- Externe `http(s)`-Bild-URLs werden nicht abgerufen (SSRF-Schutz).

## `api_url` je Umgebung

| Szenario | `api_url` |
|----------|-----------|
| OpenWebUI läuft lokal (nicht in Docker) | `http://localhost:9500/api/v1/sanitize` |
| OpenWebUI in Docker, gleiches Netzwerk | `http://entityguard:9500/api/v1/sanitize` |
| OpenWebUI in Docker, anderes Netzwerk | `http://host.docker.internal:9500/api/v1/sanitize` |

`documents_api_url` entsprechend mit `/api/v1/sanitize/documents`. Den `api_key`
erzeugst du im Admin-UI unter **API-Schlüssel** (Klartext nur einmal sichtbar);
ohne aktiven Schlüssel antwortet die API mit 401.

## Aktivierung

- **Global:** Settings → Functions → Zahnrad am Filter → *Global* aktivieren.
- **Pro Modell:** Settings → Models → Modell bearbeiten → Filter auswählen und
  Valves für dieses Modell setzen (für jedes Modell wiederholen).

## Rückübersetzung (`restore_mapping`)

Das LLM sieht nur Platzhalter (`[NAME_1]`). Mit `restore_mapping=true` setzt
`outlet()` sie in der Antwort anhand des `mapping` wieder auf die Originalwerte;
das LLM bekommt die Klardaten nie zu sehen. Grenzen:

- `outlet()` läuft nicht für `/api/chat/completed` (dort fehlt das `mapping`).
- Das `mapping` gilt nur für die aktuelle Anfrage; der Filter maskiert deshalb
  den ganzen Verlauf in einem Aufruf.
- Die Rückübersetzung ist rein clientseitig und betrifft nur die Ausgabe.

## Grenzen der Bildverarbeitung

OCR erfasst nur gedruckten Text. Handschrift, schlechte Scans, Gesichter, Logos
und Diagramme werden nicht erkannt; die Standardeinstellung schwärzt die ganze
OCR-Zeile eines Treffers. Für strenge Vorgaben ist `image_mode=block` sicherer.
Die OCR-Einstellungen stehen im Admin unter **Bild-OCR**
(`ENTITYGUARD_OCR_*` überschreibt sie für Headless-Container).

## Fehlerbehebung

- **Filter läuft nicht:** Ist er global oder am Modell aktiviert? OpenWebUI-Logs prüfen.
- **Connection refused / Timeout:** Läuft EntityGuard (`http://localhost:9500/health`)?
  `api_url` passend zur Umgebung setzen, ggf. `timeout` erhöhen.
- **Alle Anfragen blockiert:** `docker logs entityguard` prüfen, aktiven API-Key
  in den Valves eintragen (sonst 401). Test:
  `curl -X POST http://localhost:9500/api/v1/sanitize -H "Authorization: Bearer eg_…" -H "Content-Type: application/json" -d '{"text":"Test"}'`
