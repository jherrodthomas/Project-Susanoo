"""Builds the CL-06C suit and SUS-A1 drone as meshes by translating the project's own FeatureScript files to Python, so the
animations use the same shapes as Onshape. Left out: edge chamfers on non-convex plates and the hollow inside of the drone shell.
Millimetres; mesh axes x forward, y pilot's left, z up."""
import math, re
from pathlib import Path
import numpy as np
from manifold3d import Manifold, CrossSection, JoinType
HERE = Path(__file__).parent


class Text(str):
    def __or__(self, o): return Text(str(self) + str(o))


class Id(tuple):
    def __add__(self, s): return Id(tuple(self) + (str(s),))


class Map(dict):
    __getattr__ = dict.__getitem__


class Body:
    def __init__(self, id, man): self.id, self.man, self.name, self.role = id, man, "", ""


class Part:
    """One translated FeatureScript file and the bodies it has made."""

    def __init__(self, path):
        self.B = []
        self.g = self.library()
        code = translate(Path(path).read_text(encoding="utf8"))
        exec(compile(code, str(path), "exec"), self.g)
        self.g.update(self.overrides())

    def solids(self, id): return [b for b in self.B if b.id[:len(id)] == tuple(id)]

    def add(self, id, man):
        b = Body(tuple(id), man)
        self.B.append(b)
        return b

    def library(self):
        return dict(_T=Text, _M=Map, millimeter=1.0, degree=math.pi / 180, meter=1000.0, vector=lambda *a: np.array(a, float), cos=math.cos, sin=math.sin, acos=math.acos, sqrt=math.sqrt,
                    floor=math.floor, ceil=math.ceil, size=len, append=lambda a, b: [*a, b], norm=np.linalg.norm, color=lambda *a: a, atan2=math.atan2, PI=math.pi, true=True, false=False)

    def overrides(self):
        S, g = self, self.g
        P = lambda x, f, z: np.array([x, -f, z], float)                         # noqa: E731

        def flat(q):
            return [b for x in q for b in (flat(x) if isinstance(x, list) else [x])]

        def finish(c, id, name, role):
            for b in S.solids(id): b.name, b.role = str(name), str(role)

        def plane(o, n, x): return Map(o=np.array(o, float), n=np.array(n, float), x=np.array(x, float))

        def prism(id, pl, pts, depth, ch=0, both=True, direction=None):
            n = pl.n / np.linalg.norm(pl.n)
            X, Y = pl.x, np.cross(n, pl.x)
            v = np.array(pts, float)
            a = np.roll(v, -1, 0) - v
            cr = a[:, 0] * np.roll(a, -1, 0)[:, 1] - a[:, 1] * np.roll(a, -1, 0)[:, 0]
            if cr.sum() < 0 and (v[:, 0] * np.roll(v, -1, 0)[:, 1] - v[:, 1] * np.roll(v, -1, 0)[:, 0]).sum() < 0: v, cr = v[::-1], -cr
            convex = (cr > -1e-6).all()
            if convex and ch > 0:
                i = np.vstack(CrossSection([v]).offset(-ch, JoinType.Miter).to_polygons())
                rows = [(i if both else v, 0), (v, ch if both else 0), (v, depth - ch), (i, depth)]
                m = Manifold.hull_points(np.vstack([np.c_[q, np.full(len(q), h)] for q, h in rows]))
            else:
                if (v[:, 0] * np.roll(v, -1, 0)[:, 1] - v[:, 1] * np.roll(v, -1, 0)[:, 0]).sum() < 0: v = v[::-1]
                m = Manifold.extrude(CrossSection([v]), depth)
            return S.add(id, m.transform(np.c_[X, Y, n, pl.o]))

        def stack(c, id, F, secs, name, role):
            rings = []
            for t, a, b, y0, y1, k in secs:
                r = g["lat"](F, a, b)
                q = [[r[0] + k, y0], [r[1] - k, y0], [r[1], y0 + k], [r[1], y1 - k], [r[1] - k, y1], [r[0] + k, y1], [r[0], y1 - k], [r[0], y0 + k]]
                rings.append(np.array([F.o + F.T * t + F.X * x + F.Y * y for x, y in q]))
            man = Manifold.batch_hull([Manifold.hull_points(np.vstack(rings[:2]))])
            for i in range(1, len(rings) - 1): man = man + Manifold.hull_points(np.vstack(rings[i:i + 2]))
            S.add(id, man); finish(c, id, F.tag | name, role)

        def loft_stack(c, id, secs, name, role):                                # drone file: [z, half width, f0, f1, corner]
            r = [np.array([P(x, f, s[0]) for x, f in g["oct"](*s[1:])]) for s in secs]
            man = Manifold.hull_points(np.vstack(r[:2]))
            for i in range(1, len(r) - 1): man = man + Manifold.hull_points(np.vstack(r[i:i + 2]))
            S.add(id, man); finish(c, id, name, role)

        def rod(a, b, r, n=28):
            a, b = np.array(a, float), np.array(b, float)
            t = (b - a) / np.linalg.norm(b - a)
            u = np.cross(t, [1, 0, 0] if abs(t[0]) < .9 else [0, 1, 0]); u /= np.linalg.norm(u)
            w = np.cross(t, u)
            k = np.linspace(0, 2 * math.pi, n, endpoint=False)
            ring = r * (np.cos(k)[:, None] * u + np.sin(k)[:, None] * w)
            return Manifold.hull_points(np.vstack([a + ring, b + ring]))

        def opbool(c, id, m):
            tools = flat(m["tools"])
            if m["operationType"] == "UNION":
                for b in tools[1:]: tools[0].man = tools[0].man + b.man; S.B.remove(b)
                return
            t = tools[0].man
            for b in tools[1:]: t = t + b.man
            for b in flat(m["targets"] if isinstance(m["targets"], list) else [m["targets"]]):
                b.man = b.man - t if m["operationType"] == "SUBTRACTION" else b.man ^ t
            if not m.get("keepTools"): opdel(c, id, {"entities": tools})

        def opdel(c, id, m):
            for b in flat(m["entities"]):
                if b in S.B: S.B.remove(b)

        def optransform(c, id, m):
            for b in flat(m["bodies"]): b.man = b.man.transform(m["transform"][:3])

        def move(v): M = np.eye(4); M[:3, 3] = v; return M                       # noqa: E702

        def rotation(l, a):
            o, k = np.array(l[0], float), np.array(l[1], float) / np.linalg.norm(l[1])
            K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
            M = np.eye(4); M[:3, :3] = np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K
            M[:3, 3] = o - M[:3, :3] @ o
            return M

        def sphere(c, id, m): S.add(id, Manifold.sphere(m["radius"], 28).translate(m["center"]))
        def fcyl(c, id, m): S.add(id, rod(m["bottomCenter"], m["topCenter"], m["radius"]))

        def fbox(c, id, m):
            a, b = np.minimum(m["corner1"], m["corner2"]), np.maximum(m["corner1"], m["corner2"])
            S.add(id, Manifold.cube(b - a).translate(a))

        def ring(c, id, x, f, ro, ri, z0, z1, name, role):
            S.add(id, (Manifold.cylinder(z1 - z0, ro, ro, 48) - Manifold.cylinder(z1 - z0 + 2, ri, ri, 48).translate([0, 0, -1])).translate(P(x, f, z0)))
            finish(c, id, name, role)

        o = dict(P=P, solids=S.solids, finish=finish, plane=plane, stack=stack, loftStack=loft_stack, ring=ring, hollow=lambda *a: None, opBoolean=opbool, opDeleteBodies=opdel, opTransform=optransform,
                 transform=lambda a, b=None: move(a) if b is None else a @ b, rotationAround=rotation, line=lambda a, b: (a, b), opSphere=sphere, fCylinder=fcyl, fCuboid=fbox, weigh=lambda *a: None,
                 setProperty=lambda *a: None, setAttribute=lambda *a: None, qUnion=lambda q: flat(q), qSubtraction=lambda a, b: a, normalize=lambda v: np.array(v) / np.linalg.norm(v), cross=np.cross,
                 BooleanOperationType=Map(UNION="UNION", SUBTRACTION="SUBTRACTION", SUBTRACT_COMPLEMENT="AND"), PropertyType=Map(APPEARANCE=0, NAME=0))
        o["extrudeRegion"] = lambda c, id, pl, pts, depth, ch: prism(id, pl, pts, depth, ch)
        o["polygon"] = lambda c, id, pl, pts: (pl, pts)
        o["extrudeSketch"] = lambda c, id, reg, d, depth, ch: prism(id, reg[0], reg[1], depth, ch, both=False)
        o["swing"] = lambda c, a, d: move(P(0, d[0], d[1])) @ rotation((P(0, c[0], c[1]), [-1, 0, 0]), a)
        return o


def ternary(s):
    """a ? b : c  ->  ((b) if (a) else (c)), innermost (rightmost) first."""
    while " ? " in s:
        q = s.rindex(" ? ")
        d, i = 0, q - 1
        while i >= 0:
            c = s[i]
            if c in ")]}": d += 1
            elif c in "([{":
                if d == 0: break
                d -= 1
            elif d == 0 and (c == "," or (c == "=" and s[i - 1] not in "=<>!" and s[i + 1] != "=")): break
            elif d == 0 and s[:i + 1].endswith("return "): break
            i -= 1
        j, d, mid = q + 3, 0, None
        while j < len(s):
            c = s[j]
            if c in "([{": d += 1
            elif c in ")]}":
                if d == 0: break
                d -= 1
            elif d == 0 and mid is None and s[j:j + 3] == " : ": mid = j; j += 2
            elif d == 0 and mid is not None and c in ",;": break
            j += 1
        s = s[:i + 1] + f"(({s[q + 3:mid]}) if ({s[i + 1:q].strip()}) else ({s[mid + 3:j].strip()}))" + s[j:]
    return s


def translate(src):
    src = src[:src.index("annotation { \"Feature Type Name\"")]
    src = re.sub(r"const at = function\(p\)\s*\{\s*return (.*?);\s*\};", r"const at = lambda p: \1;", src, flags=re.S)
    src = re.sub(r"const r3 = function\(q\)\s*\{\s*return (.*?);\s*\};", r"const r3 = lambda q: \1;", src, flags=re.S)
    out, skip = [], False
    for ln in src.split("\n"):
        if re.match(r"function (hollow|label|clashes|linkMass|region|extrudeRegion|extrudeSketch|polygon|weigh|finish|solids|stack|loftStack|ring|swing|P)\b", ln): skip = True
        if skip:
            skip = ln != "}"
            continue
        ln = re.sub(r"\s*//.*", "", ln).rstrip()
        if not ln.strip() or ln.strip() in "{}" or ln.startswith(("FeatureScript", "import")) or re.match(r"const \w+_BOUNDS", ln): continue
        ind, s = re.match(r"(\s*)(.*)", ln).groups()
        s = ternary(s)
        s = re.sub(r'"([^"]*)"', r'_T("\1")', s).replace("~", "|").replace("^", "**").replace("&&", " and ").replace("||", " or ")
        s = re.sub(r"!(\w)", r"not \1", s)
        if s.startswith("function "): s = "def " + re.sub(r" is \w+", "", s[9:]) + ":"
        elif m := re.match(r"for \(var (\w+) = (\w+); \1 < (.*); \1 \+= 1\)$", s): s = f"for {m[1]} in range({m[2]}, {m[3]}):"
        elif m := re.match(r"for \(var (\w+) in (.*)\)$", s): s = f"for {m[1]} in {m[2]}:"
        elif m := re.match(r"(else )?if \((.*)\)$", s): s = ("el" if m[1] else "") + f"if {m[2]}:"
        elif s == "else": s = "else:"
        else: s = re.sub(r"^(const|var) ", "", s).rstrip(";")
        if s.startswith("return {"): s = "return _M(" + s[7:] + ")"
        out.append(ind + s)
    return "\n".join(out)


TURN = np.array([[0, -1, 0, 0], [1, 0, 0, 0], [0, 0, 1, 0.]])                   # CAD world (x, -f, z) -> (f, x, z)
THIGH = {"hj", "hc", "tb", "ta", "tp", "tg", "kj", "kc"}
FOOT = {"aj", "ac", "link", "hub", "toe1", "toe2", "heel"}


def mesh(b):
    m = b.man.transform(TURN).to_mesh()
    return np.array(m.vert_properties[:, :3]), np.array(m.tri_verts)


def suit():
    """Bodies as (link, id path, name, role, vertices, triangles), standing and closed."""
    S = Part(HERE.parent / "susanoo-cl06" / "susanoo_cl06c.fs")
    g, I, n = S.g, Id(), Text
    g["buildPod"](0, I + "pod", 0., 0.)
    for s, k in ((1, "L"), (-1, "R")): g["buildArm"](0, I + ("arm" + k), s, False)
    g["buildBack"](0, I + "back", False)
    g["buildAccess"](0, I + "access", False, False, 0.)
    g["buildCockpit"](0, I + "cockpit", True)
    for s, k in ((1, "L"), (-1, "R")): g["buildLeg"](0, I + ("leg" + k), s, 0.)
    g["buildPerson"](0, I + "person")
    cut = Manifold.cube([310, 290, 53]).translate([-155, -60, 4036])             # roof pocket for the dock's charger box
    out = []
    for b in S.B:
        if b.name in ("Roof bay base", "Cockpit pod", "Roof trim"): b.man = b.man - cut
        link = "torso"
        if b.id[0] in ("legL", "legR"):
            side = "left" if b.id[0] == "legL" else "right"
            if b.id[1] in ("tc1", "tc2"): link = f"piston_{side}"
            else: link = ("thigh_" if b.id[1] in THIGH else "foot_" if b.id[1] in FOOT else "shank_") + side
        elif b.id[0] == "person": link = "person"
        out.append((link, b.id, b.name, b.role, *mesh(b)))
    return out, g["ROLES"]


def drone():
    S = Part(HERE.parent / "sus-a1-uav" / "sus_a1_uav.fs")
    S.g["buildUav"](0, Id() + "uav", True, True)
    S.g["buildDock"](0, Id() + "dock", False, True)
    return [(b.id[0], b.id, b.name, b.role, *mesh(b)) for b in S.B], S.g["ROLES"]


if __name__ == "__main__":
    for f in (suit, drone):
        B, R = f()
        v = np.vstack([b[4] for b in B if b[0] != "person"])
        print(f.__name__, len(B), "bodies", sum(len(b[5]) for b in B), "triangles", v.min(0).round(), v.max(0).round(), sum(len(b[4]) == 0 for b in B), "empty")
