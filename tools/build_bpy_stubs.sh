#!/usr/bin/env bash
# Build stub X11/GL libraries so the pip `bpy` wheel can import on this
# headless sandbox (no system libXrender/libGL/libxkbcommon, no apt access).
# Background/Cycles use never calls these symbols; the stubs only satisfy
# the dynamic loader. Usage:
#   pip install --break-system-packages bpy
#   bash tools/build_bpy_stubs.sh
#   LD_LIBRARY_PATH=/tmp/xstubs:$LD_LIBRARY_PATH python3 tools/blender_polish.py
set -euo pipefail
OUT=${1:-/tmp/xstubs}
mkdir -p "$OUT"
BP=$(python3 -c "import importlib.util; print(importlib.util.find_spec('bpy').submodule_search_locations[0])")
for f in $(find "$BP" -name "*.so"); do
  nm -D --undefined-only "$f" 2>/dev/null | awk '{print $NF}'
done | sed 's/@.*//' | grep -E '^(X|_X|gl|GL|Xt|ICE|SM|xkb|xcb_)[A-Za-z_]' | sort -u > "$OUT/syms.txt"
python3 - "$OUT" <<'PY'
import re, sys
out = sys.argv[1]
syms = set()
for line in open(f"{out}/syms.txt"):
    s = line.strip()
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", s):
        syms.add(s)
syms.add("_XiGetDevicePresenceNotifyEvent")  # loader-reported straggler
with open(f"{out}/stub.c", "w") as f:
    for s in sorted(syms):
        f.write(f"char {s}(void){{return 0;}}\n")
print(f"stub symbols: {len(syms)}")
PY
for lib in libGL.so.1 libGLX.so.0 libOpenGL.so.0 libICE.so.6 libSM.so.6 libXfixes.so.3 \
           libXi.so.6 libXrender.so.1 libXt.so.6 libxkbcommon.so.0 libX11.so.6 \
           libXext.so.6 libXcursor.so.1 libxcb.so.1 libXau.so.6 libXdmcp.so.6; do
  gcc -shared -fPIC -o "$OUT/$lib" "$OUT/stub.c" -Wl,-soname,"$lib"
done
echo "stubs built in $OUT — run tools with LD_LIBRARY_PATH=$OUT:\$LD_LIBRARY_PATH"
