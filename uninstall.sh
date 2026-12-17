#!/usr/bin/env bash
# ==============================================================================
# Vigyan Pro v6.1.0 — Clean Uninstaller & Sovereign Purge (Linux & macOS)
# ==============================================================================
set -euo pipefail

MODE=""
for arg in "$@"; do
  case "$arg" in
    --purge) MODE="purge" ;;
    --keep-data) MODE="keep" ;;
    --help|-h)
      echo "Usage: ./uninstall.sh [--keep-data | --purge]"
      echo "  --keep-data  Remove app binaries & shortcuts, keep ~/.vigyan models & receipts"
      echo "  --purge      Stop processes and remove app, models, rag.db, receipts & logs"
      exit 0
      ;;
  esac
done

echo ""
echo "  ┌──────────────────────────────────────────────────────────┐"
echo "  │  Vigyan Pro v6.1.0 · Clean Uninstaller                   │"
echo "  └──────────────────────────────────────────────────────────┘"

if [[ -z "$MODE" ]]; then
  echo "  1) Standard Uninstall (keep ~/.vigyan models & receipts)"
  echo "  2) Full Sovereign Purge (delete app, models, rag.db & logs)"
  read -r -p "  Choose [1/2]: " choice
  if [[ "$choice" == "2" ]]; then MODE="purge"; else MODE="keep"; fi
fi

step() { printf "  [•] %s..." "$1"; }
ok()   { printf " done\n"; }

step "Stopping active Vigyan Pro & llama-server processes"
pkill -f "launch_desktop.py" 2>/dev/null || true
pkill -f "llama-server" 2>/dev/null || true
ok

step "Removing application files & shortcuts"
rm -rf "${XDG_DATA_HOME:-$HOME/.local/share}/vigyan-pro" \
       "${XDG_DATA_HOME:-$HOME/.local/share}/vigyan-pro-tauri" \
       "${XDG_DATA_HOME:-$HOME/.local/share}/in.experimentlab.vigyanpro" \
       "$HOME/.cache/vigyan-pro" \
       "${XDG_DATA_HOME:-$HOME/.local/share}/applications/vigyan-pro.desktop" \
       "$HOME/.local/bin/vigyan-pro" \
       "$HOME/Applications/Vigyan Pro.app"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "${XDG_DATA_HOME:-$HOME/.local/share}/applications" 2>/dev/null || true
ok

if [[ "$MODE" == "purge" ]]; then
  step "Purging ~/.vigyan (models, rag.db, receipts, logs, config)"
  rm -rf "$HOME/.vigyan"
  ok
  echo ""
  echo "  ✓ Vigyan Pro and all local data have been completely purged."
else
  echo ""
  echo "  ✓ Vigyan Pro app removed. Your models & receipts in ~/.vigyan were preserved."
fi
echo ""
