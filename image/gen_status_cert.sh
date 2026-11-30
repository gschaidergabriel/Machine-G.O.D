#!/usr/bin/env bash
# local CA + leaf cert for the guest-local status.claude.com answer (trusted only inside the guest); generated once, never committed.
# A two-tier chain is required: rustls/webpki rejects a CA certificate used as the server certificate.
set -euo pipefail
D="$(dirname "$(readlink -f "$0")")/../guest/generated"; mkdir -p "$D"
[ -f "$D/status-cert.pem" ] && [ -f "$D/status-key.pem" ] && [ -f "$D/status-ca.pem" ] && exit 0
cd "$D"
openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=MGD local CA" -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" -keyout ca-key.pem -out status-ca.pem 2>/dev/null
openssl req -newkey rsa:2048 -nodes -subj "/CN=status.claude.com" -keyout status-key.pem -out leaf.csr 2>/dev/null
printf 'basicConstraints=critical,CA:FALSE\nsubjectAltName=DNS:status.claude.com\nextendedKeyUsage=serverAuth\nkeyUsage=critical,digitalSignature,keyEncipherment\n' > leaf.ext
openssl x509 -req -in leaf.csr -CA status-ca.pem -CAkey ca-key.pem -CAcreateserial -days 3650 -extfile leaf.ext -out status-cert.pem 2>/dev/null
chmod 600 status-key.pem ca-key.pem
echo STATUS_CERT_OK
