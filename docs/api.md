# EntityGuard API

Referenz der HTTP-Schnittstelle. Lauffähige Beispiele (Python, curl, Jupyter Notebook, mehrere PDFs) liegen in [`docs/beispiele/`](beispiele/README.md).

- **Basis-URL:** `http://localhost:9500` (Docker im selben Netzwerk: `http://entityguard:9500`)
- **Namespace:** `/api/v1/*`
- **Format:** JSON, UTF-8
- **Interaktive Doku:** `http://localhost:9500/docs` (Swagger UI) und `/openapi.json`

## Authentifizierung

Alle Endpunkte außer `GET /health` verlangen einen API-Schlüssel. Er wird im Admin-Bereich unter **API-Schlüssel** erzeugt (Klartext nur einmal sichtbar) oder per `ENTITYGUARD_API_KEY` vorgegeben.

```http
Authorization: Bearer eg_...
```

oder alternativ

```http
X-API-Key: eg_...
```

Ohne gültigen, aktiven Schlüssel antwortet die API mit **401**. Das gilt auch, wenn gar kein Schlüssel existiert (Fail-Closed).

## Endpunkte im Überblick

| Methode | Pfad | Zweck |
|---|---|---|
| `GET` | `/health` | Erreichbarkeit (ohne Schlüssel) |
| `POST` | `/api/v1/sanitize` | Text anonymisieren |
| `POST` | `/api/v1/sanitize/image` | Bild per OCR lesen und schwärzen (Beta) |
| `POST` | `/api/v1/reload` | Muster/Konfiguration neu laden |

## `POST /api/v1/sanitize`

Request:

| Feld | Typ | Pflicht | Beschreibung |
|---|---|---|---|
| `text` | string | ja | Zu anonymisierender Text |
| `reuse_placeholders` | boolean | nein (`false`) | `true`: gleiche Werte teilen einen Platzhalter, das `mapping` hat einen Eintrag je Wert |

```bash
curl -X POST http://localhost:9500/api/v1/sanitize \
  -H "Authorization: Bearer $ENTITYGUARD_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"text": "Max Mustermann, max@example.de", "reuse_placeholders": true}'
```

Response `200`:

```json
{
  "sanitized_text": "[NAME_1], [EMAIL_1]",
  "mapping": {"[NAME_1]": "Max Mustermann", "[EMAIL_1]": "max@example.de"}
}
```

- Platzhalter sind je Vorkommen nummeriert (`[EMAIL_1]`, `[EMAIL_2]`). Typen mit demselben Platzhalter zählen gemeinsam.
- Überlappende Treffer werden zu **einer** Stelle zusammengeführt.
- Text außerhalb der Treffer bleibt unverändert.
- Mehrere Texte in einem Aufruf: Trennmarken **ohne Buchstaben** verwenden (z. B. `=====#1=====`), Buchstabenmarken können als Entität erkannt werden.

## `POST /api/v1/sanitize/image`

> **Beta.** Ergebnisse vor der Weitergabe prüfen.

Request:

| Feld | Typ | Pflicht | Beschreibung |
|---|---|---|---|
| `image_base64` | string | ja | Base64 oder Data-URI (`data:image/png;base64,...`). PNG, JPEG, WebP |
| `mime_type` | string | nein | Optionaler Hinweis auf den Typ |
| `reuse_placeholders` | boolean | nein (`true`) | Gleicher Wert = gleicher Platzhalter im OCR-Text |

Response `200`:

| Feld | Beschreibung |
|---|---|
| `sanitized_image_base64` | Geschwärztes **PNG**, ohne Metadaten |
| `sanitized_text` | OCR-Text mit Platzhaltern (bei Schwärzung `all_text` der unveränderte OCR-Text) |
| `ocr_text` | Erkannter Originaltext |
| `mapping` | Platzhalter → Originalwert |
| `ocr_engine`, `ocr_device` | z. B. `tesseract`/`cpu`, `rapidocr`/`cuda` |
| `ocr_confidence` | Mittlere OCR-Konfidenz (0 bis 1) |
| `latency_ms` | Verarbeitungszeit |
| `image_width`, `image_height` | Bildgröße in Pixeln |
| `redactions`, `entities` | Boxen und Treffer, gedacht für die Admin-Vorschau |
| `warnings` | Hinweise, z. B. zur OCR-Qualität |

Beispiel (Antwort gekürzt):

```json
{
  "sanitized_image_base64": "iVBORw0KGgo...",
  "sanitized_text": "Patient: [NAME_1], geb. [DATUM/ZEIT_1]",
  "ocr_text": "Patient: Max Mustermann, geb. 12.03.1980",
  "mapping": {"[NAME_1]": "Max Mustermann", "[DATUM/ZEIT_1]": "12.03.1980"},
  "ocr_engine": "tesseract", "ocr_device": "cpu", "ocr_confidence": 0.91,
  "latency_ms": 180.5, "image_width": 900, "image_height": 260,
  "redactions": [{"box": [139, 29, 404, 72], "entity_types": ["PERSON"], "texts": ["Max Mustermann"]}],
  "entities": [{"type": "PERSON", "text": "Max Mustermann", "score": 0.99, "box": [139, 29, 404, 72]}],
  "warnings": []
}
```

Der Schwärzungsmodus (`line` = ganze OCR-Zeile, `entity` = nur Wörter, `all_text` = alles) wird von einem Admin unter **Bild-OCR** festgelegt, nicht pro Aufruf. Erkannt wird nur gedruckter Text, keine Handschrift, Gesichter oder Logos. Das Bild wird nur im Speicher verarbeitet.

### Mehrere PDFs

Die API kennt keine PDFs. Rendern Sie jede Seite als Bild, schicken Sie jedes Bild einzeln und setzen Sie die geschwärzten PNGs wieder zusammen. **Jede Seite ist ein eigener Aufruf, Platzhalter beginnen pro Seite bei `_1`.** Fertige Lösung: [`beispiele/pdf_anonymisieren.py`](beispiele/pdf_anonymisieren.py) und das [Notebook](beispiele/entityguard_api.ipynb).

## `POST /api/v1/reload`

Baut den Analyzer aus der Datenbank neu auf. Aufrufen nach Änderungen an Mustern oder Kontextwörtern.

```bash
curl -X POST http://localhost:9500/api/v1/reload -H "Authorization: Bearer $ENTITYGUARD_API_KEY"
```

```json
{"success": true, "recognizers_count": 9, "message": "Successfully reloaded 9 recognizers from database"}
```

## `GET /health`

```bash
curl http://localhost:9500/health
# {"status":"Service is running"}
```

## Fehlercodes

| Code | Bedeutung |
|---|---|
| `400` | Ungültiges oder nicht lesbares Bild |
| `401` | Kein oder ungültiger/inaktiver API-Schlüssel |
| `404` | Bildverarbeitung ist im Admin-Bereich ausgeschaltet |
| `413` | Bild zu groß (Bytes oder Pixel) |
| `415` | Bildformat nicht unterstützt |
| `422` | Request-Body entspricht nicht dem Schema |
| `500` | Verarbeitungsfehler. **Fail-Closed:** weder Text noch Originalbild werden zurückgegeben |

Behandeln Sie jeden Fehler als „nicht verarbeitet“ und leiten Sie **niemals** das Original an einen externen Dienst weiter.

## Hinweise für Integratoren

- Die Aufrufe sind synchron und CPU-lastig. Das erste Bild nach dem Start ist langsam (Modelle werden geladen), planen Sie großzügige Timeouts (z. B. 300 s) und einen Aufwärmaufruf ein.
- `mapping` enthält Klartext-Originalwerte und gehört nur in vertrauenswürdige Speicher.
- Das Tracing speichert nur Metadaten (Länge, Anzahl der Treffer, Dauer, Schlüsselpräfix).
- Fertige Anbindung an OpenWebUI: [`integrations/openwebui/`](../integrations/openwebui/README.md).
