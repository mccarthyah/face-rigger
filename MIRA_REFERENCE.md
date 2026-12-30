# Mira — reference study (no assets in this repo)

"Mira" is an earlier Blender character project (Drive folder `blender-head`,
a split zip): a female head/neck built from the *Human Base Meshes* bundle
v1.4.1, finished to near-photoreal Cycles quality. **Licence: personal use
only** — no Mira meshes, textures or scripts are copied into this
repository. This note records what we studied and what the face-rigger
generator adopted from it.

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
  nape, hairline) — Cycles-only, does not export to web/Godot as-is.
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
