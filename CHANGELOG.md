# Changelog

All notable changes to EntityGuard are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Versions are bumped via `uv run python scripts/bump_version.py` (patch/minor/major)
and tagged in git (`--commit` flag), which also moves this file's
`[Unreleased]` section under the new version heading. Pushing the resulting
`vX.Y.Z` tag triggers `.github/workflows/release.yml`, which attaches that
section as the GitHub Release notes.

## [Unreleased]

## [1.3.4] — 2026-12-20

### Changed

- Admin-UI: Die GPU-Anzeige nennt das Backend und die Karte (z. B. „GPU erkannt (ROCm: AMD Radeon 8060S Graphics)“) statt pauschal „CUDA-GPU“; die OCR-Einstellungen sprechen von „GPU (CUDA/ROCm)“.

### Fixed

- Docker (ROCm): Die Admin-UI meldete „Keine CUDA-GPU erkannt“, obwohl `/dev/kfd` durchgereicht war. Der Entrypoint wechselte mit `setpriv --init-groups` auf uid 10001 und verwarf dabei die per `group_add` übergebenen Gruppen (`render`/`video`); der App-Prozess durfte `/dev/kfd` nicht öffnen. Die übergebenen Gruppen (außer root) bleiben jetzt erhalten.

### Changed

- `scripts/bump_version.py` zieht jetzt auch die `version=`-Angabe in `main.py` und `uv.lock` nach und nimmt beides in den Bump-Commit auf, damit Tag, Code und Lockfile übereinstimmen.

## [1.3.3] — 2026-12-19

### Fixed

- CI: Pushes auf `master` veröffentlichen keine `edge`-/`edge-cpu`-/`edge-rocm`-Images mehr; `master` baut und testet nur noch. Images werden ausschließlich für `vX.Y.Z`-Tags gepusht.
- Docker (ROCm): torch-Import scheiterte mit `libhipfile.so.0 not found`. Das `+rocm10.2`-Wheel bringt seine ROCm-Bibliotheken über die pip-Abhängigkeit `rocm[libraries,device-all]` mit; sie wurde wegen `--no-deps` nie installiert, und die per apt nachgerüsteten ROCm-7.2.4-Pakete passten nicht zu ROCm 10.2. `rocm` wird jetzt per pip nur für die GPU-Familien gfx11xx und neuer (RDNA3/3.5/4) installiert statt `device-all` (deutlich kleineres Image, ältere GPUs wie gfx10xx/gfx9xx werden nicht mehr unterstützt). Der apt-Block entfällt, und der Aufräumschritt behält `triton-rocm`.
- Docker-Build: Der Smoke-Test importiert `torch` jetzt zuerst und allein, damit bei der ROCm-Variante der echte Importfehler sichtbar wird (statt der Folgemeldung „torch can only be initialized once“).

## [1.3.2] — 2026-12-19

### Security

- Behebt die sechs Meldungen des Code-Scanners (CodeQL): Der Regex-Tester (`/admin/preview`) lief als `async def` mit unbegrenztem `re`, ein Muster wie `(a|aa)+$` konnte den ganzen Dienst einfrieren (ReDoS). Er läuft jetzt im Threadpool mit der `regex`-Engine (wie Presidio), 2 s Zeitlimit und Größenlimits und meldet nur noch die Fehlerposition statt der Ausnahme. Ein neu erzeugter API-Schlüssel steht nicht mehr in der URL (`?new_key=…`: Browserverlauf, Logs, Referer, einschleusbar per Link), sondern wird einmalig über eine Session-Flash angezeigt. Die Konstante für die Mindestlänge des Admin-Passworts heißt `_MIN_ADMIN_CREDENTIAL_LENGTH` (Fehlalarm bei „clear-text logging“).
- Weiterleitungen auf die Entitäts-Detailseite übernehmen die ID aus der Datenbankzeile statt aus der Anfrage (zwei weitere CodeQL-Meldungen „URL redirection“); eine unbekannte Entität liefert 404, und Kontextwörter werden nur noch für existierende Entitäten angelegt.
- Login-Bremse: 5 Fehlversuche pro Benutzer und Adresse bzw. 20 pro Adresse sperren die Adresse 15 Minuten (HTTP 429, `Retry-After`).
- Antwort-Header auf jeder Antwort (`X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`), Admin-Seiten zusätzlich `Cache-Control: no-store`. Das Session-Cookie ist `Secure`, wenn der Browser per HTTPS zugreift (auch hinter einem Proxy mit `X-Forwarded-Proto`).
### Added

- **Öffentliche Anonymisieren-Seite** (`/anonymisieren`, ohne Login): In `/admin/public-page` live schaltbar. Beim Aktivieren wird der API-Schlüssel „Öffentliche Seite“ angelegt; die Seite nutzt ihn serverseitig (der Browser sieht nie einen Schlüssel, es wird kein Klartext gespeichert). Anfragen erscheinen im Tracing unter seinem Präfix (Quelle `public-page`); wird der Schlüssel deaktiviert oder gelöscht, ist die Seite sofort offline (404). Rate-Limit pro IP (`ENTITYGUARD_PUBLIC_PAGE_RATE_LIMIT`, Standard 20/min, 0 = aus). Die Seite ist dieselbe wie `/admin/sanitize` (Text und Dokument, Vorschau mit Markierungen); der Text-Tab hat ein eigenes, größeres Rate-Limit-Kontingent und wird nicht getraced.
- **Mehrere Dokumente gleichzeitig** in der Dokument-Ansicht von `/admin/sanitize` und auf der öffentlichen Seite (Dateiauswahl, Drag & Drop). Die Dokumente werden nacheinander verarbeitet; ein Fehler bei einer Datei stoppt die anderen nicht (je Datei fail-closed).
- **Maskierter Download als Markdown** zusätzlich zu den geschwärzten PNG/PDF-Downloads: eine `.maskiert.md` je Dokument (Platzhalter statt Schwärzung, Seiten als Überschriften), mehrere Dokumente als ZIP; optional per Checkbox eine `.mapping.md` mit den Originalwerten (Klartext-Warnung). Erzeugt im Browser aus der vorhandenen Antwort (`frontend/static/js/eg-docs.js`).
- Chrome-Extension (Beta, `docs/integrations/chrome-extension_beta/`) für ChatGPT, Claude und OpenWebUI: maskiert Chat-Eingaben beim Senden über `/api/v1/sanitize`, ohne Filter in der Chat-Anwendung (fail-closed). Zeigt je Nachricht ein Toast mit den maskierten Werten und ein Popup mit dem Mapping der Sitzung (nur RAM, pro Seite getrennt), übersetzt Platzhalter in Antworten optional zurück und maskiert angehängte PDFs/Bilder über `/api/v1/sanitize/documents` (Dateiauswahl, Drag & Drop, Einfügen). Eine Sicherung blockiert ausgehende Anfragen, die bekannte Klartextwerte enthalten (Prüfung über einen privaten `MessageChannel`, den Seitenskripte nicht erreichen; Antwort nur ja/nein). Einstellungen auf der Optionsseite.
- **ROCm-Image für AMD-GPUs** (Tag-Suffix `-rocm`, z. B. `latest-rocm`): dritte Build-Variante (`TORCH_VARIANT=rocm`). Der Docker-Build tauscht torch nach `uv sync` gegen die ROCm-Wheels von `download.pytorch.org/whl/rocm10.2` (derzeit `2.16.0+rocm10.2`; das Lockfile bleibt auf 2.15.0) und entfernt die CUDA-/Triton-Pakete. Gebaut wird nur für `linux/amd64` (PyTorch bietet keine arm64-ROCm-Wheels); im Betrieb müssen `/dev/kfd` und `/dev/dri` durchgereicht werden. Die GPU-Erkennung (`torch.cuda.is_available()`) funktioniert unter ROCm unverändert, RapidOCR und die Transformer-Modelle nutzen die AMD-GPU ohne Codeänderung.

### Changed

- Der Beta-Hinweis (Badge und Einleitungssatz) im Dokument-Tab der Anonymisieren-Seite (`/admin/sanitize`, `/anonymisieren`) entfällt.

- Die Integrationen liegen jetzt unter `docs/integrations/` (vorher `integrations/`).
- `docs/OpenWebUI.md` entfällt: Sie duplizierte den fertigen Filter in mehreren veralteten Code-Kopien. Die einzige Anleitung ist jetzt `docs/integrations/openwebui/README.md` (ergänzt um `api_url` je Umgebung, Aktivierung, Rückübersetzung, Bild-Grenzen und Fehlerbehebung); README und AGENTS verweisen dorthin.
- Die `-cpu`-Variante räumt nach dem Torch-Swap auch die CUDA-Metapakete `cuda-bindings`/`cuda-toolkit` aus dem Lockfile ab (bisher blieben sie im `-cpu`-Image stehen).

### Fixed

- Deaktivierte Transformer-Modelle (BERT/OpenMed) gaben ihren GPU-Speicher nie zurück: Sie blieben im Modul-Cache, und PyTorch behält freigegebenen Speicher reserviert. Beim Umschalten im Admin und bei `/reload` werden nicht mehr aktive Modelle jetzt aus dem Cache entfernt und der Speicher mit `gc.collect()` und `torch.cuda.empty_cache()` zurückgegeben (gemessen: 3318 MiB mit allen vier Modellen, 419 MiB mit einem, 0 MiB ohne).
## [1.3.1] — 2026-11-28

### Changed

- **Breaking:** Der Endpunkt `POST /api/v1/sanitize/image` (Base64-JSON) ist entfernt. Bilder und PDFs gehen jetzt an den einen Endpunkt `POST /api/v1/sanitize/documents` (Multipart-Upload, `file`, `output=images|text|pdf`); ein Bild ist ein Dokument mit einer Seite. Die Antwort ist seitenweise (`pages[]` mit `sanitized_image_base64`, `sanitized_text`, `source`, …) plus ein gemeinsames `mapping`; die OCR-Details (`ocr_engine`, `ocr_confidence`, `entities`) entfallen. Die Einstellung „Verifikation“ gilt weiter.
- OpenWebUI-Filter: Bilder werden per Multipart an `/api/v1/sanitize/documents` geschickt. Das Valve `image_api_url` heißt jetzt `documents_api_url` (Standard `http://localhost:9500/api/v1/sanitize/documents`); `image_mode` und `image_timeout` bleiben.
- Tracing-Quelle der Bild-/Dokumentaufrufe ist jetzt `api-document` statt `api-image`.

### Added

- Admin „Anonymisieren“: Der Modus **Bild** heißt jetzt **Dokument** und nimmt zusätzlich PDFs (Datei laden oder ablegen). Original links mit roten Markierungen und Ergebnis rechts lassen sich seitenweise durchblättern, **PDF laden** speichert das maskierte PDF, unter dem Ergebnis steht je Seite, ob Textebene oder OCR benutzt wurde.
- `POST /api/v1/sanitize/documents`: PDF oder Bild als Multipart-Upload hochladen, der Server übernimmt den Rest. Er erkennt pro Seite selbst, ob eine brauchbare Textebene vorhanden ist (ca. 0,5 s pro Seite, exakte Boxen, keine OCR-Fehler) oder ob per OCR gelesen werden muss (Scans, Seiten ohne plausible Textebene, Seiten mit größeren eingebetteten Bildern, die Text enthalten könnten), und liefert die maskierten Seiten als Bilder zurück (`output=images`, `text` oder `pdf`). Platzhalter werden über das ganze Dokument nummeriert; ein Fehler bei einer Seite bricht die ganze Anfrage ab (Fail-Closed). Grenzen per `ENTITYGUARD_DOCUMENT_MAX_BYTES`, `_MAX_PAGES`, `_DPI`, `_MIN_TEXT_WORDS`. Neue Abhängigkeit PyMuPDF. Beispielskript, Notebook, API-Doku und die Seite „API & Handbuch“ nutzen den neuen Endpunkt.

## [1.3.0] — 2026-11-28

### Changed

- Admin-UI: Die Seite „Anleitung“ ist durch **API & Handbuch** ersetzt: Verweise auf Benutzer-/Administrationshandbuch, API-Referenz und Beispiele sowie ein Schnellstart mit Beispielcode (curl, Python, JavaScript, Bild, mehrere PDFs, Fehlercodes) mit der echten Server-URL.
- Admin-UI: Neuer **Dunkelmodus** (folgt dem System, umschaltbar im Benutzermenü, Auswahl wird gespeichert) und ein Benutzermenü unten links mit Hell/Dunkel, Passwort ändern und Abmelden. Das Logo ist in der Sidebar zentriert.
- Neue Standard-Muster (Migration `021`): Rentenversicherungsnummer, US-SSN, Versichertennummer, Präfix-Kennungen (`MRN-`, `SN-`, `FP-`, `IMG-`, `RD-`, `AHB-`, `DKT-`), LANR/BSNR, URLs/Domains, IPv4, MAC-Adressen, per Zeilenumbruch getrennte E-Mails, Kfz-Kennzeichen, Uhrzeiten und Wohnungsnummern; dazu die Entitäten `NETWORK_ID` (`[NETZWERK]`) und `KFZ_KENNZEICHEN` (`[KENNZEICHEN]`). Auf den Testbriefen stieg der Anteil vollständig geschwärzter sensibler Wörter von 0,68 auf 0,84 (ohne Transformer) bzw. von 0,82 auf 0,94 (BERT + OpenMed). Nach dem Update im Admin-Bereich neu laden.
- Admin „Entitäten“: Die Buttons heißen jetzt **Muster & Kontext** (Regex, Stichwörter, Kontextwörter) und **Stammdaten** (Name, Platzhalter, Beschreibung, Status) statt „Ansehen“/„Bearbeiten“, das wurde ständig verwechselt. Die Seite „Stammdaten“ verweist auf „Muster & Kontext“; die Buttons stehen in einer Reihe.
- RapidOCR auf CUDA nutzt jetzt PP-OCRv6 `medium` für die Erkennung und PP-OCRv5 `server` für die Detektion statt der `small`-Modelle (zusammen ca. 175 MB mehr, Geschwindigkeit unverändert). Auf den deutschen Testbriefen steigt der Wort-Recall von 0,87 auf 0,95 und die Präzision von 0,91 auf 0,97; lange Mischzeilen (Telefon/Fax mit Aufzählungspunkten) werden nicht mehr zu Zeichensalat. CPU/ONNX bleibt bei `small` (es gibt kein ONNX-Medium). Das Dockerfile lädt die Medium-Modelle beim Build vor.

### Added

- Admin-UI: Oben auf jeder Seite weist ein Hinweis darauf hin, BERT und OpenMed für maximale Erkennungsqualität einzuschalten (nennt nur die fehlende Gruppe, verlinkt auf **Modelle**). Er verschwindet, sobald BERT und mindestens ein OpenMed-Modell aktiv sind.
- Admin-UI: SVG-Wortmarke „Entity“ (dunkel) + „Guard“ (grün) oben links statt Textüberschrift und ein Favicon „EG“ im selben Muster (`frontend/static/img/`, erzeugt mit `scripts/build_logo.py`, reine Pfade ohne Schriftabhängigkeit, Favicon Dark-Mode-fähig, Logo immer dunkel/grün). Unten links steht unter Benutzername und Abmelden die Version (aus `pyproject.toml`, `backend/version.py`).
- Admin „Anonymisieren“ (Bild): Klick auf Original oder redigiertes Bild öffnet eine Großansicht (Original mit roten Markierungen); der erkannte, maskierte Text liegt hinter dem Button **Erkannter Text** in einem Modal, die Bildvorschauen nutzen dafür die volle Höhe.
- Dokumentation: Benutzer- und Administrationshandbuch (`docs/handbuch/`, Build als PDF im S2A-Layout mit Screenshots), API-Referenz `docs/api.md` und Beispiele unter `docs/beispiele/` (Python-Skripte für Text und mehrere PDFs, curl, Jupyter Notebook). PDFs werden seitenweise als Bild an `/api/v1/sanitize/image` geschickt und als geschwärzte PDF wieder zusammengesetzt.

### Fixed

- Bild-Schwärzung: Die OCR-Zeilenboxen des Detektors sind aufgebläht (oft doppelt so hoch wie die Schrift, einige Pixel zu breit), dadurch verdeckten die schwarzen Boxen Nachbarzeilen und saßen sichtbar neben dem Text. Die Boxen werden jetzt auf die tatsächliche Tinte zugeschnitten (Tinte angrenzender Zeilen wird ignoriert), bevor Wortgrenzen und Schwärzung berechnet werden.
- Admin „Anonymisieren“ (Bild): Die roten Markierungen lagen nicht über den richtigen Stellen, weil das Overlay über die ganze Vorschau statt exakt über das skalierte Bild gestreckt wurde. Das Overlay wird jetzt auf die Bildfläche gelegt und folgt Fenstergrößenänderungen.
- Bild-Schwärzung mit RapidOCR: Die geschätzten Wortgrenzen lagen oft um mehrere Pixel daneben, sodass Nachbarwörter angeschnitten wurden („geboren“, „Tel:“, „IBAN“) und Schwärzung und rotes Overlay nicht zur Maskierung im Text passten. Wortgrenzen rasten jetzt auf die tatsächlichen Wortlücken im Bild ein (hell auf dunkel und dunkel auf hell); ohne erkennbare Lücken bleibt die bisherige Schätzung.
- Transformer-Erkennung stürzte bei langen Texten (z. B. OCR-Text von Bildern) mit „The size of tensor a (809) must match the size of tensor b (512)“ ab. Ursache war ein Tokenizer ohne `model_max_length`, bei dem die Pipeline weder kürzt noch aufteilt; das Limit wird jetzt auf die Positionsgrenze des Modells gesetzt und Texte über 512 Token werden in überlappenden Fenstern verarbeitet (vorher wären sie sonst still abgeschnitten und der Rest ungeprüft geblieben).

## [1.2.2] — 2026-11-02

### Added

- Konzeptdokument für die Audio-Maskierung ([`docs/audio-konzept.md`](docs/audio-konzept.md)):
  Platzhalter ins Audio einsprechen, Transkription beim Cloud-STT, zweite Maskierungsrunde
  im Text. Noch nicht implementiert.

### Changed

- Die Bilderkennung ist in der Admin-UI (Anonymisieren und Bild-OCR) und in der README
  deutlich als **Beta** gekennzeichnet, inklusive Hinweis, die Ergebnisse vor der
  Weiterverwendung zu prüfen.

### Fixed

- Admin-UI bleibt mit Starlette 1.x lauffähig: Alle `TemplateResponse`-Aufrufe nutzen die
  neue Signatur `(request, name, context)`. Die alte Form `(name, context)` wurde entfernt
  und führte beim Rendern zu `TypeError: unhashable type: 'dict'`.

## [1.2.1] — 2026-10-19

### Changed

- Admin-Seite **Bild-OCR**: Die Umgebungsvariablen stehen mit erlaubten Werten und
  Standardwerten in einer gemeinsamen Karte statt in einer eigenen Karte pro Variable.
- RapidOCR fällt bei einem GPU-Fehler ohne verfügbaren Tesseract auf die CPU-Ausführung
  zurück, statt die Anfrage abzubrechen.
- Login: Die Fehlermeldung steht in der Login-Karte, statt daneben zu erscheinen und die
  Karte nach rechts zu verschieben.
- RapidOCR läuft auf der GPU jetzt über **torch** statt `onnxruntime-gpu`. ONNX Runtime baute
  seinen CUDA-Kontext für jeden OCR-Thread neu auf, eine Full-HD-Seite brauchte so ~17 s (CPU:
  ~9 s, jetzt GPU: ~1,4 s). CUDA wird über `torch.cuda.is_available()` erkannt; für die CPU
  bleibt `onnxruntime`. `onnxruntime-gpu`, der manuelle Paket-Tausch und das Build-Arg
  `OCR_VARIANT` entfallen; das Standard-Docker-Image lädt die torch-OCR-Modelle beim Build vor.

### Fixed

- Maskierung: Überlappende Treffer werden zu einem Bereich zusammengefasst, statt den späteren
  zu verwerfen. Bisher gewann z. B. das Anrede-Muster „Herr Paul“ gegen den NER-Treffer
  „Paul von Weizsäcker“, und der Nachname blieb im Klartext stehen
  (`[NAME_1] von Weizsäcker`). Der Platzhaltertyp kommt vom längsten, bei Gleichstand vom
  sichersten Treffer.
- Admin-Seite **Anonymisieren** (Bildmodus): Original und redigierte Vorschau behalten die
  gleiche Größe; der maskierte OCR-Text darunter scrollt in seinem Bereich, statt das Bild
  beim Eintreffen des Ergebnisses zu verkleinern und das Layout zu verschieben.
- Bild-OCR: RapidOCR liefert jetzt wortgenaue Boxen (präzisere `entity`-Schwärzung), OCR-Zeilen
  werden für die Entitätserkennung zu einem Fließtext verbunden (erkennt umgebrochene Namen,
  Adressen und IBANs) und die maximale OCR-Auflösung wurde auf 3200px erhöht.
- Bild-OCR: RapidOCR-Wortboxen werden bis zur Lücke zum Nachbarwort und auf die volle
  Zeilenhöhe erweitert. Die aus den Zeichenpositionen geschätzten Boxen waren um einige Pixel
  nach rechts versetzt, sodass die `entity`-Schwärzung den ersten Buchstaben anschnitt.

## [1.2.0] — 2026-10-19

### Added

- Bild-Redaktion: `POST /api/v1/sanitize/image` liest Text per OCR (Tesseract oder RapidOCR),
  nutzt dieselbe Entitätserkennung wie Text und liefert ein redigiertes PNG (Base64) plus
  OCR-Text, `mapping` und Boxen. Standard ist zeilenweises Schwärzen; `entity` und `all_text`
  sind wählbar. Bilder werden nur im Speicher verarbeitet, nie gespeichert; bei Fehlern wird
  kein Originalbild zurückgegeben (fail-closed).
- Admin-Seite **Bild-OCR** (`/admin/ocr`) und `app_settings` (Migration `020`): Engine
  (`auto`/`tesseract`/`rapidocr`), Gerät (`auto`/`cpu`/`cuda`), Sprache, Schwärzungsmodus,
  Konfidenz, Verifikation, Größen-/Pixel-Limits und Timeout. `ENTITYGUARD_OCR_*`- und
  `ENTITYGUARD_IMAGE_*`-Umgebungsvariablen überschreiben die Admin-Werte für Headless-Container.
- Admin-Testseite `/admin/sanitize` mit Text-/Bild-Modus: links Original mit roten Markierungen,
  rechts das redigierte PNG, darunter maskierter OCR-Text, Engine/Gerät/Konfidenz und Maskenzahl.
- OpenWebUI-Filter behandelt Bildteile (`image_url`/`input_image`): `image_mode=block`
  (Default, fail-closed) oder `image_mode=redact` (OCR + Schwärzung). Externe Bild-URLs werden
  nicht abgerufen. Fertiger Filter inkl. Kurzanleitung unter
  `integrations/openwebui/entityguard_filter.py` und `integrations/openwebui/README.md`.
- `backend/components/ocr.py` und `backend/components/image_sanitizer.py` mit Tests für
  Engine-Fallback, OCR-Normalisierung, Span→Box-Mapping, Limits und Fail-Closed.
- `reuse_placeholders` (Request-Feld von `POST /api/v1/sanitize`, Standard `false`): Identische
  Werte bekommen im ganzen Text denselben Platzhalter (`[NAME_1]` für jedes „Max Mustermann“),
  das `mapping` hat einen Eintrag je Wert. Gedacht für Aufrufer, die ein ganzes Gespräch in einem
  Aufruf schicken. Ohne das Feld bleibt alles wie bisher.
- OpenWebUI-Filter „Ganzer Kontext in einem Aufruf“ (`docs/OpenWebUI.md`): maskiert System-Prompt,
  Verlauf und neue Frage gemeinsam und übersetzt die Antwort zurück; ersetzt die Einschränkung
  „nur die aktuelle Anfrage“ der einfachen Filter.
- Erste Tests (`tests/`): Platzhalter-Logik ohne spaCy, API mit Fake-Analyzer.
- API-Schlüssel per Umgebungsvariable `ENTITYGUARD_API_KEY` (mehrere komma-getrennt) oder
  `ENTITYGUARD_API_KEY_FILE` (Docker Secret) für den Headless-Betrieb ohne Admin-UI. Gilt
  zusätzlich zu den DB-Schlüsseln, wird nicht gespeichert, in konstanter Zeit verglichen und im
  Trace nur als Präfix `env` geführt; Schlüssel unter 16 Zeichen werden ignoriert. Die Seite
  **API-Schlüssel** zeigt, wie viele Env-Schlüssel aktiv sind. Ohne DB- und Env-Schlüssel bleibt
  die API geschlossen (HTTP 401).
- Admin-Passwort per `ENTITYGUARD_ADMIN_PASSWORD` (oder `_FILE`, optional
  `ENTITYGUARD_ADMIN_USERNAME`, Standard `admin`): Beim Start wird das Konto angelegt bzw. als
  aktiver Admin mit diesem Passwort gesetzt, sodass headless kein `admin`/`admin` übrig bleibt.
  Die Umgebung ist maßgeblich (UI-Änderungen werden beim Neustart überschrieben); Änderungen
  landen im Audit-Log mit Akteur `ENV`.
- Transformer-Modelle per `ENTITYGUARD_MODELS` beim Start aktivieren (`fhswf`, `openmed_small`,
  `openmed_base`, `openmed_large` oder voller Registry-Name, komma-getrennt; `none` = alle aus).
  Genau die genannten Modelle werden eingeschaltet, alle anderen aus; unbekannte Namen werden
  geloggt und ignoriert. Die Seite **Modelle** weist darauf hin.
- `.github/workflows/ghcr-cleanup.yml`: wöchentliches Aufräumen verwaister
  `sha256:…`-Versionen im GHCR-Paket (Multi-Arch-fähig, getaggte Images samt
  Plattform-Images und Attestations bleiben erhalten). Manuell mit Dry-Run
  startbar.

### Fixed

- **Mapping-Kollision bei gemeinsamem Platzhalter**: Teilen sich zwei Entitätstypen einen Platzhalter
  (z. B. IBAN und der Fallback `[SENSITIV]`), wurde je Typ gezählt und es entstand zweimal
  `[SENSITIV_1]`; der zweite Eintrag überschrieb den ersten im `mapping`, die De-Anonymisierung setzte
  den falschen Wert ein. Es wird jetzt je Platzhalter gezählt.
- **`/api/v1/sanitize`, `/api/v1/reload` und `/admin/sanitize/api` blockierten den Server**: Die
  CPU-gebundene Analyse lief als `async def` im Event-Loop und hielt währenddessen alle anderen
  Anfragen an, auch `/health` (Docker-Healthcheck). Die Endpunkte laufen jetzt im Threadpool; die
  Erzeugung des Analyzers ist per Lock gegen doppelte Modellladung bei gleichzeitigen ersten
  Anfragen geschützt.

### Changed

- Neue Laufzeit-Abhängigkeiten `Pillow`, `pytesseract`, `rapidocr` und `onnxruntime`; das
  Dockerfile installiert `tesseract-ocr` samt `deu`/`eng`. Build-Arg `OCR_VARIANT=gpu` tauscht
  `onnxruntime` gegen `onnxruntime-gpu` für RapidOCR auf CUDA.
- Dokumentiert, dass Trennmarken zwischen mehreren Texten **keine Buchstaben** enthalten sollten:
  Die deutsche spaCy-NER hat `=====MSG-1=====` teilweise als Entität erkannt (`MSG-1=====`) und die
  Marke zerstört, `=====#1=====` übersteht die Erkennung (gemessen mit `de_core_news_lg`).

## [1.1.1] — 2026-10-06

### Added

- **Docker-Images auf GHCR** (`ghcr.io/s2a-open-technologies/entityguard`) für
  `linux/amd64` und `linux/arm64`, gebaut durch `.github/workflows/docker.yml`
  (Tag `vX.Y.Z` → `X.Y.Z`, `X.Y`, `X`, `latest`; `master` → `edge`). Zweite
  Variante mit CPU-only torch unter Suffix `-cpu` (`TORCH_VARIANT=cpu`).
  Smoke-Test (`/health`) vor dem Push.
- `.dockerignore`, `.env.example` und Dependabot-Konfiguration für GitHub
  Actions (SHA-gepinnt) und Docker-Basisimage.

### Changed

- **Container**: läuft als Nicht-root-Benutzer, uv-Version gepinnt,
  `alembic upgrade head` beim Containerstart statt beim Build (bestehende
  Volumes werden bei Image-Updates migriert), `HF_HOME` im Datenvolume.
  `docker-compose.yml` nutzt das GHCR-Image und deklariert das Volume.

- **Compliance- und Policy-Dokumentation**: `SECURITY.md` (Sicherheits-
  architektur, Art.-32-Maßnahmen, Deployment-Hinweise), `DISCLAIMER.md`
  (kein Medizinprodukt, Erkennung nicht fehlerfrei), `CONTRIBUTING.md` und
  `CODE_OF_CONDUCT.md`; `docs/data-mapping.md` (Datenfluss/ROPA-Ausgangspunkt),
  `docs/pii.md` (Maskierungs-Pipeline) und
  `docs/audit-checklist-entityguard.md` (Audit-Selbstauskunft). README um
  Abschnitt „Rechtliches & Compliance" ergänzt.
- **Audit-Log-Ausbau**: Filter nach Zeitraum (`date_from`/`date_to`) und
  **CSV-/JSON-Export** (`GET /admin/audit/export`), admin-only.
- **Reload im Admin-UI**: `POST /admin/reload` (session-authentifiziert,
  `require_admin`) lädt den Analyzer neu, ohne einen API-Key zu benötigen;
  Button auf dem Dashboard. Ergänzt den API-Key-geschützten
  `POST /api/v1/reload`.

### Fixed

- **Container: `attempt to write a readonly database` bei bestehenden
  Volumes**: Volumes aus Images vor dem Nicht-root-Wechsel enthalten
  root-eigene Dateien, die uid 10001 nicht schreiben kann (Migration scheiterte
  z. B. an `UPDATE recognizers …`). Der Entrypoint startet jetzt als root,
  korrigiert den Besitzer von `/app/data` und wechselt per `setpriv` auf den
  unprivilegierten Benutzer (kein `USER` mehr im Dockerfile).
- **README**: Datenbank-Volume war als Bind-Mount beschrieben, ist aber ein
  benanntes Volume.
- **README-Fehlerbehebung**: Der `reload`-Beispielbefehl enthielt den jetzt
  erforderlichen API-Key nicht.

## [1.1.0] — 2026-10-03

### Fixed

- **Medizinische Feldbezeichnungen fälschlich als Name/Ort maskiert**
  (Migration `016`): Die deutsche spaCy-NER tagt isolierte Feldwörter wie
  `Fallnr` (PER), `Fallnummer`/`Fallid`/`Az` (LOC) oder `Patientennummer`
  (PER). Sie erschienen dadurch als `[NAME]`/`[ADRESSE/ORT]` und konnten im
  Fließtext sogar einen folgenden Namen verschlucken. Die Wörter sind jetzt
  vorbelegt in der **Ausnahmeliste**; die eigentliche Nummer wird weiterhin
  von `MEDICAL_CONTEXT` (`fallnummer_generic`) maskiert.
- **Doku an die tatsächliche API-Ausgabe angepasst**: Die Kurzbeispiele in
  `README.md` zeigten eine veraltete, nicht indexierte Maskierung
  (`Patient [NAME]`, `der Charité` als Ort). Sie zeigen jetzt die echte
  Ausgabe inkl. `anrede_name`-Zusammenfassung und `[ORGANISATION_1]`.
  `docs/OpenWebUI.md` nannte den Filter fälschlich `Health Guardrail Filter`
  (korrekt: `EntityGuard Filter`) und erwähnt jetzt, dass das Antwort-`mapping`
  bewusst nicht an das LLM weitergegeben wird.

### Added

- **Benutzerverwaltung mit Rollen** (Migration `018`): `admin_users.role`
  (`admin` | `viewer`). Neue Seite **Benutzer** (`/admin/users`) zum Anlegen,
  Aktivieren/Deaktivieren, Rollenwechsel, Passwort-Reset und Löschen
  (nur Admins). `require_admin` (`backend/admin/auth.py`) schützt alle
  mutierenden Routen; Viewer erhalten 403. Selbst-Deaktivierung/-Löschung/
  Rollenentzug und das Entfernen des letzten aktiven Admins sind gesperrt.
- **Audit-Log** (`audit_log`, Migration `018`): append-only Protokoll *wer/wann/
  was* für alle Konfigurationsänderungen (Entitäten, Muster, Kontextwörter,
  Ausnahmeliste, API-Schlüssel, Modelle, Benutzer) sowie Logins **und
  fehlgeschlagene Logins**. Es speichert **keine** geänderten Werte. Seite
  `/admin/audit` (nur Admins, Filter + Pagination).
- **Anfragen-Tracing (inhaltsfrei)** (`request_trace`, Migration `019`,
  `backend/tracing.py`): pro Anonymisierungs-Anfrage nur Metadaten – Quelle,
  App/Key-Präfix, Eingabelänge, Anzahl und Typ der Maskierungen, Latenz,
  Status und optional ein keyed Input-Hash (HMAC). **Kein** Text, **kein**
  Mapping. Nur `/api/v1/sanitize` wird protokolliert — die Admin-Testseite
  (`/admin/sanitize/api`) bewusst **nicht**, da sie bei jedem Tippen auslöst.
  Steuerung über `backend/config.py` / Env: `TRACE_ENABLED` (Default `true`),
  `TRACE_RETENTION_DAYS` (Default `7`, Löschung beim Start), `TRACE_HMAC_SECRET`
  (Hash nur bei gesetztem Secret). Seite `/admin/traces` (nur Admins).
- **API-Schlüssel für die JSON-API** (Migration `017`): `/api/v1/sanitize` und
  `/api/v1/reload` verlangen jetzt einen Schlüssel
  (`Authorization: Bearer <key>` oder `X-API-Key`). Schlüssel werden im
  Admin-UI unter **API-Schlüssel** erzeugt (`backend/security.py`,
  `backend/admin/routes.py`) – Bezeichnung pro App, mehrere Schlüssel möglich,
  an-/ausschaltbar und löschbar. Gespeichert wird nur der bcrypt-Hash; der
  Klartext wird **einmalig** beim Erzeugen angezeigt. Solange kein aktiver
  Schlüssel existiert, antwortet die API mit **401** (fail-closed).
- **Sanitize-Seite hinter dem Login**: Die bisher öffentliche `/sanitize`-Seite
  ist jetzt `GET /admin/sanitize` und nur für eingeloggte Admins erreichbar.
  Sie spricht den neuen same-origin Proxy `POST /admin/sanitize/api` an
  (Session-Auth), sodass im Browser kein Schlüssel liegt. Der öffentliche
  `public_router` / `backend/views/public.py` entfällt; Sidebar- und
  Dashboard-Links zeigen auf `/admin/sanitize`.
- **README**: Ausnahmeliste, API-Schlüssel-Verwaltung und die
  login-geschützte Testseite dokumentiert; Hinweis ergänzt, dass
  `recognizers_count` ein grober Indikator und kein exakter Entitätszähler ist.
- **OpenWebUI-Doku: Antwort-De-Anonymisierung** — neuer Abschnitt
  „Antwort-De-Anonymisierung mit dem `mapping`" in `docs/OpenWebUI.md`:
  erweiterter Filter-Code, der das `mapping` in `inlet()` im
  `__metadata__`-Dict ablegt und in `outlet()` die Platzhalter der LLM-Antwort
  clientseitig durch die Originalwerte ersetzt (inkl. Einschränkungen: kein
  `/api/chat/completed`, nur aktuelle Anfrage). Beide Filter-Varianten senden
  jetzt den API-Schlüssel via `api_key`-Valve mit.
- **Ausnahmeliste mit sinnvollen Vorbelegungen**: Migration `016` seedet die
  bekannten, von spaCy fehlklassifizierten Feldbezeichnungen (siehe oben),
  sodass der Dienst ab Werk keine Label-Wörter mehr maskiert. Die Einträge
  sind im Admin-UI unter **Ausnahmeliste** sichtbar und editierbar.

### Security

- **`/api/v1/sanitize` und `/api/v1/reload` sind ab Werk gesperrt**: Ohne
  aktiven API-Schlüssel liefern sie 401. Die zuvor öffentliche, login-freie
  `/sanitize`-Seite ist entfernt bzw. hinter den Admin-Login verschoben.
- **Sichtbarkeit nach Rolle**: Viewer sehen in der UI keine mutierenden
  Schaltflächen, und Benutzer-, Audit- und Trace-Seiten sind ausschließlich für
  Admins erreichbar. Der Server erzwingt dies unabhängig von der UI (403).
- **Tracing speichert bewusst keine Inhalte** (kein Rohtext, kein `mapping`) und
  unterliegt einer automatischen Aufbewahrungsfrist – Rohtext-/Mapping-Logging
  wäre mit Blick auf Art. 5/9 DSGVO nicht vertretbar.

## [1.0.0] — 2026-10-02

### Changed

- **Datenmodell vereinfacht: Entitäten sind jetzt die zentrale Einheit**
  (Migration `013`). Die Zwischenebene „Erkennungsregel/Recognizer" ist
  entfernt; Muster und Kontextwörter hängen über `entity_id` direkt an der
  Entität. Damit entfallen die 9 wirkungslosen `spacy_*`/`builtin_*`-
  Platzhalterzeilen, und die Erkennung ist ein Konzept statt vier. Die
  Transformer-Schalter liegen in der neuen Tabelle `detector_models`.
  Admin-UI: Entitäten-Liste → Detailseite je Entität mit Mustern,
  Kontextwörtern und Muster-Tester; „Erkennungsregeln" ist aus der Sidebar
  entfernt.
- **Tote Entitäten mit Default-Mustern versorgt** (Migration `014`):
  `IBAN_CODE` bekommt eine IBAN-Regex (`DE…` → `[SENSITIV]`), das
  Datumsmuster zieht von `MEDICAL_CONTEXT` auf `DATE_TIME` um (Datum wird nun
  `[DATUM/ZEIT]` statt `[MED_IDENTIFIKATOR]`), und die nie erkannte Entität
  `FALLNUMMER` wird entfernt (Fallnummern fängt weiterhin `MEDICAL_CONTEXT`).
  Damit hat nach der Migration jede Entität eine reale Erkennungsquelle.
- **API-Pfade in der Doku korrigiert**: Der Sanitize/Reload-Endpunkt heißt
  `/api/v1/sanitize` bzw. `/api/v1/reload` (nicht `/api/v1/entityguard/*`);
  README, AGENTS und `docs/OpenWebUI.md` waren hier falsch und hätten die
  OpenWebUI-Einbindung brechen lassen.

### Added

- **Anrede-basiertes Personennamen-Muster** (Migration `015`): Die deutsche
  spaCy-NER erkennt Namen wie „Stolz" oft nur isoliert, nicht im Satz
  („Frau Stolz aus …"). Ein Default-Muster `anrede_name` fängt
  Anrede/Titel + großgeschriebenen Namen (`Herr`, `Frau`, `Patient`,
  `Dr.`, `Prof.`, …) deterministisch — auch ohne KI-Modell. Der Name-Teil
  nutzt `(?-i:…)`, damit Presidios globales IGNORECASE keine Kleinschreibung
  („aus", „ist") verschluckt.
- **Cache-Busting für statische Assets** — `admin.css`/`admin.js` werden mit
  ihrer mtime als Query (`?v=…`) ausgeliefert (`backend/assets.py`,
  Jinja-Global `asset_url`). Vorher blieb nach einem Update die alte
  `admin.js` im Browser-Cache hängen, wodurch z. B. der Regex-Umschalter auf
  der Entitätsseite „ohne Funktion" erschien.
- **Erkennungsquellen-Anzeige** — Entitäten-Liste und -Detailseite zeigen,
  wodurch eine Entität tatsächlich erkannt wird: `Muster`, `spaCy`/`Presidio`
  (Standard-Engines) und `Modell: …` (nur **aktive** Transformer). Entitäten
  ohne jede Quelle werden als **„⚠ nicht erkannt"** hervorgehoben, mit
  Warnhinweis auf der Detailseite.
- **Regex-Vereinfachung**: Muster lassen sich auf der Entitäts-Detailseite
  als **Stichwortliste** eingeben (komma-/zeilengetrennt → automatischer
  Wortgrenzen-Regex, in `patterns.keywords` gespeichert) oder weiterhin als
  Rohregex. Ein-Klick-**Vorlagen** (Telefon DE, IBAN, Datum, PLZ, E-Mail,
  Straße+PLZ Ort) füllen den Regex-Modus; der **Muster-Tester** zeigt Treffer
  mit Position und erlaubt das direkte Übernehmen eines Musters per Klick.
- **Split-View-Sanitize-Seite** (`/sanitize`) — zweispaltige Ansicht: links
  Text schreiben oder `.txt`/`.md` per Button bzw. Drag & Drop laden, rechts
  erscheint die anonymisierte Version live beim Tippen (600 ms Debounce).
  Erkannte Platzhalter sind hervorgehoben, Hover zeigt den Originalwert;
  Entitäts-Chips und Kopieren-Button inklusive. Die Seite füllt die volle
  Fensterhöhe (Eingabe/Ausgabe wachsen mit dem Fenster). Per Sidebar und
  Dashboard-Schnellzugriff erreichbar; die Seite bleibt öffentlich (kein
  Login), eingeloggte Admins sehen die Sidebar.
- **Auswahlbarer Transformer-Modelle** — vier Modelle, verwaltet über eine
  eigene Admin-Seite **Modelle** (`/admin/modelle`) mit einfachen An/Aus-
  Schaltern (Migrations `011`/`012`, Schalter seit `013` in `detector_models`);
  Umschalten baut den Analyzer sofort neu (kein Neustart, kein separater
  Reload):
  - `transformer_ner_fhswf` (fhswf/bert_de_ner, 110M): freie Namen, Orte,
    Organisationen in Fließtext — 65 % → 87 % Recall vs. spaCy allein,
    ~77 ms/CPU-Call, ~14 ms GPU
  - `transformer_pii_openmed_small` (OpenMed PII German 44M): strukturiertes
    PII als Sicherheitsnetz über den Regex-Patterns (Adressen, Geburtsdatum,
    IBAN, E-Mail, Telefon), ~111 ms/CPU-Call, ~18 ms GPU
  - `transformer_pii_openmed_base` (184M, F1 0.963) und
    `transformer_pii_openmed_large` (434M, F1 0.976): genauere Varianten mit
    **„GPU empfohlen"**-Kennzeichnung; ohne CUDA ~167 ms bzw. ~680 ms/CPU-Call
    (Large ~11× langsamer als auf GPU)
  - Alle laufen parallel zu spaCy + Mustern; mehrere Modelle gleichzeitig
    aktiv sind erlaubt. Alle standardmäßig inaktiv (spaCy + Muster: ~6 ms).
    Modell und Entitäts-Zuordnung sind im Code definiert (`BERT_MODEL_REGISTRY`),
    die Admin-Seite schaltet sie nur an/aus.
  - Die Admin-Seite zeigt einen Live-CUDA-Status und je Modell ein
    „GPU empfohlen"-Badge. `scripts/benchmark_all_models.py` erzeugt die
    CPU/GPU-Latenztabelle für alle Registry-Modelle (Subprozess pro Lauf,
    mit Warmup) und belegt damit die GPU-Empfehlung.
- **ORGANIZATION-Entität** (Platzhalter `[ORGANISATION]`) — vorher wurden
  Organisationen-Treffer der Modelle still verworfen, weil die Entität
  fehlte.
- **Changelog- & Release-System** — `CHANGELOG.md` (Keep a Changelog),
  `scripts/bump_version.py` (Version-Bump + CHANGELOG-Verschiebung +
  Git-Tag via `--commit`) und `.github/workflows/release.yml` (Tag-Push →
  GitHub Release mit den Notes aus der CHANGELOG-Sektion).

### Changed

- **Projektstruktur** — Code aufgeteilt in `backend/` (Admin, Analyzer,
  Datenbank, API-Views) und `frontend/` (statische Assets, Jinja2-Templates);
  `main.py` bleibt im Projekt-Root. Alle Imports von `src.*` auf `backend.*`
  umgezogen, Dockerfile- und Tailwind-Build-Pfade angepasst.

### Fixed

- **Transformer-Device-Auswahl auf CPU-Maschinen** — transformers ≥ 4.5x
  lehnt Integer-Devices ab (`-1` für CPU); die Analyzer-Initialisierung
  schlug ohne GPU still fehl. Jetzt: String-Specs (`cpu`/`cuda`) mit
  Auto-Erkennung, optional `BERT_NER_DEVICE` als Override.
- **Leerzeichen-Verlust beim Transformer-Masking** — Modell-Spans enthielten
  führende Leerzeichen, wodurch Wörter im Ausgabetext verklebten
  („Patient[NAME_1]“). Spans werden jetzt getrimmt („Patient [NAME_1]“).

### Security

- Keine sicherheitsrelevanten Änderungen in diesem Release. (Der Fail-Closed-
  Grundsatz von `/api/v1/entityguard/sanitize` ist unverändert.)

[Unreleased]: https://github.com/s2a-open-technologies/entityguard/compare/v1.3.4...HEAD
[1.3.4]: https://github.com/s2a-open-technologies/entityguard/compare/v1.3.3...v1.3.4
[1.3.3]: https://github.com/s2a-open-technologies/entityguard/compare/v1.3.2...v1.3.3
[1.3.2]: https://github.com/s2a-open-technologies/entityguard/compare/v1.3.1...v1.3.2
[1.3.1]: https://github.com/s2a-open-technologies/entityguard/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/s2a-open-technologies/entityguard/compare/v1.2.2...v1.3.0
[1.2.2]: https://github.com/s2a-open-technologies/entityguard/compare/v1.2.1...v1.2.2
[1.2.1]: https://github.com/s2a-open-technologies/entityguard/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/s2a-open-technologies/entityguard/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/s2a-open-technologies/entityguard/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/s2a-open-technologies/entityguard/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/s2a-open-technologies/entityguard/compare/v0.6.0...v1.0.0