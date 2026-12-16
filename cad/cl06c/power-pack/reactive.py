"""Balance layer for the project's walker, for rubble, ledges and side slopes. It keeps the project's joint gains and torque limits, and adds:
  catch   when the suit's capture point drifts more than `dead` metres from plan, the next step is re-aimed while the foot is in the air, so
          that the pressure point under the new foothold (not the ankle) ends up where it is needed; the body plan shifts to match
  feel    a planted foot's target is the pose it really has on the ground, with limited turning (`give`) once seated; a foot that finds no
          ground keeps reaching down, one that lands early stays where it is
  shift   with both feet down, weight moves between them before the ankles are used
  level   body height follows the mean of the two footholds, smoothed (`level` control steps each side)
  press   (off: it did not help) ankle torque limited so the pressure point stays inside the part of the sole that is in contact
  sense   optional sensor errors and delays (sensing.py). The controller then works from what it believes, not from the truth
  reg     each landed foot corrects the believed ground height by this share of the difference it felt
  twist   after the walk, both planted feet push opposite ways and the suit turns on the spot; it stops if the feet close up or balance drifts
tour() chains short walks and twists, each planned afresh in the direction the suit faces; `turn=deg` repeats them until the heading is reached.
The last exam is `cross_slope.py <repo> sensors`. `final` was run before `reg` was added. The project's file is not modified.
Synthetic, no evidence credit."""
import math
import numpy as np
import mujoco
import footholds as H
import sensing


def simulate(T, catch=True, feel=True, press=False, dead=0.15, reach=0.4, anchor=0.1, inset=0.03, most=0.6, search=True, rho=0.4, gain=1.0, width=8.0, settle=None, stand=False, kxi=2.0, shift=True, lead=True, ky=30000., push=None, wide=.6, track=0.0, level=45, tw=.3, give=.15, seat=12, px=.45, near=.35, log=None, rec=None, sense=None, twist=None, init=None, reg=.5):
    SD, G0 = T.SIDES, T.G0

    def run(p, terrain, loaded, tau_scale=None, frames=False):
        cfg, gn = p["cfg"], p["cfg"]["gains"]
        W, load = T.gait_of(p, loaded), p["load"] if loaded else None
        G = T.Ground(terrain, W["stride"])
        if init: G = H.Framed(G, init["frame"])
        hip0 = p["links"]["joints_m"]["left"]["hip"][2]
        m = T.build(p, G, (-3.0, W["stride"] * (cfg["cycles"] + 1) + 3.0), load, width)
        r = T.reference(p, G, W, load)
        g = T.Gait(p, G, W)                                                     # the planner, with the ground as it sees it
        d = mujoco.MjData(m)
        d.qpos[:3], d.qpos[3:7], d.qpos[7:] = r["torso"][0], [1, 0, 0, 0], r["q"][0]
        if init and init.get("q") is not None: d.qpos[:], d.qvel[:] = init["q"], init["v"]
        mujoco.mj_forward(m, d)
        lim0 = np.array([p["tau"][j] for _ in SD for j in T.JNAMES])
        lim = lim0 * np.array([(tau_scale or {}).get(j, 1.0) for _ in SD for j in T.JNAMES])
        m.actuator_ctrlrange[:] = np.c_[-lim, lim]
        sole, site = {s: m.geom(f"sole_{s}").id for s in SD}, {s: m.site(f"sole_{s}").id for s in SD}
        foot, ground = {s: m.body(f"foot_{s}").id for s in SD}, m.geom("ground").id
        dt, N = r["dt"], len(r["t"])
        nsub, ik, M, jac = int(round(dt / m.opt.timestep)), T.IK(p), float(sum(m.body_mass)), np.zeros((3, m.nv))
        S = sensing.Sensed(m, d, weight=M * G0, sides=tuple(SD), **{"seed": 0, **sense}) if sense is not None and not (init and init.get("S")) else None
        if init and init.get("S"): S = init["S"]; S.move(m, d, init["turned"])
        b = S.b if S else d                                                     # b: what the controller believes; d: what is true
        om = math.sqrt(G0 / r["zc"])
        xi_ref = r["com"] + np.gradient(r["com"], dt, axis=0) / om
        cap = float(np.abs(T.np.gradient(np.outer(np.arange(3.), np.ones(10)) * 1e6, 1.0, axis=0)).max())        # the joint-speed limit, if set
        x0, x1, yo = g.x0, g.x1, g.yo
        Q = np.array([(a, b) for a in np.linspace(x0, x1, 13) for b in np.linspace(-yo, yo, 5)])
        L = (ik.L1 + ik.L2)
        st = {s: np.array([f[s][5] is None for f in r["feet"]]) for s in SD}
        sh = {s: np.array([x[s] for x in r["share"]]) for s in SD}
        land_at = {s: np.array([i + int(np.argmax(np.r_[st[s][i:], True])) for i in range(N)]) for s in SD}
        if level:                                                               # body height: follows the footholds, smoothed (not the ground under a swinging foot)
            base = 0.0                                                          # the mean of both footholds, a swinging foot counted on its way from one to the next
            for s in SD:
                zs = [f[s][2] for f in r["feet"]]
                base = base + .5 * np.array([zs[i] if st[s][i] else (1 - r["feet"][i][s][5]) * zs[i - 1 - int(np.argmax(st[s][:i][::-1]))] + r["feet"][i][s][5] * zs[min(land_at[s][i], N - 1)] for i in range(N)])
            k = np.hanning(2 * level + 3)[1:-1]; k /= k.sum()
            r["torso"][:, 2] = np.convolve(np.pad(base, level, mode="edge"), k, "valid") + hip0 - W["crouch"]
            if not (init and init.get("q") is not None): d.qpos[2] = r["torso"][0][2]; mujoco.mj_forward(m, d)
        for _ in range(20):                                                     # start standing on the real ground, not sunk into it
            deep = min([d.contact[k].dist for k in range(d.ncon)], default=0.0)
            if deep > -.002: break
            d.qpos[2] -= deep; mujoco.mj_forward(m, d)
        lift_at = {s: np.array([i + int(np.argmin(np.r_[st[s][i:], False])) for i in range(N)]) for s in SD}        # when a planted foot next lifts
        plan = lambda i, s: np.array(r["feet"][min(i, N - 1)][s][:3])                                               # noqa: E731
        o = {s: np.zeros(3) for s in SD}                                        # foot offset from the plan (planted: real; swinging: goal)
        pose = {s: [plan(0, s), *r["feet"][0][s][3:5]] for s in SD}             # planted: target position, ry, rx
        bear = {s: r["feet"][0][s][6] for s in SD}
        want = {}
        start, goal, e0, down, touched = {}, {}, {s: 0 for s in SD}, {s: 0.0 for s in SD}, {s: True for s in SD}
        patch = {s: (x0, x1, -yo, yo) for s in SD}
        last, F, Fv = np.zeros(3), {s: M * G0 / 2 for s in SD}, {s: np.zeros(3) for s in SD}
        Fs = F
        flatp = {s: tuple(r["feet"][0][s][3:5]) for s in SD}
        since = {s: 99 for s in SD}                                             # control steps since the foot took load
        c_off, z_off, catches = np.zeros(2), 0.0, 0
        use, sat, steps = np.zeros(10), np.zeros(10), 0
        tilt, slip, anch, fall, pk = 0.0, {s: 0.0 for s in SD}, {s: None for s in SD}, None, 0.0
        walk_end = cfg["stand_s"] + cfg["cycles"] * p["T"]
        tw_ = {"deg": 0.0, "t0": 1.0, "rest": 1.2, "rate": 5.0, "k": 3e5, "ki": 3e5, "kd": 3e4, "most": .45, "slide": .06, "off": .1, **(twist or {})}      # a twist on both feet after the walk
        yaw_i, piv, xi_last = 0.0, None, np.zeros(2)
        zg, zs = (init or {}).get("zg", 0.0), 0.0                                # how much higher the ground is felt than it is seen; the same, held through a step
        tA = walk_end + tw_["t0"]; tB = tA + tw_["rest"]; tC = tB + abs(tw_["deg"]) / tw_["rate"] + .5       # settle, twist, settle

        aL = 1 - math.exp(-om * p["T"] / 2)
        val = aL + (1 - aL) * rho                                               # balance offset that one foot offset of 1 stands for, the later steps going back to the line

        stays = lambda i, s: lift_at[s][min(N - 1, land_at[s][i])] >= N - 1        # noqa: E731  (the foot's last step)
        vof = lambda i, s: 1.0 if stays(i, s) else val                             # noqa: E731

        def zo(i, s, x, cx):
            """Pressure-point offset from the plan of foot s at x, bearing cx ahead of the ankle (z: the foot's own)."""
            j = i if st[s][i] else min(land_at[s][i], N - 1)
            return x - plan(j, s) + [cx - r["feet"][j][s][6], 0, 0]

        def aim(s, i, u, late=False):
            """Send swinging foot s to its planned place moved by u, or to better footing close to it."""
            nonlocal catches
            q, j = next(x for x in SD if x != s), land_at[s][i]
            zp = plan(j, s)[:2] + u + [r["feet"][min(j, N - 1)][s][6], 0]        # where the pressure point should be
            t, c = zp - [want[s][3], 0], pose[q][0][:2]
            t[1] = c[1] + SD[s] * min(1.6, max(.7, SD[s] * (t[1] - c[1])))
            t[0] = c[0] + min(.8, max(-.5, t[0] - c[0]))
            best = None
            for dx in ((0,) if not search else (-.06, 0, .06) if late else (-.18, -.12, -.06, 0, .06, .12, .18)):
                for dy in ((0,) if not search or late else (-.08, 0, .08)):
                    X = np.round(t + [dx, dy], 2)
                    h = g.hold(*X)
                    v = min(h[4], .15) - tw * math.hypot(h[1], h[2]) - near * math.hypot(X[0] + h[3] - zp[0], 1.5 * (X[1] - zp[1]))
                    if best is None or v > best[0]: best = (v, X, h)
            _, X, h = best
            if np.linalg.norm(X - want[s][0][:2]) > .02:
                want[s] = [np.array([*X, h[0] + zs]), h[1], h[2], h[3]]; catches += 1

        def real(s):
            R = b.site_xmat[site[s]].reshape(3, 3)
            return b.site_xpos[site[s]].copy(), math.atan2(R[0, 2], R[2, 2]), -math.asin(max(-1, min(1, R[1, 2])))

        def weights(i):
            """Share of the (discounted) future weight that each foot carries before it next lifts."""
            out = {}
            for s in SD:
                a, b = (i, lift_at[s][i]) if st[s][i] else (i, i)
                k = np.arange(b - a)
                out[s] = float((sh[s][a:b] * np.exp(-om * dt * k)).sum() * (1 - math.exp(-om * dt)))
                if b >= N: out[s] += float(sh[s][-1] * math.exp(-om * dt * (b - a)))
            return out

        def swing(i, s):
            """Target of a swinging foot at step i on the way to its present goal."""
            f = r["feet"][min(i, N - 1)][s]
            if f[5] is None: return goal[s][0], goal[s][1], goal[s][2]
            q, (A, a1, a2), (B, b1, b2, _) = f[5], start[s], goal[s]
            ry, rx = a1 + (b1 - a1) * q, a2 + (b2 - a2) * q
            X = A[:2] + np.outer(np.linspace(q, min(1, q + .35), 6), (B - A)[:2])
            need = H.heights(g.G, X[:, :1] + Q[:, 0], X[:, 1:] + Q[:, 1]) + math.tan(ry) * Q[:, 0] - math.tan(rx) * Q[:, 1]
            z = max(A[2] + (B[2] - A[2]) * q, float(need.max()) + zs if q < .95 else -9)
            return np.array([*(A[:2] + (B - A)[:2] * q), z + W["lift"] * math.sin(math.pi * q)]), ry, rx

        def targets(i, tp, Rz, now):
            out = np.zeros(10)
            for k, s in enumerate(SD):
                P = swing(i, s) if not st[s][now] else (pose[s][0] - [0, 0, down[s]], pose[s][1], pose[s][2])
                out[5 * k:5 * k + 5] = ik.leg(s, tp, P[0], P[1], P[2], Rz)
            return out

        if init and init.get("q") is not None:                                  # carry on from the posture the last part ended in
            for s in SD:
                pose[s] = list(real(s)); flatp[s] = tuple(pose[s][1:]); bear[s] = init["feet"][s][1]
                o[s] = zo(0, s, pose[s][0], bear[s])
            last = o["left"].copy()                                             # at the start of a walk the left foot is the one just landed
            mujoco.mj_subtreeVel(m, b)
            c_off = b.subtree_com[1][:2] - r["com"][0]; z_off = float(b.qpos[2] - r["torso"][0][2])

        for i in range(N):
            if push and i == int(push[0] / dt): d.qvel[:2] += push[1:]          # a shove, m/s
            mujoco.mj_subtreeVel(m, b)
            com, xi = b.subtree_com[1][:2].copy(), b.subtree_com[1][:2] + b.subtree_linvel[1][:2] / om
            qw = b.qpos[3:7]
            yaw = math.atan2(2 * (qw[0] * qw[3] + qw[1] * qw[2]), 1 - 2 * (qw[2] ** 2 + qw[3] ** 2))
            Rz = np.array([[math.cos(yaw), -math.sin(yaw), 0], [math.sin(yaw), math.cos(yaw), 0], [0, 0, 1]])
            for s in SD:                                                        # events
                if not st[s][i] and (i == 0 or st[s][i - 1]):                   # lifts
                    e0[s], j = i, land_at[s][i]
                    start[s] = real(s) if feel else tuple(pose[s])
                    f = r["feet"][min(j, N - 1)][s]
                    zs = zg
                    goal[s] = [plan(j, s) + [0, 0, zs], f[3], f[4], f[6]]
                    want[s] = list(goal[s])
                    if np.abs(last[:2]).max() > .02: aim(s, i, rho * last[:2])
                    goal[s] = [want[s][0].copy(), *want[s][1:]]
                    touched[s] = False
                if st[s][i] and i and not st[s][i - 1]:                         # should have landed
                    pose[s] = [goal[s][0].copy(), goal[s][1], goal[s][2]]
                    bear[s], down[s] = goal[s][3], 0.0; since[s] = 0
                    o[s] = zo(i, s, pose[s][0], bear[s]); last = o[s].copy()
            a = weights(i)
            swg = [s for s in SD if not st[s][i]]
            if swg and catch:                                                   # re-aim the step
                s = swg[0]; q = next(x for x in SD if x != s)
                n, j = land_at[s][i] - e0[s], land_at[s][i]
                done = i - e0[s]
                if done % 6 == 3 and done < .7 * n and j < N:
                    lam = max(.15, 1 - a[q])
                    u0 = rho * last[:2]                                         # where the step goes if nothing is wrong
                    now = zo(i, s, want[s][0], want[s][3])[:2]                       # where it is going already
                    e = xi - xi_ref[i] - (a[q] * o[q][:2] + lam * vof(i, s) * now)
                    if float(np.linalg.norm(e)) > dead:
                        aim(s, i, u0 + np.clip(now - u0 + gain * e / lam / vof(i, s), -most, most), done > .45 * n)
            for s in swg:                                                       # move the target smoothly to where it should be
                if r["feet"][i][s][5] <= .7:
                    goal[s] = [goal[s][0] + .2 * (want[s][0] - goal[s][0]), *(goal[s][k] + .2 * (want[s][k] - goal[s][k]) for k in (1, 2, 3))]
            t_, turning = r["t"][i], twist is not None and r["t"][i] > tA
            if turning:
                if piv is None:
                    piv = {"yaw": yaw, "gap": (b.site_xpos[site["left"]] - b.site_xpos[site["right"]])[:2].copy(), "go": 0.0, "stop": None}
                if piv["stop"] is None:                                         # give up the rest of the twist when the feet slide or balance goes
                    sl_ = abs(float(np.linalg.norm((b.site_xpos[site["left"]] - b.site_xpos[site["right"]])[:2]) - np.linalg.norm(piv["gap"])))      # feet closing up or spreading
                    if t_ > tC or sl_ > tw_["slide"] or float(np.linalg.norm(xi - xi_ref[i] - xi_last)) > tw_["off"]: piv["stop"] = t_
                elif init is not None and t_ > piv["stop"] + .4: break
            for s in SD:
                if st[s][i]:
                    on = Fs[s] > .05 * M * G0
                    if feel and on:
                        x, ry, rx = real(s)
                        P = pose[s]; k = .3 if settle is None or since[s] < settle else track
                        since[s] += 1
                        if since[s] == seat and reg:                            # compare the ground felt with the ground seen
                            zx = float((H.heights(g.G, x[0] + Q[:, 0], x[1] + Q[:, 1]) + math.tan(ry) * Q[:, 0] - math.tan(rx) * Q[:, 1]).max())
                            zg += reg * (float(np.clip(x[2] - zx, -.15, .15)) - zg)
                        if since[s] == seat: flatp[s] = (ry, rx)                # seated: from here the sole may turn only a little
                        if give is not None and since[s] >= seat:
                            ry, rx = (flatp[s][n] + float(np.clip(v - flatp[s][n], -give, give)) for n, v in enumerate((ry, rx)))
                        P[0] = P[0] + k * (x - P[0]); P[1] += k * (ry - P[1]); P[2] += k * (rx - P[2]); down[s] = 0.0
                        o[s] = zo(i, s, P[0], bear[s])
                    elif feel and sh[s][i] > 0:
                        down[s] = min(.15, down[s] + reach * dt)
                elif feel and Fs[s] > .1 * M * G0 and r["feet"][i][s][5] > .7:    # early touch: stop here
                    x, ry, rx = real(s)
                    goal[s] = [x, ry, rx, goal[s][3]]
            G_ = {s: (zo(i, s, goal[s][0], goal[s][3]) if not st[s][i] else o[s]) for s in SD}
            newest = vof(i, swg[0]) * G_[swg[0]] if swg else rho * last
            xi_off = xi_last = sum(a[s] * G_[s][:2] for s in SD if st[s][i]) + (1 - sum(a[s] for s in SD if st[s][i])) * newest[:2]
            p_off = sum(sh[s][i] * G_[s][:2] for s in SD)
            acc = r["acc"][i] + om * om * (c_off - p_off)
            c_off = c_off + om * dt * (xi_off - c_off)
            still = stand and r["t"][i] > walk_end
            c_off = c_off + (0 if still else anchor) * (com - r["com"][i] - c_off)
            zt = sum((.5 if level else sh[s][i]) * G_[s][2] for s in SD)
            tp = r["torso"][i] + [*c_off, 0]
            for s in SD:                                                        # no leg stretched past 97 %
                P = pose[s][0] if st[s][i] else goal[s][0]
                if sh[s][min(N - 1, i + 15)] > 0 or st[s][i]:
                    h = tp[:2] + (Rz @ [0, SD[s] * ik.hw, 0])[:2] - P[:2]
                    zt = min(zt, P[2] + ik.ah + math.sqrt(max(.1, (.97 * L) ** 2 - float(h @ h))) - r["torso"][i][2])
            z_off += float(np.clip(.15 * (zt - z_off), -.006, .006))
            tp[2] += z_off
            q_now = targets(i, tp, Rz, i)
            nxt = tp + (r["torso"][min(i + 1, N - 1)] - r["torso"][i]) + [*(om * dt * (xi_off - c_off)), 0]
            dqr = np.clip((targets(i + 1, nxt, Rz, i) - q_now) / dt, -min(cap, 8), min(cap, 8))
            for k, s in enumerate(SD):
                if i + 1 < N and st[s][i] != st[s][i + 1]: dqr[5 * k:5 * k + 5] = 0
            sw_t = {s: swing(i, s) for s in SD if not st[s][i]}
            if lead:                                                            # a swinging leg's speed, with the body moving as it really is
                Rt = b.xmat[1].reshape(3, 3)
                w_ = Rt @ b.qvel[3:6] * dt
                Rn = (np.eye(3) + np.array([[0, -w_[2], w_[1]], [w_[2], 0, -w_[0]], [-w_[1], w_[0], 0]])) @ Rt
                for k, s in enumerate(SD):
                    if s in sw_t:
                        v = np.subtract(ik.leg(s, b.qpos[:3] + b.qvel[:3] * dt, *swing(i + 1, s), Rn), ik.leg(s, b.qpos[:3], *sw_t[s], Rt)) / dt
                        dqr[5 * k:5 * k + 5] = np.clip(v, -min(cap, 8), min(cap, 8))
            ns = sum(bool(st[s][i]) for s in SD)
            for _ in range(nsub):
                q, dq, Rt = b.qpos[7:], b.qvel[6:], b.xmat[1].reshape(3, 3)
                qr = q_now.copy()
                for k, s in enumerate(SD):
                    if not st[s][i]: qr[5 * k:5 * k + 5] = ik.leg(s, b.qpos[:3], *sw_t[s], Rt)
                u = (0 if S else gn["kp"] * (qr - q) + gn["kd"] * (dqr - dq)) + b.qfrc_bias[6:]
                roll, pitch = T._rp(b.qpos[3:7])
                mujoco.mj_subtreeVel(m, b)
                e_ = (b.subtree_com[1][:2] + b.subtree_linvel[1][:2] / om - xi_ref[i] - xi_off)
                dp = np.clip(kxi * e_, [-px, -.3], [px, .3])
                hs = {s: float(sh[s][i]) for s in SD}
                if shift and ns == 2 and min(Fs.values()) > .03 * M * G0:        # both feet down: move weight between them first
                    A, B = (b.site_xpos[site[s]][:2] for s in SD)
                    v = A - B; n2 = float(v @ v); dp = np.clip(kxi * e_, -wide, wide)
                    w0 = hs["left"]; w1 = min(.95, max(.05, w0 + float(dp @ v) / n2)) if .05 < w0 < .95 else w0
                    hs = {"left": w1, "right": 1 - w1}; dp = np.clip(dp - (w1 - w0) * v, [-px, -.3], [px, .3])
                fy = 0.0
                if ky and ns == 2:                                              # both feet down: push them fore and aft against a twist
                    fy = float(np.clip((ky * yaw + .35 * ky * b.qvel[5]) / 1.1, -.25 * M * G0, .25 * M * G0))
                if turning:
                    v = sum(SD[s] * (b.site_xpos[site[s]] + b.site_xmat[site[s]].reshape(3, 3)[:, 0] * bear[s])[:2] for s in SD); n2 = float(v @ v)        # from the right pressure point to the left
                    if t_ > tB: piv["go"] += m.opt.timestep * tw_["rate"] / max(1e-9, abs(tw_["deg"]))
                    yr = piv["yaw"] + math.radians(tw_["deg"]) * min(1, piv["go"])
                    on_ = float(tB - .1 < t_ < tC and piv["stop"] is None)
                    yaw_i = float(np.clip(yaw_i + (yaw - yr) * m.opt.timestep * on_, -.2, .2))
                    tq = on_ * (tw_["k"] * (yaw - yr) + tw_["ki"] * yaw_i + tw_["kd"] * b.qvel[5])
                    fy = float(np.clip(tq / math.sqrt(n2), -tw_["most"] * M * G0, tw_["most"] * M * G0))
                    pair = fy * np.array([v[1], -v[0]]) / math.sqrt(n2)         # on the left foot's leg; the right gets the opposite
                for k, s in enumerate(SD):
                    w = hs[s]
                    if w > 0:
                        pt = b.site_xpos[site[s]] + b.site_xmat[site[s]].reshape(3, 3) @ np.array([bear[s], 0, 0])
                        mujoco.mj_jac(m, b, jac, None, pt, foot[s])
                        u -= jac[:, 6:].T @ (w * M * np.array([acc[0], acc[1], G0]) + (np.array([*(SD[s] * pair * 2 * min(hs.values())), 0]) if turning else np.array([SD[s] * fy * 2 * min(hs.values()), 0, 0])))
                for k, s in enumerate(SD):
                    if st[s][i]:
                        w = hs[s]
                        u[5 * k] += (gn["kt"] * roll + gn["kdt"] * b.qvel[3]) / ns
                        u[5 * k + 1] += (gn["kt"] * pitch + gn["kdt"] * b.qvel[4]) / ns
                        u[5 * k + 3] += w * M * G0 * dp[0]
                        u[5 * k + 4] -= w * M * G0 * dp[1]
                        if press:
                            Fz = max(Fs[s], .1 * M * G0); ah = ik.ah
                            lo, hi, l2, h2 = patch[s]
                            u[5 * k + 3] = np.clip(u[5 * k + 3], Fz * lo + ah * Fv[s][0], Fz * hi + ah * Fv[s][0])
                            u[5 * k + 4] = np.clip(u[5 * k + 4], -Fz * h2 - ah * Fv[s][1], -Fz * l2 - ah * Fv[s][1])
                if S: u = S.out(u, qr, dqr, gn["kp"], gn["kd"])
                d.ctrl[:] = np.clip(u, -lim, lim)
                if fall is None and r["t"][i] <= walk_end + cfg["hold_s"]:
                    use = np.maximum(use, np.abs(d.ctrl) / lim0); sat += np.abs(u) >= lim; steps += 1
                mujoco.mj_step(m, d)
                if S: S.read(d)
            roll, pitch = T._rp(d.qpos[3:7])
            if log is not None and i % 5 == 0:
                E = xi - xi_ref[i]
                log.append([round(float(r["t"][i]), 2), *("st" if st[s][i] else "SW" for s in SD), *np.round(np.degrees([roll, pitch, yaw]), 1), "E", *np.round(100 * E).astype(int), "xo", *np.round(100 * xi_off).astype(int),
                            "co", *np.round(100 * c_off).astype(int), "com-ref", *np.round(100 * (com - r["com"][i])).astype(int), "zoff", round(100 * z_off), "F", *(round(F[s] / 1000) for s in SD), "sh", *(round(float(sh[s][i]), 2) for s in SD),
                            "o", *(np.round(100 * G_[s]).astype(int).tolist() for s in SD), "real-tgt", *(np.round(100 * (real(s)[0] - (pose[s][0] if st[s][i] else sw_t[s][0]))).astype(int).tolist() for s in SD), "tau", *np.round(d.ctrl / 1000).astype(int), "e", *np.round(100 * (E - xi_off)).astype(int), "ft", *np.round(np.degrees([x for s in SD for x in real(s)[1:]])).astype(int), "pt", *np.round(np.degrees([x for s in SD for x in (pose[s][1:] if st[s][i] else sw_t[s][1:])])).astype(int)])
            if rec is not None and fall is None:                                # raw record for the step statistics
                R_ = {s: real(s) for s in SD}
                ext = [float(np.linalg.norm(d.xpos[foot[s]] - d.xpos[m.body(f"thigh_{s}").id]) / L) for s in SD]
                rec.append([r["t"][i], *(float(st[s][i]) for s in SD), *(xi - xi_ref[i] - xi_off), *(F[s] / (M * G0) for s in SD), *(v for s in SD for v in (*R_[s][0], *R_[s][1:])),
                            *(v for s in SD for v in ((*pose[s][0], *pose[s][1:]) if st[s][i] else (*goal[s][0], *goal[s][1:3]))), *ext, float((np.abs(d.ctrl) >= lim * .999).any()), yaw, d.qpos[2] - tp[2]])
            if fall is None: tilt = max(tilt, abs(roll), abs(pitch))
            F, other, pts, Fv = {s: 0.0 for s in SD}, False, {s: [] for s in SD}, {s: np.zeros(3) for s in SD}
            for ci in range(d.ncon):
                c = d.contact[ci]
                if ground not in (c.geom1, c.geom2): continue
                hit = [s for s in SD if sole[s] in (c.geom1, c.geom2)]
                if not hit: other = True; continue
                s, f6 = hit[0], np.zeros(6)
                mujoco.mj_contactForce(m, d, ci, f6)
                v = c.frame.reshape(3, 3).T @ f6[:3]
                v = v if v[2] > 0 else -v
                F[s] += v[2]; Fv[s] += v
                if c.dist < .003: pts[s].append(d.site_xmat[site[s]].reshape(3, 3).T @ (c.pos - d.site_xpos[site[s]]))
            for s in SD:                                                        # the part of the sole in contact, seen over the last moments
                if len(pts[s]) and st[s][i] and press != "sole":
                    X = np.array(pts[s]); bx = (X[:, 0].min() + inset, X[:, 0].max() - inset, X[:, 1].min() + inset, X[:, 1].max() - inset)
                    bx = (min(bx[0], bx[1]), max(bx[0], bx[1]), min(bx[2], bx[3]), max(bx[2], bx[3]))
                    old = patch[s]                                              # grows at once, shrinks slowly
                    patch[s] = (min(bx[0], old[0] + .05 * (bx[0] - old[0])), max(bx[1], old[1] + .05 * (bx[1] - old[1])),
                                min(bx[2], old[2] + .05 * (bx[2] - old[2])), max(bx[3], old[3] + .05 * (bx[3] - old[3])))
                elif not st[s][i] or press == "sole": patch[s] = (x0 + inset, x1 - inset, -yo + inset, yo - inset)
            Fs = S.force(F) if S else F                                         # foot force as the controller reads it
            if fall is None:
                pk = max(pk, *F.values())
                for s in SD:
                    pos = d.xpos[foot[s]][:2].copy()
                    if st[s][i] and F[s] > .2 * M * G0:
                        anch[s] = pos if anch[s] is None else anch[s]
                        slip[s] = max(slip[s], float(np.linalg.norm(pos - anch[s])))
                    else: anch[s] = None
                why = ("non-foot contact" if other else "tilt" if max(abs(roll), abs(pitch)) > math.radians(cfg["fall"]["tilt_deg"])
                       else "drop" if d.qpos[2] < tp[2] - cfg["fall"]["drop_m"] else None)
                if why: fall = {"t": round(float(r["t"][i]), 2), "why": why}
            if fall and r["t"][i] > fall["t"] + .3: break
        if init is not None: init["end"] = dict(zg=zg, q=d.qpos.copy(), v=d.qvel.copy(), feet={s: (real(s), bear[s]) for s in SD}, yaw=yaw, S=S, tilt=tilt, t=float(r["t"][min(i, N - 1)]), yaw0=0.0)
        gr = cfg["attribution"]["groups"]
        ix = {j: [T.JNAMES.index(j), 5 + T.JNAMES.index(j)] for j in T.JNAMES}
        return {"walked": fall is None, "fall": fall, "tilt_max_deg": round(math.degrees(tilt), 1), "slip_max_m": round(max(slip.values()), 3),
                "foot_force_peak_kn": round(float(pk) / 1000, 1), "weight_kn": round(M * G0 / 1000, 1),
                "torque_use": {k: round(float(max(use[i] for j in js for i in ix[j])), 2) for k, js in gr.items()},
                "at_limit_pct": {k: round(float(100 * max(sat[i] for j in js for i in ix[j]) / max(steps, 1)), 1) for k, js in gr.items()},
                "yaw_deg": round(math.degrees(math.atan2(2 * (d.qpos[3] * d.qpos[6] + d.qpos[4] * d.qpos[5]), 1 - 2 * (d.qpos[5] ** 2 + d.qpos[6] ** 2))), 1), "steps_re_aimed": catches, "walked_m": round(float(d.qpos[0]), 2), "sideways_m": round(float(d.qpos[1]), 2)}
    return run


def tour(T, parts=None, turn=None, bite=15.0, tries=40, **opt):
    """A walk made of parts (cycles, degrees to twist at the end of the part). Each part is planned afresh from where the suit stands, in a
    frame that points the way the suit now faces; the robot state, its sensors and the ground carry over. With `turn` the parts are made as it
    goes: one cycle and a twist of at most `bite` degrees each, until the suit faces `turn` degrees round (4 degrees short will do)."""
    SD = T.SIDES

    def run(p, terrain, loaded, tau_scale=None, frames=False):
        x0, y0, a = 0.0, 0.0, 0.0
        carry, out, t0, Gait0, cfg0, path = {}, [], 0.0, T.Gait, p["cfg"], []
        goal = 0.0
        try:
            done = False
            for n in range(tries if turn is not None else len(parts)):
                if turn is not None:
                    left = turn - math.degrees(a); done = abs(left) < 4
                    cyc, deg = 1, 0.0 if done else math.copysign(min(bite, abs(left)), left)
                    goal = math.degrees(a)
                else: cyc, deg = parts[n]
                W, f0 = T.gait_of(p, loaded), carry.get("feet")
                goal += deg
                need = goal - math.degrees(a)                                   # what is still missing, errors of earlier twists included
                tw = {"rate": 5.0, **(opt.get("twist") or {}), "deg": need}
                p["cfg"] = {**cfg0, "cycles": cyc, "hold_s": (1.0 + abs(need) / tw["rate"] + .8) if deg else cfg0["hold_s"]}
                if f0:                                                          # the plan starts on the footholds the suit stands on
                    def gait(p_, G, W_, f0=f0):
                        g = Gait0(p_, G, W_)
                        for s in SD:
                            y = SD[s] * g.hw
                            xn = W_["stride"] * (math.floor(g.off[s]) - g.off[s]) + g.ax + W_["stride"] * W_["duty"] / 2
                            (x, ry, rx), cx = f0[s]
                            g._place[(round(xn, 4), round(y, 4))] = float(x[0])
                            g._holds[(round(float(x[0]), 4), round(y, 4))] = (float(x[2]), ry, rx, cx, .1)
                        return g
                    T.Gait = gait
                init = {"frame": (x0, y0, a), **carry}
                r = simulate(T, **{**opt, "twist": tw if deg else None, "init": init})(p, terrain, loaded, tau_scale)
                e = init["end"]; out.append(r); c, s_ = math.cos(a), math.sin(a)
                path.append((round(x0 + c * e["q"][0] - s_ * e["q"][1], 2), round(y0 + s_ * e["q"][0] + c * e["q"][1], 2), round(math.degrees(a) + r["yaw_deg"], 1)))
                if r["fall"]:
                    r["fall"]["part"], r["fall"]["t"] = n, round(r["fall"]["t"] + t0, 2); break
                t0 += e["t"]
                if done: break
                h, f = e["yaw"], {s: e["feet"][s][0] for s in SD}               # next frame: along the heading, feet where the plan starts them
                mid = sum(f[s][0][:2] for s in SD) / 2
                g_ = T.gait_of(p, loaded); fwd = p["leg"]["ankle_forward"] + g_["stride"] * (g_["duty"] / 2 - .25)
                ch, sh_ = math.cos(h), math.sin(h); Rz = np.array([[ch, sh_], [-sh_, ch]])                   # old frame to new axes
                org = mid - Rz.T @ np.array([fwd, 0.0])
                q, v = e["q"].copy(), e["v"].copy()
                q[:2] = Rz @ (q[:2] - org); v[:2] = Rz @ v[:2]
                q4 = np.zeros(4); mujoco.mju_mulQuat(q4, np.array([math.cos(h / 2), 0, 0, -math.sin(h / 2)]), q[3:7]); q[3:7] = q4
                feet = {}
                for s in SD:
                    X, ry, rx = f[s]
                    up = np.array([math.sin(ry) * math.cos(rx), -math.sin(rx), math.cos(ry) * math.cos(rx)])
                    up[:2] = Rz @ up[:2]
                    feet[s] = ((np.array([*(Rz @ (X[:2] - org)), X[2]]), math.atan2(up[0], up[2]), -math.asin(up[1])), e["feet"][s][1])
                x0, y0, a = x0 + c * org[0] - s_ * org[1], y0 + s_ * org[0] + c * org[1], a + h
                carry = dict(q=q, v=v, feet=feet, S=e["S"], turned=h, zg=e["zg"])
        finally:
            T.Gait, p["cfg"] = Gait0, cfg0
        R = dict(out[-1])
        R["tilt_max_deg"] = max(x["tilt_max_deg"] for x in out); R["slip_max_m"] = max(x["slip_max_m"] for x in out)
        R["foot_force_peak_kn"] = max(x["foot_force_peak_kn"] for x in out)
        R["torque_use"] = {k: max(x["torque_use"][k] for x in out) for k in out[0]["torque_use"]}
        R["at_limit_pct"] = {k: max(x["at_limit_pct"][k] for x in out) for k in out[0]["at_limit_pct"]}
        R["turned"] = done or turn is None; R["parts"] = len(out); R["yaw_deg"], R["path"], R["time_s"] = path[-1][2], path, round(t0, 1)
        return R
    return run
