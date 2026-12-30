#!/usr/bin/env python3
"""Export the Mira head to a web/Godot OBJ in pipeline space.

Source: `Mira_Face.blend` from the Drive `blender-head` project — a female
head/neck built on the Blender Studio **Human Base Meshes** bundle
(CC0 1.0; see MIRA_REFERENCE.md). The .blend itself is NOT in this repo;
extract the Drive zip to /tmp/blender-head/ (or pass --blend).

What it does (bpy, same headless setup as tools/blender_polish.py):
  1. Neutralises all shape keys (the exported pose is neutral).
  2. Bakes the procedural skin/vermilion materials to image textures
     (albedo + tangent-space normal for skin; albedo for lips) using the
     head mesh's existing UVMap, with all polygons temporarily assigned
     to the slot being baked.
  3. Eyes have no UVs — their colour lives in a vertex-colour attribute.
     Generates a spherical UV (seam at the back of the eyeball) and
     rasterises the vertex colours into a 1024 texture per eye (nearest-
     vertex sampling over the direction sphere; a Cycles bake with only
     the sclera material active misses the separately-slotted pupil).
  4. Converts brow/lash curves to meshes (decimated to ~80k tris each),
     evaluates teeth/tongue at SUBSURF level 1, and writes a grouped OBJ
     in pipeline space (x right, y up, z toward viewer) with groups:
     face, lips, cavity, eye_l, eye_r, teeth_u, teeth_l, tongue,
     brow_l, brow_r, lash_l, lash_r, hoop_l, hoop_r.
  5. Renders the scene's own Portrait camera view as a preview.

Hair curves are NOT exported: each groom object evaluates to ~422k curve
points (millions of tube tris) — it needs strand thinning first (TODO).
Brows/lashes converted instead.

    LD_LIBRARY_PATH=/tmp/xstubs:$LD_LIBRARY_PATH \
        python3 tools/export_mira.py [--blend /tmp/blender-head/Mira_Face.blend]
"""
import argparse
import json
import os
import sys

import numpy as np
import bpy


def lin2srgb(c):
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1.0 / 2.4) - 0.055


def hexcol(rgb_lin):
    return '#' + ''.join(f'{max(0, min(255, round(lin2srgb(c) * 255))):02x}'
                         for c in rgb_lin[:3])


def find_obj(substr):
    for ob in bpy.data.objects:
        if substr in ob.name:
            return ob
    raise KeyError(f'object containing {substr!r} not found')


def neutralise(ob):
    sk = ob.data.shape_keys if hasattr(ob.data, 'shape_keys') else None
    if sk:
        for kb in sk.key_blocks[1:]:
            kb.value = 0.0


def new_image(name, size, noncolor=False):
    img = bpy.data.images.new(name, size, size, alpha=False)
    if noncolor:
        img.colorspace_settings.name = 'Non-Color'
    return img


def save_img(img, path):
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    a = np.array(img.pixels[:]).reshape(-1, 4)
    print(f"  saved {os.path.basename(path)} mean RGB "
          f"{a[:, :3].mean(axis=0).round(3)}", flush=True)


def bake(ob, mat, img, btype, uv_layer=None):
    """Bake into img using mat's active image-texture node (Blender rules)."""
    sc = bpy.context.scene
    nt = mat.node_tree
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = img
    tex.name = 'BakeTarget'
    nt.nodes.active = tex
    for i, s in enumerate(ob.data.materials):
        if s == mat:
            ob.active_material_index = i
            break
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    kw = dict(margin=16, use_clear=True)
    if uv_layer:
        kw['uv_layer'] = uv_layer
    if btype == 'DIFFUSE':
        bpy.ops.object.bake(type='DIFFUSE', pass_filter={'COLOR'}, **kw)
    else:
        bpy.ops.object.bake(type='NORMAL', normal_space='TANGENT', **kw)
    nt.nodes.remove(tex)


def eval_mesh(ob, uv_layer_name=None):
    """Evaluated mesh -> world verts/normals, loop UVs, polys (vi, mat, loops)."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    m = ev.data
    nv = len(m.vertices)
    co = np.empty(nv * 3)
    m.vertices.foreach_get('co', co)
    co = co.reshape(nv, 3)
    nr = np.empty(nv * 3)
    m.vertices.foreach_get('normal', nr)
    nr = nr.reshape(nv, 3)
    M = np.array(ev.matrix_world, dtype=np.float64)
    verts = co @ M[:3, :3].T + M[:3, 3]
    try:
        Nm = np.linalg.inv(M[:3, :3]).T
    except np.linalg.LinAlgError:
        Nm = M[:3, :3]
    norms = nr @ Nm.T
    ln = np.linalg.norm(norms, axis=1, keepdims=True)
    norms = norms / np.maximum(ln, 1e-12)
    uv_arr = None
    if uv_layer_name and uv_layer_name in m.uv_layers:
        data = m.uv_layers[uv_layer_name].data
        uv_arr = np.empty(len(data) * 2)
        data.foreach_get('uv', uv_arr)
        uv_arr = uv_arr.reshape(-1, 2)
    polys = [(tuple(p.vertices), p.material_index, tuple(p.loop_indices))
             for p in m.polygons]
    return verts, norms, uv_arr, polys


def sphere_uvs(ob, centre_w):
    """Create a spherical UV layer on ob (seam toward the back of the head)."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    m = ev.data
    M = np.array(ev.matrix_world, dtype=np.float64)
    nv = len(m.vertices)
    co = np.empty(nv * 3)
    m.vertices.foreach_get('co', co)
    co = co.reshape(nv, 3)
    vw = co @ M[:3, :3].T + M[:3, 3]
    d = vw - centre_w
    d = d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-12)
    head = find_obj('Head and neck')
    hc = np.array(head.matrix_world, dtype=np.float64)[:3, 3]
    # head object's origin is not its centre; use evaluated bbox centre
    hv, _, _, _ = eval_mesh(head)
    hc = (hv.min(axis=0) + hv.max(axis=0)) / 2
    seam = hc - centre_w            # toward back of head
    seam[2] = 0.0
    seam = seam / (np.linalg.norm(seam) or 1.0)
    right = np.cross(np.array([0.0, 0.0, 1.0]), seam)
    if np.linalg.norm(right) < 1e-6:
        right = np.array([1.0, 0.0, 0.0])
    right = right / np.linalg.norm(right)
    theta = np.arctan2(d @ right, -(d @ seam))       # wrap at d == seam (back)
    u = (theta + np.pi) / (2 * np.pi)
    v = np.arccos(np.clip(d[:, 2], -1, 1)) / np.pi
    layer = m.uv_layers.new(name='SphereUV')
    # NOTE: writes go to the evaluated copy's mesh; apply to the real mesh by
    # matching vertex order (no modifiers on eyes, so indices align).
    real = ob.data
    rlayer = real.uv_layers.new(name='SphereUV')
    for li, loop in enumerate(rlayer.data):
        vi = real.loops[li].vertex_index
        loop.uv = (float(u[vi]), float(v[vi]))
    return 'SphereUV'


def rasterize_eye_texture(eye, head_centre, path, size=1024):
    """Sample the eye's 'Iris fibers' vertex colours onto its spherical UV.

    Inverse of sphere_uvs(): for each texel direction, take the colour of
    the nearest vertex direction (KD-tree), then flip rows for PNG/three.js
    (image top = v 1)."""
    from PIL import Image, ImageFilter
    from scipy.spatial import cKDTree
    dg = bpy.context.evaluated_depsgraph_get()
    ev = eye.evaluated_get(dg)
    m = ev.data
    nv = len(m.vertices)
    co = np.empty(nv * 3)
    m.vertices.foreach_get('co', co)
    co = co.reshape(nv, 3)
    M = np.array(ev.matrix_world, dtype=np.float64)
    w = co @ M[:3, :3].T + M[:3, 3]
    cen = w.mean(axis=0)
    ca = m.color_attributes['Iris fibers'].data
    cols = np.empty(len(ca) * 4)
    ca.foreach_get('color', cols)
    cols = cols.reshape(-1, 4)[:, :3]
    seam = head_centre - cen
    seam[2] = 0.0
    seam = seam / (np.linalg.norm(seam) or 1.0)
    right = np.cross(np.array([0.0, 0.0, 1.0]), seam)
    right = right / np.linalg.norm(right)
    d = w - cen
    d = d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-12)
    tree = cKDTree(d)
    us = (np.arange(size) + 0.5) / size
    vs = (np.arange(size) + 0.5) / size
    theta = us * 2 * np.pi - np.pi
    dz = np.cos(vs * np.pi)
    horiz = np.sin(vs * np.pi)
    cx = -np.cos(theta) * seam[0] + np.sin(theta) * right[0]
    cy = -np.cos(theta) * seam[1] + np.sin(theta) * right[1]
    dirs = np.empty((size, size, 3))
    dirs[:, :, 0] = cx[None, :] * horiz[:, None]
    dirs[:, :, 1] = cy[None, :] * horiz[:, None]
    dirs[:, :, 2] = dz[:, None]
    _, idx = tree.query(dirs.reshape(-1, 3))
    tex = cols[idx].reshape(size, size, 3)
    srgb = np.where(tex <= 0.0031308, 12.92 * tex,
                    1.055 * np.power(np.maximum(tex, 0), 1.0 / 2.4) - 0.055)
    img = Image.fromarray((np.clip(srgb, 0, 1) * 255).astype(np.uint8))
    img = img.transpose(Image.FLIP_TOP_BOTTOM).filter(ImageFilter.GaussianBlur(0.8))
    img.save(path)
    print(f"  saved {os.path.basename(path)} mean RGB "
          f"{np.asarray(img).reshape(-1, 3).mean(axis=0).round(1)}", flush=True)


GROUP_ORDER = ['face', 'lips', 'cavity', 'eye_l', 'eye_r', 'teeth_u', 'teeth_l',
               'tongue', 'brow_l', 'brow_r', 'lash_l', 'lash_r', 'hoop_l', 'hoop_r']


def build_group(name, verts, norms, uv_arr, polys, mat_filter=None):
    """Deduplicate (vertex, uv) corners for one export group."""
    out_v, out_n, out_uv, faces = [], [], [], []
    key2idx = {}

    def corner(vi, li):
        u, v = (float(uv_arr[li][0]), float(uv_arr[li][1])) if uv_arr is not None else (0.5, 0.5)
        key = (vi, round(u, 4), round(v, 4))
        idx = key2idx.get(key)
        if idx is None:
            idx = len(out_v)
            key2idx[key] = idx
            out_v.append(verts[vi])
            out_n.append(norms[vi])
            out_uv.append((u, v))
        return idx

    for vs, mi, loops in polys:
        if mat_filter is not None and mi != mat_filter:
            continue
        tri = [corner(vs[k], loops[k]) for k in range(len(vs))]
        for k in range(1, len(tri) - 1):
            faces.append((tri[0], tri[k], tri[k + 1]))
    return name, np.array(out_v), np.array(out_uv), np.array(out_n), faces


def pipe(a):
    """Blender world -> pipeline space (x right, y up, z toward viewer)."""
    a = np.asarray(a, dtype=np.float64)
    return np.stack([a[:, 0], a[:, 2], -a[:, 1]], axis=1)


def write_obj(groups, out_dir, mtl_lines):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'face.mtl'), 'w') as f:
        f.write(mtl_lines)
    stats = {}
    with open(os.path.join(out_dir, 'face.obj'), 'w') as f:
        f.write('mtllib face.mtl\n')
        offset = 0
        blocks = []
        for name, v, uv, n, faces in groups:
            blocks.append((name, v, uv, n, faces, offset))
            offset += len(v)
        for name, v, uv, n, faces, off in blocks:
            pv = pipe(v)
            for p in pv:
                f.write(f"v {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}\n")
        for name, v, uv, n, faces, off in blocks:
            for u in uv:
                f.write(f"vt {u[0]:.4f} {u[1]:.4f}\n")
        for name, v, uv, n, faces, off in blocks:
            pn = pipe(n)
            for p in pn:
                f.write(f"vn {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}\n")
        for name, v, uv, n, faces, off in blocks:
            if not faces:
                continue
            f.write(f"g {name}\nusemtl {name}\n")
            for a, b, c in faces:
                f.write(f"f {a+1+off}/{a+1+off}/{a+1+off} "
                        f"{b+1+off}/{b+1+off}/{b+1+off} "
                        f"{c+1+off}/{c+1+off}/{c+1+off}\n")
            stats[name] = {'verts': int(len(v)), 'tris': int(len(faces))}
    return stats


def curve_to_decimated_mesh(ob, max_tris=80000):
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.convert(target='MESH')
    mob = bpy.context.active_object
    n = len(mob.data.polygons)
    if n > max_tris:
        md = mob.modifiers.new('WebDecimate', 'DECIMATE')
        md.ratio = max_tris / n
        print(f"  {ob.name}: {n} polys -> decimate {md.ratio:.2f}", flush=True)
    return mob


def main():
    ap = argparse.ArgumentParser(description='Export Mira head to pipeline OBJ')
    ap.add_argument('--blend', default='/tmp/blender-head/Mira_Face.blend')
    ap.add_argument('--out', default=None)
    ap.add_argument('--no-bake', action='store_true')
    ap.add_argument('--no-render', action='store_true')
    ap.add_argument('--render-samples', type=int, default=24)
    args = ap.parse_args()
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = args.out or os.path.join(repo, 'assets', 'mira')

    bpy.ops.wm.open_mainfile(filepath=args.blend)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = 16
    sc.cycles.use_denoising = False

    head = find_obj('Head and neck')
    eye_l, eye_r = find_obj('Eye   /   L'), find_obj('Eye   /   R')
    teeth_u, teeth_l = find_obj('Upper teeth'), find_obj('Lower teeth')
    tongue = find_obj('Tongue')
    for ob in (head, teeth_u, teeth_l, tongue):
        neutralise(ob)

    def slot_of(ob, substr):
        for i, m in enumerate(ob.data.materials):
            if m and substr in m.name:
                return i, m
        raise KeyError(substr)

    baked = {}
    if not args.no_bake:
        print('baking head textures ...', flush=True)
        orig_idx = [p.material_index for p in head.data.polygons]
        skin_i, skin_m = slot_of(head, 'Warm porcelain')
        lips_i, lips_m = slot_of(head, 'Vermilion')
        for p in head.data.polygons:
            p.material_index = skin_i
        img = new_image('mira_skin_base', 2048)
        bake(head, skin_m, img, 'DIFFUSE', uv_layer='UVMap')
        save_img(img, os.path.join(out_dir, 'mira_skin_base.png'))
        imgn = new_image('mira_skin_normal', 2048, noncolor=True)
        bake(head, skin_m, imgn, 'NORMAL', uv_layer='UVMap')
        save_img(imgn, os.path.join(out_dir, 'mira_skin_normal.png'))
        for p in head.data.polygons:
            p.material_index = lips_i
        imgl = new_image('mira_lips_base', 1024)
        bake(head, lips_m, imgl, 'DIFFUSE', uv_layer='UVMap')
        save_img(imgl, os.path.join(out_dir, 'mira_lips_base.png'))
        for p, idx in zip(head.data.polygons, orig_idx):
            p.material_index = idx
        baked['skin'] = True

        print('rasterising eye vertex colours ...', flush=True)
        hv, _, _, _ = eval_mesh(head)
        head_c = (hv.min(axis=0) + hv.max(axis=0)) / 2
        for tag, eye in (('eye_l', eye_l), ('eye_r', eye_r)):
            ev_, _, _, _ = eval_mesh(eye)
            centre_w = ev_.mean(axis=0)
            sphere_uvs(eye, centre_w)
            rasterize_eye_texture(eye, head_c,
                                  os.path.join(out_dir, f'mira_{tag}.png'))
    else:
        print('baking skipped (--no-bake)', flush=True)

    # teeth/tongue: one SUBSURF level for the web (viewport levels are used
    # by the evaluated export below)
    for ob in (teeth_u, teeth_l, tongue):
        for md in ob.modifiers:
            if md.type == 'SUBSURF':
                md.levels = 1
    print('converting brows/lashes ...', flush=True)
    brow_l = curve_to_decimated_mesh(find_obj('Brow   /   L'))
    brow_r = curve_to_decimated_mesh(find_obj('Brow   /   R'))
    lash_l = curve_to_decimated_mesh(find_obj('Lashes   /   L'))
    lash_r = curve_to_decimated_mesh(find_obj('Lashes   /   R'))

    print('building export groups ...', flush=True)
    groups = {}
    hv, hn, huv, hp = eval_mesh(head, 'UVMap')
    skin_i, _ = slot_of(head, 'Warm porcelain')
    lips_i, _ = slot_of(head, 'Vermilion')
    cav_i, _ = slot_of(head, 'Oral cavity')
    groups['face'] = build_group('face', hv, hn, huv, hp, mat_filter=skin_i)
    groups['lips'] = build_group('lips', hv, hn, huv, hp, mat_filter=lips_i)
    groups['cavity'] = build_group('cavity', hv, hn, huv, hp, mat_filter=cav_i)
    for gname, eye in (('eye_l', eye_l), ('eye_r', eye_r)):
        ev_, en_, euv_, ep_ = eval_mesh(eye, 'SphereUV')
        groups[gname] = build_group(gname, ev_, en_, euv_, ep_)
    for gname, ob in (('teeth_u', teeth_u), ('teeth_l', teeth_l), ('tongue', tongue),
                      ('brow_l', brow_l), ('brow_r', brow_r),
                      ('lash_l', lash_l), ('lash_r', lash_r),
                      ('hoop_l', find_obj('Gold hoop   /   L')),
                      ('hoop_r', find_obj('Gold hoop   /   R'))):
        v_, n_, uv_, p_ = eval_mesh(ob)
        groups[gname] = build_group(gname, v_, n_, uv_, p_)

    cols = {
        'cavity': (0.06, 0.0, 0.01), 'teeth_u': (0.62, 0.53, 0.42),
        'teeth_l': (0.62, 0.53, 0.42), 'tongue': (0.35, 0.06, 0.06),
        'brow_l': (0.046, 0.017, 0.009), 'brow_r': (0.046, 0.017, 0.009),
        'lash_l': (0.03, 0.011, 0.006), 'lash_r': (0.03, 0.011, 0.006),
        'hoop_l': (0.86, 0.46, 0.145), 'hoop_r': (0.86, 0.46, 0.145),
    }
    mtl = []
    mtl.append('newmtl face\nKa 1 1 1\nKd 1 1 1\nKs 0.05 0.05 0.05\nNs 24\n'
               + ('map_Kd mira_skin_base.png\nmap_Bump mira_skin_normal.png\n' if baked.get('skin') else ''))
    mtl.append('newmtl lips\nKa 1 1 1\nKd 1 1 1\nKs 0.05 0.05 0.05\nNs 24\n'
               + ('map_Kd mira_lips_base.png\nmap_Bump mira_skin_normal.png\n' if baked.get('skin') else ''))
    for gname in GROUP_ORDER[2:]:
        kd = ' '.join(f'{c:.3f}' for c in cols.get(gname, (1.0, 1.0, 1.0)))
        extra = ''
        if gname in ('eye_l', 'eye_r') and baked.get('skin'):
            extra = f'map_Kd mira_{gname}.png\n'
        mtl.append(f'newmtl {gname}\nKa 0.4 0.4 0.4\nKd {kd}\nKs 0.05 0.05 0.05\nNs 24\n{extra}')
    mtl_text = ''.join(mtl)

    ordered = [groups[g] for g in GROUP_ORDER if g in groups]
    stats = write_obj(ordered, out_dir, mtl_text)
    total_tris = sum(s['tris'] for s in stats.values())
    print(f"exported {out_dir}: {total_tris} tris", flush=True)

    report = {
        'source': 'Mira_Face.blend (Drive blender-head) — Blender Studio Human Base Meshes, CC0 1.0',
        'baked': bool(baked.get('skin')),
        'hair_exported': 'separate file (hair.obj via tools/export_mira_hair.py)',
        'hair_note': '~30.7k Curves strands thinned to ~2.6k tubes (226k tris); see export_mira_hair.py',
        'groups': stats, 'total_tris': total_tris,
        'viewer_hex': {k: hexcol(v) for k, v in cols.items()},
    }
    with open(os.path.join(out_dir, 'report.json'), 'w') as f:
        json.dump(report, f, indent=1)
    print('VIEWER_HEX', json.dumps(report['viewer_hex']))

    if not args.no_render:
        print('rendering portrait preview ...', flush=True)
        try:
            sc.cycles.samples = args.render_samples
            sc.render.resolution_x = 720
            sc.render.resolution_y = 720
            rdir = os.path.join(out_dir, 'renders')
            os.makedirs(rdir, exist_ok=True)
            sc.render.filepath = os.path.join(rdir, 'portrait.png')
            bpy.ops.render.render(write_still=True)
            print('rendered portrait.png', flush=True)
        except Exception as e:
            print(f'render failed ({type(e).__name__}: {e}) — export is still valid', flush=True)
    print('DONE', json.dumps({'tris': total_tris, 'groups': list(stats)}))


if __name__ == '__main__':
    main()
