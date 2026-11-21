#!/usr/bin/env bash
# ==============================================================================
# Vigyan Pro Workstation - Linux Desktop & Task Manager Integrator
# Registers Vigyan Pro in the Linux Application Menu, Dash, and Task Manager / Dock
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
BIN_DIR="$HOME/.local/bin"
ICON_PATH="$SCRIPT_DIR/assets/icons/vigyan-pro-256.png"
EXEC_PATH="$SCRIPT_DIR/launch.sh"

echo "==============================================================================="
echo "  Vigyan Pro Workstation - Desktop & Task Manager Integration"
echo "==============================================================================="

# Ensure target directories exist
mkdir -p "$APP_DIR"
mkdir -p "$BIN_DIR"

# Ensure launcher script is executable
chmod +x "$EXEC_PATH"
chmod +x "$SCRIPT_DIR/bin/vigyan-pro" 2>/dev/null || true

# Generate FreeDesktop .desktop entry
DESKTOP_FILE="$APP_DIR/vigyan-pro.desktop"
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Name=Vigyan Pro Workstation
GenericName=Scientific Computing & CAS Workstation
Comment=100% Offline STEM Intelligence Workstation with SymPy CAS and Neuro-Symbolic Verification
Exec="$EXEC_PATH"
Icon=$ICON_PATH
Terminal=false
Type=Application
Categories=Science;Education;Development;Math;
StartupNotify=true
StartupWMClass=vigyan-pro
Keywords=math;physics;calculus;sympy;ai;stem;workstation;
EOF

chmod +x "$DESKTOP_FILE"

# Create terminal CLI launcher in ~/.local/bin
ln -sf "$SCRIPT_DIR/bin/vigyan" "$BIN_DIR/vigyan" 2>/dev/null || true
ln -sf "$SCRIPT_DIR/bin/vigyan-pro" "$BIN_DIR/vigyan-pro" 2>/dev/null || true

# Update desktop application database
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR" 2>/dev/null || true
fi

echo ""
echo "[SUCCESS] Vigyan Pro Workstation registered in desktop task manager!"
echo "  Desktop Entry : $DESKTOP_FILE"
echo "  App Icon      : $ICON_PATH"
echo "  Executable    : $EXEC_PATH"
echo ""
echo "You can now find 'Vigyan Pro Workstation' in your application menu,"
echo "search for it, and right-click to pin it to your Dash / Dock / Taskbar."
echo "==============================================================================="
