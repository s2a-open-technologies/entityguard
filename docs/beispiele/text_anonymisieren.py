# /// script
# requires-python = ">=3.10"
# dependencies = ["requests"]
# ///
"""Text anonymisieren, später wieder zurückspielen.

  export ENTITYGUARD_API_KEY=eg_...
  uv run docs/beispiele/text_anonymisieren.py
"""

import os

import requests

BASE_URL = os.environ.get("ENTITYGUARD_URL", "http://localhost:9500").rstrip("/")
HEADERS = {"Authorization": f"Bearer {os.environ['ENTITYGUARD_API_KEY']}"}


def anonymisieren(text: str, reuse_placeholders: bool = False) -> dict:
    r = requests.post(
        f"{BASE_URL}/api/v1/sanitize",
        headers=HEADERS,
        json={"text": text, "reuse_placeholders": reuse_placeholders},
        timeout=120,
    )
    r.raise_for_status()  # 401 = Schlüssel fehlt/inaktiv, 500 = Fail-Closed
    return r.json()


def zuruecksetzen(text: str, mapping: dict[str, str]) -> str:
    """Setzt Platzhalter wieder durch die Originalwerte ersetzen (z. B. in der LLM-Antwort)."""
    for platzhalter, original in mapping.items():
        text = text.replace(platzhalter, original)
    return text


if __name__ == "__main__":
    ergebnis = anonymisieren(
        "Max Mustermann (max.mustermann@example.de) wurde am 12.03.1980 in Berlin behandelt.",
        reuse_placeholders=True,
    )
    print(ergebnis["sanitized_text"])
    print(ergebnis["mapping"])
    print(zuruecksetzen(ergebnis["sanitized_text"], ergebnis["mapping"]))
