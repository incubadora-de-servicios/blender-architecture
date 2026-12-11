"""A real render with headless Blender: the Renderer of the service, a draft, with the glTF.

Skipped when there is no Blender binary (the other tests use a fake renderer). It runs in
the ``blender`` container of docker-compose.yml: ``docker compose run --rm blender pytest``.
"""

import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "service"))
sys.path.insert(0, REPO)

from app.render import Renderer  # noqa: E402
from blender.model import House  # noqa: E402

BLENDER = os.environ.get("BLENDER_BIN") or shutil.which("blender")


@pytest.mark.skipif(not BLENDER or not os.path.exists(BLENDER), reason="no Blender binary")
def test_draft_render_writes_png_blend_json_and_glb(tmp_path):
    renderer = Renderer(blender=BLENDER, script=os.path.join(REPO, "build_house.py"),
                        work=str(tmp_path), timeout=600)
    steps = []
    result = renderer.render(House.simple(width=9.0, depth=7.0, floors=1).to_json(), "draft",
                             progress=lambda f, text: steps.append((f, text)))
    for key in ("png", "blend", "json", "glb"):
        assert result[key] and os.path.getsize(result[key]) > 0, key
    with open(result["png"], "rb") as handle:
        assert handle.read(8) == b"\x89PNG\r\n\x1a\n"
    with open(result["glb"], "rb") as handle:
        assert handle.read(4) == b"glTF"
    assert any("rendering with CYCLES" in line for line in result["log"]), result["log"]
    assert steps and steps[-1][1].startswith("Sample 8/8"), steps
