#!/usr/bin/env bash
# Beispiele für die EntityGuard-API mit curl.
#   export ENTITYGUARD_API_KEY=eg_...
#   bash docs/beispiele/curl.sh [bild.png]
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
  echo "== Bild: $1 -> geschwaerzt.png"
  base64 -w0 "$1" > /tmp/eg_bild.b64
  printf '{"image_base64": "%s"}' "$(cat /tmp/eg_bild.b64)" |
    curl -s -X POST "$URL/api/v1/sanitize/image" \
      -H "X-API-Key: $KEY" -H "Content-Type: application/json" -d @- |
    python3 -c 'import sys,json,base64; d=json.load(sys.stdin); open("geschwaerzt.png","wb").write(base64.b64decode(d.pop("sanitized_image_base64"))); print(json.dumps(d["mapping"],ensure_ascii=False))'
  rm -f /tmp/eg_bild.b64
fi
