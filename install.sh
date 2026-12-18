#!/usr/bin/env bash
# ==============================================================================
# Vigyan Pro v6.1.0 — Universal Hardware-Aware Installer (Linux & macOS)
# ==============================================================================
set -euo pipefail

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: ./install.sh [--help]"
  echo "Installs Vigyan Pro Desktop into ~/.local/share/vigyan-pro (Linux/macOS),"
  echo "registers desktop/dock icons and ~/.local/bin/vigyan-pro, and probes hardware."
  exit 0
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OS_NAME="$(uname -s)"
ARCH_NAME="$(uname -m)"
INSTALL_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/vigyan-pro"
BIN_DIR="$HOME/.local/bin"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
VIGYAN_HOME="$HOME/.vigyan"

# Hardware probe
RAM_GB="unknown"
GPU_BACKEND="CPU"
if [[ "$OS_NAME" == "Linux" ]]; then
  RAM_KB=$(awk '/MemTotal/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)
  RAM_GB=$((RAM_KB / 1024 / 1024))
  if command -v nvidia-smi >/dev/null 2>&1; then
    GPU_BACKEND="CUDA (NVIDIA)"
  elif command -v vulkaninfo >/dev/null 2>&1 || [[ -d /dev/dri ]]; then
    GPU_BACKEND="Vulkan / DRM"
  fi
elif [[ "$OS_NAME" == "Darwin" ]]; then
  RAM_BYTES=$(sysctl -n hw.memsize 2>/dev/null || echo 0)
  RAM_GB=$((RAM_BYTES / 1024 / 1024 / 1024))
  GPU_BACKEND="Apple Metal ($ARCH_NAME)"
fi

echo ""
echo "  ┌──────────────────────────────────────────────────────────┐"
echo "  │  Vigyan Pro v6.1.0 · Proof Gate Universal Installer      │"
echo "  └──────────────────────────────────────────────────────────┘"
echo "  • OS / Arch : $OS_NAME ($ARCH_NAME)"
echo "  • Memory    : ${RAM_GB} GB RAM"
echo "  • Compute   : $GPU_BACKEND"
echo ""

step() { printf "  [•] %s..." "$1"; }
ok()   { printf " done\n"; }

step "Preparing directories"
mkdir -p "$INSTALL_ROOT/src" "$INSTALL_ROOT/bin" "$INSTALL_ROOT/assets" "$BIN_DIR" "$VIGYAN_HOME/models" "$VIGYAN_HOME/logs"
ok

step "Installing application runtime"
cp -R "$SCRIPT_DIR/src/." "$INSTALL_ROOT/src/"
cp -R "$SCRIPT_DIR/assets/." "$INSTALL_ROOT/assets/"
if [[ -d "$SCRIPT_DIR/bin" ]]; then
  cp -R "$SCRIPT_DIR/bin/." "$INSTALL_ROOT/bin/" 2>/dev/null || true
fi
cat > "$INSTALL_ROOT/bin/vigyan-pro" <<'LAUNCHER'
#!/usr/bin/env bash
export PYTHONPATH="$HOME/.local/share/vigyan-pro/src:${PYTHONPATH:-}"
if [[ "$(uname -s)" == "Darwin" && -f "$HOME/.local/share/vigyan-pro/src/launch_desktop_mac.py" ]]; then
  exec python3 "$HOME/.local/share/vigyan-pro/src/launch_desktop_mac.py" "$@"
fi
exec python3 "$HOME/.local/share/vigyan-pro/src/launch_desktop.py" "$@"
LAUNCHER
chmod +x "$INSTALL_ROOT/bin/vigyan-pro"
ln -sf "$INSTALL_ROOT/bin/vigyan-pro" "$BIN_DIR/vigyan-pro"
ok

if [[ "$OS_NAME" == "Linux" ]]; then
  step "Registering FreeDesktop launcher & Proof Gate icon"
  mkdir -p "$APP_DIR"
  cat > "$APP_DIR/vigyan-pro.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Vigyan Pro
GenericName=Sovereign STEM Workstation
Comment=Offline Agentic STEM Studio with Jigyassa 2B & SymPy CAS
Exec=$INSTALL_ROOT/bin/vigyan-pro %U
TryExec=$INSTALL_ROOT/bin/vigyan-pro
Icon=$INSTALL_ROOT/assets/icons/vigyan-pro-256.png
Terminal=false
Categories=Science;Math;Development;Education;
StartupNotify=true
StartupWMClass=vigyan-pro
EOF
  chmod +x "$APP_DIR/vigyan-pro.desktop"
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APP_DIR" 2>/dev/null || true
  ok
elif [[ "$OS_NAME" == "Darwin" ]]; then
  step "Creating macOS Launchpad app bundle"
  APP_BUNDLE="$HOME/Applications/Vigyan Pro.app"
  mkdir -p "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources"
  cp "$INSTALL_ROOT/assets/icons/AppIcon.icns" "$APP_BUNDLE/Contents/Resources/AppIcon.icns" 2>/dev/null || true
  cat > "$APP_BUNDLE/Contents/MacOS/vigyan-pro" <<'MACRUN'
#!/usr/bin/env bash
exec "$HOME/.local/share/vigyan-pro/bin/vigyan-pro" "$@"
MACRUN
  chmod +x "$APP_BUNDLE/Contents/MacOS/vigyan-pro"
  cat > "$APP_BUNDLE/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Vigyan Pro</string>
  <key>CFBundleIdentifier</key><string>in.experimentlab.vigyanpro</string>
  <key>CFBundleVersion</key><string>6.2.0</string>
  <key>CFBundleExecutable</key><string>vigyan-pro</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
</dict></plist>
PLIST
  ok
fi

echo ""
echo "  ✓ Vigyan Pro v6.1.0 installed cleanly."
echo "    Launch: vigyan-pro"
echo "    Remove: ./uninstall.sh [--keep-data | --purge]"
echo ""
