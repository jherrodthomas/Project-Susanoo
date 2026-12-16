"""Why does the walker fall on the 20 deg cross-slope? Runs the project's walker (sim/mujoco/terrain.py, imported, not modified)
through wrappers: logs a run step by step, and changes one thing at a time. Synthetic, no evidence credit.
Usage (as joint_power.py): python cross_slope.py <repo> trace | sweep | rates | why | cause | rough | both | limits | rubble | fixed rough|all | final | sensors"""
import json, math, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
HERE = Path(__file__).parent
sys.dont_write_bytecode = True
sys.path[:0] = [sys.argv[1], str(HERE.parent / "cl06c-sim")]
L = json.loads((HERE / "layout.json").read_text())
import mujoco                                                                   # noqa: E402
import walk as W                                                                # noqa: E402
T = W.T
REF, STEP, RP = T.reference, mujoco.mj_step, T._rp


def params(case, pack=1.0, df=0.0, dm=0.0, **k):
    """pack: 0 old pack, 1 new, between = blend. df, dm: shift the torso's centre of mass forward (m), add torso mass (kg)."""
    p = W.params(case)
    t = p["links"]["links"]["torso"]
    mp, f, z = L["cases"]["4.6 t project" if case == "roof" else "2.3 t CAD"]["old_pack"]
    M, x, fn, zn = L["new_pack"]
    if pack:
        W.add_point(t, -mp * pack, np.array([f, 0, z]) / 1000)
        W.add_point(t, M * pack, np.array([fn, x, zn]) / 1000)
    t["com_m"][0] += df
    if dm:
        W.add_point(t, dm, np.array(t["com_m"]))
    return p


def run(case, loaded, terrain="cross20", trace=False, crouch=0.0, tau=1.0, mu=None, dt=None, jrange=False, gains=None, cfg=None, roll=None, reach=False, dqcap=None, zff=False, lift=0.0, amp=None, steady=None, seed=None, err=0.0, react=None, short=False, slow=1.0, duty=None, stride=None, cycles=None, period=None, **k):
    p = params(case, **k)
    p["walk"]["crouch"] += crouch
    p["walk"]["lift"] += lift; p["walk"]["loaded"]["lift"] += lift
    if mu: p["mu"] = mu
    if short: p["walk"].update({k_: v for k_, v in p["walk"]["loaded"].items()})          # the loaded walk's shorter, lower steps
    if dt: p["dt"] = dt
    p["T"] *= slow
    if stride: p["walk"]["stride"] = p["walk"]["loaded"]["stride"] = stride
    p["cfg"] = {**p["cfg"], **(cfg or {}), **({"cycles": cycles} if cycles else {})}
    if duty: p["walk"]["duty"] = p["walk"]["loaded"]["duty"] = duty
    for g, v in (gains or {}).items(): p["cfg"]["gains"][g] *= v
    t = dict(next(x for x in p["course"]["terrains"] if x["key"] == terrain))
    if roll is not None: t["roll_deg"] = roll
    if amp: t["amp_m"] = amp
    if period: t["period"] = period                                            # keep the course's own bump spacing when the stride changes
    box, log, leg0, xml0, hz0 = {}, [], T.IK.leg, T.mjcf, T.Gait.hip_z

    def ref(*a):
        box["r"] = REF(*a)
        for _ in range(3 if reach else 0):                                      # lower the hips only where a leg would overreach
            r, drop0 = box["r"], box.get("drop")
            need = np.zeros(len(r["t"]))
            for s in T.SIDES:
                for i, f in enumerate(x[s] for x in r["feet"]):
                    up = T.rot_y(f[3]) @ T.rot_x(f[4]) @ np.array([0, 0, a[0]["leg"]["ankle_height"]])
                    d = np.array(f[:3]) + up - r["torso"][i] - [0, T.SIDES[s] * a[0]["leg"]["hip_half_width"], 0]
                    R = reach * (a[0]["leg"]["thigh"] + a[0]["leg"]["shank"])
                    need[i] = max(need[i], -d[2] - math.sqrt(max(0, R * R - d[0] ** 2 - d[1] ** 2)))
            if need.max() < 1e-3: break
            n = 15
            wide = np.array([need[max(0, i - n):i + n + 1].max() for i in range(len(need))])
            k = np.hanning(2 * n + 1); k /= k.sum()
            drop = np.convolve(np.pad(wide, n, mode="edge"), k, "valid")
            ph = r["phi"]
            U = np.unique(ph); D = np.array([drop[ph == u].max() for u in U])
            box["drop"] = D if drop0 is None else drop0 + D
            T.Gait.hip_z = lambda self, phi, hip0: hz0(self, phi, hip0) - float(np.interp(phi, U, box["drop"]))
            box["plan"] = []
            box["r"] = REF(*a)
        r = box["r"]
        on = (r["phi"] > 0) & (r["phi"] < r["phi"].max())
        az = np.gradient(np.gradient(r["torso"][:, 2], r["dt"]), r["dt"])
        dq = np.abs(np.gradient(r["q"], r["dt"], axis=0))
        box["hip_acc"], box["knee_rate"] = float(np.abs(az[on]).max()), float(dq[on][:, [2, 7]].max())
        box["dip"] = float(np.ptp(r["torso"][on, 2]))
        if zff:                                                                 # feed the planned vertical hip motion forward
            k = np.hanning(9); k /= k.sum()
            azs = np.convolve(np.pad(az, 4, mode="edge"), k, "valid")
            r["share"] = [{s: w * float(np.clip(1 + azs[i] / 9.81, .3, 2)) for s, w in x.items()} for i, x in enumerate(r["share"])]
        return r

    class NP:                                                                   # numpy with a cap on the joint-speed command
        def __getattr__(self, n): return getattr(np, n)
        def gradient(self, x, *a, **kw):
            g = np.gradient(x, *a, **kw)
            return np.clip(g, -dqcap, dqcap) if getattr(x, "ndim", 0) == 2 and x.shape[1] == 10 else g

    def leg(self, side, torso, sole, ry, rx, R=None):                          # leg length the target asks for / what the leg has
        Rm = np.eye(3) if R is None else R
        d = Rm.T @ (sole - torso - Rm @ np.array([0, T.SIDES[side] * self.hw, 0])) + Rm.T @ T.rot_y(ry) @ T.rot_x(rx) @ np.array([0, 0, self.ah])
        box.setdefault("ext", {})[side] = float(np.linalg.norm(d) / (self.L1 + self.L2))
        if R is None: box.setdefault("plan", []).append(box["ext"][side])
        return leg0(self, side, torso, sole, ry, rx, R)

    def step(m, d):
        STEP(m, d)
        n = box["n"] = box.get("n", 0) + 1
        ns = int(round(0.01 / m.opt.timestep))
        i0 = min((n - 1) // ns, len(box["r"]["t"]) - 1)
        for s in T.SIDES:                                                       # a foot that should be in the air but hits the ground
            g = box["r"]["feet"][i0][s][5]
            if g is not None and .1 < g < .97 and "strike" not in box:
                w = box.setdefault("W", float(sum(m.body_mass)) * 9.81)
                F = 0.0
                for c in range(d.ncon):
                    if m.geom(f"sole_{s}").id in (d.contact[c].geom1, d.contact[c].geom2):
                        f6 = np.zeros(6); mujoco.mj_contactForce(m, d, c, f6); F += f6[0]
                if F > 1.5 * w:
                    box["strike"] = [round(float(box["r"]["t"][i0]), 2), s, round(F / w, 1), round(g, 2)]
        if trace and n % (ns * 5) == 0:
            i = min(n // ns - 1, len(box["r"]["t"]) - 1); r = box["r"]
            q = d.qpos[3:7]; rr, pp = RP(q)
            yaw = math.atan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] ** 2 + q[3] ** 2))
            F = {}
            for c in range(d.ncon):
                f6 = np.zeros(6); mujoco.mj_contactForce(m, d, c, f6)
                for g in (d.contact[c].geom1, d.contact[c].geom2):
                    nm = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g)
                    if nm and nm.startswith("sole"): F[nm[5:]] = F.get(nm[5:], 0) + f6[0] / 1000
            ft = {s: d.site(f"sole_{s}").xpos - np.array(r["feet"][i][s][:3]) for s in T.SIDES}
            log.append([round(float(r["t"][i]), 2), *(("st" if r["feet"][i][s][5] is None else "SW") for s in T.SIDES), *np.round(np.degrees([rr, pp, yaw]), 1),
                        *np.round((d.subtree_com[1][:2] - r["com"][i]) * 100, 1), *(round(F.get(s, 0)) for s in T.SIDES), *(round(box["ext"].get(s, 0), 3) for s in T.SIDES),
                        *(np.round(ft[s] * 100).astype(int).tolist() for s in T.SIDES), *np.round(np.degrees(r["q"][i][[2, 7]]), 0), *np.round(d.ctrl / 1000, 0).astype(int)])

    def xml(*a, **kw):
        x, h = xml0(*a, **kw)
        return (x.replace('range="-0.6 0.6"', 'range="-1.5 1.5"').replace('range="-1.8 1.8"', 'range="-2.6 2.6"') if jrange else x), h

    T.reference, mujoco.mj_step, T.IK.leg, T.mjcf = ref, step, leg, xml
    if dqcap: T.np = NP()
    gait0, ground0 = T.Gait, T.Ground
    if seed is not None or err or period:                                                 # irregular rubble; ground seen with errors
        import footholds
        if seed is not None: t["seed"] = seed
        T.Ground, Seen = footholds.grounds(ground0, err, 1000 + (seed or 0))
    if steady is not None:
        import footholds
        T.Gait = footholds.make(gait0, **steady)
    if err:
        seen = T.Gait
        T.Gait = lambda p, G, W: seen(p, Seen(G), W)
    try:
        go = T.simulate
        if react is not None:
            import reactive
            go = reactive.tour(T, **react) if "parts" in react or "turn" in react else reactive.simulate(T, **react)
        r = go(p, t, loaded, {j: tau for j in T.JNAMES})
    finally:
        T.np, T.Gait, T.Ground = np, gait0, ground0
        T.reference, mujoco.mj_step, T.IK.leg, T.mjcf, T.Gait.hip_z = REF, STEP, leg0, xml0, hz0
    r["first_hard_strike"] = box.get("strike")                                  # time, foot, force / weight, swing progress
    r["plan_hip_acc_g"], r["plan_knee_rate_rad_s"], r["plan_hip_travel_m"] = round(box["hip_acc"] / 9.81, 2), round(box["knee_rate"], 1), round(box["dip"], 3)
    r["hip_drop_max_m"] = round(float(np.max(box.get("drop", [0]))), 3)
    r["plan_ext_max"] = round(max(box["plan"]), 3)
    r["plan_over_pct"] = round(100 * float(np.mean(np.array(box["plan"]) > 0.999)), 1)
    return r, log


def job(j):
    name, kw = j
    try:
        return name, kw, run(**kw)[0]
    except Exception as e:                                                      # noqa: BLE001
        return name, kw, {"error": repr(e)}


def show(n, kw, r):
    if "error" in r: return print(n, r)
    print(f"{n:34s} {kw['case']:5s} {'load' if kw['loaded'] else 'empty'} {'ok  ' if r['walked'] else 'FELL'} {str(r['fall']['t']) if r['fall'] else '':5s} tilt {r['tilt_max_deg']:5.1f} slip {r['slip_max_m']:.3f} peak {r['foot_force_peak_kn']:6.0f} "
          f"legs planned {r['plan_ext_max']} over {r['plan_over_pct']}% use {r['torque_use']}", flush=True)


if __name__ == "__main__":
    if sys.argv[2] == "trace":
        for kw in (dict(case="roof", loaded=False), dict(case="roof", loaded=True), dict(case="roof", loaded=False, pack=0)):
            r, log = run(trace=True, **kw)
            print(kw, r); print("t L R | roll pitch yaw | com err fwd,left cm | force L R kN | ext L R | foot err L, R cm | knee ref | torques L5 R5")
            for x in log:
                if x[0] >= 1.4 and (not r["fall"] or x[0] <= r["fall"]["t"] + .05): print(*x)
    elif sys.argv[2] == "why":                                                  # what cures the unloaded falls; what made the reach worse
        rng = np.random.default_rng(7)
        D = [dict(df=float(rng.uniform(-.01, .01)), dm=float(rng.uniform(-30, 30)), mu=float(rng.uniform(.9, 1.1))) for _ in range(20)]
        E0, EL, LE = [("roof", False)], [("roof", False), ("roof", True)], [("light", False)]
        V = [("new, reach 0.985", dict(reach=.985), E0), ("new, reach 0.97", dict(reach=.97), EL), ("new, reach 0.95", dict(reach=.95), EL), ("old, reach 0.97", dict(pack=0, reach=.97), LE), ("old, reach 0.95", dict(pack=0, reach=.95), LE),
             ("old, hips 10 cm lower", dict(pack=0, crouch=.1), LE), ("new, balance point moved back to the old place", dict(shift=-.178), EL), ("old, balance point moved forward to the new place", dict(pack=0, shift=.167), EL)]
        J = [(n, dict(case=c, loaded=l, **{k: v for k, v in v.items() if k != "shift"}, **{**d, "df": d["df"] + v.get("shift", 0)})) for n, v, cs in V for c, l in cs for d in D]
        out = {}
        with ProcessPoolExecutor() as ex:
            for n, kw, r in ex.map(job, J):
                out.setdefault(f"{n} | {kw['case']} {'loaded' if kw['loaded'] else 'empty'}", []).append([r.get("walked"), r.get("fall"), r.get("tilt_max_deg"), r.get("plan_ext_max"), r.get("hip_drop_max_m"), r.get("foot_force_peak_kn"), r.get("torque_use"), r.get("error")])
        (HERE / "cross_slope_why.json").write_text(json.dumps({"note": "Synthetic, no evidence credit. Columns as cross_slope_rates.json", "runs": out}, indent=0))
        for k, o in out.items():
            print(f"{k:66s} fell {sum(x[0] is False for x in o):2d}/{len(o)} tilt median {np.median([x[2] or 0 for x in o]):.1f} plan {max(x[3] or 0 for x in o):.3f} drop {max(x[4] or 0 for x in o):.3f} falls {[x[1]['t'] for x in o if x[1]]} err {[x[7] for x in o if x[7]][:1]}", flush=True)
    elif sys.argv[2] == "rough":                                                # lower hips on ledges and rubble (loaded ledges: the project skips them, stride does not fit)
        rng = np.random.default_rng(7)
        D = [dict(df=float(rng.uniform(-.01, .01)), dm=float(rng.uniform(-30, 30)), mu=float(rng.uniform(.9, 1.1))) for _ in range(20)]
        V = [("old pack", dict(pack=0)), ("new pack", {}), ("new, hips 6 cm lower", dict(crouch=.06)), ("new, hips 10 cm lower", dict(crouch=.1)), ("new, hips 15 cm lower", dict(crouch=.15)),
             ("new, speed cap 4", dict(dqcap=4.)), ("new, 10 cm lower + speed cap 4", dict(crouch=.1, dqcap=4.)), ("new, 10 cm lower, torque x10", dict(crouch=.1, tau=10))]
        S = [("ledges", c, False) for c in ("roof", "light")] + [("rubble", c, l) for c in ("roof", "light") for l in (False, True)]
        J = [(f"{t} {c} {'loaded' if l else 'empty'} | {n}", dict(terrain=t, case=c, loaded=l, **v, **d)) for t, c, l in S for n, v in V for d in D]
        out = {}
        with ProcessPoolExecutor() as ex:
            for n, kw, r in ex.map(job, J):
                out.setdefault(n, []).append(r)
        (HERE / "rough_ground.json").write_text(json.dumps({"note": "Synthetic, no evidence credit. 20 small random variations per condition", "draws": D, "runs": out}))
        for k, o in out.items():
            e = [x["error"] for x in o if "error" in x]
            if e: print(k, e[0]); continue
            f = [x for x in o if x["fall"]]
            print(f"{k:54s} fell {len(f):2d}/{len(o)} at {sorted(x['fall']['t'] for x in f)[::4]} {sorted({x['fall']['why'] for x in f})} tilt med {np.median([x['tilt_max_deg'] for x in o]):.1f} slip {np.median([x['slip_max_m'] for x in o]):.2f} "
                  f"ext {max(x['plan_ext_max'] for x in o)} knee rate {max(x['plan_knee_rate_rad_s'] for x in o)} hip acc {max(x['plan_hip_acc_g'] for x in o)} travel {max(x['plan_hip_travel_m'] for x in o)} use {({g: max(x['torque_use'][g] for x in o) for g in ('hip', 'knee', 'ankle')})}", flush=True)
    elif sys.argv[2] == "both":                                                 # does the recommended pair harm ordinary ground?
        rng = np.random.default_rng(7)
        D = [dict(df=float(rng.uniform(-.01, .01)), dm=float(rng.uniform(-30, 30)), mu=float(rng.uniform(.9, 1.1))) for _ in range(20)]
        J = [(f"{t} | {n}", dict(terrain=t, case=c, loaded=l, **v, **d)) for t in ("flat", "up20", "down20", "cross10", "cross20") for n, v in (("new pack", {}), ("new, speed cap 4", dict(dqcap=4.)), ("new, 10 cm lower + speed cap 4", dict(crouch=.1, dqcap=4.)))
             for c in ("roof", "light") for l in (False, True) for d in D[:10]]
        out = {}
        with ProcessPoolExecutor() as ex:
            for n, kw, r in ex.map(job, J): out.setdefault(f"{n} | {kw['case']} {'loaded' if kw['loaded'] else 'empty'}", []).append(r)
        (HERE / "both_changes.json").write_text(json.dumps({"note": "Synthetic, no evidence credit. 10 small random variations per condition", "draws": D[:10], "runs": out}))
        for k, o in out.items():
            e = [x["error"] for x in o if "error" in x]
            print(f"{k:60s}", e[0] if e else f"fell {sum(bool(x['fall']) for x in o):2d}/{len(o)} tilt med {np.median([x['tilt_max_deg'] for x in o]):.1f} max {max(x['tilt_max_deg'] for x in o)}", flush=True)
    elif sys.argv[2] == "limits":                                               # how loose can the speed limit be; how high can the bumps be
        rng = np.random.default_rng(11)
        D = [dict(df=float(rng.uniform(-.01, .01)), dm=float(rng.uniform(-30, 30)), mu=float(rng.uniform(.9, 1.1))) for _ in range(40)]
        C4 = [(c, l) for c in ("roof", "light") for l in (False, True)]
        J = [(f"down20 | cap {q} hips -{h}", dict(terrain="down20", case="light", loaded=False, dqcap=q, crouch=h, **d)) for q, h in ((None, 0), (None, .1), (4., 0), (4., .1), (6., .1), (8., .1)) for d in D]
        J += [(f"{t} | cap {q} hips -0.1", dict(terrain=t, case=c, loaded=l, dqcap=q, crouch=.1, **d)) for q in (6., 8.) for t, cs in (("ledges", (("roof", False), ("light", False))), ("cross20", (("roof", False), ("roof", True)))) for c, l in cs for d in D[:20]]
        J += [(f"rubble +-{a} m | {n}", dict(terrain="rubble", amp=a, case=c, loaded=l, **v, **d)) for a in (.03, .05, .07, .09) for n, v in (("as is", {}), ("cap 4 hips -0.1", dict(dqcap=4., crouch=.1))) for c, l in C4 for d in D[:10]]
        out = {}
        with ProcessPoolExecutor() as ex:
            for n, kw, r in ex.map(job, J): out.setdefault(f"{n} | {kw['case']} {'loaded' if kw['loaded'] else 'empty'}", []).append(r)
        (HERE / "limits.json").write_text(json.dumps({"note": "Synthetic, no evidence credit.", "draws": D, "runs": out}))
        for k, o in out.items():
            e = [x["error"] for x in o if "error" in x]
            print(f"{k:60s}", e[0] if e else f"fell {sum(bool(x['fall']) for x in o):2d}/{len(o)} tilt med {np.median([x['tilt_max_deg'] for x in o]):.1f} max {max(x['tilt_max_deg'] for x in o)}", flush=True)
    elif sys.argv[2] == "fixed":                                                # steady footholds + hips 10 cm lower + 6 rad/s, on everything
        rng = np.random.default_rng(23)
        D = [dict(df=float(rng.uniform(-.01, .01)), dm=float(rng.uniform(-30, 30)), mu=float(rng.uniform(.9, 1.1))) for _ in range(20)]
        C4 = [(c, l) for c in ("roof", "light") for l in (False, True)]
        B = dict(crouch=.1, dqcap=6.); F = dict(**B, steady={})
        J = []
        if sys.argv[3] == "rough":
            J += [(f"irregular rubble {a} m | {n}", dict(terrain="rubble", amp=a, seed=i, case=c, loaded=l, **v, **D[i])) for a in (.06, .09, .12, .15) for n, v in (("without", B), ("with steady footholds", F)) for c, l in C4 for i in range(10)]
            J += [(f"irregular rubble 0.09 m, ground seen wrong by {e} m | with steady footholds", dict(terrain="rubble", amp=.09, seed=i, err=e, case=c, loaded=l, **F, **D[i])) for e in (.01, .02, .04) for c, l in C4 for i in range(10)]
            J += [(f"course rubble, ground seen wrong by {e} m | with steady footholds", dict(terrain="rubble", seed=None, err=e, case=c, loaded=l, **F, **D[i])) for e in (.01, .02, .04) for c, l in C4 for i in range(10)]
        else:
            J += [(f"{t} | all three changes", dict(terrain=t, case=c, loaded=l, **F, **d)) for t in ("rubble", "ledges", "cross20", "down20", "flat", "up20", "cross10") for c, l in C4 if not (t == "ledges" and l) for d in D]
            J += [(f"rubble | steady footholds only", dict(terrain="rubble", case=c, loaded=l, steady={}, **d)) for c, l in C4 for d in D]
        out = {}
        with ProcessPoolExecutor() as ex:
            for n, kw, r in ex.map(job, J):
                r["seed"] = kw.get("seed"); out.setdefault(f"{n} | {kw['case']} {'loaded' if kw['loaded'] else 'empty'}", []).append(r)
        (HERE / f"fixed_{sys.argv[3]}.json").write_text(json.dumps({"note": "Synthetic, no evidence credit.", "draws": D, "runs": out}))
        for k, o in out.items():
            e = [x["error"] for x in o if "error" in x]
            print(f"{k:88s}", e[0] if e else f"fell {sum(bool(x['fall']) for x in o):2d}/{len(o)} tilt med {np.median([x['tilt_max_deg'] for x in o]):.1f} max {max(x['tilt_max_deg'] for x in o)} knee {max(x['torque_use']['knee'] for x in o)} peak/weight {max(x['foot_force_peak_kn'] / x['weight_kn'] for x in o):.0f}", flush=True)
    elif sys.argv[2] == "final":                                                # the frozen balance layer on grounds it was not tuned on
        rng = np.random.default_rng(43)
        D = [dict(df=float(rng.uniform(-.01, .01)), dm=float(rng.uniform(-30, 30)), mu=float(rng.uniform(.9, 1.1))) for _ in range(20)]
        C4 = [(c, l) for c in ("roof", "light") for l in (False, True)]
        B = dict(crouch=.1, dqcap=6.); F = dict(**B, steady=dict(flat=.3), react={}, short=True, cycles=6)
        J = [(f"random rubble {a} m | new", dict(terrain="rubble", amp=a, seed=2000 + i, case=c, loaded=l, **F, **D[i])) for a in (.06, .09, .12, .15) for c, l in C4 for i in range(20)]
        J += [(f"random rubble 0.12 m | before", dict(terrain="rubble", amp=.12, seed=2000 + i, case=c, loaded=l, cycles=6 if l else 4, **B, **D[i])) for c, l in C4 for i in range(20)]
        J += [(f"random rubble 0.09 m, seen {e} m wrong | new", dict(terrain="rubble", amp=.09, seed=2000 + i, err=e, case=c, loaded=l, **F, **D[i])) for e in (.01, .02, .04) for c, l in C4 for i in range(20)]
        J += [(f"{t} | new", dict(terrain=t, case=c, loaded=l, **{**F, **(dict(short=False, cycles=4) if t == "ledges" else {}), **(dict(period=.7 if l else 1.) if t == "rubble" else {})}, **D[i]))
              for t in ("rubble", "ledges", "cross20", "cross10", "down20", "up20", "flat") for c, l in C4 if not (t == "ledges" and l) for i in range(20)]
        J += [(f"side slope {a} deg | new", dict(terrain="cross20", roll=a, case=c, loaded=l, **F, **D[i])) for a in (-20, 23, 26) for c, l in C4 for i in range(20)]
        out, n0 = {}, 0
        with ProcessPoolExecutor() as ex:
            for n, kw, r in ex.map(job, J):
                r["seed"] = kw.get("seed"); out.setdefault(f"{n} | {kw['case']} {'loaded' if kw['loaded'] else 'empty'}", []).append(r)
        (HERE / "final.json").write_text(json.dumps({"note": "Synthetic, no evidence credit.", "draws": D, "runs": out}))
        for k, o in out.items():
            e = [x["error"] for x in o if "error" in x]
            print(f"{k:62s}", e[0] if e else f"fell {sum(bool(x['fall']) for x in o):2d}/{len(o)} tilt med {np.median([x['tilt_max_deg'] for x in o]):.1f} max {max(x['tilt_max_deg'] for x in o)} knee {np.median([x['torque_use']['knee'] for x in o]):.2f} peak/weight {np.median([x['foot_force_peak_kn'] / x['weight_kn'] for x in o]):.0f} t {[x['fall']['t'] for x in o if x['fall']]}", flush=True)
    elif sys.argv[2] == "sensors":                                              # walks and 90 deg turns with realistic sensor errors and delays
        rng = np.random.default_rng(47)
        D = [dict(df=float(rng.uniform(-.01, .01)), dm=float(rng.uniform(-30, 30)), mu=float(rng.uniform(.9, 1.1))) for _ in range(20)]
        C4 = [(c, l) for c in ("roof", "light") for l in (False, True)]
        F = dict(crouch=.1, dqcap=6., steady=dict(flat=.3), short=True)
        R = lambda a, **k: dict(terrain="rubble", amp=a, rough=True, **k)                                       # noqa: E731
        WALK = [(f"random rubble {a} m", R(a), {}) for a in (.06, .09, .12, .15)] + [("random rubble 0.09 m, ground map 0.02 m wrong", R(.09, err=.02), {})]
        WALK += [("course rubble", dict(terrain="rubble"), {}), ("ledges", dict(terrain="ledges"), {}), ("side slope 20", dict(terrain="cross20"), {}), ("side slope -20", dict(terrain="cross20", roll=-20), {})]
        WALK += [(t, dict(terrain=t), {}) for t in ("cross10", "down20", "up20", "flat")]
        WALK += [(f"{n}, {w}", t, se) for n, t in (("random rubble 0.12 m", R(.12)), ("side slope 20", dict(terrain="cross20")))
                 for w, se in (("perfect sensors", None), ("errors and delays doubled", dict(scale=2, delay=2)), ("joint loops over the bus", dict(drive=False)))]
        TURN = [("flat", dict(terrain="flat"), {})] + [(f"random rubble {a} m", R(a), {}) for a in (.06, .09, .12, .15)]
        TURN += [("random rubble 0.09 m, ground map 0.02 m wrong", R(.09, err=.02), {}), ("random rubble 0.12 m, perfect sensors", R(.12), None),
                 ("random rubble 0.12 m, errors and delays doubled", R(.12), dict(scale=2, delay=2)), ("side slope 20", dict(terrain="cross20"), {})]
        J = []
        for kind, rows in (("turn", TURN), ("walk", WALK)):
            for n, t, se in rows:
                for c, l in C4:
                    if n == "ledges" and l: continue
                    for i in range(20):
                        t_ = dict(t); extra = dict(seed=4000 + i) if t_.pop("rough", 0) else {}
                        re = {} if se is None else dict(sense=dict(se, seed=4000 + i))
                        if kind == "turn": re["turn"] = 90. if i % 2 else -90.; extra["stride"] = .3
                        else: extra["cycles"] = 4 if n == "ledges" else 6
                        if n == "course rubble": extra["period"] = .7 if l else 1.
                        J.append((f"{kind} | {n}", dict(case=c, loaded=l, **{**F, **(dict(short=False) if n == "ledges" else {})}, react=re, **t_, **extra, **D[i])))
        out = {}
        with ProcessPoolExecutor() as ex:
            for n, kw, r in ex.map(job, J):
                r["case"], r["loaded"], r["seed"] = kw["case"], kw["loaded"], kw.get("seed"); r["asked_deg"] = kw["react"].get("turn")
                out.setdefault(n, []).append(r)
        (HERE / "sensors.json").write_text(json.dumps({"note": "Synthetic, no evidence credit.", "draws": D, "runs": out}, default=float))
        for k, o in out.items():
            e = [x["error"] for x in o if "error" in x]
            if e: print(k, len(e), e[0]); continue
            by = [sum(bool(x["fall"]) for x in o if (x["case"], x["loaded"]) == c) for c in C4]
            ok = [x for x in o if not x["fall"]]
            t = "" if k[0] == "w" or not ok else f" done {sum(x['turned'] for x in ok)} heading error med {np.median([abs(x['yaw_deg'] - x['asked_deg']) for x in ok]):.1f} max {max(abs(x['yaw_deg'] - x['asked_deg']) for x in ok):.1f} time med {np.median([x['time_s'] for x in ok]):.0f} max {max(x['time_s'] for x in ok):.0f} reach {np.median([max(math.hypot(*q[:2]) for q in x['path']) for x in ok]):.1f}"
            print(f"{k:62s} fell {sum(by):2d}/{len(o)} {by} tilt {np.median([x['tilt_max_deg'] for x in o]):.1f} peak/w {np.median([x['foot_force_peak_kn'] / x['weight_kn'] for x in o]):.0f} max {max(x['foot_force_peak_kn'] / x['weight_kn'] for x in o):.0f} use {[round(float(np.median([x['torque_use'][j] for x in o])), 2) for j in ('hip', 'knee', 'ankle')]}{t}", flush=True)
    elif sys.argv[2] == "rubble":
        G = T.Gait
        for c, l in (("roof", False), ("light", False), ("roof", True), ("light", True)):
            p = params(c); W_ = T.gait_of(p, l); t = next(x for x in p["course"]["terrains"] if x["key"] == "rubble")
            g = G(p, T.Ground(t, W_["stride"]), W_)
            print(c, l, "share of sole within 1 cm of ground, per step:")
            for s in T.SIDES:
                f = g.foot(s, 0.3 if s == "left" else 0.8); n = g.hold(f[0], f[1]); P = g._grid
                need = np.array([g.G(f[0] + dx, f[1] + dy) for dx, dy in P]) + math.tan(n[1]) * P[:, 0] - math.tan(n[2]) * P[:, 1]
                on = P[need > need.max() - .01]
                print("  ", s, f"{len(on) / len(P):.0%}", "patch x", np.round([on[:, 0].min(), on[:, 0].max()], 2), "y", np.round([on[:, 1].min(), on[:, 1].max()], 2), "foot x", np.round([g.x0, g.x1], 2), "y +-", g.yo, "tilt deg", np.round(np.degrees(n[1:3]), 1), "deepest gap cm", round(100 * float(need.max() - need.min()), 1))
            r, log = run(trace=True, terrain="rubble", case=c, loaded=l)
            print(r)
            if c == "roof" and not l or c == "light" and not l:
                for x in log:
                    if r["fall"] and r["fall"]["t"] - 1.6 < x[0] <= r["fall"]["t"]: print(*x)
    elif sys.argv[2] == "cause":                                                # one suspect removed at a time
        rng = np.random.default_rng(7)
        D = [dict(df=float(rng.uniform(-.01, .01)), dm=float(rng.uniform(-30, 30)), mu=float(rng.uniform(.9, 1.1))) for _ in range(20)]
        S = [("new pack 3.8 t", dict(case="roof", loaded=True)), ("new pack 3.8 t", dict(case="roof", loaded=False)), ("old pack 2.3 t", dict(case="light", loaded=False, pack=0))]
        V = [("as is", {}), ("hip motion fed forward", dict(zff=True)), ("joint-speed command capped 4 rad/s", dict(dqcap=4.)), ("both", dict(zff=True, dqcap=4.)), ("foot lifted 5 cm higher", dict(lift=.05)),
             ("lower only when overreaching (0.97)", dict(reach=.97)), ("same + hip motion fed forward", dict(reach=.97, zff=True)), ("hips 3 cm lower", dict(crouch=.03)), ("hips 10 cm lower", dict(crouch=.1))]
        J = [(f"{n} | {sn}", dict(**sk, **v, **d)) for sn, sk in S for n, v in V for d in D]
        out = {}
        with ProcessPoolExecutor() as ex:
            for n, kw, r in ex.map(job, J):
                out.setdefault(f"{n} {'loaded' if kw['loaded'] else 'empty'}", []).append(r)
        (HERE / "cross_slope_cause.json").write_text(json.dumps({"note": "Synthetic, no evidence credit. 20 small random variations per condition", "draws": D, "runs": out}))
        for k, o in out.items():
            e = [x["error"] for x in o if "error" in x]
            if e: print(k, e[0]); continue
            f = [x for x in o if x["fall"]]
            hit = [x["first_hard_strike"] for x in o]
            print(f"{k:62s} fell {len(f):2d}/{len(o)} | falls after hard strike {sum(bool(x['first_hard_strike']) for x in f)} lead s {[round(x['fall']['t'] - x['first_hard_strike'][0], 1) for x in f if x['first_hard_strike']][:6]} | runs with strike {sum(map(bool, hit))} e.g. {[h for h in hit if h][:2]} | plan ext {max(x['plan_ext_max'] for x in o)} hip acc {max(x['plan_hip_acc_g'] for x in o)} g knee {max(x['plan_knee_rate_rad_s'] for x in o)} rad/s travel {max(x['plan_hip_travel_m'] for x in o)}", flush=True)
    elif sys.argv[2] == "rates":
        rng = np.random.default_rng(7)
        D = [dict(df=float(rng.uniform(-.01, .01)), dm=float(rng.uniform(-30, 30)), mu=float(rng.uniform(.9, 1.1))) for _ in range(20)]
        C4 = [(c, l) for c in ("roof", "light") for l in (False, True)]
        V = [("new pack", {}, C4), ("old pack", dict(pack=0), C4), ("new, hips 6 cm lower", dict(crouch=.06), C4), ("new, hips 10 cm lower", dict(crouch=.1), C4),
             ("new, lower only when overreaching", dict(reach=.985), C4), ("old, lower only when overreaching", dict(pack=0, reach=.985), C4),
             ("new, torque x10", dict(tau=10), C4[:2]), ("new, slope 16", dict(roll=16), C4[:2]), ("new, slope 18", dict(roll=18), C4[:2]), ("new, slope -20", dict(roll=-20), C4[:2])]
        J = [(n, dict(case=c, loaded=l, **v, **d)) for n, v, cs in V for c, l in cs for d in D]
        J += [(f"{n} / {t}", dict(case=c, loaded=l, terrain=t, **v, **d)) for t in ("flat", "up20", "down20", "cross10") for n, v in (("new pack", {}), ("new, hips 10 cm lower", dict(crouch=.1)), ("new, lower only when overreaching", dict(reach=.985))) for c, l in C4 for d in D[:4]]
        out = {}
        with ProcessPoolExecutor() as ex:
            for n, kw, r in ex.map(job, J):
                o = out.setdefault(f"{n} | {kw['case']} {'loaded' if kw['loaded'] else 'empty'}", [])
                o.append([r.get("walked"), r.get("fall"), r.get("tilt_max_deg"), r.get("plan_ext_max"), r.get("hip_drop_max_m"), r.get("foot_force_peak_kn"), r.get("torque_use"), r.get("error")])
        (HERE / "cross_slope_rates.json").write_text(json.dumps({"note": "Synthetic, no evidence credit. [walked, fall, tilt deg, longest planned leg / leg length, largest hip drop m, peak foot force kN, torque use, error]", "draws": D, "runs": out}, indent=0))
        for k, o in out.items():
            print(f"{k:62s} fell {sum(x[0] is False for x in o):2d}/{len(o)} tilt median {np.median([x[2] or 0 for x in o]):.1f} max {max(x[2] or 0 for x in o):.1f} plan {max(x[3] or 0 for x in o):.3f} drop {max(x[4] or 0 for x in o):.3f} knee {max((x[6] or {}).get('knee', 0) for x in o)} err {[x[7] for x in o if x[7]][:1]}", flush=True)
    else:
        base = [(c, l) for c in ("roof", "light") for l in (False, True)]
        V = {"new pack": {}, "old pack": dict(pack=0), "torque x10": dict(tau=10), "friction 2": dict(mu=2.0), "wide joint range": dict(jrange=True), "timestep 0.5 ms": dict(dt=0.0005)}
        V |= {f"crouch +{c} m": dict(crouch=c) for c in (.03, .06, .1, .15, .2)}
        V |= {f"slope {a}": dict(roll=a) for a in (12, 14, 16, 18, -20)}
        V |= {"old pack nudge CoM +1cm": dict(pack=0, df=.01), "old pack nudge CoM -1cm": dict(pack=0, df=-.01), "old pack +1% mass": dict(pack=0, dm=40), "old pack crouch +.01": dict(pack=0, crouch=.01), "old pack friction .95": dict(pack=0, mu=.95)}
        J = [(n, dict(case=c, loaded=l, **v)) for n, v in V.items() for c, l in base]
        with ProcessPoolExecutor(10) as ex:
            R = list(ex.map(job, J))
        for x in R: show(*x)
        (HERE / "cross_slope.json").write_text(json.dumps([dict(name=n, **kw, result=r) for n, kw, r in R], indent=0))
