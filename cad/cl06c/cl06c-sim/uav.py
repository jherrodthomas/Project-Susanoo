"""SUS-A1 launch and recovery at the CL-06C roof bay, on PX4 v1.16.2 SITL (SIH quadrotor), using the repo's harness.

Synthetic, no evidence credit. Usage (repo copy on PYTHONPATH): python uav.py PX4_DIR

Part A re-runs the repo's six failsafe scenarios with the pilot directly under the dock (roof bay) instead of 2 m ahead.
Part B flies launch, observe, return and land on the dock, many times, with and without a dock beacon, and measures the
touchdown error against what the guide walls can catch. The beacon is emulated: the true offset to the dock plus noise,
sent as a MAVLink LANDING_TARGET, as the aircraft's beacon sensor would. SIH has no wind and no dock structure: the
ground plane is the deck, so this shows navigation and control error only.
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

import sim.uav.harness as H
from sim.plant.spec import check as check_spec

HERE = Path(__file__).parent
CAPTURE_M = 0.100
NAN = float("nan")
# 1.85 kg, 495 mm wheelbase, 2:1 thrust; inertia estimated from the part masses in sizing.py
AIRFRAME = {"SIH_MASS": 1.85, "SIH_IXX": 0.022, "SIH_IYY": 0.022, "SIH_IZZ": 0.038, "SIH_T_MAX": 9.07, "SIH_Q_MAX": 0.15,
            "SIH_L_ROLL": 0.175, "SIH_L_PITCH": 0.175, "MPC_THR_HOVER": 0.5}


class Beacon:
    """Dock position relative to the aircraft, as a beacon sensor would report it."""

    def __init__(self, g, rng, dock=(0.0, 0.0), moving=0.0, max_range=12.0):
        self.g, self.rng, self.dock, self.v, self.max, self.last, self.n = g, rng, dock, moving, max_range, 0.0, 0
        self.seen = None                                                        # a creeping dock starts moving when first seen
        self.bias = rng.normal(0, 0.015, 2)                                     # mounting and calibration error

    def where(self):
        return self.dock[0] + (0.0 if self.seen is None else self.v * (self.g.t - self.seen)), self.dock[1]

    def send(self):
        g = self.g
        if g.truth is None or g.pos is None or g.home is None or time.monotonic() - self.last < 0.02:
            return
        self.last = time.monotonic()
        n, e = H.latlon_offset(g.home[0], g.home[1], g.truth[0], g.truth[1])
        h = g.truth[2] - g.home[2]
        dn, de = self.where()
        if h > self.max or math.hypot(dn - n, de - e) > max(0.6, h * math.tan(math.radians(30))):   # out of the sensor's view
            return
        if self.seen is None:
            self.seen = g.t
        s = 0.01 + 0.01 * max(h, 0)
        x = g.pos[0] + dn - n + self.bias[0] + self.rng.normal(0, s)
        y = g.pos[1] + de - e + self.bias[1] + self.rng.normal(0, s)
        g.m.mav.landing_target_send(0, 0, 1, 0, 0, max(h, 0), 0, 0, x, y, g.pos[2] + max(h, 0), [1, 0, 0, 0], 2, 1)
        self.n += 1


def recover(px4, seed, beacon=True, rtk=False, extra=None, land_mode="rtl", dock=(0.0, 0.0), alt=25.0, speed=2.0, moving=0.0):
    """One sortie. Returns touchdown error to the dock and the climb-out path."""
    rng = np.random.default_rng(seed)
    sitl = H.Sitl(px4, speed)
    g = None
    try:
        g = H.Gcs(speed)
        g.wait(lambda: g.pos is not None and g.t > 3, 60, "boot")
        g.command(512, 242, tries=3)
        g.command(511, 115, 20000, tries=3)                                      # truth at 50 Hz
        g.command(511, 32, 20000, tries=3)                                       # estimate at 50 Hz
        par = {"COM_RC_IN_MODE": 4, "NAV_RCL_ACT": 0, "GF_MAX_HOR_DIST": 60, "RTL_RETURN_ALT": 15, "RTL_DESCEND_ALT": 8, "RTL_LAND_DELAY": 0,
               "RTL_PLD_MD": 2 if beacon else 0, "PLD_HACC_RAD": 0.10, "PLD_FAPPR_ALT": 0.3, "MPC_LAND_SPEED": 0.4, **AIRFRAME,
               **({"EKF2_GPS_P_NOISE": 0.02, "EKF2_GPS_V_NOISE": 0.05} if rtk else {}), **(extra or {})}
        for k, v in par.items():
            g.param(k, v)
        g.wait(lambda: g.home is not None and g.truth is not None, 60, "home and truth")
        for _ in range(60):
            if g.command(400, 1):
                break
            g.pump(1.0)
        else:
            raise RuntimeError("could not arm: " + "; ".join(t[1] for t in g.texts[-4:]))
        track = []

        def rec():
            n, e = H.latlon_offset(g.home[0], g.home[1], g.truth[0], g.truth[1])
            track.append([round(g.t, 2), round(n, 3), round(e, 3), round(g.truth[2] - g.home[2], 3), g.mode, round(g.pos[0], 3), round(g.pos[1], 3)])

        g.command(22, 0, 0, 0, NAN, NAN, NAN, g.home[2] + alt, tries=5)
        t0 = g.t
        while -g.pos[2] < alt - 1.5:
            g.pump(0.03)
            rec()
            if g.t - t0 > 60:
                raise TimeoutError("take-off")
        climb = [p for p in track if p[3] < 3.0]
        n0, e0 = climb[0][1:3]
        rim = max(math.hypot(p[1] - n0, p[2] - e0) for p in climb if p[3] < climb[0][3] + 0.35)   # drift while still near the guide walls
        wander = max(math.hypot(p[1] - n0, p[2] - e0) for p in climb)            # sideways drift in the first 3 m
        lat, lon = H.offset_latlon(g.home[0], g.home[1], 20.0, 15.0)
        g.command(192, -1, 1, 0, NAN, lat, lon, g.home[2] + alt, tries=5)
        g.wait(lambda: math.dist(g.pos[:2], (20, 15)) < 1.5, 60, "observation point")
        b = Beacon(g, rng, dock, moving)
        g.command(20, tries=5)                                                   # return to launch
        t0 = g.t
        while g.t - t0 < 150:
            g.pump(0.02)
            if beacon:
                b.send()
            rec()
            if not g.armed and g.t - t0 > 5:
                break
        n, e = track[-1][1:3]
        dn, de = b.where()
        low = [p for p in track if p[0] > t0 and p[3] < 0.5]
        return {"seed": seed, "beacon": beacon, "landed": not g.armed, "error_m": round(math.hypot(n - dn, e - de), 3), "dock_moving_m_s": moving,
                "at_half_metre_error_m": None if not low else round(math.hypot(low[0][1] - dn, low[0][2] - de), 3),
                "launch_wander_m": round(wander, 3), "launch_rim_drift_m": round(rim, 3), "return_s": round(g.t - t0, 1), "beacon_msgs": b.n,
                "modes": sorted({p[4] for p in track}), "texts": [t[1] for t in g.texts[-6:]], "track": [p for i, p in enumerate(track) if i % 10 == 0 or p[3] < 1.0]}
    except (TimeoutError, RuntimeError) as err:
        return {"seed": seed, "beacon": beacon, "failed_to_run": str(err), "texts": [t[1] for t in g.texts[-6:]] if g else []}
    finally:
        if g:
            g.m.close()
        sitl.close()


def failsafes(px4):
    spec = check_spec(H._read_yaml(H.SPEC))
    old = spec["pilot_station_n_m"]
    spec["pilot_station_n_m"] = 0.07                                            # the pilot sits under the roof bay
    out = []
    for sc in H._read_yaml(H.SCENARIOS)["scenarios"]:
        raw = H.run_scenario(px4, sc, spec)
        s = H.score(sc, spec, raw)
        rear = H.score(sc, {**spec, "pilot_station_n_m": old}, raw)
        out.append({"id": sc["id"], "title": sc["title"], "roof": s, "rear_dock_outcome": rear["outcome"], "rear_min_pilot_m": rear["min_pilot_distance_low_m"]})
        print(f"{sc['id']} {sc['title']}: roof dock {s['outcome']} (closest {s['min_pilot_distance_low_m']} m, landed {s['landing_to_dock_m']} m from dock); "
              f"rear dock {rear['outcome']}", flush=True)
    return out


GROUPS = {
    # name: (options for recover(), runs, GPS noise scale)
    "gps_only": (dict(beacon=False), 8, 1.0),
    "gps_beacon": (dict(beacon=True), 12, 1.0),
    "rtk_only": (dict(beacon=False, rtk=True), 10, 0.07),
    "rtk_beacon": (dict(beacon=True, rtk=True), 30, 0.07),
    "rtk_beacon_creep": (dict(beacon=True, rtk=True, moving=0.2), 8, 0.07),
}


def main():
    """uav.py PX4_DIR GROUP RUN  one sortie;  uav.py PX4_DIR failsafes;  uav.py PX4_DIR jobs  (list);  uav.py PX4_DIR collect"""
    px4, what = Path(sys.argv[1]), sys.argv[2]
    parts = HERE / "uav_runs"
    parts.mkdir(exist_ok=True)
    if what == "jobs":
        print("failsafes 0")
        for g, (_, n, _) in GROUPS.items():
            for i in range(n):
                print(g, i)
    elif what == "failsafes":
        (parts / "failsafes.json").write_text(json.dumps(failsafes(px4)))
    elif what == "collect":
        res = {"note": "PX4 v1.16.2 SITL SIH; synthetic, no evidence credit; no wind, no dock contact.", "capture_m": CAPTURE_M,
               "failsafes": json.loads((parts / "failsafes.json").read_text()), "recovery": {}}
        for g in GROUPS:
            rs = [json.loads(p.read_text()) for p in sorted(parts.glob(g + "-*.json"))]
            ok = [r for r in rs if r.get("landed")]
            e = np.array([r["error_m"] for r in ok])
            s = {"runs": len(rs), "landed": len(ok), "failed_to_run": [r.get("failed_to_run") for r in rs if "failed_to_run" in r]}
            if len(ok):
                s |= {"median_m": round(float(np.median(e)), 3), "worst_m": round(float(e.max()), 3), "inside_capture": int((e <= CAPTURE_M).sum()),
                      "inside_old_60mm": int((e <= 0.06).sum()), "launch_wander_worst_m": max(r["launch_wander_m"] for r in ok), "launch_rim_drift_worst_m": max(r["launch_rim_drift_m"] for r in ok), "errors_m": sorted(e.tolist())}
            res["recovery"][g] = s
            print(g, s)
        (HERE / "uav.json").write_text(json.dumps(res, indent=1))
        for f in res["failsafes"]:
            r = f["roof"]
            print(f["id"], f["title"], "| roof:", r["outcome"], r["min_pilot_distance_low_m"], "landed from dock", r["landing_to_dock_m"], "| rear:", f["rear_dock_outcome"])
    else:
        import os
        kw, _, scale = GROUPS[what]
        os.environ["SUS_GPS_SCALE"] = str(scale)
        i = int(sys.argv[3])
        for attempt in range(2):
            r = recover(px4, 100 + i, **kw)
            if "failed_to_run" not in r:
                break
        (parts / f"{what}-{i:02d}.json").write_text(json.dumps(r | {"group": what, "gps_scale": scale}))
        print(what, i, {k: r.get(k) for k in ("error_m", "at_half_metre_error_m", "launch_wander_m", "landed", "failed_to_run")}, flush=True)


if __name__ == "__main__":
    main()
