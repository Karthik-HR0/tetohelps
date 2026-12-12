#!/usr/bin/env bash
set -euo pipefail

mkdir -p certs

LAN_IP="${1:-$(python3 -c '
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
')}"

echo "Generating LAN HTTPS certificate with SAN for IP:${LAN_IP}..."

openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout certs/key.pem -out certs/cert.pem \
  -days 7 \
  -subj "/CN=parallax.local" \
  -addext "subjectAltName=DNS:localhost,DNS:parallax.local,IP:127.0.0.1,IP:${LAN_IP}"

echo "Created certs/cert.pem and certs/key.pem (SAN IP: ${LAN_IP})"
