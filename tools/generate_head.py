#!/usr/bin/env python3
"""Parametric head generator ("creates its own 3D data").

Builds a complete head — cranium, face, jaw, neck, ears, hair mass — from
anatomical proportions (the classical canon: eye line at head middle, equal
thirds hairline/brow/nose-base/chin, five-eye rule, ears from brow line to
nose base, cranium ~2/3 of the head) instead of triangulating landmarks.

Pipeline:
  1. Ring sections (elliptical, superellipse-flattened) along the vertical
     axis give the closed head surface, back of head included.
  2. Gaussian "sculpt" bumps shape nose bridge/tip, brow ridge, eye sockets,
     cheekbones, lips, chin.
  3. The mesh is similarity-aligned (Umeyama) to the reference photo's
     MediaPipe landmarks, so it lands in the same frame as the reconstructed
     head and the existing eyeball specs apply.
  4. Texture is painted by projecting each texel's 3D point into every
     source photo (inverse affine per view) and blending by facing weight;
     uncovered areas (back of head) are nearest-filled, and the hair texture
     is tinted from the average hair colour sampled from the photos.
  5. Eyeball spheres from the existing pipeline are seated in the carved
     lid openings.

Output mirrors the canonical assets (face.obj/.mtl, texture.jpg,
hair_texture.png, eyeball_texture.png) so the render previews, the web
viewer and Godot can consume it unchanged. Experimental: lives in
assets/generated/ until judged better than the landmark reconstruction.

Usage:
  python3 tools/generate_head.py [--out assets/generated] [photos...]
"""
import argparse
import json
import os
import sys

import numpy as np
from PIL import Image
from scipy.interpolate import PchipInterpolator

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reconstruct_from_photos as R

# --- anatomical keyframes: (y, rx, rz, cz) in face-width units ---------------
# Frame: x right, y down, z away (back +), origin at eye-line centre.
# Eye line = head middle; brow -0.18, nose base +0.28, chin +0.82 (equal-ish
# thirds hairline -0.62 / brow / nose base / chin); cranium widest at y~-0.4.
KEYS = [
    (-0.85, 0.030, 0.030, 0.100),   # crown pole
    (-0.80, 0.340, 0.400, 0.120),
    (-0.68, 0.500, 0.560, 0.130),
    (-0.52, 0.550, 0.620, 0.120),   # cranium widest
    (-0.34, 0.555, 0.615, 0.110),
    (-0.18, 0.550, 0.590, 0.100),   # brow level
    ( 0.00, 0.545, 0.560, 0.090),   # eye line
    ( 0.16, 0.540, 0.540, 0.080),   # cheekbones
    ( 0.30, 0.520, 0.520, 0.070),   # nose base level
    ( 0.45, 0.525, 0.505, 0.060),
    ( 0.58, 0.490, 0.465, 0.050),   # mouth level
    ( 0.70, 0.455, 0.425, 0.040),
    ( 0.82, 0.400, 0.375, 0.030),   # chin
    ( 0.95, 0.310, 0.330, 0.040),   # under chin
    ( 1.10, 0.260, 0.260, 0.070),   # neck
    ( 1.32, 0.250, 0.250, 0.080),   # neck bottom
]
_ky = np.array([k[0] for k in KEYS])
_rx = PchipInterpolator(_ky, [k[1] for k in KEYS])
_rz = PchipInterpolator(_ky, [k[2] for k in KEYS])
_cz = PchipInterpolator(_ky, [k[3] for k in KEYS])
Y_TOP, Y_BOT = -0.875, 1.34


def _spow(v, e=0.82):
    return np.sign(v) * np.abs(v) ** e


def surface_points(phi, y):
    """Generator-frame surface point(s) for angle phi (0=back, pi=front)
    and height y, including sculpt bumps. phi/y broadcast together."""
    phi = np.asarray(phi, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    yq = np.clip(y, _ky[0], _ky[-1])
    rx, rz, cz = _rx(yq), _rz(yq), _cz(yq)
    x = rx * _spow(np.sin(phi))
    z = cz + rz * _spow(np.cos(phi))
    front_w = np.clip(-np.cos(phi), 0, 1) ** 1.5
    side_w = np.abs(np.sin(phi)) ** 2

    def G(dx, sx, dy, sy):
        return np.exp(-(dx / sx) ** 2 - (dy / sy) ** 2)

    zb = np.zeros_like(x)
    zb -= 0.170 * G(x, 0.050, y - 0.19, 0.085) * front_w          # nose bridge
    zb -= 0.200 * G(x, 0.088, y - 0.285, 0.060) * front_w         # nose tip
    zb += 0.035 * G(x, 0.090, y + 0.04, 0.050) * front_w          # radix dip (brow->bridge)
    zb += 0.045 * G(x, 0.090, y - 0.41, 0.050) * front_w          # under-nose tuck
    zb -= 0.035 * G(x, 0.340, y + 0.16, 0.070) * front_w          # brow ridge
    for sx in (-0.27, 0.27):
        zb += 0.085 * G(x - sx, 0.180, y, 0.110) * front_w        # eye sockets
    zb -= 0.022 * G(x, 0.190, y - 0.545, 0.055) * front_w         # lips
    zb += 0.014 * G(x, 0.170, y - 0.578, 0.016) * front_w         # mouth crease
    zb -= 0.035 * G(x, 0.160, y - 0.780, 0.090) * front_w         # chin
    xb = np.sign(x) * 0.020 * G(np.abs(x) - 0.46, 0.150, y - 0.18, 0.140) * side_w  # cheekbones
    return np.stack([x + xb, y, z + zb], axis=-1)


def hairline_y(phi):
    """Hairline height by angle: -0.60 at front centre, -0.315 at the sides
    (temple hair ends above the brow line), +0.45 at the nape. The cos(2phi)
    term breaks the dead-straight v1 hairline."""
    return -0.195 + 0.525 * np.cos(phi) + 0.120 * np.cos(2 * phi)


def _pt(phi, y):
    return surface_points(np.array([phi]), np.array([y]))[0]


def _pt_at_x(y, xt):
    s = np.clip(xt / float(_rx(np.clip(y, _ky[0], _ky[-1]))), -1, 1)
    return _pt(np.pi - np.arcsin(s), y)


def align_points():
    """(generator point, MediaPipe landmark index) pairs for the Umeyama fit."""
    return [
        (_pt_at_x(0.0,  0.35), 263), (_pt_at_x(0.0, -0.35), 33),    # outer corners
        (_pt_at_x(0.0,  0.13), 362), (_pt_at_x(0.0, -0.13), 133),   # inner corners
        (_pt(np.pi, 0.30), 1),                                      # nose tip
        (_pt(np.pi, 0.80), 152),                                    # chin
        (_pt(np.pi, -0.55), 10),                                    # forehead top
        (_pt(np.pi / 2, 0.16), 454), (_pt(3 * np.pi / 2, 0.16), 234),  # cheeks
    ]


def build_mesh(rings_n=180, segs=190):
    """Ring grid + pole/cap fans in generator frame. Returns verts, faces,
    uvs, hairiness (per-vertex 0..1) — before alignment transform."""
    ys = np.linspace(-0.845, Y_BOT - 0.02, rings_n)
    phis = np.linspace(0, 2 * np.pi, segs + 1)
    PHI, Y = np.meshgrid(phis, ys)
    P = surface_points(PHI, Y)
    sd = (hairline_y(PHI) - Y) / 0.06
    hair_o = 1.0 / (1.0 + np.exp(-2.0 * sd))
    czr = _cz(np.clip(Y, _ky[0], _ky[-1]))
    radial = np.stack([P[..., 0], np.zeros_like(P[..., 0]), P[..., 2] - czr], axis=-1)
    rl = np.linalg.norm(radial, axis=-1, keepdims=True)
    radial = radial / np.maximum(rl, 1e-9)
    P = P + radial * (hair_o * 0.012)[..., None]

    pole = np.array([[0.0, Y_TOP, 0.10]])
    capc = np.array([[0.0, Y_BOT, 0.08]])
    verts = np.vstack([pole, P.reshape(-1, 3), capc])
    ncols = segs + 1
    def idx(i, j):
        return 1 + i * ncols + j
    faces = []
    for j in range(segs):                      # top fan
        faces.append((0, idx(0, j + 1), idx(0, j)))
    for i in range(rings_n - 1):               # quads
        for j in range(segs):
            a, b = idx(i, j), idx(i, j + 1)
            c, d = idx(i + 1, j), idx(i + 1, j + 1)
            faces.append((a, b, c)); faces.append((b, d, c))
    cap_i = len(verts) - 1
    for j in range(segs):                      # bottom fan
        faces.append((cap_i, idx(rings_n - 1, j), idx(rings_n - 1, j + 1)))
    # lid-opening cut (generator frame; eye width ~0.22 fw by the five-eye rule)
    E = 0.22
    openings = [(0.27, 0.03 * E, 0.40 * E, 0.11 * E), (-0.27, 0.03 * E, 0.40 * E, 0.11 * E)]
    kept = []
    for f in faces:
        c = verts[list(f)].mean(axis=0)
        # front hemisphere only (z below the centre depth at this height):
        # a pure (x, y) test also punched holes in the back of the head at
        # eye height (v1 bug, visible in the Cycles back render)
        zc = float(_cz(np.clip(c[1], _ky[0], _ky[-1])))
        if c[1] < 0.35 and c[2] < zc - 0.05:
            drop = False
            for (ox, oy, OA, OB) in openings:
                if ((c[0] - ox) / OA) ** 2 + ((c[1] - oy) / OB) ** 2 < 0.84 * 0.84:
                    drop = True; break
            if drop:
                continue
        kept.append(f)
    uvs = np.zeros((len(verts), 2))
    uvs[0] = (0.5, 1.0); uvs[-1] = (0.5, 0.0)
    grid_uv = np.stack([PHI / (2 * np.pi), 1.0 - (Y - Y_TOP) / (Y_BOT - Y_TOP)], axis=-1)
    uvs[1:-1] = grid_uv.reshape(-1, 2)
    hair_v = np.concatenate([[1.0], hair_o.reshape(-1), [0.0]])
    return verts, kept, uvs, hair_v, ncols


def face_normals(verts, faces):
    tris = verts[np.array(faces)]
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    return n / np.maximum(ln, 1e-12)


def vertex_normals(verts, faces, segs=None):
    fn = face_normals(verts, faces)
    area_w = np.linalg.norm(np.cross(verts[np.array(faces)[:, 1]] - verts[np.array(faces)[:, 0]],
                                     verts[np.array(faces)[:, 2]] - verts[np.array(faces)[:, 0]]), axis=1)
    vn = np.zeros_like(verts)
    for k in range(3):
        np.add.at(vn, np.array(faces)[:, k], fn * area_w[:, None])
    ln = np.linalg.norm(vn, axis=1, keepdims=True)
    vn = vn / np.maximum(ln, 1e-12)
    if segs:  # average the duplicated seam column (j=0 and j=segs of each ring)
        ncols = segs + 1
        n_rings = (len(verts) - 2) // ncols
        for i in range(n_rings):
            a, b = 1 + i * ncols, 1 + i * ncols + segs
            m = vn[a] + vn[b]; m /= max(np.linalg.norm(m), 1e-12)
            vn[a] = vn[b] = m
    return vn


def ensure_outward(verts, faces, centre):
    fn = face_normals(verts, faces)
    cents = verts[np.array(faces)].mean(axis=1)
    out = cents - centre
    if float(np.mean(np.sum(fn * out, axis=1))) < 0:
        faces = [(a, c, b) for (a, b, c) in faces]
    return faces


def affine_fit(src, dst):
    """Least-squares 2D affine (2x3) mapping src -> dst."""
    A = np.column_stack([src, np.ones(len(src))])
    sol, *_ = np.linalg.lstsq(A, dst, rcond=None)
    return sol.T  # 2x3


def _bilinear(img, xs, ys):
    h, w = img.shape[:2]
    x0 = np.floor(xs).astype(np.int64); y0 = np.floor(ys).astype(np.int64)
    x1, y1 = x0 + 1, y0 + 1
    valid = (x0 >= 0) & (x1 < w) & (y0 >= 0) & (y1 < h)
    xc0 = np.clip(x0, 0, w - 1); xc1 = np.clip(x1, 0, w - 1)
    yc0 = np.clip(y0, 0, h - 1); yc1 = np.clip(y1, 0, h - 1)
    fx = np.clip(xs - x0, 0, 1)[..., None]; fy = np.clip(ys - y0, 0, 1)[..., None]
    c00 = img[yc0, xc0]; c10 = img[yc0, xc1]; c01 = img[yc1, xc0]; c11 = img[yc1, xc1]
    col = (c00 * (1 - fx) * (1 - fy) + c10 * fx * (1 - fy)
           + c01 * (1 - fx) * fy + c11 * fx * fy)
    return col, valid


def paint_texture(views, ref, s, Rmat, t, TW=1024, TH=512):
    us = (np.arange(TW) + 0.5) / TW
    vs = (np.arange(TH) + 0.5) / TH
    PHI = np.broadcast_to(2 * np.pi * us[None, :], (TH, TW)).copy()
    Yv = np.broadcast_to((Y_TOP + vs[:, None] * (Y_BOT - Y_TOP)), (TH, TW)).copy()  # row0=crown (v=1)
    Pgen = surface_points(PHI, Yv)
    d = 1e-3
    dphi = surface_points(PHI + d, Yv) - surface_points(PHI - d, Yv)
    dyv = surface_points(PHI, Yv + d) - surface_points(PHI, Yv - d)
    n = np.cross(dyv, dphi)
    rad = np.stack([Pgen[..., 0], np.zeros_like(Pgen[..., 0]), Pgen[..., 2] - _cz(np.clip(Yv, _ky[0], _ky[-1]))], axis=-1)
    flip = np.sum(n * rad, axis=-1) < 0
    n[flip] *= -1
    nn = np.linalg.norm(n, axis=-1, keepdims=True)
    n = n / np.maximum(nn, 1e-12)
    P = R._sim_apply(Pgen.reshape(-1, 3), s, Rmat, t).reshape(Pgen.shape)
    n_ref = (n.reshape(-1, 3) @ Rmat.T).reshape(n.shape)

    acc = np.zeros(P.shape[:2] + (3,))
    wsum = np.zeros(P.shape[:2])
    ref_xy = ref["pts"][:, :2]
    for view in views:
        M = affine_fit(view["pts"][:, :2], ref_xy)     # view px -> ref px
        Minv = np.linalg.inv(M[:, :2])
        dxy = P[..., :2] - M[:, 2]
        pxy = dxy @ Minv.T
        yawR = float(np.clip(view["yaw_ratio"] * 1.75, -1.75, 1.75))
        pDev = float(np.clip((view["pitch_ratio"] - 0.25) * 1.2, -0.65, 0.65))
        to_cam = np.array([np.sin(yawR), -pDev, -np.cos(yawR)])
        to_cam /= np.linalg.norm(to_cam)
        facing = np.clip(np.sum(n_ref * to_cam, axis=-1), 0, 1)
        img = np.asarray(view["img"].convert("RGB")).astype(np.float64)
        col, valid = _bilinear(img, pxy[..., 0], pxy[..., 1])
        w = (facing ** 2) * valid
        # distrust sage-green samples (scrubs/shirt bleeding onto jaw-side
        # texels via affine projection past the silhouette): skin and hair
        # in these photos always have R > G
        sage = col[..., 1] > col[..., 0] * 1.03
        w = w * np.where(sage, 0.12, 1.0)
        acc += col * w[..., None]
        wsum += w
    covered = wsum > 1e-6
    out = np.zeros_like(acc)
    out[covered] = acc[covered] / wsum[covered][:, None]
    # nearest-covered fill for the rest (back of head etc.)
    from scipy.ndimage import distance_transform_edt
    _, inds = distance_transform_edt(~covered, return_indices=True)
    filled = out[tuple(inds)]
    out = np.where(covered[..., None], out, filled)
    # average colours: hair region (covered texels only), skin region
    hair_mask = Yv < hairline_y(PHI)
    hair_cov = hair_mask & covered
    skin_cov = (~hair_mask) & covered & (n_ref[..., 2] < -0.70) & (Yv < 0.75)
    hair_rgb = out[hair_cov].mean(axis=0) if hair_cov.sum() > 100 else np.array([92., 70., 52.])
    skin_rgb = out[skin_cov].mean(axis=0) if skin_cov.sum() > 100 else np.array([214., 168., 140.])
    # under-chin/neck texels often sample shirt/scrubs from the photos:
    # pull the neck band toward the measured skin tone
    # below-jaw band toward skin tone (kills shirt/scrubs samples), but
    # protect the front chin/goatee where the photo texture is wanted
    frontness = np.clip((-np.cos(PHI) - 0.55) / 0.45, 0, 1)
    chin_guard = frontness * np.clip((1.02 - Yv) / 0.18, 0, 1)
    neck_w = np.clip((Yv - 0.48) / 0.18, 0, 1) * (1.0 - 0.9 * chin_guard)
    out = out * (1.0 - neck_w[..., None]) + skin_rgb[None, None, :] * neck_w[..., None]
    # texels just below the hairline often sample photo hair/caps: clean band
    hl = hairline_y(PHI)
    _t = np.clip((Yv - hl - 0.10) / 0.10, 0, 1)
    band_w = (1.0 - _t * _t * (3 - 2 * _t)) * (Yv >= hl)
    out = out * (1.0 - band_w[..., None]) + skin_rgb[None, None, :] * band_w[..., None]
    # uncovered skin texels (nearest-filled) can carry shirt colours
    # (back of neck): pull them toward the measured skin tone
    fill_w = ((~covered) & (~hair_mask) & (Yv > 0.30)).astype(np.float64) * 0.75
    out = out * (1.0 - fill_w[..., None]) + skin_rgb[None, None, :] * fill_w[..., None]
    img = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
    return img, hair_rgb, skin_rgb, float(covered.mean())


def make_hair_texture(hair_rgb, path, S=512):
    rng = np.random.default_rng(41)
    col_streak = rng.random(S)
    # smooth the streak profile (two passes: soft strand clumps, not stripes)
    k = np.array([0.25, 0.5, 0.25])
    for _ in range(2):
        col_streak = np.convolve(np.pad(col_streak, 1, mode="wrap"), k, mode="valid")
    # low-frequency 2D mottle so the streaks break up along their length
    low = np.asarray(Image.fromarray((rng.random((S // 8, S // 8)) * 255).astype(np.uint8))
                     .resize((S, S), Image.BILINEAR), dtype=np.float64) / 255.0
    t = np.clip(col_streak[np.arange(S)[None, :]] * 0.30 + low * 0.45
                + rng.random((S, S)) * 0.35 - 0.10, 0, 1)
    dk = np.maximum(hair_rgb * 0.50, 16)
    lt = np.minimum(hair_rgb * 1.55, 240)
    arr = dk[None, None, :] + (lt - dk)[None, None, :] * t[..., None]
    arr = np.clip(arr * (0.92 + 0.16 * rng.random((S, S, 1))), 0, 255)
    Image.fromarray(arr.astype(np.uint8)).save(path)


def eyeball_specs_from_ref(ref_pts):
    specs = []
    for eye in R.EYE_DEFS:
        CI, CO, IC = ref_pts[eye["inner"]], ref_pts[eye["outer"]], ref_pts[eye["iris"]]
        E = float(np.linalg.norm((CO - CI)[:2])) or 1e-6
        # generator-only: a fuller globe (0.50E) overlaps the lid opening rim
        # on all sides; the canonical pipeline keeps its own 0.35E carve specs
        Rr = 0.50 * E
        lid_z = float(np.mean([ref_pts[li][2] for li in eye["lids"]]))
        center = np.array([IC[0], IC[1], lid_z - 0.03 * E + Rr])
        iris_r = float(np.mean([np.linalg.norm((ref_pts[ri] - IC)[:2]) for ri in eye["iris_ring"]]))
        iris_frac = float(np.clip(iris_r / (2 * Rr), 0.16, 0.30))
        front = np.array([0.0, 0.0, -1.0])
        ex3 = CO - CI; ex3 = ex3 / (np.linalg.norm(ex3) or 1.0)
        ey3 = np.cross(front, ex3); ey3 = ey3 / (np.linalg.norm(ey3) or 1.0)
        ex3 = np.cross(ey3, front)
        specs.append({"center": center, "R": Rr, "ex": ex3, "ey": ey3,
                      "front": front, "iris_frac": iris_frac})
    return specs


def generate(image_paths, out_dir, rings_n=180, segs=190):
    os.makedirs(out_dir, exist_ok=True)
    views = R.detect_views(image_paths)
    if not views:
        raise SystemExit("no faces detected in any photo")
    fronts = [v for v in views if v["slot"] == "front"]
    ref = min(fronts or views, key=lambda v: abs(v["yaw_ratio"]))
    print(f"reference view: {os.path.basename(ref['path'])}")

    pairs = align_points()
    gen_pts = np.array([p for p, _ in pairs])
    ref_pts = np.array([ref["pts"][i] for _, i in pairs])
    s, Rmat, t = R._umeyama(gen_pts, ref_pts)
    resid = np.linalg.norm(R._sim_apply(gen_pts, s, Rmat, t) - ref_pts, axis=1)
    ref_fw = float(np.percentile(ref["pts"][:, 0], 98) - np.percentile(ref["pts"][:, 0], 2))
    print(f"alignment: scale {s:.1f} px/fw, median residual {np.median(resid):.1f}px "
          f"({np.median(resid) / ref_fw:.3f} fw)")

    verts_g, faces, uvs, hair_v, ncols = build_mesh(rings_n, segs)
    verts = R._sim_apply(verts_g, s, Rmat, t)
    centre = R._sim_apply(np.array([[0.0, 0.2, 0.1]]), s, Rmat, t)[0]
    faces = ensure_outward(verts, faces, centre)
    face_hair = np.array([hair_v[list(f)].mean() > 0.5 for f in faces])
    skin_faces = [f for f, h in zip(faces, face_hair) if not h]
    hair_faces = [f for f, h in zip(faces, face_hair) if h]
    normals = vertex_normals(verts, faces, segs=segs)

    tex_img, hair_rgb, skin_rgb, cov = paint_texture(views, ref, s, Rmat, t)
    tex_img.save(os.path.join(out_dir, "texture.jpg"), quality=88)
    make_hair_texture(hair_rgb, os.path.join(out_dir, "hair_texture.png"))
    print(f"texture coverage {cov:.1%}; hair rgb {hair_rgb.round(0)}, skin rgb {skin_rgb.round(0)}")

    # ears (generator frame -> aligned)
    ear_parts = []
    for sgn in (-1, 1):
        ev, ef = R.ellipsoid(sgn * 0.545, 0.05, 0.11, 0.050, 0.195, 0.100, seg=20, rings=14)
        ev = np.array(ev, dtype=float)
        cen_e = ev.mean(axis=0)
        # sculpted rim + bowl on the outer face (a plain ellipsoid read as a
        # flat sticker in profile)
        rel0 = ev - cen_e
        r_yz = np.sqrt((rel0[:, 1] / 0.195) ** 2 + (rel0[:, 2] / 0.100) ** 2)
        nx = rel0[:, 0] / 0.050
        rim = 0.014 * np.exp(-((r_yz - 0.72) / 0.16) ** 2) - 0.011 * np.exp(-((r_yz / 0.38) ** 2))
        ev = ev + np.stack([sgn * rim * np.clip(0.5 + 0.5 * nx * sgn, 0, 1),
                            np.zeros(len(ev)), np.zeros(len(ev))], axis=1)
        ca, sa = np.cos(-0.10), np.sin(-0.10)   # ear top tips slightly back
        rel = ev - cen_e
        ry = rel[:, 1] * ca - rel[:, 2] * sa
        rz = rel[:, 1] * sa + rel[:, 2] * ca
        ev = cen_e + np.stack([rel[:, 0], ry, rz], axis=1)
        ev = R._sim_apply(ev, s, Rmat, t)
        ef = ensure_outward(ev, ef, ev.mean(axis=0))
        ear_parts.append((ev, ef))

    # eyeballs (already in the fused/ref frame)
    specs = eyeball_specs_from_ref(ref["pts"])
    avg_frac = float(np.mean([sp["iris_frac"] for sp in specs]))
    eye_path = os.path.join(out_dir, "eyeball_texture.png")
    R.make_eyeball_texture(avg_frac, eye_path)
    eye_parts = []
    for sp in specs:
        ev, ef, eu = R.eyeball_sphere(sp)
        eye_parts.append((np.array(ev, dtype=float), ef, np.array(eu, dtype=float)))
    # dark socket backdrops centred on the lid openings (mapped), just
    # behind the globes: residual rim gaps read as shadow, not see-through
    socket_parts = []
    for sgn, sp in zip((-1, 1), specs):
        oc_gen = _pt_at_x(0.03 * 0.22, sgn * 0.27)
        oc = R._sim_apply(np.array([oc_gen]), s, Rmat, t)[0]
        sp2 = dict(sp)
        # deep enough that the backdrop never pokes through the dented
        # socket skin (v1 at +0.15R showed as dark crescents on the cheek)
        sp2["center"] = np.array([oc[0], oc[1], sp["center"][2] + 0.60 * sp["R"]])
        sp2["R"] = sp["R"] * 1.05
        sp2["iris_frac"] = 0.0
        ev, ef, eu = R.eyeball_sphere(sp2)
        socket_parts.append((np.array(ev, dtype=float), ef, np.array(eu, dtype=float)))

    # ---- write OBJ/MTL -------------------------------------------------------
    kd_skin = " ".join(f"{min(c * 1.12, 255) / 255:.3f}" for c in skin_rgb)
    with open(os.path.join(out_dir, "face.mtl"), "w") as f:
        f.write("newmtl face\nKa 1 1 1\nKd 1 1 1\nKs 0.05 0.05 0.05\nNs 24\nmap_Kd texture.jpg\n")
        f.write("newmtl hair\nKa 1 1 1\nKd 1 1 1\nKs 0.02 0.02 0.02\nNs 8\nmap_Kd hair_texture.png\n")
        f.write(f"newmtl skin\nKa 0.4 0.4 0.4\nKd {kd_skin}\nKs 0.05 0.05 0.05\nNs 24\n")
        f.write("newmtl eyeball\nKa 1 1 1\nKd 1 1 1\nKs 0.1 0.1 0.1\nNs 32\nmap_Kd eyeball_texture.png\n")
        f.write("newmtl socket\nKa 0.02 0.015 0.012\nKd 0.05 0.035 0.03\nKs 0.0 0.0 0.0\nNs 8\n")

    V, VT, VN = [], [], []   # (verts, uvs-or-None, normals)
    V.append(verts); VT.append(uvs); VN.append(normals)
    for ev, ef in ear_parts:
        V.append(ev); VT.append(np.full((len(ev), 2), 0.5))
        VN.append(vertex_normals(ev, ef))
    for ev, ef, eu in eye_parts:
        evn = (ev - ev.mean(axis=0))
        ln = np.linalg.norm(evn, axis=1, keepdims=True)
        V.append(ev); VT.append(eu); VN.append(evn / np.maximum(ln, 1e-9))
    for ev, ef, eu in socket_parts:
        evn = (ev - ev.mean(axis=0))
        ln = np.linalg.norm(evn, axis=1, keepdims=True)
        V.append(ev); VT.append(eu); VN.append(evn / np.maximum(ln, 1e-9))

    # pipeline OBJ space is (x, -y, -z) (y up, z toward viewer): flip the
    # ref-pixel-space verts/normals (proper 180deg rotation about x)
    def _flip(a):
        a = a.copy(); a[:, 1] *= -1; a[:, 2] *= -1; return a
    V = [_flip(a) for a in V]; VN = [_flip(a) for a in VN]

    with open(os.path.join(out_dir, "face.obj"), "w") as f:
        f.write("mtllib face.mtl\n")
        off = 1
        for arr in V:
            for v in arr:
                f.write(f"v {v[0]:.5f} {v[1]:.5f} {v[2]:.5f}\n")
            off += len(arr)
        off = 1
        for arr in VT:
            for u, v in arr:
                f.write(f"vt {u:.5f} {v:.5f}\n")
            off += len(arr)
        off = 1
        for arr in VN:
            for n in arr:
                f.write(f"vn {n[0]:.5f} {n[1]:.5f} {n[2]:.5f}\n")
            off += len(arr)

        def emit(group, mat, flist, voff, tov, noff):
            f.write(f"g {group}\nusemtl {mat}\n")
            for (a, b, c) in flist:
                f.write(f"f {a+voff}/{a+tov}/{a+noff} {b+voff}/{b+tov}/{b+noff} {c+voff}/{c+tov}/{c+noff}\n")

        emit("face", "face", skin_faces, 1, 1, 1)
        emit("hair", "hair", hair_faces, 1, 1, 1)
        base = len(verts)
        for (ev, ef), (_, _, _) in zip(ear_parts, [(0, 0, 0)] * len(ear_parts)):
            emit("ears", "skin", ef, base + 1, base + 1, base + 1)
            base += len(ev)
        for (ev, ef, eu) in eye_parts:
            emit("eyeballs", "eyeball", ef, base + 1, base + 1, base + 1)
            base += len(ev)
        for (ev, ef, eu) in socket_parts:
            emit("socket", "socket", ef, base + 1, base + 1, base + 1)
            base += len(ev)

    report = {
        "generator": "parametric ring sections + sculpt bumps (v1)",
        "alignment": {"scale_px_per_fw": float(s), "median_residual_fw": float(np.median(resid) / ref_fw)},
        "reference": os.path.basename(ref["path"]),
        "texture_coverage": cov,
        "hair_rgb": [float(c) for c in hair_rgb], "skin_rgb": [float(c) for c in skin_rgb],
        "verts": int(len(verts)), "face_tris": len(skin_faces), "hair_tris": len(hair_faces),
        "eye_specs": [(round(sp["R"], 1), round(sp["iris_frac"], 2)) for sp in specs],
    }
    with open(os.path.join(out_dir, "report.json"), "w") as f:
        json.dump(report, f, indent=1)
    print(f"wrote {out_dir}: {report['verts']} verts, {report['face_tris']} face tris, "
          f"{report['hair_tris']} hair tris, eye specs {report['eye_specs']}")
    return report


def main():
    ap = argparse.ArgumentParser(description="Parametric head generator (own 3D data, photo-textured)")
    ap.add_argument("images", nargs="*", help="Photos at different angles; defaults to assets/reference/*.jpg")
    ap.add_argument("--out", default=None, help="Output folder (default: <repo>/assets/generated)")
    ap.add_argument("--rings", type=int, default=180)
    ap.add_argument("--segs", type=int, default=190)
    args = ap.parse_args()
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    images = args.images or sorted(
        os.path.join(repo, "assets", "reference", f)
        for f in os.listdir(os.path.join(repo, "assets", "reference")) if f.endswith(".jpg"))
    out = args.out or os.path.join(repo, "assets", "generated")
    generate(images, out, rings_n=args.rings, segs=args.segs)


if __name__ == "__main__":
    main()
