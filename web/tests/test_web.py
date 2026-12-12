"""Tests of the web viewer (web/gateway.py) with no chat service: the HTTP side only.

    python3 -m pytest web/tests -q      (needs grpcio-tools: the gateway reads chat.proto)
"""

import hashlib
import importlib.util
import os
import re
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)

pytest.importorskip("grpc_tools")
spec = importlib.util.spec_from_file_location("ba_web_gateway", os.path.join(WEB, "gateway.py"))
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)
pb = gateway.pb

VIEWER = "/vendor/model-viewer/model-viewer.min.js"
VIEWER_SHA256 = "774edda21e1be2a0934e460ca5943af1fe3f88da130a9f98bd6a9d611576cacf"


@pytest.fixture(scope="module")
def web():
    server = ThreadingHTTPServer(("127.0.0.1", 0), gateway.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status, response.headers.get("Content-Type"), response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Content-Type"), error.read()


def test_page_loads_no_script_from_the_network(web):
    status, _, body = get(web + "/")
    assert status == 200
    sources = re.findall(rb"<script[^>]*\bsrc=\"([^\"]+)\"", body)
    assert sources == [VIEWER.encode()]
    assert not re.search(rb"(src|href)=\"(https?:)?//", body)


def test_viewer_is_served_from_the_vendor_copy(web):
    status, mime, body = get(web + VIEWER)
    assert status == 200 and mime.startswith("text/javascript")
    assert hashlib.sha256(body).hexdigest() == VIEWER_SHA256
    assert os.path.isfile(os.path.join(WEB, "vendor", "model-viewer", "LICENSE"))


@pytest.mark.parametrize("path", ["/vendor/", "/vendor/nope.js", "/vendor/../gateway.py",
                                  "/vendor/%2e%2e/gateway.py", "/vendor/model-viewer/../../index.html"])
def test_vendor_stays_in_its_directory(web, path):
    assert get(web + path)[0] == 404


def test_cards_of_round_12_are_kept_and_ignored():
    """chat.md 5.9: a client that does not know contract/service parts ignores them."""
    sha3 = pb.Hash(type=gateway.SHA3_256_TYPE, value=b"\x07" * 32)
    message = pb.Message(message_id="m1", sequence=2, from_service=True, content=[
        pb.ContentPart(text=pb.TextContent(text="here")),
        pb.ContentPart(contract=pb.ContractCard(artifact_id="c1", title="Pay", reduced_tx=b"\x01\x02")),
        pb.ContentPart(service=pb.ServiceCard(artifact_id="s1", title="Run", service=sha3)),
        pb.ContentPart(file=pb.FileReference(hashes=[sha3], filename="house.glb", size_bytes=3)),
    ])
    data = gateway.to_json(message)
    kinds = [next(iter(part)) for part in data["content"]]
    assert kinds == ["text", "contract", "service", "file"]
    assert data["content"][3]["file"]["url"] == "/files/%s/house.glb" % ("07" * 32)
    assert "url" not in data["content"][2]["service"]
