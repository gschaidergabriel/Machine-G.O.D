#!/usr/bin/env bash
# Machine G.O.D. installer and setup wizard.
#   curl -fsSL https://raw.githubusercontent.com/gschaidergabriel/Machine-G.O.D/main/install.sh | bash
# Options: --unattended  --prefix DIR  --version TAG  --no-desktop  --no-engines  --no-start  --uninstall  --help
# Or from a clone (works offline, everything is in the repo): git clone https://github.com/gschaidergabriel/Machine-G.O.D && cd Machine-G.O.D && ./install.sh
# It installs into your user account (no root), except the system packages, for which it asks for your password once.
set -euo pipefail

REPO="gschaidergabriel/Machine-G.O.D"
VERSION="${MG_VERSION:-latest}"
PREFIX="${MG_PREFIX:-${XDG_DATA_HOME:-$HOME/.local/share}/machine-god}"
CONF_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/machine-god"
KEYS_FILE="${KEYS_FILE:-$HOME/.last-resort/keys.env}"
BIN_DIR="$HOME/.local/bin"
UNATTENDED=0; ENGINES=1; DESKTOP=1; START=1; ACTION=install
SDK_VERSION="0.3.323"   # Claude Agent SDK used by the harness inside the VM, fetched from npm (not redistributed here)
SDK_PKGS=(
  "claude-agent-sdk|sha512-GXIczMzzceNWB+bIImK59hWOQoBWZtSw+AESPc/qbAWmmHM8Wrqb5KvTwWZ07CmjyC/KcPC47nOLxxyHlWqKPA=="
  "claude-agent-sdk-linux-x64|sha512-9M0rnLcCa9sJdZoRCPbjyMOv3raoJm39u348t2ozCgE35Y9e/jGgxy+rG2jfRTaCBILDDrR57ClRQVRlpNeLpQ=="
)
# free model providers the pool brain understands: id|label|key name|where to get a key
PROVIDERS=(
  "nvidia|NVIDIA NIM (recommended)|NVIDIA_NIM_API_KEY|https://build.nvidia.com/settings/api-keys"
  "groq|Groq|GROQ_API_KEY|https://console.groq.com/keys"
  "openrouter|OpenRouter (:free models)|OPENROUTER_API_KEY|https://openrouter.ai/settings/keys"
  "gemini|Google AI Studio (Gemini)|GEMINI_API_KEY|https://aistudio.google.com/apikey"
  "mistral|Mistral|MISTRAL_API_KEY|https://console.mistral.ai/api-keys"
  "tavily|Tavily web search (optional)|TAVILY_API_KEY|https://app.tavily.com/home"
)

while [ $# -gt 0 ]; do
  case "$1" in
    --unattended|-y) UNATTENDED=1 ;;
    --prefix) PREFIX="$2"; shift ;;
    --version) VERSION="$2"; shift ;;
    --no-desktop) DESKTOP=0 ;;
    --no-engines) ENGINES=0 ;;
    --no-start) START=0 ;;
    --uninstall) ACTION=uninstall ;;
    -h|--help) sed -n 2,5p "$0" 2>/dev/null || true; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac; shift
done
case "$PREFIX" in /*) ;; *) PREFIX="$PWD/$PREFIX" ;; esac
[ "$PREFIX" != / ] && [ "$PREFIX" != "$HOME" ] || { echo "refusing prefix $PREFIX" >&2; exit 2; }

# ---------- user interface: whiptail in a terminal, zenity on a desktop, plain text otherwise ----------
UI=plain
if [ "$UNATTENDED" = 0 ]; then
  if [ -t 0 ] && [ -t 1 ] && command -v whiptail >/dev/null; then UI=whiptail
  elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && [ ! -t 1 ] && command -v zenity >/dev/null; then UI=zenity
  elif [ ! -t 0 ] && [ -r /dev/tty ]; then exec </dev/tty   # piped from curl: read answers from the terminal
  fi
fi
TITLE="Machine G.O.D. setup"
LOG=""
say()  { printf '\033[1;35m==>\033[0m %s\n' "$*"; [ -z "$LOG" ] || echo "== $*" >>"$LOG"; }
die()  { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; ui_msg "Setup stopped" "$*"; exit 1; }
ui_msg() {   # title text
  case "$UI" in
    whiptail) whiptail --title "$TITLE: $1" --msgbox "$(printf '%b' "$2")" 16 76 || true ;;
    zenity) zenity --info --title "$TITLE" --width 480 --text "<b>$1</b>\n\n$2" 2>/dev/null || true ;;
    *) [ "$UNATTENDED" = 1 ] || printf '\n%s\n%b\n\n' "$1" "$2" ;;
  esac
}
ui_yesno() {   # title text -> 0 yes
  [ "$UNATTENDED" = 1 ] && return 0
  case "$UI" in
    whiptail) whiptail --title "$TITLE: $1" --yesno "$(printf '%b' "$2")" 16 76 ;;
    zenity) zenity --question --title "$TITLE" --width 480 --text "<b>$1</b>\n\n$2" 2>/dev/null ;;
    *) local a; printf '%s\n%b [Y/n] ' "$1" "$2"; read -r a || a=n; case "$a" in ""|y|Y|yes|j|J) return 0;; *) return 1;; esac ;;
  esac
}
ui_secret() {   # prompt -> value on stdout (never echoed)
  case "$UI" in
    whiptail) whiptail --title "$TITLE" --passwordbox "$(printf '%b' "$1")" 13 76 3>&1 1>&2 2>&3 || true ;;
    zenity) zenity --entry --hide-text --title "$TITLE" --width 540 --text "$1" 2>/dev/null || true ;;
    *) local v; printf '%b\n> ' "$1" >&2; stty -echo 2>/dev/null || true; read -r v || v=""; stty echo 2>/dev/null || true; echo >&2; printf '%s' "$v" ;;
  esac
}
ui_pick_providers() {   # -> chosen ids, one per line
  [ "$UNATTENDED" = 1 ] && return 0
  local args=() p id label
  case "$UI" in
    whiptail)
      for p in "${PROVIDERS[@]}"; do IFS='|' read -r id label _ _ <<<"$p"; args+=("$id" "$label" "$([ "$id" = nvidia ] && echo ON || echo OFF)"); done
      whiptail --title "$TITLE: free model keys" --separate-output --checklist \
        "Machine God thinks with FREE model APIs. Pick the providers you have (or want) a key for. You can add more later in the app." 18 78 7 "${args[@]}" 3>&1 1>&2 2>&3 || true ;;
    zenity)
      for p in "${PROVIDERS[@]}"; do IFS='|' read -r id label _ _ <<<"$p"; args+=("$([ "$id" = nvidia ] && echo TRUE || echo FALSE)" "$id" "$label"); done
      zenity --list --checklist --title "$TITLE" --width 560 --height 380 --text "Machine God thinks with FREE model APIs. Pick the providers you have a key for." \
        --column use --column id --column provider --separator=$'\n' "${args[@]}" 2>/dev/null || true ;;
    *) for p in "${PROVIDERS[@]}"; do IFS='|' read -r id label _ _ <<<"$p"; ui_yesno "$label" "Add a key for $label now?" && echo "$id"; done ;;
  esac
}
progress() {   # percent text  (fed to the whiptail/zenity gauge when one runs)
  say "$2"
  if [ -n "${GAUGE_FD:-}" ]; then printf 'XXX\n%s\n%s\nXXX\n' "$1" "$2" >&"$GAUGE_FD" 2>/dev/null || true; fi
}

# ---------- uninstall ----------
if [ "$ACTION" = uninstall ]; then
  ui_yesno "Uninstall" "Remove Machine God from $PREFIX (VM, its memory disk and the app)?\nYour API keys in $KEYS_FILE are kept." || exit 0
  if [ -x "$PREFIX/app/bin/mgd" ]; then MGD_DOWN_ALL=1 MGD_ENV_FILE="$CONF_DIR/env" "$PREFIX/app/bin/mgd" down >/dev/null 2>&1 || true; fi
  rm -rf -- "${PREFIX:?}"
  rm -f -- "${CONF_DIR:?}/env" "${BIN_DIR:?}/mgd" "${HOME:?}/.local/share/applications/machine-god.desktop" "${HOME:?}/Desktop/machine-god.desktop"
  rmdir "$CONF_DIR" 2>/dev/null || true
  say "Machine God removed (keys kept in $KEYS_FILE)"; exit 0
fi


# ---------- file engines (LibreOffice, pandoc, ImageMagick) for the files bridge: pinned upstream builds, rootless ----------
ENGINES_DEF=(
  "pandoc|https://github.com/jgm/pandoc/releases/download/3.14/pandoc-3.14-linux-amd64.tar.gz|c5f4720cdefb3f7bdc5d07202ef579feef0d1370773c873804dd8fdaa8c4f1b8"
  "magick|https://github.com/ImageMagick/ImageMagick/releases/download/7.1.2-38/ImageMagick-7.1.2-38-portable-Q16-linux-x64.tar.xz|078e637e979648c10bcfc59efe3d45fec8ee3322bfd83cb688a7d988b68eb7a1"
  "lo|https://download.documentfoundation.org/libreoffice/stable/26.8.3/deb/x86_64/LibreOffice_26.8.3_Linux_x86-64_deb.tar.gz|e7cd3538e85818ff9dd9bb65386769fde927011242aace5a144989f4000dcabf"
)
install_engines() {
  local eng="$PREFIX/home/engines" e name url sum t d
  mkdir -p "$eng/dl"
  for e in "${ENGINES_DEF[@]}"; do
    IFS='|' read -r name url sum <<<"$e"
    [ "$(cat "$eng/$name/.mg-sha256" 2>/dev/null)" = "$sum" ] && continue
    t="$eng/dl/$name.dl"
    curl -fL --retry 3 --progress-bar -o "$t" "$url" || { say "Engine $name: download failed ($url), file conversion for it stays off"; continue; }
    [ "$(sha256sum "$t" | cut -d' ' -f1)" = "$sum" ] || { say "Engine $name: checksum mismatch, not installed"; rm -f "$t"; continue; }
    rm -rf -- "${eng:?}/$name"; mkdir -p "$eng/$name"
    case "$name" in
      pandoc) tar --no-same-owner -xzf "$t" -C "$eng/$name" --strip-components=1 ;;
      magick) tar --no-same-owner -xJf "$t" -C "$eng/$name" --strip-components=1 ;;
      lo) d="$eng/lo/debs"; mkdir -p "$d" "$eng/lo/root"; tar --no-same-owner -xzf "$t" -C "$d"
          for f in "$d"/*/DEBS/*.deb; do dpkg-deb -x "$f" "$eng/lo/root"; done ;;
    esac && echo "$sum" >"$eng/$name/.mg-sha256"
    rm -f "$t"
  done
  rm -rf -- "${eng:?}/lo/debs"; rmdir "$eng/dl" 2>/dev/null || true
  grep -q '^MGD_ENGINES=' "$CONF_DIR/env" || echo "MGD_ENGINES=$eng" >>"$CONF_DIR/env"
}

# ---------- 1. checks ----------
[ "$(uname -s)" = Linux ] || die "Machine God runs on Linux (x86_64). On Windows use WSL2 with KVM, on macOS a Linux VM; see INSTALL.md."
[ "$(uname -m)" = x86_64 ] || die "Only x86_64 is supported for now (found $(uname -m))."
ui_msg "Welcome" "This installs Machine G.O.D.: a sealed VM with a mind inside.\n\n- everything is in the repository (about 300 MB; cloned now if you piped this script), plus 270 MB file engines from their upstream sites, 8 GB free disk needed\n- runs as your user in $PREFIX\n- the VM gets no internet; model calls go through the pool brain on 127.0.0.1:8799\n\nTakes 5 to 15 minutes."
KVM_NOTE=""
if [ ! -e /dev/kvm ]; then KVM_NOTE="No /dev/kvm: enable virtualization (VT-x/AMD-V) in the BIOS. Without it the VM runs, but very slowly."
elif [ ! -r /dev/kvm ] || [ ! -w /dev/kvm ]; then KVM_NOTE="/dev/kvm exists but you may not use it. Fix: sudo usermod -aG kvm \$USER, then log out and in again."
fi
if [ -n "$KVM_NOTE" ]; then say "$KVM_NOTE"; ui_yesno "KVM" "$KVM_NOTE\n\nContinue anyway?" || exit 1; fi
mkdir -p "$PREFIX"
FREE_KB=$(df -Pk "$PREFIX" | awk 'NR==2{print $4}')
[ "${FREE_KB:-0}" -gt $((8*1024*1024)) ] || die "Not enough disk space in $PREFIX: need 8 GB, have $((FREE_KB/1024/1024)) GB."
LOG="$PREFIX/install.log"; : >"$LOG"

# ---------- 2. system packages ----------
export PATH="$PATH:/sbin:/usr/sbin"
need_cmds="qemu-system-x86_64:qemu-system-x86 qemu-img:qemu-utils debugfs:e2fsprogs fakeroot:fakeroot mke2fs:e2fsprogs e2fsck:e2fsprogs resize2fs:e2fsprogs dpkg-deb:dpkg python3:python3 curl:curl zstd:zstd xz:xz-utils openssl:openssl flock:util-linux setsid:util-linux"
missing_pkgs=""
for pair in $need_cmds; do
  c="${pair%%:*}"; p="${pair##*:}"
  command -v "$c" >/dev/null 2>&1 || case " $missing_pkgs " in *" $p "*) ;; *) missing_pkgs="$missing_pkgs $p";; esac
done
OPT_PKGS=""; python3 -c "import PIL" 2>/dev/null || OPT_PKGS="python3-pil"
if [ -n "$missing_pkgs" ]; then
  if command -v apt-get >/dev/null; then
    ui_yesno "System packages" "Missing:$missing_pkgs\n\nInstall them now with apt? You will be asked for your password." || die "Please install:$missing_pkgs"
    if [ "$UI" = zenity ] && command -v pkexec >/dev/null; then pkexec sh -c "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y $missing_pkgs $OPT_PKGS" >>"$LOG" 2>&1
    else sudo sh -c "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y $missing_pkgs $OPT_PKGS"; fi || die "Package install failed (see $LOG)."
  elif command -v dnf >/dev/null; then die "Please run: sudo dnf install qemu-system-x86 qemu-img e2fsprogs fakeroot dpkg python3 curl zstd xz openssl util-linux"
  elif command -v pacman >/dev/null; then die "Please run: sudo pacman -S qemu-base e2fsprogs fakeroot dpkg python curl zstd xz openssl util-linux"
  else die "Please install:$missing_pkgs"; fi
fi

# ---------- 3. API keys (stay on this machine, file mode 600) ----------
have_key=0
if [ -f "$KEYS_FILE" ] && grep -qE '^(export +)?(NVIDIA|GROQ|OPENROUTER|GEMINI|MISTRAL)[A-Z0-9_]*=.{8,}' "$KEYS_FILE"; then have_key=1; fi
if [ "$have_key" = 0 ] && [ "$UNATTENDED" = 0 ]; then
  for id in $(ui_pick_providers); do
    for p in "${PROVIDERS[@]}"; do
      IFS='|' read -r pid label kname url <<<"$p"; [ "$pid" = "$id" ] || continue
      if [ "$UI" = zenity ] && command -v xdg-open >/dev/null; then xdg-open "$url" >/dev/null 2>&1 & fi
      v="$(ui_secret "$label key ($kname)\nGet one free at: $url\nPaste it here (stored only in $KEYS_FILE, mode 600). Empty = skip.")"
      v="$(printf '%s' "$v" | tr -d '[:space:]')"
      [ -n "$v" ] || continue
      mkdir -p "$(dirname "$KEYS_FILE")"; chmod 700 "$(dirname "$KEYS_FILE")" 2>/dev/null || true
      ( umask 077; touch "$KEYS_FILE" ); chmod 600 "$KEYS_FILE"
      if grep -q "^$kname=" "$KEYS_FILE" 2>/dev/null; then kname="${kname%%_*}$(date +%s)_API_KEY"; fi
      printf '%s=%s\n' "$kname" "$v" >>"$KEYS_FILE"; have_key=1; unset v
    done
  done
fi
[ "$have_key" = 1 ] || say "No model key yet: Machine God starts, but cannot think until you add a free key (app: Logins / Tokens, or $KEYS_FILE)."

# ---------- the repository is the product: run from a clone, or clone it when piped from curl ----------
repo_dir() {
  local here d ref="${MG_REF:-main}"
  [ "$VERSION" = latest ] || ref="$VERSION"
  here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)" || here=""
  for d in "$here" "$PWD"; do
    if [ -n "$d" ] && [ -x "$d/bin/mgd" ] && [ -f "$d/vm/SHA256SUMS" ]; then echo "$d"; return 0; fi
  done
  d="$PREFIX/repo"
  if command -v git >/dev/null; then
    if [ -d "$d/.git" ]; then git -C "$d" fetch -q --depth 1 origin "$ref" >&2 && git -C "$d" reset -q --hard FETCH_HEAD >&2 || return 1
    else rm -rf -- "${d:?}"; git clone -q --depth 1 --branch "$ref" "https://github.com/$REPO.git" "$d" >&2 || return 1; fi
  else
    rm -rf -- "${d:?}"; mkdir -p "$d"
    curl -fL --retry 3 "https://codeload.github.com/$REPO/tar.gz/$ref" | tar --no-same-owner -xz -C "$d" --strip-components=1 || return 1
  fi
  echo "$d"
}

# ---------- 4..6. download, verify, unpack, configure, build ----------
run_steps() {
  local src tmp e name integ nm app_new
  src="$(repo_dir)" || die "Cannot get the Machine G.O.D. repository (git clone of https://github.com/$REPO failed)."
  TAG="$(cat "$src/VERSION" 2>/dev/null || echo main)-$(git -C "$src" rev-parse --short HEAD 2>/dev/null || echo local)"
  tmp="$PREFIX/download"; mkdir -p "$tmp"
  progress 20 "Checking the VM image shipped in the repo ($TAG)"
  (cd "$src/vm" && sha256sum -c --quiet SHA256SUMS) || die "The VM files in $src/vm do not match vm/SHA256SUMS: incomplete or altered clone, clone the repository again."
  progress 40 "Unpacking"
  app_new="$PREFIX/app.new"
  rm -rf -- "${app_new:?}"; mkdir -p "$app_new"
  tar -C "$src" --exclude=./.git --exclude=./vm --exclude=./core -cf - . | tar --no-same-owner -xf - -C "$app_new"
  install -D -m 755 "$src/vm/bin/mgd-desk" "$app_new/rust/target/release/mgd-desk"   # the Rust desk server, prebuilt from rust/ (cargo build --release rebuilds it)
  rm -rf -- "${PREFIX:?}/app"; mv "$app_new" "$PREFIX/app"
  mkdir -p "$PREFIX/assets"; cat "$src"/vm/parts/assets.tar.zst.* | tar --no-same-owner -I 'zstd -d --long=27' -xf - -C "$PREFIX/assets" --strip-components=1
  progress 55 "Fetching the Claude Agent SDK $SDK_VERSION from npm"
  nm="$PREFIX/assets/machine-god/0.1.3/node_modules/@anthropic-ai"
  for e in "${SDK_PKGS[@]}"; do
    name="${e%%|*}"; integ="${e##*|}"
    if [ -f "$nm/$name/.mg-integrity" ] && [ "$(cat "$nm/$name/.mg-integrity")" = "$integ" ]; then continue; fi
    curl -fsSL --retry 3 -o "$tmp/$name.tgz" "https://registry.npmjs.org/@anthropic-ai/$name/-/$name-$SDK_VERSION.tgz" || die "npm download failed: $name"
    [ "sha512-$(openssl dgst -sha512 -binary "$tmp/$name.tgz" | base64 -w0)" = "$integ" ] || die "npm integrity mismatch: $name"
    rm -rf -- "${nm:?}/${name:?}"; mkdir -p "$nm/$name"
    tar --no-same-owner -xzf "$tmp/$name.tgz" -C "$nm/$name" --strip-components=1 && echo "$integ" >"$nm/$name/.mg-integrity"
    rm -f -- "${tmp:?}/${name:?}.tgz"
  done
  chmod +x "$nm/claude-agent-sdk-linux-x64/claude"
  echo "$TAG" >"$PREFIX/VERSION"

  mkdir -p "$CONF_DIR" "$PREFIX/home" "$PREFIX/seed/.claude" "$BIN_DIR"
  printf 'MGD_HOME=%s\nMGD_ASSETS=%s\nMGD_SRC_HOME=%s\nMGD_UI=desk\n' "$PREFIX/home" "$PREFIX/assets" "$PREFIX/seed" >"$CONF_DIR/env"
  ln -sf "$PREFIX/app/bin/mgd" "$BIN_DIR/mgd"
  touch "$PREFIX/home/desk.on"
  if [ "$ENGINES" = 1 ]; then progress 58 "Fetching file engines (LibreOffice, pandoc, ImageMagick)"; install_engines >>"$LOG" 2>&1 || say "Engines not fully installed, see $LOG"; fi

  # an update rebuilds data.img (the guest home); brain.img (memory) is kept by the build. Keep the previous home disk next to it.
  if [ -f "$PREFIX/home/data.img" ]; then cp --sparse=always "$PREFIX/home/data.img" "$PREFIX/home/data.img.before-update"; fi
  progress 60 "Building the VM image (several minutes)"
  ( export MGD_HOME="$PREFIX/home" MGD_ASSETS="$PREFIX/assets" MGD_SRC_HOME="$PREFIX/seed" MGD_UI=desk MGD_NO_DESKTOP=$((1-DESKTOP))
    nice -n 5 "$PREFIX/app/bin/mgd" build
  ) >>"$LOG" 2>&1 || die "Build failed, see $LOG"
  [ -f "$PREFIX/home/eos/rootfs-mgd.img" ] && [ -f "$PREFIX/home/data.img" ] || die "Build finished without the VM image, see $LOG"
  progress 100 "Machine God $TAG is installed"
}

if [ "$UI" = whiptail ]; then
  exec 4> >(whiptail --title "$TITLE" --gauge "Starting" 8 76 0); GAUGE_FD=4
  run_steps; exec 4>&-; GAUGE_FD=""; sleep 0.3
elif [ "$UI" = zenity ]; then
  exec 4> >(sed -u -n 's/^\([0-9][0-9]*\)$/\1/p; s/^\([^X0-9].*\)$/# \1/p' | zenity --progress --auto-close --no-cancel --title "$TITLE" --width 480 --text "Starting" 2>/dev/null); GAUGE_FD=4
  run_steps; exec 4>&-; GAUGE_FD=""
else
  run_steps
fi

OMNI_URL="http://127.0.0.1:${MGD_OMNI_PORT:-8799}/#connect"
DONE="Installed in $PREFIX\n\nONE CLICK LEFT: open $OMNI_URL and approve 'machine_god' (the pool brain asks once before an app may use your keys).\n\nStart: mgd open   (or the 'Machine God' icon)\nStop:  mgd down\nGUI:   http://127.0.0.1:${MGD_GUI_PORT:-8861}   Desk: http://127.0.0.1:${MGD_DESK_PORT:-8874}\nRemove: bash install.sh --uninstall"
case ":$PATH:" in *":$BIN_DIR:"*) ;; *) DONE="$DONE\n\nNote: add $BIN_DIR to your PATH to use 'mgd' in a terminal.";; esac
ui_msg "Done" "$DONE"; [ "$UI" = plain ] || printf '%b\n' "$DONE"
if [ "$UI" != plain ] && command -v xdg-open >/dev/null && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then xdg-open "$OMNI_URL" >/dev/null 2>&1 & fi
if [ "$START" = 1 ]; then
  if [ "$DESKTOP" = 1 ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then setsid "$PREFIX/app/bin/mgd" open >/dev/null 2>&1 & else "$PREFIX/app/bin/mgd" up; fi
fi
