"""Record body motion for the CL-06C animations: the project's walker and kneel runs (imported, not modified), 3.8 t project case
with the new power pack. Synthetic, no evidence credit. Usage: python record.py <repo> [run ...]   (named runs only: the others in motion.json are kept)"""
import json, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
HERE = Path(__file__).parent
sys.dont_write_bytecode = True
sys.path[:0] = [sys.argv[1], str(HERE.parent / "power-pack")]
FIX = dict(crouch=.1, dqcap=6.)                                # hips 10 cm lower, joint speed limited to 6 rad/s
RUNS = {"flat": dict(terrain="flat"), "up20": dict(terrain="up20"), "ledges": dict(terrain="ledges"), "ledges_fixed": dict(terrain="ledges", **FIX),
        "cross20_fixed": dict(terrain="cross20", **FIX), "up20_fixed": dict(terrain="up20", **FIX), "flat_fixed": dict(terrain="flat", **FIX), "kneel": None}
# the research session's balance layer (power-pack/reactive.py) with the settings of its final check; random rubble grounds 2000... as there
NEW = dict(**FIX, steady=dict(flat=.3), react={}, short=True, cycles=6)
RUNS |= {"cross20": dict(terrain="cross20"), "cross20_loaded": dict(terrain="cross20", loaded=True),
         "cross20_new": dict(terrain="cross20", **NEW), "cross20_loaded_new": dict(terrain="cross20", loaded=True, **NEW)}
for g in (2000, 2001, 2002):
    RUNS[f"rubble{g}"] = dict(terrain="rubble", amp=.12, seed=g)
    RUNS[f"rubble{g}_new"] = dict(terrain="rubble", amp=.12, seed=g, **NEW)


def job(k):
    import mujoco, cross_slope as C
    T, W = C.T, C.W
    if RUNS[k] is None:
        log, n, p0 = [], [0], W.params
        def step(m, d):
            if n[0] % int(round(.04 / m.opt.timestep)) == 0:
                log.append([float(v) for b in T.BODIES for v in (*d.body(b).xpos, *d.body(b).xquat)])
            n[0] += 1
            C.STEP(m, d)
        W.params, W.ORIG_STEP = (lambda c: C.params(c) if False else new(c)), step
        def new(c):
            W.params = p0
            try: return C.params(c)
            finally: W.params = new
        W.params = new
        r = W.kneel("roof")
        r.pop("trace")
    elif "react" in RUNS[k]:                                                   # no frames option there: log from the physics step
        log, n, step0 = [], [0], C.STEP
        def step(m, d):
            if n[0] % int(round(.04 / m.opt.timestep)) == 0:
                log.append([float(v) for b in T.BODIES for v in (*d.body(b).xpos, *d.body(b).xquat)])
            n[0] += 1
            step0(m, d)
        C.STEP = step
        try: r = C.run(**{"case": "roof", "loaded": False, **RUNS[k]})[0]
        finally: C.STEP = step0
    else:
        sim = T.simulate
        T.simulate = lambda *a: sim(*a, frames=True)
        r = C.run(**{"case": "roof", "loaded": False, **RUNS[k]})[0]
        T.simulate = sim
        log = r.pop("frames")
    return k, r, np.round(np.array(log)[:, :49], 5).tolist()


if __name__ == "__main__":
    import mujoco, cross_slope as C
    p = C.params("roof"); T = C.T
    t = next(x for x in p["course"]["terrains"] if x["key"] == "flat")
    m = T.build(p, T.Ground(t, 1.), (-3., 3.), None); d = mujoco.MjData(m)
    d.qpos[:7] = [0, 0, 2.337, 1, 0, 0, 0]; d.qpos[7:] = 0; mujoco.mj_kinematics(m, d)
    out = {"note": "Synthetic, no evidence credit. 25 frames/s; per body x forward, y left, z up (m) and quaternion", "bodies": T.BODIES,
           "rest": {b: d.body(b).xpos.tolist() for b in T.BODIES}, "terrains": {x["key"]: x for x in p["course"]["terrains"]}, "runs": {}}
    only = sys.argv[2:] or list(RUNS)
    if sys.argv[2:]: out["runs"] = json.loads((HERE / "motion.json").read_text())["runs"]
    with ProcessPoolExecutor(8) as ex:
        for k, r, f in ex.map(job, only):
            out["runs"][k] = {"result": r, "frames": f}
            print(k, len(f), {a: r.get(a) for a in ("walked", "fall", "tilt_max_deg", "completed", "hip_low_m", "weight_kn", "walked_m")})
    print(out["rest"])
    (HERE / "motion.json").write_text(json.dumps(out, default=float))
