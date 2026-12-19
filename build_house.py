#!/usr/bin/env python3
"""Headless house builder.

    blender --background --python build_house.py -- examples/small_house.json \
        --out out/small_house.blend --render out/small_house.png [--gltf out/small_house.glb] \
        [--animate out/small_house.mp4 --fps 12]

Loads a house JSON, generates the geometry, optionally saves a .blend, exports
a binary glTF and renders a preview, and with ``--animate`` the construction
animation (README section 16) as an MP4 video. Everything after ``--`` is parsed by this script; Blender
ignores it.
"""

from __future__ import annotations

import argparse
import os
import sys
import time

# Make the repo importable no matter where Blender was launched from.
REPO = os.path.dirname(os.path.abspath(__file__))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import bpy  # noqa: E402

from blender.geometry import common, generator  # noqa: E402
from blender.model import House, ValidationError  # noqa: E402


#: Camera elevation of the render, and of the --interior cutaway (degrees), its zoom.
CAMERA_DEFAULT = 30.0
INTERIOR_ANGLE = 62.0
INTERIOR_ZOOM = 1.2


def parse_args(argv=None):
    argv = argv if argv is not None else sys.argv
    args = argv[argv.index("--") + 1 :] if "--" in argv else []

    parser = argparse.ArgumentParser(prog="build_house.py")
    parser.add_argument("model", help="path to a house JSON file")
    parser.add_argument("--out", help="save the result as a .blend here")
    parser.add_argument("--render", help="render a preview PNG here")
    parser.add_argument(
        "--gltf",
        help="export the scene as binary glTF (.glb) here, for a web 3D viewer",
    )
    parser.add_argument(
        "--engine",
        default="EEVEE",
        help=(
            "render engine: EEVEE (auto-detects the right identifier for this "
            "Blender version), WORKBENCH, CYCLES, or a raw identifier"
        ),
    )
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=960)
    parser.add_argument("--samples", type=int, default=32)
    parser.add_argument(
        "--camera-angle",
        type=float,
        default=CAMERA_DEFAULT,
        help="camera elevation in degrees (diorama 3/4 view)",
    )
    parser.add_argument(
        "--zoom",
        type=float,
        default=1.0,
        help="move the camera closer (2 = half the distance), for close-ups",
    )
    parser.add_argument(
        "--interior",
        action="store_true",
        help="a cutaway to see inside: the roof and the upper floors are not rendered, the "
        "camera is higher (%g degrees unless --camera-angle) and closer" % 62.0,
    )
    parser.add_argument(
        "--no-environment",
        action="store_true",
        help="skip terrain and vegetation",
    )
    parser.add_argument(
        "--animate",
        help=(
            "render the construction animation here: an .mp4 video (H.264), or a "
            "directory for PNG frames"
        ),
    )
    parser.add_argument("--fps", type=int, default=24, help="frames per second of --animate")
    parser.add_argument(
        "--speed",
        type=float,
        default=1.0,
        help="speed of the construction (2 = twice as fast, half the frames)",
    )
    parser.add_argument(
        "--no-growth",
        action="store_true",
        help="with --animate: the garden is there from the start (no GROW_* events)",
    )
    parser.add_argument(
        "--no-evening",
        action="store_true",
        help="with --animate: end on the finished house in daylight (no SUNSET, LIGHT_WINDOW)",
    )
    parser.add_argument(
        "--orbit",
        type=float,
        default=10.0,
        help="with --animate: the camera orbits the house at this many degrees per second "
        "and stops on the static view (0 = fixed camera)",
    )
    parser.add_argument(
        "--frames",
        help="with --animate: only these frames, FIRST-LAST or FIRST-LAST:STEP (previews, tests)",
    )
    parser.add_argument(
        "--resize",
        nargs=2,
        type=float,
        metavar=("WIDTH", "DEPTH"),
        help="resize the house before generating (proves regeneration)",
    )
    return parser.parse_args(args)


#: EEVEE's identifier moved around: BLENDER_EEVEE (<=4.1), BLENDER_EEVEE_NEXT
#: (4.2-4.5), BLENDER_EEVEE again in 5.x. Try them all rather than assume.
ENGINE_ALIASES = {
    "EEVEE": ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"),
    "WORKBENCH": ("BLENDER_WORKBENCH",),
    "CYCLES": ("CYCLES",),
}


def set_engine(scene, engine: str, samples: int) -> str:
    """Set the render engine, falling back to Workbench if unavailable."""
    # The static RNA enum lists only the built-in engines: an engine of an add-on
    # (CYCLES) is missing from it even when it is registered. So also try the
    # assignment itself, which accepts every registered engine.
    available = {
        item.identifier
        for item in scene.bl_rna.properties["render"].fixed_type.bl_rna.properties[
            "engine"
        ].enum_items
    }
    candidates = ENGINE_ALIASES.get(engine.upper(), (engine,))
    chosen = next((name for name in candidates if name in available), None)
    if chosen is None:
        for name in candidates:
            try:
                scene.render.engine = name
            except TypeError:
                continue
            chosen = name
            available.add(name)
            break
    if chosen is None:
        print(
            f"[build_house] engine {engine} not available "
            f"(tried {list(candidates)}); options: {sorted(available)}"
        )
        chosen = "BLENDER_WORKBENCH"
    engine = chosen
    scene.render.engine = engine

    if engine.startswith("BLENDER_EEVEE"):
        eevee = scene.eevee
        for attr in ("taa_render_samples", "taa_samples"):
            if hasattr(eevee, attr):
                setattr(eevee, attr, samples)
    elif engine == "CYCLES":
        scene.cycles.samples = samples
        if samples <= 32:
            # draft and normal: the fast denoiser looks the same at these sizes and saves
            # 1 s of 2.7 s (640x480) and 2.5 s of 11 s (1024x768) of the render
            for name, value in (("denoising_quality", "FAST"), ("denoising_prefilter", "FAST")):
                if hasattr(scene.cycles, name):
                    setattr(scene.cycles, name, value)
    return engine


def render_animation(scene, args, animation) -> int:
    """Render the frames of the construction to an MP4 (or PNG frames in a directory)."""
    target = args.animate if os.path.isabs(args.animate) else os.path.join(REPO, args.animate)
    engine = set_engine(scene, args.engine, args.samples)
    first, last, step = animation["frame_start"], animation["frame_end"], 1
    if args.frames:
        span, _, every = args.frames.partition(":")
        a, _, b = span.partition("-")
        first, last = max(first, int(a)), min(last, int(b or a))
        step = max(1, int(every or 1))
    scene.frame_start, scene.frame_end, scene.frame_step = first, last, step
    # the scene is the same from frame to frame but the house: keep what Cycles can
    scene.render.use_persistent_data = True
    video = target.lower().endswith((".mp4", ".mkv", ".mov"))
    settings = scene.render.image_settings
    if video:
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        if hasattr(settings, "media_type"):  # Blender 5: images and videos are separate
            settings.media_type = "VIDEO"
        settings.file_format = "FFMPEG"
        ffmpeg = scene.render.ffmpeg
        ffmpeg.format = "MPEG4"
        ffmpeg.codec = "H264"
        ffmpeg.constant_rate_factor = "MEDIUM"
        ffmpeg.ffmpeg_preset = "GOOD"
        ffmpeg.gopsize = int(animation["fps"])
        ffmpeg.audio_codec = "NONE"
        scene.render.filepath = target
    else:
        os.makedirs(target, exist_ok=True)
        if hasattr(settings, "media_type"):
            settings.media_type = "IMAGE"
        settings.file_format = "PNG"
        scene.render.filepath = os.path.join(target, "frame_####")
    count = len(range(first, last + 1, step))
    print(f"[build_house] rendering {count} frame(s) {first}-{last} with {engine} -> {target}")
    rendering = time.time()
    bpy.ops.render.render(animation=True)
    seconds = time.time() - rendering
    print(f"[build_house] animation rendered in {seconds:.1f}s "
          f"({seconds / max(1, count):.2f} s/frame)")
    scene.frame_set(animation["frame_end"])
    if video:
        if not os.path.exists(target):
            print(f"[build_house] ERROR: render produced no video at {target}")
            return 4
        print(f"[build_house] wrote {target} ({os.path.getsize(target)} bytes)")
    return 0


def main() -> int:
    args = parse_args()
    started = time.time()

    model_path = args.model
    if not os.path.isabs(model_path):
        model_path = os.path.join(REPO, model_path)
    if not os.path.exists(model_path):
        print(f"[build_house] ERROR: no such model file: {model_path}")
        return 2

    # Start from a genuinely empty scene so object counts are meaningful.
    bpy.ops.wm.read_factory_settings(use_empty=True)

    try:
        house = House.load(model_path)
        if args.resize:
            house.resize(args.resize[0], args.resize[1])
        house.validate()
    except ValidationError as exc:
        print(f"[build_house] INVALID MODEL: {exc}")
        return 3

    print(f"[build_house] {house.summary()}")

    scene = bpy.context.scene
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False

    created = generator.generate_house(
        house, scene=scene, environment=not args.no_environment
    )
    print(f"[build_house] generated in {time.time() - started:.1f}s")
    for kind, objects in created.items():
        print(f"[build_house]   {kind:12s} {len(objects):4d} object(s)")
    print(f"[build_house]   {'TOTAL':12s} {len(bpy.data.objects):4d} object(s)")

    if args.interior:
        # a cutaway: no roof, no upper floors, from higher up (README: see the furniture)
        from blender.interior import furniture as furniture_mod

        hidden = furniture_mod.cutaway(house, scene)
        print(f"[build_house] cutaway: {len(hidden)} object(s) hidden from the render")
    rig = generator.setup_camera_and_light(
        house, scene=scene,
        angle_deg=args.camera_angle if not args.interior or args.camera_angle != CAMERA_DEFAULT
        else INTERIOR_ANGLE,
        zoom=args.zoom if not args.interior or args.zoom != 1.0 else INTERIOR_ZOOM,
    )
    print(
        f"[build_house] camera at "
        f"({rig['camera'].location.x:.2f}, {rig['camera'].location.y:.2f}, "
        f"{rig['camera'].location.z:.2f})"
    )

    animation = None
    if args.animate:
        from blender.animation import animate as animate_mod, timeline

        animation = animate_mod.animate_house(
            house, scene, timeline.Timing(fps=args.fps, speed=args.speed,
                                          growth=not args.no_growth,
                                          evening=not args.no_evening,
                                          orbit=args.orbit)
        )
        print(
            f"[build_house] animation: frames {animation['frame_start']}-"
            f"{animation['frame_end']} at {animation['fps']} fps, "
            f"{len(animation['events'])} events, camera orbit "
            f"{animation['orbit_degrees']:.0f} deg at {time.time() - started:.1f}s"
        )

    if args.out:
        out = args.out if os.path.isabs(args.out) else os.path.join(REPO, args.out)
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=out)
        print(f"[build_house] saved {out}")

    if args.gltf:
        glb = args.gltf if os.path.isabs(args.gltf) else os.path.join(REPO, args.gltf)
        os.makedirs(os.path.dirname(glb) or ".", exist_ok=True)
        try:
            # The camera and the light stay out: a web viewer brings its own. The scene is
            # lightened for the viewer first (see generator.prepared_for_gltf).
            with generator.prepared_for_gltf(house, scene):
                bpy.ops.export_scene.gltf(
                    filepath=glb,
                    export_format="GLB",
                    export_cameras=False,
                    export_lights=False,
                    export_apply=True,
                    use_visible=True,
                )
            print(f"[build_house] exported {glb} ({os.path.getsize(glb)} bytes) "
                  f"at {time.time() - started:.1f}s")
        except Exception as exc:  # noqa: BLE001 - a missing glTF must not stop the render
            print(f"[build_house] WARNING: glTF export failed: {exc}")

    if args.render:
        png = args.render if os.path.isabs(args.render) else os.path.join(REPO, args.render)
        os.makedirs(os.path.dirname(png) or ".", exist_ok=True)
        engine = set_engine(scene, args.engine, args.samples)
        scene.render.filepath = png
        scene.render.image_settings.file_format = "PNG"
        print(f"[build_house] rendering with {engine} -> {png}")
        rendering = time.time()
        bpy.ops.render.render(write_still=True)
        print(f"[build_house] rendered in {time.time() - rendering:.1f}s")
        if os.path.exists(png):
            print(f"[build_house] wrote {png} ({os.path.getsize(png)} bytes)")
        else:
            print(f"[build_house] ERROR: render produced no file at {png}")
            return 4

    if animation is not None:
        code = render_animation(scene, args, animation)
        if code:
            return code

    print(f"[build_house] done in {time.time() - started:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
