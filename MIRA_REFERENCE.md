# Mira — reference model (web export)

"Mira" is an earlier Blender character project (Drive folder `blender-head`,
a split zip): a female head/neck built from the *Human Base Meshes* bundle
v1.4.1, finished to near-photoreal Cycles quality.

**Licence:** the Human Base Meshes bundle v1.4.1 is distributed by Blender
Studio under **CC0 1.0 Universal** (no attribution required) — verified
against the bundle's licence terms. Mira's own sculpt/rig work is the
project author's. The source `.blend` files are **not** in this repository;
what ships is a web-sized export derived from them (below), published to
GitHub Pages under `docs/assets/mira/`.

## Web export (`assets/mira/`, gitignored — regenerate)

- `tools/export_mira.py` — neutralises the rig, bakes the procedural
  skin/vermilion materials to textures (2048 skin albedo + tangent normal,
  1024 lips) via the head's `UVMap`, rasterises the eyes' `Iris fibers`
  vertex colours onto a generated spherical UV (1024 per eye), converts
  brow/lash curves to decimated meshes, and writes grouped OBJ:
  `face, lips, cavity, eye_l, eye_r, teeth_u, teeth_l, tongue, brow_l,
  brow_r, lash_l, lash_r, hoop_l, hoop_r` (373,496 tris).
- `tools/export_mira_hair.py` — the hair grooms hold ~30,730 Curves strands
  (43–57 pts each); thinned to 4,622 strands × 12 points as 3-sided tubes
  (radius ×8 plus root bulk, three shade groups; `hair.obj`, 305,052 tris;
  each vertex also carries along-strand + phase UV tags the viewer uses
  for its Wind slider sway).
  Sparser/thinner settings looked balding in the viewer — keep the density.
- The web viewer offers Mira as a third selectable model; the published
  copy lives in `docs/assets/mira/` (regenerate with
  `./tools/sync_pages.sh`). Preview renders:
  `assets/mira/renders/portrait.png` (full groom) and
  `portrait_hair.png` (the thinned web hair).

Both scripts need the Drive project extracted (default
`/tmp/blender-head/Mira_Face.blend`) and the headless `bpy` setup from
`tools/build_bpy_stubs.sh`.

## What the project contains

- Three Blender 5.0.31 scenes: `Mira.blend` (swept-back groom),
  `Mira_Long.blend` (long hair), `Mira_Face.blend` (full expression rig).
- Head: single welded quad mesh, 3,242 verts, SUBSURF modifier
  (viewport 2 / render 3), procedural materials (no image textures):
  warm-porcelain skin, vermilion lips, oral cavity.
- Face rig (`Mira_Face.blend`): **52 ARKit-named shape keys**
  (`browDownLeft` … `tongueOut`) + 7 customization sliders (nose
  width/bridge, lip fullness, smile, cheek volume, jaw width, chin
  length) + 16 driven `Auto |` corrections (lip seal, tongue clearance,
  blink-scaled eye keys). Eyes (29k-vert detailed globes), brows and
  lashes (curve strands), teeth and tongue are separate meshes driven
  by the keys (gaze follows `eyeLook*`, blink drives corrections).
  Script API in `mira_face.py` (`pose()`, `reset()`, `demo()`, presets).
- Hair: geometry-nodes curve grooms (cascade, face framing, curls,
  nape, hairline) — Cycles-only; the web export uses thinned tubes
  (see `tools/export_mira_hair.py`).
- Studio setup: softbox key / sky fill / silk edge / bounce AREA lights,
  blue-hour backdrop, portrait camera (`portrait.py`).

## Techniques adopted into `tools/generate_head.py` (v2)

- **Socket backdrops behind the globes** — Mira's sculpted sockets and
  overlapping lids hide the globe rim; our generator cuts lid openings
  in a bump surface, so dark socket spheres centred on the openings make
  any residual rim gap read as shadow instead of a see-through hole.
- **Ear rim/bowl displacement** on the ellipsoid ears (her ears are
  sculpted into the head mesh; ours are still separate ellipsoids, but
  the rim ring + bowl dent stops the flat "sticker" read in profile).
- **Smoothness discipline**: finer parametric grid (180×190) plus the
  pipeline's midpoint densify in the Blender pass, echoing her
  subsurf-2/3 finish.
- **Studio judgement renders**: 3-point AREA lighting in
  `tools/blender_polish.py` follows her portrait setup.

## Future direction noted from Mira

Her rig was built with landmark-defined vertex-region weights
(`work/face_map.txt`, `rig_mira.py`) driving the 52 ARKit channels plus
auto-corrections. The same approach on *our* photo head (region weights
from MediaPipe landmarks) is the natural path to expressions on the
canonical reconstruction — not yet implemented.
