"""CL-06C walking and kneeling in MuJoCo, on the project's own level-2 walker (sim/mujoco/terrain.py), not modified.

Synthetic, no evidence credit. Usage (repo copy on PYTHONPATH): python walk.py

Mass cases:
  roof     CL-05's link masses (4.6 t) with the drone and dock moved from the rear pack to the CL-06C roof bay
  rear     the same without the move (the repo's own model), for comparison
  light    CL-06C's own placeholder masses from the CAD (2.3 t) plus the roof drone and dock
The retained drone is followed at its dock point every physics step, so the latch load it sees is recorded too.
"""
import copy
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import mujoco
import numpy as np

import sim.mujoco.terrain as T

HERE = Path(__file__).parent
G = 9.81
DOCK_KG, UAV_KG = 25.0, 1.85                    # dock mass is an estimate (13 kg plate, charger, latches, guide walls)
ROOF = np.array([-0.085, 0.0, 4.10])
REAR = np.array([-1.33, 0.0, 4.09])
UAV_CG = 0.095                                  # drone centre of mass above the deck, m
ORIG_STEP = mujoco.mj_step


def add_point(link, kg, at):
    """Combine a point mass (negative removes it) with a link."""
    m0, c0, I0 = link["mass_kg"], np.array(link["com_m"], float), np.array(link["inertia_kgm2"], float)
    m = m0 + kg
    c = (m0 * c0 + kg * at) / m
    sh = lambda mm, r: mm * (r @ r * np.eye(3) - np.outer(r, r))                # noqa: E731
    link.update(mass_kg=m, com_m=c.tolist(), inertia_kgm2=(I0 + sh(m0, c0 - c) + sh(kg, at - c)).tolist())


def params(case):
    p = T.load_params()
    L = p["links"]["links"]
    if case == "roof":
        add_point(L["torso"], -(DOCK_KG + UAV_KG), REAR)
        add_point(L["torso"], DOCK_KG + UAV_KG, ROOF)
    elif case.startswith("light"):
        # [mass, com forward, left, up, pitch, roll, yaw inertia] printed by susanoo_cl06c.fs, standing
        rows = {"torso": [1563.356, 0.027, 0, 2.889, 1112.252, 1172.681, 1101.602], "thigh": [188.361, -0.196, 0.578, 1.937, 32.758, 27.646, 11.756],
                "shank": [98.373, -0.239, 0.594, 1.077, 14.039, 8.822, 7.089], "foot": [103.067, 0.113, 0.6, 0.22, 9.754, 4.706, 7.559]}
        for name, (kg, f, y, z, ip, ir, iw) in rows.items():
            for side, s in (("", 1),) if name == "torso" else (("_left", 1), ("_right", -1)):
                L[name + side].update(mass_kg=kg, com_m=[f, s * y, z], inertia_kgm2=[[ir, 0, 0], [0, ip, 0], [0, 0, iw]])
        add_point(L["torso"], DOCK_KG + UAV_KG, ROOF)
    if case == "light-tuned":                                                  # the drafted gains were set for 4.6 t
        k = p_mass(p) / 4586.5
        for g in ("kp", "kd", "kt", "kdt"):
            p["cfg"]["gains"][g] *= k
    return p


def p_mass(p):
    return sum(v["mass_kg"] for v in p["links"]["links"].values())


class Dock:
    """Velocity of the docked drone's centre of mass, every physics step."""

    def __init__(self, at):
        self.r, self.v, self.up, self.dt = at + [0, 0, UAV_CG] - np.array([0, 0, 2.337]), [], [], None

    def __call__(self, m, d):
        ORIG_STEP(m, d)
        R = np.zeros(9)
        mujoco.mju_quat2Mat(R, d.qpos[3:7])
        R = R.reshape(3, 3)
        self.v.append(d.qvel[:3] + R @ np.cross(d.qvel[3:6], self.r))
        self.up.append(R[:, 2].copy())
        self.dt = m.opt.timestep

    def loads(self, until_s):
        """Specific force at the drone in g: total, pulling up off the deck, and sideways (10 ms average)."""
        v = np.array(self.v)[: int(until_s / self.dt)]
        u = np.array(self.up)[: len(v)]
        k = max(1, int(round(0.01 / self.dt)))
        a = (v[k:] - v[:-k]) / (k * self.dt) + [0, 0, G]
        u = u[k:]
        n = (a * u).sum(1)
        side = np.linalg.norm(a - n[:, None] * u, axis=1)
        skip = int(0.5 / self.dt)                                              # settling onto the ground at the start
        n, side = n[skip:], side[skip:]
        return {"press_max_g": round(float(n.max() / G), 2), "press_min_g": round(float(n.min() / G), 2), "side_max_g": round(float(side.max() / G), 2)}


def walk_one(job):
    case, key, loaded = job
    p = params(case)
    t = next(x for x in p["course"]["terrains"] if x["key"] == key)
    if T.skipped(t, T.gait_of(p, loaded)):
        return {"case": case, "terrain": key, "loaded": loaded, "skipped": True}
    dock = Dock(REAR if case == "rear" else ROOF)
    mujoco.mj_step = dock
    try:
        r = T.simulate(p, t, loaded, frames=(case == "roof" and not loaded))
    finally:
        mujoco.mj_step = ORIG_STEP
    if not r["walked"] and case != "rear":
        r["attribution"] = T.attribute(p, t, loaded)
    r["dock"] = dock.loads(r["fall"]["t"] if r["fall"] else 1e9)
    return {"case": case, "terrain": key, "loaded": loaded, **r}


# ------------------------------------------------------------------------------------------------ kneel and stand
def kneel(case, down_s=6.0, hold_s=14.0, hip_low=0.95, climber=100.0, tau_scale=1.0, kneel_load=None):
    """Feet planted, hips from standing to hip_low, hold while a person climbs the front ladder, stand up again."""
    p = params(case)
    L = p["leg"]
    ik = T.IK(p)
    g = T.Ground({"kind": "plane"}, 1.0)
    xml, h = T.mjcf(p, g, (-3, 3), 4.0)
    xml = xml.replace('range="-1.8 1.8"', 'range="-2.4 2.4"')                  # the kneel folds the knee past the walk's range
    m = mujoco.MjModel.from_xml_string(xml)
    m.hfield_data[:] = h.ravel()
    d = mujoco.MjData(m)
    x0, x1, yo, _ = T.foot_box(p)
    ax, hw = L["ankle_forward"], L["hip_half_width"]
    mid = ax + (x0 + x1) / 2                                                   # middle of the feet
    Mtot = float(sum(m.body_mass))
    lim = np.array([p["tau"][j] for _ in T.SIDES for j in T.JNAMES])
    m.actuator_ctrlrange[:] = np.c_[-lim, lim] * tau_scale
    names = lambda k, n: mujoco.mj_name2id(m, k, n)                            # noqa: E731
    site = {s: names(mujoco.mjtObj.mjOBJ_SITE, f"sole_{s}") for s in T.SIDES}
    foot = {s: names(mujoco.mjtObj.mjOBJ_BODY, f"foot_{s}") for s in T.SIDES}
    mj = lambda s: s ** 3 * (10 - 15 * s + 6 * s * s)                          # noqa: E731
    total = 1.0 + down_s + hold_s + down_s + 1.0

    def hip(t):
        a, b = 1.0, 1.0 + down_s
        c, e = b + hold_s, b + hold_s + down_s
        u = mj((t - a) / down_s) if a < t < b else 1.0 if b <= t <= c else 1 - mj((t - c) / down_s) if c < t < e else 0.0
        return 2.337 - 0.03 + u * (hip_low - 2.337 + 0.03)

    def person(t):
        """(force on the suit N, where it acts): the climber walks in from the ladder foot to the seat during the hold.
        The whole weight is put on the suit, although the ladder's foot would carry part of it."""
        s = (t - (2.0 + down_s)) / (hold_s - 2.0)
        if s <= 0:
            return 0.0, np.zeros(3)
        s = min(1.0, s)
        return climber * G, np.array([1.365 + (0.07 - 1.365) * s, 0.15, 0.0])

    tmp = mujoco.MjData(m)

    def pose(z, extra):
        """Joint angles with a level torso whose fore-aft position puts the combined weight over the target point."""
        x = 0.0
        for _ in range(8):
            q = [a for s in T.SIDES for a in ik.leg(s, np.array([x, 0, z]), np.array([ax, T.SIDES[s] * hw, 0.0]), 0.0, 0.0)]
            tmp.qpos[:3], tmp.qpos[3:7], tmp.qpos[7:] = [x, 0, z], [1, 0, 0, 0], q
            mujoco.mj_kinematics(m, tmp)
            mujoco.mj_comPos(m, tmp)
            x += target - tmp.subtree_com[1][0]
        return np.array(q), x

    target = mid
    dt = 0.01
    ts = np.arange(0, total, dt)
    Q, X = zip(*[pose(hip(t), None) for t in ts])
    Q, X = np.array(Q), np.array(X)
    dQ = np.gradient(Q, dt, axis=0)
    d.qpos[:3], d.qpos[3:7], d.qpos[7:] = [X[0], 0, hip(0)], [1, 0, 0, 0], Q[0]
    mujoco.mj_forward(m, d)
    gain = p["cfg"]["gains"]
    use, tilt, marg, fall, jac, drift = np.zeros(10), 0.0, 9.0, None, np.zeros((3, m.nv)), 0.0
    nsub = int(round(dt / m.opt.timestep))
    rows = []
    for i, t in enumerate(ts):
        F, at = person(t)
        for _ in range(nsub):
            d.xfrc_applied[1] = 0
            if F:
                r = np.array([at[0], at[1], 1.0]) - d.xipos[1]
                f = np.array([0, 0, -F])
                d.xfrc_applied[1, :3], d.xfrc_applied[1, 3:] = f, np.cross(r, f)
            u = gain["kp"] * (Q[i] - d.qpos[7:]) + gain["kd"] * (dQ[i] - d.qvel[6:]) + d.qfrc_bias[6:]
            cx, cy = d.subtree_com[1][:2]
            W = Mtot * G + F
            px, py = (Mtot * G * cx + F * at[0]) / W, (Mtot * G * cy + F * at[1]) / W
            for s in T.SIDES:
                share = float(np.clip(0.5 + T.SIDES[s] * py / (2 * hw), 0, 1))
                pt = np.array([px, d.site_xpos[site[s]][1], 0.0])
                mujoco.mj_jac(m, d, jac, None, pt, foot[s])
                u -= jac[:, 6:].T @ np.array([0, 0, share * W])
            roll, pitch = T._rp(d.qpos[3:7])
            for k in range(2):
                u[5 * k] += (gain["kt"] * roll + gain["kdt"] * d.qvel[3]) / 2
                u[5 * k + 1] += (gain["kt"] * pitch + gain["kdt"] * d.qvel[4]) / 2
            d.ctrl[:] = np.clip(u, -lim * tau_scale, lim * tau_scale)
            ORIG_STEP(m, d)
        use = np.maximum(use, np.abs(d.ctrl) / lim)
        roll, pitch = T._rp(d.qpos[3:7])
        tilt = max(tilt, abs(roll), abs(pitch))
        num = den = 0.0
        for c in range(d.ncon):
            f6 = np.zeros(6)
            mujoco.mj_contactForce(m, d, c, f6)
            num += f6[0] * d.contact[c].pos[0]
            den += f6[0]
        cop = num / den if den > 1 else float("nan")
        if t > 0.5 and den > 1:
            marg = min(marg, cop - (ax + x0), (ax + x1) - cop)
        drift = max(drift, abs(d.xpos[foot["left"]][0] - ax))
        rows.append([round(float(t), 2), round(float(d.qpos[2]), 3), round(float(cop), 3), *(round(float(v) / 1000, 2) for v in d.ctrl[[1, 2, 3]]), round(math.degrees(pitch), 2)])
        if fall is None and (max(abs(roll), abs(pitch)) > 0.5 or d.qpos[2] < hip(t) - 0.4):
            fall = round(float(t), 2)
            break
    g3 = {"hip": [0, 1, 5, 6], "knee": [2, 7], "ankle": [3, 4, 8, 9]}
    low = min(r[1] for r in rows)
    return {"case": case, "completed": fall is None, "fall_s": fall, "weight_kn": round(Mtot * G / 1000, 1), "hip_low_m": low, "hip_shift_at_kneel_m": round(float(X[len(X) // 2]), 3), "tilt_max_deg": round(math.degrees(tilt), 2),
            "pressure_margin_to_foot_edge_m": round(float(marg), 3), "foot_slide_m": round(drift, 3),
            "torque_use": {k: round(float(max(use[i] for i in v)), 2) for k, v in g3.items()}, "climber_kg": climber, "trace": rows[::10]}


def job(j):
    return walk_one(j[1]) if j[0] == "walk" else kneel(**j[1])


def main():
    keys = [t["key"] for t in T.load_params()["course"]["terrains"]]
    jobs = [("walk", (c, k, l)) for c in ("roof", "rear", "light", "light-tuned") for l in (False, True) for k in keys]
    jobs += [("kneel", {"case": c}) for c in ("roof", "light")] + [("kneel", {"case": c, "climber": 0.0}) for c in ("roof", "light")]
    with ProcessPoolExecutor(10) as ex:
        res = list(ex.map(job, jobs))
    walks, kn = [r for r in res if "terrain" in r], [r for r in res if "terrain" not in r]
    frames = {f"{r['terrain']}": r.pop("frames") for r in walks if "frames" in r}
    (HERE / "walk.json").write_text(json.dumps({"note": "Synthetic, no evidence credit.", "walks": walks, "kneel": kn}, indent=1))
    (HERE / "walk_frames.json").write_text(json.dumps(frames))
    for r in walks:
        if "skipped" in r:
            continue
        print(f"{r['case']:12s}{'load' if r['loaded'] else '    '} {r['terrain']:8s} {'walked' if r['walked'] else 'FELL ' + str(r['fall'])} tilt {r['tilt_max_deg']} slip {r['slip_max_m']} "
              f"torque {r['torque_use']} dock {r['dock']} {r.get('attribution', {}).get('note', '')}")
    for r in kn:
        print({k: v for k, v in r.items() if k != "trace"})


if __name__ == "__main__":
    sys.exit(main())
