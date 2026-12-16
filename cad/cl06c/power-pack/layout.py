"""Block layout of the CL-06C series-hybrid pack: fit, mass and centre-of-mass check. Writes layout.json.
Concept placeholder, no evidence credit. mm and kg; x + = pilot's left, f + = forward, z up from standing ground."""
import json
from itertools import combinations
from math import pi
from pathlib import Path

# name: (x0, x1, f0, f1, z0, z1, kg)
B = {
    "Battery box": (-290, 290, -1230, -680, 2610, 2970, 210),
    "Power electronics": (305, 455, -1200, -700, 2640, 2940, 32),
    "24 V backup and cooling pumps": (-455, -305, -1200, -700, 2640, 2940, 20),
    "Drip deck": (-455, 455, -1215, -675, 2978, 2990, 8),
    "Engine": (-165, 316, -1125, -740, 3000, 3595, 106),
    "Generator and coupling": (316, 436, -1070, -800, 3150, 3420, 20),
    "Tank bulkhead": (-200, -180, -1135, -680, 2995, 3540, 4),
    "Fuel tank": (-455, -205, -1130, -690, 3000, 3520, 48),
    "Radiator and fans": (-225, 225, -1255, -1145, 3010, 3510, 24),
    "Header tank": (-150, 150, -1000, -760, 3625, 3745, 5),
    "Pod fire barrier": (-440, 440, -670, -645, 2600, 3640, 18),
}
CYL = {"Exhaust silencer (left)": (610, 16), "Intake air cleaner (right)": (-610, 9)}   # x, kg; f -950, z 2870..3470, r 100
CF, CZ, CR = -950, (2870, 3470), 100
SPREAD = {"Housing shell, frame and mounts": ((0, -960, 3180), 95), "Cables, hoses, lagging": ((0, -900, 2950), 22)}
# new housing: z, half width, back, front, corner chamfer
H = [(2560, 470, -1240, -470, 50), (2640, 490, -1285, -530, 60), (2850, 490, -1285, -570, 60), (3640, 490, -1285, -590, 60), (3800, 360, -1130, -580, 70)]
OLD = [(2560, 380, -950, -470, 80), (2850, 480, -1100, -570, 100), (3580, 460, -1080, -590, 100), (3780, 340, -930, -580, 70)]
POD = [(2420, -480), (2780, -600), (3350, -640), (3800, -620), (4080, -520)]
SKIN = 25


def at(S, z):
    for a, b in zip(S, S[1:]):
        if a[0] <= z <= b[0]:
            t = (z - a[0]) / (b[0] - a[0])
            return [p + (q - p) * t for p, q in zip(a[1:], b[1:])]


def vol(S):
    v = mf = mz = 0
    for z in range(S[0][0], S[-1][0], 5):
        w, b, f, c = at(S, z + 2.5)
        a = 2 * w * (f - b) - 2 * c * c
        v += a * 5; mf += a * 5 * (f + b) / 2; mz += a * 5 * (z + 2.5)
    return v / 1e9, mf / v, mz / v


bad = []
for (n, a), (m, b) in combinations(B.items(), 2):
    if all(min(a[2*i+1], b[2*i+1]) - max(a[2*i], b[2*i]) > 0 for i in range(3)):
        bad.append(f"{n} overlaps {m}")
for n, b in B.items():
    for z in (b[4], (b[4] + b[5]) / 2, b[5]):
        w, back, _, c = at(H, z)
        w, back = w - SKIN, back + SKIN
        x = max(abs(b[0]), abs(b[1]))
        if x > w or b[2] < back:
            bad.append(f"{n} outside skin at z {z}: x {x}/{w:.0f} f {b[2]}/{back:.0f}")
        if (w - x) + (b[2] - back) < c * .83:                                  # inner chamfer, offset by the skin
            bad.append(f"{n} cuts corner at z {z}")
        if b[3] > at(POD, z)[0]:
            bad.append(f"{n} touches pod at z {z}")
print("FIT:", bad or "no overlaps, all blocks inside the skin and behind the pod")
kneeTop = 628 + 1387 + 325
print("kneeling: knee-guard top in standing frame z", kneeTop, "-> clearance under housing", H[0][0] - kneeTop, "| housing bottom above ground", H[0][0] - 1387)
print("cylinder to housing side gap", 610 - CR - 490, "| to right escape ladder (x 1190, f -650..-430)", 1190 - 610 - CR - 9, "sideways")
print("gross volume m3: old", round(vol(OLD)[0], 3), "new", round(vol(H)[0], 3))

new = [((b[0]+b[1])/2, (b[2]+b[3])/2, (b[4]+b[5])/2, b[6]) for b in B.values()] + [(x, CF, sum(CZ)/2, k) for x, k in CYL.values()] + [(*p, k) for p, k in SPREAD.values()]
M = sum(r[3] for r in new)
C = [sum(r[i] * r[3] for r in new) / M for i in range(3)]
print("\nNEW PACK kg", M, "CoM x f z", [round(c) for c in C])
v, f, z = vol(OLD)
cyl = lambda r, L, rho, n=2: n * pi * r * r * L / 1e9 * rho                                       # noqa: E731
old = [(v * 450, f, z), (cyl(92, 600, 900), -850, 3170), (cyl(100, 60, 900, 4), -850, 3170), (cyl(60, 300, 900), -890, 3810),
       (7 * 24 * 100 * 430 / 1e9 * 900, -1095, 3220), (.4 * .26 * .07 * 700, -740, 3810)]
m0 = sum(o[0] for o in old); f0 = sum(o[0]*o[1] for o in old)/m0; z0 = sum(o[0]*o[2] for o in old)/m0
print("CAD PLACEHOLDER PACK kg", round(m0), "f z", round(f0), round(z0))
out = {"new_pack": [M, *C], "cases": {}}
for n, (Mt, ft, zt), (mp, fp, zp) in (("2.3 t CAD", (2324, -21, 2350), (m0, f0, z0)), ("4.6 t project", (4586.5, -202, 2723), (1391, -890, 3287))):
    T = Mt - mp + M
    F, Z = (Mt*ft - mp*fp + M*C[1])/T, (Mt*zt - mp*zp + M*C[2])/T
    print(f"{n}: {Mt} -> {T:.0f} kg ({T-Mt:+.0f}); CoM f {ft} -> {F:.0f} ({F-ft:+.0f}), z {zt} -> {Z:.0f} ({Z-zt:+.0f}); sideways {M*C[0]/T:+.1f}")
    out["cases"][n] = {"old_pack": [mp, fp, zp], "total": T, "com_f": F, "com_z": Z}
Path(__file__).with_name("layout.json").write_text(json.dumps(out, indent=1))
print("\nfoot support f (CL-05 heel 0.68 behind ankle): from", 100 - 680, "to about", 100 + 560)
t = B["Fuel tank"]
L = (t[1]-t[0])*(t[3]-t[2])*(t[5]-t[4])/1e6
print("tank outside L", round(L, 1), "usable (80%)", round(L*.8), "| h at 14 kWe:", round(L*.8/(14*.375), 1))
fuel = 14*.375*9.9
Q = fuel*.28 + 4 + 2 + 2
print("fuel kW", round(fuel), " heat to air kW", round(Q), " air m3/s at 25 K", round(Q/(1.13*1.006*25), 2), "face m/s", round(Q/(1.13*1.006*25)/(.45*.5), 1))
print("engine intake m3/min", round(1.123e-3*3000/2*.85, 2), "silencer can L", round(pi*.75**2*5.2, 1))
