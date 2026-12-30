#!/usr/bin/env python3
"""Export Mira's hair Curves grooms as thinned tube meshes for the web viewer.

The source grooms (Cascade, Face framing, Loose curls, Nape, Soft hairline)
hold ~30,730 strands × 43–57 points — far too much tube geometry to ship.
This script keeps an evenly-strided subset (~4,600 strands), resamples each
strand to 12 points, builds a 3-sided tube with radius scaled ×8 (plus a
root-bulk minimum radius) so the mass reads as solid hair at web scale —
sparser/thinner settings look balding (user verdict, 2026-12-30), and splits strands deterministically into three
shade groups (hair1/hair2/hair3) for a little colour variation.

Output: assets/mira/hair.obj + hair.mtl (pipeline space, same mapping as
tools/export_mira.py). The web viewer loads it as an extra file for the
`mira` model. Optionally renders the scene's Portrait camera with the
imported hair to verify placement (assets/mira/renders/portrait_hair.png).

    LD_LIBRARY_PATH=/tmp/xstubs:$LD_LIBRARY_PATH \
        python3 tools/export_mira_hair.py [--blend ...] [--no-render]
"""
import argparse
import hashlib
import os

import numpy as np
import bpy

# per-object strand budgets (source counts in comments)
BUDGETS = {
    'Cascade': 800,        # 7,400 ×2
    'Face framing': 600,   # 4,300 ×2
    'Loose curls': 220,    # 425 ×2
    'Nape': 500,           # 4,800
    'Soft hairline': 420,  # 840 ×2
}
MAX_PTS = 12
SIDES = 3
RADIUS_SCALE = 8.0
RADIUS_MIN = 0.0042
SHADES = ['hair1', 'hair2', 'hair3']
SHADE_KD = {'hair1': (0.055, 0.028, 0.014), 'hair2': (0.10, 0.055, 0.028),
            'hair3': (0.16, 0.095, 0.05)}


def pipe(a):
    a = np.asarray(a, dtype=np.float64)
    return np.stack([a[:, 0], a[:, 2], -a[:, 1]], axis=1)


def shade_of(obj_name, strand_idx):
    h = int(hashlib.md5(f'{obj_name}:{strand_idx}'.encode()).hexdigest()[:6], 16)
    return SHADES[h % 3]


def build_tubes(pts, radii, phase):
    """pts: (P,3) world resampled points, radii: (P,) -> verts, normals, faces(local)."""
    P = len(pts)
    tang = np.zeros_like(pts)
    tang[1:-1] = pts[2:] - pts[:-2]
    tang[0] = pts[1] - pts[0]
    tang[-1] = pts[-1] - pts[-2]
    ln = np.linalg.norm(tang, axis=1, keepdims=True)
    tang = tang / np.maximum(ln, 1e-12)
    ref = np.tile(np.array([0.0, 0.0, 1.0]), (P, 1))
    bad = np.abs(tang @ np.array([0.0, 0.0, 1.0])) > 0.9
    ref[bad] = np.array([1.0, 0.0, 0.0])
    n1 = np.cross(tang, ref)
    n1 = n1 / np.maximum(np.linalg.norm(n1, axis=1, keepdims=True), 1e-12)
    n2 = np.cross(n1, tang)
    angs = np.pi / 4 + np.arange(SIDES) * (2 * np.pi / SIDES)
    verts, norms, uvs = [], [], []
    for i in range(P):
        t = i / max(P - 1, 1)  # 0 root -> 1 tip: extra bulk at the root
        r = max(radii[i] * RADIUS_SCALE, RADIUS_MIN * (1.35 - 0.75 * t))
        for a in angs:
            d = np.cos(a) * n1[i] + np.sin(a) * n2[i]
            verts.append(pts[i] + d * r)
            norms.append(d)
            uvs.append((t, phase))  # (along-strand 0=root..1=tip, random phase) for viewer wind
    faces = []
    for i in range(P - 1):
        for k in range(SIDES):
            k2 = (k + 1) % SIDES
            a, b = i * SIDES + k, i * SIDES + k2
            c, d = (i + 1) * SIDES + k, (i + 1) * SIDES + k2
            faces.append((a, b, c))
            faces.append((b, d, c))
    return np.array(verts), np.array(norms), np.array(uvs), faces


def main():
    ap = argparse.ArgumentParser(description='Export Mira hair as thinned tubes')
    ap.add_argument('--blend', default='/tmp/blender-head/Mira_Face.blend')
    ap.add_argument('--out', default=None)
    ap.add_argument('--no-render', action='store_true')
    ap.add_argument('--render-samples', type=int, default=16)
    args = ap.parse_args()
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = args.out or os.path.join(repo, 'assets', 'mira')

    bpy.ops.wm.open_mainfile(filepath=args.blend)
    groups = {s: {'v': [], 'n': [], 'uv': [], 'f': [], 'off': 0} for s in SHADES}
    total_strands = 0
    for ob in bpy.data.objects:
        if ob.type != 'CURVES':
            continue
        key = next((k for k in BUDGETS if ob.name.startswith(k)), None)
        if key is None:
            print(f'skip unknown curves {ob.name!r}', flush=True)
            continue
        cu = ob.data
        off = np.empty(len(cu.curve_offset_data))
        cu.curve_offset_data.foreach_get('value', off)
        off = off.astype(int)
        posd = cu.attributes['position'].data
        pos = np.empty(len(posd) * 3)
        posd.foreach_get('vector', pos)
        pos = pos.reshape(-1, 3)
        radd = cu.attributes['radius'].data
        rad = np.empty(len(radd))
        radd.foreach_get('value', rad)
        M = np.array(ob.matrix_world, dtype=np.float64)
        pos_w = pos @ M[:3, :3].T + M[:3, 3]
        n_strands = len(off) - 1
        budget = min(BUDGETS[key], n_strands)
        stride = max(1, round(n_strands / budget))
        kept = 0
        for si in range(0, n_strands, stride):
            a, b = off[si], off[si + 1]
            if b - a < 2:
                continue
            idx = np.unique(np.linspace(a, b - 1, min(MAX_PTS, b - a)).round().astype(int))
            phase = int(hashlib.md5(f'{ob.name}:{si}:phase'.encode()).hexdigest()[:6], 16) / 0xFFFFFF
            v, n, uv_, f = build_tubes(pos_w[idx], rad[idx], phase)
            g = groups[shade_of(ob.name, si)]
            g['v'].append(v)
            g['n'].append(n)
            g['uv'].append(uv_)
            o = g['off']
            g['f'].extend((x + o, y + o, z + o) for x, y, z in f)
            g['off'] += len(v)
            kept += 1
        total_strands += kept
        print(f'{ob.name}: {n_strands} strands -> kept {kept} (stride {stride})', flush=True)

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'hair.mtl'), 'w') as fo:
        for s in SHADES:
            kd = ' '.join(f'{c:.3f}' for c in SHADE_KD[s])
            fo.write(f'newmtl {s}\nKa 0.3 0.3 0.3\nKd {kd}\nKs 0.05 0.05 0.05\nNs 24\n')
    total_tris = 0
    with open(os.path.join(out_dir, 'hair.obj'), 'w') as fo:
        fo.write('mtllib hair.mtl\n')
        blocks = []
        offset = 0
        for s in SHADES:
            g = groups[s]
            v = np.concatenate(g['v']) if g['v'] else np.zeros((0, 3))
            n = np.concatenate(g['n']) if g['n'] else np.zeros((0, 3))
            uv = np.concatenate(g['uv']) if g['uv'] else np.zeros((0, 2))
            blocks.append((s, v, uv, n, g['f'], offset))
            offset += len(v)
        for s, v, uv, n, f, off in blocks:
            for p in pipe(v):
                fo.write(f'v {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}\n')
        for s, v, uv, n, f, off in blocks:
            for u in uv:
                fo.write(f'vt {u[0]:.4f} {u[1]:.4f}\n')
        for s, v, uv, n, f, off in blocks:
            for p in pipe(n):
                fo.write(f'vn {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}\n')
        for s, v, uv, n, f, off in blocks:
            if not f:
                continue
            fo.write(f'g {s}\nusemtl {s}\n')
            for a, b, c in f:
                fo.write(f'f {a+1+off}/{a+1+off}/{a+1+off} {b+1+off}/{b+1+off}/{b+1+off} {c+1+off}/{c+1+off}/{c+1+off}\n')
            total_tris += len(f)
    print(f'exported hair: {total_strands} strands, {total_tris} tris -> {out_dir}/hair.obj', flush=True)

    if not args.no_render:
        print('rendering verification portrait ...', flush=True)
        try:
            for ob in bpy.data.objects:
                if ob.type == 'CURVES':
                    ob.hide_render = True
            bpy.ops.wm.obj_import(filepath=os.path.join(out_dir, 'hair.obj'))
            sc = bpy.context.scene
            sc.render.engine = 'CYCLES'
            sc.cycles.device = 'CPU'
            sc.cycles.samples = args.render_samples
            sc.cycles.use_denoising = False
            sc.render.resolution_x = 720
            sc.render.resolution_y = 720
            rdir = os.path.join(out_dir, 'renders')
            os.makedirs(rdir, exist_ok=True)
            sc.render.filepath = os.path.join(rdir, 'portrait_hair.png')
            bpy.ops.render.render(write_still=True)
            print('rendered portrait_hair.png', flush=True)
        except Exception as e:
            print(f'hair preview render failed ({type(e).__name__}: {e}) — export still written', flush=True)
    print('DONE', {'strands': total_strands, 'tris': total_tris})


if __name__ == '__main__':
    main()
