"""Blender (Cycles) stills of the CL-06C suit, with the sky, light and ground of tools/cad/blender_render.py.
Usage: blender -b --factory-startup -P render.py -- <folder written by pose.py> [samples] [shot ...]   writes CL-06C-<shot>.jpg here.
Only materials, light and camera are added. Concept shapes, not a design."""
import math
import sys
from pathlib import Path
import bpy
import numpy as np
HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parents[2] / "tools/cad"))
import blender_render as B                                                      # noqa: E402

# role in the CAD: (linear colour, metallic, roughness, extra)
FINISH = {
    "armor": ((.62, .64, .67), .05, .38, {"coat": .3}), "plate": ((.012, .022, .115), .10, .38, {"coat": .3}), "frame": ((.025, .027, .034), .6, .45, {}),
    "gold": ((.62, .32, .035), .75, .33, {}), "glow": ((.02, .65, 1.), 0., .4, {"emit": 5.}), "glass": ((.10, .32, .42), 0., .06, {"alpha": .24}),
    "safety": ((.65, .015, .01), .1, .4, {}), "suit": ((.80, .13, .01), 0., .8, {}), "helmet": ((.8, .8, .8), 0., .35, {}), "steel": ((.26, .15, .11), .7, .45, {}),
    "engine": ((.55, .11, .02), .2, .5, {}), "battery": ((.03, .21, .07), .1, .5, {}), "power": ((.04, .15, .5), .1, .45, {}), "backup": ((.17, .08, .33), .1, .5, {}),
    "fuel": ((.45, .025, .03), .1, .45, {}), "cooling": ((.15, .21, .30), .4, .5, {}), "person": ((.33, .35, .39), 0., .65, {}), "carbon": ((.012, .012, .014), .2, .4, {}),
    "metal": ((.35, .37, .40), .85, .35, {}), "pcb": ((.005, .13, .05), 0., .5, {}), "cell": ((.02, .32, .10), 0., .5, {}), "black": ((.006, .006, .006), 0., .6, {}),
    "white": ((.85, .85, .85), 0., .5, {})}
# camera, point looked at, lens
SHOTS = {"hero": ((7.2, -4.9, 1.6), (0, -.15, 2.12), 35), "rear": ((-6.2, -4.9, 3.3), (-.2, 0, 2.2), 35),
         "launch": ((4.1, -3.5, 6.1), (0, .05, 4.15), 40), "kneel": ((7.2, -4.6, 1.9), (.2, 0, 1.75), 35)}


def mesh(name, v, f, mat):
    me = bpy.data.meshes.new(name); me.from_pydata(v.tolist(), [], f.tolist()); me.update()
    o = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(o); me.materials.append(mat)
    bev = o.modifiers.new("edge", "BEVEL"); bev.width = .004; bev.segments = 2; bev.limit_method = "ANGLE"; bev.angle_limit = math.radians(35); bev.harden_normals = True   # rounds edges only for the light
    bpy.context.view_layer.objects.active = o; o.select_set(True)
    try: bpy.ops.object.shade_auto_smooth(angle=math.radians(35))
    except Exception: pass                                                      # noqa: BLE001,E701
    o.select_set(False)


def main(src, samples, shots):
    for k in shots:
        scene = B.reset_scene(); d = np.load(src / f"{k}.npz"); mats = {}
        for key in [x for x in d.files if x.endswith("|v")]:
            role = key.split("|")[0]
            if role not in mats: mats[role] = B.material(role, *FINISH[role])
            v = d[key]; f = d[key[:-1] + "f"]
            mesh(key, v, f, mats[role])
        B.world_and_lights(scene); B.ground(scene)
        pos, at, lens = SHOTS[k]; B.camera(scene, pos, at, lens)
        scene.render.engine = "CYCLES"; scene.cycles.samples = samples; scene.cycles.use_denoising = True
        scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
        scene.view_settings.view_transform = "AgX"; scene.view_settings.exposure = B.EXPOSURE if bpy.app.version >= (5, 0) else -2.1   # 4.x skies are dimmer
        scene.render.image_settings.file_format = "JPEG"; scene.render.image_settings.quality = 90
        scene.render.filepath = str(HERE / f"CL-06C-{k}.jpg"); bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    a = sys.argv[sys.argv.index("--") + 1:]
    main(Path(a[0]), int(a[1]) if len(a) > 1 else 96, a[2:] or list(SHOTS))
