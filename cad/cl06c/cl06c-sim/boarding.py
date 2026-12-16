"""Can a person get in and out of CL-06C? Side-view posture search against the CAD's own section dimensions.

Synthetic concept check, no evidence credit. Geometry (mm) is copied from susanoo_cl06c.fs; no mesh is imported, so the
postures chosen here are checked again in 3D in Onshape.

Person: a planar chain (shin, thigh, torso, neck-and-head) with a thickness on each link, at two statures, with helmet.
At each step the search looks for any posture, within joint limits, that keeps every link clear of the suit. It answers
"does a posture exist", not "is it comfortable" or "how long does it take".

Usage: python boarding.py
"""
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
DROP = 1387.0                                   # kneeling hip drop
CLEAR = 20.0                                    # clearance asked for on every link, mm
PEOPLE = {"1.75 m": 1750.0, "1.88 m": 1880.0}


def seg_dist(a, b, c, d):
    """Distance between segments ab and cd, vectorised over postures (N x 2) against one obstacle segment."""
    def pt(p, q, r):
        v, w = r - q, p - q
        t = np.clip((w * v).sum(-1) / np.maximum((v * v).sum(-1), 1e-9), 0, 1)
        return np.linalg.norm(w - t[..., None] * v, axis=-1)
    cr = lambda u, v: u[..., 0] * v[..., 1] - u[..., 1] * v[..., 0]
    best = np.minimum.reduce([pt(a, c, d), pt(b, c, d), pt(c, a, b), pt(d, a, b)])
    s1, s2 = cr(b - a, c - a) * cr(b - a, d - a), cr(d - c, a - c) * cr(d - c, b - c)
    return np.where((s1 < 0) & (s2 < 0), 0.0, best)


def polyline(pts, r):
    return [(np.array(pts[i], float), np.array(pts[i + 1], float), r) for i in range(len(pts) - 1)]


def rot(p, c, deg):
    a = math.radians(deg)
    f, z = p[0] - c[0], p[1] - c[1]
    return [c[0] + f * math.cos(a) - z * math.sin(a), c[1] + f * math.sin(a) + z * math.cos(a)]


def links(h, foot, q):
    """Chain from the ankle: q = (shin, thigh, torso, head) angles from vertical, + towards +axis. Returns ends and radii."""
    L = [0.246 * h, 0.245 * h, 0.300 * h, 0.115 * h]     # shin, thigh, hip-shoulder, shoulder to head centre
    R = [58.0, 80.0, 115.0, 0.0]
    p = [np.repeat([[foot[0], foot[1] + 0.039 * h]], len(q), 0)]
    for i in range(4):
        p.append(p[-1] + L[i] * np.c_[np.sin(q[:, i]), np.cos(q[:, i])])
    return p, R


def search(h, foot, obstacles, face, rng, n=40000, anchor=None, hands=None, knee_max=130.0, plane=None, over=None, shin=False):
    """Best posture: face = -1 when the person faces -axis. anchor: where the hips must be (seated). knee_max: most the
    standing leg may bend. plane: two points of the ladder line; hips and trunk stay outside it, the knee may pass it by
    120 mm (between treads)."""
    def draw(k, around=None, s=1.0):
        if around is None:
            return np.c_[rng.uniform(-80, 100, k), rng.uniform(-110, 60, k), rng.uniform(-10, 95, k), rng.uniform(-40, 110, k)]
        return around + rng.normal(0, 12 * s, (k, 4))

    def cost(deg):
        q = np.radians(deg) * face
        knee, hip, neck = deg[:, 0] - deg[:, 1], deg[:, 2] - deg[:, 1], deg[:, 3] - deg[:, 2]
        lim_over = (np.clip(-knee, 0, None) + np.clip(knee - knee_max, 0, None) + np.clip(-15 - hip, 0, None) + np.clip(hip - 125, 0, None)
                + np.clip(np.abs(neck) - 45, 0, None) + np.clip(deg[:, 2] - 95, 0, None) + np.clip(-10 - deg[:, 2], 0, None) + np.clip(np.abs(deg[:, 0]) - 70, 0, None))
        p, R = links(h, foot, q)
        gap = np.full(len(deg), 1e9)
        for a, b, r in obstacles:
            for i in range(0 if shin else 1, 4):              # thigh, torso, neck; on a tread the shin stands by the ladder
                rad = R[i] if i < 3 else 60.0      # neck
                gap = np.minimum(gap, seg_dist(p[i], p[i + 1], a, b) - rad - r)
            gap = np.minimum(gap, seg_dist(p[4], p[4] + 1e-6, a, b) - 135.0 - r)      # helmet
        if plane is not None:
            a, b = np.array(plane[0], float), np.array(plane[1], float)        # a top, b foot; outward normal
            nrm = np.array([a[1] - b[1], b[0] - a[0]]); nrm /= np.linalg.norm(nrm)
            side = lambda x: ((x - b) * nrm).sum(-1) * np.where(x[:, 1] < a[1] + 100, 1, np.nan)     # noqa: E731
            lim = np.stack([side(p[1]) + 120 - 60, side(p[2]) - 115, side(p[3]) - 115])
            gap = np.minimum(gap, np.nanmin(np.where(np.isnan(lim), 1e9, lim), axis=0))
        c = 50 * lim_over + 20 * np.clip(CLEAR - gap, 0, None) + 0.5 * deg[:, 2].clip(0) + 0.1 * np.abs(neck) + 0.1 * knee.clip(0)
        if anchor is not None:
            c += 5 * np.clip(np.linalg.norm(p[2] - np.array(anchor), axis=1) - 40, 0, None)
        else:                                                   # body weight near the feet, as far as a hand-hold allows
            com = 0.6 * (p[2] + p[3]) / 2 + 0.25 * p[2] + 0.15 * p[1]
            c += 1.0 * np.clip(np.abs(com[:, 0] - foot[0]) - 300, 0, None)
            if over is not None:                               # nothing to hold: balance must stay over the step
                c += 10 * (np.clip(over[0] - com[:, 0], 0, None) + np.clip(com[:, 0] - over[1], 0, None))
        if hands is not None:
            c += 3 * np.clip(np.linalg.norm(p[3] - np.array(hands), axis=1) - 0.40 * h, 0, None)
        return c, gap, lim_over, p

    D = draw(n)
    for s in (1.0, 0.5, 0.2, 0.08, 0.03):
        c, *_ = cost(D)
        keep = D[np.argsort(c)[:40]]
        D = np.vstack([keep, draw(n // 4, keep[rng.integers(0, 40, n // 4)], s)])
    c, gap, lim_over, p = cost(D)
    i = int(np.argmin(c))
    reach = 0.0 if hands is None else float(np.linalg.norm(p[3][i] - np.array(hands)) / (0.40 * h))
    anc = 0.0 if anchor is None else float(np.linalg.norm(p[2][i] - np.array(anchor)))
    return {"deg": [round(float(x)) for x in D[i]], "clear_mm": round(float(gap[i])), "limit_over_deg": round(float(lim_over[i]), 1),
            "trunk_lean_deg": round(float(D[i][2])),
            "head_height_pct": round(100 * float(max(p[4][i][1] + 120, p[3][i][1]) - foot[1]) / h), "points": [[round(float(v)) for v in q[i]] for q in p],
            "com": round(float((0.6 * (p[2][i] + p[3][i]) / 2 + 0.25 * p[2][i] + 0.15 * p[1][i])[0])), "ok": bool(gap[i] >= 0 and lim_over[i] < 1 and reach <= 1.03 and anc < 90)}


# ------------------------------------------------------------------------------------------------ front entry
def entry(theta, h, rng):
    d = DROP
    ax = (390, 3990)
    pane = [(764, 2866), (766, 2910), (742, 2780 + 160), (822, 3350), (582, 3800), (291, 4015)]
    pane = sorted(pane, key=lambda p: p[1])
    can = [rot(p, ax, theta) for p in pane]
    can = [(f, z - d) for f, z in can]
    inner = [(660, 2866), (730, 3350), (505, 3790), (236, 3975)]                # inside face: the modelled glazing is 70-100 mm thick
    can = can + [(f, z - d) for f, z in (rot(p, ax, theta) for p in reversed(inner))]
    brow = [(400, 4088 - d), (300, 4015 - d), (170, 4020 - d), (-460, 4020 - d), (-560, 3790 - d)]          # header, cockpit ceiling, rear wall
    sill = [(420, 2420 - d), (730, 2780 - d), (742, 2866 - d)]
    chin = [(472, 2425 - d), (789, 2836 - d)]
    seat = [(160, 2690 + 150 - 160 - d), (-210, 2690 + 150 - 160 - d)]
    back = [(-200, 2840 - d), (-200, 3690 - d)]
    lad_t, lad_f = (815, 2850 - d), (1365, 25)
    shell = polyline(can, 12) + polyline(brow, 12) + polyline(sill, 15) + polyline(chin, 20)
    n = math.ceil((2866 - d) / 380)
    steps = []
    grab = (905, 3220 - d)                                     # middle of the grab handle beside the canopy
    steps.append(("ground, at the ladder", (1365 + 330, 0), shell, None, None, -1, 60, None))
    for i in range(1, n):
        z = (2866 - d) * i / n
        f = lad_f[0] + (lad_t[0] - lad_f[0]) * (z - lad_f[1]) / (lad_t[1] - lad_f[1])
        steps.append((f"ladder tread {i} ({z:.0f} mm up)", (f + 60, z), shell, None, grab if z + 0.8 * h > grab[1] - 500 else None, -1, 60, (lad_t, lad_f)))
    steps.append(("stepping in, feet on the cockpit floor", (345, 2500 - d), polyline(can, 12) + polyline(brow, 12) + polyline(back, 20) + polyline(sill, 15), None, None, -1, 125, None))
    steps.append(("turning to face forward inside", (345, 2500 - d), polyline(can, 12) + polyline(brow, 12) + polyline(back, 20) + polyline(sill, 15), None, None, 1, 125, None))
    steps.append(("seated", (385, 2520 - d), polyline(can, 12) + polyline(brow, 12) + polyline([(-160, 2900 - d), (-165, 3690 - d)], 0), (0, 2925 - d), None, 1, 130, None))
    return [(name, search(h, foot, obs, fc, rng, anchor=a, hands=g, knee_max=km, plane=pl, shin=name.startswith(("stepping", "turn")))) for name, foot, obs, a, g, fc, km, pl in steps]


# -------------------------------------------------------------------------------------- emergency exit (standing suit)
def escape(phi, h, rng):
    """Section through the right-hand hatch, axis = outward from the centreline. The suit stands, no power."""
    hinge = (615, 3850)
    panel = [(702, 3130), (705, 3400), (625, 3840)]
    panel += [(x - 95, z) for x, z in reversed(panel)]                          # modelled glazing and frame thickness
    hatch = [rot(p, hinge, phi) for p in panel]
    ceiling = [(612, 3830), (622, 3850), (435, 4088)]
    obs = polyline(hatch, 12) + polyline(ceiling, 12) + polyline([(640, 2780), (702, 3130), (690, 3130), (1100, 3130)], 0)
    best = None
    for foot_x in (850, 950, 1030):
        for face in (1, -1):
            x = search(h, (foot_x, 3130), obs[:-1], face, rng, n=20000, over=(740, 1060))
            x["ok"] = x["ok"] and 735 <= x["com"] <= 1065
            if best is None or (x["ok"], x["clear_mm"]) > (best["ok"], best["clear_mm"]):
                best = x
    return [("squatting on the shoulder step under the hatch", best)]


def main():
    rng = np.random.default_rng(6)
    res = {"note": "Synthetic posture search on concept geometry; no evidence credit.", "entry": {}, "escape": {}}
    for who, h in PEOPLE.items():
        for th in (60, 75, 85, 90, 95, 100):
            r = entry(th, h, rng)
            res["entry"][f"{who} canopy {th}"] = r
            txt = lambda n, x: f"{n.split(chr(40))[0].strip()} {x['head_height_pct']}%" + ("" if x["ok"] else " BLOCKED")     # noqa: E731
            print(f"ENTRY {who} canopy {th}: head height as % of stature: " + "; ".join(txt(n, x) for n, x in r))
        for ph in (75, 90, 100, 110, 120, 130):
            r = escape(ph, h, rng)
            res["escape"][f"{who} hatch {ph}"] = r
            print(f"ESCAPE {who} hatch {ph}: " + "; ".join(txt(n, x) for n, x in r))
    (HERE / "boarding.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
