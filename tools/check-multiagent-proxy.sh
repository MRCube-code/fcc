#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${ANTHROPIC_BASE_URL:-http://127.0.0.1:8082}"
TOKEN="${ANTHROPIC_AUTH_TOKEN:-freecc}"

printf 'Checking proxy health at %s ...\n' "$BASE_URL"
curl --fail --silent --show-error "$BASE_URL/health" | python3 -m json.tool

printf '\nConfigured models (these are the models Claude Code can discover) ...\n'
curl --fail --silent --show-error \
  "$BASE_URL/v1/models" \
  -H "Authorization: Bearer $TOKEN" \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); [print(x.get("id", "?"), " — ", x.get("display_name", "")) for x in d.get("data", [])]'

printf '\nNVIDIA NIM catalog (requires NVIDIA_NIM_API_KEY in .env) ...\n'
if curl --fail --silent --show-error "$BASE_URL/v1/models?catalog=nvidia_nim" \
  -H "Authorization: Bearer $TOKEN" \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); [print(x.get("display_name", x.get("id", "?"))) for x in d.get("data", [])]' 2>/dev/null; then
  :
else
  echo 'NVIDIA catalog unavailable; check key/provider configuration.'
fi

printf '\nCloudflare custom catalog (requires CUSTOM_BASE_URL and CUSTOM_API_KEY) ...\n'
if grep -q '^CUSTOM_BASE_URL="https://api.cloudflare.com/' "$(dirname "$0")/../.env" 2>/dev/null; then
  curl --fail --silent --show-error "$BASE_URL/v1/models?catalog=custom" \
    -H "Authorization: Bearer $TOKEN" \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); [print(x.get("display_name", x.get("id", "?"))) for x in d.get("data", [])]' \
    || echo 'Cloudflare model catalog endpoint did not respond; test a configured model directly.'
else
  echo 'Skipped until Cloudflare custom provider is configured.'
fi
