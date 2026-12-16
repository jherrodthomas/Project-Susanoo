"""What the suit's sensors would tell the balance layer, in place of the simulation's exact state. Each reading is late and carries a
fixed offset (calibration, alignment), slow drift and fast noise. `Sensed` keeps a second copy of the robot's state built only from those
readings; the controller works out everything (balance point, foot positions, gravity load) from that copy.
The sizes are assumptions for a generic suit, not measurements of chosen parts. Synthetic, no evidence credit."""
import math
from collections import deque
import numpy as np
import mujoco

TYPICAL = dict(
    q_off=.1, q_noise=.02,              # joint angles: fixed offset and fast noise, deg
    dq_noise=.01,                       # joint speeds: fast noise, rad/s
    tilt_off=.2, tilt_slow=.25,         # torso tilt: fixed offset and slow error, deg
    yaw_drift=.3,                       # heading against the local ground map: deg per root second, levelling off (see HOLDS)
    gyro_off=.002, gyro_noise=.005,     # turn rate, rad/s
    vel_off=.0, vel_slow=.03,           # estimated body speed: fixed and slow error, m/s
    pos_drift=.01,                      # position against the local ground map: m per root second, levelling off at about 2 cm
    f_gain=.05, f_off=.02, f_noise=.01, # foot force: gain error, offset and noise, as shares of reading / weight
    d_joint=2, d_body=6, d_force=10, d_out=2)       # delays, ms: joint readings, body estimate, foot force, command to torque
HOLDS = 10.                             # the suit maps the ground as it walks, so position and heading errors against nearby ground fade over this time, s
SLOW = .25                              # time over which a "slow" error changes, s


def spec(scale=1.0, delay=1.0, only=None, **over):
    """TYPICAL with every error times `scale` and every delay times `delay`; only: keep just these entries (by prefix)."""
    s = {k: v * (delay if k.startswith("d_") else scale) for k, v in TYPICAL.items()}
    if only: s = {k: v if k.startswith(tuple(only)) else 0.0 for k, v in s.items()}
    return {**s, **over}


class Sensed:
    """b: the robot state as the controller believes it (MjData)."""
    def __init__(self, m, d, seed, weight, sides, drive=True, ahead=True, soft=1.0, **kw):
        """drive: the joint loops run inside the motor drives on their own fresh joint readings, and only targets and extra torque travel
        late over the bus. ahead: the believed state is moved forward by the known delays. soft: scale on the joint gains."""
        self.drive, self.ahead, self.soft = drive, ahead, soft
        self.m, self.s, self.rng, self.W, self.sides = m, spec(**kw), np.random.default_rng([77, seed]), weight, sides
        s, g, r = self.s, self.rng.normal, math.radians
        n = m.nq - 7
        self.h = m.opt.timestep
        self.q_off = g(0, 1, n) * r(s["q_off"])
        self.t_off = g(0, 1, 2) * r(s["tilt_off"]); self.w_off = g(0, 1, 3) * s["gyro_off"]; self.v_off = g(0, 1, 3) * s["vel_off"]
        self.t_s, self.v_s = g(0, 1, 2) * r(s["tilt_slow"]), g(0, 1, 3) * s["vel_slow"]
        self.p, self.yaw = np.zeros(3), 0.0
        self.fg, self.fo = {x: 1 + g() * s["f_gain"] for x in sides}, {x: g() * s["f_off"] * weight for x in sides}
        k = lambda ms: int(round(ms / 1000 / self.h))                           # noqa: E731
        self.kj, self.kb, self.ku = k(s["d_joint"]), k(s["d_body"]), k(s["d_out"])
        self.kf = int(round(s["d_force"] / 10))                                 # foot force is read once per 10 ms control step
        self.S, self.U = deque(maxlen=max(self.kj, self.kb) + 1), deque(maxlen=self.ku + 1)
        self.Fh = deque(maxlen=self.kf + 1)
        self.b = mujoco.MjData(m)
        self.read(d)

    def read(self, d):
        """Take one set of readings from the true state d and rebuild the believed state."""
        s, g, m, b, r = self.s, self.rng.normal, self.m, self.b, math.radians
        a = math.exp(-self.h / SLOW); c = math.sqrt(1 - a * a); w = math.sqrt(self.h)
        self.t_s = a * self.t_s + c * g(0, 1, 2) * r(s["tilt_slow"]); self.v_s = a * self.v_s + c * g(0, 1, 3) * s["vel_slow"]
        f = 1 - self.h / HOLDS
        self.p = f * self.p + w * g(0, 1, 3) * s["pos_drift"]; self.yaw = f * self.yaw + w * g() * r(s["yaw_drift"])
        self.S.append((d.qpos.copy(), d.qvel.copy()))
        (qj, vj), (qb, vb) = (self.S[max(0, len(self.S) - 1 - k)] for k in (self.kj, self.kb))
        fb, fj = (self.kb + self.ku) * self.h * self.ahead, (self.kj + self.ku) * self.h * self.ahead
        b.qpos[:3] = qb[:3] + self.p
        e, q1 = np.array([*(self.t_off + self.t_s), self.yaw]), np.zeros(4)     # small turn about the world axes
        an = float(np.linalg.norm(e)); dq = np.array([math.cos(an / 2), *(math.sin(an / 2) * e / an)]) if an > 0 else np.array([1., 0, 0, 0])
        mujoco.mju_mulQuat(q1, dq, qb[3:7]); b.qpos[3:7] = q1
        nq, nv = g(0, 1, m.nq - 7) * r(s["q_noise"]), g(0, 1, m.nv - 6) * s["dq_noise"]
        self.q, self.dq = d.qpos[7:] + self.q_off + nq, d.qvel[6:] + nv          # what each drive reads at its own joint
        b.qvel[:3] = vb[:3] + self.v_off + self.v_s
        b.qvel[3:6] = vb[3:6] + self.w_off + g(0, 1, 3) * s["gyro_noise"]
        b.qvel[6:] = vj[6:] + nv
        b.qpos[7:] = qj[7:] + self.q_off + nq + fj * b.qvel[6:]
        if fb:                                                                  # where the body will be when the command takes effect
            b.qpos[:3] += fb * b.qvel[:3]
            q2 = b.qpos[3:7].copy(); mujoco.mju_quatIntegrate(q2, b.qvel[3:6], fb); b.qpos[3:7] = q2
        mujoco.mj_kinematics(m, b); mujoco.mj_comPos(m, b); mujoco.mj_comVel(m, b)
        mujoco.mj_rne(m, b, 0, b.qfrc_bias); mujoco.mj_subtreeVel(m, b)

    def move(self, m, d, a):
        """Carry on in a new walking frame turned by a (d: the true state in that frame). The suit's sensors stay the same."""
        c, s_ = math.cos(a), math.sin(a); Rz = np.array([[c, s_, 0], [-s_, c, 0], [0, 0, 1]])
        self.m, self.b, self.p, self.v_s = m, mujoco.MjData(m), Rz @ self.p, Rz @ self.v_s
        self.S.clear(); self.U.clear(); self.Fh.clear()
        self.read(d)

    def force(self, F):
        """Foot force as read: late, with gain error, offset and noise."""
        self.Fh.append(dict(F)); f = self.Fh[0]
        return {x: max(0.0, f[x] * self.fg[x] + self.fo[x] + self.rng.normal() * self.s["f_noise"] * self.W) if any(self.s[k] for k in ("f_gain", "f_off", "f_noise")) else f[x] for x in self.sides}

    def out(self, u, qr, dqr, kp, kd):
        """Joint torque asked for. u: everything except the joint loops; qr, dqr: joint targets."""
        kp, kd = kp * self.soft, kd * self.soft
        n = len(u)
        if not self.drive: u = u + kp * (qr - self.b.qpos[7:]) + kd * (dqr - self.b.qvel[6:])
        self.U.append(np.r_[u, qr, dqr]); u, qr, dqr = np.split(self.U[0], [n, 2 * n])
        return u + kp * (qr - self.q) + kd * (dqr - self.dq) if self.drive else u
