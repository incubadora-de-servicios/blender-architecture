"""The path of the Blender add-on, headless: install the extension zip and use its operators.

    blender --background --factory-startup --python dev/addon.py -- ADDON.zip OUT_DIR

docker-compose.yml runs it in the `addon` service, after `blender --command extension build`
made the zip from blender/ (see dev/addon.sh). It does what a user does in the UI: install the
zip (Preferences > Get Extensions > Install from Disk), set the values of the panel (sidebar N,
tab AI GLADE) and press Generate House, Save JSON and Load JSON. Then it saves the scene and a
Cycles draft render in OUT_DIR. The code comes only from the installed zip, not from /src.
Exit code 0 when every step worked.
"""

import os
import sys
import time

import bpy

ADDON_ID = "ai_glade_house"


def step(text):
    print("[addon] " + text, flush=True)


def operator(op, **kwargs):
    result = op(**kwargs)
    if "FINISHED" not in result:
        raise SystemExit("[addon] FAIL %s -> %s" % (op.idname_py(), result))
    return result


def main(zip_path, out):
    os.makedirs(out, exist_ok=True)
    step("install %s" % zip_path)
    operator(bpy.ops.extensions.package_install_files, filepath=zip_path, repo="user_default",
             enable_on_install=True)
    module = next((name for name in bpy.context.preferences.addons.keys()
                   if name.endswith("." + ADDON_ID)), None)
    if module is None or not hasattr(bpy.types.Scene, "aig_house"):
        raise SystemExit("[addon] FAIL the extension is not enabled")
    package = sys.modules[module]
    step("enabled %s (%s)" % (module, os.path.dirname(package.__file__)))
    if "blender" in sys.modules:  # the repository package: it must not be what runs here
        raise SystemExit("[addon] FAIL the repository package was imported")

    scene = bpy.context.scene
    for obj in list(scene.objects):  # the cube, camera and light of the factory startup
        bpy.data.objects.remove(obj)
    props = scene.aig_house
    props.name, props.width, props.depth, props.floors = "addon_house", 12.0, 9.0, 2
    props.roof_pitch, props.style, props.tree_count, props.seed = 40.0, "medieval", 6, 7
    operator(bpy.ops.aig.generate_house)
    house = package.geometry.generator.load_model(scene)
    objects = len(scene.objects)
    step("Generate House: %s, %d objects" % (house.summary(), objects))
    if objects < 10 or len(house.floors) != 2:
        raise SystemExit("[addon] FAIL the house was not generated")

    saved = os.path.join(out, "addon_house.json")
    operator(bpy.ops.aig.save_json, filepath=saved)
    step("Save JSON: %s (%d bytes)" % (saved, os.path.getsize(saved)))

    example = os.path.join(os.environ.get("REPO_DIR", "/src"), "examples", "cottage.json")
    operator(bpy.ops.aig.load_json, filepath=example)
    step("Load JSON: %s -> %s x %s m, %d floor(s)" % (
        os.path.basename(example), props.width, props.depth, props.floors))
    operator(bpy.ops.aig.load_json, filepath=saved)  # the saved house again, from its JSON
    again = package.geometry.generator.load_model(scene)
    if again.to_dict() != house.to_dict():
        raise SystemExit("[addon] FAIL the saved JSON does not load the same house")

    package.geometry.generator.setup_camera_and_light(again, scene=scene)
    scene.render.engine = "CYCLES"
    scene.cycles.device, scene.cycles.samples = "CPU", 8
    scene.render.resolution_x, scene.render.resolution_y = 640, 480
    scene.render.resolution_percentage = 100
    scene.render.filepath = os.path.join(out, "addon_house.png")
    started = time.monotonic()
    bpy.ops.render.render(write_still=True)
    step("render: %s (%.1f s)" % (scene.render.filepath, time.monotonic() - started))
    blend = os.path.join(out, "addon_house.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    step("saved %s" % blend)

    operator(bpy.ops.aig.clear_house)
    left = [o.name for o in scene.objects if o.type == "MESH"]
    step("Clear: %d mesh objects left" % len(left))
    if left:
        raise SystemExit("[addon] FAIL Clear left %s" % ", ".join(left))
    step("OK")


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) != 2:
        raise SystemExit("usage: blender --background --python dev/addon.py -- ADDON.zip OUT_DIR")
    main(*argv)
