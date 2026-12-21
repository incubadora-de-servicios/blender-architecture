"""Tests of the web (web/gateway.py): the page, ./out, the status and the noVNC proxy.

    python3 -m pytest web/tests -q
"""

import gzip
import hashlib
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)

spec = importlib.util.spec_from_file_location("ba_web_gateway", os.path.join(WEB, "gateway.py"))
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)


@pytest.fixture
def out(tmp_path, monkeypatch):
    root = tmp_path / "out"
    root.mkdir()
    monkeypatch.setattr(gateway.Handler, "out_dir", os.path.realpath(str(root)))
    return root


@pytest.fixture(scope="module")
def web():
    server = ThreadingHTTPServer(("127.0.0.1", 0), gateway.Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


def get(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def test_the_page_is_blender_and_loads_nothing_from_the_network(web):
    status, headers, body = get(web + "/")
    assert status == 200 and headers["Content-Type"].startswith("text/html")
    assert not re.search(rb"<script[^>]*\bsrc=", body)  # no script file from anywhere
    assert not re.search(rb"(src|href)=\"(https?:)?//", body)
    assert b"novnc/vnc.html?autoconnect=1" in body and b"path=novnc/websockify" in body
    assert b"api/files" in body and b"api/status" in body
    assert b"chat" not in body.lower()


def test_the_old_editor_page_goes_to_the_page(web):
    request = urllib.request.Request(web + "/editor", method="GET")
    opener = urllib.request.build_opener(type("NoRedirect", (urllib.request.HTTPRedirectHandler,), {
        "redirect_request": lambda *a, **k: None}))
    with pytest.raises(urllib.error.HTTPError) as info:
        opener.open(request, timeout=10)
    assert info.value.code == 301 and info.value.headers["Location"] == "/"


def test_the_files_of_out_newest_first(web, out):
    old = out / "mcp" / "20261213-100000" / "render-001"
    new = out / "mcp" / "20261213-100000" / "render-002"
    for folder in (old, new):
        folder.mkdir(parents=True)
        (folder / "house.png").write_bytes(b"\x89PNG")
        (folder / "house.json").write_text("{}")
        (folder / "notes.txt").write_text("not shown")
    (new / "construction.mp4").write_bytes(b"\x00" * 10)
    os.utime(old / "house.png", (1000, 1000))
    os.utime(old / "house.json", (1000, 1000))
    (out / ".hidden").mkdir()
    (out / ".hidden" / "x.png").write_bytes(b"x")
    folders = json.loads(get(web + "/api/files")[2])["folders"]
    assert [f["folder"] for f in folders] == ["mcp/20261213-100000/render-002", "mcp/20261213-100000/render-001"]
    assert [x["name"] for x in folders[0]["files"]] == ["construction.mp4", "house.json", "house.png"]
    url = folders[0]["files"][2]["url"]
    assert url == "/out/mcp/20261213-100000/render-002/house.png"
    status, headers, body = get(web + url)
    assert (status, body, headers["Content-Type"]) == (200, b"\x89PNG", "image/png")


def test_out_is_served_with_byte_ranges_for_the_video(web, out):
    """The construction MP4 plays in a <video>, which asks for byte ranges (Safari needs them)."""
    body = bytes(range(256)) * 4
    (out / "construction.mp4").write_bytes(body)
    url = web + "/out/construction.mp4"
    status, headers, data = get(url)
    assert (status, data) == (200, body) and headers["Content-Type"] == "video/mp4"
    assert headers["Accept-Ranges"] == "bytes"
    status, headers, data = get(url, {"Range": "bytes=100-199"})
    assert (status, data, headers["Content-Range"]) == (206, body[100:200], "bytes 100-199/1024")
    assert get(url, {"Range": "bytes=1000-"})[2] == body[1000:]
    assert get(url, {"Range": "bytes=-24"})[2] == body[-24:]
    assert get(url, {"Range": "bytes=5000-"})[0] == 416


@pytest.mark.parametrize("path", ["/out/../gateway.py", "/out/%2e%2e/gateway.py", "/out/nope.png",
                                  "/vendor/model-viewer/model-viewer.min.js", "/api/events", "/files/x"])
def test_nothing_else_is_served(web, out, path):
    assert get(web + path)[0] == 404


def test_the_status_of_the_editor_and_the_mcp_server(web, monkeypatch):
    from blender import live

    monkeypatch.delenv("EDITOR_ADDR", raising=False)
    monkeypatch.delenv("MCP_ADDR", raising=False)
    monkeypatch.delenv("MCP_URL", raising=False)
    data = json.loads(get(web + "/api/status")[2])
    assert data["editor"] == {"ok": False, "error": "EDITOR_ADDR is not set"}
    assert data["mcp"] == {"ok": None, "url": "http://localhost:8765/mcp"}

    listener = live.Listener(lambda d: {"ok": True, "blender": "5.1.2", "summary": "a house"},
                             "127.0.0.1", 0, timeout=5).start()
    stop = threading.Event()

    def pump():
        while not stop.is_set():
            listener.pump()
            time.sleep(0.01)

    threading.Thread(target=pump, daemon=True).start()
    mcp = socket.socket()
    mcp.bind(("127.0.0.1", 0))
    mcp.listen()
    try:
        monkeypatch.setenv("EDITOR_ADDR", "127.0.0.1:%d" % listener.address[1])
        monkeypatch.setenv("MCP_ADDR", "127.0.0.1:%d" % mcp.getsockname()[1])
        monkeypatch.setenv("MCP_URL", "http://127.0.0.1:9999/mcp")
        data = json.loads(get(web + "/api/status")[2])
        assert data["editor"]["summary"] == "a house"
        assert data["mcp"] == {"ok": True, "url": "http://127.0.0.1:9999/mcp"}
    finally:
        stop.set()
        listener.stop()
        mcp.close()
    data = json.loads(get(web + "/api/status")[2])
    assert data["editor"]["ok"] is False and data["editor"]["error"]
    assert data["mcp"]["ok"] is False


# -- the proxy to noVNC (websockify of the editor) ---------------------------------------------


class FakeNoVNC:
    """websockify as the gateway sees it: files over HTTP/1.0, and a WebSocket that echoes."""

    def __init__(self):
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                fake.requests.append((self.path, dict(self.headers)))
                if self.headers.get("Upgrade", "").lower() == "websocket":
                    self.send_response(101)
                    self.send_header("Upgrade", "websocket")
                    self.send_header("Connection", "Upgrade")
                    self.end_headers()
                    self.wfile.flush()
                    while True:  # the "VNC stream": echo
                        data = self.connection.recv(1024)
                        if not data:
                            return
                        self.connection.sendall(data.upper())
                body = b"<html>noVNC " + self.path.encode() + b"</html>"
                self.send_response(200 if self.path.startswith("/vnc.html") else 404)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.address = "127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def test_novnc_files_and_websocket_go_through_the_gateway(web, monkeypatch):
    fake = FakeNoVNC()
    monkeypatch.setenv("EDITOR_NOVNC", fake.address)
    monkeypatch.setenv("NOVNC_DIR", "")  # no novnc package here: the files come from websockify
    try:
        status, headers, body = get(web + "/novnc/vnc.html?autoconnect=1")
        assert (status, body) == (200, b"<html>noVNC /vnc.html?autoconnect=1</html>")
        path, sent = fake.requests[-1]
        assert path == "/vnc.html?autoconnect=1" and sent["Connection"] == "close"
        assert get(web + "/novnc/app/nope.js")[0] == 404

        host, port = web.rsplit("/", 1)[1].split(":")
        with socket.create_connection((host, int(port)), timeout=10) as conn:
            conn.sendall(b"GET /novnc/websockify HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\n"
                         b"Connection: Upgrade\r\nSec-WebSocket-Key: abc\r\n\r\n")
            head = b""
            while b"\r\n\r\n" not in head:
                head += conn.recv(1024)
            assert head.startswith(b"HTTP/1.0 101") or head.startswith(b"HTTP/1.1 101")
            for frame in (b"vnc frame one", b"two"):
                conn.sendall(frame)
                got = b""
                while len(got) < len(frame):
                    got += conn.recv(1024)
                assert got == frame.upper()
        path, sent = fake.requests[-1]
        assert path == "/websockify" and sent["Upgrade"] == "websocket" and sent["Sec-WebSocket-Key"] == "abc"
    finally:
        fake.close()


def test_novnc_files_from_the_package_on_kept_connections(web, monkeypatch, tmp_path):
    """The files of noVNC come from NOVNC_DIR on one kept connection (a `nodo tunnel` opens
    and charges a stream per TCP connection); only the WebSocket goes to websockify."""
    (tmp_path / "app").mkdir()
    (tmp_path / "vnc.html").write_text("<html>vnc</html>")
    (tmp_path / "app" / "ui.js").write_text("export default 1;")
    (tmp_path.parent / "secret.txt").write_text("no")
    monkeypatch.setenv("NOVNC_DIR", str(tmp_path))
    monkeypatch.delenv("EDITOR_NOVNC", raising=False)  # not needed for the files
    import http.client
    host, port = web.rsplit("/", 1)[1].split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=10)
    try:
        socks = set()
        for path, want, mime in (("/novnc/vnc.html?autoconnect=1", b"<html>vnc</html>", "text/html"),
                                 ("/novnc/app/ui.js", b"export default 1;", "application/javascript"),
                                 ("/novnc/", b"<html>vnc</html>", "text/html")):
            conn.request("GET", path)
            response = conn.getresponse()
            assert (response.status, response.read()) == (200, want)
            assert response.getheader("Content-Type").startswith(mime)
            assert response.getheader("Cache-Control") == "max-age=3600" and not response.will_close
            socks.add(id(conn.sock))
        assert len(socks) == 1  # one TCP connection for all
        for bad in ("/novnc/../secret.txt", "/novnc/%2e%2e/secret.txt", "/novnc/app/nope.js"):
            conn.request("GET", bad)
            response = conn.getresponse()
            assert response.status == 404 and b"no" != response.read()
    finally:
        conn.close()
    # the WebSocket still needs the editor
    assert get(web + "/novnc/websockify", {"Upgrade": "websocket"})[0] == 503


def test_novnc_without_the_editor(web, monkeypatch):
    monkeypatch.setenv("NOVNC_DIR", "")
    monkeypatch.delenv("EDITOR_NOVNC", raising=False)
    assert get(web + "/novnc/vnc.html")[0] == 503
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv("EDITOR_NOVNC", "127.0.0.1:%d" % port)  # nobody listens there
    status, _, body = get(web + "/novnc/vnc.html")
    assert status == 502 and b"not running" in body


# -- the command box (POST /api/command -> the MCP server's POST /human) ------------------------


class FakeMCP:
    """The /human of the MCP server as the gateway sees it: it echoes what it got."""

    def __init__(self):
        self.got = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.got.append((self.path, self.headers.get("X-Human-Token"), body))
                ok = self.headers.get("X-Human-Token") == "t0k"
                data = json.dumps({"text": body.get("text", ""), "commands": [{"action": "add_tree", "count": 3}],
                                   "changes": ["3 trees"], "history": {"undo": 1, "redo": 0}}
                                  if ok else {"error": "token"}).encode()
                self.send_response(200 if ok else 403)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.address = "127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def send(url, body, **headers):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    request = urllib.request.Request(url + "/api/command", data=data, method="POST",
                                     headers=dict({"Content-Type": "application/json"}, **headers))
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_the_command_box_goes_to_the_mcp_server(web, monkeypatch):
    fake = FakeMCP()
    monkeypatch.setenv("MCP_ADDR", fake.address)
    monkeypatch.setenv("HUMAN_TOKEN", "t0k")
    try:
        status, answer = send(web, {"text": "añade 3 árboles", "extra": 1})
        assert status == 200 and answer["changes"] == ["3 trees"] and answer["history"]["undo"] == 1
        assert fake.got[-1] == ("/human", "t0k", {"text": "añade 3 árboles"})  # only text/undo/redo
        assert send(web, {"undo": 1})[0] == 200 and fake.got[-1][2] == {"undo": 1}
        # the page of another site: its Origin is not this host
        host = web.split("://", 1)[1]
        assert send(web, {"text": "x"}, Origin="http://evil.example")[0] == 403
        assert send(web, {"text": "x"}, Origin="http://" + host)[0] == 200
        assert send(web, {"text": "x"}, **{"Content-Type": "text/plain"})[0] == 415
        assert send(web, b"not json")[0] == 400
        assert send(web, [1, 2])[0] == 400
        monkeypatch.setenv("HUMAN_TOKEN", "wrong")
        assert send(web, {"text": "x"}) == (403, {"error": "token"})  # the MCP server's answer
    finally:
        fake.close()
    status, answer = send(web, {"text": "x"})
    assert status == 502 and "does not answer" in answer["error"]
    monkeypatch.delenv("HUMAN_TOKEN")
    assert send(web, {"text": "x"})[0] == 503
    assert get(web + "/api/command")[0] == 404


def test_the_page_shows_the_problems_of_the_house(web):
    """The architectural rules (README section 21): the Revisar button, its list, the badges."""
    body = get(web + "/")[2]
    assert b'id="b-check"' in body and b'id="probs"' in body and b"showProblem" in body
    app = open(os.path.join(WEB, "builder", "app.js"), encoding="utf-8").read()
    assert "mark(report" in app and "data.problems" in app and "warnings: data.warnings" in app


def test_the_page_has_the_command_box(web):
    body = get(web + "/")[2]
    assert b'id="cmd"' in body and b"api/command" in body and b'id="undo"' in body and b'id="redo"' in body


# -- the 3D view (web/builder/) ------------------------------------------------------------------

def test_the_page_opens_on_the_3d_view_with_blender_one_click_away(web):
    body = get(web + "/")[2]
    assert b'<script type="importmap">' in body and b'"three": "./vendor/three/three.module.js"' in body
    assert b'from "./builder/app.js"' in body and b'id="design"' in body
    assert b'id="tab-design" class="on"' in body and b'id="tab-blender"' in body
    for tool in (b't-build', b't-window', b't-door', b't-tree', b's-cottage', b's-medieval', b's-modern',
                 b's-fantasy', b's-scandinavian'):
        assert b'id="' + tool + b'"' in body


def test_the_3d_view_modules_and_three_js_are_served_gzipped(web):
    status, headers, body = get(web + "/builder/app.js")
    assert status == 200 and headers["Content-Type"] == "application/javascript; charset=utf-8"
    assert b"export class Builder" in body and headers["Cache-Control"] == "no-cache"
    status, headers, packed = get(web + "/vendor/three/three.module.js", {"Accept-Encoding": "gzip"})
    assert status == 200 and headers["Content-Encoding"] == "gzip" and headers["Cache-Control"] == "max-age=86400"
    raw = gzip.decompress(packed)
    assert raw == open(os.path.join(WEB, "vendor", "three", "three.module.js"), "rb").read()
    assert len(packed) < len(raw) / 3
    for path in ("/builder/../gateway.py", "/builder/%2e%2e/gateway.py", "/vendor/../index.html",
                 "/builder/nope.js", "/builder/", "/tests/builder.test.mjs", "/builder/../tests/make_fixtures.py"):
        assert get(web + path)[0] == 404, path


def test_three_js_is_the_pinned_release():
    """web/vendor/three/: the files of three@0.187.0 (npm), unchanged: SHA256SUMS pins them."""
    folder = os.path.join(WEB, "vendor", "three")
    sums = dict(reversed(line.split()) for line in open(os.path.join(folder, "SHA256SUMS")) if line.strip())
    assert set(sums) == {"three.module.js", "three.core.js", "OrbitControls.js", "LICENSE"}
    for name, digest in sums.items():
        assert hashlib.sha256(open(os.path.join(folder, name), "rb").read()).hexdigest() == digest, name
    assert "MIT License" in open(os.path.join(folder, "LICENSE")).read()
    assert "REVISION = '187'" in open(os.path.join(folder, "three.core.js")).read()


def test_the_js_fixtures_are_the_python_model():
    """web/tests/fixtures/houses.json (the walls the JavaScript must derive) is up to date."""
    spec = importlib.util.spec_from_file_location("ba_make_fixtures", os.path.join(HERE, "make_fixtures.py"))
    make = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make)
    with open(make.FIXTURE) as handle:
        assert json.load(handle) == json.loads(json.dumps(make.build())), "run python3 web/tests/make_fixtures.py"
    with open(make.FURNITURE) as handle:
        assert json.load(handle) == json.loads(json.dumps(make.build_furniture())), \
            "run python3 web/tests/make_fixtures.py"
    with open(make.STAIRS) as handle:
        assert json.load(handle) == json.loads(json.dumps(make.build_stairs())), \
            "run python3 web/tests/make_fixtures.py"
    with open(make.SITE) as handle:
        assert json.load(handle) == json.loads(json.dumps(make.build_site())), \
            "run python3 web/tests/make_fixtures.py"
    with open(make.TERRACES) as handle:
        assert json.load(handle) == json.loads(json.dumps(make.build_terraces())), \
            "run python3 web/tests/make_fixtures.py"


@pytest.mark.skipif(not shutil.which(os.environ.get("NODE", "node")), reason="no node")
def test_the_js_unit_tests():
    """web/tests/builder.test.mjs with node (the model, the snapping, the commands, the mesh)."""
    out = subprocess.run([shutil.which(os.environ.get("NODE", "node")), "--test", os.path.join(HERE, "builder.test.mjs"),
                          os.path.join(HERE, "furniture.test.mjs"), os.path.join(HERE, "stairs.test.mjs"),
                          os.path.join(HERE, "terrace.test.mjs")],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout[-3000:] + out.stderr[-2000:]


def test_the_3d_view_goes_to_the_mcp_server(web, monkeypatch):
    fake = FakeMCP()
    monkeypatch.setenv("MCP_ADDR", fake.address)
    monkeypatch.setenv("HUMAN_TOKEN", "t0k")
    try:
        assert get(web + "/api/house")[0] == 200
        assert fake.got[-1] == ("/human", "t0k", {"builder": {}})
        get(web + "/api/house?since=abc123")
        assert fake.got[-1][2] == {"builder": {"since": "abc123"}}
        batch = [{"action": "create_room", "x": 10, "y": 0, "width": 4, "depth": 3}]
        request = urllib.request.Request(web + "/api/build", method="POST", headers={"Content-Type": "application/json"},
                                         data=json.dumps({"commands": batch, "text": "no", "undo": 0}).encode())
        with urllib.request.urlopen(request, timeout=10) as response:
            assert response.status == 200
        assert fake.got[-1][2] == {"builder": {"commands": batch, "undo": 0}}  # only the builder's keys
        request = urllib.request.Request(web + "/api/build", method="POST", data=b"{}",
                                         headers={"Content-Type": "application/json", "Origin": "http://evil.example"})
        with pytest.raises(urllib.error.HTTPError) as info:
            urllib.request.urlopen(request, timeout=10)
        assert info.value.code == 403
    finally:
        fake.close()
