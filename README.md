# Face Rigger — parametric head & face simulation (Godot 4.8)

A Godot 4.8 project that builds a stylised-but-personal 3D head from a set of
reference portraits, with a full panel of adjustment sliders: head shape,
features, hair & beard, skin, expression/pose and scene. The head is a
parametric mesh (generated in `scripts/main.gd`) wearing separate brow, eye,
nose, mouth, moustache/goatee, hair, surgical-cap and glasses rigs, so every
slider moves real geometry.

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

## Browser mirror preview (`index.html` / `app.js` / `style.css`)

The repo root is also a dependency-free web page that mirrors the Godot
parameter set 1:1 (same ids, defaults, presets, blink/talk/idle logic) and
draws the face on a `<canvas>`. It exists so the likeness can be tuned
instantly in any browser — including Arena's live preview — and it shares its
parameter definitions with the Godot project: **if you change a default or
add a slider, change both `scripts/main.gd` and `app.js`** (`DEFAULTS`/`DEFS`).
The Godot build is the canonical 3D version; the mirror is front-view only
and fakes yaw/pitch with a squash transform.

> Sandbox note: this workspace's network blocks the GitHub release-asset
> host, so the 67 MB Godot editor binary and the 1.3 GB template pack could
> not be pulled in here to produce the `.wasm` export directly. That's why
> the export is one command (`tools/export_web.sh`) on a machine that has
> the Drive files, while the mirror preview covers interactive tuning in
> the meantime. The GDScript parses clean with `gdparse` (gdtoolkit).

## GitHub Pages

The playable web build is published at
<https://mccarthyah.github.io/face-rigger/> by the GitHub Actions workflow in
`.github/workflows/pages.yml`, which uploads the `docs/` folder on every push
to this branch (and to `main` after merge). `docs/` is a copy of the browser
mirror (`index.html`/`app.js`/`style.css`) — regenerate it after changing the
mirror with `./tools/sync_pages.sh`, then commit and push; the workflow
redeploys automatically.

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
export_presets.cfg       Web preset (single-threaded, web_export/index.html)
tools/export_web.sh      one-command Godot 4.8 web export
tools/serve_web.py       static server with .wasm MIME + COOP/COEP headers
tools/sync_pages.sh      regenerate docs/ (the GitHub Pages build) from the mirror
.github/workflows/pages.yml  deploys docs/ to GitHub Pages on push
docs/                    GitHub Pages build (copy of the browser mirror)
index.html/app.js/style.css  browser mirror preview (same sliders)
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
