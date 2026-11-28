# Beispiele: EntityGuard-API ansprechen

Alle Beispiele lesen **`ENTITYGUARD_API_KEY`** (Schlüssel aus dem Admin-Bereich) und optional **`ENTITYGUARD_URL`** (Standard `http://localhost:9500`). Referenz: [`../api.md`](../api.md).

```bash
export ENTITYGUARD_API_KEY=eg_...
```

| Datei | Zweck |
|---|---|
| [`entityguard_api.ipynb`](entityguard_api.ipynb) | **Jupyter Notebook**: Text, Bild und mehrere PDFs Schritt für Schritt, mit Vorschau |
| [`pdf_anonymisieren.py`](pdf_anonymisieren.py) | Kommandozeile: mehrere PDFs → Bilder → API → geschwärzte PDFs |
| [`text_anonymisieren.py`](text_anonymisieren.py) | Text maskieren und Platzhalter zurücksetzen |
| [`curl.sh`](curl.sh) | Dieselben Aufrufe mit curl |

## Notebook

```bash
uv run --with jupyterlab --with requests --with pymupdf --with pillow jupyter lab docs/beispiele/entityguard_api.ipynb
```

Ohne uv: `pip install jupyterlab requests pymupdf pillow`, dann `jupyter lab`. Das Notebook erzeugt Demo-PDFs, falls kein Ordner `beispiel_pdfs/` existiert.

## Mehrere PDFs per Skript

```bash
uv run docs/beispiele/pdf_anonymisieren.py akte1.pdf akte2.pdf
uv run docs/beispiele/pdf_anonymisieren.py ordner/ --out ergebnis
```

Je PDF entstehen `<name>.anonymisiert.pdf` (geschwärzt, nur noch als Bild) und `<name>.mapping.json` (Platzhalter → Originalwert für das ganze Dokument).

Ablauf: PDF per Multipart an `POST /api/v1/sanitize/documents` → der Server liest pro Seite die Textebene oder macht OCR und liefert die maskierten Seiten als PNG zurück → das Skript setzt daraus die neue PDF zusammen. Das `mapping` gilt für das ganze Dokument.

## Hinweise

- **Fail-Closed:** Bei einem Fehler (`raise_for_status`) wird die Seite nie unverändert weitergegeben.
- **Datenschutz:** Die `mapping.json` enthält Klartext. Wie die Originale behandeln.
- **Platzhalter** sind über das ganze Dokument durchnummeriert (dieselbe Person = derselbe Platzhalter auf allen Seiten).
- **Geschwindigkeit:** ca. 0,5 s pro Seite mit Textebene, ca. 1,5 s pro gescannter Seite (GPU). Seiten mit größeren eingebetteten Bildern werden mit OCR gelesen, weil Bilder Text enthalten können, den die Textebene nicht kennt.
- **Beta:** Geschwärzte Dateien vor der Weitergabe prüfen. Die anonymisierte PDF ist ein reines Bild, der Text ist nicht mehr auswählbar.
- **Auflösung:** Der Server rendert mit `ENTITYGUARD_DOCUMENT_DPI` (Standard 150).
