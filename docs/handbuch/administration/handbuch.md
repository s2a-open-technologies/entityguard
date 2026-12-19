---
subtitle: "Administrationshandbuch"
---

# Über dieses Handbuch

Dieses Handbuch beschreibt Installation, Betrieb und Konfiguration von EntityGuard für Administratorinnen und Administratoren. Die tägliche Nutzung steht im Benutzerhandbuch, die Programmierschnittstelle in `docs/api.md`.

# Installation und Start

## Docker

EntityGuard wird als Container ausgeliefert. Der Dienst hört auf Port **9500**, die Daten liegen im benannten Volume `entityguard-data`.

```bash
docker compose up -d
curl http://localhost:9500/health
```

Der Container läuft als Nicht-Root-Benutzer. Beim Start passt er die Rechte am Datenvolume an und führt die Datenbankmigrationen aus. Es gibt Images mit NVIDIA-GPU-Unterstützung (Standard), ohne GPU (Variante `-cpu`) und für AMD-GPUs (Variante `-rocm`, ROCm; nur amd64, `/dev/kfd` und `/dev/dri` durchreichen).

## Lokal (Entwicklung)

```bash
uv sync
uv run python -m spacy download de_core_news_lg
uv run alembic upgrade head
uv run python main.py
```

Das spaCy-Modell ist rund 500 MB groß und Pflicht. Für Bilder wird zusätzlich Tesseract mit den Sprachpaketen `deu` und `eng` benötigt (im Docker-Image enthalten). Python-Änderungen erfordern einen manuellen Neustart, Vorlagen und Styles nicht.

## Erste Anmeldung

Der Standardzugang lautet `admin` / `admin`. **Ändern Sie das Passwort sofort** unter dem Benutzermenü (**Passwort ändern**). Für Container ohne Zugriff auf die Oberfläche können Sie ein Admin-Konto über `ENTITYGUARD_ADMIN_USERNAME` und `ENTITYGUARD_ADMIN_PASSWORD` (oder `_FILE`) vorgeben. Es wird bei jedem Start angelegt bzw. zurückgesetzt.

# API-Schlüssel

Alle Endpunkte unter `/api/v1/*` verlangen einen API-Schlüssel. Ohne aktiven Schlüssel antwortet die API mit **HTTP 401** (Fail-Closed). Nur `/health` ist offen.

1. Öffnen Sie **API-Schlüssel**.
2. Tragen Sie eine **Bezeichnung** ein, z. B. `OpenWebUI`, und klicken Sie auf **Schlüssel erzeugen**.
3. Kopieren Sie den angezeigten Schlüssel. Er wird **nur einmal** angezeigt und ist danach nur als Hash gespeichert.

![API-Schlüssel mit einmalig angezeigtem Wert](bilder/administration/03-api-schluessel.png)

Schlüssel lassen sich deaktivieren und löschen. Pro Anwendung ein eigener Schlüssel erleichtert die Nachverfolgung im **Tracing**. Für Headless-Betrieb gibt es `ENTITYGUARD_API_KEY` bzw. `ENTITYGUARD_API_KEY_FILE` (mindestens 16 Zeichen, wird beim Start gelesen).

# Entitäten und Muster

Eine **Entität** ist eine Art von Daten (z. B. `EMAIL_ADDRESS`, `PERSON`) mit einem Platzhalter wie `[EMAIL]`. Sie ist der zentrale Baustein: **Muster** und **Kontextwörter** gehören zu einer Entität. Ist eine Entität inaktiv oder fehlt sie, werden ihre Treffer verworfen.

![Entitätenliste](bilder/administration/02-entitaeten.png)

## Muster und Kontextwörter pflegen

In der Entitätenliste öffnet **Muster & Kontext** die Detailseite einer Entität. Dort pflegen Sie Muster und Kontextwörter. **Stammdaten** ändert dagegen nur Name, Platzhalter, Beschreibung und Status.

![Entität mit Mustern](bilder/administration/04-entitaet-detail.png)

Muster können als **Stichwortliste** (Komma oder Zeilenumbruch, daraus wird ein Regex mit Wortgrenzen) oder als **regulärer Ausdruck** angelegt werden. Ausdrücke werden vor dem Speichern geprüft. Mit **Muster testen** prüfen Sie ein Muster, bevor es wirkt.

## Änderungen aktivieren

Änderungen an Mustern gelten erst nach dem Neuladen. Klicken Sie auf **Neu laden** oder rufen Sie `POST /api/v1/reload` auf. Modellwechsel laden automatisch neu.

> **Hinweis:** Die Standarderkennung (spaCy) liefert nur Person, Ort und Organisation. E-Mail und Telefon kommen von Presidio. Alles Weitere benötigt Muster oder Modelle. Entitäten ohne Quelle werden als „nicht erkannt“ markiert.

# Ausnahmeliste

Begriffe der **Ausnahmeliste** werden nie maskiert, egal welcher Erkenner sie findet (exakter Textabgleich). Das hilft bei Firmennamen, die fälschlich als Person oder Organisation erkannt werden. Tragen Sie **Begriff** und optional eine **Notiz** ein und klicken Sie auf **Hinzufügen**.

![Ausnahmeliste](bilder/administration/10-allowlist.png)

# Transformer-Modelle

Unter **Modelle** aktivieren Sie zusätzliche KI-Modelle, die Personen und weitere Daten genauer erkennen. Sie sind **standardmäßig aus**, werden beim ersten Einsatz geladen und verlängern die Antwortzeit. Größere Modelle (`base`, `large`) sind für GPU gedacht.

![Modellverwaltung](bilder/administration/05-modelle.png)

Mit `ENTITYGUARD_MODELS` lässt sich der Satz aktiver Modelle beim Start festlegen (z. B. `fhswf,openmed_small` oder `none`). Ohne diese Variable bleiben die Schalter in der Datenbank unverändert. Für Offline-Betrieb müssen die Modelle im Cache `/app/data/hf` liegen und `HF_HUB_OFFLINE=1` gesetzt sein.

# Bild-OCR

Unter **Bild-OCR** steuern Sie die Bildverarbeitung.

![OCR-Einstellungen](bilder/administration/06-ocr.png)

| Einstellung | Wirkung |
|---|---|
| **OCR-Engine** | `auto`, Tesseract oder RapidOCR. `auto` nimmt RapidOCR nur mit CUDA-GPU, sonst Tesseract |
| **RapidOCR-Gerät** | CPU oder GPU. Ohne CUDA fällt EntityGuard auf Tesseract zurück |
| **Tesseract-Sprachen** | z. B. `deu+eng` |
| **Schwärzung** | `Nur erkannte Wörter`, `Ganze OCR-Zeile` (empfohlen), `Jeder erkannte Text` |
| **Mindest-Konfidenz** | Schwelle für OCR-Treffer |
| **OCR-Zeitlimit** | Abbruch nach n Sekunden |
| **Maximale Bildgröße / Pixelzahl** | Schutz vor zu großen Bildern |

Variablen wie `ENTITYGUARD_OCR_*` und `ENTITYGUARD_IMAGE_*` haben Vorrang vor den Werten in der Oberfläche. Betroffene Felder sind dort markiert.

> Die Bilderkennung ist **Beta**. Gerade bei kleiner Schrift sollten Ergebnisse geprüft werden.

## PDFs und Bilder als Dokumente

Der Endpunkt `POST /api/v1/sanitize/documents` (und die Seite **Anonymisieren** im Modus **Dokument**) nimmt PDFs und Bilder (PNG, JPEG, WebP). Ein Bild ist ein Dokument mit einer Seite. Bei PDFs entscheidet EntityGuard **pro Seite selbst**, woher der Text kommt:

| Quelle | Wann | Geschwindigkeit |
|---|---|---|
| **Textebene** | Die Seite hat eine plausible Textebene (genug Wörter, überwiegend Buchstaben und Ziffern) und keine großen eingebetteten Bilder | ca. 0,5 s pro Seite, keine OCR-Fehler |
| **OCR** | Scans, Seiten ohne brauchbare Textebene und Seiten mit größeren eingebetteten Bildern (sie könnten Text enthalten, den die Textebene nicht kennt). Die versteckte OCR-Ebene durchsuchbarer Scans wird bewusst nicht benutzt | ca. 1,5 s pro Seite (GPU) |

Alle Seiten werden getrennt analysiert, die Platzhalter aber über das ganze Dokument durchnummeriert. Ein Fehler bei einer Seite bricht die ganze Anfrage ab, ein teilweise maskiertes Dokument wird nie zurückgegeben. Die Einstellungen von **Bild-OCR** gelten auch hier, einschließlich der optionalen Verifikation. Ist die Bildverarbeitung ausgeschaltet, funktionieren nur PDFs, deren Seiten alle eine Textebene haben.

Grenzen für Dokumente (Umgebungsvariablen, werden beim Start gelesen):

| Variable | Standard | Bedeutung |
|---|---|---|
| `ENTITYGUARD_DOCUMENT_MAX_BYTES` | 50 MB | Größe der Datei |
| `ENTITYGUARD_DOCUMENT_MAX_PAGES` | 200 | Seiten je PDF |
| `ENTITYGUARD_DOCUMENT_DPI` | 150 | Auflösung beim Rendern |
| `ENTITYGUARD_DOCUMENT_MIN_TEXT_WORDS` | 8 | Wörter, ab denen eine Textebene als brauchbar gilt |

Große PDFs brauchen Zeit: rechnen Sie mit Zeit pro Seite mal Seitenzahl.

# Benutzer und Rollen

![Benutzerverwaltung](bilder/administration/07-benutzer.png)

| Rolle | Rechte |
|---|---|
| **admin** | Alles, inklusive Konfiguration, Benutzer, Audit und Tracing |
| **viewer** | Anonymisieren und Konfiguration ansehen, nichts ändern |

Unter **Benutzer** legen Sie Konten an, aktivieren/deaktivieren sie, ändern die Rolle, setzen Passwörter zurück oder löschen. Sie können sich nicht selbst deaktivieren, löschen oder herabstufen, und der letzte aktive Admin lässt sich nicht entfernen.

# Audit-Log und Tracing

## Audit-Log

Das **Audit-Log** protokolliert alle ändernden Aktionen sowie Anmeldungen und fehlgeschlagene Anmeldungen. Es speichert **nie die geänderten Werte** und ist nur anhängend. Ein Export ist über die Seite möglich.

![Audit-Log](bilder/administration/08-audit.png)

## Tracing

**Tracing** zeichnet für API-Aufrufe nur Metadaten auf: Quelle, Schlüsselpräfix, Eingabelänge, Zahl der Maskierungen, Dauer, Erfolg. **Text, Mapping sowie Bild- und Dokumentinhalt werden nie gespeichert.** Die Admin-Seite **Anonymisieren** wird bewusst nicht aufgezeichnet.

![Tracing](bilder/administration/09-traces.png)

| Variable | Standard | Bedeutung |
|---|---|---|
| `TRACE_ENABLED` | `true` | Tracing ein/aus |
| `TRACE_RETENTION_DAYS` | `7` | Aufbewahrung, beim Start bereinigt |
| `TRACE_HMAC_SECRET` | leer | Nur wenn gesetzt, wird ein Hash der Eingabe gespeichert |

# Betrieb und Sicherheit

- **Fail-Closed:** Bei Fehlern, fehlendem Schlüssel oder nicht erreichbarem Dienst wird nichts unmaskiert durchgelassen.
- **Passwörter und Schlüssel:** Beides wird nur als Hash gespeichert (bcrypt).
- **Sitzungen** liegen im Arbeitsspeicher. Ein Neustart meldet alle ab.
- **Netzwerk:** Betreiben Sie EntityGuard hinter einem Reverse-Proxy mit TLS und beschränken Sie den Zugriff auf das Admin-Interface.
- **Überwachung:** `GET /health` prüft die Erreichbarkeit.
- **Updates:** Container neu ziehen. Migrationen laufen beim Start automatisch.
- Weitere Hinweise: `SECURITY.md`, `docs/audit-checklist-entityguard.md`, `docs/data-mapping.md`.
