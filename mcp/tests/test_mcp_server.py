"""Tests of the MCP server (mcp/server.py): the JSON-RPC of MCP, stdio and Streamable HTTP.

    python3 -m pytest mcp/tests -q

A fake renderer writes the files, except in the last test, which renders with Blender when
there is one (the `blender` container of docker-compose.yml).
"""

import base64
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SERVER = os.path.join(REPO, "mcp", "server.py")
spec = importlib.util.spec_from_file_location("ba_mcp_server", SERVER)
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

from blender.model import House  # noqa: E402  (server.py put the repository on sys.path)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
BLENDER = os.environ.get("BLENDER_BIN") or shutil.which("blender")


class FakeRenderer:
    def __init__(self, work):
        self.work, self.count, self.lock, self.calls = work, 0, threading.Lock(), []

    def render(self, house_json, quality="normal", progress=None, cancelled=None):
        self.calls.append((json.loads(house_json), quality))
        self.count += 1
        run = os.path.join(self.work, "render-%03d" % self.count)
        os.makedirs(run)
        paths = {k: os.path.join(run, "house." + k) for k in ("json", "blend", "png", "glb")}
        open(paths["json"], "w").write(house_json)
        for key, data in (("blend", b"BLENDER"), ("png", PNG), ("glb", b"glTF")):
            open(paths[key], "wb").write(data)
        return dict(paths, seconds=1.25, log=[])


@pytest.fixture
def session(tmp_path):
    return server.HouseSession(FakeRenderer(str(tmp_path)), os.path.join(REPO, "examples"))


def rpc(session, method, params=None, id_=1):
    return server.handle(session, {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})


def call(session, name, **arguments):
    reply = rpc(session, "tools/call", {"name": name, "arguments": arguments})
    return reply["result"]


def test_initialize_and_list_tools(session):
    init = rpc(session, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                       "clientInfo": {"name": "t", "version": "0"}})["result"]
    assert init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"]
    assert rpc(session, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] \
        == server.PROTOCOLS[0]
    assert server.handle(session, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    names = [t["name"] for t in rpc(session, "tools/list")["result"]["tools"]]
    assert names == ["get_house", "create_house", "modify_house", "set_house_json", "undo",
                     "render_house", "export_house"]
    assert rpc(session, "ping")["result"] == {}
    assert rpc(session, "nope")["error"]["code"] == -32601
    assert rpc(session, "tools/call", {"name": "nope"})["error"]["code"] == -32602


def test_create_modify_undo_use_the_chat_rules(session):
    made = call(session, "create_house", area=120, floors=2, bedrooms=3)
    assert not made["isError"]
    data = made["structuredContent"]
    assert data["changes"] == ["new house", "2 floor(s)", "120 m2 (8.7 x 6.9 m)", "3 bedrooms"]
    house = House.from_dict(data["house"])
    assert len(house.floors) == 2 and house.area == pytest.approx(120, rel=0.01)
    assert json.loads(made["content"][0]["text"]) == data

    bad = call(session, "modify_house", floors=7)
    assert bad["isError"] and "1 to 4 floors" in bad["content"][0]["text"]
    assert call(session, "get_house")["structuredContent"]["house"] == data["house"]

    changed = call(session, "modify_house", roof_pitch=40, style="medieval", add_windows=1)
    assert changed["structuredContent"]["changes"][:2] == ["pitch 40", "style medieval"]
    back = call(session, "undo")["structuredContent"]
    assert back["house"] == data["house"]


def test_arguments_are_checked(session):
    for arguments, text in (({"floors": "two"}, "type integer"), ({"style": "gothic"}, "one of"),
                            ({"colour": "red"}, "unknown argument"), ({"width": True}, "type number")):
        result = call(session, "modify_house", **arguments)
        assert result["isError"] and text in result["content"][0]["text"], arguments
    assert not call(session, "modify_house", floors=2.0)["isError"]  # a whole number is an integer


def test_set_house_json_and_example(session):
    cottage = json.load(open(os.path.join(REPO, "examples", "cottage.json")))
    loaded = call(session, "set_house_json", house=cottage)["structuredContent"]
    assert House.from_dict(loaded["house"]).to_dict() == House.from_dict(cottage).to_dict()
    overlap = {"floors": [{"level": 0, "rooms": [{"name": "a", "x": 0, "y": 0, "width": 4, "depth": 4},
                                                {"name": "b", "x": 1, "y": 1, "width": 4, "depth": 4}]}]}
    bad = call(session, "set_house_json", house=overlap)
    assert bad["isError"] and "overlap" in bad["content"][0]["text"]
    assert call(session, "get_house")["structuredContent"]["house"] == loaded["house"]
    example = call(session, "create_house", example="medieval_house")["structuredContent"]
    assert example["changes"] == ["example medieval_house"]


def test_render_and_export(session, tmp_path):
    call(session, "create_house", width=12, depth=9)
    result = call(session, "render_house", quality="draft")
    data = result["structuredContent"]
    assert data["quality"] == "draft" and set(data["files"]) == {"png", "json", "blend", "glb"}
    assert all(os.path.isfile(p) and p.startswith(str(tmp_path)) for p in data["files"].values())
    image = result["content"][1]
    assert image["type"] == "image" and base64.b64decode(image["data"]) == PNG
    assert session.renderer.calls[-1][0]["house"]["width"] == 12 and session.renderer.calls[-1][1] == "draft"

    only_json = call(session, "export_house", formats=["json"])["structuredContent"]
    assert json.load(open(only_json["files"]["json"]))["house"]["width"] == 12
    assert len(session.renderer.calls) == 1  # no Blender for the JSON
    glb = call(session, "export_house", formats=["glb"])["structuredContent"]
    assert list(glb["files"]) == ["glb"] and len(session.renderer.calls) == 2


def test_stdio(tmp_path):
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "modify_house", "arguments": {"floors": 2}}},
    ]
    env = dict(os.environ, WORK_DIR=str(tmp_path), REPO_DIR=REPO)
    out = subprocess.run([sys.executable, SERVER], input="".join(json.dumps(m) + "\n" for m in messages)
                         + "not json\n", capture_output=True, text=True, env=env, timeout=60)
    replies = [json.loads(line) for line in out.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2, None], out.stderr
    assert replies[0]["result"]["protocolVersion"] == "2025-03-26"
    assert replies[1]["result"]["structuredContent"]["changes"] == ["2 floor(s)"]
    assert replies[2]["error"]["code"] == -32700


@pytest.fixture
def http(tmp_path):
    renderer = FakeRenderer(str(tmp_path))
    server.Handler.make_house = staticmethod(lambda: server.HouseSession(renderer, os.path.join(REPO, "examples")))
    server.Handler.sessions = {}
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/mcp" % httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def post(url, body, method="POST", **headers):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method, headers=dict({
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}, **headers))
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read()
            return response.status, dict(response.headers), json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        raw = error.read()
        return error.code, dict(error.headers), json.loads(raw) if raw else None


def test_streamable_http_sessions(http):
    status, headers, body = post(http, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                        "params": {"protocolVersion": "2025-06-18"}})
    sid = headers["Mcp-Session-Id"]
    assert status == 200 and body["result"]["serverInfo"]["name"] == "blender-architecture"
    assert post(http, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                **{"Mcp-Session-Id": sid})[0] == 202
    status, _, body = post(http, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "modify_house", "arguments": {"width": 14}}}, **{"Mcp-Session-Id": sid})
    assert status == 200 and body["result"]["structuredContent"]["house"]["house"]["width"] == 14

    # A second session has its own house.
    other = post(http, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})[1]["Mcp-Session-Id"]
    width = post(http, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                        "params": {"name": "get_house"}}, **{"Mcp-Session-Id": other})[2]
    assert width["result"]["structuredContent"]["house"]["house"]["width"] == 10

    assert post(http, {"jsonrpc": "2.0", "id": 4, "method": "ping"})[0] == 400  # no session
    assert post(http, {"jsonrpc": "2.0", "id": 4, "method": "ping"}, **{"Mcp-Session-Id": "x"})[0] == 404
    assert post(http, {"jsonrpc": "2.0", "id": 4, "method": "ping"},
                **{"Mcp-Session-Id": sid, "Origin": "http://evil.example"})[0] == 403
    assert post(http, None, method="GET", **{"Mcp-Session-Id": sid})[0] == 405
    assert post(http, None, method="DELETE", **{"Mcp-Session-Id": sid})[0] == 204
    assert post(http, {"jsonrpc": "2.0", "id": 5, "method": "ping"}, **{"Mcp-Session-Id": sid})[0] == 404
    assert post(http.replace("/mcp", "/other"), {"jsonrpc": "2.0", "id": 6, "method": "ping"})[0] == 404


@pytest.mark.skipif(not BLENDER or not os.path.exists(BLENDER), reason="no Blender binary")
def test_render_draft_with_blender(tmp_path):
    session = server.HouseSession(server.Renderer(work=str(tmp_path), blender=BLENDER,
                                                  script=os.path.join(REPO, "build_house.py")),
                                  os.path.join(REPO, "examples"))
    call(session, "create_house", floors=2, trees=3)
    result = call(session, "render_house", quality="draft")
    assert not result["isError"], result["content"][0]["text"]
    files = result["structuredContent"]["files"]
    assert set(files) == {"png", "json", "blend", "glb"}
    assert open(files["png"], "rb").read(8) == PNG[:8] and open(files["glb"], "rb").read(4) == b"glTF"
