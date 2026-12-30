# Face Rigger — parametric head & face simulation (Godot 4.8)

A Godot 4.8 project with two heads:

1. **Photo head (default)** — a textured 3D mesh reconstructed from real
   multi-angle portraits (`assets/reconstructed/face.obj`, built by
   `tools/reconstruct_from_photos.py`). This is your actual face: photographic
   texture, landmark-accurate surface, hair shell/ears/neck completion.
   Toggle it off in the panel to fall back to the sculpted rig.
2. **Sculpted rig** — a fully parametric mesh (generated in
   `scripts/main.gd`) with brow, eye, nose, mouth, moustache/goatee, hair,
surgical-cap and glasses rigs and the full slider panel (head shape,
features, hair & beard, skin, expression/pose, scene).

**How many angles does the photo head need?** Minimum **3 views** — front +
both 45° turns. Recommended **5** — add both ±90° profiles (they sharpen the
sides of the head and the ears). Ideal **7** — add a moderate face-up tilt and
a face-down tilt (~25–30°, still facing the camera, not full ceiling/floor):
yaw views can't see the crown-to-forehead slope or the underside of the
chin/jaw, so those stay inferred without the tilts. The back of the head is
never photographed (even a Face ID scan doesn't see it), so it's inferred as
a hair shell. The current build uses portrait photos: front + right 45° are
covered; capturing the missing left 45°, both profiles and both tilts improves
the sides, crown and chin. The web viewer below can capture all seven live
from your webcam, Face ID-style (auto-capture / sweep recording with live
yaw + tilt gauges).

## Likeness defaults (read from your photos)

The reset/default values in `_default_params()` were measured from the
portraits in `assets/reference/` (downscaled copies; the full-resolution
originals are not committed):

| Trait in the photos | Default |
|---|---|
| Broad head, full cheeks, strong jaw tapering to the chin | `head_width 1.03`, `cheek_fullness 0.72`, `jaw_taper 0.45` |
| High, broad forehead; hair swept back, short, brown going grey | `forehead_height 0.58`, `hair_grey 0.42`, `hairline_recede 0.38` |
| Heavy brows, small somewhat hooded eyes, slight closed-mouth smile (eyes crinkle) | `brow_thickness 0.85`, `eye_size 0.78`, `smile 0.38` |
| Large nose | `nose_size 0.78`, `nose_length 0.62`, `nose_width 0.55` |
| Salt-and-pepper moustache + goatee, greyer than the hair, drooping moustache ends | `beard_coverage 0.82`, `beard_grey 0.88`, `moustache_size 0.68` |
| Fair, ruddy skin | `skin_tone 0.42`, `skin_ruddiness 0.62` |
| Sage-teal scrubs, white undershirt, silver chain at the neckline | torso rig colours |
| Glasses worn up on the head; Batman (comic + black/yellow), Spider-Man, pirate and Ghibli surgical caps | toggles + cap-pattern textures |

Toggle **Show reference photo** in the panel to compare against the front
portrait while you tune sliders.

## Run it in Godot 4.8

1. Unzip `Godot_v4.8-stable_linux.x86_64.zip` from Google Drive (or use your
   Windows/macOS build) and open this folder in Godot 4.8.
2. Let the editor import the project/resources once, then press **F5**
   (`main.tscn` is the entry scene; everything is built in code).
3. Drag in the empty 3D area to orbit, mouse-wheel to zoom. The
   **☰ Sliders** button (top-left) hides/shows the panel.

### Sliders & animation

- **Head shape** — width/height/depth, jaw taper, cheek fullness, forehead
  height, chin protrusion, neck thickness. These rebuild the head mesh.
- **Features** — eye size/spacing/openness, brow thickness/height, nose
  size/length/width, ear size, lip fullness, glasses height.
- **Hair & beard** — beard coverage/greyness, moustache size, hair
  greyness/hairline/thickness.
- **Skin** — tone and ruddiness (cheek blush patches).
- **Expression & pose** — smile, mouth open, brow raise/furrow, head
  yaw/pitch/roll, key-light angle, camera distance.
- **Toggles** — idle sway/blinking, talking animation (jaw, lips, teeth,
  tongue and beard move), follow-cursor eyes/head, surgical cap, glasses up,
  reference photo.
- **Presets** — Reference likeness, Clean-shaven younger, Full grey beard,
  Batman cap look, Spider-Man cap look, Talking head.
- **Save/Load** — stores the slider set in `user://face_rig_preset.cfg`
  (in the web build that persists in the browser's local save data).

## Export to Web (uses your Drive templates)

The preset in `export_presets.cfg` is preconfigured for the
single-threaded web templates (`godot_4.8_web_export_nothreads_release.zip` —
that's why `variant/thread_support=false`), so the build also runs on plain
static hosting without SharedArrayBuffer:

1. Install the templates from Drive: unzip
   `Godot_v4.8-stable_export_templates.tpz` and copy its `templates/*` into
   `~/.local/share/godot/export_templates/4.8.stable/` on Linux
   (macOS: `~/Library/Application Support/Godot/export_templates/4.8.stable/`,
   Windows: `%APPDATA%/Godot/export_templates/4.8.stable/`), or use the
   editor's **Editor → Manage Export Templates** install button.
2. Either export from the editor (**Project → Export → Web → Export Project**),
   or from the command line:

   ```bash
   GODOT_BIN=/path/to/Godot_v4.8-stable_linux.x86_64 ./tools/export_web.sh
   ```

   Output lands in `web_export/index.html` (+ `.js`, `.wasm`, `.pck`).
3. Serve it with the included server (correct `.wasm` MIME type and
   cross-origin-isolation headers) and open the page:

   ```bash
   python3 tools/serve_web.py 8000   # http://localhost:8000/
   ```

   `serve_web.py` automatically serves `web_export/` once an export exists;
   before that it serves the browser mirror preview described below.

## Web viewer + live camera build (`index.html` / `app.js` / `style.css`)

A Three.js page that loads the same reconstructed mesh Godot uses
(`assets/reconstructed/face.obj` + `texture.jpg`), with orbit/zoom and
sliders for head width/height/depth, jaw drop, smile, brow raise, pose and
light. It also has a **live camera mode**: webcam + MediaPipe FaceMesh
(captures front / ±45° / ±90° / face-up / face-down guided by live yaw +
tilt gauges, hands-free via auto-capture or sweep recording), then fuses the
angles in JavaScript (affine alignment + depth transfer + Delaunay mesh +
per-view texture atlas — the same algorithm as the Python tool) into a fresh
head on the spot. Sweep/auto-capture also store a dense frame every few
degrees of head movement (up to 160); the build fuses **every** frame into
the geometry (the texture atlas still uses the ≤7 slot captures), then
densifies the landmark mesh 16× (2 subdivision levels, Loop-smoothed edge
vertices, barycentric UVs, smooth normals, atlas bump map) — the offline
pipeline applies the same densification to `face.obj` (918 → 14,688 face
triangles). Eye sockets are carved into the fused surface in both builders:
the lid openings are cut into the mesh, the periocular surface is hollowed,
and eyeball spheres (painted hazel irises, sized/positioned from the iris
and eyelid landmarks, recessed behind the brow) sit in the sockets with the
surviving annulus triangles forming the lid flap over the globe. Passing many photos to the offline tool likewise fuses all of
them, so a dense photo set (e.g. frames from a slow turntable video) needs
no extra work. Three.js/MediaPipe/d3-delaunay load from CDN, so it needs
internet once; serve over HTTP/HTTPS (`python3 tools/serve_web.py`, or the
published Pages build).

> Sandbox note: this workspace's network blocks the GitHub release-asset
> host, so the 67 MB Godot editor binary and the 1.3 GB template pack could
> not be pulled in here to produce the `.wasm` export directly. That's why
> the export is one command (`tools/export_web.sh`) on a machine that has
> the Drive files. The GDScript parses clean with `gdparse` (gdtoolkit).

## Rebuilding the photo head offline

```bash
pip install mediapipe==0.10.21 numpy==1.26.4 scipy==1.11.4 Pillow \
    --no-deps opencv-python-headless==4.10.0.84   # pinned stack, see tool docstring
python3 tools/reconstruct_from_photos.py front.jpg left45.jpg right45.jpg \
    left_profile.jpg right_profile.jpg face_up.jpg face_down.jpg --reference front.jpg
```

Outputs `face.obj`/`face.mtl`/`texture.jpg`/`hair_texture.png`/
`topology.json`/`report.json` into `assets/reconstructed/` (delete nothing
else — Godot and the web viewer pick the files up automatically). The report
lists which angle slots your photo set covers.

## iPhone LiDAR / TrueDepth scans (optional, importer built)

**Current status: importer ready, awaiting a scan file from the user.**
Everything by default is RGB photos + MediaPipe landmarks; depth is
estimated (MediaPipe pseudo-z, measured multi-view fusion, and
shaping/carving passes), and running without `--scan` is unchanged.
Given a scan, `tools/reconstruct_from_photos.py --scan scan.obj` (or
`.ply`) loads its geometry, aligns it to the fused landmark mesh
(multi-start similarity + trimmed ICP), and pulls each fused vertex
onto the measured surface — front-facing vertices move along z only,
so photo-derived xy (and the texture) stay exact — before re-running
the normal eye/hair passes. When a scan is present the synthetic
depth-amplification also backs off (gain 1.28 → 1.08, nose push
0.050 → 0.015 face-widths) and the hair shell is fitted to the scan's
bounds. Alignment and correction are covered by a synthetic test
(rotated/scaled/offset scan recovered to <0.7% of face width); the
first real scan still needs verifying end-to-end.

**Able to use, yes — with caveats about which sensor:**

- **Rear LiDAR** (iPhone 12 Pro and later Pro/Pro Max, iPad Pro 2020+):
  coarse and room-oriented (~256×192 depth, heavily smoothed, ~1 m minimum
  distance in most apps, cm-level accuracy). Good for overall head shape,
  true scale, ears/hair/back/neck coverage — **not** fine enough alone for
  eyelids/sockets/nose detail. Capture with a helper scanning you seated
  (Polycam/Scaniverse Object/Space mode, ~1–1.5 m, slow orbit, neutral
  expression, glasses off, even light) and export **OBJ or PLY** (textured
  mesh preferred; USDZ also possible but needs conversion).
- **Front TrueDepth** (Face ID sensor, all Face-ID iPhones): designed for
  faces — 640×480 depth at ~1 mm noise at 40 cm, and ARKit exposes a tracked
  face mesh + blend shapes. This is the right sensor for socket/nose/ear
  detail, but Apple doesn't hand out a personalized depth *scan* — getting
  raw TrueDepth frames out requires a custom iOS app (ARKit session →
  recorded depth/colour/intrinsics → TSDF reconstruction, e.g. the
  experimental open-source "Facer" project; not yet device-verified).
- **Photogrammetry** (RealityKit Object Capture): dense photo set →
  textured USDZ on a supported iOS device or a Mac with a capable GPU; if
  the source images carry depth, RealityKit uses it for real-world scale.
- **Portrait-mode HEIC originals**: iPhone Portrait photos embed a depth
  map — but only in the HEIC original; JPEG/PNG exports (like the current
  reference portraits) strip it. Re-exporting originals would give a
  frontal depth map for free.

**Integration (hybrid):**
take a scan mesh, align it to the fused landmark mesh (similarity +
trimmed ICP, seeded by face width/centroid), then sample the scan surface
along each landmark's normal to *correct the fused xyz* before smoothing,
socket carving and densification. This keeps the current topology, morph
sliders, eyeballs and texture atlas, while replacing estimated depth with
measured depth — and gains ears/back-of-head coverage the landmark mesh
can't see. To start: export one textured OBJ/PLY head scan (helper-scanned)
and drop it in Drive/the repo — the importer then runs against that
real file and the canonical assets are regenerated with measured depth.

## Parametric generator (experimental, `tools/generate_head.py`)

An alternative head builder that **creates its own 3D data** instead of
triangulating landmarks: ring sections (cranium → face → jaw → neck) from
the classical proportion canon (eye line at head middle, equal thirds,
five-eye rule, ears brow-to-nose-base), Gaussian sculpt bumps for nose,
brow, sockets, lips and chin, real ears, and a hair mass split by a
hairline curve — so the back of the head and neck are real geometry, not
the ellipsoid shell. It is similarity-aligned to the front photo's
landmarks (median residual ~0.03 face-widths), textured by projecting
every texel into the source photos, and reuses the same eyeball seating
as the reconstruction. Output mirrors the canonical assets
(`assets/generated/`, gitignored — regenerate with
`python3 tools/generate_head.py`).

Status: v2. Complete and recognisable, with the back-of-head lid-cut bug
fixed (front-hemisphere test), a radix dip + narrower bridge in the nose
profile, fuller globes (0.50E) over smaller lid openings with dark socket
backdrops, sculpted ear rims, a curved hairline with texture-band cleanup,
and shirt/scrubs sampling guards in the painter. `tools/blender_polish.py`
adds the Blender pass (densify + Cycles judgement renders +
`head_polished.blend`; see `tools/build_bpy_stubs.sh` for the headless
sandbox setup) and exports `assets/polished/`, which the web viewer can
toggle to via the Model selector (also published to GitHub Pages).
Remaining gaps: canon proportions rather than a fitted likeness, softer
texture than the landmark atlas, baked photo highlights, simple ears.
Next steps if pursued: per-person parameter fitting, delighted texture,
and an ARKit-style expression rig (see `MIRA_REFERENCE.md`).

## Mira reference model (web)

"Mira" is a finished Blender character (Drive `blender-head` project) built
on Blender Studio's Human Base Meshes bundle (**CC0 1.0**). A web-sized
export of her neutral head — baked skin/eye textures, teeth/tongue/brows/
lashes/gold hoops, and strand-thinned hair tubes — is selectable as a third
model in the web viewer (published at `docs/assets/mira/`). Regenerate with
`tools/export_mira.py` + `tools/export_mira_hair.py` (needs the Drive
project + headless `bpy`; see `MIRA_REFERENCE.md`). The `.blend` sources
stay out of the repo.

## GitHub Pages

The playable web build is published at
<https://mccarthyah.github.io/face-rigger/> by the GitHub Actions workflow in
`.github/workflows/pages.yml`, which uploads the `docs/` folder on every push
to this branch (and to `main` after merge). `docs/` is a copy of the web
viewer (`index.html`/`app.js`/`style.css` + the reconstructed mesh) — regenerate
it after changing the viewer with `./tools/sync_pages.sh`, then commit and push;
the workflow redeploys automatically.

To publish the Godot web export instead once you've built it locally, copy
`web_export/*` over `docs/` (keeping `docs/.nojekyll`), commit, and push.

## Project layout

```
project.godot            Godot 4.8 project (GL Compatibility renderer for Web)
main.tscn                entry scene (root node + scripts/main.gd)
scripts/main.gd          the whole rig: parametric head mesh, features,
                         hair/beard/caps/glasses, pose & expression
                         animation, slider UI, presets, save/load
assets/reference/        downscaled portraits the likeness was read from
assets/reconstructed/    photo-reconstructed head mesh (face.obj + textures)
assets/mira/             Mira CC0-base web export (gitignored — regenerate, see MIRA_REFERENCE.md)
export_presets.cfg       Web preset (single-threaded, web_export/index.html)
tools/export_web.sh      one-command Godot 4.8 web export
tools/serve_web.py       static server with .wasm MIME + COOP/COEP headers
tools/reconstruct_from_photos.py  offline multi-angle photo -> 3D head pipeline
tools/export_mira.py     Mira_Face.blend -> baked web OBJ (needs Drive project + bpy)
tools/export_mira_hair.py  Mira hair Curves -> thinned strand tubes (hair.obj)
tools/sync_pages.sh      regenerate docs/ (the GitHub Pages build) from the mirror + mesh
.github/workflows/pages.yml  deploys docs/ to GitHub Pages on push
docs/                    GitHub Pages build (web viewer + reconstructed mesh)
index.html/app.js/style.css  Three.js photo-head viewer + live camera capture
icon.svg                 project icon
```

## Customising further

- All geometry is procedural: head shape comes from `_deform()` in
  `scripts/main.gd`; features are repositioned every frame in `_layout()`
  from the same parameter values, so adding a slider usually means adding a
  default, a `_def(...)` row, and one line in `_layout()`.
- Salt-and-pepper hair/beard and the cap fabrics are generated
  `ImageTexture`s (`_salt_pepper_texture()`, `_cap_texture()`) — swap in
  photos of your own caps if you want exact patterns.
- Shape-changing sliders are listed in `SHAPE_PARAMS`; they flag a mesh
  rebuild (once per frame) instead of rebuilding on every slider tick.
