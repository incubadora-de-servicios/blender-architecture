"""The Blender add-on as a user installs it: build the extension zip from blender/, install it
in a headless Blender and use its operators (dev/addon.py). Skipped without Blender.

The same steps as `docker compose run --rm addon` (dev/addon.sh), in a temporary directory.
"""

import os
import shutil
import subprocess
import zipfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
BLENDER = os.environ.get("BLENDER_BIN") or shutil.which("blender")

pytestmark = pytest.mark.skipif(not BLENDER or not os.path.exists(BLENDER), reason="no Blender binary")


def blender(*args, **kwargs):
    return subprocess.run([BLENDER, "--background", "--factory-startup", *args],
                          capture_output=True, text=True, timeout=600, **kwargs)


def test_addon_builds_installs_and_generates(tmp_path):
    env = dict(os.environ, HOME=str(tmp_path / "home"))  # a fresh Blender user directory
    built = blender("--command", "extension", "build", "--source-dir", os.path.join(REPO, "blender"),
                    "--output-dir", str(tmp_path), env=env)
    assert built.returncode == 0, built.stdout[-2000:] + built.stderr[-2000:]
    (zip_path,) = tmp_path.glob("ai_glade_house-*.zip")
    names = zipfile.ZipFile(zip_path).namelist()
    assert "blender_manifest.toml" in names and "addon/operators.py" in names and "model/house.py" in names
    assert not any("__pycache__" in n for n in names)

    out = tmp_path / "run"
    run = blender("--python", os.path.join(REPO, "dev", "addon.py"), "--", str(zip_path), str(out),
                  env=dict(env, REPO_DIR=REPO))
    steps = [line for line in run.stdout.splitlines() if line.startswith("[addon]")]
    assert run.returncode == 0 and steps[-1] == "[addon] OK", "\n".join(steps) + run.stdout[-3000:]
    for name in ("addon_house.json", "addon_house.png", "addon_house.blend"):
        assert (out / name).stat().st_size > 0, name
