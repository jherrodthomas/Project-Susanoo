"""Review mockups of the CL-06C suit with the series-hybrid pack. Suit geometry is re-built from susanoo-cl06/susanoo_cl06c.fs
(copied by hand, small chamfers left out); pack blocks and housing come from layout.py. Needs numpy + pillow.
Usage: python mockup.py [1 2 3 4 5]   -> mockups/*.png"""
import contextlib
import io
import sys
from math import acos, atan2, cos, hypot, pi, radians, sin
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
with contextlib.redirect_stdout(io.StringIO()):
    import layout as LY

COL = dict(armor=(222, 225, 230), plate=(38, 48, 108), frame=(52, 55, 62), gold=(214, 154, 48), glow=(60, 215, 245), glass=(120, 185, 215),
           safety=(215, 40, 32), person=(150, 156, 165), dark=(30, 32, 36), steel=(150, 155, 162), engine=(196, 92, 40), gen=(228, 168, 40),
           batt=(52, 140, 84), cell=(38, 104, 62), elec=(64, 112, 196), tank=(176, 52, 60), rad=(110, 120, 132), low=(120, 88, 170),
           barrier=(235, 205, 120), hot=(150, 96, 74), cool=(96, 150, 176), rotor=(96, 102, 118), ground=(240, 241, 243))
BG = (250, 251, 252)


def v3(*a):
    return np.array(a, float)


# ------------------------------------------------------------------ geometry. x left, f forward, z up (a left-handed frame)
def tri(P):
    """Ear clipping of a planar polygon."""
    P = [np.asarray(p, float) for p in P]
    n = sum(np.cross(P[i] - P[0], P[i + 1] - P[0]) for i in range(1, len(P) - 1))
    ax = [i for i in range(3) if i != np.argmax(abs(n))]
    q, idx = [p[ax] for p in P], list(range(len(P)))

    def cr(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    s = np.sign(sum(cr(q[0], q[i], q[i + 1]) for i in range(1, len(q) - 1)))
    out = []
    while len(idx) > 3:
        for i in range(len(idx)):
            a, b, c = idx[i - 1], idx[i], idx[(i + 1) % len(idx)]
            if s * cr(q[a], q[b], q[c]) <= 1e-9:
                continue
            if any(all(s * cr(q[u], q[v], q[p]) > 1e-9 for u, v in ((a, b), (b, c), (c, a))) for p in idx if p not in (a, b, c)):
                continue
            out.append((P[a], P[b], P[c]))
            idx.pop(i)
            break
        else:
            break
    return out + [tuple(P[i] for i in idx[:3])]


class Model:
    def __init__(self):
        self.parts, self.grp, self.dz = [], "body", 0

    def loft(self, rings, col, name=""):
        t = []
        for A, B in zip(rings, rings[1:]):
            for i in range(len(A)):
                j = (i + 1) % len(A)
                t += [(A[i], A[j], B[j]), (A[i], B[j], B[i])]
        for R in (rings[0], rings[-1]):
            t += tri(R)
        self.parts.append(dict(name=name, col=COL[col], tris=np.array(t, float), grp=self.grp))

    def box(self, x0, x1, f0, f1, z0, z1, col, name=""):
        self.loft([[v3(x0, f0, z), v3(x1, f0, z), v3(x1, f1, z), v3(x0, f1, z)] for z in (z0, z1)], col, name)

    def cyl(self, m, a, b, r, col, name="", r2=None, n=56):
        s = m or 1
        a, b = v3(a[0] * s, a[1], a[2]), v3(b[0] * s, b[1], b[2])
        T = (b - a) / np.linalg.norm(b - a)
        X = np.cross(T, v3(0, 0, 1) if abs(T[2]) < .9 else v3(1, 0, 0))
        X /= np.linalg.norm(X)
        Y = np.cross(T, X)
        self.loft([[c + q * (X * cos(2 * pi * i / n) + Y * sin(2 * pi * i / n)) for i in range(n)] for c, q in ((a, r), (b, r2 or r))], col, name)

    def stack(self, F, secs, col, name=""):
        R = []
        for t, xi, xo, yb, yf, c in secs:
            a, b = (xi, xo) if F["m"] > 0 else (-xo, -xi)
            R.append([F["o"] + F["X"] * p + F["Y"] * q + F["T"] * t for p, q in
                      [(a + c, yb), (b - c, yb), (b, yb + c), (b, yf - c), (b - c, yf), (a + c, yf), (a, yf - c), (a, yb + c)]])
        self.loft(R, col, name)

    def side(self, F, pts, a, b, col, name=""):
        if F["m"] < 0:
            a, b = -b, -a
        self.loft([[F["o"] + F["X"] * x + F["Y"] * y + F["T"] * t for y, t in pts] for x in (a, b)], col, name)

    def front(self, pts, f0, f1, col):
        self.loft([[v3(x, f, z) for x, z in pts] for f in (f0, f1)], col)

    def piston(self, m, a, b, r):
        mid = [a[i] + (b[i] - a[i]) * .58 for i in range(3)]
        self.cyl(m, a, mid, r, "frame")
        self.cyl(m, mid, b, r * .55, "gold")


def up(m, x=0, f=0, z=0):
    return dict(o=v3(x * (m or 1), f, z), X=v3(1, 0, 0), Y=v3(0, 1, 0), T=v3(0, 0, 1), m=m or 1)


def bone(m, a, b):
    s = m or 1
    A, B = v3(a[0] * s, a[1], a[2]), v3(b[0] * s, b[1], b[2])
    T = (B - A) / np.linalg.norm(B - A)
    X = v3(1, 0, 0) - T * T[0]
    X /= np.linalg.norm(X)
    return dict(o=A, X=X, Y=-np.cross(T, X), T=T, m=s)


POD = [[2420, -430, 430, -480, 420, 120], [2780, -600, 600, -600, 720, 190], [3350, -680, 680, -640, 800, 220], [3800, -600, 600, -620, 560, 200], [4080, -400, 400, -520, 200, 150]]
CAN = [[(-290, 3975), (290, 3975), (430, 3720), (470, 3350), (400, 3060), (210, 2910), (-210, 2910), (-400, 3060), (-470, 3350), (-430, 3720)],
       [(-315, 4015), (315, 4015), (473, 3728), (514, 3346), (436, 3030), (224, 2866), (-224, 2866), (-436, 3030), (-514, 3346), (-473, 3728)]]
HAT = [[(-310, 3165), (130, 3165), (185, 3230), (185, 3700), (90, 3815), (-270, 3815), (-365, 3700), (-365, 3230)],
       [(-330, 3130), (150, 3130), (220, 3215), (220, 3715), (108, 3850), (-288, 3850), (-400, 3715), (-400, 3215)]]


def pod(M):
    F, Z = up(0), 4100
    M.stack(F, POD, "armor", "POD")
    M.stack(F, [[4015, -425, 425, -550, 315, 150], [Z - 12, -435, 435, -570, 400, 160]], "armor")
    M.stack(F, [[4058, -438, 438, -573, 382, 160], [4074, -442, 442, -577, 396, 163]], "gold")
    M.stack(F, [[4022, -200, 200, 250, 345, 20], [4050, -210, 210, 270, 378, 20]], "glow")
    M.stack(F, [[Z - 12, -435, 435, -570, 400, 160], [Z + 68, -385, 385, -525, 330, 140]], "armor")
    M.stack(F, [[Z + 60, -338, 338, -423, 253, 102], [Z + 70, -338, 338, -423, 253, 102]], "dark")
    M.stack(F, [[2110, -190, 190, -190, 190, 60], [2250, -330, 330, -290, 270, 80], [2440, -370, 370, -400, 350, 100]], "frame")
    M.front([(-150, 2400), (150, 2400), (180, 2260), (90, 2010), (0, 1950), (-90, 2010), (-180, 2260)], 265, 350, "armor")
    for i in range(3):
        z = 2425 + 128 * i
        f, w = 420 + (z - 2420) * .833, 315 + 30 * i
        M.stack(F, [[z, -w, w, f - 40, f + 52, 28], [z + 155, -w - 30, w + 30, f + 89, f + 152, 28]], "plate")
        M.stack(F, [[z - 10, -w - 4, w + 4, f - 30, f + 56, 28], [z + 8, -w - 6, w + 6, f - 20, f + 68, 28]], "gold")
    for m in (1, -1):
        S = up(m)
        for a, b in (([420, 150, Z], [405, 110, Z + 78]), ([405, 110, Z + 78], [405, -320, Z + 78]), ([405, -320, Z + 78], [420, -360, Z]), ([640, 905, 3040], [640, 905, 3400])):
            M.cyl(m, a, b, 19, "gold", n=24)
        M.stack(S, [[2860, 430, 590, 400, 690, 50], [3120, 510, 750, 350, 845, 80], [3400, 540, 775, 350, 815, 80], [3540, 560, 700, 370, 650, 50]], "armor")
        M.side(S, [[-160, 3190], [-20, 3190], [-20, 3222], [-160, 3222]], 655, 725, "safety")
    M.box(-90, 90, -205, 35, Z + 90, Z + 150, "frame")                          # simple stand-in for the docked drone
    for sx in (1, -1):
        for sf in (1, -1):
            x, f = sx * 205, -85 + sf * 205
            M.cyl(0, [sx * 40, -85 + sf * 40, Z + 125], [x, f, Z + 125], 12, "frame", n=16)
            M.cyl(0, [x, f, Z + 118], [x, f, Z + 150], 24, "frame", n=24)
            M.cyl(0, [x, f, Z + 152], [x, f, Z + 156], 118, "rotor")


def arm(M, m, stowed=False):
    S = up(m)
    sh, el, wr = [940, 40, 2860], [960, 712, 2188], [960, 1030, 1400]
    M.cyl(m, [540, 0, 2860], [900, 0, 2860], 165, "frame")
    M.stack(S, [[2620, 780, 1070, -230, 230, 70], [2790, 730, 1150, -350, 330, 100], [3000, 715, 1150, -400, 320, 90], [3095, 715, 1090, -400, 270, 70]], "armor")
    M.stack(S, [[2985, 712, 1160, -409, 329, 92], [3012, 712, 1158, -409, 327, 92]], "gold")
    M.stack(S, [[3090, 690, 1100, -410, 270, 50], [3130, 690, 1100, -410, 270, 50]], "frame")
    for i in range(5):
        M.side(S, [[-340 + 125 * i, 3126], [-315 + 125 * i, 3126], [-315 + 125 * i, 3138], [-340 + 125 * i, 3138]], 740, 1060, "gold")
    for i in range(3):
        z, o, w = 2835 - 128 * i, 28 * i, 320 - 14 * i
        M.stack(S, [[z, 1162 + o, 1192 + o, -w, w, 10], [z + 160, 1136 + o, 1166 + o, -w, w, 10]], "plate")
        M.stack(S, [[z - 12, 1158 + o, 1200 + o, -w - 4, w + 4, 10], [z + 8, 1155 + o, 1197 + o, -w - 4, w + 4, 10]], "gold")
    n0, U = len(M.parts), bone(m, sh, el)
    M.side(U, [[-85, 0], [85, 0], [85, 950], [-85, 950]], -85, 85, "frame")
    M.stack(U, [[300, -145, 150, -150, 150, 50], [480, -165, 172, -175, 170, 60], [790, -135, 140, -140, 135, 45]], "armor")
    M.side(U, [[-90, 420], [80, 400], [110, 500], [60, 720], [-90, 740]], 140, 192, "plate")
    M.piston(m, [950, 380, 2860], [960, 860, 2230], 42)
    M.cyl(m, [775, 712, 2188], [1145, 712, 2188], 140, "frame")
    M.cyl(m, [752, 712, 2188], [1168, 712, 2188], 82, "gold")
    n1, L = len(M.parts), bone(m, el, wr)
    M.stack(L, [[90, -145, 150, -155, 155, 50], [290, -205, 215, -225, 215, 80], [620, -185, 195, -185, 185, 70], [765, -145, 150, -145, 145, 50]], "armor")
    M.side(L, [[-140, 240], [90, 210], [160, 340], [110, 610], [-40, 660], [-150, 520]], 180, 245, "plate")
    M.stack(L, [[655, -186, 196, -186, 186, 70], [685, -176, 186, -177, 177, 66]], "gold")
    M.cyl(m, [960, 1015, 1437], [960, 1060, 1325], 105, "frame")
    M.stack(up(m, 960, 1062, 0), [[1235, -125, 125, -120, 120, 40], [1350, -135, 135, -130, 130, 45]], "armor")
    zc, w = [1285, 1130, 970, 850], [50, 46, 37, 10]
    for x, f in ((875, [1150, 1262, 1245, 1150]), (1045, [1150, 1262, 1245, 1150]), (960, [974, 865, 880, 975])):
        for i in range(3):
            a, b = [x, f[i], zc[i]], [x, f[i + 1], zc[i + 1]]
            ln, c = hypot(b[1] - a[1], b[2] - a[2]), min(10, w[i + 1] * .5)
            M.stack(bone(m, a, b), [[-8, -w[i], w[i], -w[i], w[i], c], [ln + 4, -w[i + 1], w[i + 1], -w[i + 1], w[i + 1], c]], "gold" if i == 2 else "frame")
    if stowed:
        s, e = (sh[1], sh[2]), (el[1], el[2])
        a = radians(-20) - heading(s, e)
        e2 = rp(el, s, a, (0, 0))
        rot(M.parts[n0:n1], s, a, (0, 0))
        rot(M.parts[n1:], e, radians(55) - heading(e, (wr[1], wr[2])), (e2[1] - e[0], e2[2] - e[1]))


HIP, KNEE, ANK = (0, 2337), (-450, 1444), (100, 550)


def rp(p, c, a, d):
    f, z = p[1] - c[0], p[2] - c[1]
    return [p[0], c[0] + f * cos(a) - z * sin(a) + d[0], c[1] + f * sin(a) + z * cos(a) + d[1]]


def rot(parts, c, a, d):
    for p in parts:
        t = p["tris"]
        f, z = t[..., 1] - c[0], t[..., 2] - c[1]
        t[..., 1], t[..., 2] = c[0] + f * cos(a) - z * sin(a) + d[0], c[1] + f * sin(a) + z * cos(a) + d[1]


def heading(a, b):
    return atan2(b[1] - a[1], b[0] - a[0])


def leg(M, m, drop):
    hip, kn, an = [550, *HIP], [580, *KNEE], [600, *ANK]
    n0 = len(M.parts)
    M.cyl(m, [280, 0, 2337], [810, 0, 2337], 180, "frame")
    M.cyl(m, [800, 0, 2337], [846, 0, 2337], 112, "gold")
    T = bone(m, hip, kn)
    M.side(T, [[-95, 0], [95, 0], [95, 1000], [-95, 1000]], -95, 95, "frame")
    M.stack(T, [[70, -160, 195, -95, 195, 45], [310, -165, 245, -175, 245, 80], [680, -165, 205, -195, 185, 75], [840, -135, 155, -140, 135, 50]], "armor")
    M.side(T, [[-170, 250], [110, 210], [180, 330], [130, 600], [-60, 680], [-180, 540]], 195, 275, "plate")
    M.stack(T, [[715, -176, 206, -197, 183, 72], [745, -168, 197, -186, 174, 68]], "gold")
    M.cyl(m, [375, -450, 1444], [785, -450, 1444], 150, "frame")
    M.cyl(m, [350, -450, 1444], [810, -450, 1444], 90, "gold")
    n1 = len(M.parts)
    M.side(up(m, 580, -450, 1444), [[-95, 240], [-215, 205], [-325, 25], [-255, -185], [-135, -225], [-120, 0]], -155, 155, "plate")
    S = bone(m, kn, an)
    M.side(S, [[-85, 0], [85, 0], [85, 1050], [-85, 1050]], -85, 85, "frame")
    M.stack(S, [[120, -150, 165, -165, 160, 55], [340, -200, 225, -225, 225, 85], [760, -155, 175, -155, 165, 65], [930, -125, 140, -120, 125, 45]], "armor")
    M.side(S, [[130, 350], [255, 400], [225, 720], [185, 860], [110, 840]], -85, 95, "plate")
    M.stack(S, [[790, -158, 178, -158, 167, 64], [818, -153, 172, -152, 160, 62]], "gold")
    for i in range(4):
        M.side(S, [[-170, 360 + 62 * i], [-250, 382 + 62 * i], [-246, 406 + 62 * i], [-170, 406 + 62 * i]], -95, 110, "frame")
    n2 = len(M.parts)
    M.cyl(m, [430, 100, 550], [770, 100, 550], 122, "frame")
    M.cyl(m, [408, 100, 550], [792, 100, 550], 70, "gold")
    M.stack(up(m, 600, 110, 0), [[200, -135, 135, -150, 190, 45], [440, -110, 110, -105, 125, 35]], "armor")
    G = up(m, 600, 100, 0)
    M.side(G, [[-210, 25], [290, 25], [290, 200], [180, 290], [-150, 290], [-210, 190]], -175, 175, "frame")
    toe = [[160, 0], [560, 0], [592, 55], [525, 150], [350, 235], [160, 262]]
    M.side(G, toe, -265, -20, "armor")
    M.side(G, toe, 20, 265, "armor")
    M.side(G, [[-680, 0], [-130, 0], [-130, 240], [-320, 205], [-650, 85]], -150, 150, "plate")
    l1, l2 = hypot(KNEE[0] - HIP[0], KNEE[1] - HIP[1]), hypot(ANK[0] - KNEE[0], ANK[1] - KNEE[1])
    h = (HIP[0], HIP[1] - drop)
    d = hypot(ANK[0] - h[0], ANK[1] - h[1])
    th = heading(h, ANK) - acos((l1 ** 2 + d ** 2 - l2 ** 2) / (2 * l1 * d))
    k = (h[0] + l1 * cos(th), h[1] + l1 * sin(th))
    a1, a2, d2 = th - heading(HIP, KNEE), heading(k, ANK) - heading(KNEE, ANK), (k[0] - KNEE[0], k[1] - KNEE[1])
    rot(M.parts[n0:n1], HIP, a1, (0, -drop))
    rot(M.parts[n1:n2], KNEE, a2, d2)
    for a, b in (([470, 30, 1850], [490, 10, 1190]), ([660, 30, 1850], [690, 10, 1190])):
        M.piston(m, rp(a, HIP, a1, (0, -drop)), rp(b, KNEE, a2, d2), 44)
    top = 0                                                                     # highest leg point under the pack's floor
    for p in M.parts[n0:]:
        t = p["tris"]
        for q in np.linspace(0, 1, 9):
            for w in np.linspace(0, 1 - q, 9):
                c = t[:, 0] * q + t[:, 1] * w + t[:, 2] * (1 - q - w)
                k = (c[:, 1] < -620) & (c[:, 1] > -1240) & (abs(c[:, 0]) < 470)
                top = max(top, c[k, 2].max() if k.any() else 0)
    return top


def person(M, x, f):
    n, F = len(M.parts), up(0)
    M.stack(F, [[840, -150, 150, -90, 90, 40], [1100, -140, 140, -85, 85, 40], [1400, -205, 205, -95, 95, 50], [1470, -90, 90, -70, 70, 30]], "person")
    for s in (1, -1):
        M.cyl(0, [s * 85, 0, 0], [s * 85, 0, 860], 62, "person", r2=78)
        M.cyl(0, [s * 245, 0, 800], [s * 235, 0, 1420], 40, "person", r2=50)
    M.cyl(0, [0, 0, 1460], [0, 0, 1540], 52, "person")
    M.loft([[v3(105 * cos(u) * cos(q), 105 * cos(u) * sin(q), 1645 + 105 * sin(u)) for q in np.linspace(0, 2 * pi, 40, endpoint=False)] for u in np.linspace(-1.5, 1.5, 20)], "person")
    for p in M.parts[n:]:
        p["tris"] += v3(x, f, 0)


# ------------------------------------------------------------------ packs
def old_pack(M):
    F = up(0)
    M.stack(F, [[2560, -380, 380, -950, -470, 80], [2850, -480, 480, -1100, -570, 100], [3580, -460, 460, -1080, -590, 100], [3780, -340, 340, -930, -580, 70]], "armor")
    M.stack(F, [[2800, -482, 482, -1092, -590, 102], [2848, -490, 490, -1110, -590, 104]], "plate")
    M.stack(F, [[3775, -230, 230, -890, -600, 50], [3845, -170, 170, -840, -600, 40]], "plate")
    for i in range(7):
        M.side(F, [[-1040, 2990], [-1150, 3020], [-1140, 3420], [-1040, 3450]], -252 + 80 * i, -228 + 80 * i, "frame")
    for m in (1, -1):
        M.cyl(m, [560, -850, 2870], [560, -850, 3470], 92, "frame")
        M.cyl(m, [560, -850, 2830], [560, -850, 2890], 100, "gold")
        M.cyl(m, [560, -850, 3450], [560, -850, 3510], 100, "gold")
        M.cyl(m, [300, -800, 3700], [390, -980, 3920], 60, "frame")


def new_shell(M):
    M.grp = "shell"
    M.stack(up(0), [[z, -w, w, b, f, c] for z, w, b, f, c in LY.H], "armor")
    M.stack(up(0), [[2978, -492, 492, -1288, -590, 61], [3000, -492, 492, -1288, -590, 61]], "plate")
    M.stack(up(0), [[3795, -300, 300, -900, -680, 40], [3865, -250, 250, -880, -690, 35]], "plate")     # louvred top hatch
    for i in range(4):
        M.box(-210, 210, -870 + 45 * i, -850 + 45 * i, 3864, 3874, "dark")
    M.box(-232, 232, -1292, -1280, 3003, 3517, "dark")                                                  # radiator outlet
    for i in range(11):
        M.box(-228, 228, -1315, -1286, 3018 + 46 * i, 3034 + 46 * i, "frame")
    M.box(488, 494, -1050, -720, 3050, 3550, "dark")                                                    # left air inlet
    for i in range(10):
        M.box(489, 502, -1046, -724, 3064 + 49 * i, 3080 + 49 * i, "frame")
    for x0, x1, z0, z1 in ((-298, -290, 2650, 2962), (290, 298, 2650, 2962), (-298, 298, 2954, 2962)):   # battery door seam
        M.box(x0, x1, -1289, -1280, z0, z1, "frame")
    M.box(-60, 60, -1292, -1270, 2645, 2667, "dark")                                                    # battery vent
    M.cyl(0, [-330, -1280, 3400], [-330, -1312, 3400], 48, "gold")                                      # fuel filler
    M.cyl(0, [-370, -1270, 2700], [-370, -1305, 2700], 42, "elec")                                      # charge socket
    M.box(488, 506, -790, -730, 2760, 2840, "safety")                                                  # disconnect
    M.grp = "cyl"
    for m in (1, -1):
        M.cyl(m, [610, -950, 2870], [610, -950, 3470], 100, "frame")
        M.cyl(m, [610, -950, 2830], [610, -950, 2890], 108, "gold")
        M.cyl(m, [610, -950, 3450], [610, -950, 3510], 108, "gold")
        for z in (2960, 3380):
            M.box(min(m * 480, m * 530), max(m * 480, m * 530), -985, -915, z - 20, z + 20, "steel")
    M.cyl(1, [610, -1040, 3400], [640, -1340, 3400], 25, "hot")
    M.cyl(1, [639, -1330, 3400], [640, -1342, 3400], 19, "dark")
    for i in range(5):
        M.box(-716, -700, -985, -915, 2905 + 22 * i, 2915 + 22 * i, "cool")
    M.grp = "body"


BC = {"Power electronics": "elec", "24 V backup and cooling pumps": "low", "Drip deck": "steel", "Tank bulkhead": "steel",
      "Fuel tank": "tank", "Header tank": "cool", "Pod fire barrier": "barrier"}


def blocks(M, shift):
    for n, (x0, x1, f0, f1, z0, z1, _) in LY.B.items():
        k = len(M.parts)
        M.grp = n
        if n == "Engine":                                                        # simplified shape inside the block's envelope
            M.box(x0, x1, f0 + 40, f1 - 40, z0 + 90, z1 - 150, "engine")
            M.box(x0 + 25, x1 - 25, f0 + 110, f1 - 70, z1 - 150, z1, "engine")
            M.box(x0 + 50, x1 - 50, f0 + 70, f1 - 70, z0, z0 + 90, "dark")
            M.box(x0 + 60, x1 - 60, f0, f0 + 40, z0 + 300, z0 + 360, "hot")
        elif n == "Generator and coupling":
            c = ((f0 + f1) / 2, (z0 + z1) / 2)
            M.cyl(0, [x0, *c], [x1, *c], (z1 - z0) / 2, "gen")
        elif n == "Battery box":
            M.box(x0, x1, f0 + 8, f1, z0, z1, "batt")
            for i in range(3):
                for j in range(2):
                    M.box(-250 + 170 * i, -90 + 170 * i, f0, f0 + 8, z0 + 20 + 165 * j, z0 + 170 + 165 * j, "cell")
        elif n == "Radiator and fans":
            M.box(x0, x1, f0 + 6, f1, z0, z1, "rad")
            for z in (z0 + 130, z0 + 370):
                M.cyl(0, [0, f0, z], [0, f0 + 6, z], 112, "dark")
        else:
            M.box(x0, x1, f0, f1, z0, z1, BC[n])
        for p in M.parts[k:]:
            t, d = p["tris"], shift.get(n, 0)
            if d == "swing":                                                    # quarter turn about its right rear edge
                a, b = t[..., 0] - x0, t[..., 1] - f0
                t[..., 0], t[..., 1] = x0 + b, f0 - 60 - a
            else:
                t[..., 1] -= d
    M.grp = "body"


# ------------------------------------------------------------------ renderer
class Cam:
    def __init__(self, eye, at, W, H, fov=None, span=None):
        eye, at = v3(*eye), v3(*at)
        self.f = (at - eye) / np.linalg.norm(at - eye)
        r = np.cross(self.f, v3(0, 0, 1))
        r /= np.linalg.norm(r)
        self.u, self.r = np.cross(r, self.f), -r                                # minus: the world frame is left-handed
        self.eye, self.W, self.H, self.persp = eye, W, H, fov is not None
        self.k = (W / 2) / np.tan(radians(fov) / 2) if fov else W / span

    def __call__(self, p):
        q = np.asarray(p, float) - self.eye
        x, y, z = q @ self.r, q @ self.u, q @ self.f
        s = self.k / z if self.persp else self.k
        return np.stack([self.W / 2 + x * s, self.H / 2 - y * s, z], -1)


def raster(parts, cam):
    Z = np.full((cam.H, cam.W), np.inf)
    I = np.full((cam.H, cam.W), -1, int)
    N = np.zeros((cam.H, cam.W, 3), np.float32)
    for i, p in enumerate(parts):
        w = p["tris"]
        S = cam(w)
        n = np.cross(w[:, 1] - w[:, 0], w[:, 2] - w[:, 0])
        ln = np.linalg.norm(n, axis=1)
        n /= np.maximum(ln, 1e-9)[:, None]
        view = (w.mean(1) - cam.eye) if cam.persp else np.broadcast_to(cam.f, n.shape)
        n *= -np.sign((n * view).sum(1))[:, None]
        for t in range(len(S)):
            a, b, c = S[t]
            x0, x1 = max(0, int(min(a[0], b[0], c[0]))), min(cam.W - 1, int(max(a[0], b[0], c[0])) + 1)
            y0, y1 = max(0, int(min(a[1], b[1], c[1]))), min(cam.H - 1, int(max(a[1], b[1], c[1])) + 1)
            D = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if ln[t] < 1e-6 or min(a[2], b[2], c[2]) < 100 or x0 >= x1 or y0 >= y1 or abs(D) < 1e-9:
                continue
            X, Y = np.meshgrid(np.arange(x0, x1 + 1) + .5, np.arange(y0, y1 + 1) + .5)
            u = ((b[1] - c[1]) * (X - c[0]) + (c[0] - b[0]) * (Y - c[1])) / D
            v = ((c[1] - a[1]) * (X - c[0]) + (a[0] - c[0]) * (Y - c[1])) / D
            q = 1 - u - v
            ok = (u >= -1e-6) & (v >= -1e-6) & (q >= -1e-6)
            with np.errstate(divide="ignore"):
                z = 1 / (u / a[2] + v / b[2] + q / c[2]) if cam.persp else u * a[2] + v * b[2] + q * c[2]
            s = (slice(y0, y1 + 1), slice(x0, x1 + 1))
            ok &= z < Z[s]
            Z[s][ok], I[s][ok], N[s][ok] = z[ok], i, n[t]
    return Z, I, N


def world(cam, Z):
    Y, X = np.mgrid[0:cam.H, 0:cam.W] + .5
    a, b = (X - cam.W / 2) / cam.k, (cam.H / 2 - Y) / cam.k
    if cam.persp:
        a, b = a * Z, b * Z
    return cam.eye + a[..., None] * cam.r + b[..., None] * cam.u + Z[..., None] * cam.f


def inside(px, py, P):
    r = np.zeros(px.shape, bool)
    for (x0, y0), (x1, y1) in zip(P, P[1:] + P[:1]):
        if y0 != y1:
            r ^= ((y0 > py) != (y1 > py)) & (px < (x1 - x0) * (py - y0) / (y1 - y0) + x0)
    return r


def edges(I, N, k=2):
    e = np.zeros(I.shape, bool)
    for a, b in (((slice(0, -k), slice(None)), (slice(k, None), slice(None))), ((slice(None), slice(0, -k)), (slice(None), slice(k, None)))):
        e[a] |= (I[a] != I[b]) | (((N[a] * N[b]).sum(-1) < .93) & (I[a] >= 0))
    return e


def blur(a, r):
    for ax in (0, 1):
        n = a.shape[ax]
        c = np.cumsum(np.pad(a, [(r + 1, r) if i == ax else (0, 0) for i in (0, 1)], mode="edge"), axis=ax, dtype=float)
        a = (np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), ax) - np.take(c, np.arange(0, n), ax)) / (2 * r + 1)
    return a


def render(M, cam, sun=(.45, -.75, 1.1), ground=True, ghost=()):
    solid = [p for p in M.parts if p["grp"] not in ghost]
    if ground:
        g = np.arange(-9000, 9000, 1000)
        solid = solid + [dict(name="", col=COL["ground"], grp="ground", tris=np.array([[v3(a + i * 1000, b + j * 1000, 0) for i, j in t] for a in g for b in g for t in (((0, 0), (1, 0), (1, 1)), ((0, 0), (1, 1), (0, 1)))]))]
    Z, I, N = raster(solid, cam)
    hit = I >= 0
    P = world(cam, np.where(hit, Z, 0))
    col = np.array([p["col"] for p in solid] + [BG], float)[I]
    for i, p in enumerate(solid):
        if p["name"] == "POD":                                                  # windows and their gold rims, painted on the pod
            k, x, f, z = I == i, P[..., 0], P[..., 1], P[..., 2] - M.dz
            for poly, c in ((1, "gold"), (0, "glass")):
                col[k & (f > 60) & inside(x, z, CAN[poly])] = COL[c]
                col[k & (abs(x) > 400) & (f < 300) & inside(f, z, HAT[poly])] = COL[c]
    L = v3(*sun) / np.linalg.norm(sun)
    sc = Cam(v3(0, -300, 2000) + L * 9000, (0, -300, 2000), 2200, 2200, span=7600)
    SZ, _, _ = raster([p for p in solid if p["grp"] != "ground"], sc)
    q = sc(P + N * 9)
    sx, sy = np.clip(q[..., 0].astype(int), 2, 2197), np.clip(q[..., 1].astype(int), 2, 2197)
    sh = np.mean([SZ[sy + dy, sx + dx] < q[..., 2] - 10 for dy in (-2, 0, 2) for dx in (-2, 0, 2)], 0)
    far = Z[hit].max()
    Zf = np.where(hit, Z, far)
    ao = 1 - np.clip((Zf - blur(Zf, 14)) / 260, 0, .28)
    light = (.52 + .16 * N[..., 2] + .10 * np.clip(-(N @ cam.f), 0, 1) + .42 * np.clip(N @ L, 0, 1) * (1 - sh)) * ao
    gr = np.array([p["grp"] == "ground" for p in solid] + [False])[I]
    light = np.where(gr, 1 - .20 * sh, light)
    img = np.where(hit[..., None], np.clip(col * light[..., None], 0, 255), BG)
    if ground:                                                                  # fade the floor into the page
        w = np.clip((np.hypot(P[..., 0], P[..., 1] + 300) - 2600) / 2600, 0, 1)[..., None]
        img = np.where(gr[..., None], img * (1 - w) + np.array(BG) * w, img)
    img[edges(np.where(gr, -1, I), N) & ~gr & hit] *= .42
    if ghost:
        GZ, GI, GN = raster([p for p in M.parts if p["grp"] in ghost], cam)
        f = (GI >= 0) & (GZ < Z)
        e = edges(GI, GN) & f
        img[f] = img[f] * .86 + np.array((170, 190, 215)) * .14
        img[e] = img[e] * .35 + np.array((70, 90, 120)) * .65
    return Image.fromarray(img.clip(0, 255).astype(np.uint8)).resize((cam.W // 2, cam.H // 2), Image.LANCZOS)


def suit(drop=0, pack="new", inner=False, shift=None, limbs=True, guy=None):
    M = Model()
    if limbs:
        pod(M)
    else:
        M.grp = "pod"
        M.stack(up(0), POD, "armor")
        M.grp = "body"
    if limbs:
        arm(M, 1, drop > 0)
        arm(M, -1, drop > 0)
    if pack == "old":
        old_pack(M)
    else:
        new_shell(M)
        if inner:
            blocks(M, shift or {})
    for p in M.parts:
        p["tris"][..., 2] -= drop
    M.dz = -drop
    if limbs:
        M.guard = leg(M, 1, drop)
        leg(M, -1, drop)
    if guy:
        person(M, *guy)
    return M


# ------------------------------------------------------------------ sheets
INK, SUB, RED = (28, 34, 44), (95, 104, 118), (200, 40, 40)


def font(s, b=False):
    d = next(d for d in ("/mnt/c/Windows/Fonts/", "C:/Windows/Fonts/") if Path(d).exists())
    return ImageFont.truetype(d + ("segoeuib.ttf" if b else "segoeui.ttf"), s)


def sheet(W, H, title, sub):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((40, 24), title, INK, font(34, True))
    d.text((40, 72), sub, SUB, font(20))
    d.text((40, H - 40), "Concept mockup for review. Placeholder geometry, not a design. Simplified engine; the drone is a stand-in.", SUB, font(17))
    return im, d


def label(d, at, to, text, sub=None, right=False):
    """Leader from the part to the text. right=True puts the text to the left of the leader's end."""
    d.line([tuple(at), tuple(to)], (70, 80, 95), 2)
    d.ellipse([at[0] - 5, at[1] - 5, at[0] + 5, at[1] + 5], INK, (255, 255, 255), 2)
    x, an = (to[0] - 8, "ra") if right else (to[0] + 8, "la")
    d.text((x, to[1] - 15), text, INK, font(21, True), anchor=an)
    if sub:
        d.text((x, to[1] + 12), sub, SUB, font(17), anchor=an)


def scr(cam, p, o):
    q = cam(v3(*p))
    return q[0] / 2 + o[0], q[1] / 2 + o[1]


def img1():
    W, H = 1500, 1280
    im, d = sheet(W, H, "1. Outside, from behind", "New hybrid pack on the standing suit, with a 1.75 m person for scale")
    c, o = Cam((3700, -6700, 3500), (150, -130, 2080), 2 * W, 2 * (H - 170), fov=50), (0, 110)
    im.paste(render(suit(guy=(2100, 100)), c), o)
    for p, to, t, s, r in (((100, -895, 3835), (330, 190), "Cooling air in", "top hatch and left wall", True), ((640, -1341, 3400), (330, 300), "Exhaust outlet", "points straight back", True),
                           ((705, -980, 3150), (330, 410), "Left cylinder", "exhaust silencer", True), ((-330, -1312, 3400), (1150, 250), "Fuel filler", "right rear", False),
                           ((0, -1315, 3250), (1150, 360), "Cooling air out", "radiator behind the louvres", False), ((-690, -1010, 3050), (1150, 470), "Right cylinder", "engine air filter", False),
                           ((-370, -1305, 2700), (1150, 590), "Charge socket", None, False), ((100, -1288, 2800), (1150, 690), "Battery door", "battery slides straight back", False)):
        label(d, scr(c, p, o), to, t, s, r)
    im.save(HERE / "mockups/1-outside-rear.png")


def img2():
    W, H = 1760, 1180
    im, d = sheet(W, H, "2. Inside the pack", "Housing shown see-through. Left half: from the suit's left rear. Right half: from its right rear")
    M, w = suit(inner=True, limbs=False), W // 2
    sets = ([((200, -1000, 3590), (190, 200), "Engine", "18.5 kW diesel", True), ((436, -935, 3330), (190, 330), "Generator", "about 14 kW", True),
             ((690, -1000, 3050), (190, 560), "Silencer", "left cylinder", True), ((455, -950, 2800), (190, 800), "Electronics", "cool lower bay", True),
             ((100, -1230, 2740), (560, 1030), "Battery", "15 kWh, 210 kg", False), ((-100, -1255, 3450), (700, 190), "Radiator", "and fans", False)],
            [((-440, -657, 3600), (w + 690, 190), "Fire barrier", "pack to pod", False), ((-455, -900, 3300), (w + 690, 330), "Fuel tank", "46 L usable", False),
             ((-690, -1000, 3050), (w + 690, 560), "Air filter", "right cylinder", False), ((-455, -950, 2984), (w + 690, 700), "Drip deck", "fuel off battery", False),
             ((-455, -950, 2780), (w + 690, 840), "24 V backup", "and pumps", False), ((-100, -1230, 2740), (w + 190, 1030), "Battery", "15 kWh", True),
             ((0, -900, 3745), (w + 190, 190), "Coolant tank", None, True)])
    for i, s in enumerate((1, -1)):
        c, o = Cam((s * 2350, -3500, 3950), (0, -930, 3170), 2 * w, 2 * (H - 180), fov=33), (i * w, 120)
        im.paste(render(M, c, sun=(s * .45, -.75, 1.1), ground=False, ghost=("shell", "cyl", "pod")), o)
    for i, s in enumerate((1, -1)):
        c, o = Cam((s * 2350, -3500, 3950), (0, -930, 3170), 2 * w, 2 * (H - 180), fov=33), (i * w, 120)
        for p, to, t, sb, r in sets[i]:
            label(d, scr(c, p, o), to, t, sb, r)
    d.line([(w, 120), (w, H - 60)], (215, 219, 226), 2)
    im.save(HERE / "mockups/2-inside.png")


def img3():
    W, H = 1500, 1150
    im, d = sheet(W, H, "3. Opened up for service", "Radiator swung open with the rear door, battery slid out. Housing shown see-through")
    M = suit(inner=True, limbs=False, shift={"Radiator and fans": "swing", "Battery box": 700})
    c, o = Cam((3900, -4300, 4300), (0, -1150, 3120), 2 * W, 2 * (H - 160), fov=36), (0, 110)
    im.paste(render(M, c, ground=False, ghost=("shell", "cyl", "pod")), o)
    for p, to, t, s, r in (((100, -1000, 3590), (280, 240), "Engine", "oil, belt and filters in reach", True), ((436, -935, 3330), (280, 400), "Generator", None, True),
                           ((455, -950, 2800), (280, 820), "Electronics", "left lower panel", True), ((-115, -1650, 3480), (1180, 260), "Radiator and fans", "swing open with the rear door", False),
                           ((-330, -900, 3520), (1180, 400), "Fuel tank", "behind a steel bulkhead", False), ((0, -1930, 2780), (1180, 900), "Battery", "six 28 kg modules", False)):
        label(d, scr(c, p, o), to, t, s, r)
    im.save(HERE / "mockups/3-service.png")


def img4():
    W, H = 1700, 1180
    im, d = sheet(W, H, "4. Before and after, from the side", "Same scale. The suit faces left")
    w = W // 2
    for i, (k, t) in enumerate((("old", "Now"), ("new", "New hybrid pack"))):
        c, o = Cam((9000, -150, 2150), (0, -150, 2150), 2 * w, 2 * (H - 190), span=4350), (i * w, 120)
        im.paste(render(suit(pack=k), c, sun=(1, -.5, 1.1)), o)
        d.text((o[0] + 40, 130), t, INK, font(27, True))
        if k == "new":
            for f in (-1100, -1285):
                d.line([scr(c, (0, f, 4050), o), scr(c, (0, f, 3560), o)], RED, 2)
            a, b = scr(c, (0, -1100, 4010), o), scr(c, (0, -1285, 4010), o)
            d.line([a, b], RED, 3)
            d.text((a[0], a[1] - 30), "185 mm deeper", RED, font(21, True), anchor="lb")
            label(d, scr(c, (0, -1341, 3400), o), (o[0] + 730, 560), "Exhaust", "out the back")
        else:
            label(d, scr(c, (390, -980, 3910), o), (o[0] + 690, 200), "Old exhaust", "up by the dock")
    d.line([(w, 120), (w, H - 60)], (215, 219, 226), 2)
    im.save(HERE / "mockups/4-before-after.png")


def img5():
    W, H = 1500, 1080
    im, d = sheet(W, H, "5. Kneeling for boarding", "Hips dropped 1,387 mm, engine off. Seen from the suit's left side")
    M = suit(drop=1387, guy=(1100, -2750))
    print("kneeling: knee top", round(M.guard), "pack bottom", 2560 - 1387, "gap", round(2560 - 1387 - M.guard))
    c, o = Cam((9000, -550, 1400), (0, -550, 1400), 2 * W, 2 * (H - 160), span=5200), (0, 110)
    im.paste(render(M, c, sun=(1, -.5, 1.1)), o)
    a, b = scr(c, (0, -1270, 1173), o), scr(c, (0, -1270, 0), o)
    d.line([a, b], RED, 3)
    for p in (a, b):
        d.line([(p[0] - 9, p[1]), (p[0] + 9, p[1])], RED, 3)
    d.text((a[0] + 12, (a[1] + b[1]) / 2), "1,173 mm", RED, font(21, True), anchor="lm")
    label(d, scr(c, (0, -1341, 2013), o), (1050, 230), "Exhaust outlet, 2.0 m up", "near head height, so engine off first")
    label(d, scr(c, (0, -1180, (1173 + M.guard) / 2), o), (1010, 600), "Gap above the legs", f"about {round(1173 - M.guard, -1):.0f} mm here; confirm in CAD")
    im.save(HERE / "mockups/5-kneeling.png")


if __name__ == "__main__":
    (HERE / "mockups").mkdir(exist_ok=True)
    for n in sys.argv[1:] or "12345":
        globals()["img" + n]()
        print("done", n, flush=True)
