"""Pose the CL-06C suit and drone for the still renders. Uses the CAD and poses of ../animations; writes <shot>.npz for render.py and the height in ../metrics.json.
Usage: python pose.py <output folder>   (needs numpy, pyvista, manifold3d, pillow, imageio). Concept shapes, not a design."""
import json
import sys
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "animations"))
import cad                                                                      # noqa: E402
import movie as V                                                               # noqa: E402


class Store:
    """Stands in for movie.Stage: keeps the parts and their placements instead of drawing them."""
    def __init__(self): self.parts, self.at = {}, {}                             # noqa: E704
    def add(self, link, bodies, roles, opacity=None): self.parts.setdefault(link, []).extend(bodies)    # noqa: E704
    def put(self, link, T, show=True): self.at[link] = (np.array(T), show)       # noqa: E704

    def dump(self, path):
        out, n = {}, 0
        for link, bodies in self.parts.items():
            T, show = self.at.get(link, (np.eye(4), True))
            if not show: continue
            for _, role, v, f in bodies:
                q = np.asarray(v, float) / 1000
                out[f"{role}|{n}|v"] = (q @ T[:3, :3].T + T[:3, 3]).astype(np.float32); out[f"{role}|{n}|f"] = np.asarray(f, np.int32); n += 1
        np.savez_compressed(path, **out)


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    print("roles", {k: v for k, v in V.parts()["suit"][1].items()}, {k: v for k, v in V.parts()["drone"][1].items()})
    st = Store(); su = V.Suit(st, person=True); su.pose(); st.dump(out / "hero.npz")
    top = max(float(((np.asarray(v) / 1000) @ st.at[k][0][:3, :3].T + st.at[k][0][:3, 3])[:, 2].max()) for k, B in st.parts.items() if k != "person" for _, _, v, _ in B)
    (HERE.parent / "metrics.json").write_text(json.dumps({"note": "Measured on the CAD, drone docked. Concept shapes, not a design.", "height_m": round(top, 2)}, indent=1) + "\n")
    st = Store(); su = V.Suit(st); su.pose(); st.dump(out / "rear.npz")
    st = Store(); su = V.Suit(st); su.pose(fly=(.1, .1, .62), spin=.6); st.dump(out / "launch.npz")
    F = V.M["runs"]["kneel"]["frames"][250]                                      # simulated kneel, held
    st = Store(); su = V.Suit(st); su.pose(F, canopy=95, stow=1, fold=False)
    dz = F[2] - 2.337
    S = cad.Part(HERE.parent / "susanoo-cl06" / "susanoo_cl06c.fs"); S.g["buildAccess"](0, cad.Id() + "a", True, False, -dz * 1000)
    st.add("ladder", [(b.name, b.role, *cad.mesh(b)) for b in S.B if "ladder" in b.name], None); st.put("ladder", su.X["torso"])
    st.dump(out / "kneel.npz")


if __name__ == "__main__": main(Path(sys.argv[1]))
