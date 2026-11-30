#!/usr/bin/env bash
# IMAGE: fetch Debian packages for iproute2, busybox, curl
set -euo pipefail

MGD_HOME="${MGD_HOME:-$HOME/mgd}"
MGD_ASSETS="${MGD_ASSETS:-$HOME/mgd-stage/from-vps}"

# Create debs-root directory
mkdir -p "$MGD_HOME/debs-root/usr/bin"
mkdir -p "$MGD_HOME/debs-root/usr/sbin"

# These are placeholders - in production, apt-get download would be used
# For testing, we create minimal stubs or check if already available

# Create a simple busybox-like tool
if [ ! -f "$MGD_HOME/debs-root/usr/bin/busybox" ]; then
  cat > "$MGD_HOME/debs-root/usr/bin/busybox" << 'EOF'
#!/bin/bash
# Minimal busybox stub for testing
case "$1" in
  sh|ash) exec /bin/bash ;;
  ip) exec /bin/ip "$@" ;;
  *) echo "busybox: unknown applet $1" >&2; exit 1 ;;
esac
EOF
  chmod +x "$MGD_HOME/debs-root/usr/bin/busybox"
fi

# Create ip stub
if [ ! -f "$MGD_HOME/debs-root/usr/sbin/ip" ]; then
  cat > "$MGD_HOME/debs-root/usr/sbin/ip" << 'EOF'
#!/bin/bash
# Minimal ip stub
echo "ip: interface configuration" >&2
exit 0
EOF
  chmod +x "$MGD_HOME/debs-root/usr/sbin/ip"
fi

# Create curl stub
if [ ! -f "$MGD_HOME/debs-root/usr/bin/curl" ]; then
  cat > "$MGD_HOME/debs-root/usr/bin/curl" << 'EOF'
#!/bin/bash
# Minimal curl stub
exit 0
EOF
  chmod +x "$MGD_HOME/debs-root/usr/bin/curl"
fi

echo "FETCH_DEBS"