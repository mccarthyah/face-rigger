#!/usr/bin/env python3
"""Blender (bpy) polish pass for the parametric generator output.

Pipeline:
  1. Read the generator OBJ (assets/generated, pipeline space:
     x right, y up, z toward viewer; shared verts, per-vertex UVs).
  2. Densify each material group with midpoint subdivision + Loop-style
     smoothing of the new vertices (originals never move; UVs follow
     barycentric weights). This is the same densifier the photo pipeline
     uses (densify_mesh in tools/reconstruct_from_photos.py) -- Blender's
     own SUBSURF modifier-apply OOMs in this 3.9GB sandbox, so subdivision
     happens in NumPy and Blender does materials / .blend / Cycles only.
  3. Build the mesh in Blender with an explicit axis map
     (file x,y,z -> Blender x,-z,y; a proper rotation), Principled
     materials with the generator textures, smooth shading.
  4. Export a polished OBJ back in pipeline space (groups
     face/hair/skin/eyeball, smooth vertex normals), save head_polished.blend,
     and optionally Cycles-render studio views for judging.

Requires the bpy wheel plus stub X11/GL libraries on this headless sandbox
(see tools/build_bpy_stubs.sh):

    pip install --break-system-packages bpy
    bash tools/build_bpy_stubs.sh          # writes /tmp/xstubs
    LD_LIBRARY_PATH=/tmp/xstubs:$LD_LIBRARY_PATH \
        python3 tools/blender_polish.py [--no-render]

On a normal desktop with a real Blender install the stubs are unnecessary.
"""
import argparse
import json
import os
import shutil
import sys

import numpy as np
import bpy
from mathutils import Vector

# (slot/material name == OBJ usemtl name, texture file or None, roughness)
MAT_DEF = [
    ("face", "texture.jpg", 0.62),
    ("hair", "hair_texture.png", 0.92),
    ("skin", None, 0.72),
    ("eyeball", "eyeball_texture.png", 0.55),
    ("socket", None, 0.95),
]
MAT_INDEX = {name: i for i, (name, _, _) in enumerate(MAT_DEF)}


# ---------------------------------------------------------------- densify --
def densify_mesh(positions, tris, levels=2):
    """Midpoint-subdivide ~4**levels x, tracking sparse barycentric weights
    over the original vertices (for UVs) and the parent triangle of every
    sub-face. New vertices are smoothed toward their neighbour mean
    (Loop-style); original positions never move. Returns (positions Nx3,
    weights, faces [(a, b, c, parent)]). Copied from
    tools/reconstruct_from_photos.py so this tool stays self-contained."""
    verts = [p.copy() for p in positions]
    weights = [{i: 1.0} for i in range(len(positions))]
    faces = [(a, b, c, ti) for ti, (a, b, c) in enumerate(tris)]
    edge_count = {}
    for a, b, c in tris:
        for x, y in ((a, b), (b, c), (c, a)):
            k = (min(x, y), max(x, y))
            edge_count[k] = edge_count.get(k, 0) + 1
    interior_edges = {k for k, c in edge_count.items() if c >= 2}

    def w_add(wa, wb):
        out = {}
        for i, w in wa.items():
            out[i] = out.get(i, 0.0) + w * 0.5
        for i, w in wb.items():
            out[i] = out.get(i, 0.0) + w * 0.5
        return out

    for _ in range(levels):
        edge_map = {}

        def mid(a, b):
            k = (min(a, b), max(a, b))
            m = edge_map.get(k)
            if m is None:
                m = len(verts)
                edge_map[k] = m
                verts.append((verts[a] + verts[b]) / 2.0)
                weights.append(w_add(weights[a], weights[b]))
            return m

        new_faces = []
        for a, b, c, parent in faces:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            new_faces += [(a, ab, ca, parent), (ab, b, bc, parent),
                          (ca, bc, c, parent), (ab, bc, ca, parent)]
        faces = new_faces
        adj = [set() for _ in verts]
        for a, b, c, _p in faces:
            adj[a].update((b, c)); adj[b].update((a, c)); adj[c].update((a, b))

        def smoothable(i):
            w = weights[i]
            if len(w) >= 3:
                return True
            if len(w) == 2:
                return tuple(sorted(w.keys())) in interior_edges
            return False

        for _it in range(2):
            src = [v.copy() for v in verts]
            for i in range(len(verts)):
                if adj[i] and smoothable(i):
                    mean = np.mean([src[j] for j in adj[i]], axis=0)
                    verts[i] = src[i] + 0.5 * (mean - src[i])
    return np.array(verts), weights, faces


def densify_group(verts, uvs, faces, levels):
    """Densify one material group's submesh; returns new verts/uvs/faces."""
    used, inv = np.unique(faces, return_inverse=True)
    sub_v = verts[used]
    sub_uv = uvs[used]
    sub_f = inv.reshape(faces.shape)
    tris = [tuple(int(x) for x in tri) for tri in sub_f]
    new_v, weights, new_f = densify_mesh([p for p in sub_v], tris, levels=levels)
    new_uv = np.zeros((len(new_v), 2))
    for i, w in enumerate(weights):
        acc = np.zeros(2)
        for idx, wt in w.items():
            acc += wt * sub_uv[idx]
        new_uv[i] = acc
    faces_out = np.array([(a, b, c) for a, b, c, _ in new_f], dtype=np.int64)
    return new_v, new_uv, faces_out


# ------------------------------------------------------------------- io --
def read_obj(path):
    """Pipeline-OBJ reader: shared verts, per-vertex UVs, faces per usemtl."""
    verts, uvs = [], []
    groups = {}
    mat = "face"
    with open(path) as f:
        for line in f:
            if line.startswith("v "):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("vt "):
                uvs.append([float(x) for x in line.split()[1:3]])
            elif line.startswith("usemtl "):
                mat = line.split()[1].strip()
            elif line.startswith("f "):
                idx = []
                for tok in line.split()[1:]:
                    idx.append(int(tok.split("/")[0]) - 1)
                if len(idx) >= 3:
                    groups.setdefault(mat, []).append(idx[:3])
    return np.array(verts, float), np.array(uvs, float), {
        k: np.array(v, np.int64) for k, v in groups.items()}


def smooth_normals(verts, faces):
    """Area-weighted smooth vertex normals for one group's faces."""
    tri = verts[faces]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    ln[ln == 0] = 1.0
    n = n / ln
    out = np.zeros_like(verts)
    for k in range(3):
        np.add.at(out, faces[:, k], n)
    ln = np.linalg.norm(out, axis=1, keepdims=True)
    ln[ln == 0] = 1.0
    return out / ln


def export_obj(verts, uvs, normals, groups, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "face.obj"), "w") as f:
        f.write("mtllib face.mtl\n")
        for v in verts:
            f.write(f"v {v[0]:.3f} {v[1]:.3f} {v[2]:.3f}\n")
        for u in uvs:
            f.write(f"vt {u[0]:.4f} {u[1]:.4f}\n")
        for n in normals:
            f.write(f"vn {n[0]:.3f} {n[1]:.3f} {n[2]:.3f}\n")
        for mat_name, _, _ in MAT_DEF:
            faces = groups.get(mat_name)
            if faces is None or len(faces) == 0:
                continue
            f.write(f"g {mat_name}\nusemtl {mat_name}\n")
            for a, b, c in faces:
                f.write(f"f {a+1}/{a+1}/{a+1} {b+1}/{b+1}/{b+1} {c+1}/{c+1}/{c+1}\n")
    return int(len(verts)), int(sum(len(g) for g in groups.values()))


# -------------------------------------------------------------- blender --
def file_to_blender(v):
    x, y, z = v
    return (x, -z, y)


def build_scene(in_dir, verts, uvs, groups):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("Head")
    all_faces, face_mats = [], []
    for mat_name, _, _ in MAT_DEF:
        faces = groups.get(mat_name)
        if faces is None:
            continue
        for a, b, c in faces:
            all_faces.append((int(a), int(b), int(c)))
            face_mats.append(MAT_INDEX[mat_name])
    bverts = [file_to_blender(tuple(v)) for v in verts]
    mesh.from_pydata(bverts, [], all_faces)
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            vi = mesh.loops[li].vertex_index
            uv_layer.data[li].uv = (float(uvs[vi][0]), float(uvs[vi][1]))
    # skin (ears) has no texture map: take its colour from the MTL Kd so it
    # doesn't render as blown-out white ovals against the textured face
    kd_skin = (0.55, 0.40, 0.36)
    try:
        cur = None
        for line in open(os.path.join(in_dir, "face.mtl")):
            if line.startswith("newmtl "):
                cur = line.split()[1].strip()
            elif cur == "skin" and line.startswith("Kd "):
                kd_skin = tuple(float(c) for c in line.split()[1:4])
    except OSError:
        pass

    def _lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    for mat_name, tex, rough in MAT_DEF:
        m = bpy.data.materials.new(mat_name)
        m.use_nodes = True
        bsdf = m.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Roughness"].default_value = rough
        if mat_name == "skin":
            bsdf.inputs["Base Color"].default_value = (
                _lin(kd_skin[0]), _lin(kd_skin[1]), _lin(kd_skin[2]), 1.0)
        elif mat_name == "socket":
            bsdf.inputs["Base Color"].default_value = (0.10, 0.07, 0.055, 1.0)
        if tex:
            img = bpy.data.images.load(os.path.join(in_dir, tex))
            node = m.node_tree.nodes.new("ShaderNodeTexImage")
            node.image = img
            m.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
        mesh.materials.append(m)
    for poly, mi in zip(mesh.polygons, face_mats):
        poly.material_index = mi
        poly.use_smooth = True
    obj = bpy.data.objects.new("Head", mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def look_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def render_views(obj, out_dir, samples, res, views):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.render.resolution_x = res
    scene.render.resolution_y = res
    scene.render.film_transparent = False
    scene.view_settings.exposure = -0.35
    world = bpy.data.worlds.new("Studio")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.055, 0.055, 0.065, 1.0)
    bg.inputs[1].default_value = 0.7

    coords = [tuple(v.co) for v in obj.data.vertices]
    xs = [c[0] for c in coords]; ys = [c[1] for c in coords]; zs = [c[2] for c in coords]
    centre = Vector(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2))
    r = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)) / 2.0
    # Pipeline coords are pixel-scale (~800 units tall): scale the Blender
    # object to ~2 units for sane lights/camera (OBJ export already done in
    # original units). Camera clip planes must bracket the subject too.
    s = 2.0 / (2.0 * r)
    obj.scale = (s, s, s)
    centre = centre * s
    r = r * s

    def add_light(name, loc, energy, color, size):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = energy
        data.color = color
        data.shape = "DISK"
        data.size = size
        o = bpy.data.objects.new(name, data)
        o.location = loc
        bpy.context.collection.objects.link(o)
        look_at(o, centre)
        return o

    add_light("Key", centre + Vector((-1.7 * r, -2.4 * r, 1.3 * r)), 450, (1.0, 0.96, 0.90), 1.6 * r)
    add_light("Fill", centre + Vector((2.0 * r, -2.0 * r, 0.2 * r)), 150, (0.92, 0.95, 1.0), 1.8 * r)
    add_light("Rim", centre + Vector((0.4 * r, 2.6 * r, 1.2 * r)), 420, (0.9, 0.95, 1.0), 1.2 * r)

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 55
    cam_data.clip_start = 0.05 * r
    cam_data.clip_end = 50.0 * r
    cam = bpy.data.objects.new("Cam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam
    dist = 3.1 * r
    eye_z = centre.z + 0.12 * r
    targets = {
        "front": (centre.x, centre.y - dist, eye_z),
        "profile": (centre.x + dist, centre.y - 0.12 * dist, eye_z),
        "threequarter": (centre.x + 0.62 * dist, centre.y - 0.78 * dist, eye_z + 0.18 * r),
        "back": (centre.x - 0.15 * dist, centre.y + dist, eye_z + 0.25 * r),
    }
    renders_dir = os.path.join(out_dir, "renders")
    os.makedirs(renders_dir, exist_ok=True)
    made = []
    for name in views:
        cam.location = targets[name]
        look_at(cam, (centre.x, centre.y, centre.z + 0.05 * r))
        scene.render.filepath = os.path.join(renders_dir, f"{name}.png")
        print(f"rendering {name} ...", flush=True)
        bpy.ops.render.render(write_still=True)
        made.append(scene.render.filepath)
    return made


# ------------------------------------------------------------------ main --
def main():
    ap = argparse.ArgumentParser(description="Blender polish + Cycles renders for the generated head")
    ap.add_argument("--in", dest="in_dir", default=None)
    ap.add_argument("--out", dest="out_dir", default=None)
    ap.add_argument("--levels", type=int, default=1,
                    help="Midpoint-subdivision levels per group (0=render only)")
    ap.add_argument("--samples", type=int, default=48)
    ap.add_argument("--res", type=int, default=720)
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--views", default="front,profile,threequarter,back")
    args = ap.parse_args()
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    in_dir = args.in_dir or os.path.join(repo, "assets", "generated")
    out_dir = args.out_dir or os.path.join(repo, "assets", "polished")
    print(f"blender {bpy.app.version_string}; in={in_dir} out={out_dir}", flush=True)

    verts, uvs, groups = read_obj(os.path.join(in_dir, "face.obj"))
    print(f"input: {len(verts)} verts, " +
          ", ".join(f"{k}={len(v)}f" for k, v in groups.items()), flush=True)

    all_v, all_uv, all_n, out_groups = [], [], [], {}
    offset = 0
    for mat_name, _, _ in MAT_DEF:
        faces = groups.get(mat_name)
        if faces is None or len(faces) == 0:
            continue
        if args.levels > 0:
            gv, guv, gf = densify_group(verts, uvs, faces, args.levels)
        else:
            used, inv = np.unique(faces, return_inverse=True)
            gv, guv = verts[used], uvs[used]
            gf = inv.reshape(faces.shape)
        gn = smooth_normals(gv, gf)
        print(f"  {mat_name}: {len(gv)} verts, {len(gf)} tris", flush=True)
        out_groups[mat_name] = gf + offset
        all_v.append(gv); all_uv.append(guv); all_n.append(gn)
        offset += len(gv)
    V = np.vstack(all_v); UV = np.vstack(all_uv); N = np.vstack(all_n)

    os.makedirs(out_dir, exist_ok=True)
    nv, nf = export_obj(V, UV, N, out_groups, out_dir)
    for tex in ("texture.jpg", "hair_texture.png", "eyeball_texture.png", "face.mtl"):
        src = os.path.join(in_dir, tex)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(out_dir, tex))
    print(f"exported {out_dir}/face.obj: {nv} verts, {nf} tris", flush=True)

    obj = build_scene(in_dir, V, UV, out_groups)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, "head_polished.blend"))
    print("saved head_polished.blend", flush=True)

    made = []
    if not args.no_render:
        made = render_views(obj, out_dir, args.samples, args.res,
                            [v.strip() for v in args.views.split(",") if v.strip()])
    report = {"blender": bpy.app.version_string, "densify_levels": args.levels,
              "verts": nv, "tris": nf,
              "groups": {k: int(len(v)) for k, v in out_groups.items()},
              "renders": [os.path.basename(p) for p in made],
              "input_verts": int(len(verts)),
              "input_groups": {k: int(len(v)) for k, v in groups.items()}}
    with open(os.path.join(out_dir, "report.json"), "w") as f:
        json.dump(report, f, indent=1)
    print("REPORT", json.dumps(report))


if __name__ == "__main__":
    main()
