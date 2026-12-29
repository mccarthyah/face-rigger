#!/usr/bin/env bash
# Export Face Rigger (Godot 4.8) to Web using the templates from Google Drive:
#   Godot_v4.8-stable_linux.x86_64.zip          -> the editor binary below
#   Godot_v4.8-stable_export_templates.tpz      -> ~/.local/share/godot/export_templates/4.8.stable/
#   godot_4.8_web_export_nothreads_release.zip  -> single-threaded web templates (already selected
#                                                  in export_presets.cfg via variant/thread_support=false)
#
# Usage:
#   GODOT_BIN=/path/to/Godot_v4.8-stable_linux.x86_64 ./tools/export_web.sh
#   ./tools/export_web.sh /path/to/godot-binary
set -euo pipefail
cd "$(dirname "$0")/.."

GODOT_BIN="${1:-${GODOT_BIN:-}}"
if [ -z "$GODOT_BIN" ]; then
  for cand in godot godot4 ./Godot_v4.8-stable_linux.x86_64 /usr/local/bin/godot; do
    if command -v "$cand" >/dev/null 2>&1 || [ -x "$cand" ]; then
      GODOT_BIN="$cand"
      break
    fi
  done
fi
if [ -z "$GODOT_BIN" ]; then
  echo "ERROR: Godot 4.8 binary not found."
  echo "Unzip Godot_v4.8-stable_linux.x86_64.zip from Google Drive, then run:"
  echo "  GODOT_BIN=/path/to/Godot_v4.8-stable_linux.x86_64 ./tools/export_web.sh"
  exit 1
fi

TEMPLATES_DIR="${HOME}/.local/share/godot/export_templates/4.8.stable"
if [ ! -f "$TEMPLATES_DIR/web_release.zip" ]; then
  echo "WARNING: web export template not found at $TEMPLATES_DIR/web_release.zip"
  echo "Install the export templates from Drive, e.g.:"
  echo "  mkdir -p $TEMPLATES_DIR"
  echo "  unzip Godot_v4.8-stable_export_templates.tpz -d /tmp/tpz && cp -r /tmp/tpz/templates/* $TEMPLATES_DIR/"
  echo "(On Windows/macOS the same folder lives under the Godot user data dir; the editor's"
  echo " Export > Install Export Templates button does this for you.)"
fi

mkdir -p web_export
echo "Exporting Web preset with: $GODOT_BIN"
"$GODOT_BIN" --headless --path . --export-release "Web" "web_export/index.html"

echo
echo "Done: web_export/index.html"
echo "Serve it (needs cross-origin isolation headers for some browsers):"
echo "  python3 tools/serve_web.py 8000"
echo "then open http://localhost:8000/"
