"""First-pass power pack sizing for CL-06C. Synthetic concept estimate, no evidence credit. Usage: python sizing.py
Reads joint_power.json. Every constant below is a stated assumption unless it names a source."""
import json
from math import acos, atan2, cos, hypot, log, pi, sin
from pathlib import Path

runs = json.loads((Path(__file__).parent / "joint_power.json").read_text())["runs"]
ACT = {"electro-hydraulic": (0.65, 0.50), "electro-mechanical": (0.80, 0.65)}   # bus->joint, joint->bus (assumed)
HOTEL, STAND, ARM = 2.5, 1.5, 8.0      # kW: controls+cooling+cab; extra for balancing while standing; arm work (assumed, range 4-15)
# duty cycle (assumed): share of time standing, flat walking, 10 deg climb, arm work
DUTY = {"stand": .30, "flat": .40, "up10": .10, "arm": .20}


def bus(q, a):
    up, back = ACT[a]
    return q["motoring_mean"] / up - q["braking_mean"] * back


print("BUS POWER incl. hotel, kW (mean | 1 s peak of motoring / efficiency)")
avg = {}
for case, t in (("roof", "4.6 t"), ("light", "2.3 t")):
    for a in ACT:
        row = {}
        for k in ("flat", "up5", "up10", "up15", "up20", "down10", "down20", "cross10"):
            r = next(x for x in runs if x["case"] == case and x["terrain"] == k and not x["loaded"])
            row[k] = (bus(r["walk"], a) + HOTEL, r["walk"]["motoring_peak_1s"] / ACT[a][0] + HOTEL, r["walk"]["motoring_peak_200ms"] / ACT[a][0] + HOTEL)
        m = DUTY["stand"] * (HOTEL + STAND) + DUTY["flat"] * row["flat"][0] + DUTY["up10"] * row["up10"][0] + DUTY["arm"] * (HOTEL + STAND + ARM)
        avg[t, a] = m
        print(f"{t} {a:19}", "  ".join(f"{k} {v[0]:.0f}|{v[1]:.0f}|{v[2]:.0f}" for k, v in row.items()), f" MIX {m:.1f}")
    k = next(x for x in runs if x["case"] == case and x["kind"] == "kneel")
    print("   stand up from kneel kJ (mech)", round(k["up"]["motoring_mean"] * 6), " lowering gives back kJ", round(k["down"]["braking_mean"] * 6))
    v = next(x for x in runs if x["case"] == case and x["terrain"] == "flat" and not x["loaded"])["walk"]
    print("   constant-pressure valve hydraulics, flat walk, kW of oil:", v["valve_mean"], "mean", v["valve_peak_200ms"], "peak")

print("\nBATTERY ONLY: mass for run time (156 Wh/kg pack = Accelera 102 kWh / 655 kg; 80% usable)")
for h in (1, 2, 4, 8):
    print(h, "h", {f"{t} {a}": f"{m*h/.8:.0f} kWh {m*h/.8/.156:.0f} kg" for (t, a), m in avg.items()})
print("\nGENSET fuel at 0.375 L/kWh (Kubota J315: 4.5 L/h at 12 kW)")
for h in (4, 8):
    print(h, "h", {f"{t} {a}": f"{m*h*.375:.0f} L" for (t, a), m in avg.items()})

P0, P1, P2 = 180e5, 200e5, 330e5
E = lambda V: P0 * V * log(P2 / P1)                                             # isothermal upper bound            # noqa: E731
print("\nACCUMULATOR kJ, each: 10 L", round(E(.010) / 1e3), " 32 L", round(E(.032) / 1e3), "| 15 kWh battery at 80%:", 15 * .8 * 3600, "kJ")
print("CAD cylinder outside volume L", round(pi * .092**2 * .6 * 1e3, 1))

# ---- housing (susanoo_cl06c.fs buildBack / buildPod)
PACK = [(2560, 380, -950, -470), (2850, 480, -1100, -570), (3580, 460, -1080, -590), (3780, 340, -930, -580)]
POD = [(2420, -480), (2780, -600), (3350, -640), (3800, -620), (4080, -520)]


def lerp(S, z, i):
    for a, b in zip(S, S[1:]):
        if a[0] <= z <= b[0]:
            return a[i] + (b[i] - a[i]) * (z - a[0]) / (b[0] - a[0])


SKIN, GAP = 25, 45                      # skin+stiffeners; air gap + fire barrier against the pod
out = inn = mz = 0
for z in range(2560, 3780, 10):
    w, b, f = 2 * lerp(PACK, z, 1), lerp(PACK, z, 2), min(lerp(PACK, z, 3), lerp(POD, z, 1))
    out += w * (f - b) * 10 / 1e6
    inn += max(0, w - 2 * SKIN) * max(0, (f - GAP) - (b + SKIN)) * 10 / 1e6
for z in (2600, 2850, 3200, 3580, 3750):
    b, f = lerp(PACK, z, 2), min(lerp(PACK, z, 3), lerp(POD, z, 1))
    print("z", z, "usable width", round(2 * lerp(PACK, z, 1) - 2 * SKIN), "depth", round(f - GAP - b - SKIN), "pod wall at", round(lerp(POD, z, 1)))
print("volume behind pod L:", round(out), " usable inside L (ignores corner chamfers):", round(inn))

# ---- knee position when kneeling, in the standing suit's frame (where the pack is drawn)
HIP, KNEE, ANK, drop = (0, 2337), (-450, 1444), (100, 550), 1387
l1, l2 = hypot(KNEE[0], KNEE[1] - HIP[1]), hypot(ANK[0] - KNEE[0], ANK[1] - KNEE[1])
h = (0, HIP[1] - drop)
d = hypot(ANK[0] - h[0], ANK[1] - h[1])
for s in (1, -1):
    th = atan2(ANK[1] - h[1], ANK[0] - h[0]) + s * acos((l1**2 + d**2 - l2**2) / (2 * l1 * d))
    k = (h[0] + l1 * cos(th), h[1] + l1 * sin(th))
    print("kneeling knee centre f", round(k[0]), "z above ground", round(k[1]), "-> in standing frame z", round(k[1] + drop), "x 375-785, joint radius 150, guard to ~325")
print("pack bottom above ground when kneeling", 2560 - drop, " cylinder bottom", 2830 - drop)
