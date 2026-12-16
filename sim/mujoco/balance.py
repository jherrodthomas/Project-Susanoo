"""Balance layer of the level-2 terrain walk (sim/mujoco/terrain.py): foothold support, catching steps and stance torques.

The walking pattern (terrain.reference) is a plan made before the walk. This layer follows it and corrects it as the run
goes, once per pattern step (`Balance.tick`) and once per physics step (`Balance.torque`):
  - feel: a planted foot's target is the pose the foot really has; once seated it may turn only a little more. A foot
    that finds no ground keeps reaching down, and one that lands early stays where it is;
  - catch: when the capture point drifts more than catch.start_m from the plan, the swinging foot is re-aimed so that the
    pressure point under the new foothold, not the ankle, lands where it is needed, and the body's path moves with it;
  - level: the body height follows the mean of both footholds, smoothed, not the ground under a swinging foot;
  - shift: with both feet down, weight moves between them before the ankles are used.
Footholds are chosen for support: the sole is rested on the ground as a rigid plate under its load (`rest`), and scored
by how far that support reaches around the load point (`margin`).

Drafted by the AI assistant (I0); settings in sim/mujoco/terrain.yaml, balance:. The layer is given the true body motion,
foot poses and contact forces and the true ground: no sensor noise, delay or mapping error. Synthetic, no evidence credit.
"""
from __future__ import annotations

import math

import mujoco
import numpy as np

SIDES = {"left": 1, "right": -1}
G0 = 9.81


# ------------------------------------------------------------------------------------------------ foothold support
def hull(P) -> list:
    """Convex hull of 2D points, counter-clockwise."""
    P = sorted({(round(float(a), 6), round(float(b), 6)) for a, b in P})
    if len(P) < 3:
        return P

    def half(pts):
        out = []
        for q in pts:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (q[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0])) <= 1e-12:
                out.pop()
            out.append(q)
        return out[:-1]
    return half(P) + half(P[::-1])


def margin(P, p) -> float:
    """Distance from p to the nearest edge of the convex hull of the 2D points P (negative outside)."""
    H = hull(P)
    if len(H) < 3:
        return -0.05
    return min(((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / math.hypot(b[0] - a[0], b[1] - a[1])
               for a, b in zip(H, H[1:] + H[:1]))


def rest(Q, z, p) -> tuple[float, float, float]:
    """Plane (height, slope along x, slope along y) of a rigid plate resting on the heights z at the rectangular grid Q and
    loaded at p: the lowest plane at p that clears every point. Exchange method: a triangle of contacts around p, swapped
    until nothing pokes through."""
    x, y, h = Q[:, 0].tolist(), Q[:, 1].tolist(), z.tolist()
    px, py = p

    def shares(a, b, c):                                      # smallest share of the load at p on the three contacts
        D = (x[b] - x[a]) * (y[c] - y[a]) - (x[c] - x[a]) * (y[b] - y[a])
        if abs(D) < 1e-9:
            return None
        v = ((px - x[a]) * (y[c] - y[a]) - (x[c] - x[a]) * (py - y[a])) / D
        w = ((x[b] - x[a]) * (py - y[a]) - (px - x[a]) * (y[b] - y[a])) / D
        return min(1 - v - w, v, w)

    corner = lambda a, b: int(np.argmin(np.abs(Q - [a, b]).sum(1)))           # noqa: E731
    x0, x1, y0, y1 = min(x), max(x), min(y), max(y)
    k = [corner(x0, y0), corner(x1, y0), corner(x1, y1), corner(x0, y1)]
    t = next(t for t in ([k[0], k[1], k[2]], [k[0], k[2], k[3]], [k[0], k[1], k[3]], [k[1], k[2], k[3]]) if shares(*t) > -1e-9)
    for _ in range(200):
        a, b, e = t
        D = (x[b] - x[a]) * (y[e] - y[a]) - (x[e] - x[a]) * (y[b] - y[a])
        sx = ((h[b] - h[a]) * (y[e] - y[a]) - (h[e] - h[a]) * (y[b] - y[a])) / D
        sy = ((x[b] - x[a]) * (h[e] - h[a]) - (x[e] - x[a]) * (h[b] - h[a])) / D
        c = (h[a] - sx * x[a] - sy * y[a], sx, sy)
        gap = c[0] + Q[:, 0] * sx + Q[:, 1] * sy - z
        q = int(gap.argmin())
        if gap[q] > -1e-7:
            break
        best = None
        for i in range(3):
            u = t.copy()
            u[i] = q
            w = shares(*u)
            if w is not None and (best is None or w > best[0]):
                best = (w, u)
        t = best[1]
    return c


# --------------------------------------------------------------------------------------------------- balance layer
class Balance:
    """One run's balance layer. r: the walking pattern (terrain.reference); gait: its foothold planner; ik: leg kinematics;
    m, d: the MuJoCo model and data, d in the pattern's first pose. `tp` is the torso target of the last tick."""

    def __init__(self, p: dict, gait, ik, W: dict, r: dict, m, d):
        self.b, self.gains = p["cfg"]["balance"], p["cfg"]["gains"]
        self.gait, self.ik, self.W, self.r, self.m, self.d = gait, ik, W, r, m, d
        self.dt, self.N = r["dt"], len(r["t"])
        self.M, self.jac = float(sum(m.body_mass)), np.zeros((3, m.nv))
        self.site = {s: m.site(f"sole_{s}").id for s in SIDES}
        self.body = {s: m.body(f"foot_{s}").id for s in SIDES}
        self.om = om = math.sqrt(G0 / r["zc"])
        self.xi_ref = r["com"] + np.gradient(r["com"], self.dt, axis=0) / om          # planned capture point
        self.Q = np.array([(a, c) for a in np.linspace(gait.x0, gait.x1, 13) for c in np.linspace(-gait.yo, gait.yo, 5)])
        N = self.N
        self.planted = {s: np.array([f[s][5] is None for f in r["feet"]]) for s in SIDES}
        self.share = {s: np.array([x[s] for x in r["share"]]) for s in SIDES}
        self.land_at = {s: np.array([i + int(np.argmax(np.r_[self.planted[s][i:], True])) for i in range(N)]) for s in SIDES}
        self.lift_at = {s: np.array([i + int(np.argmin(np.r_[self.planted[s][i:], False])) for i in range(N)]) for s in SIDES}
        a = 1 - math.exp(-om * p["T"] / 2)                    # what a foot's offset is worth to the balance, when the steps
        self.worth = a + (1 - a) * self.b["catch"]["keep"]    # after it go back to the planned line by `keep` each
        self._level_body(p["links"]["joints_m"]["left"]["hip"][2])
        self.off = {s: np.zeros(3) for s in SIDES}            # each foothold's pressure point, from the plan
        self.last = np.zeros(3)                               # the same for the last foot that landed
        self.pose = {s: [self._plan(0, s), *r["feet"][0][s][3:5]] for s in SIDES}      # planted: target position, ry, rx
        self.seated = {s: tuple(r["feet"][0][s][3:5]) for s in SIDES}                  # its turn when it seated
        self.loaded_for = {s: 99 for s in SIDES}              # ticks since the foot took load
        self.bear = {s: r["feet"][0][s][6] for s in SIDES}    # pressure point ahead of the ankle
        self.reach = {s: 0.0 for s in SIDES}                  # how far a foot that found no ground has reached down
        self.start, self.goal, self.want, self.lifted = {}, {}, {}, {s: 0 for s in SIDES}
        self.c_off, self.z_off, self.re_aimed, self.tp = np.zeros(2), 0.0, 0, r["torso"][0].copy()

    # ---------------------------------------------------------------------------------------------- plan and feet
    def _plan(self, i, s):
        return np.array(self.r["feet"][min(i, self.N - 1)][s][:3])

    def _level_body(self, hip0):
        """The plan's body height replaced by the mean of both footholds (a swinging foot counted on its way from one to the
        next), smoothed; and the run started standing on the ground, not sunk into it."""
        r, n, base = self.r, self.b["level_steps"], 0.0
        for s in SIDES:
            z, st, at = [f[s][2] for f in r["feet"]], self.planted[s], self.land_at[s]
            h = np.zeros(self.N)
            for i in range(self.N):
                if st[i]:
                    h[i] = z[i]
                else:
                    g, left = r["feet"][i][s][5], i - 1 - int(np.argmax(st[:i][::-1]))
                    h[i] = (1 - g) * z[left] + g * z[min(at[i], self.N - 1)]
            base = base + 0.5 * h
        k = np.hanning(2 * n + 3)[1:-1]
        k /= k.sum()
        r["torso"][:, 2] = np.convolve(np.pad(base, n, mode="edge"), k, "valid") + hip0 - self.W["crouch"]
        m, d = self.m, self.d
        d.qpos[2] = r["torso"][0][2]
        mujoco.mj_forward(m, d)
        for _ in range(20):
            deep = min([d.contact[k].dist for k in range(d.ncon)], default=0.0)
            if deep > -0.002:
                break
            d.qpos[2] -= deep
            mujoco.mj_forward(m, d)

    def _real(self, s):
        """(sole position, ry, rx) of a foot as it is."""
        R = self.d.site_xmat[self.site[s]].reshape(3, 3)
        return self.d.site_xpos[self.site[s]].copy(), math.atan2(R[0, 2], R[2, 2]), -math.asin(max(-1, min(1, R[1, 2])))

    def _offset(self, i, s, x, bear):
        """Pressure point, from the plan, of foot s with its sole at x and bearing `bear` ahead of the ankle."""
        j = i if self.planted[s][i] else min(self.land_at[s][i], self.N - 1)
        return x - self._plan(j, s) + [bear - self.r["feet"][j][s][6], 0, 0]

    def _worth(self, i, s):
        """What a swinging foot's offset is worth to the balance: all of it if this is its last step."""
        return 1.0 if self.lift_at[s][min(self.N - 1, self.land_at[s][i])] >= self.N - 1 else self.worth

    def _aim(self, s, i, u, late=False):
        """Send swinging foot s to its planned place moved by u, or to better support close to it."""
        c, q, j = self.b["catch"], next(x for x in SIDES if x != s), self.land_at[s][i]
        zp = self._plan(j, s)[:2] + u + [self.r["feet"][min(j, self.N - 1)][s][6], 0]     # where the pressure point should be
        t, o = zp - [self.want[s][3], 0], self.pose[q][0][:2]
        t[1] = o[1] + SIDES[s] * min(c["width_m"][1], max(c["width_m"][0], SIDES[s] * (t[1] - o[1])))
        t[0] = o[0] + min(c["ahead_m"][1], max(c["ahead_m"][0], t[0] - o[0]))
        best = None
        for dx in ((-0.06, 0, 0.06) if late else (-0.18, -0.12, -0.06, 0, 0.06, 0.12, 0.18)):
            for dy in ((0,) if late else (-0.08, 0, 0.08)):
                X = np.round(t + [dx, dy], 2)
                h = self.gait.hold(*X)
                v = (min(h[4], 0.15) - c["tilt_cost"] * math.hypot(h[1], h[2])
                     - c["miss_cost"] * math.hypot(X[0] + h[3] - zp[0], 1.5 * (X[1] - zp[1])))
                if best is None or v > best[0]:
                    best = (v, X, h)
        _, X, h = best
        if np.linalg.norm(X - self.want[s][0][:2]) > 0.02:
            self.want[s] = [np.array([*X, h[0]]), h[1], h[2], h[3]]
            self.re_aimed += 1

    def _swing(self, i, s):
        """Target (position, ry, rx) of a swinging foot at step i on the way to its present goal, clear of the ground ahead."""
        f, (B, b1, b2, _) = self.r["feet"][min(i, self.N - 1)][s], self.goal[s]
        if f[5] is None:
            return B, b1, b2
        q, (A, a1, a2), Q = f[5], self.start[s], self.Q
        ry, rx = a1 + (b1 - a1) * q, a2 + (b2 - a2) * q
        X = A[:2] + np.outer(np.linspace(q, min(1, q + 0.35), 6), (B - A)[:2])
        need = self.gait.G.heights(X[:, :1] + Q[:, 0], X[:, 1:] + Q[:, 1]) + math.tan(ry) * Q[:, 0] - math.tan(rx) * Q[:, 1]
        z = max(A[2] + (B[2] - A[2]) * q, float(need.max()) if q < 0.95 else -math.inf)
        return np.array([*(A[:2] + (B - A)[:2] * q), z + self.W["lift"] * math.sin(math.pi * q)]), ry, rx

    def _joints(self, i, now, tp, Rz):
        """Joint targets at step i, the feet planted as at step `now`."""
        out = np.zeros(10)
        for k, s in enumerate(SIDES):
            x, ry, rx = (self.pose[s][0] - [0, 0, self.reach[s]], *self.pose[s][1:]) if self.planted[s][now] else self._swing(i, s)
            out[5 * k:5 * k + 5] = self.ik.leg(s, tp, x, ry, rx, Rz)
        return out

    def _weights(self, i):
        """Share of the (discounted) future weight each foot carries before it next lifts."""
        out, dec = {}, math.exp(-self.om * self.dt)
        for s in SIDES:
            a, b = i, self.lift_at[s][i] if self.planted[s][i] else i
            out[s] = float((self.share[s][a:b] * np.exp(-self.om * self.dt * np.arange(b - a))).sum() * (1 - dec))
            if b >= self.N:
                out[s] += float(self.share[s][-1] * math.exp(-self.om * self.dt * (b - a)))
        return out

    # ------------------------------------------------------------------------------------------- every pattern step
    def tick(self, i: int, F: dict) -> None:
        """Update the footholds, the body's path and the joint targets for pattern step i; F: ground force on each foot."""
        m, d, r, b, dt, om, N = self.m, self.d, self.r, self.b, self.dt, self.om, self.N
        mujoco.mj_subtreeVel(m, d)
        com = d.subtree_com[1][:2].copy()
        xi = d.subtree_com[1][:2] + d.subtree_linvel[1][:2] / om
        w, x, y, z = d.qpos[3:7]
        yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y ** 2 + z ** 2))
        Rz = np.array([[math.cos(yaw), -math.sin(yaw), 0], [math.sin(yaw), math.cos(yaw), 0], [0, 0, 1]])
        swing = [s for s in SIDES if not self.planted[s][i]]
        self._lift_and_land(i)
        ahead = self._weights(i)
        if swing:
            self._catch(i, swing[0], xi, ahead)
        for s in swing:                                       # the target moves smoothly to where it should be
            if r["feet"][i][s][5] <= 0.7:
                g, w_ = self.goal[s], self.want[s]
                self.goal[s] = [g[k] + 0.2 * (w_[k] - g[k]) for k in range(4)]
        self._feel(i, F)
        # the body's path moves with the footholds: the capture point where they need it, pulled a little to where it is
        off = {s: self.off[s] if self.planted[s][i] else self._offset(i, s, self.goal[s][0], self.goal[s][3]) for s in SIDES}
        newest = self._worth(i, swing[0]) * off[swing[0]] if swing else b["catch"]["keep"] * self.last
        down = [s for s in SIDES if self.planted[s][i]]
        self.xi_off = sum(ahead[s] * off[s][:2] for s in down) + (1 - sum(ahead[s] for s in down)) * newest[:2]
        p_off = sum(self.share[s][i] * off[s][:2] for s in SIDES)
        self.acc = r["acc"][i] + om * om * (self.c_off - p_off)
        self.c_off = self.c_off + om * dt * (self.xi_off - self.c_off)
        self.c_off = self.c_off + b["follow"] * (com - r["com"][i] - self.c_off)
        tp = r["torso"][i] + [*self.c_off, 0]
        zt, L = sum(0.5 * off[s][2] for s in SIDES), b["leg_max"] * (self.ik.L1 + self.ik.L2)
        for s in SIDES:                                       # lowered where a leg would stretch past leg_max
            P = self.pose[s][0] if self.planted[s][i] else self.goal[s][0]
            if self.share[s][min(N - 1, i + 15)] > 0 or self.planted[s][i]:
                h = tp[:2] + (Rz @ [0, SIDES[s] * self.ik.hw, 0])[:2] - P[:2]
                zt = min(zt, P[2] + self.ik.ah + math.sqrt(max(0.1, L ** 2 - float(h @ h))) - r["torso"][i][2])
        self.z_off += float(np.clip(0.15 * (zt - self.z_off), -0.006, 0.006))
        tp[2] += self.z_off
        self.tp = tp
        # joint targets and speeds, the speeds limited
        self.q = self._joints(i, i, tp, Rz)
        nxt = tp + (r["torso"][min(i + 1, N - 1)] - r["torso"][i]) + [*(om * dt * (self.xi_off - self.c_off)), 0]
        vmax = b["joint_speed_max_rad_s"]
        self.dq = np.clip((self._joints(i + 1, i, nxt, Rz) - self.q) / dt, -vmax, vmax)
        self.swing_to = {s: self._swing(i, s) for s in swing}
        Rt = d.xmat[1].reshape(3, 3)
        wb = Rt @ d.qvel[3:6] * dt
        Rn = (np.eye(3) + np.array([[0, -wb[2], wb[1]], [wb[2], 0, -wb[0]], [-wb[1], wb[0], 0]])) @ Rt
        for k, s in enumerate(SIDES):
            j = slice(5 * k, 5 * k + 5)
            if i + 1 < N and self.planted[s][i] != self.planted[s][i + 1]:
                self.dq[j] = 0
            if s in swing:                                    # a swinging leg's speed, with the body moving as it really is
                v = np.subtract(self.ik.leg(s, d.qpos[:3] + d.qvel[:3] * dt, *self._swing(i + 1, s), Rn),
                                self.ik.leg(s, d.qpos[:3], *self.swing_to[s], Rt)) / dt
                self.dq[j] = np.clip(v, -vmax, vmax)
        self.yaw = yaw

    def _lift_and_land(self, i):
        for s in SIDES:
            st = self.planted[s]
            if not st[i] and (i == 0 or st[i - 1]):           # lifts: from where it really is, to its planned place
                self.lifted[s], j = i, self.land_at[s][i]
                self.start[s] = self._real(s)
                f = self.r["feet"][min(j, self.N - 1)][s]
                self.want[s] = [self._plan(j, s), f[3], f[4], f[6]]
                if np.abs(self.last[:2]).max() > 0.02:        # the last step was moved: go back to the line by `keep`
                    self._aim(s, i, self.b["catch"]["keep"] * self.last[:2])
                self.goal[s] = [self.want[s][0].copy(), *self.want[s][1:]]
            elif st[i] and i and not st[i - 1]:               # should have landed
                g = self.goal[s]
                self.pose[s], self.bear[s] = [g[0].copy(), g[1], g[2]], g[3]
                self.reach[s], self.loaded_for[s] = 0.0, 0
                self.off[s] = self._offset(i, s, g[0], g[3])
                self.last = self.off[s].copy()

    def _catch(self, i, s, xi, ahead):
        """Re-aim swinging foot s when the capture point has left the plan by more than the catch threshold."""
        c, q = self.b["catch"], next(x for x in SIDES if x != s)
        n, j, done = self.land_at[s][i] - self.lifted[s], self.land_at[s][i], i - self.lifted[s]
        if done % 6 != 3 or done >= 0.7 * n or j >= self.N:
            return
        lam, worth = max(0.15, 1 - ahead[q]), self._worth(i, s)
        u0 = c["keep"] * self.last[:2]                        # where the step goes if nothing is wrong
        now = self._offset(i, s, self.want[s][0], self.want[s][3])[:2]                # where it is going already
        e = xi - self.xi_ref[i] - (ahead[q] * self.off[q][:2] + lam * worth * now)
        if float(np.linalg.norm(e)) > c["start_m"]:
            self._aim(s, i, u0 + np.clip(now - u0 + e / lam / worth, -c["most_m"], c["most_m"]), done > 0.45 * n)

    def _feel(self, i, F):
        b, Mg = self.b["feel"], self.M * G0
        for s in SIDES:
            if self.planted[s][i]:
                if F[s] > 0.05 * Mg:                          # the target follows the foot where it really is
                    x, ry, rx = self._real(s)
                    P = self.pose[s]
                    self.loaded_for[s] += 1
                    if self.loaded_for[s] == b["seat_steps"]:
                        self.seated[s] = (ry, rx)
                    if self.loaded_for[s] >= b["seat_steps"]:
                        ry, rx = (a + float(np.clip(v - a, -b["turn_rad"], b["turn_rad"])) for a, v in zip(self.seated[s], (ry, rx)))
                    P[0] = P[0] + 0.3 * (x - P[0])
                    P[1] += 0.3 * (ry - P[1])
                    P[2] += 0.3 * (rx - P[2])
                    self.reach[s] = 0.0
                    self.off[s] = self._offset(i, s, P[0], self.bear[s])
                elif self.share[s][i] > 0:                    # no ground yet: reach down
                    self.reach[s] = min(b["reach_m"], self.reach[s] + b["reach_m_s"] * self.dt)
            elif F[s] > 0.1 * Mg and self.r["feet"][i][s][5] > 0.7:                   # early touch: stop here
                self.goal[s] = [*self._real(s), self.goal[s][3]]

    # ------------------------------------------------------------------------------------------- every physics step
    def torque(self, i: int, F: dict, roll: float, pitch: float) -> np.ndarray:
        """Joint torques before clipping: position servo, each stance foot's share of the weight, the torso kept level by
        the stance hips, and capture-point feedback by weight shift first and then by the ankles."""
        m, d, g, b, Mg = self.m, self.d, self.gains, self.b["shift"], self.M * G0
        Rt, qr = d.xmat[1].reshape(3, 3), self.q.copy()
        for k, s in enumerate(SIDES):                         # a swinging foot: steered from the torso as it is
            if s in self.swing_to:
                qr[5 * k:5 * k + 5] = self.ik.leg(s, d.qpos[:3], *self.swing_to[s], Rt)
        u = g["kp"] * (qr - d.qpos[7:]) + g["kd"] * (self.dq - d.qvel[6:]) + d.qfrc_bias[6:]
        mujoco.mj_subtreeVel(m, d)
        e = d.subtree_com[1][:2] + d.subtree_linvel[1][:2] / self.om - self.xi_ref[i] - self.xi_off
        ankle = np.array([b["ankle_m"][0], b["ankle_m"][1]])
        dp = np.clip(g["kxi"] * e, -ankle, ankle)
        w = {s: float(self.share[s][i]) for s in SIDES}
        ns, twist = sum(bool(self.planted[s][i]) for s in SIDES), 0.0
        if ns == 2:
            if min(F.values()) > 0.03 * Mg:                   # weight moves between the feet before the ankles are used
                v = np.subtract(*(d.site_xpos[self.site[s]][:2] for s in SIDES))
                dp, w0 = np.clip(g["kxi"] * e, -b["feet_m"], b["feet_m"]), w["left"]
                w1 = min(0.95, max(0.05, w0 + float(dp @ v) / float(v @ v))) if 0.05 < w0 < 0.95 else w0
                w, dp = {"left": w1, "right": 1 - w1}, np.clip(dp - (w1 - w0) * v, -ankle, ankle)
            # pushed fore and aft against a twist
            twist = float(np.clip((g["kyaw"] * self.yaw + 0.35 * g["kyaw"] * d.qvel[5]) / (2 * self.ik.hw), -0.25 * Mg, 0.25 * Mg))
        for k, s in enumerate(SIDES):
            if w[s] > 0:
                pt = d.site_xpos[self.site[s]] + d.site_xmat[self.site[s]].reshape(3, 3) @ np.array([self.bear[s], 0, 0])
                mujoco.mj_jac(m, d, self.jac, None, pt, self.body[s])
                u -= self.jac[:, 6:].T @ (w[s] * self.M * np.array([self.acc[0], self.acc[1], G0])
                                          + np.array([SIDES[s] * twist * 2 * min(w.values()), 0, 0]))
        for k, s in enumerate(SIDES):
            if self.planted[s][i]:
                u[5 * k] += (g["kt"] * roll + g["kdt"] * d.qvel[3]) / ns
                u[5 * k + 1] += (g["kt"] * pitch + g["kdt"] * d.qvel[4]) / ns
                u[5 * k + 3] += w[s] * Mg * dp[0]
                u[5 * k + 4] -= w[s] * Mg * dp[1]
        return u
