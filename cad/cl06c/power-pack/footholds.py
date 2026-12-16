"""Steadier footholds for the project's walker. The sole is rested on the ground as a rigid plate would rest under its load: on three or
more points that surround the load point. Steps are moved along the walk,
within the project's own limit, to where that support reaches furthest around the load point. Synthetic, no evidence credit."""
import math
import numpy as np


def hull(P):
    """Convex hull of 2D points, counter-clockwise."""
    P = sorted({(round(float(a), 6), round(float(b), 6)) for a, b in P})
    if len(P) < 3: return P
    def half(pts):
        o = []
        for q in pts:
            while len(o) > 1 and (o[-1][0] - o[-2][0]) * (q[1] - o[-2][1]) - (o[-1][1] - o[-2][1]) * (q[0] - o[-2][0]) <= 1e-12: o.pop()
            o.append(q)
        return o[:-1]
    return half(P) + half(P[::-1])


def margin(P, p):
    """Distance from p to the nearest edge of the convex hull of the 2D points P (negative outside)."""
    H = hull(P)
    if len(H) < 3: return -0.05
    return min(((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(H, H[1:] + H[:1]))


def rest(Q, z, p):
    """Plane (c, slope x, slope y) of a rigid plate resting on the heights z at Q and loaded at p: the lowest plane at p that clears
    every point. Exchange method: a triangle of contacts around p, swapped until nothing pokes through."""
    x, y, h = Q[:, 0].tolist(), Q[:, 1].tolist(), z.tolist()
    px, py = p

    def shares(a, b, c):                                                        # of the load at p, carried by the three contacts
        D = (x[b] - x[a]) * (y[c] - y[a]) - (x[c] - x[a]) * (y[b] - y[a])
        if abs(D) < 1e-9: return None
        v = ((px - x[a]) * (y[c] - y[a]) - (x[c] - x[a]) * (py - y[a])) / D
        w = ((x[b] - x[a]) * (py - y[a]) - (px - x[a]) * (y[b] - y[a])) / D
        return min(1 - v - w, v, w)
    x0, x1, y0, y1 = min(x), max(x), min(y), max(y)
    at = lambda a, b: int(np.argmin(np.abs(Q - [a, b]).sum(1)))                                    # noqa: E731
    k = [at(x0, y0), at(x1, y0), at(x1, y1), at(x0, y1)]
    t = next(t for t in ([k[0], k[1], k[2]], [k[0], k[2], k[3]], [k[0], k[1], k[3]], [k[1], k[2], k[3]]) if shares(*t) > -1e-9)
    for _ in range(200):
        a, b, e = t
        D = (x[b] - x[a]) * (y[e] - y[a]) - (x[e] - x[a]) * (y[b] - y[a])
        sx = ((h[b] - h[a]) * (y[e] - y[a]) - (h[e] - h[a]) * (y[b] - y[a])) / D
        sy = ((x[b] - x[a]) * (h[e] - h[a]) - (x[e] - x[a]) * (h[b] - h[a])) / D
        c = (h[a] - sx * x[a] - sy * y[a], sx, sy)
        gap = c[0] + Q[:, 0] * sx + Q[:, 1] * sy - z
        q = int(gap.argmin())
        if gap[q] > -1e-7: break
        best = None
        for i in range(3):
            u = t.copy(); u[i] = q
            w = shares(*u)
            if w is not None and (best is None or w > best[0]): best = (w, u)
        t = best[1]
    return c


def waves(seed, lo, hi, n=40):
    """A smooth random height field with RMS 1: n waves of random direction and wavelength lo to hi metres."""
    g = np.random.default_rng(seed)
    a, L, f = g.uniform(0, 2 * math.pi, n), g.uniform(lo, hi, n), g.uniform(0, 2 * math.pi, n)
    kx, ky = 2 * math.pi / L * np.cos(a), 2 * math.pi / L * np.sin(a)
    def h(x, y):
        v = np.cos(np.multiply.outer(x, kx) + np.multiply.outer(y, ky) + f).sum(-1) * math.sqrt(2 / n)
        return v if np.ndim(v) else float(v)
    return h


def heights(G, x, y):
    """Ground heights at arrays x, y (fast for the rubbles, point by point otherwise)."""
    if hasattr(G, "fr"): return heights(G.G, *G.world(x, y))
    if hasattr(G, "e"): return heights(G.G, x, y) + G.err * G.e(*(G.G.world(x, y) if hasattr(G.G, "fr") else (x, y)))
    if getattr(G, "w", None): return G.w(x, y) * G.t["amp_m"] * .55
    if G.t["kind"] == "rubble":
        return G.t["amp_m"] * np.sin(2 * np.pi * x / G.period + 1.7 * np.tanh(2 * y)) * (.75 + .25 * np.cos(2.4 * y))
    if G.t["kind"] == "plane": return x * G.gx - y * G.gy
    return np.array([G(a, b) for a, b in zip(np.ravel(x), np.ravel(y))]).reshape(np.shape(x))


class Framed:
    """Ground G as seen from a walking frame at (x0, y0) turned by a: the suit always walks along its own x."""
    def __init__(self, G, fr): self.G, self.fr, self.t, self.period = G, fr, G.t, G.period

    def world(self, x, y):
        x0, y0, a = self.fr
        return x0 + math.cos(a) * x - math.sin(a) * y, y0 + math.sin(a) * x + math.cos(a) * y

    def __call__(self, x, y): return self.G(*self.world(x, y))


def grounds(Ground, err=0.0, err_seed=0):
    """Ground with irregular rubble when the terrain has a seed (same RMS height as the course's bumps of that amplitude), and the
    ground as the planner sees it, off by smooth errors of `err` m RMS."""
    class Rough(Ground):
        def __init__(self, t, period):
            super().__init__(t, t.get("period", period))
            self.w = waves(t["seed"], .6, 2.0) if "seed" in t else None

        def __call__(self, x, y):
            return self.w(x, y) * self.t["amp_m"] * .55 if self.w else super().__call__(x, y)

    class Seen:
        def __init__(self, G): self.G, self.t, self.period, self.e, self.err = G, G.t, G.period, waves(err_seed, .3, 1.5), err
        def __call__(self, x, y): return self.G(x, y) + err * self.e(*(self.G.world(x, y) if hasattr(self.G, "fr") else (x, y)))
    return Rough, Seen


def make(Gait, max_tilt=0.45, tol=0.006, cxs=np.round(np.arange(-.24, .33, .06), 2), shift=None, pull=0.05, keep=0.15, flat=0.03):
    class Fast(Gait):
        """The project's rule, with the ground heights taken as arrays."""
        def _rest(self, x, y, ry, rx):
            P = self._grid
            need = heights(self.G, x + P[:, 0], y + P[:, 1]) + math.tan(ry) * P[:, 0] - math.tan(rx) * P[:, 1]
            z = float(need.max()); on = P[need > z - 0.01]
            hx, hy = np.ptp(on[:, 0]) / 2, np.ptp(on[:, 1]) / 2
            return z, float((on[:, 0].min() + on[:, 0].max()) / 2), len(on) / len(P) * min(hx, 2 * hy)

        def hold(self, x, y):
            key = (round(x, 4), round(y, 4))
            if key not in self._holds:
                def plane(xs, ys):
                    X, Y = (v.ravel() for v in np.meshgrid(xs, ys, indexing="ij"))
                    _, b, c = np.linalg.lstsq(np.c_[np.ones(len(X)), X, Y], heights(self.G, x + X, y + Y), rcond=None)[0]
                    return round(-math.atan(b), 9), round(math.atan(c), 9)
                best = None
                for ry, rx in sorted({plane(np.linspace(self.x0, self.x1, 13), np.linspace(-self.yo, self.yo, 5)), (0.0, 0.0),
                                      plane(np.linspace(-1.0, 1.0, 21), np.linspace(-0.5, 0.5, 5))}):
                    z, cx, score = self._rest(x, y, ry, rx)
                    if best is None or score > best[4] + 1e-6: best = (z, ry, rx, cx, score)
                self._holds[key] = best
            return self._holds[key]

    class Steady(Gait):
        def __init__(self, p, G, W):
            super().__init__(p, G, W)
            if shift: self.shift = shift
            self.base = Fast(p, G, W)                                           # the project's own rule
            self.own = {}                                                       # footholds where the project's own pose is steady
            self._g2 = np.array([(a, b) for a in np.linspace(self.x0, self.x1, 41) for b in np.linspace(-self.yo, self.yo, 13)])

        def hold(self, x, y):
            key = (round(x, 4), round(y, 4))
            if key in self._holds: return self._holds[key]
            Q = self._g2
            z = heights(self.G, x + Q[:, 0], y + Q[:, 1])
            old = self.base.hold(x, y)                                            # keep the project's choice where it is already steady
            gap = old[0] - math.tan(old[1]) * Q[:, 0] + math.tan(old[2]) * Q[:, 1] - z
            m = margin(Q[gap < tol], np.array([old[3], 0.0]))
            self.own[key] = m >= keep and (flat < .1 or math.hypot(old[1], old[2]) < .12)
            if m >= keep and (flat < .1 or math.hypot(old[1], old[2]) < .12):
                self._holds[key] = old[:4] + (m,)
                return self._holds[key]
            best = None
            for cx in cxs:
                c, al, be = rest(Q, z, (cx, 1e-4))
                if max(abs(al), abs(be)) > max_tilt: continue
                on = Q[c + al * Q[:, 0] + be * Q[:, 1] - z < tol]
                s = margin(on, np.array([cx, 0.0])) - pull * abs(cx - .05) - flat * math.hypot(al, be)
                if best is None or s > best[4]:
                    best = (c, -math.atan(al), math.atan(be), float(cx), s)
            best = best or old[:4] + (-1.0,)
            self._holds[key] = best
            return best

        def place(self, x, y):
            key = (round(x, 4), round(y, 4))
            if key not in self._place:
                b = self.base.place(x, y)                                       # keep the project's step where it is already steady
                self.hold(b, y)
                if self.own.get((round(b, 4), round(y, 4))):
                    self._place[key] = b
                    return b
                n = int(round(self.shift / 0.02))
                sh = np.round(np.arange(-n, n + 1) * 0.02, 3)
                sc = np.array([min(self.hold(x + s + d, y)[4] for d in (-.02, 0, .02)) for s in sh])
                self._place[key] = x + float(min((s for s, v in zip(sh, sc) if v >= sc.max() - .01), key=abs))
            return self._place[key]
    return Steady
