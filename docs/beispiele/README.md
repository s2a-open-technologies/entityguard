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
uv run docs/beispiele/pdf_anonymisieren.py ordner/ --out ergebnis --dpi 200
```

Je PDF entstehen `<name>.anonymisiert.pdf` (geschwärzt, nur noch als Bild) und `<name>.mapping.json` (Platzhalter → Originalwert je Seite).

Ablauf: Seite als PNG rendern (PyMuPDF) → `POST /api/v1/sanitize/image` → geschwärztes PNG aus `sanitized_image_base64` dekodieren → zu PDF zusammensetzen.

## Hinweise

- **Fail-Closed:** Bei einem Fehler (`raise_for_status`) wird die Seite nie unverändert weitergegeben.
- **Datenschutz:** Die `mapping.json` enthält Klartext. Wie die Originale behandeln.
- **Platzhalter** beginnen pro Seite bei `_1`, da jede Seite ein eigener Aufruf ist.
- **Beta:** Geschwärzte Dateien vor der Weitergabe prüfen. Die anonymisierte PDF ist ein reines Bild, der Text ist nicht mehr auswählbar.
- **Auflösung:** `--dpi 150` ist ein guter Start. Kleine Schrift braucht 200 oder mehr, kostet aber Zeit.
