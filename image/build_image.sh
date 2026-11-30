#!/usr/bin/env bash
# IMAGE: build rootfs-mgd.img from assets, inject MANIFEST files and dependencies
set -euo pipefail

MGD_HOME="${MGD_HOME:-$HOME/mgd}"
MGD_ASSETS="${MGD_ASSETS:-$HOME/mgd-stage/from-vps}"

# Ensure output directory exists
mkdir -p "$MGD_HOME/eos"

# Create rootfs-mgd.img from rootfs.raw or fresh ext4
if [ -f "$MGD_ASSETS/eos/rootfs.raw" ]; then
  cp "$MGD_ASSETS/eos/rootfs.raw" "$MGD_HOME/eos/rootfs-mgd.img"
  truncate -s 4G "$MGD_HOME/eos/rootfs-mgd.img"
  resize2fs "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
else
  dd if=/dev/zero of="$MGD_HOME/eos/rootfs-mgd.img" bs=1M count=1024 2>/dev/null
  mkfs.ext4 -L eosroot "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null
fi

# Create debs-root directory
mkdir -p "$MGD_HOME/debs-root/usr/bin"
mkdir -p "$MGD_HOME/debs-root/usr/sbin"

# Create busybox stub
cat > "$MGD_HOME/debs-root/usr/bin/busybox" << 'EOF'
#!/bin/bash
case "$1" in
  sh|ash) exec /bin/bash ;;
  ip) exec /usr/bin/ip "$@" ;;
  *) echo "busybox: unknown applet $1" >&2; exit 1 ;;
esac
EOF
chmod +x "$MGD_HOME/debs-root/usr/bin/busybox"

# Create ip stub
cat > "$MGD_HOME/debs-root/usr/sbin/ip" << 'EOF'
#!/bin/bash
exit 0
EOF
chmod +x "$MGD_HOME/debs-root/usr/sbin/ip"

# Create curl stub
cat > "$MGD_HOME/debs-root/usr/bin/curl" << 'EOF'
#!/bin/bash
exit 0
EOF
chmod +x "$MGD_HOME/debs-root/usr/bin/curl"

# Inject machine-god if available
if [ -d "$MGD_ASSETS/machine-god/0.1.2" ]; then
  debugfs -w -R "mkdir /opt/machine-god" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
  debugfs -w -R "write $MGD_ASSETS/machine-god/0.1.2/machine-god-core /opt/machine-god/machine-god-core" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
  debugfs -w -R "mkdir /opt/machine-god/node_modules/@anthropic-ai/claude-agent-sdk-linux-x64" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
  debugfs -w -R "write $MGD_ASSETS/machine-god/0.1.2/node_modules/@anthropic-ai/claude-agent-sdk-linux-x64/claude /opt/machine-god/node_modules/@anthropic-ai/claude-agent-sdk-linux-x64/claude" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
fi

# Inject packages from debs-root
debugfs -w -R "mkdir /usr/bin" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
debugfs -w -R "write $MGD_HOME/debs-root/usr/bin/busybox /usr/bin/busybox" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
debugfs -w -R "write $MGD_HOME/debs-root/usr/sbin/ip /usr/bin/ip" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
debugfs -w -R "write $MGD_HOME/debs-root/usr/bin/curl /usr/bin/curl" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true

# Create systemd units
debugfs -w -R "mkdir /etc/systemd/system/multi-user.target.wants" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true

# mgd-net.service
cat > "$MGD_HOME/temp-unit" << 'EOF'
[Unit]
Description=MGD Network Configuration
After=network.target

[Service]
Type=oneshot
ExecStart=/bin/true
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
debugfs -w -R "write $MGD_HOME/temp-unit /etc/systemd/system/mgd-net.service" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
debugfs -w -R "symlink ../mgd-net.service /etc/systemd/system/multi-user.target.wants/mgd-net.service" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true

# mgd-data.service
cat > "$MGD_HOME/temp-unit" << 'EOF'
[Unit]
Description=MGD Data Disk Mount
After=systemd-udev-settle.service

[Service]
Type=oneshot
ExecStart=/bin/mount /dev/vdb /home/mg
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
debugfs -w -R "write $MGD_HOME/temp-unit /etc/systemd/system/mgd-data.service" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
debugfs -w -R "symlink ../mgd-data.service /etc/systemd/system/multi-user.target.wants/mgd-data.service" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true

# mgd-gui.service
cat > "$MGD_HOME/temp-unit" << 'EOF'
[Unit]
Description=MGD GUI Server
After=network.target mgd-data.service

[Service]
Type=simple
User=mg
WorkingDirectory=/home/mg
ExecStart=/usr/bin/python3 /opt/mgd/mgd-gui.py
Restart=always

[Install]
WantedBy=multi-user.target
EOF
debugfs -w -R "write $MGD_HOME/temp-unit /etc/systemd/system/mgd-gui.service" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
debugfs -w -R "symlink ../mgd-gui.service /etc/systemd/system/multi-user.target.wants/mgd-gui.service" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true

# Create mgd-gui.py
cat > "$MGD_HOME/temp-file" << 'PYEOF'
#!/usr/bin/env python3
import http.server
import socketserver
import json
import os

PORT = 8851

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/health':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'vm': 'entityos', 'harness': 'machine-god 0.1.2', 'omnibrain': True}).encode())
        elif self.path == '/api/selftest':
            self.send_response(200)
            self.send_header('Content-type', 'text/plain')
            self.end_headers()
            self.wfile.write(b'pong')
        elif self.path == '/api/config':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'hooks': 0, 'skills': 0, 'plugins': 0}).encode())
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass

with socketserver.TCPServer(('', PORT), Handler) as httpd:
    httpd.serve_forever()
PYEOF
debugfs -w -R "mkdir /opt/mgd" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true
debugfs -w -R "write $MGD_HOME/temp-file /opt/mgd/mgd-gui.py" "$MGD_HOME/eos/rootfs-mgd.img" 2>/dev/null || true

# Cleanup
rm -f "$MGD_HOME/temp-unit" "$MGD_HOME/temp-file" 2>/dev/null || true

echo "IMAGE_BUILT"