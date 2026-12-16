"""Camera-guided docking of SUS-A1 on the CL-06C roof bay, on PX4 v1.16.2 SITL (SIH quadrotor).

Synthetic, no evidence credit. Usage (repo copy on PYTHONPATH):
  python camera.py PX4_DIR GROUP RUN | jobs | collect | bench

A frame of the dock deck is rendered from the simulator's true pose, degraded (blur, noise, brightness, gimbal error,
delay) and given to OpenCV's ArUco detector. A companion-computer guidance loop then steers in OFFBOARD mode:
track the marker, wait until settled, descend, pull up if the final check fails, divert if the marker stays lost.
Truth is used only to render frames, to emulate the seat sensor, and to score. No wind, rotor wash or dock contact.
"""
import json
import math
import os
import sys
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np

import sim.uav.harness as H
from uav import AIRFRAME, CAPTURE_M, NAN, recover

HERE = Path(__file__).parent
# Position gains up, and the estimator told how noisy the motion sensors really are. Chosen from a hover test, used for every run here.
TUNE = {"MPC_XY_P": 1.5, "MPC_XY_VEL_P_ACC": 3.0, "MPC_XY_VEL_I_ACC": 1.0, "MPC_XY_VEL_D_ACC": 0.2,
        "EKF2_ACC_NOISE": 0.35, "EKF2_GYR_NOISE": 0.1, "EKF2_TAU_VEL": 0.1, "EKF2_TAU_POS": 0.1}
cv2.setNumThreads(1)
W, HT, HFOV = 1280, 960, math.radians(70)
F = W / 2 / math.tan(HFOV / 2)
K = np.array([[F, 0, W / 2], [0, F, HT / 2], [0, 0, 1]])
# Lens from the aircraft centre, and above the deck when docked, with the gimbal pointing straight down. The landing frame's front
# bar (forward 114-126 mm, 25 mm below the lens) then stays just outside the 27.7 deg half view, so it is not rendered.
CAM_FWD, CAM_UP = 0.096, 0.041
TAGS = {0: (0.0, 0.002, 0.088), 1: (0.0, 0.106, 0.034)}                         # id: lateral (right), forward, black size [m] on the deck
DICT = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_16h5)
PX_M = 2500                                                                     # texture resolution, pixels per metre
DECK = 0.66


def texture():
    n = int(DECK * PX_M)
    t = np.full((n, n), 70, np.uint8)                                           # dark grey deck
    t[:: PX_M // 20] = 60
    for k, (x, f, s) in TAGS.items():
        px = int(round(s * PX_M))
        b = int(round((0.104 - 0.088) / 2 * PX_M)) if k == 0 else int(0.004 * PX_M)
        c, r = int((x + DECK / 2) * PX_M), int((DECK / 2 - f) * PX_M)
        t[r - px // 2 - b:r - px // 2 + px + b, c - px // 2 - b:c - px // 2 + px + b] = 235
        t[r - px // 2:r - px // 2 + px, c - px // 2:c - px // 2 + px] = cv2.aruco.generateImageMarker(DICT, k, px)
    return t


class Camera:
    """Renders and detects. Frame axes on the deck: right, forward (dock yaw), up."""

    def __init__(self, rng):
        self.rng = rng
        self.tex = texture()
        self.small = cv2.resize(self.tex, None, fx=0.2, fy=0.2, interpolation=cv2.INTER_AREA)
        p = cv2.aruco.DetectorParameters()
        p.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        p.minMarkerPerimeterRate = 0.03
        p.errorCorrectionRate = 0.0                                             # 16h5 is easily confused, so accept exact codes only
        self.det = cv2.aruco.ArucoDetector(DICT, p)
        self.bias = np.radians(rng.normal(0, 0.7, 2))                           # gimbal levelling error, fixed for a flight
        self.covered = False
        self.noise = np.empty((HT + 64, W + 64), np.int16)
        cv2.randn(self.noise, 0, 6)

    def render(self, right, fwd, up, yaw, speed):
        """Camera centre relative to the dock centre; yaw clockwise from the dock's forward axis."""
        a, b = self.bias + np.radians(self.rng.normal(0, 0.15, 2))
        c, s = math.cos(yaw), math.sin(yaw)
        # camera axes: x right, y back (image down), z down
        R = np.array([[c, -s, 0], [-s, -c, 0], [0, 0, -1.0]])
        R = cv2.Rodrigues(np.array([a, b, 0.0]))[0] @ R
        P = K @ np.column_stack([R[:, 0], R[:, 1], -R @ np.array([right, fwd, up])])
        tex, k = (self.small, PX_M * 0.2) if up > 1.2 else (self.tex, PX_M)
        M = P @ np.array([[1 / k, 0, -DECK / 2], [0, -1 / k, DECK / 2], [0, 0, 1.0]])
        g = self.rng.uniform(0.6, 1.2)
        img = cv2.warpPerspective(tex, M, (W, HT), flags=cv2.INTER_AREA if up > 2 else cv2.INTER_LINEAR, borderValue=120)
        if self.covered:
            img[:] = 90
        sig = 0.8 + 0.5 * speed * 0.004 * F / max(up, 0.05)                     # focus plus 4 ms of motion blur
        img = cv2.GaussianBlur(img, (0, 0), min(sig, 12))
        dy, dx = self.rng.integers(0, 64, 2)                                    # a random window of a fixed noise field, sigma 6
        return cv2.add(cv2.convertScaleAbs(img, alpha=g), self.noise[dy:dy + HT, dx:dx + W], dtype=cv2.CV_8U)

    def detect(self, img):
        """Dock centre relative to the camera in camera-level axes (right, forward, down), or None."""
        corners, ids, _ = self.det.detectMarkers(img)
        best = None
        for c, i in zip(corners, [] if ids is None else ids.ravel()):
            if int(i) not in TAGS:
                continue
            x, f, s = TAGS[int(i)]
            obj = np.array([[-s, s, 0], [s, s, 0], [s, -s, 0], [-s, -s, 0]], np.float32) / 2
            ok, r, t = cv2.solvePnP(obj, c.reshape(4, 2), K, None, flags=cv2.SOLVEPNP_IPPE_SQUARE)
            px = cv2.arcLength(c.reshape(4, 1, 2), True) / 4
            if ok and px >= 14 and (best is None or px > best[0]):
                u = c.reshape(4, 2)
                d = u[1] + u[2] - u[0] - u[3]                                   # marker's right-hand direction in the image
                yaw = math.atan2(d[1], d[0])
                # marker centre from its position in the image; range from its size
                m = u.mean(0)
                z = F * s / px
                off = np.array([x * math.cos(yaw) + f * math.sin(yaw), f * math.cos(yaw) - x * math.sin(yaw)])
                best = (px, np.array([(m[0] - W / 2) / F * z - off[0], -(m[1] - HT / 2) / F * z - off[1], z]), int(i))
        return best


class Track:
    """Constant-velocity Kalman filter for the dock position, one axis, in the aircraft's own navigation frame."""

    def __init__(self, x, t):
        self.x, self.P, self.t = np.array([x, 0.0]), np.diag([0.05 ** 2, 0.2 ** 2]), t

    def at(self, t):
        return self.x[0] + self.x[1] * (t - self.t)

    def update(self, z, t, r, q=0.05):
        dt = max(t - self.t, 0.0)
        A = np.array([[1, dt], [0, 1]])
        self.x = A @ self.x
        self.P = A @ self.P @ A.T + q ** 2 * np.array([[dt ** 3 / 3, dt ** 2 / 2], [dt ** 2 / 2, dt]])
        self.t = t
        y, S = z - self.x[0], self.P[0, 0] + r * r
        if y * y > 25 * S:                                                      # reject outliers, but widen so it can recover
            self.P *= 1.3
            return False
        G = self.P[:, 0] / S
        self.x = self.x + G * y
        self.P = self.P - np.outer(G, self.P[0])
        return True


def quat_yaw(q):
    return math.atan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] ** 2 + q[3] ** 2))


def dock(px4, seed, rtk=True, speed=1.0, creep=0.0, creep_s=0.0, cover=None, offset=(0.0, 0.0), gate=True, extra=None, hold_m=0.30):
    """One sortie with camera-guided docking.

    creep: suit speed [m/s], starting at first sight, for creep_s seconds. cover: (height, seconds) hides the marker when the
    aircraft first gets below that height. gate=False removes the settle and pull-up logic, to show what it is worth.
    """
    rng = np.random.default_rng(seed)
    sitl = H.Sitl(px4, speed)
    g = None
    log = {"seed": seed, "pull_ups": 0, "lost": 0, "events": []}
    try:
        g = H.Gcs(speed)
        g.wait(lambda: g.pos is not None and g.t > 3, 60, "boot")
        g.command(512, 242, tries=3)
        for m in (115, 32, 30):                                                 # truth, estimate, attitude at 50 Hz
            g.command(511, m, 20000, tries=3)
        par = {"COM_RC_IN_MODE": 4, "NAV_RCL_ACT": 0, "GF_MAX_HOR_DIST": 60, "MPC_LAND_SPEED": 0.4, "COM_OBL_RC_ACT": 5, **AIRFRAME, **TUNE,
               **({"EKF2_GPS_P_NOISE": 0.02, "EKF2_GPS_V_NOISE": 0.05} if rtk else {}), **(extra or {})}
        for k, v in par.items():
            g.param(k, v)
        g.wait(lambda: g.home is not None and g.truth is not None and "ATTITUDE" in g.m.messages, 60, "home and truth")
        for _ in range(60):
            if g.command(400, 1):
                break
            g.pump(1.0)
        else:
            raise RuntimeError("could not arm: " + "; ".join(t[1] for t in g.texts[-4:]))
        base = g.truth                                                          # the dock is where it took off
        home_est = g.pos
        g.command(22, 0, 0, 0, NAN, NAN, NAN, g.home[2] + 12, tries=5)
        g.wait(lambda: -g.pos[2] > 10.5, 60, "take-off")
        lat, lon = H.offset_latlon(g.home[0], g.home[1], 20.0, 15.0)
        g.command(192, -1, 1, 0, NAN, lat, lon, g.home[2] + 12, tries=5)
        g.wait(lambda: math.dist(g.pos[:2], (20, 15)) < 1.5, 60, "observation point")

        cam = Camera(rng)
        yaw0 = quat_yaw(g.m.messages["HIL_STATE_QUATERNION"].attitude_quaternion)   # the dock faces the aircraft's heading, plus the suit's offset
        dock_yaw = yaw0 + math.radians(rng.normal(0, 5))
        yaw_sp = g.m.messages["ATTITUDE"].yaw
        seen_t = None
        tn = te = tz = None
        queue, last_frame, last_sp, last_fix = deque(), -1.0, 0.0, -9.0
        state, since, t_state, cover_until, errs = "SEARCH", None, g.t, None, []
        last_seen_h, start, v_prev, frames, hits = None, g.t, None, 0, 0
        trail, hist, hover, t_moving = [], deque(), [], None

        def dock_ne():
            d = 0.0 if seen_t is None else creep * min(g.t - seen_t, creep_s)
            return offset[0] + d, offset[1]

        def rel():
            n, e = H.latlon_offset(base[0], base[1], g.truth[0], g.truth[1])
            dn, de = dock_ne()
            return n - dn, e - de, g.truth[2] - base[2]

        def go(new, why=""):
            nonlocal state, t_state, since
            if new != state:
                log["events"].append([round(g.t - start, 1), state, new, why, round(rel()[2], 2)])
                state, t_state, since = new, g.t, None

        touched = None
        while g.t - start < 120:
            g.pump(0.008)
            rn, re, h = rel()
            hil, att, est = g.m.messages["HIL_STATE_QUATERNION"], g.m.messages["ATTITUDE"], g.m.messages["LOCAL_POSITION_NED"]
            vh = math.hypot(hil.vx, hil.vy) / 100
            if touched is None and state in ("COMMIT", "DESCEND") and h < 0.075 and "mouth_m" not in log:
                log["mouth_m"] = round(math.hypot(rn, re), 3)
            if h > 0.2:
                log.pop("mouth_m", None)
            trail.append([round(g.t - start, 2), round(rn, 3), round(re, 3), round(h, 3), state])
            if h <= 0.012 and state not in ("DIVERT",):                          # seat sensor
                touched = math.hypot(rn, re)
                log["touch_speed_m_s"] = round(vh, 2)
                break
            # ---- camera, 12 frames a second, result available 60 ms later
            if g.t - last_frame >= 0.08 and h < 9:
                last_frame = g.t
                if cover and cover_until is None and h < cover[0]:
                    cover_until = g.t + cover[1]
                cam.covered = cover_until is not None and g.t < cover_until
                ty = quat_yaw(hil.attitude_quaternion)
                cn, ce = rn + CAM_FWD * math.cos(ty), re + CAM_FWD * math.sin(ty)
                right = -cn * math.sin(dock_yaw) + ce * math.cos(dock_yaw)
                fwd = cn * math.cos(dock_yaw) + ce * math.sin(dock_yaw)
                capt = (g.t, g.pos, att.yaw)
                best = cam.detect(cam.render(right, fwd, h + CAM_UP, ty - dock_yaw, math.hypot(vh, hil.vz / 100)))
                frames += 1
                hits += best is not None
                if best is not None:
                    queue.append((g.t + 0.06, capt, best))
            while queue and queue[0][0] <= g.t:
                _, (tc, pc, yc), (px, m, tag) = queue.popleft()
                r_, f_ = m[0], m[1] + CAM_FWD
                zn = pc[0] + f_ * math.cos(yc) - r_ * math.sin(yc)
                ze = pc[1] + f_ * math.sin(yc) + r_ * math.cos(yc)
                zh = m[2] - CAM_UP
                s = 0.006 + 0.012 * zh
                if seen_t is None:
                    seen_t = g.t
                if tn is None or g.t - last_fix > 3:
                    tn, te, tz = Track(zn, tc), Track(ze, tc), Track(pc[2] + zh, tc)
                else:
                    tn.update(zn, tc, s); te.update(ze, tc, s); tz.update(pc[2] + zh, tc, 0.01 + 0.03 * zh)
                last_fix = g.t
                if zh < 2.5:
                    hist.append((tc, zn, ze))
                while hist and tc - hist[0][0] > 3.0:
                    hist.popleft()
            # ---- guidance, 25 Hz
            if g.t - last_sp < 0.04:
                continue
            last_sp = g.t
            fresh = g.t - last_fix
            if tn is None:
                dn, de, dz, dv = home_est[0], home_est[1], home_est[2], (0.0, 0.0)
                hh = dz - g.pos[2]
            else:
                dn, de, dz, dv = tn.at(g.t), te.at(g.t), tz.x[0], (tn.x[1], te.x[1])
                hh = dz - g.pos[2]
            err = math.hypot(g.pos[0] - dn, g.pos[1] - de)
            vrel = math.hypot(est.vx - dv[0], est.vy - dv[1])
            moving = False                                                      # slope of the dock position over the last 3 s
            if len(hist) > 15 and hist[-1][0] - hist[0][0] > 2.0:
                q = np.array(hist)
                q = q - q.mean(0)
                moving = float(np.hypot(*(q[:, 0] @ q[:, 1:]) / (q[:, 0] @ q[:, 0]))) > 0.10
            t_moving = (t_moving or g.t) if moving else None
            if state == "APPROACH" and hh < hold_m + 0.06:
                hover.append([round(err, 3), round(vrel, 3), round(math.hypot(rn, re), 3), round(fresh, 2), int(moving)])
            vz, ff = None, (0.0, 0.0)
            zsp = None
            if state == "SEARCH":                                               # over the last known dock position, step down until seen
                far = math.hypot(g.pos[0] - dn, g.pos[1] - de) > 0.6
                zsp = dz - (8.0 if far and hh > 5 else max(2.5, 5.0 - 0.25 * (g.t - t_state)))
                if fresh < 0.3 and tn is not None:
                    go("APPROACH", "marker seen")
                elif g.t - t_state > 30:
                    go("DIVERT", "marker not found")
            elif state == "APPROACH":                                           # descend in a cone while tracking
                want = hold_m if err < 0.10 + 0.1 * hh else max(hh, hold_m)
                zsp = dz - max(want, min(hh, 4.0) - (0.6 if err < 0.10 + 0.1 * hh else 0.0))
                if moving:
                    zsp = dz - 1.5
                    if g.t - t_moving > 30:
                        go("DIVERT", "suit still moving")
                if fresh > 1.0:
                    log["lost"] += 1
                    go("CLIMB", "marker lost")
                elif hh < hold_m + 0.06:
                    ok = fresh < 0.25 and err < 0.035 and vrel < 0.07 and not moving
                    since = (since or g.t) if ok else None
                    if not gate or (since and g.t - since > 0.4):
                        go("COMMIT", "settled")
            elif state == "COMMIT":                                             # steer all the way down
                vz = 0.35
                lead = math.hypot(g.pos[0] - dn + 0.2 * (est.vx - dv[0]), g.pos[1] - de + 0.2 * (est.vy - dv[1]))
                if gate and hh > 0.06 and (lead > 0.07 or fresh > 0.35):
                    log["pull_ups"] += 1
                    go("CLIMB", "off centre" if lead > 0.07 else "marker lost")
                    if log["pull_ups"] >= 8:
                        go("DIVERT", "too many pull-ups")
            elif state == "CLIMB":
                zsp = dz - (0.6 if fresh < 0.5 else 2.5)
                if fresh < 0.3 and hh > 0.45:
                    go("APPROACH", "marker back")
                elif g.t - t_state > 12:
                    go("DIVERT", "marker stayed lost")
            if state == "DIVERT":
                break
            if tn is not None and math.hypot(*dv) > 0.04:
                ff = dv
            # the marker can only be trusted relative to the aircraft, so steer by the measured offset
            mask = 64 | 128 | 256 | 2048 | ((4 | 0) if vz is not None else 32)
            g.m.mav.set_position_target_local_ned_send(0, 1, 1, 1, mask, dn, de, zsp if zsp is not None else 0, ff[0], ff[1], vz or 0, 0, 0, 0, yaw_sp, 0)
            if g.mode != "OFFBOARD" and g.t - start > 0.5:
                g.m.mav.command_long_send(1, 1, 176, 0, 1, 6, 0, 0, 0, 0, 0)
        log |= {"frames": frames, "seen_pct": round(100 * hits / max(frames, 1)), "time_s": round(g.t - start, 1), "final_state": state, "hover": hover}
        if touched is not None:
            g.m.mav.command_long_send(1, 1, 400, 0, 0, 21196, 0, 0, 0, 0, 0)
            log |= {"landed": True, "error_m": round(touched, 3)}
        elif state == "DIVERT":                                                 # land well clear of the suit
            # 12 m from where the suit was last seen, square to its path, so a walking suit cannot be there
            sp = math.hypot(*dv)
            un, ue = (-dv[1] / sp, dv[0] / sp) if moving else (1.0, 0.0)
            pn, pe = dn + 12 * un, de + 12 * ue
            lat, lon = H.offset_latlon(g.home[0], g.home[1], pn - home_est[0], pe - home_est[1])
            g.command(192, -1, 1, 0, NAN, lat, lon, g.home[2] + 8, tries=5)
            g.wait(lambda: math.dist(g.pos[:2], (pn, pe)) < 1.5, 60, "divert point")
            g.command(21, tries=5)
            g.wait(lambda: not g.armed, 90, "divert landing")
            n, e, _ = rel()
            log |= {"landed": False, "diverted": True, "divert_from_dock_m": round(math.hypot(n, e), 1)}
        else:
            log |= {"landed": False, "timeout": True}
        log["trail"] = [p for i, p in enumerate(trail) if i % 8 == 0 or p[3] < 0.5]
        return log
    except (TimeoutError, RuntimeError) as err:
        return log | {"failed_to_run": str(err), "texts": [t[1] for t in g.texts[-6:]] if g else []}
    finally:
        if g:
            g.m.close()
        sitl.close()


def bench():
    """Detector alone: how often it sees the marker and how far off it is, by height."""
    rng = np.random.default_rng(1)
    cv2.setRNGSeed(1)
    out = []
    for h in (0.0, 0.03, 0.075, 0.15, 0.22, 0.5, 1, 2, 3, 4, 5, 6, 8):
        e, n, ms = [], 80, 0.0
        for _ in range(n):
            cam = cam_for(rng)
            lim = 0.02 if h < 0.05 else 0.06 if h < 0.3 else 0.15 + 0.1 * h
            x, f, y = rng.uniform(-lim, lim), rng.uniform(-lim, lim), math.radians(rng.normal(0, 6))
            c = x + CAM_FWD * math.sin(y), f + CAM_FWD * math.cos(y)
            t = time.perf_counter()
            b = cam.detect(cam.render(c[0], c[1], h + CAM_UP, y, 0.15))
            ms += time.perf_counter() - t
            if b:
                r_, f_ = b[1][0], b[1][1] + CAM_FWD
                dx, df = f_ * math.sin(y) + r_ * math.cos(y), f_ * math.cos(y) - r_ * math.sin(y)
                e.append(math.hypot(x + dx, f + df))
        row = {"height_m": h, "seen_pct": round(100 * len(e) / n), "median_error_mm": round(1000 * float(np.median(e)), 1) if e else None,
               "p95_error_mm": round(1000 * float(np.percentile(e, 95)), 1) if e else None, "ms": round(1000 * ms / n)}
        out.append(row)
        print(row)
    cam = cam_for(rng)
    for h in (4.0, 1.0, 0.22, 0.0):
        cv2.imwrite(str(HERE / f"camera-view-{h}.png"), cam.render(0.02, CAM_FWD + 0.01, h + CAM_UP, 0.05, 0.1))
    return out


_cam = None


def cam_for(rng):
    global _cam
    _cam = _cam or Camera(rng)
    _cam.bias = np.radians(rng.normal(0, 0.7, 2))
    return _cam


GROUPS = {
    # name: (options, runs, GPS noise scale, motion-sensor noise scale). 1.0 is the simulator's default, measured on an aerobatic aeroplane.
    "camera_shake100": (dict(), 30, 0.07, 1.0),
    "camera_shake50": (dict(), 20, 0.07, 0.5),
    "camera_shake25": (dict(), 20, 0.07, 0.25),
    "beacon_shake100": ("beacon", 15, 0.07, 1.0),
    "beacon_shake50": ("beacon", 15, 0.07, 0.5),
    "beacon_shake25": ("beacon", 15, 0.07, 0.25),
    "camera_plain_gps": (dict(rtk=False), 12, 1.0, 0.5),
    "camera_no_gate": (dict(gate=False), 12, 0.07, 0.5),
    "creep_then_stop": (dict(creep=0.2, creep_s=15.0), 8, 0.07, 0.5),
    "creep_forever": (dict(creep=0.2, creep_s=999.0), 6, 0.07, 0.5),
    "marker_hidden_3s": (dict(cover=(0.6, 3.0)), 8, 0.07, 0.5),
    "marker_hidden_for_good": (dict(cover=(1.5, 999.0)), 6, 0.07, 0.5),
    "suit_moved_1m": (dict(offset=(0.8, 0.6)), 8, 0.07, 0.5),
}


def main():
    px4, what = Path(sys.argv[1]), sys.argv[2]
    parts = HERE / "camera_runs"
    parts.mkdir(exist_ok=True)
    if what == "jobs":
        for g, (_, n, _, _) in GROUPS.items():
            for i in range(n):
                print(g, i)
    elif what == "bench":
        (parts / "bench.json").write_text(json.dumps(bench()))
    elif what == "collect":
        res = {"note": "PX4 v1.16.2 SITL SIH, rendered camera; synthetic, no evidence credit; no wind, rotor wash or dock contact.", "capture_m": CAPTURE_M,
               "bench": json.loads((parts / "bench.json").read_text()), "groups": {}}
        for g in GROUPS:
            rs = [json.loads(p.read_text()) for p in sorted(parts.glob(g + "-[0-9]*.json"))]
            ok = [r for r in rs if r.get("landed")]
            e = np.array([r["error_m"] for r in ok])
            s = {"runs": len(rs), "docked": len(ok), "diverted": sum(bool(r.get("diverted")) for r in rs), "timeout": sum(bool(r.get("timeout")) for r in rs),
                 "failed_to_run": [r["failed_to_run"] for r in rs if "failed_to_run" in r]}
            if len(ok):
                s |= {"median_m": round(float(np.median(e)), 3), "worst_m": round(float(e.max()), 3), "inside_capture": int((e <= CAPTURE_M).sum()),
                      "mouth_worst_m": max(r.get("mouth_m", NAN) for r in ok), "pull_ups": sum(r.get("pull_ups", 0) for r in ok), "max_pull_ups": max(r.get("pull_ups", 0) for r in ok),
                      "median_time_s": float(np.median([r.get("time_s", r.get("return_s")) for r in ok])), "max_time_s": max(r.get("time_s", r.get("return_s")) for r in ok), "errors_m": sorted(e.tolist())}
            d = [r["divert_from_dock_m"] for r in rs if r.get("diverted")]
            if d:
                s["divert_from_dock_m"] = [min(d), max(d)]
            res["groups"][g] = s
            print(g, s)
        (HERE / "camera.json").write_text(json.dumps(res, indent=1))
    else:
        kw, _, scale, shake = GROUPS[what]
        os.environ["SUS_IMU_SCALE"] = str(shake)
        os.environ["SUS_GPS_SCALE"] = str(scale)
        i = int(sys.argv[3])
        for attempt in range(2):
            r = recover(px4, 500 + i, beacon=True, rtk=True, speed=1.0, extra=TUNE) if kw == "beacon" else dock(px4, 500 + i, **kw)
            if "failed_to_run" not in r:
                break
        (parts / f"{what}-{i:02d}.json").write_text(json.dumps(r | {"group": what, "gps_scale": scale, "imu_scale": shake}))
        print(what, i, {k: r.get(k) for k in ("error_m", "mouth_m", "pull_ups", "lost", "time_s", "final_state", "seen_pct", "diverted", "timeout", "failed_to_run")}, flush=True)


if __name__ == "__main__":
    main()
