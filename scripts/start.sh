#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

HOST="0.0.0.0"
PORT="${PORT:-8000}"
USE_HTTPS=true

while [[ $# -gt 0 ]]; do
  case "$1" in
    --http)
      USE_HTTPS=false
      shift
      ;;
    --port)
      PORT="${2:?Missing value for --port}"
      shift 2
      ;;
    -h|--help)
      echo "Usage: $0 [--http] [--port PORT]"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      echo "Usage: $0 [--http] [--port PORT]" >&2
      exit 1
      ;;
  esac
done

PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Error: Virtual environment not found at $PYTHON_BIN" >&2
  exit 1
fi

detect_lan_ip() {
  "$PYTHON_BIN" -c '
import socket
for target in [("8.8.8.8", 80), ("192.168.1.1", 80), ("10.0.0.1", 80)]:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(target)
        ip = s.getsockname()[0]
        s.close()
        if not ip.startswith("127."):
            print(ip)
            break
    except OSError:
        pass
else:
    print("127.0.0.1")
'
}

LAN_IP="$(detect_lan_ip)"

if [[ "$USE_HTTPS" == true ]]; then
  CERT_FILE="$PROJECT_DIR/certs/cert.pem"
  KEY_FILE="$PROJECT_DIR/certs/key.pem"
  NEED_CERT=false

  if [[ ! -f "$CERT_FILE" || ! -f "$KEY_FILE" ]]; then
    NEED_CERT=true
  elif ! openssl x509 -in "$CERT_FILE" -noout -checkend 0 >/dev/null 2>&1; then
    NEED_CERT=true
  elif ! openssl x509 -in "$CERT_FILE" -noout -text 2>/dev/null | grep -qE "IP Address:${LAN_IP//./\\.}(,|[[:space:]]|$)"; then
    NEED_CERT=true
  fi

  if [[ "$NEED_CERT" == true ]]; then
    "$PROJECT_DIR/scripts/gen_certs.sh" "$LAN_IP"
  fi

  echo "Starting TetoHelps (HTTPS)..."
  echo "  Desktop: https://127.0.0.1:${PORT}"
  echo "  LAN:     https://${LAN_IP}:${PORT}"
  exec "$PYTHON_BIN" -m uvicorn backend.main:app \
    --host "$HOST" --port "$PORT" \
    --ssl-keyfile "$KEY_FILE" --ssl-certfile "$CERT_FILE"
else
  echo "Starting TetoHelps (HTTP)..."
  echo "  Desktop: http://127.0.0.1:${PORT}"
  echo "  LAN:     http://${LAN_IP}:${PORT}"
  exec "$PYTHON_BIN" -m uvicorn backend.main:app --host "$HOST" --port "$PORT"
fi
