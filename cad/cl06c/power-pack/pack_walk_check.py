"""Does the walker still walk and kneel with the new pack's mass? Same model and controller as cl06c-sim/walk.py (imported, not
modified), old pack mass replaced by the new one as point masses. Synthetic, no evidence credit. Usage as joint_power.py."""
import json, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
HERE = Path(__file__).parent
sys.dont_write_bytecode = True
sys.path[:0] = [sys.argv[1], str(HERE.parent / "cl06c-sim")]
L = json.loads((HERE / "layout.json").read_text())


def job(j):
    import walk as W
    kind, case, key, loaded, new = j
    P = W.__dict__.setdefault("_params", W.params)                     # workers are reused: always start from the original
    def params(c):
        p = P(c)
        if new:
            mp, f, z = L["cases"]["4.6 t project" if c == "roof" else "2.3 t CAD"]["old_pack"]
            M, x, fn, zn = L["new_pack"]
            t = p["links"]["links"]["torso"]
            W.add_point(t, -mp, np.array([f, 0, z]) / 1000)
            W.add_point(t, M, np.array([fn, x, zn]) / 1000)
        return p
    W.params = params
    if kind == "kneel":
        r = W.kneel(case)
        return [*j, r["completed"], r["tilt_max_deg"], r["torque_use"], r["pressure_margin_to_foot_edge_m"], r["weight_kn"]]
    p = params(case)
    t = next(x for x in p["course"]["terrains"] if x["key"] == key)
    r = W.T.simulate(p, t, loaded)
    return [*j, r["walked"], r["tilt_max_deg"], r["torque_use"], r["fall"], r["weight_kn"]]


if __name__ == "__main__":
    J = [("walk", c, k, l, n) for c in ("roof", "light") for l in (False, True) for k in ("flat", "up10", "up20", "down10", "down20", "cross10", "cross20") for n in (False, True)]
    J += [("kneel", c, "", False, n) for c in ("roof", "light") for n in (False, True)]
    with ProcessPoolExecutor(6) as ex:
        R = list(ex.map(job, J))
    (HERE / "pack_walk_check.json").write_text(json.dumps({"note": "Synthetic, no evidence credit. [kind, case, terrain, loaded, new pack, completed, tilt deg, torque use, fall or margin, weight kN]", "runs": R}, indent=0))
    for r in R:
        print(*r)
