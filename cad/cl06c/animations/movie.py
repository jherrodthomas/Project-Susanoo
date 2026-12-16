"""Render the CL-06C animations. Usage: python movie.py <scene|all> [--still t]   Scenes are the functions named scene_*.
Walking, ledges and kneeling use recorded simulation motion (motion.json); the drone landing uses a recorded flight
(cl06c-sim/camera_runs). Canopy, ladder, arms, climber, hatch latches and the drone's take-off are illustrations."""
import json, math, subprocess, sys
from pathlib import Path
import imageio.v2 as imageio
import imageio_ffmpeg
import numpy as np
import pyvista as pv
from PIL import Image, ImageDraw, ImageFont
import cad
HERE = Path(__file__).parent
W, H, FPS = 960, 720, 25
M = json.loads((HERE / "motion.json").read_text())
I4 = np.eye(4)
DROP = 1.387


def rotm(axis, a, at=(0, 0, 0)):
    k = np.array(axis, float); k /= np.linalg.norm(k)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    T = np.eye(4); T[:3, :3] = np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K
    T[:3, 3] = np.array(at) - T[:3, :3] @ np.array(at)
    return T


def mov(x, y=0, z=0): T = np.eye(4); T[:3, 3] = x, y, z; return T               # noqa: E702


def quat(p, q, rest):
    w, x, y, z = q
    T = np.eye(4)
    T[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]]
    T[:3, 3] = np.array(p) - T[:3, :3] @ np.array(rest)
    return T


def ease(t, a, b): u = min(1, max(0, (t - a) / (b - a))); return u * u * (3 - 2 * u)      # noqa: E702
def tri(v, f): return pv.PolyData(v, np.c_[np.full(len(f), 3), f].ravel())


class Stage:
    def __init__(self, light=(6, 7, 14), size=(W, H)):
        self.p = pv.Plotter(off_screen=True, window_size=size, lighting="none")
        self.p.set_background("#eff3f7")
        self.key = pv.Light(position=light, focal_point=(0, 0, 1), color="white", intensity=.85); self.key.positional = False
        self.p.add_light(self.key)
        self.p.add_light(pv.Light(position=(5, -9, 6), focal_point=(0, 0, 1), intensity=.35))
        self.p.add_light(pv.Light(position=(-9, 3, 4), focal_point=(0, 0, 1), intensity=.25))
        self.p.enable_anti_aliasing("ssaa")
        self.act, self.ground, self.shade, self.sun = {}, None, {}, np.array(light, float) / light[2]

    def add(self, link, bodies, roles, opacity=None):
        """bodies: list of (name, role, vertices mm, triangles). One actor for the solid parts, one per see-through role."""
        solid, lines, clear = [], [], {}
        for name, role, v, f in bodies:
            m = tri(v / 1000, f)
            c = roles[role]["c"] if isinstance(roles[role], dict) else roles[role]
            a = c[3] if len(c) > 3 else (opacity or 1)
            e = m.extract_feature_edges(28, boundary_edges=False, non_manifold_edges=False, manifold_edges=False)
            if e.n_points and role != "person": lines.append(e)
            m.cell_data["c"] = np.tile((np.array(c[:3]) * 255).astype(np.uint8), (m.n_cells, 1))
            (solid if a == 1 else clear.setdefault(a, [])).append(m)
        A = self.act.setdefault(link, [])
        if solid:
            s = pv.merge(solid, merge_points=False).extract_surface()
            A.append(self.p.add_mesh(s, scalars="c", rgb=True, ambient=.28, diffuse=.75, specular=.12, specular_power=12, name=f"{link}s"))
            if self.ground: A.append(self.shadow(link, s))
            if hasattr(self, "bump"):
                t = s.triangulate(); self.bump["sub"].append((A[-1], np.array(t.points), t.faces.reshape(-1, 4)[:, 1:]))
        for a, q in clear.items(): A.append(self.p.add_mesh(pv.merge(q, merge_points=False), scalars="c", rgb=True, opacity=a, ambient=.4, name=f"{link}c{a}"))
        if lines: A.append(self.p.add_mesh(pv.merge(lines, merge_points=False), color="#20242c", line_width=1.1, lighting=False, opacity=1 if opacity is None else .35, name=f"{link}l"))
        return A

    def shadow(self, link, s):
        a = self.p.add_mesh(s.copy(), color="#9aa5b1", lighting=False, name=f"{link}h")
        self.shade[id(a)] = True
        return a

    def flatten(self, T):
        """Project along the light onto the ground plane z = gx x - gy y."""
        gx, gy = self.ground
        n, l = np.array([-gx, gy, 1.]), self.sun
        S = np.eye(4); S[:3, :3] -= np.outer(l, n) / (n @ l); S[2, 3] = .006
        return S @ T

    def put(self, link, T, show=True):
        for a in self.act[link]:
            a.SetVisibility(show)
            a.user_matrix = self.flatten(T) if id(a) in self.shade else T

    def plane(self, gx=0., gy=0., x=(-14, 34), y=(-16, 16)):
        self.ground = (gx, gy)
        z = lambda q: np.c_[q, q[:, 0] * gx - q[:, 1] * gy]                     # noqa: E731
        self.p.add_mesh(pv.PolyData(z(np.array([[x[0], y[0]], [x[1], y[0]], [x[1], y[1]], [x[0], y[1]]], float)), [4, 0, 1, 2, 3]), color="#c3ccd6", lighting=False)
        pts = [z(np.array([[i, y[0]], [i, y[1]]], float)) for i in range(x[0], x[1] + 1)] + [z(np.array([[x[0], j], [x[1], j]], float)) for j in range(y[0], y[1] + 1)]
        g = pv.line_segments_from_points(np.vstack(pts) + [0, 0, .003])
        self.p.add_mesh(g, color="#8593a3", line_width=2, lighting=False)

    def rough(self, h, x=(-5., 11.), y=(-6., 6.), d=.03):
        """Uneven ground of height h(x, y), shaded by its slope; the suit's shadow is painted on it frame by frame."""
        X, Y = np.meshgrid(np.arange(x[0], x[1], d), np.arange(y[0], y[1], d), indexing="ij")
        Z = h(X, Y)
        n = np.stack([-np.gradient(Z, d, axis=0), -np.gradient(Z, d, axis=1), np.ones_like(Z)], -1); n /= np.linalg.norm(n, axis=2, keepdims=True)
        lit = np.clip(n @ (np.array([.75, -.35, .56])), 0, 1)                   # low light, so that the bumps show
        c = np.array([105, 118, 134]) + np.array([112, 106, 98]) * np.clip(lit / .8, 0, 1)[..., None]
        line = (np.abs((X + d / 2) % 1) < d) | (np.abs((Y + d / 2) % 1) < d)
        c[line] *= .8
        g = pv.StructuredGrid(X, Y, Z)
        self.bump = dict(g=g, c=c, x=x, y=y, d=d, shape=X.shape, sub=[])
        g.point_data["c"] = c.reshape(-1, 3, order="F").astype(np.uint8)
        self.p.add_mesh(g, scalars="c", rgb=True, lighting=False)

    def paint(self, posed):
        """posed: (points, triangles) in the world. Drops them along the light on to the ground's mean level and darkens it there."""
        b = self.bump; im = Image.new("L", b["shape"], 0); dr = ImageDraw.Draw(im)
        for v, f in posed:
            q = (v[:, :2] - np.outer(v[:, 2], self.sun[:2]) - [b["x"][0], b["y"][0]]) / b["d"]
            for t in q[f]: dr.polygon([tuple(p) for p in t], fill=255)
        k = np.asarray(im, float).T[..., None] / 255
        b["g"].point_data["c"] = (b["c"] * (1 - .36 * k)).reshape(-1, 3, order="F").astype(np.uint8)

    def steps(self, run, rise, x=(-5, 12), y=3.2):
        for i in range(x[0], x[1]):
            b = pv.Box((i * run, (i + 1) * run, -y, y, -2, i * rise))
            self.p.add_mesh(b, color="#c3ccd6", ambient=.45, diffuse=.55)
            self.p.add_mesh(b.extract_feature_edges(30), color="#7d8894", line_width=1.5, lighting=False)

    def cam(self, pos, at, angle=32): self.p.camera.position, self.p.camera.focal_point, self.p.camera.up, self.p.camera.view_angle = pos, at, (0, 0, 1), angle

    def shot(self):
        if hasattr(self, "bump"):
            q = []
            for a, v, f in self.bump["sub"]:
                if a.GetVisibility(): T = np.array(a.user_matrix); q.append((v @ T[:3, :3].T + T[:3, 3], f))
            self.paint(q)
        self.p.reset_camera_clipping_range()
        self.p.render()                                                        # without this every frame repeats the first
        return self.p.screenshot(None, return_img=True)


BUILT = {}


def parts():
    if not BUILT:
        BUILT["suit"], BUILT["drone"] = cad.suit(), cad.drone()
    return BUILT


class Suit:
    UP, LOW = {"ub", "ua", "up", "uc", "ej", "ec"}, {"fa", "fp", "fg", "wj", "hub", "c1", "c2", "c3"}

    def __init__(self, st, pilot=True, drone=True, person=False, xray=False):
        self.s, self.pilot, self.drone = st, pilot, drone
        B, R = parts()["suit"]
        G = {}
        for link, id, name, role, v, f in B:
            if link == "person" and not person: continue
            if id[0] == "pod" and id[1] == "canopy": link = "canopy"
            elif id[0] in ("armL", "armR") and id[1] in self.UP: link = "upper"
            elif id[0] in ("armL", "armR") and id[1] in self.LOW: link = "fore"
            elif name == "Entry ladder (folded)": link = "fold"
            elif name.startswith("Pilot"): link = "pilot"
            elif xray and name in ("Power pack housing", "Silencer heat shield", "Air cleaner shell", "Right Air cleaner shell", "Left Silencer heat shield"): link = "shell"
            if link.startswith("piston"): continue
            G.setdefault(link, []).append((name, role, v, f))
        for k, b in G.items(): st.add(k, b, R)
        if xray: st.add("ghost", G["shell"], R, opacity=.16)
        self.links = list(G)
        if drone:
            B, R = parts()["drone"]
            for k in ("dock", "uav"): st.add(k, [(n, r, v, f) for l, _, n, r, v, f in B if l == k and "propeller (" not in n], R)
            props = [(n, r, v, f) for l, _, n, r, v, f in B if "propeller (" in n]
            self.props = []
            for i, (n, r, v, f) in enumerate(props): st.add(f"prop{i}", [(n, r, v, f)], R); self.props.append((v.min(0) + v.max(0)) / 2000)
        self.rods = {}
        for s in (1, -1):
            for j, (a, b) in enumerate((((.47, .03, 1.85), (.49, .01, 1.19)), ((.66, .03, 1.85), (.69, .01, 1.19)))):
                A, Z = (np.array([p[1], p[0] * s, p[2], 1]) for p in (a, b))
                self.rods[s, j] = (A, Z)
                st.add(f"rod{s}{j}b", [("", "frame", *self.unit(44))], parts()["suit"][1]); st.add(f"rod{s}{j}r", [("", "gold", *self.unit(24))], parts()["suit"][1])

    @staticmethod
    def unit(r):
        c = pv.Cylinder(center=(0, 0, 500), direction=(0, 0, 1), radius=r, height=1000, resolution=20).triangulate()
        return np.array(c.points), c.faces.reshape(-1, 4)[:, 1:]

    def span(self, link, a, b):
        t = b - a; L = np.linalg.norm(t); t /= L
        u = np.cross([0, 1, 0], t); u /= np.linalg.norm(u)
        T = np.eye(4); T[:3, :3] = np.c_[u, np.cross(t, u), t * L]; T[:3, 3] = a
        self.s.put(link, T)

    def pose(self, frame=None, canopy=0., stow=0., fly=None, spin=0., pilot=None, fold=True, ghost=None, loose=0.):
        """frame: 49 numbers (7 bodies: position, quaternion) or None for standing."""
        if frame is None: X = {b: I4 for b in M["bodies"]}
        else: X = {b: quat(frame[7 * i:7 * i + 3], frame[7 * i + 3:7 * i + 7], M["rest"][b]) for i, b in enumerate(M["bodies"])}
        t, S = X["torso"], self.s
        sh, el, wr = np.array([.04, 2.86]), np.array([.712, 2.188]), np.array([1.03, 1.40])
        head = lambda a, b: math.atan2(b[1] - a[1], b[0] - a[0])                # noqa: E731
        up = stow * (math.radians(-20) - head(sh, el))
        low = stow * (math.radians(55) - head(el, wr))
        Y = (0, -1, 0)
        U = rotm(Y, up, (sh[0], 0, sh[1]))
        e2 = U @ [el[0], 0, el[1], 1]
        V = mov(e2[0] - el[0], 0, e2[2] - el[1]) @ rotm(Y, low, (el[0], 0, el[1]))
        for k in self.links:
            if k in X: S.put(k, X[k])
        if "person" in self.links: S.put("person", I4)
        S.put("canopy", t @ rotm(Y, math.radians(canopy), (.39, 0, 3.99)))
        S.put("upper", t @ U); S.put("fore", t @ V)
        S.put("fold", t, fold); S.put("pilot", t, self.pilot if pilot is None else pilot)
        if "shell" in self.links:
            S.put("shell", t, not ghost); S.put("ghost", t, bool(ghost))
        if self.drone:
            D = t @ mov(-.085, 0, 4.1)
            S.put("dock", D)
            F = D if fly is None else D @ mov(*fly)
            S.put("uav", F)
            for i, c in enumerate(self.props): S.put(f"prop{i}", F @ rotm((0, 0, 1), spin * (1 if i in (0, 3) else -1), c))
        for (s, j), (a, b) in self.rods.items():
            side = "left" if s > 0 else "right"
            a, b = (X["thigh_" + side] @ a)[:3], (X["shank_" + side] @ b)[:3]
            m = a + (b - a) * .58
            self.span(f"rod{s}{j}b", a, m); self.span(f"rod{s}{j}r", m, b)
        self.X = X


FONT = {k: ImageFont.truetype("C:/Windows/Fonts/" + f, n) for k, f, n in (("big", "seguisb.ttf", 25), ("small", "segoeui.ttf", 17))}


def caption(img, title, note, ink=(28, 34, 44)):
    im = Image.fromarray(img).convert("RGB")
    im.paste(Image.blend(im.crop((0, im.height - 42, im.width, im.height)), Image.new("RGB", (im.width, 42), "white"), .82), (0, im.height - 42))
    d = ImageDraw.Draw(im)
    d.text((22, 16), title, font=FONT["big"], fill=ink)
    d.text((22, im.height - 34), note, font=FONT["small"], fill=(70, 80, 94))
    return np.array(im)


def save(name, frames, n, still=None):
    """frames(i) -> image. Writes <name>.mp4 (25 fps) and <name>.gif (10 fps, 440 px)."""
    if still is not None:
        Image.fromarray(frames(min(n - 1, int(still * FPS)))).save(HERE / f"_{name}.png"); return
    with imageio.get_writer(HERE / f"{name}.mp4", fps=FPS, codec="libx264", quality=None, macro_block_size=8, output_params=["-crf", "26", "-preset", "slow", "-movflags", "+faststart"]) as w:
        for i in range(n): w.append_data(frames(i))
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-i", str(HERE / f"{name}.mp4"), "-vf",
                    "fps=10,scale=440:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=64:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle", str(HERE / f"{name}.gif")], check=True)
    print(name, n, "frames", *(f"{x} {(HERE / f'{name}.{x}').stat().st_size / 1e6:.1f} MB" for x in ("mp4", "gif")), flush=True)


def walk(key, title, note, cam, gx=0., steps=None, still=None, name=None, gy=0., rough=None, load=False):
    F = M["runs"][key]["frames"]
    st = Stage()
    if steps: st.steps(*steps)
    elif rough: st.rough(rough)
    else: st.plane(gx, gy)
    su = Suit(st)
    if load:                                                                   # the simulated load, a box fixed to the torso: centre and size as in the simulation
        b = pv.Box((850, 1650, -765, 765, 1500, 2100)).triangulate()
        st.add("load", [("", "load", np.array(b.points), b.faces.reshape(-1, 4)[:, 1:])], {"load": [.72, .55, .36]})
    x = np.array(F)[:, [0, 2]]
    k = np.hanning(41); k /= k.sum()
    sm = np.c_[[np.convolve(np.pad(x[:, j], 20, mode="edge"), k, "valid") for j in (0, 1)]].T

    def frame(i):
        su.pose(F[i])
        if load: st.put("load", su.X["torso"])
        c = np.array([sm[i, 0], 0, sm[i, 1] - .15]); st.cam(c + cam, c)
        return caption(st.shot(), title, note)
    return frame, len(F)


SIM = "Simulated motion, 3.8 t with the new power pack. Concept only."


def scene_walk(still=None): save("walk", *walk("flat", "Walking on flat ground", SIM, (8.2, 7.4, 1.8)), still)
def scene_slope(still=None): save("slope", *walk("up20", "Climbing a 20° slope", SIM, (3.5, 11.5, 1.0), gx=math.tan(math.radians(20))), still)


def pair(name, left, right, stop, still, **k):
    """Two runs side by side, each 640 px wide. left, right: (run, title, note). The left one is held from frame `stop`, just after its
    fall: the tumble after it is not realistic."""
    a, _ = walk(left[0], "", "", **k); b, m = walk(right[0], "", "", **k)
    c = (W - 640) // 2

    def crop(im, t, q): return caption(a_strip(im)[:, c:c + 640], t, q)

    def frame(i):
        return np.hstack([crop(a(min(i, stop)), *left[1:]), np.full((H, 8, 3), 255, np.uint8), crop(b(i), *right[1:])])
    save(name, frame, m, still)


def scene_ledges(still=None):
    pair("ledges", ("ledges", "0.2 m ledges: old controller", "Falls after 5.6 s. Simulated motion, 3.8 t."),
         ("ledges_fixed", "Lower hips + joint-speed limit", "Same course, no fall. Tested copy only."), 143, still, cam=(2.2, 12.5, 1.6), steps=(1., .2))


def scene_sideslope(still=None):
    pair("sideslope", ("cross20_loaded", "20° side slope: old controller", "Falls after 5.6 s. Simulated, 3.8 t suit with 890 kg."),
         ("cross20_loaded_new", "With the new balance layer", "Same slope and load, no fall. Concept only."), 141, still, cam=(11.5, 3.2, 1.2), gy=math.tan(math.radians(20)), load=True)


def scene_rubble(still=None):
    sys.path.insert(0, str(HERE.parent / "power-pack")); sys.dont_write_bytecode = True
    import footholds
    w = footholds.waves(2000, .6, 2.0)                                          # the ground of runs rubble2000*, as in footholds.grounds
    pair("rubble", ("rubble2000", "±12 cm rubble: old controller", "Falls after 3.3 s. Simulated motion, 3.8 t."),
         ("rubble2000_new", "With the new balance layer", "Same ground, no fall. Concept only."), 85, still, cam=(5.5, 9.5, 4.2), rough=lambda x, y: w(x, y) * .12 * .55)


def a_strip(im):                                                               # blank the single-view captions before cropping
    im = im.copy(); im[10:52] = im[8:9]; im[H - 42:] = im[H - 43:H - 42]
    return im


def scene_powerpack(still=None):
    st = Stage(); st.plane(x=(-9, 9), y=(-9, 9)); su = Suit(st, xray=True)

    def frame(i):
        t = i / FPS
        a = math.radians(180 - 72 * math.cos(2 * math.pi * t / 12))
        su.pose(ghost=2.5 < t < 11.2)
        c = np.array([-.7, 0, 2.95]); st.cam(c + [6.2 * math.cos(a), 6.2 * math.sin(a), 1.5], c, 30)
        return caption(st.shot(), "Hybrid power pack", "Orange engine, gold generator, red fuel, green battery, blue electronics. Concept only.")
    save("powerpack", frame, 12 * FPS, still)


def scene_drone(still=None):
    run = json.loads((HERE.parent / "cl06c-sim" / "camera_runs" / "camera_shake50-00.json").read_text())
    tr = run["trail"]
    T = np.array([q[0] for q in tr]); P = np.array([q[1:4] for q in tr], float)
    P[:, 2] -= P[-1, 2]
    up, gap = 6.0, .6                                                          # take-off (illustration), then the recorded landing
    t0 = float(T[np.argmax(np.linalg.norm(P, axis=1) < 9.0)])                   # show the last 9 m
    P0 = [np.interp(t0, T, P[:, j]) for j in range(3)]
    st = Stage(); st.plane(x=(-14, 26), y=(-20, 20)); su = Suit(st)

    def where(t):
        if t < up:
            return np.array([P0[0] * ease(t, 2.6, up), -P0[1] * ease(t, 2.6, up), P0[2] * ease(t, 1.0, 5.0)])
        s = t0 + max(0, t - up - gap)
        return np.array([np.interp(s, T, P[:, 0]), -np.interp(s, T, P[:, 1]), np.interp(s, T, P[:, 2])])
    n = int((up + gap + T[-1] - t0 + 1.5) * FPS)
    look = np.array([0, 0, 3.7]); C = []
    for i in range(n):
        w = where(i / FPS); d = np.linalg.norm(w)
        C.append([*(look + w * .5), 5.5 + 1.75 * d])
    k = np.hanning(51); k /= k.sum()
    C = np.array([np.convolve(np.pad(c, 25, mode="edge"), k, "valid") for c in np.array(C).T]).T

    def frame(i):
        t = i / FPS; w = where(t); flying = .4 < t < n / FPS - 1.2
        su.pose(fly=tuple(w), spin=i * 2.1 if flying else 0)
        c = C[i, :3]; st.cam(c + np.array([.62, -.72, .3]) * C[i, 3], c, 34)
        return caption(st.shot(), "Drone launch and camera-guided landing", "Take-off is an illustration." if t < up else f"Recorded simulated landing: {run['error_m'] * 1000:.0f} mm from centre. Concept only.")
    save("drone", frame, n, still)


def limb(st, n): st.add(n, [("", "suit", *Suit.unit(62))], parts()["suit"][1])


class Climber:
    """Simple jointed figure, 1.75 m: an illustration, not the posture search in boarding.py."""

    def __init__(self, st):
        self.s = st; R = parts()["suit"][1]
        for k, r in (("thL", 74), ("thR", 74), ("shL", 56), ("shR", 56), ("uaL", 48), ("uaR", 48), ("faL", 40), ("faR", 40), ("trunk", 135)): st.add("c" + k, [("", "suit", *Suit.unit(r))], R)
        b = pv.Sphere(radius=122, theta_resolution=24, phi_resolution=24); st.add("chead", [("", "helmet", np.array(b.points), b.faces.reshape(-1, 4)[:, 1:])], R)
        self.keys = ["thL", "thR", "shL", "shR", "uaL", "uaR", "faL", "faR", "trunk", "head"]

    def two(self, a, b, l1, l2, bend):
        d = b - a; L = min(np.linalg.norm(d), (l1 + l2) * .999); d = d / np.linalg.norm(d)
        h = (l1 * l1 - l2 * l2 + L * L) / (2 * L)
        n = bend - d * (bend @ d); n /= np.linalg.norm(n)
        return a + d * h + n * math.sqrt(max(0, l1 * l1 - h * h)), a + d * L

    def pose(self, pel, yaw, lean, fl, fr, hl, hr, show=True):
        S = self.s
        if not show:
            for k in self.keys: S.put("c" + k, I4, False)
            return
        f = np.array([math.cos(yaw), math.sin(yaw), 0]); l = np.array([-f[1], f[0], 0]); up = np.array([0, 0, 1])
        t = f * math.sin(lean) + up * math.cos(lean)
        neck = pel + t * .52
        sp = lambda k, a, b: Suit.span(self, "c" + k, a, b)                      # noqa: E731
        sp("trunk", pel - t * .05, neck); S.put("chead", mov(*(neck + t * .2)))
        for k, s, foot, hand in (("L", 1, fl, hl), ("R", -1, fr, hr)):
            h = pel + l * .1 * s; kn, an = self.two(h, foot, .43, .43, f + up * .2)
            sp("th" + k, h, kn); sp("sh" + k, kn, an)
            q = neck + l * .2 * s - t * .04; e, w = self.two(q, hand, .3, .3, -up * .8 - f * .3 + l * s * .5)
            sp("ua" + k, q, e); sp("fa" + k, e, w)


def scene_boarding(still=None):
    F = M["runs"]["kneel"]["frames"]                                            # 1 s standing, 6 s down, 14 s held, 6 s up, 1 s
    st = Stage(); st.plane(x=(-9, 10), y=(-9, 9)); su = Suit(st, pilot=False)
    R = parts()["suit"][1]
    dx, dz = np.array(F[250])[[0, 2]] - [0, 2.337]
    S = cad.Part(HERE.parent / "susanoo-cl06" / "susanoo_cl06c.fs"); S.g["buildAccess"](0, cad.Id() + "a", True, False, -dz * 1000)
    st.add("ladder", [(b.name, b.role, *cad.mesh(b)) for b in S.B if "ladder" in b.name], R)
    man = Climber(st)
    top, g = np.array([.815, 2.85]), -dz
    tz = [g + (2.866 - g) * i / 4 for i in (1, 2, 3)]
    tx = [1.365 + (top[0] - 1.365) * (z - g - .025) / (top[1] - g - .025) for z in tz]
    rail = lambda z: 1.365 + (top[0] - 1.365) * (z - g - .025) / (top[1] - g - .025)       # noqa: E731
    G = g                                                                      # ground height in the suit's standing frame
    a = .09                                                                    # ankle above the sole
    # time, pelvis (x, z), yaw deg, lean deg, left foot, right foot (x, z), hands (x, half width, z)
    K = [(0, (2.6, .93), 180, 4, (2.6, a), (2.6, a), (2.5, .25, .85)),
         (1.2, (2.05, .92), 180, 6, (1.95, a), (2.3, a + .1), (1.9, .25, .95)),
         (2.0, (1.68, .93), 180, 8, (1.62, a), (1.66, a), (1.34, .27, 1.25)),
         (2.9, (1.56, 1.12), 180, 10, (tx[0] + .07, tz[0] - G + a), (1.6, a), (1.2, .28, 1.5)),
         (3.8, (1.42, 1.42), 180, 10, (tx[0] + .07, tz[0] - G + a), (tx[1] + .07, tz[1] - G + a), (.97, .5, 1.75)),
         (4.8, (1.26, 1.78), 180, 12, (tx[2] + .07, tz[2] - G + a), (tx[1] + .07, tz[1] - G + a), (.92, .62, 1.95)),
         (5.8, (1.10, 1.98), 180, 18, (tx[2] + .07, tz[2] - G + a), (tx[2] + .07, tz[2] - G + a), (.92, .62, 1.98)),
         (7.0, (.78, 2.02), 180, 22, (.42, 1.38), (tx[2] + .05, tz[2] - G + a), (.88, .6, 2.0)),
         (8.0, (.42, 1.98), 180, 24, (.42, 1.30), (.5, 1.32), (.5, .45, 1.95)),
         (9.2, (.18, 1.88), 360, 22, (.38, 1.28), (.38, 1.28), (.42, .4, 1.8)),
         (10.2, (-.02, 1.54), 360, 2, (.37, 1.28), (.37, 1.28), (.35, .28, 1.68))]
    KT = np.array([k[0] for k in K]); KV = np.array([np.hstack([np.ravel(v) for v in k[1:]]) for k in K], float)
    A, B = 7.6, 18.2                                                           # climb starts / ends on the film's clock
    n = int(31.5 * FPS)
    # film clock -> simulation frame: down 0-7 s, hold while boarding, then stand up
    def sim(t): return min(175, int(t * FPS)) if t < 20.2 else min(len(F) - 1, int((21. + (t - 20.2)) * FPS))

    def frame(i):
        t = i / FPS
        fr = F[sim(t)]
        open_ = ease(t, 5.6, 7.4) - ease(t, 18.3, 20.0)
        lad = ease(t, 6.4, 7.6) - ease(t, 18.3, 19.4)
        su.pose(fr, canopy=95 * open_, stow=ease(t, .2, 3.5) - ease(t, 24.5, 28), pilot=t >= B, fold=lad < .02)
        X = su.X["torso"]
        d = np.array([1.365 - top[0], 0, g + .025 - top[1]]); L = np.linalg.norm(d); d /= L
        sc = np.eye(4); sc[:3, :3] += (max(lad, .02) - 1) * np.outer(d, d); o = np.array([top[0], 0, top[1]]); sc[:3, 3] = o - sc[:3, :3] @ o
        st.put("ladder", X @ sc, lad >= .02)
        if t < B:
            u = min(10.2, max(0, t - A)); v = [np.interp(u, KT, KV[:, j]) for j in range(KV.shape[1])]
            j = min(len(KT) - 2, max(0, int(np.searchsorted(KT, u, "right") - 1))); h = math.sin(math.pi * (u - KT[j]) / (KT[j + 1] - KT[j])) * .09
            lift = [h if abs(KV[j + 1][q] - KV[j][q]) > .02 or abs(KV[j + 1][q + 1] - KV[j][q + 1]) > .02 else 0 for q in (4, 6)]
            w = np.array([X[0, 3] if u >= 2.0 else X[0, 3], 0, 0])
            yaw = math.radians(v[2]); l = np.array([-math.sin(yaw), math.cos(yaw), 0])
            c = lambda x, z, y=0: np.array([x, 0, z]) + w + l * y                # noqa: E731
            man.pose(c(v[0], v[1]), yaw, math.radians(v[3]), c(v[4], v[5] + lift[0], .11), c(v[6], v[7] + lift[1], -.11), c(v[8], v[10], v[9]), c(v[8], v[10], -v[9]))
        else: man.pose(*[None] * 7, show=False)
        z = 1 - ease(t, 4, 7.5) + ease(t, 19.5, 23)
        c = np.array([.35, 0, 1.45 + .75 * z]); r = 6.6 + 3.4 * z; a_ = math.radians(52 - 8 * z)
        st.cam(c + [r * math.cos(a_), r * math.sin(a_), 1.3 + .5 * z], c, 32)
        return caption(st.shot(), "Kneel, climb in, stand up", "Kneel and stand are simulated. Canopy, ladder, arms and climber are an illustration.")
    save("boarding", frame, n, still)


if __name__ == "__main__":
    S = {k[6:]: v for k, v in globals().items() if k.startswith("scene_")}
    still = [float(x) for x in sys.argv[sys.argv.index("--still") + 1].split(",")] if "--still" in sys.argv else [None]
    for k in S if sys.argv[1] == "all" else sys.argv[1].split(","):
        for t in still:
            S[k](t)
            if t is not None: (HERE / f"_{k}.png").replace(HERE / f"_{k}-{t:04.1f}.png")
