"""Render a house with headless Blender: build_house.py of this repository, unchanged.

    blender --background --factory-startup -t <threads> --python build_house.py -- \
        house.json --out house.blend --gltf house.glb --render house.png --engine CYCLES ...

The microVM has no GPU and no display, so the engine is Cycles on the CPU (EEVEE and
Workbench need an OpenGL context). The progress comes from the "Sample n/m" statistics
that service/render_progress.py prints from a `render_stats` handler.

`animate()` renders the construction animation (README section 16) with `--animate
house.mp4`: an H.264 video, small and short, with the progress from the "Frame n/N" lines:
the house is built, the garden grows, then the sun sets and the windows light up.
"""

import os
import re
import subprocess
import threading
import time

SAMPLE = re.compile(r"Sample (\d+)/(\d+)")
FRAME = re.compile(r"^\[progress\] Frame (\d+)/(\d+)")

#: name -> (width, height, samples)
QUALITY = {
    "draft": (640, 480, 8),
    "normal": (1024, 768, 24),
    "high": (1600, 1200, 64),
}

#: the construction video: name -> (width, height, samples, fps)
ANIMATION = {
    "draft": (480, 360, 4, 24),
    "normal": (640, 480, 8, 24),
    "high": (960, 720, 16, 24),
}


class RenderError(Exception):
    pass


class Renderer:
    def __init__(self, blender=None, script=None, work=None, threads=None, timeout=None, engine=None):
        env = os.environ.get
        self.blender = blender or env("BLENDER_BIN", "blender")
        self.script = script or env("BUILD_HOUSE", os.path.join(env("REPO_DIR", "/opt/blender-architecture"), "build_house.py"))
        # Prints the render statistics ("Sample n/m"): Blender 5.x prints none in --background mode.
        self.progress_script = env("RENDER_PROGRESS", os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "render_progress.py"))
        self.work = work or env("WORK_DIR", "/work")
        self.threads = int(threads or env("RENDER_THREADS", "0"))  # 0: Blender uses every CPU
        self.timeout = float(timeout or env("RENDER_TIMEOUT_S", "1200"))
        self.engine = engine or env("RENDER_ENGINE", "CYCLES")
        self.count = 0
        self.lock = threading.Lock()

    def _start(self, house_json, kinds):
        with self.lock:
            self.count += 1
            run = os.path.join(self.work, "render-%03d" % self.count)
        os.makedirs(run, exist_ok=True)
        paths = {k: os.path.join(run, "house." + k) for k in kinds}
        with open(paths["json"], "w", encoding="utf-8") as handle:
            handle.write(house_json)
        command = [self.blender, "--background", "--factory-startup"]
        if self.threads > 0:
            command += ["-t", str(self.threads)]
        if os.path.exists(self.progress_script):
            command += ["--python", self.progress_script]
        command += ["--python", self.script, "--", paths["json"]]
        return run, paths, command

    def _run(self, command, run, read, cancelled):
        """Run Blender; `read(line)` sees every line. Returns (exit code, seconds, log)."""
        started = time.monotonic()
        log = []
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, text=True, errors="replace", cwd=run)
        stopper = threading.Event()

        def watch():  # the read loop blocks, so the time limit and the cancel are here
            while not stopper.wait(1.0):
                late = time.monotonic() - started > self.timeout
                if late or (cancelled and cancelled()):
                    log.append("[render] stopped: %s" % ("time limit" if late else "cancelled"))
                    process.kill()
                    return

        threading.Thread(target=watch, daemon=True).start()
        try:
            for line in process.stdout:
                line = line.rstrip()
                if line.startswith("[build_house]") or (("Error" in line or "error" in line)
                                                         and not line.startswith("[progress]")):
                    log.append(line)
                read(line)
            code = process.wait()
        finally:
            stopper.set()
        seconds = time.monotonic() - started
        if cancelled and cancelled():
            raise RenderError("cancelled")
        return code, seconds, log

    @staticmethod
    def _failed(code, log):
        tail = [l for l in log if not l.startswith("[build_house]   ")][-6:]
        return RenderError("Blender ended with code %s. %s" % (code, " | ".join(tail)[-700:]))

    def render(self, house_json, quality="normal", progress=None, cancelled=None, interior=False):
        """Write the model, run Blender, return dict(png, blend, json, glb, seconds, log).

        `glb` (the scene as binary glTF) is None when the export failed: it is an extra.
        `interior`: a cutaway (no roof, no upper floors) from higher up, to see the furniture.

        `progress(fraction, text)` gets the samples; `cancelled()` True kills Blender."""
        width, height, samples = QUALITY.get(quality, QUALITY["normal"])
        run, paths, command = self._start(house_json, ("json", "blend", "png", "glb"))
        command += ["--out", paths["blend"], "--gltf", paths["glb"], "--render", paths["png"],
                    "--engine", self.engine, "--samples", str(samples),
                    "--width", str(width), "--height", str(height)]
        if interior:
            command.append("--interior")
        last = [-1.0]

        def read(line):
            match = SAMPLE.search(line)
            if match and progress:
                done, total = int(match.group(1)), max(1, int(match.group(2)))
                fraction = 0.1 + 0.85 * done / total
                if fraction - last[0] >= 0.05 or done == total:
                    last[0] = fraction
                    progress(fraction, "Sample %d/%d" % (done, total))

        code, seconds, log = self._run(command, run, read, cancelled)
        if code != 0 or not os.path.exists(paths["png"]):
            raise self._failed(code, log)
        glb = paths["glb"] if os.path.exists(paths["glb"]) else None
        return dict(png=paths["png"], blend=paths["blend"], json=paths["json"], glb=glb,
                    seconds=seconds, log=log, width=width, height=height, samples=samples)

    def animate(self, house_json, quality="draft", progress=None, cancelled=None, speed=1.0,
                evening=True):
        """Render the construction of the house as an MP4 (H.264): dict(mp4, json, seconds,
        frames, fps, width, height, samples, log). `progress` gets the frames."""
        width, height, samples, fps = ANIMATION.get(quality, ANIMATION["draft"])
        run, paths, command = self._start(house_json, ("json", "mp4"))
        command += ["--animate", paths["mp4"], "--fps", str(fps), "--speed", "%g" % float(speed),
                    "--engine", self.engine, "--samples", str(samples),
                    "--width", str(width), "--height", str(height)]
        if not evening:
            command.append("--no-evening")
        frames = [0]

        def read(line):
            match = FRAME.search(line)
            if match:
                done, total = int(match.group(1)), max(1, int(match.group(2)))
                frames[0] = total
                if progress and (done == total or done % max(1, total // 20) == 0):
                    progress(0.1 + 0.85 * done / total, "Frame %d/%d" % (done, total))

        code, seconds, log = self._run(command, run, read, cancelled)
        if code != 0 or not os.path.exists(paths["mp4"]):
            raise self._failed(code, log)
        return dict(mp4=paths["mp4"], json=paths["json"], seconds=seconds, log=log,
                    frames=frames[0], fps=fps, width=width, height=height, samples=samples)

    def version(self):
        try:
            out = subprocess.run([self.blender, "--version"], capture_output=True, text=True, timeout=60)
            return (out.stdout.splitlines() or ["?"])[0].strip()
        except (OSError, subprocess.SubprocessError) as error:
            return "unavailable (%s)" % type(error).__name__
