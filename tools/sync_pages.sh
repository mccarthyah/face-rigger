#!/usr/bin/env bash
# Regenerate the GitHub Pages build in docs/ from the browser mirror at the repo root.
# (To publish the Godot web export instead, run tools/export_web.sh first, then
#  copy web_export/* over docs/ and commit.)
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p docs/assets/reference docs/assets/reconstructed
cp index.html app.js style.css docs/
cp assets/reference/portrait_front.jpg docs/assets/reference/
# reconstructed head mesh + textures (loaded by the web viewer; Godot uses the root copy)
cp assets/reconstructed/face.obj assets/reconstructed/texture.jpg \
   assets/reconstructed/hair_texture.png assets/reconstructed/face.mtl \
   assets/reconstructed/eyeball_texture.png docs/assets/reconstructed/
# generated + Blender-polished head (optional; produced by tools/generate_head.py + tools/blender_polish.py)
if [ -f assets/polished/face.obj ]; then
  mkdir -p docs/assets/polished
  cp assets/polished/face.obj assets/polished/texture.jpg \
     assets/polished/hair_texture.png assets/polished/face.mtl \
     assets/polished/eyeball_texture.png docs/assets/polished/
else
  echo "warning: assets/polished/face.obj missing — polished model omitted from docs/" >&2
fi
: > docs/.nojekyll
echo "docs/ updated — commit and push to publish via GitHub Pages."
