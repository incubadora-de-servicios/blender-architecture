"""Run the geometry suite (``test_geometry.py``) inside Blender when Blender is installed.

``test_geometry.py`` needs ``bpy``, so plain pytest skips it (see conftest.py). In the
``blender`` container of docker-compose.yml there is a ``blender`` binary, and this test
runs the suite there through ``run_in_blender.py``. Without Blender it is skipped.
"""

import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
BLENDER = os.environ.get("BLENDER_BIN") or shutil.which("blender")


@pytest.mark.skipif(not BLENDER or not os.path.exists(BLENDER), reason="no Blender binary")
def test_geometry_suite_in_blender():
    out = subprocess.run(
        [BLENDER, "--background", "--factory-startup", "--python",
         os.path.join(HERE, "run_in_blender.py")],
        capture_output=True, text=True, timeout=900)
    report = [line for line in out.stdout.splitlines() if "passed" in line or line.startswith("FAIL")]
    assert out.returncode == 0, "\n".join(report[-20:]) or out.stdout[-2000:]
    assert any(" 0 failed" in line for line in report), out.stdout[-2000:]
