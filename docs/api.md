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
| `POST` | `/api/v1/sanitize/documents` | PDF oder Bild hochladen (Multipart): Textebene oder OCR, maskierte Seiten zurück (Beta) |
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

## `POST /api/v1/sanitize/documents`

> **Beta.** Ergebnisse vor der Weitergabe prüfen.

Maskiert ein **PDF oder ein Bild** (PNG, JPEG, WebP; ein Bild ist ein Dokument mit einer Seite). Der Server übernimmt alles: Er rendert die Seiten, entscheidet **pro Seite selbst**, ob er den Text aus der Textebene des PDFs liest (schnell, ohne OCR-Fehler) oder per OCR, und liefert die maskierten Seiten als **Bilder** zurück. Das Original, seine Textebene und seine Metadaten verlassen den Server nie.

Upload als `multipart/form-data`:

| Feld | Typ | Pflicht | Beschreibung |
|---|---|---|---|
| `file` | Datei | ja | PDF (nicht passwortgeschützt) oder Bild (PNG, JPEG, WebP); der Typ wird am Inhalt erkannt |
| `output` | string | nein (`images`) | `images`, `text` oder `pdf` (siehe unten) |
| `reuse_placeholders` | boolean | nein (`true`) | Gleicher Wert = gleicher Platzhalter **im ganzen Dokument** |

```bash
curl -X POST "$ENTITYGUARD_URL/api/v1/sanitize/documents" \
  -H "Authorization: Bearer $ENTITYGUARD_API_KEY" \
  -F "file=@akte.pdf" -F "output=images"   # oder -F "file=@befund.png"
```

**`output`:**

- `images` (Standard): JSON mit einem maskierten PNG je Seite und einem gemeinsamen `mapping`.
- `text`: dasselbe ohne Bilder (am schnellsten).
- `pdf`: Antwort ist die maskierte PDF-Datei (`application/pdf`). Die Seiten sind Bilder, es gibt keine Textebene und keine Metadaten. Das `mapping` ist dabei nicht dabei; wer es braucht, nimmt `images` und setzt die PDF selbst zusammen.

Antwort bei `images` und `text`:

```json
{
  "pages": [
    {
      "page": 1,
      "source": "text-layer",
      "width": 1240, "height": 1754,
      "sanitized_text": "Patient [NAME_1] ...",
      "redactions": 42,
      "sanitized_image_base64": "iVBORw0KGgo...",
      "warnings": []
    }
  ],
  "mapping": {"[NAME_1]": "Hendrik Vandenberg"},
  "page_count": 3, "text_layer_pages": 3, "ocr_pages": 0, "latency_ms": 1480.2
}
```

**Textebene oder OCR (`source`):**

- `text-layer`: Die Seite hat eine plausible Textebene (genug Wörter, überwiegend Buchstaben und Ziffern, keine kaputten Schriften) und keine nennenswerten eingebetteten Bilder. Etwa 0,5 s pro Seite.
- `ocr`: gescannte Seiten, Seiten ohne brauchbare Textebene und Seiten mit größeren eingebetteten Bildern. Bilder könnten Text enthalten, den die Textebene nicht kennt, deshalb wird dort das gerenderte Bild gelesen. Die versteckte OCR-Ebene durchsuchbarer Scans wird bewusst nicht benutzt. Etwa 1,5 s pro Seite auf GPU.
- `no-text`: Auf der Seite wurde kein Text erkannt, sie bleibt unverändert und trägt eine Warnung.

Alle Seiten werden getrennt analysiert, die Platzhalter aber über das ganze Dokument durchnummeriert. Der Schwärzungsmodus (`line` = ganze OCR-Zeile, `entity` = nur Wörter, `all_text` = alles) wird von einem Admin unter **Bild-OCR** festgelegt, nicht pro Aufruf. Erkannt wird nur gedruckter Text, keine Handschrift, Gesichter oder Logos.

**Grenzen** (Umgebungsvariablen): `ENTITYGUARD_DOCUMENT_MAX_BYTES` (Standard 50 MB), `ENTITYGUARD_DOCUMENT_MAX_PAGES` (200), `ENTITYGUARD_DOCUMENT_DPI` (150), `ENTITYGUARD_DOCUMENT_MIN_TEXT_WORDS` (8). Die Grenzen aus den OCR-Einstellungen (Bildgröße, Pixel, Zeitlimit je Seite, optionale Verifikation) gelten auch hier. Große PDFs dauern: rechnen Sie mit Zeit pro Seite mal Seitenzahl und setzen Sie den Client-Timeout entsprechend.

**Fehlerverhalten:** HTTP 400 (kein lesbares oder passwortgeschütztes PDF), 413 (zu groß oder zu viele Seiten), 415 (weder PDF noch unterstütztes Bild), 422 (ungültiges `output`), 404 (Seite braucht OCR, aber die Bildverarbeitung ist ausgeschaltet), 500 (Fail-Closed: ein Fehler bei **einer** Seite bricht die ganze Anfrage ab, es wird nie ein teilweise maskiertes Dokument zurückgegeben).

Fertiges Skript: [`beispiele/pdf_anonymisieren.py`](beispiele/pdf_anonymisieren.py) und das [Notebook](beispiele/entityguard_api.ipynb).

---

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
| `400` | Ungültige oder nicht lesbare Datei, passwortgeschütztes PDF |
| `401` | Kein oder ungültiger/inaktiver API-Schlüssel |
| `404` | Bildverarbeitung ist im Admin-Bereich ausgeschaltet |
| `413` | Bild bzw. PDF zu groß (Bytes, Pixel oder Seitenzahl) |
| `415` | Bildformat nicht unterstützt |
| `422` | Request-Body entspricht nicht dem Schema |
| `500` | Verarbeitungsfehler. **Fail-Closed:** weder Text noch Originalbild werden zurückgegeben |

Behandeln Sie jeden Fehler als „nicht verarbeitet“ und leiten Sie **niemals** das Original an einen externen Dienst weiter.

## Hinweise für Integratoren

- Die Aufrufe sind synchron und CPU-lastig. Das erste Bild nach dem Start ist langsam (Modelle werden geladen), planen Sie großzügige Timeouts (z. B. 300 s) und einen Aufwärmaufruf ein.
- `mapping` enthält Klartext-Originalwerte und gehört nur in vertrauenswürdige Speicher.
- Das Tracing speichert nur Metadaten (Länge, Anzahl der Treffer, Dauer, Schlüsselpräfix).
- Fertige Anbindung an OpenWebUI: [`docs/integrations/openwebui/`](integrations/openwebui/README.md).
