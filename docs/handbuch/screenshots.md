# Screenshot-Liste

Alle Bilder entstanden mit Demo-Daten (Anmeldung `admin`, Testinstanz). Ordner: `docs/handbuch/bilder/`.

| Datei | Zu sehen | Rolle | Handbuch |
|---|---|---|---|
| `benutzer/01-anmeldung.png` | Anmeldeseite | – | Benutzer |
| `benutzer/02-dashboard.png` | Dashboard mit Navigation | Viewer/Admin | Benutzer |
| `benutzer/03-sanitize-text.png` | Anonymisieren, Text-Modus mit Ergebnis | Viewer/Admin | Benutzer |
| `benutzer/04-sanitize-bild.png` | Anonymisieren, Dokument-Modus: Original mit Markierungen + redigierte Seite, Seitennavigation | Viewer/Admin | Benutzer |
| `benutzer/05-howto.png` | Seite API & Handbuch | Viewer/Admin | Benutzer |
| `administration/02-entitaeten.png` | Entitätenliste | Admin | Administration |
| `administration/03-api-schluessel.png` | API-Schlüssel mit einmalig angezeigtem Schlüssel (Demo-Schlüssel, gelöscht) | Admin | Administration |
| `administration/04-entitaet-detail.png` | Entität PERSON mit Mustern/Kontextwörtern | Admin | Administration |
| `administration/05-modelle.png` | Transformer-Modelle | Admin | Administration |
| `administration/06-ocr.png` | Bild-OCR-Einstellungen | Admin | Administration |
| `administration/07-benutzer.png` | Benutzerverwaltung | Admin | Administration |
| `administration/08-audit.png` | Audit-Log | Admin | Administration |
| `administration/09-traces.png` | Tracing | Admin | Administration |
| `administration/10-allowlist.png` | Ausnahmeliste | Admin | Administration |

Neu erzeugen: Anwendung starten, mit Playwright anmelden und die Seiten in 1280×800 aufnehmen.

## Handbücher als PDF bauen

```bash
TEMPLATE_DIR=docs/handbuch/vorlage VERSION=1.2.2 \
  ~/.claude/skills/s2a-handbuch/scripts/build.sh docs/handbuch/*/handbuch.md
```

Ergebnis: `build/handbuch/*.pdf` (nicht eingecheckt).
