#!/usr/bin/env bash
# Regenerate the GitHub Pages build in docs/ from the browser mirror at the repo root.
# (To publish the Godot web export instead, run tools/export_web.sh first, then
#  copy web_export/* over docs/ and commit.)
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p docs/assets/reference
cp index.html app.js style.css docs/
cp assets/reference/portrait_front.jpg docs/assets/reference/
: > docs/.nojekyll
echo "docs/ updated — commit and push to publish via GitHub Pages."
