#!/usr/bin/env python3
"""Reconstruct a textured 3D face mesh from photos taken at several angles.

This is the offline, photographic counterpart of the browser camera capture:
MediaPipe Face Mesh estimates 478 3D landmarks per photo, the views are
aligned to the most frontal photo (Umeyama similarity + outlier trimming),
fused into one landmark set (visibility-weighted, so side views shape the
sides of the face), triangulated, and textured by blending the source
photos into an atlas (each vertex takes its texture from the view that was
most front-facing for that surface point). A hair shell, ears and neck are
fitted to complete the head.

Angles needed
-------------
* Minimum: 3 views — front + ~45 degrees each way.
* Recommended: 5 views — front, both 3/4 views, both profiles.
* Ideal: + moderate face-up and face-down tilts (~25-30 degrees, still
  facing the camera) for the crown/forehead slope and under-chin — 7 total.
* Optional: --scan scan.obj|cloud.ply — an iPhone LiDAR/TrueDepth/
  photogrammetry head scan, aligned and fused as measured depth.
The back of the head is never captured this way (same as a Face ID scan);
it is inferred with the hair shell.

Usage
-----
    pip install "mediapipe==0.10.21" opencv-python-headless==4.10.0.84 pillow numpy scipy
    python3 tools/reconstruct_from_photos.py front.jpg left45.jpg right45.jpg ... \
        --out assets/reconstructed

With no images it defaults to the portraits in assets/reference/.

Outputs (in --out): face.obj (landmark mesh densified 16x: 2 subdivision
levels, Loop-smoothed, ~14.7k face triangles) / face.mtl / texture.jpg (face atlas),
hair_texture.png, topology.json (landmark triangles, reused by the web
live-capture mode), report.json (per-view yaw + which angle slots are
still missing).
"""
import argparse
import glob
import json
import os
import sys

import numpy as np
from PIL import Image, ImageOps

NUM_LANDMARKS = 478


# ------------------------------------------------------------------ utils

def load_rgb(path):
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    return img


def yaw_ratio(lm):
    """Nose offset from the eye midpoint, normalised by eye distance.

    ~0 front, growing positive/negative as the head turns either way.
    """
    def pt(i):
        return np.array([lm[i].x, lm[i].y])
    eye_l = (pt(33) + pt(133)) / 2
    eye_r = (pt(362) + pt(263)) / 2
    mid = (eye_l + eye_r) / 2
    dist = np.linalg.norm(eye_r - eye_l) + 1e-9
    return float((pt(1)[0] - mid[0]) / dist)


def pitch_ratio(pts):
    """Y-component of the face-plane normal (eye axis x forehead->chin axis),
    pts in pixel units (x right, y down, z away from camera).

    Frontal faces sit near +0.25 (anatomical forehead slope); tilting the
    face down pushes it toward +0.7 at ~25-30 degrees, face-up drops it
    through 0 toward -0.2. Measured on real portrait landmarks.
    """
    h = pts[263] - pts[33]
    v = pts[152] - pts[10]
    n = np.cross(h, v)
    ln = np.linalg.norm(n)
    if ln < 1e-12:
        return 0.25
    n = n / ln
    if n[2] > 0:  # want the normal pointing toward the camera (-z)
        n = -n
    return float(n[1])


def angle_slot(ratio, pitch=None):
    # tilt slots only near front yaw
    if pitch is not None and abs(ratio) < 0.22:
        if pitch < 0.02:
            return "faceUp"
        if pitch > 0.50:
            return "faceDown"
    a = abs(ratio)
    if a < 0.18:
        return "front"
    if a < 0.48:
        return "right45" if ratio > 0 else "left45"
    return "rightProfile" if ratio > 0 else "leftProfile"


def affine_align(src_xy, dst_xy):
    """Least-squares 2D affine (can un-compress a turned head's X axis)."""
    A = np.hstack([src_xy, np.ones((len(src_xy), 1))])
    sol, *_ = np.linalg.lstsq(A, dst_xy, rcond=None)
    return sol[:2].T, sol[2]


def umeyama(src, dst):
    """Similarity transform mapping src -> dst. Returns (scale, R, t)."""
    ms = src.mean(axis=0)
    md = dst.mean(axis=0)
    X = src - ms
    Y = dst - md
    cov = (Y.T @ X) / len(src)
    U, D, Vt = np.linalg.svd(cov)
    S = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt.T) < 0:
        S[-1, -1] = -1
    R = U @ S @ Vt
    var_src = np.mean(np.sum(X ** 2, axis=1))
    scale = float(np.trace(np.diag(D) @ S) / max(var_src, 1e-12))
    t = md - scale * (R @ ms)
    return scale, R, t


def apply_transform(pts, scale, R, t):
    return (scale * (R @ pts.T).T) + t


def circumcircle_contains(a, b, c, p):
    ax, ay = a; bx, by = b; cx, cy = c
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - bx))
    if abs(d) < 1e-12:
        return False
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay)
          + (cx * cx + cy * cy) * (ay - bx)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx)
          + (cx * cx + cy * cy) * (bx - ax)) / d
    r2 = (ax - ux) ** 2 + (ay - uy) ** 2
    return (p[0] - ux) ** 2 + (p[1] - uy) ** 2 < r2 - 1e-12


def delaunay(points):
    """Delaunay triangulation via SciPy (robust on dense landmark grids)."""
    from scipy.spatial import Delaunay
    tri = Delaunay(np.asarray(points, dtype=np.float64))
    return [tuple(int(i) for i in simplex) for simplex in tri.simplices]


def _delaunay_bw(points):
    """Bowyer-Watson fallback (unused when SciPy is available)."""
    pts = [tuple(p) for p in points]
    n = len(pts)
    minx = min(p[0] for p in pts); maxx = max(p[0] for p in pts)
    miny = min(p[1] for p in pts); maxy = max(p[1] for p in pts)
    d = max(maxx - minx, maxy - miny) * 10 + 1
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    pts += [(cx - d, cy - d), (cx + d, cy - d), (cx, cy + d)]
    tris = [(n, n + 1, n + 2)]
    for i in range(n):
        p = pts[i]
        bad = [t for t in tris if circumcircle_contains(pts[t[0]], pts[t[1]], pts[t[2]], p)]
        boundary = []
        for t in bad:
            for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                rev = (e[1], e[0])
                if rev in boundary:
                    boundary.remove(rev)
                elif e not in boundary:
                    boundary.append(e)
        tris = [t for t in tris if t not in bad]
        for e in boundary:
            tris.append((e[0], e[1], i))
    return [t for t in tris if all(idx < n for idx in t)]


def compute_normals(vertices, faces):
    normals = np.zeros_like(vertices)
    for a, b, c in faces:
        n = np.cross(vertices[b] - vertices[a], vertices[c] - vertices[a])
        normals[a] += n; normals[b] += n; normals[c] += n
    lens = np.linalg.norm(normals, axis=1, keepdims=True)
    lens[lens == 0] = 1
    return normals / lens


def densify_mesh(positions, tris, levels=2):
    """Midpoint-subdivide the landmark mesh ~4**levels x, tracking sparse
    barycentric weights over the original vertices (for UVs) and the parent
    triangle of every sub-face. New vertices on interior edges / inside
    triangles are smoothed toward their neighbour mean (Loop-style at
    level 1); the original landmark positions never move.
    Returns (positions Nx3, weights [dict], faces [(a, b, c, parent)])."""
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


EYE_DEFS = [
    {"inner": 133, "outer": 33, "iris": 468, "iris_ring": [469, 470, 471, 472],
     "lids": [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7]},
    {"inner": 362, "outer": 263, "iris": 473, "iris_ring": [474, 475, 476, 477],
     "lids": [362, 398, 384, 385, 386, 387, 388, 466, 263, 249, 390, 373, 374, 380, 381, 382]},
]


def carve_eye_sockets(fused):
    """Carve a socket hollow into the periocular surface (fused coords:
    x right, y down, z away) and return eyeball specs. Vertices inside
    the lid opening are pushed behind the eyeball sphere; lid skin
    outside it is clamped just in front of the globe."""
    specs = []
    for eye in EYE_DEFS:
        CI, CO, IC = fused[eye["inner"]], fused[eye["outer"]], fused[eye["iris"]]
        E = float(np.linalg.norm((CO - CI)[:2])) or 1e-6
        ex2 = (CO[:2] - CI[:2]) / E
        ey2 = np.array([-ex2[1], ex2[0]])
        O = (CI[:2] + CO[:2]) / 2.0
        R = 0.35 * E
        lid_z = float(np.mean([fused[li][2] for li in eye["lids"]]))
        center = np.array([IC[0], IC[1], lid_z - 0.03 * E + R])  # pole ~flush with lid plane (was 0.10E proud: bulging marble)
        iris_r = float(np.mean([np.linalg.norm((fused[ri] - IC)[:2]) for ri in eye["iris_ring"]]))
        iris_frac = float(np.clip(iris_r / (2 * R), 0.16, 0.30))
        DMAX = 0.10 * E
        OA, OB = 0.47 * E, 0.13 * E        # lid-opening ellipse
        Oc = O + np.array([0.0, 0.06 * E])  # opening shifted toward cheek (+y down):
                                            # upper lid skin overlaps top of iris
        SA, SB = 0.70 * E, 0.42 * E        # socket-hollow ellipse
        for i in range(len(fused)):
            dx = fused[i, 0] - O[0]
            dy = fused[i, 1] - O[1]
            u = dx * ex2[0] + dy * ex2[1]
            v = dx * ey2[0] + dy * ey2[1]
            rho_s2 = (u / SA) ** 2 + (v / SB) ** 2
            if rho_s2 < 1.0:
                fused[i, 2] += DMAX * np.sin(np.pi * np.sqrt(rho_s2))
            rx = fused[i, 0] - center[0]
            ry = fused[i, 1] - center[1]
            r2 = rx * rx + ry * ry
            if r2 < (0.98 * R) ** 2:
                sz = center[2] - np.sqrt(max(R * R - r2, 0.0))
                dxo = fused[i, 0] - Oc[0]
                dyo = fused[i, 1] - Oc[1]
                uo = dxo * ex2[0] + dyo * ex2[1]
                vo = dxo * ey2[0] + dyo * ey2[1]
                rho_o2 = (uo / OA) ** 2 + (vo / OB) ** 2
                if rho_o2 < 0.92 * 0.92:
                    fused[i, 2] = max(fused[i, 2], sz + 0.08 * R)   # inside opening: behind globe
                else:
                    fused[i, 2] = min(fused[i, 2], sz - 0.02 * E)   # lid skin: in front of globe
        front = np.array([0.0, 0.0, -1.0])
        ex3 = CO - CI
        ex3 = ex3 / (np.linalg.norm(ex3) or 1.0)
        ey3 = np.cross(front, ex3)
        ey3 = ey3 / (np.linalg.norm(ey3) or 1.0)
        ex3 = np.cross(ey3, front)
        specs.append({"center": center, "R": R, "ex": ex3, "ey": ey3,
                      "front": front, "iris_frac": iris_frac})
    return specs


def cut_eye_openings(fused, tris):
    """Drop triangles whose centroid lies inside a lid-opening ellipse:
    the eyeball shows through; annulus triangles near the lash line
    survive as the lid flap overlapping the globe."""
    openings = []
    for eye in EYE_DEFS:
        CI, CO = fused[eye["inner"]][:2], fused[eye["outer"]][:2]
        E = float(np.linalg.norm(CO - CI)) or 1e-6
        ex2 = (CO - CI) / E
        openings.append((((CI + CO) / 2.0) + np.array([0.0, 0.06 * E]), ex2, np.array([-ex2[1], ex2[0]]), 0.47 * E, 0.13 * E))
    kept = []
    for t in tris:
        c = np.mean([fused[k][:2] for k in t], axis=0)
        inside = False
        for O, ex2, ey2, OA, OB in openings:
            d = c - O
            u = d @ ex2
            v = d @ ey2
            if (u / OA) ** 2 + (v / OB) ** 2 < 0.90 * 0.90:  # <0.95: coarse base tris dilate the hole
                inside = True
                break
        if not inside:
            kept.append(t)
    return kept


# ------------------------------------------------------------------ scan import
# Optional measured depth from an iPhone LiDAR / TrueDepth / photogrammetry
# head scan (.obj mesh or .ply mesh/point cloud, e.g. exported from Polycam
# or Scaniverse). The scan is aligned to the fused landmark mesh (multi-start
# trimmed ICP), then each fused vertex is corrected along its normal toward
# the scan surface — measured z replaces estimated z, while photo-derived
# xy (and therefore texture alignment) is preserved.

_PLY_TYPES = {
    "char": ("b", 1), "uchar": ("B", 1), "short": ("h", 2), "ushort": ("H", 2),
    "int": ("i", 4), "uint": ("I", 4), "float": ("f", 4), "double": ("d", 8),
    "int8": ("b", 1), "uint8": ("B", 1), "int16": ("h", 2), "uint16": ("H", 2),
    "int32": ("i", 4), "uint32": ("I", 4), "float32": ("f", 4), "float64": ("d", 8),
}


def _load_ply_points(path):
    import struct
    with open(path, "rb") as f:
        raw = f.read()
    mark = raw.index(b"end_header")
    header = raw[:mark].decode("ascii", "ignore")
    start = mark + len(b"end_header")
    if raw[start:start + 2] == b"\r\n":
        start += 2
    elif raw[start:start + 1] in (b"\n", b"\r"):
        start += 1
    fmt = "ascii"
    elements = []  # (name, count, [(kind, type1, type2, propname)])
    cur = None
    for line in header.splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "format":
            fmt = t[1]
        elif t[0] == "element":
            cur = (t[1], int(t[2]), [])
            elements.append(cur)
        elif t[0] == "property" and cur is not None:
            if t[1] == "list":
                cur[2].append(("list", t[2], t[3], t[4]))
            else:
                cur[2].append(("scalar", t[1], None, t[2]))
    pts = []
    if fmt == "ascii":
        lines = raw[start:].decode("ascii", "ignore").splitlines()
        li = 0
        for name, count, props in elements:
            if name == "vertex":
                xi = [p[3] for p in props].index("x")
                yi = [p[3] for p in props].index("y")
                zi = [p[3] for p in props].index("z")
                for _ in range(count):
                    tok = lines[li].split()
                    li += 1
                    pts.append([float(tok[xi]), float(tok[yi]), float(tok[zi])])
            else:
                li += count
    else:
        en = "<" if fmt.startswith("binary_little") else ">"
        off = start
        for name, count, props in elements:
            for _ in range(count):
                rec = {}
                for kind, t1, t2, pname in props:
                    if kind == "list":
                        (cfmt, csz) = _PLY_TYPES[t1]
                        (cnt,) = struct.unpack_from(en + cfmt, raw, off)
                        off += csz + cnt * _PLY_TYPES[t2][1]
                    else:
                        (cfmt, csz) = _PLY_TYPES[t1]
                        (val,) = struct.unpack_from(en + cfmt, raw, off)
                        off += csz
                        rec[pname] = val
                if name == "vertex":
                    pts.append([rec["x"], rec["y"], rec["z"]])
    return np.array(pts, dtype=np.float64)


def load_scan_points(path):
    """Geometry samples (Nx3) from a head scan file (.obj mesh vertices or
    .ply mesh/point-cloud vertices), in the file's own frame/units."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".obj":
        verts = []
        with open(path) as f:
            for line in f:
                if line.startswith("v "):
                    p = line.split()
                    if len(p) >= 4:
                        verts.append([float(p[1]), float(p[2]), float(p[3])])
        pts = np.array(verts, dtype=np.float64)
    elif ext == ".ply":
        pts = _load_ply_points(path)
    else:
        raise ValueError(
            f"Unsupported scan format '{ext}' — export the scan as OBJ mesh or PLY "
            f"(mesh or point cloud) from your scanning app (USDZ needs conversion first).")
    pts = pts[np.isfinite(pts).all(axis=1)] if len(pts) else pts
    if len(pts) < 200:
        raise ValueError(f"Scan {path} yielded only {len(pts)} points — expected a head scan mesh/point cloud.")
    return pts


def _umeyama(src, dst):
    """Similarity transform (scale, R, t) mapping src onto dst (least squares)."""
    ms = src.mean(axis=0)
    md = dst.mean(axis=0)
    Xs = src - ms
    Xd = dst - md
    C = (Xd.T @ Xs) / len(src)
    U, _S, Vt = np.linalg.svd(C)
    d = float(np.sign(np.linalg.det(U @ Vt))) or 1.0
    R = U @ np.diag([1.0, 1.0, d]) @ Vt
    denom = float(np.sum(Xs ** 2))
    s = float(np.sum((Xs @ R.T) * Xd) / denom) if denom > 0 else 1.0
    t = md - s * (R @ ms)
    return s, R, t


def _sim_apply(pts, s, R, t):
    return s * (pts @ R.T) + t


def _icp_refine(scan_work, fused, s, R, t, iters, trim_end=90.0):
    from scipy.spatial import cKDTree
    aligned = _sim_apply(scan_work, s, R, t)
    for it in range(iters):
        tree = cKDTree(aligned)
        dists, idx = tree.query(fused, k=1)
        pct = 60.0 + (trim_end - 60.0) * (it + 1) / max(iters, 1)
        keep = dists <= np.percentile(dists, pct)
        if keep.sum() < 30:
            break
        ds, dR, dt = _umeyama(aligned[idx[keep]], fused[keep])
        t = ds * (dR @ t) + dt
        R = dR @ R
        s = ds * s
        aligned = _sim_apply(scan_work, s, R, t)
    dists, _ = cKDTree(aligned).query(fused, k=1)
    return s, R, t, float(np.median(dists))


def align_scan_to_fused(scan_pts, fused_pts):
    """Align scan points into the fused frame (x right, y down, z away,
    centred on the fused centroid) via multi-start trimmed ICP.
    Returns (aligned_points_full, info)."""
    from scipy.spatial import cKDTree
    rng = np.random.default_rng(7)
    fused = np.asarray(fused_pts, dtype=np.float64)
    cf = fused.mean(axis=0)
    fw = float(np.percentile(fused[:, 0], 98) - np.percentile(fused[:, 0], 2)) or 1.0
    work = scan_pts if len(scan_pts) <= 40000 else scan_pts[rng.choice(len(scan_pts), 40000, replace=False)]
    small = work if len(work) <= 6000 else work[rng.choice(len(work), 6000, replace=False)]
    cs = work.mean(axis=0)
    X = work - cs
    cov = X.T @ X / len(X)
    _ev, evecs = np.linalg.eigh(cov)  # ascending variance
    v = [evecs[:, 2], evecs[:, 1], evecs[:, 0]]  # descending variance
    candidates = []
    for up_i in range(3):
        for up_sgn in (1.0, -1.0):
            down = -up_sgn * v[up_i]
            others = [v[i] for i in range(3) if i != up_i]
            for swap in (False, True):
                r_base = others[1] if swap else others[0]
                for rs in (1.0, -1.0):
                    right0 = rs * r_base
                    depth0 = np.cross(right0, down)
                    for yaw_deg in range(0, 360, 45):
                        th = np.deg2rad(yaw_deg)
                        right = right0 * np.cos(th) + depth0 * np.sin(th)
                        depth = np.cross(right, down)
                        M = np.vstack([right, down, depth])
                        proj = (small - cs) @ right
                        width = float(np.percentile(proj, 98) - np.percentile(proj, 2))
                        if width <= 0:
                            continue
                        s0 = fw / width
                        t0 = cf - s0 * (M @ cs)
                        aligned_small = _sim_apply(small, s0, M, t0)
                        dists, _ = cKDTree(aligned_small).query(fused, k=1)
                        candidates.append((float(np.median(dists)), s0, M, t0))
    candidates.sort(key=lambda c: c[0])
    best = None
    for _score, s0, M, t0 in candidates[:6]:
        s, R, t, med = _icp_refine(work, fused, s0, M, t0, iters=10)
        if best is None or med < best[3]:
            best = (s, R, t, med)
    s, R, t, med = _icp_refine(work, fused, best[0], best[1], best[2], iters=30, trim_end=90.0)
    aligned = _sim_apply(np.asarray(scan_pts, dtype=np.float64), s, R, t)
    info = {"scale": float(s), "median_residual": float(med / fw),
            "init_median_residual": float(candidates[0][0] / fw)}
    return aligned, info


def correct_fused_with_scan(fused, tris, scan_pts, face_w, rounds=3):
    """Align the scan once (multi-start ICP), then iterate the normal
    correction against that fixed aligned scan: repeated alignment would
    let the similarity transform re-absorb the very depth detail we want
    to measure. Converges the fused shape onto the measured surface up
    to the one global similarity (which the fused frame defines)."""
    fused = fused.copy()
    scan_aligned, info = align_scan_to_fused(scan_pts, fused)
    stats = {}
    for _ in range(rounds):
        fused, stats = apply_scan_correction(fused, tris, scan_aligned, face_w)
    return fused, scan_aligned, info, stats


def apply_scan_correction(fused, tris, scan_aligned, face_w):
    """Move each fused vertex toward the scan surface (median offset of
    nearby scan points along the vertex normal). Front-facing vertices
    move along z only, preserving photo-derived xy exactly; steep
    side surfaces move along the normal."""
    from scipy.spatial import cKDTree
    normals = compute_normals(fused, tris)
    pts = scan_aligned
    if len(pts) > 80000:
        rng = np.random.default_rng(11)
        pts = pts[rng.choice(len(pts), 80000, replace=False)]
    tree = cKDTree(pts)
    dists, idx = tree.query(fused, k=8)
    out = fused.copy()
    offsets = []
    corrected = 0
    for i in range(len(fused)):
        n = normals[i]
        ln = float(np.linalg.norm(n))
        if ln < 1e-9:
            continue
        n = n / ln
        m = dists[i] < 0.20 * face_w
        if m.sum() < 3:
            continue
        offs = (pts[idx[i][m]] - fused[i]) @ n
        med = float(np.median(offs))
        if abs(med) < 0.12 * face_w:
            if abs(n[2]) > 0.5:
                # front-facing: move along z only (photo xy stays exact)
                dz = 0.9 * med / n[2]
                if abs(dz) < 0.12 * face_w:
                    out[i] = fused[i] + np.array([0.0, 0.0, dz])
                else:
                    out[i] = fused[i] + n * med * 0.9
            else:
                out[i] = fused[i] + n * med * 0.9
            corrected += 1
            offsets.append(abs(med))
    stats = {"corrected_vertices": int(corrected),
             "median_abs_offset": float(np.median(offsets) / face_w) if offsets else 0.0}
    return out, stats


def eyeball_sphere(spec, rings=16, segs=22, phi_max=1.85):
    """Eyeball cap around the front pole (fused coords) with planar front
    UVs so the painted iris disc lands correctly. Returns verts, faces, uvs."""
    center, R = spec["center"], spec["R"]
    ex, ey, front = spec["ex"], spec["ey"], spec["front"]
    verts, uvs = [], []
    for r in range(rings + 1):
        phi = phi_max * r / rings
        for s in range(segs + 1):
            th = 2 * np.pi * s / segs
            d = np.array([np.sin(phi) * np.cos(th), np.sin(phi) * np.sin(th), np.cos(phi)])
            verts.append(center + R * (d[0] * ex + d[1] * ey + d[2] * front))
            uvs.append((0.5 + d[0] / 2.0, 0.5 + d[1] / 2.0))
    faces = []
    W = segs + 1
    for r in range(rings):
        for s in range(segs):
            a = r * W + s
            b, c, d = a + 1, a + W, a + W + 1
            faces += [(a, c, b), (b, c, d)]
    return np.array(verts), faces, np.array(uvs)


def make_eyeball_texture(iris_frac, path):
    """Painted eyeball: sclera with faint veins, hazel iris with radial
    striations, limbal ring, pupil (no painted highlight — the
    material's specular provides it; a painted dot reads as a sticker)."""
    from PIL import Image, ImageDraw
    S = 1024
    img = Image.new("RGB", (S, S), (233, 224, 203))
    d = ImageDraw.Draw(img, "RGBA")
    cx = cy = S / 2.0
    # gentle radial shading toward the rim
    for rr in range(int(S * 0.5), int(S * 0.30), -6):
        t = (rr / S - 0.30) / 0.20
        col = (int(233 - 40 * (1 - t)), int(224 - 42 * (1 - t)), int(203 - 46 * (1 - t)), 255)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=col, width=6)
    rng = np.random.default_rng(777)
    for _ in range(30):  # sclera veins near the rim
        ang = rng.random() * 2 * np.pi
        r0 = S * (0.37 + rng.random() * 0.10)
        ln = S * (0.05 + rng.random() * 0.08)
        x1, y1 = cx + np.cos(ang) * r0, cy + np.sin(ang) * r0
        x2 = x1 + np.cos(ang + (rng.random() - 0.5)) * ln
        y2 = y1 + np.sin(ang + (rng.random() - 0.5)) * ln
        d.line([x1, y1, x2, y2], fill=(180, 90, 80, 50), width=3)
    ir = iris_frac * S * 0.92
    # inner-corner pink tint (texture -x is the inner side for BOTH eyes,
    # since ex points inner->outer; kept outside the iris rim)
    d.ellipse([cx - S * 0.52, cy - S * 0.13, cx - S * 0.26, cy + S * 0.13],
              fill=(196, 130, 110, 55))
    # smooth radial iris: 48 thin rings, no stepped bullseye bands
    _cin, _cout = (150, 116, 68), (64, 42, 22)
    for _k in range(48, 0, -1):
        _t = _k / 48.0
        _col = tuple(int(_cin[i] + (_cout[i] - _cin[i]) * _t) for i in range(3)) + (255,)
        _rr = ir * _t
        d.ellipse([cx - _rr, cy - _rr, cx + _rr, cy + _rr], fill=_col)
    for _ in range(260):  # iris striations
        ang = rng.random() * 2 * np.pi
        r1 = ir * (0.34 + rng.random() * 0.08)
        r2 = ir * (0.78 + rng.random() * 0.20)
        col = (196, 158, 102, 70) if rng.random() > 0.5 else (40, 26, 12, 80)
        d.line([cx + np.cos(ang) * r1, cy + np.sin(ang) * r1,
                cx + np.cos(ang) * r2, cy + np.sin(ang) * r2], fill=col, width=2)
    d.ellipse([cx - ir, cy - ir, cx + ir, cy + ir], outline=(26, 17, 8, 210),
              width=max(3, int(ir * 0.04)))
    d.ellipse([cx - ir * 0.30, cy - ir * 0.30, cx + ir * 0.30, cy + ir * 0.30], fill=(30, 20, 10, 150))  # soft pupil fringe
    d.ellipse([cx - ir * 0.26, cy - ir * 0.26, cx + ir * 0.26, cy + ir * 0.26], fill=(12, 10, 8, 255))
    img.resize((256, 256), Image.LANCZOS).save(path)


def ellipsoid(cx, cy, cz, rx, ry, rz, seg=28, rings=20, v_offset=0):
    verts, faces = [], []
    for i in range(rings + 1):
        theta = np.pi * i / rings
        for j in range(seg):
            phi = 2 * np.pi * j / seg
            verts.append([
                cx + rx * np.sin(theta) * np.cos(phi),
                cy + ry * np.cos(theta),
                cz + rz * np.sin(theta) * np.sin(phi),
            ])
    for i in range(rings):
        for j in range(seg):
            a = v_offset + i * seg + j
            b = v_offset + i * seg + (j + 1) % seg
            c = v_offset + (i + 1) * seg + j
            d = v_offset + (i + 1) * seg + (j + 1) % seg
            faces.append((a, b, c))
            faces.append((b, d, c))
    return verts, faces


def cylinder(x, z, radius, y_top, y_bottom, seg=24, v_offset=0):
    verts, faces = [], []
    for y in (y_top, y_bottom):
        for j in range(seg):
            a = 2 * np.pi * j / seg
            verts.append([x + radius * np.cos(a), y, z + radius * np.sin(a)])
    for j in range(seg):
        a = v_offset + j
        b = v_offset + (j + 1) % seg
        c = v_offset + seg + j
        d = v_offset + seg + (j + 1) % seg
        faces.append((a, b, c))
        faces.append((b, d, c))
    return verts, faces


# ------------------------------------------------------------------ main

def detect_views(image_paths):
    import mediapipe as mp
    face_mesh = mp.solutions.face_mesh
    views = []
    with face_mesh.FaceMesh(static_image_mode=True, max_num_faces=1,
                            refine_landmarks=True, min_detection_confidence=0.4) as fm:
        for path in image_paths:
            img = load_rgb(path)
            arr = np.array(img)
            res = fm.process(arr)
            if not res.multi_face_landmarks:
                print(f"  ! no face found in {path} — skipped")
                continue
            lm = res.multi_face_landmarks[0].landmark
            if len(lm) != NUM_LANDMARKS:
                print(f"  ! {path}: expected {NUM_LANDMARKS} landmarks, got {len(lm)} — skipped")
                continue
            h, w = arr.shape[0], arr.shape[1]
            pts = np.array([[l.x * w, l.y * h, l.z * w] for l in lm], dtype=np.float64)
            ratio = yaw_ratio(lm)
            pitch = pitch_ratio(pts)
            slot = angle_slot(ratio, pitch)
            views.append({
                "path": path, "img": img, "pts": pts, "size": (w, h),
                "yaw_ratio": ratio, "pitch_ratio": pitch, "slot": slot,
                "norm": np.array([[l.x, l.y] for l in lm], dtype=np.float64),
            })
            print(f"  {os.path.basename(path)}: yaw_ratio={ratio:+.2f} pitch={pitch:+.2f} slot={slot}")
    return views


def reconstruct(image_paths, out_dir, reference_hint=None, scan_path=None):
    os.makedirs(out_dir, exist_ok=True)
    scan_pts = None
    if scan_path:
        scan_pts = load_scan_points(scan_path)
        print(f"Scan loaded: {len(scan_pts)} points from {os.path.basename(scan_path)}")
    print(f"Detecting faces in {len(image_paths)} image(s)…")
    views = detect_views(image_paths)
    if not views:
        print("ERROR: no faces detected in any image.", file=sys.stderr)
        return 1

    # reference = most frontal, level view (unless --reference forces one):
    # tilt views sort last so a face-up/down photo never becomes the reference
    views.sort(key=lambda v: (v["slot"] in ("faceUp", "faceDown"), abs(v["yaw_ratio"])))
    ref = views[0]
    if reference_hint:
        for v in views:
            if reference_hint in os.path.basename(v["path"]):
                ref = v
                print(f"Reference forced by --reference: {os.path.basename(ref['path'])}")
                break
    ref_pts = ref["pts"]
    print(f"Reference view: {os.path.basename(ref['path'])} (slot={ref['slot']})")

    # triangulate on the reference view (shared landmark topology)
    ref_xy = ref_pts[:, :2]
    tris = delaunay(ref_xy)
    # drop long spike triangles (across ears / outside the face oval)
    edges = []
    for a, b, c in tris:
        for i, j in ((a, b), (b, c), (c, a)):
            edges.append(np.linalg.norm(ref_xy[i] - ref_xy[j]))
    edge_thresh = np.percentile(edges, 100) * 1.3  # lax: hull triangles must survive
    tris = [t for t in tris
            if all(np.linalg.norm(ref_xy[i] - ref_xy[j]) < edge_thresh
                   for i, j in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])))]
    print(f"Landmark mesh: {len(tris)} triangles")
    _n = compute_normals(ref_pts, tris)
    _nose_tri = min(tris, key=lambda t: np.linalg.norm(ref_pts[list(t)].mean(axis=0) - ref_pts[1]))
    _tn = np.cross(ref_pts[_nose_tri[1]] - ref_pts[_nose_tri[0]], ref_pts[_nose_tri[2]] - ref_pts[_nose_tri[0]])
    _centre = ref_pts.mean(axis=0)
    if np.dot(_tn, ref_pts[1] - _centre) < 0:
        tris = [(a, c, b) for a, b, c in tris]
    # drop triangles that stretch across empty space beside the head or face away
    _edges3 = []
    for a, b, c in tris:
        for i, j in ((a, b), (b, c), (c, a)):
            _edges3.append(np.linalg.norm(ref_pts[i] - ref_pts[j]))
    _edge3_thresh = np.percentile(_edges3, 98) * 2.4
    _cx = (np.percentile(ref_pts[:, 0], 2) + np.percentile(ref_pts[:, 0], 98)) / 2
    _cy = (np.percentile(ref_pts[:, 1], 2) + np.percentile(ref_pts[:, 1], 98)) / 2
    _rx = max((np.percentile(ref_pts[:, 0], 98) - np.percentile(ref_pts[:, 0], 2)) / 2, 1e-6)
    _ry = max((np.percentile(ref_pts[:, 1], 98) - np.percentile(ref_pts[:, 1], 2)) / 2, 1e-6)
    _to_cam = np.array([0.0, 0.0, -1.0])
    _pre_stage2 = list(tris)
    _kept = []
    for a, b, c in tris:
        if max(np.linalg.norm(ref_pts[a] - ref_pts[b]), np.linalg.norm(ref_pts[b] - ref_pts[c]),
               np.linalg.norm(ref_pts[c] - ref_pts[a])) > _edge3_thresh:
            continue
        _n = np.cross(ref_pts[b] - ref_pts[a], ref_pts[c] - ref_pts[a])
        _ln = np.linalg.norm(_n)
        if _ln > 0 and float(_n @ _to_cam) / _ln < -0.75:
            continue
        _kept.append((a, b, c))
    tris = _kept
    # orphan repair: never leave a landmark without triangles (holes at peaks)
    _used = set()
    for _t in tris:
        _used.update(_t)
    _have = set(tris)
    for _v in range(len(ref_pts)):
        if _v not in _used:
            _cands = [t for t in _pre_stage2 if _v in t and t not in _have]
            if _cands:
                _best = min(_cands, key=lambda t: max(
                    np.linalg.norm(ref_pts[t[0]] - ref_pts[t[1]]),
                    np.linalg.norm(ref_pts[t[1]] - ref_pts[t[2]]),
                    np.linalg.norm(ref_pts[t[2]] - ref_pts[t[0]])))
                tris.append(_best)
                _have.add(_best)
                _used.update(_best)
    ref_normals = compute_normals(ref_pts, tris)

    # align + fuse views: 2D affine alignment (robust for turned heads) +
    # linear z transfer, visibility weighting, per-vertex outlier rejection.
    ref_face_w = float(np.percentile(ref_pts[:, 0], 98) - np.percentile(ref_pts[:, 0], 2))
    fused_sum = ref_pts * 0.6
    weights_acc = np.full(len(ref_pts), 0.6)
    view_info = []
    for view in views:
        pts = view["pts"]
        if view is ref:
            aligned = pts.copy()
            residuals = np.zeros(len(pts))
            w = np.full(len(pts), 0.6)
            R, scale = np.eye(3), 1.0
        else:
            mask = np.ones(len(pts), dtype=bool)
            aligned = pts.copy()
            M2, b2 = np.eye(2), np.zeros(2)
            za, zb = 1.0, 0.0
            for _ in range(3):
                M2, b2 = affine_align(pts[mask, :2], ref_pts[mask, :2])
                Az = np.hstack([pts[mask, 2:3], np.ones((mask.sum(), 1))])
                zsol, *_ = np.linalg.lstsq(Az, ref_pts[mask, 2], rcond=None)
                za, zb = float(zsol[0]), float(zsol[1])
                aligned = np.empty_like(pts)
                aligned[:, :2] = pts[:, :2] @ M2.T + b2
                aligned[:, 2] = za * pts[:, 2] + zb
                residuals = np.linalg.norm(aligned - ref_pts, axis=1)
                new_mask = residuals <= np.percentile(residuals, 78)
                if new_mask.sum() < 60 or (new_mask == mask).all():
                    break
                mask = new_mask
            # clamp transferred depth to a sane band around the reference
            zlo, zhi = np.percentile(ref_pts[:, 2], [0.5, 99.5])
            aligned[:, 2] = np.clip(aligned[:, 2], zlo - 0.25 * ref_face_w, zhi + 0.25 * ref_face_w)
            yaw_rad = float(np.clip(view["yaw_ratio"] * 1.75, -1.75, 1.75))
            # face-down capture sees the head from above-front: camera at -y
            # relative to the face (y down in this frame), vs the +0.25 baseline
            p_dev = float(np.clip((view.get("pitch_ratio", 0.25) - 0.25) * 1.2, -0.65, 0.65))
            to_cam = np.array([np.sin(yaw_rad), -p_dev, -np.cos(yaw_rad)])
            to_cam = to_cam / (np.linalg.norm(to_cam) or 1.0)
            facing = np.clip(ref_normals @ to_cam, 0.0, 1.0)
            sigma = max(np.percentile(residuals, 70), 1e-6)
            w = (facing ** 1.5 + 0.05) * np.exp(-(residuals ** 2) / (2 * (2.0 * sigma) ** 2))
            # per-vertex outlier rejection: never drag a vertex far from the reference
            dist_ref = np.linalg.norm(aligned - ref_pts, axis=1)
            w = np.where(dist_ref > 0.28 * ref_face_w, 0.0, w)
            R, scale = np.eye(3), 1.0
        view["aligned"] = aligned
        view["weights"] = w
        view["R"] = R
        view["scale"] = scale
        view_info.append({
            "image": os.path.basename(view["path"]),
            "yaw_ratio": round(view["yaw_ratio"], 3),
            "pitch_ratio": round(view.get("pitch_ratio", 0.25), 3),
            "slot": view["slot"],
            "is_reference": view is ref,
            "mean_weight": round(float(w.mean()), 3),
        })
        if view is not ref:
            fused_sum += aligned * w[:, None]
            weights_acc += w
    fused = fused_sum / weights_acc[:, None]

    # centre the head at the nose landmark, face toward -Z (camera side)
    centre = fused[1].copy()
    fused = fused - centre
    face_w = np.percentile(fused[:, 0], 98) - np.percentile(fused[:, 0], 2)

    # ---- Laplacian smoothing of face vertices (removes depth spikes) ----
    _adj = [set() for _ in range(len(fused))]
    for _a, _b, _c in tris:
        _adj[_a].update((_b, _c)); _adj[_b].update((_a, _c)); _adj[_c].update((_a, _b))
    _org = fused.copy()
    for _it in range(2):
        _new = _org.copy()
        for _i in range(len(_org)):
            if _adj[_i]:
                _new[_i] = _org[_i] + 0.35 * (np.mean([_org[_j] for _j in _adj[_i]], axis=0) - _org[_i])
        _org = _new
    fused = _org
    # boundary-ring xy from the (frontal) reference: rotated-view affine
    # fusion bows the silhouette (corners rise, forehead peak sinks); the
    # front view's own 2D positions are the trustworthy silhouette
    _ref_c = ref_pts - ref_pts[1]
    _rx = max((np.percentile(fused[:, 0], 98) - np.percentile(fused[:, 0], 2)) / 2, 1e-6)
    _ry = max((np.percentile(fused[:, 1], 99) - np.percentile(fused[:, 1], 1)) / 2, 1e-6)
    _e = np.sqrt((fused[:, 0] / _rx) ** 2 + (fused[:, 1] / _ry) ** 2)
    _w = np.clip((_e - 0.55) / 0.45, 0.0, 1.0) ** 1.5 * 0.9
    fused[:, 0] = (1 - _w) * fused[:, 0] + _w * _ref_c[:, 0]
    fused[:, 1] = (1 - _w) * fused[:, 1] + _w * _ref_c[:, 1]
    # flatten curled top corners: clamp depth of topmost vertices to the forehead plane
    _top_mask = fused[:, 1] < np.percentile(fused[:, 1], 12)
    _z_med_top = np.median(fused[_top_mask, 2])
    _z_floor = _z_med_top - 0.035 * face_w
    fused[_top_mask, 2] = np.maximum(fused[_top_mask, 2], _z_floor)
    for _it in range(2):
        _new = fused.copy()
        for _i in range(len(fused)):
            if _adj[_i]:
                _new[_i] = fused[_i] + 0.30 * (np.mean([fused[_j] for _j in _adj[_i]], axis=0) - fused[_i])
        fused = _new
    # optional measured-depth correction from an iPhone LiDAR/TrueDepth/
    # photogrammetry scan: align scan -> fused frame, pull each vertex
    # along its normal to the measured surface (xy/texture unchanged)
    scan_aligned = None
    scan_report = None
    if scan_pts is not None:
        print(f"Aligning scan ({len(scan_pts)} points) to fused landmarks…")
        fused, scan_aligned, _ainfo, _cstats = correct_fused_with_scan(fused, tris, scan_pts, face_w, rounds=3)
        scan_report = {"file": os.path.basename(scan_path), "points": int(len(scan_pts)),
                       **_ainfo, **_cstats}
        print(f"Scan: median alignment residual {_ainfo['median_residual']:.3f} face-widths; "
              f"{_cstats['corrected_vertices']} vertices depth-corrected "
              f"(median |offset| {_cstats['median_abs_offset']:.3f} face-widths)")

    # depth shaping: mid-face depth is compressed (monocular z + smoothing
    # erosion); amplify around the eye plane and push the nose out.
    _eye_z = float(np.mean([fused[i][2] for i in (33, 263, 468, 473)]))
    _eye_y = float(np.mean([fused[i][1] for i in (33, 263, 468, 473)]))
    _dgain = 1.08 if scan_aligned is not None else 1.28  # measured depth needs far less amplification
    # taper the gain toward the hairline: top verts sit in front of the eye
    # plane in MediaPipe z and must not be pushed into a visor shelf
    _taper = np.clip((fused[:, 1] - (_eye_y - 0.38 * face_w)) / (0.38 * face_w), 0.0, 1.0)
    _g = 1.0 + (_dgain - 1.0) * (0.25 + 0.75 * _taper)
    fused[:, 2] = _eye_z + (fused[:, 2] - _eye_z) * _g
    _nd = np.linalg.norm(fused[:, :2] - fused[1, :2], axis=1)
    fused[:, 2] -= np.exp(-((_nd / (0.14 * face_w)) ** 2)) * (0.015 if scan_aligned is not None else 0.050) * face_w
    print(f"Depth shaping: gain {_dgain} (tapered at hairline) around eye plane + nose push")

    # forehead profile blend: top-band z is noisy (and the hairline sits in
    # front of the brow — anatomically backwards); lerp z toward a smooth,
    # monotonic central profile, full weight at centre fading at the temples
    _topm = fused[:, 1] < _eye_y + 0.07 * face_w  # include the brow band (forward z spike)
    _central = np.abs(fused[:, 0]) < 0.30 * face_w
    if _topm.sum() > 20:
        _nb2 = 10
        _yb = np.percentile(fused[_topm, 1], np.linspace(0, 100, _nb2 + 1))
        _meds = np.full(_nb2, np.nan)
        for _bi in range(_nb2):
            _sel = _topm & _central & (fused[:, 1] >= _yb[_bi]) & (fused[:, 1] <= _yb[_bi + 1])
            if _sel.sum() >= 3:
                _meds[_bi] = float(np.median(fused[_sel, 2]))
        _ok = ~np.isnan(_meds)
        if _ok.sum() >= 2:
            _meds = np.interp(np.arange(_nb2), np.where(_ok)[0], _meds[_ok])
            for _bi in range(_nb2 - 2, -1, -1):  # monotonic: hairline behind brow
                _meds[_bi] = max(_meds[_bi], _meds[_bi + 1])
            _ms = _meds.copy()
            for _bi in range(1, _nb2 - 1):
                _ms[_bi] = 0.25 * _meds[_bi - 1] + 0.5 * _meds[_bi] + 0.25 * _meds[_bi + 1]
            _band = np.clip(np.searchsorted(_yb, fused[:, 1]) - 1, 0, _nb2 - 1)
            _prof = _ms[_band]
            _lat = np.clip(1.0 - (fused[:, 0] / (0.5 * face_w)) ** 2, 0.0, 1.0)
            _wgt = 0.85 * _lat
            fused[_topm, 2] = (1 - _wgt[_topm]) * fused[_topm, 2] + _wgt[_topm] * _prof[_topm]
            print("Forehead profile blend applied")

    # eye sockets: carve the periocular bowl (eyeball spheres are added below)
    eye_specs = carve_eye_sockets(fused)
    print("Eye sockets carved; eyeball specs:", [(round(s["R"], 1), round(s["iris_frac"], 2)) for s in eye_specs])

    # drop triangles poking in front of the nose plane (spurious forehead spikes)
    _nose_z = fused[1][2]
    tris = [t for t in tris if all(fused[k][2] > _nose_z - 0.12 * face_w for k in t)]
    print(f"Front-spike filter: {len(tris)} triangles remain")
    # drop triangles touching spike vertices (far from neighbour centroid)
    _bad = set()
    for _i in range(len(fused)):
        if _adj[_i]:
            _cen = np.mean([fused[_j] for _j in _adj[_i]], axis=0)
            if np.linalg.norm(fused[_i] - _cen) > 0.16 * face_w:
                _bad.add(_i)
    if _bad:
        tris = [t for t in tris if not any(k in _bad for k in t)]
        print(f"Spike-vertex filter: removed {len(_bad)} vertices, {len(tris)} triangles remain")
    _pre = len(tris)
    tris = cut_eye_openings(fused, tris)
    print(f"Eye-opening cut: {_pre - len(tris)} triangles removed, {len(tris)} remain")

    # ---- texture atlas: one cell per view, vertex picks its best view
    n = len(views)
    cols = int(np.ceil(np.sqrt(n)))
    rows = int(np.ceil(n / cols))
    cell = 1024
    gutter = 28
    atlas_size = cols * cell
    atlas = Image.new("RGB", (atlas_size, rows * cell), (24, 24, 24))
    choice = np.zeros(len(fused), dtype=int)
    best_w = np.full(len(fused), -1.0)
    for vi, view in enumerate(views):
        score = view["weights"] * (1.35 if view is ref else 1.0)
        better = score > best_w
        choice[better] = vi
        best_w[better] = score[better]
    uvs = np.zeros((len(fused), 2))
    for vi, view in enumerate(views):
        cx0 = (vi % cols) * cell
        cy0 = (vi // cols) * cell
        big = view["img"].resize((cell + 2 * gutter, cell + 2 * gutter), Image.LANCZOS)
        atlas.paste(big, (cx0 - gutter, cy0 - gutter))
        sel = choice == vi
        uvs[sel, 0] = (cx0 + view["norm"][sel, 0] * (cell + 2 * gutter) - gutter) / atlas_size
        uvs[sel, 1] = 1.0 - (cy0 + view["norm"][sel, 1] * (cell + 2 * gutter) - gutter) / (rows * cell)
    atlas_path = os.path.join(out_dir, "texture.jpg")
    atlas.save(atlas_path, quality=88)

    # ---- densify x16 (2 subdivision levels), then duplicate vertices per
    # sub-face so each face samples one view cell (its parent triangle's);
    # corner UVs are barycentric blends of the parent view's landmark UVs
    sub_pos, sub_w, sub_faces = densify_mesh(fused, tris, levels=2)
    sub_normals = compute_normals(sub_pos, [(a, b, c) for a, b, c, _p in sub_faces])
    print(f"Densified mesh: {len(sub_pos)} verts, {len(sub_faces)} triangles (from {len(tris)})")
    face_positions, face_uvs_dup, face_lm = [], [], []
    for _a, _b, _c, _parent in sub_faces:
        _votes = {}
        for _k in tris[_parent]:
            _votes[int(choice[_k])] = _votes.get(int(choice[_k]), 0.0) + float(best_w[_k])
        _vi = max(_votes, key=_votes.get)
        _view = views[_vi]
        _cx0 = (_vi % cols) * cell
        _cy0 = (_vi // cols) * cell
        for _sv in (_a, _b, _c):
            face_positions.append(sub_pos[_sv])
            _u = 0.0
            _v = 0.0
            for _li, _wt in sub_w[_sv].items():
                _u += _wt * ((_cx0 + _view["norm"][_li, 0] * (cell + 2 * gutter) - gutter) / atlas_size)
                _v += _wt * (1.0 - (_cy0 + _view["norm"][_li, 1] * (cell + 2 * gutter) - gutter) / (rows * cell))
            face_uvs_dup.append((_u, _v))
            face_lm.append(_sv)
    face_tris_dup = [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(sub_faces))]

    # ---- completion geometry: hair shell, ears, neck
    top_y = np.percentile(fused[:, 1], 1)
    chin_y = np.percentile(fused[:, 1], 99)
    x_lo, x_hi = np.percentile(fused[:, 0], [1, 99])
    z_front = np.percentile(fused[:, 2], 2)
    z_back = np.percentile(fused[:, 2], 90) + face_w * 0.52
    # Hair shell: pushed back so its front surface stays behind the face
    # surface everywhere below the hairline (nose depth is the anchor).
    _face_h = chin_y - top_y
    hair_r = np.array([(x_hi - x_lo) / 2 * 1.04, _face_h * 0.54, face_w * 0.36])
    if scan_aligned is not None:
        _head = scan_aligned[scan_aligned[:, 1] < chin_y + 0.05 * face_w]
        if len(_head) > 200:
            _xlo, _xhi = np.percentile(_head[:, 0], [1, 99])
            _zlo, _zhi = np.percentile(_head[:, 2], [1, 99])
            hair_r[0] = max(hair_r[0], (_xhi - _xlo) / 2 * 1.01)
            hair_r[2] = max(hair_r[2], (_zhi - _zlo) / 2 * 0.98)
            print("Hair shell fitted to scan bounds")
    hair_c = np.array([(x_lo + x_hi) / 2, top_y - face_w * 0.14 + hair_r[1],
                       z_front + face_w * 0.30 + hair_r[2]])
    if scan_aligned is not None and len(_head) > 200:
        hair_c[2] = (_zlo + _zhi) / 2 + face_w * 0.02
    hair_verts, hair_faces = ellipsoid(*hair_c, *hair_r)

    def skin_sample(lm_index):
        nx, ny = ref["norm"][lm_index]
        x = int(np.clip(nx * ref["size"][0], 2, ref["size"][0] - 3))
        y = int(np.clip(ny * ref["size"][1], 2, ref["size"][1] - 3))
        patch = np.array(ref["img"])[y - 2:y + 3, x - 2:x + 3].reshape(-1, 3)
        return patch.mean(axis=0) / 255.0

    skin_rgb = np.clip(skin_sample(10), 0, 1)
    ear_parts = []
    vert_count = len(face_positions) + len(hair_verts)
    for ear_lm in (234, 454):
        c = fused[ear_lm].copy()
        c[0] += np.sign(c[0]) * face_w * 0.015
        ev, ef = ellipsoid(c[0], c[1], c[2], face_w * 0.045, face_w * 0.095, face_w * 0.055,
                           seg=16, rings=12, v_offset=vert_count)
        ear_parts.append((ev, ef))
        vert_count += len(ev)
    neck_cx, neck_cz = float(fused[152][0]), float(fused[152][2]) + face_w * 0.06
    neck_verts, neck_faces = cylinder(
        neck_cx, neck_cz, face_w * 0.17, chin_y - face_w * 0.02, chin_y + face_w * 0.30,
        seg=20, v_offset=vert_count)

    # eyeball spheres seated in the carved sockets
    eyeball_parts = []
    for _spec in eye_specs:
        _ev, _ef, _euv = eyeball_sphere(_spec)
        _en = (_ev - _spec["center"]) / _spec["R"]  # fused-space unit normals
        eyeball_parts.append((_ev, _ef, _euv, _en))
    _avg_frac = float(np.mean([s["iris_frac"] for s in eye_specs])) if eye_specs else 0.24
    make_eyeball_texture(_avg_frac, os.path.join(out_dir, "eyeball_texture.png"))

    # ---- write OBJ
    face_normals = sub_normals
    hair_normals = compute_normals(np.array(hair_verts), hair_faces)
    ear_normals = []
    for ev, ef in ear_parts:
        ear_normals.append(compute_normals(np.array(ev), [(a - min(min(f) for f in ef), b - min(min(f) for f in ef), c - min(min(f) for f in ef)) for a, b, c in ef]))
    neck_normals = compute_normals(np.array(neck_verts),
                                   [(a - min(min(f) for f in neck_faces), b - min(min(f) for f in neck_faces), c - min(min(f) for f in neck_faces)) for a, b, c in neck_faces])

    obj_path = os.path.join(out_dir, "face.obj")
    with open(obj_path, "w") as f:
        f.write("# Face Rigger reconstruction — textured landmark mesh + completion geometry\n")
        f.write("mtllib face.mtl\n")
        for p3 in face_positions:
            f.write(f"v {p3[0]:.5f} {-p3[1]:.5f} {-p3[2]:.5f}\n")
        for p3 in hair_verts:
            f.write(f"v {p3[0]:.5f} {-p3[1]:.5f} {-p3[2]:.5f}\n")
        for ev, _ in ear_parts:
            for p3 in ev:
                f.write(f"v {p3[0]:.5f} {-p3[1]:.5f} {-p3[2]:.5f}\n")
        for p3 in neck_verts:
            f.write(f"v {p3[0]:.5f} {-p3[1]:.5f} {-p3[2]:.5f}\n")
        for _ev, _ef, _euv, _en in eyeball_parts:
            for p3 in _ev:
                f.write(f"v {p3[0]:.5f} {-p3[1]:.5f} {-p3[2]:.5f}\n")
        # normals: flip to OBJ space (x, -y, -z)
        def flip(n):
            return np.array([n[0], -n[1], -n[2]])
        normals_all = [flip(face_normals[_lm]) for _lm in face_lm] + [flip(n) for n in hair_normals]
        for en in ear_normals:
            normals_all += [flip(n) for n in en]
        normals_all += [flip(n) for n in neck_normals]
        for _ev, _ef, _euv, _en in eyeball_parts:
            normals_all += [flip(n) for n in _en]
        for n in normals_all:
            f.write(f"vn {n[0]:.5f} {n[1]:.5f} {n[2]:.5f}\n")
        for u, v in face_uvs_dup:
            f.write(f"vt {u:.5f} {v:.5f}\n")
        for _ev, _ef, _euv, _en in eyeball_parts:
            for u, v in _euv:
                f.write(f"vt {u:.5f} {v:.5f}\n")
        f.write("g face\nusemtl face\n")
        for a, b, c in face_tris_dup:
            f.write(f"f {a+1}/{a+1}/{a+1} {b+1}/{b+1}/{b+1} {c+1}/{c+1}/{c+1}\n")
        off = len(face_positions)
        f.write("g hair\nusemtl hair\n")
        for a, b, c in hair_faces:
            f.write(f"f {a+off+1}//{a+off+1} {b+off+1}//{b+off+1} {c+off+1}//{c+off+1}\n")
        off += len(hair_verts)
        f.write("g ears\nusemtl skin\n")
        for ev, ef in ear_parts:
            for a, b, c in ef:
                f.write(f"f {a+1}//{a+1} {b+1}//{b+1} {c+1}//{c+1}\n")
            off += len(ev)
        f.write("g neck\nusemtl skin\n")
        for a, b, c in neck_faces:
            f.write(f"f {a+1}//{a+1} {b+1}//{b+1} {c+1}//{c+1}\n")
        _v_off = len(face_positions) + len(hair_verts) + sum(len(ev) for ev, _ in ear_parts) + len(neck_verts)
        _vt_off = len(face_uvs_dup)
        f.write("g eyeballs\nusemtl eyeball\n")
        for _ev, _ef, _euv, _en in eyeball_parts:
            for a, b, c in _ef:
                f.write(f"f {_v_off+a+1}/{_vt_off+a+1}/{_v_off+a+1} {_v_off+b+1}/{_vt_off+b+1}/{_v_off+b+1} {_v_off+c+1}/{_vt_off+c+1}/{_v_off+c+1}\n")
            _v_off += len(_ev)
            _vt_off += len(_ev)

    # hair texture: salt-and-pepper streaks
    rng = np.random.default_rng(4101)
    streak = rng.random((256, 1))
    noise = rng.random((256, 256))
    t = np.clip(streak * 0.45 + noise * 0.65 - 0.15, 0, 1)
    dark = np.array([84, 64, 48]); light = np.array([214, 214, 208])
    hair_img = (dark[None, None, :] * (1 - t[..., None]) + light[None, None, :] * t[..., None]).astype(np.uint8)
    Image.fromarray(hair_img).save(os.path.join(out_dir, "hair_texture.png"))

    sr, sg, sb = [int(round(float(v) * 255)) for v in skin_rgb]
    with open(os.path.join(out_dir, "face.mtl"), "w") as f:
        f.write("# Face Rigger reconstruction materials\n")
        f.write("newmtl face\nKa 1 1 1\nKd 1 1 1\nKs 0.05 0.05 0.05\nNs 18\nmap_Kd texture.jpg\n")
        f.write("newmtl hair\nKa 1 1 1\nKd 1 1 1\nKs 0.02 0.02 0.02\nNs 8\nmap_Kd hair_texture.png\n")
        f.write(f"newmtl skin\nKa {sr/255:.3f} {sg/255:.3f} {sb/255:.3f}\n"
                f"Kd {sr/255:.3f} {sg/255:.3f} {sb/255:.3f}\nKs 0.04 0.04 0.04\nNs 14\n")
        f.write("newmtl eyeball\nKa 1 1 1\nKd 1 1 1\nKs 0.35 0.35 0.35\nNs 60\nmap_Kd eyeball_texture.png\n")

    slots_present = sorted({v["slot"] for v in views})
    all_slots = ["front", "left45", "right45", "leftProfile", "rightProfile", "faceUp", "faceDown"]
    report = {
        "views": view_info,
        "slots_present": slots_present,
        "slots_missing": [s for s in all_slots if s not in slots_present],
        "landmarks": len(fused),
        "triangles": len(tris),
        "subdivided_triangles": len(sub_faces),
        "eyeballs": len(eye_specs),
        "scan": scan_report,
        "depth_gain": _dgain,
        "note": "Minimum viable capture is front + both 45-degree views; both profiles recommended; face-up/face-down tilts ideal.",
    }
    with open(os.path.join(out_dir, "report.json"), "w") as f:
        json.dump(report, f, indent=2)
    with open(os.path.join(out_dir, "topology.json"), "w") as f:
        json.dump({"landmarks": NUM_LANDMARKS, "triangles": [list(t) for t in tris]}, f)

    print(f"\nWrote {obj_path}")
    print(f"Slots present: {slots_present}")
    if report["slots_missing"]:
        print(f"Slots still missing (recommended): {report['slots_missing']}")
    else:
        print("All seven angle slots covered — full multi-view capture.")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("images", nargs="*", help="Photos at different angles (front, ±45°, profiles, face-up/down tilts…). Defaults to assets/reference/*.jpg")
    ap.add_argument("--input-dir", help="Folder of angle photos (alternative to positional images)")
    ap.add_argument("--out", default=None, help="Output folder (default: <repo>/assets/reconstructed)")
    ap.add_argument("--reference", default=None, help="Substring of the filename to force as the reference (most frontal) view")
    ap.add_argument("--scan", default=None, help="Optional iPhone LiDAR/TrueDepth/photogrammetry head scan (.obj mesh or .ply mesh/point cloud): aligned to the landmark mesh and used to correct vertex depth from measured data")
    args = ap.parse_args()

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    images = list(args.images)
    if args.input_dir:
        images += sorted(glob.glob(os.path.join(args.input_dir, "*.*g")))
    if not images:
        images = sorted(glob.glob(os.path.join(repo_root, "assets", "reference", "*.jpg")))
    out = args.out or os.path.join(repo_root, "assets", "reconstructed")
    if not images:
        print("ERROR: no images given and none found in assets/reference/", file=sys.stderr)
        return 1
    return reconstruct(images, out, reference_hint=args.reference, scan_path=args.scan)


if __name__ == "__main__":
    raise SystemExit(main())
