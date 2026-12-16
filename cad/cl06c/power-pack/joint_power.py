"""Joint power in the CL-06C walking and kneeling simulation (cl06c-sim/walk.py, imported and not modified).

Synthetic, no evidence credit. Records joint torque x joint speed at every physics step and reduces it to what a
power pack must deliver. Needs the project repo and mujoco; usage:
  python joint_power.py <Project-Susanoo checkout>      -> joint_power.json next to this file
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
sys.dont_write_bytecode = True
sys.path[:0] = [sys.argv[1] if len(sys.argv) > 1 else "", str(HERE.parent / "cl06c-sim")]


def smooth(p, dt, w):
    n = max(1, int(round(w / dt)))
    return np.convolve(p, np.ones(n) / n, "same")


def reduce(T, tau, om, lim, dt):
    """Everything in kW. mech = torque x speed. 'valve' = oil drawn at full supply pressure by cylinders sized for the
    torque limit, whatever the load: the classic penalty of valve-controlled, constant-pressure hydraulics."""
    p = tau * om / 1000
    net = p.sum(1)
    pos, neg = np.clip(p, 0, None).sum(1), -np.clip(p, None, 0).sum(1)
    valve = (np.abs(om) * lim / 1000).sum(1)
    pk = lambda q, w: round(float(smooth(q, dt, w).max()), 1)                                        # noqa: E731
    return {"seconds": round(len(p) * dt, 2), "net_mean": round(float(net.mean()), 2), "motoring_mean": round(float(pos.mean()), 2),
            "braking_mean": round(float(neg.mean()), 2), "motoring_peak_1s": pk(pos, 1.0), "motoring_peak_200ms": pk(pos, 0.2),
            "motoring_peak_50ms": pk(pos, 0.05), "braking_peak_200ms": pk(neg, 0.2), "valve_mean": round(float(valve.mean()), 1),
            "valve_peak_200ms": pk(valve, 0.2),
            "by_joint_motoring_mean": [round(float(v), 2) for v in (np.clip(p, 0, None).mean(0)[:5] + np.clip(p, 0, None).mean(0)[5:])],
            "speed_p99_rad_s": [round(float(v), 2) for v in np.percentile(np.abs(om), 99, 0)[:5]]}


def job(j):
    import mujoco
    import walk as W
    T = W.T
    rec = []

    def step(m, d):
        W_ORIG(m, d)
        rec.append((d.time, d.qfrc_actuator[6:].copy(), d.qvel[6:].copy()))
    W_ORIG = W.ORIG_STEP
    kind, case, key, loaded = j
    p = W.params(case)
    lim = np.array([p["tau"][n] for _ in T.SIDES for n in T.JNAMES])
    if kind == "walk":
        t = next(x for x in p["course"]["terrains"] if x["key"] == key)
        if T.skipped(t, T.gait_of(p, loaded)):
            return None
        mujoco.mj_step = step
        r = T.simulate(p, t, loaded)
        ok, a, b = r["walked"], p["cfg"]["stand_s"], p["cfg"]["stand_s"] + p["cfg"]["cycles"] * p["T"]
        stride = T.gait_of(p, loaded)["stride"]
        phases = {"walk": (a, b)}
    else:
        W.ORIG_STEP = step
        r = W.kneel(case)
        ok, stride = r["completed"], 0
        phases = {"down": (1, 7), "hold": (9, 20), "up": (21, 27)}
    t = np.array([x[0] for x in rec])
    tau, om = np.array([x[1] for x in rec]), np.array([x[2] for x in rec])
    dt = t[1] - t[0]
    out = {"kind": kind, "case": case, "terrain": key, "loaded": loaded, "completed": bool(ok), "speed_m_s": round(stride / p["T"], 2)}
    if ok:
        for n, (a, b) in phases.items():
            s = (t >= a) & (t < b)
            out[n] = reduce(t[s], tau[s], om[s], lim, dt)
    return out


if __name__ == "__main__":
    keys = ["flat", "up5", "up10", "up15", "up20", "down10", "down20", "cross10", "cross20", "ledges", "rubble"]
    jobs = [("walk", c, k, l) for c in ("roof", "light") for l in (False, True) for k in keys]
    jobs += [("kneel", c, "", False) for c in ("roof", "light")]
    with ProcessPoolExecutor(6) as ex:
        res = [r for r in ex.map(job, jobs) if r]
    (HERE / "joint_power.json").write_text(json.dumps({"note": "Synthetic, no evidence credit. kW.", "runs": res}, indent=1))
    for r in res:
        for ph in ("walk", "down", "hold", "up"):
            if ph in r:
                q = r[ph]
                print(f"{r['case']:6}{'load' if r['loaded'] else '    '} {r['terrain'] or 'kneel':8}{ph:5} net {q['net_mean']:6} mot {q['motoring_mean']:6} brk {q['braking_mean']:6} pk1s {q['motoring_peak_1s']:6} pk.2 {q['motoring_peak_200ms']:6} pk.05 {q['motoring_peak_50ms']:7} valve {q['valve_mean']:6} {q['valve_peak_200ms']:6} joints {q['by_joint_motoring_mean']} {q['speed_p99_rad_s']}")
        if not r["completed"]:
            print(r["case"], r["loaded"], r["terrain"], "FELL")
