# /// script
# requires-python = ">=3.10"
# dependencies = ["pymupdf", "requests"]
# ///
"""PDFs seitenweise als Bild an EntityGuard schicken und geschwärzte PDFs speichern.

Ablauf je PDF:
  1. Jede Seite wird zu einem PNG gerendert (PyMuPDF, kein Poppler nötig).
  2. Jedes PNG geht per POST an /api/v1/sanitize/image.
  3. Das geschwärzte PNG aus der Antwort wird zu einer neuen PDF zusammengesetzt.
  4. Die Zuordnung Platzhalter -> Originalwert (mapping) wird als JSON abgelegt.

Aufruf:
  export ENTITYGUARD_API_KEY=eg_...
  uv run docs/beispiele/pdf_anonymisieren.py akte1.pdf akte2.pdf
  uv run docs/beispiele/pdf_anonymisieren.py ordner/            # alle *.pdf im Ordner
  uv run docs/beispiele/pdf_anonymisieren.py a.pdf --out ergebnis --dpi 200

Ohne uv: pip install pymupdf requests, dann python docs/beispiele/pdf_anonymisieren.py ...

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


def seite_zu_png(seite: "pymupdf.Page", dpi: int) -> bytes:
    """Rendert eine PDF-Seite als PNG-Bytes."""
    return seite.get_pixmap(dpi=dpi).tobytes("png")


def bild_anonymisieren(png: bytes, timeout: int = 300) -> dict:
    """Schickt ein PNG an EntityGuard und gibt die JSON-Antwort zurück."""
    antwort = requests.post(
        f"{BASE_URL}/api/v1/sanitize/image",
        headers={"Authorization": f"Bearer {API_KEY}"},
        json={
            "image_base64": base64.b64encode(png).decode("ascii"),
            "reuse_placeholders": True,
        },
        timeout=timeout,
    )
    # Fail-Closed: bei Fehlern gibt es kein Bild. Nie das Original weiterreichen.
    antwort.raise_for_status()
    return antwort.json()


def pdf_anonymisieren(pdf: Path, ziel: Path, dpi: int) -> None:
    quelle = pymupdf.open(pdf)
    ergebnis = pymupdf.open()
    seiten_mapping = []

    for nr, seite in enumerate(quelle, start=1):
        antwort = bild_anonymisieren(seite_zu_png(seite, dpi))
        geschwaerzt = base64.b64decode(antwort["sanitized_image_base64"])

        # Neue Seite in der Größe der Originalseite, Bild füllt sie komplett aus.
        neu = ergebnis.new_page(width=seite.rect.width, height=seite.rect.height)
        neu.insert_image(neu.rect, stream=geschwaerzt)

        seiten_mapping.append({"seite": nr, "mapping": antwort["mapping"]})
        for w in antwort.get("warnings", []):
            print(f"    Seite {nr}: Warnung: {w}")
        print(
            f"  Seite {nr}/{len(quelle)}: {len(antwort['mapping'])} Treffer, "
            f"{antwort['ocr_engine']}/{antwort['ocr_device']}, "
            f"{antwort['latency_ms']:.0f} ms"
        )

    ziel.mkdir(parents=True, exist_ok=True)
    ausgabe = ziel / f"{pdf.stem}.anonymisiert.pdf"
    ergebnis.save(ausgabe)
    (ziel / f"{pdf.stem}.mapping.json").write_text(
        json.dumps(seiten_mapping, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"  -> {ausgabe}")


def pdfs_sammeln(pfade: list[str]) -> list[Path]:
    gefunden: list[Path] = []
    for p in map(Path, pfade):
        gefunden += sorted(p.glob("*.pdf")) if p.is_dir() else [p]
    return gefunden


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pfade", nargs="+", help="PDF-Dateien und/oder Ordner")
    parser.add_argument("--out", default="anonymisiert", help="Ausgabeordner")
    parser.add_argument("--dpi", type=int, default=150, help="Renderauflösung (Standard 150)")
    args = parser.parse_args()

    if not API_KEY:
        print("ENTITYGUARD_API_KEY ist nicht gesetzt.", file=sys.stderr)
        return 2

    fehler = 0
    for pdf in pdfs_sammeln(args.pfade):
        print(pdf)
        try:
            pdf_anonymisieren(pdf, Path(args.out), args.dpi)
        except Exception as e:  # eine kaputte PDF stoppt nicht den ganzen Stapel
            fehler += 1
            print(f"  FEHLER: {e}", file=sys.stderr)
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
