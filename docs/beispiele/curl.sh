#!/usr/bin/env bash
# Beispiele für die EntityGuard-API mit curl.
#   export ENTITYGUARD_API_KEY=eg_...
#   bash docs/beispiele/curl.sh [datei.pdf|bild.png]
set -euo pipefail
URL="${ENTITYGUARD_URL:-http://localhost:9500}"
KEY="${ENTITYGUARD_API_KEY:?ENTITYGUARD_API_KEY setzen}"

echo "== Health (ohne Schlüssel)"
curl -s "$URL/health"; echo

echo "== Text"
curl -s -X POST "$URL/api/v1/sanitize" \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"text": "Max Mustermann, max@example.de", "reuse_placeholders": true}'; echo

if [ "${1:-}" ]; then
  # PDF oder Bild (PNG, JPEG, WebP) als Multipart-Upload; der Server erkennt pro Seite Textebene oder OCR
  echo "== Dokument: $1 -> antwort.json (+ seite1.png)"
  curl -s -X POST "$URL/api/v1/sanitize/documents" \
    -H "X-API-Key: $KEY" -F "file=@$1" -F "output=images" -o antwort.json
  python3 -c 'import json,base64; d=json.load(open("antwort.json")); open("seite1.png","wb").write(base64.b64decode(d["pages"][0]["sanitized_image_base64"])); print(d["page_count"], "Seiten;", json.dumps(d["mapping"], ensure_ascii=False))'
  echo "   (PDF direkt: -F output=pdf -o ergebnis.pdf; nur Text: -F output=text)"
fi
