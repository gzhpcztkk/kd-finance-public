#!/usr/bin/env zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT_DIR/.env.local"

if [[ -f "$ENV_FILE" ]]; then
  while IFS='=' read -r key value; do
    key="${key#"${key%%[![:space:]]*}"}"
    key="${key%"${key##*[![:space:]]}"}"
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%"${value##*[![:space:]]}"}"
    value="${value%\"}"
    value="${value#\"}"
    value="${value%\'}"
    value="${value#\'}"

    case "$key" in
      TUSHARE_TOKEN)
        if [[ -z "${TUSHARE_TOKEN:-}" ]]; then
          export TUSHARE_TOKEN="$value"
        fi
        ;;
      TUSHARE_API_URL)
        if [[ -z "${TUSHARE_API_URL:-}" ]]; then
          export TUSHARE_API_URL="$value"
        fi
        ;;
    esac
  done < "$ENV_FILE"
fi

if [[ -z "${TUSHARE_TOKEN:-}" ]]; then
  echo "Missing TUSHARE_TOKEN in environment or .env.local" >&2
  exit 2
fi

API_URL="${TUSHARE_API_URL:-https://api.tushare.pro}"
API_NAME="${1:?usage: scripts/tushare_query.sh <api_name> [params_json] [fields]}"
if [[ $# -ge 2 ]]; then
  PARAMS_JSON="$2"
else
  PARAMS_JSON="{}"
fi
FIELDS="${3:-}"

export API_NAME PARAMS_JSON FIELDS

REQUEST_URL="${API_URL%/}/"

python3 - <<'PY' | curl -s --noproxy '*' --http1.1 --compressed --connect-timeout 8 -X POST "$REQUEST_URL" -H "Content-Type: application/json" -H "Accept-Encoding: gzip" --data-binary @-
import json
import os

api_name = os.environ["API_NAME"]
params_json = os.environ["PARAMS_JSON"]
fields = os.environ["FIELDS"]
try:
    params = json.loads(params_json)
except json.JSONDecodeError as exc:
    raise SystemExit(f"params_json is not valid JSON: {exc}") from exc

payload = {
    "api_name": api_name,
    "token": os.environ["TUSHARE_TOKEN"],
    "params": params,
    "fields": fields,
}
print(json.dumps(payload, ensure_ascii=False))
PY
