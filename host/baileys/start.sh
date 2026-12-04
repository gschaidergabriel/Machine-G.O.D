#!/usr/bin/env bash
# starts the local Baileys test gateway on 127.0.0.1:8866; QR appears as ~/mgd/baileys/qr.png (scan from the TEST phone: WhatsApp > Linked devices)
cd "$(dirname "$0")" && exec setsid nohup node wa_baileys.mjs >> gateway.log 2>&1
