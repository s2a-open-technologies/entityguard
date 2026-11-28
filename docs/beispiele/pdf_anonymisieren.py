# /// script
# requires-python = ">=3.10"
# dependencies = ["pymupdf", "requests"]
# ///
"""PDFs an EntityGuard schicken und maskierte PDFs speichern.

Der Server übernimmt alles (POST /api/v1/sanitize/documents, Multipart-Upload; der Endpunkt nimmt auch einzelne Bilder): Er liest pro Seite
selbst die Textebene oder macht OCR und liefert die maskierten Seiten als Bilder zurück.
Dieses Skript setzt daraus eine neue PDF zusammen und speichert das Mapping.

Aufruf:
  export ENTITYGUARD_API_KEY=eg_...
  uv run docs/beispiele/pdf_anonymisieren.py akte1.pdf akte2.pdf
  uv run docs/beispiele/pdf_anonymisieren.py ordner/            # alle *.pdf im Ordner
  uv run docs/beispiele/pdf_anonymisieren.py a.pdf --out ergebnis

Ohne uv: pip install pymupdf requests, dann python docs/beispiele/pdf_anonymisieren.py ...
(PyMuPDF wird nur zum Zusammensetzen der Ergebnis-PDF gebraucht. Wer nur die PNGs oder
den Text will, braucht nur requests.)

Hinweis: Das mapping enthält die Originalwerte im Klartext. Behandeln Sie die
*.mapping.json wie die Originaldokumente.
"""

import argparse
import base64
import json
import os
import sys
from pathlib import Path

import pymupdf
import requests

BASE_URL = os.environ.get("ENTITYGUARD_URL", "http://localhost:9500").rstrip("/")
API_KEY = os.environ.get("ENTITYGUARD_API_KEY", "")


def pdf_anonymisieren(pdf: Path, ziel: Path) -> None:
    with pdf.open("rb") as f:
        antwort = requests.post(
            f"{BASE_URL}/api/v1/sanitize/documents",
            headers={"Authorization": f"Bearer {API_KEY}"},
            files={"file": (pdf.name, f, "application/pdf")},
            data={"output": "images", "reuse_placeholders": "true"},
            timeout=1800,  # große PDFs brauchen Zeit: ca. 0,5 s (Textebene) bis 1,5 s (OCR) je Seite
        )
    # Fail-Closed: bei einem Fehler gibt es kein Ergebnis. Nie das Original weiterreichen.
    antwort.raise_for_status()
    doc = antwort.json()

    ergebnis = pymupdf.open()
    for seite in doc["pages"]:
        for w in seite["warnings"]:
            print(f"    Seite {seite['page']}: Warnung: {w}")
        png = base64.b64decode(seite["sanitized_image_base64"])
        # Seite in der Größe des gerenderten Bildes (150 dpi -> Punkte)
        neu = ergebnis.new_page(width=seite["width"] * 72 / 150, height=seite["height"] * 72 / 150)
        neu.insert_image(neu.rect, stream=png)
        print(f"  Seite {seite['page']}/{doc['page_count']}: {seite['redactions']} Boxen, Quelle {seite['source']}")

    ergebnis.set_metadata({})
    ziel.mkdir(parents=True, exist_ok=True)
    ausgabe = ziel / f"{pdf.stem}.anonymisiert.pdf"
    ergebnis.save(ausgabe)
    (ziel / f"{pdf.stem}.mapping.json").write_text(
        json.dumps(doc["mapping"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"  -> {ausgabe} ({doc['text_layer_pages']} Seiten aus Textebene, "
        f"{doc['ocr_pages']} per OCR, {doc['latency_ms'] / 1000:.1f} s)"
    )


def pdfs_sammeln(pfade: list[str]) -> list[Path]:
    gefunden: list[Path] = []
    for p in map(Path, pfade):
        gefunden += sorted(p.glob("*.pdf")) if p.is_dir() else [p]
    return gefunden


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pfade", nargs="+", help="PDF-Dateien und/oder Ordner")
    parser.add_argument("--out", default="anonymisiert", help="Ausgabeordner")
    args = parser.parse_args()

    if not API_KEY:
        print("ENTITYGUARD_API_KEY ist nicht gesetzt.", file=sys.stderr)
        return 2

    fehler = 0
    for pdf in pdfs_sammeln(args.pfade):
        print(pdf)
        try:
            pdf_anonymisieren(pdf, Path(args.out))
        except Exception as e:  # eine kaputte PDF stoppt nicht den ganzen Stapel
            fehler += 1
            print(f"  FEHLER: {e}", file=sys.stderr)
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
