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
import socket
import subprocess
import sys
import threading
import time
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
MP4 = b"\x00\x00\x00\x20ftypisom" + b"\x00" * 64
BLENDER = os.environ.get("BLENDER_BIN") or shutil.which("blender")


class FakeRenderer:
    def __init__(self, work):
        self.work, self.count, self.lock, self.calls = work, 0, threading.Lock(), []

    def render(self, house_json, quality="normal", progress=None, cancelled=None, interior=False):
        self.calls.append((json.loads(house_json), quality))
        self.interior = interior
        self.count += 1
        run = os.path.join(self.work, "render-%03d" % self.count)
        os.makedirs(run)
        paths = {k: os.path.join(run, "house." + k) for k in ("json", "blend", "png", "glb")}
        open(paths["json"], "w").write(house_json)
        for key, data in (("blend", b"BLENDER"), ("png", PNG), ("glb", b"glTF")):
            open(paths[key], "wb").write(data)
        return dict(paths, seconds=1.25, log=[])

    def animate(self, house_json, quality="draft", progress=None, cancelled=None, speed=1.0,
                evening=True):
        self.calls.append((json.loads(house_json), quality, speed, evening))
        self.count += 1
        run = os.path.join(self.work, "render-%03d" % self.count)
        os.makedirs(run)
        paths = {k: os.path.join(run, "house." + k) for k in ("json", "mp4")}
        open(paths["json"], "w").write(house_json)
        open(paths["mp4"], "wb").write(MP4)
        return dict(paths, seconds=12.5, frames=96, fps=24, log=[])


@pytest.fixture
def session(tmp_path):
    return server.HouseSession(FakeRenderer(str(tmp_path)), os.path.join(REPO, "examples"))


def rpc(session, method, params=None, id_=1):
    return server.handle(session, {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})


def call(session, tool, **arguments):
    reply = rpc(session, "tools/call", {"name": tool, "arguments": arguments})
    return reply["result"]


def test_initialize_and_list_tools(session):
    init = rpc(session, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                       "clientInfo": {"name": "t", "version": "0"}})["result"]
    assert init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"]
    assert rpc(session, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] \
        == server.PROTOCOLS[0]
    assert server.handle(session, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    names = [t["name"] for t in rpc(session, "tools/list")["result"]["tools"]]
    assert names == ["get_house", "check_house", "get_construction", "energy_study", "condensation_study", "daylight_study",
                     "acoustic_study",
                     "create_house", "delete_house", "modify_house", "set_house_json",
                     "undo", "redo", "execute_commands", "interpret", "create_room", "delete_room", "resize_room", "move_room",
                     "scale_room",
                     "create_wall", "modify_wall", "delete_wall", "add_window", "remove_window",
                     "add_door", "remove_door", "add_terrace", "remove_terrace", "create_roof", "modify_roof", "create_terrain",
                     "add_tree", "remove_tree", "move_tree", "add_vegetation", "add_path", "set_assembly", "set_insulation",
                     "set_structure", "set_vapour_barrier", "set_windows", "set_site",
                     "set_room_kind", "auto_furnish", "clear_furniture", "add_furniture", "move_furniture",
                     "remove_furniture", "add_stair", "move_stair", "remove_stair", "set_stair_type",
                     # a site of many buildings (docs/MULTI_BUILDING.md)
                     "add_building", "remove_building", "move_building", "rotate_building",
                     "set_active_building",
                     "render_house",
                     "animate_house",
                     "export_energyplus", "export_house", "list_buildings", "get_site"]
    tools = {t["name"]: t for t in rpc(session, "tools/list")["result"]["tools"]}
    for name in names[15:-6]:  # the tools of README 18 can render after the change
        assert tools[name]["inputSchema"]["properties"]["render"]["enum"] == ["draft", "normal", "high"]
        assert tools[name]["outputSchema"]["required"] == ["summary", "house", "walls"]
    assert rpc(session, "ping")["result"] == {}
    assert rpc(session, "nope")["error"]["code"] == -32601
    assert rpc(session, "tools/call", {"name": "nope"})["error"]["code"] == -32602


def test_create_modify_undo(session):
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


def test_room_wall_opening_roof_and_environment_tools(session):
    """README 18: the tools change the house with blender.model.edits, validated, undoable."""
    call(session, "create_house", example="cottage")
    made = call(session, "create_room", name="shed", width=4, depth=3)
    assert not made["isError"], made["content"][0]["text"]
    data = made["structuredContent"]
    assert data["changes"][0].startswith("room shed 4 x 3 m at (12, 0) on floor 0")
    assert House.from_dict(data["house"]).width == 16
    walls = {w["id"]: w for w in data["walls"]}
    inner = next(w for w in walls.values() if set(w["rooms"]) == {"cocina", "shed"})
    assert not inner["exterior"]

    door = call(session, "add_door", wall=inner["id"])["structuredContent"]
    assert door["changes"] == ["a door on %s" % inner["id"]]
    split = call(session, "create_wall", room="shed", y=1.5, name="store")["structuredContent"]
    assert {"shed", "store"} <= {r["name"] for r in split["house"]["floors"][0]["rooms"]}
    joined = next(w["id"] for w in split["walls"] if set(w["rooms"]) == {"shed", "store"})
    call(session, "delete_wall", wall=joined)
    call(session, "modify_wall", wall="L0_shed:east", offset=1)
    call(session, "resize_room", name="shed", depth=4)
    call(session, "move_room", name="shed", dy=0)
    call(session, "add_window", wall="L0_shed:east", position=0.5)
    call(session, "remove_window", wall="L0_shed:east")
    call(session, "remove_door")
    call(session, "create_roof", pitch=40)
    call(session, "modify_roof", overhang=0.8)
    call(session, "create_terrain", size=60, relief=1.2)
    call(session, "add_tree", count=2)
    call(session, "add_vegetation", rocks=25, grass=False)
    last = call(session, "add_path", path=False)["structuredContent"]
    h = House.from_dict(last["house"])
    assert h.floors[0].room("shed").bounds == (12, 0, 17, 4) and h.width == 17
    assert (h.roof.pitch, h.roof.overhang, h.terrain.size, h.terrain.relief) == (40, 0.8, 60, 1.2)
    assert (h.terrain.rocks, h.terrain.grass, h.terrain.path) == (25, False, False)

    # an invalid change is an error result and changes nothing
    for name, arguments, text in (
            ("create_room", {"name": "x", "x": 0, "y": 0}, "overlap"),
            ("delete_wall", {"wall": "L0_salon:south"}, "exterior wall"),
            ("create_roof", {"pitch": 80}, "10 to 60"),
            ("delete_room", {"name": "attic"}, "no room 'attic'"),
            ("add_window", {"wall": "L0_salon:south", "position": 0.35}, "overlapping"),
            ("move_room", {"name": "shed", "x": "far"}, "type number"),
            ("create_room", {"render": "ultra"}, "one of")):
        result = call(session, name, **arguments)
        assert result["isError"] and text in result["content"][0]["text"], (name, text)
    assert call(session, "get_house")["structuredContent"]["house"] == last["house"]

    # undo goes back one tool at a time; delete_house starts again
    assert call(session, "undo")["structuredContent"]["house"]["terrain"]["path"] is True
    fresh = call(session, "delete_house")["structuredContent"]
    assert fresh["changes"] == ["new house"] and House.from_dict(fresh["house"]).width == 10
    assert House.from_dict(call(session, "undo")["structuredContent"]["house"]).width == 17


def test_execute_commands_is_all_or_nothing_and_one_undo_step(session):
    """README 20: structured commands, the same as the tools, validated before the house changes."""
    call(session, "create_house", example="cottage")
    before = call(session, "get_house")["structuredContent"]["house"]
    batch = [{"action": "create_room", "name": "porch", "width": 4, "depth": 2, "side": "south"},
             {"action": "add_door", "room": "porch"},
             {"action": "resize_room", "name": "cocina", "width_delta": 1.5, "push": True}]
    bad = call(session, "execute_commands", commands=batch + [{"action": "modify_roof", "pitch": 90}])
    assert bad["isError"] and bad["content"][0]["text"] == \
        "command 4 (modify_roof): the roof pitch is 10 to 60 degrees"
    assert call(session, "get_house")["structuredContent"]["house"] == before
    bad = call(session, "execute_commands", commands=[{"action": "render_house"}])
    assert bad["isError"] and "unknown action 'render_house'" in bad["content"][0]["text"]
    done = call(session, "execute_commands", commands=batch)
    assert not done["isError"], done["content"][0]["text"]
    data = done["structuredContent"]
    assert data["commands"] == batch and len(data["changes"]) == 3
    assert data["history"] == {"undo": 2, "redo": 0, "last": "create_room (+2)", "next": None}
    house = House.from_dict(data["house"])
    assert house.floor(0).room("porch").bounds == (0, 0, 4, 2) and house.floor(0).room("cocina").width == 6.5
    back = call(session, "undo")["structuredContent"]
    assert back["house"] == before and back["history"]["redo"] == 1
    again = call(session, "redo")["structuredContent"]
    assert again["house"] == data["house"]
    assert call(session, "redo")["isError"]
    call(session, "undo", steps=2)
    assert call(session, "get_house")["structuredContent"]["history"]["redo"] == 2


def test_interpret_shows_the_commands_of_a_sentence(session):
    call(session, "create_house", example="cottage")
    before = call(session, "get_house")["structuredContent"]["house"]
    data = call(session, "interpret", text="añade un porche y ponle una puerta")["structuredContent"]
    assert data["language"] == "es" and data["question"] is None
    assert data["commands"] == [{"action": "create_room", "name": "porche", "width": 4.0, "depth": 2.0},
                                {"action": "add_door", "room": "porche"}]
    assert call(session, "get_house")["structuredContent"]["house"] == before  # nothing ran
    ran = call(session, "execute_commands", commands=data["commands"])["structuredContent"]
    assert "porche" in [r["name"] for r in ran["house"]["floors"][0]["rooms"]]
    asked = call(session, "interpret", text="Put windows in the living room")["structuredContent"]
    assert asked["commands"] == [] and asked["question"]["text"].startswith("How many windows")
    assert [o["label"] for o in asked["question"]["options"]] == ["1", "2", "3"]


def test_the_mvp_sentences_one_undo_step_each(session):
    """README 27: the two sentences, interpreted and run as the command box does."""
    first = "Crea una casa de 12 × 10 metros con dos habitaciones, salón, cocina, tejado a dos aguas y tres ventanas."
    then = "Haz el salón un 20% más grande y mueve la cocina al lado este."
    made = []
    for text in (first, then):
        data = call(session, "interpret", text=text)["structuredContent"]
        assert data["question"] is None and data["commands"]
        done = call(session, "execute_commands", commands=data["commands"])
        assert not done["isError"], done["content"][0]["text"]
        made.append(done["structuredContent"])
    assert made[0]["history"]["last"] == "create_house"
    assert made[1]["history"] == {"undo": 2, "redo": 0, "last": "scale_room (+1)", "next": None}
    house = House.from_dict(made[1]["house"])
    rooms = {r.name: r for r in house.floor(0).rooms}
    assert set(rooms) == {"salon", "cocina", "dormitorio_1", "dormitorio_2"}
    assert rooms["cocina"].x + rooms["cocina"].width == pytest.approx(house.width)
    assert len(house.floor(0).windows) == 3
    assert call(session, "check_house")["structuredContent"]["problems"] == []
    back = call(session, "undo")["structuredContent"]
    assert back["house"] == made[0]["house"]
    tools = {t["name"]: t for t in rpc(session, "tools/list")["result"]["tools"]}
    assert tools["scale_room"]["inputSchema"]["required"] == ["name", "factor"]
    assert "side" in tools["move_room"]["inputSchema"]["properties"]
    assert "layout" in tools["create_house"]["inputSchema"]["properties"]
    direct = call(session, "create_house", width=12, depth=10, layout=["bedroom", "bedroom", "living", "kitchen"],
                  windows=3)
    assert not direct["isError"] and len(direct["structuredContent"]["house"]["floors"][0]["windows"]) == 3


def test_terrace_tools(session):
    """README 29: add_terrace / remove_terrace, the terraces in the answer, their rules."""
    call(session, "create_house", example="cottage")
    made = call(session, "add_terrace", side="south", cover="pergola", door=True)
    assert not made["isError"], made["content"][0]["text"]
    data = made["structuredContent"]
    (t,) = data["terraces"]
    assert t["id"] == "terrace" and t["cover"] == "pergola" and t["rect"] == [4.0, -2.5, 8.0, 0.0]
    assert t["doors"] and t["touching"] == 4.0
    assert data["house"]["terraces"] == [{"id": "terrace", "side": "south", "level": 0, "width": 4.0,
                                          "depth": 2.5, "position": 0.5, "cover": "pergola"}]
    codes = {p["code"] for p in call(session, "check_house")["structuredContent"]["problems"]}
    assert not {"terrace_detached", "terrace_no_door"} & codes
    said = call(session, "interpret", text="Añade una terraza orientada al sur")["structuredContent"]
    assert said["commands"] == [{"action": "add_terrace", "side": "south", "door": True}]
    bad = call(session, "add_terrace", side="south")  # overlaps the first
    assert bad["isError"] and "overlap" in bad["content"][0]["text"]
    gone = call(session, "remove_terrace", id="terrace")["structuredContent"]
    assert "terraces" not in gone and "terraces" not in gone["house"]
    assert call(session, "undo")["structuredContent"]["house"]["terraces"][0]["id"] == "terrace"


def test_terrace_round_the_corner_raised_with_steps(session):
    """Josemi's answer 3 on #35: wrap (an L), height and steps through MCP and the sentence."""
    call(session, "create_house", example="cottage")
    made = call(session, "add_terrace", side="south", wrap=["east"], height=0.6, position=0.3, door=True)
    assert not made["isError"], made["content"][0]["text"]
    (t,) = made["structuredContent"]["terraces"]
    assert [g["side"] for g in t["legs"]] == ["south", "east"] and t["wrap"] == [{"side": "east", "width": 4.0}]
    assert t["height"] == 0.6 and t["top"] == 0.6 and t["railing"] is True
    assert t["steps_down"]["risers"] == 4 and t["steps_down"]["side"] in ("south", "west")
    tools = {x["name"]: x for x in rpc(session, "tools/list")["result"]["tools"]}
    props = tools["add_terrace"]["inputSchema"]["properties"]
    assert {"wrap", "height", "steps"} <= set(props) and "none" in props["steps"]["enum"]
    bad = call(session, "add_terrace", side="north", level=0, wrap=["south"])
    assert bad["isError"] and "next facade" in bad["content"][0]["text"]
    call(session, "undo")
    said = call(session, "interpret", text="Añade una terraza en L al sur y al este elevada 60 cm")["structuredContent"]
    assert said["commands"] == [{"action": "add_terrace", "side": "south", "wrap": ["east"], "height": 0.6, "door": True}]
    done = call(session, "execute_commands", commands=said["commands"])
    assert not done["isError"], done["content"][0]["text"]
    codes = {p["code"] for p in call(session, "check_house")["structuredContent"]["problems"]}
    assert not {"terrace_detached", "terrace_no_door", "terrace_no_steps"} & codes


def test_structured_content_matches_the_output_schema(session):
    """The official SDK validates structuredContent against outputSchema: so do we."""
    jsonschema = pytest.importorskip("jsonschema")
    calls = [("create_house", {"example": "cottage"}), ("get_house", {}),
             ("interpret", {"text": "añade un porche y ponle una puerta"}),
             ("interpret", {"text": "pon ventanas en el salón"}),
             ("execute_commands", {"commands": [{"action": "add_door"}]}),
             ("undo", {}), ("redo", {}), ("resize_room", {"name": "dormitorio", "depth_delta": 1}),
             ("get_construction", {"materials": True}), ("set_insulation", {"thickness": 0.1}),
             ("set_site", {"province": "Burgos"}), ("energy_study", {}), ("export_energyplus", {}),
             ("acoustic_study", {}), ("daylight_study", {}), ("condensation_study", {})]
    for tool, arguments in calls:
        result = call(session, tool, **arguments)
        assert not result["isError"], (tool, result["content"][0]["text"])
        jsonschema.validate(result["structuredContent"], server.TOOL[tool]["outputSchema"])


def test_a_model_tool_renders_after_the_change(session):
    result = call(session, "add_tree", count=1, render="draft")
    assert not result["isError"]
    data = result["structuredContent"]
    assert data["render"]["quality"] == "draft" and set(data["render"]["files"]) == {
        "png", "json", "blend", "glb"}
    assert result["content"][1]["type"] == "image"
    assert base64.b64decode(result["content"][1]["data"]) == PNG
    rendered = json.loads(open(data["render"]["files"]["json"]).read())
    assert rendered == data["house"]  # the render is of the changed house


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


def test_animate_house(session, tmp_path):
    call(session, "create_house", example="cottage")
    result = call(session, "animate_house", speed=2)
    assert not result["isError"], result["content"][0]["text"]
    data = result["structuredContent"]
    assert set(data["files"]) == {"mp4", "json"} and (data["frames"], data["fps"]) == (96, 24)
    assert open(data["files"]["mp4"], "rb").read(12)[4:8] == b"ftyp"
    assert session.renderer.calls[-1][1:] == ("draft", 2.0, True)
    call(session, "animate_house", evening=False)
    assert session.renderer.calls[-1][1:] == ("draft", 1.0, False)
    assert call(session, "animate_house", speed=9)["isError"]
    assert call(session, "animate_house", quality="ultra")["isError"]


def test_stdio(tmp_path):
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "modify_house", "arguments": {"floors": 2}}},
    ]
    env = dict(os.environ, WORK_DIR=str(tmp_path), REPO_DIR=REPO)
    env.pop("EDITOR_ADDR", None)  # docker-compose.yml sets it: not the live editor of the user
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
    server.Handler.sessions, server.Handler.seen, server.Handler.busy = {}, {}, {}
    server.Handler.human, server.Handler.human_token, server.Handler.timeout = None, "secret", 600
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


def test_the_glade_panel_shares_the_history_with_the_web(http):
    """The AI GLADE panel of the add-on (blender/addon/hub.py) talks to POST /human like the web's
    command box: one house, one history (the web undoes the panel's change, the panel redoes it)."""
    spec = importlib.util.spec_from_file_location("blender.addon.hub", os.path.join(REPO, "blender", "addon", "hub.py"))
    hub = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hub)
    base = http.rsplit("/mcp", 1)[0]
    panel = hub.RemoteHub(base, "secret")
    said = panel.say("añade un dormitorio al este")
    assert said["error"] is None and said["changes"] and said["history"]["undo"] == 1
    status, _, web = post(base + "/human", {"undo": 1}, **{"X-Human-Token": "secret"})
    assert status == 200 and web["changes"][0].startswith("undone")
    state = panel.state()
    assert state["history"]["undo"] == 0 and state["history"]["redo"] == 1
    assert panel.redo()["changes"][0].startswith("redone")
    built = panel.run([{"action": "modify_house", "style": "medieval"}])
    assert built["error"] is None and built["changes"] == ["style medieval"]
    refused = panel.run([{"action": "modify_roof", "pitch": 90}])
    assert refused["error"].startswith("command 1 (modify_roof)")
    assert panel.undo()["error"] is None
    assert hub.RemoteHub(base, "wrong").say("hola")["error"].startswith("the command box needs")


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

    assert post(http, {"jsonrpc": "2.0", "id": 4, "method": "ping"})[0] == 400  # no session
    assert post(http, {"jsonrpc": "2.0", "id": 4, "method": "ping"}, **{"Mcp-Session-Id": "x"})[0] == 404
    assert post(http, {"jsonrpc": "2.0", "id": 4, "method": "ping"},
                **{"Mcp-Session-Id": sid, "Origin": "http://evil.example"})[0] == 403
    assert post(http, None, method="GET", **{"Mcp-Session-Id": sid})[0] == 405
    assert post(http, None, method="DELETE", **{"Mcp-Session-Id": sid})[0] == 204
    assert post(http, {"jsonrpc": "2.0", "id": 5, "method": "ping"}, **{"Mcp-Session-Id": sid})[0] == 404
    assert post(http.replace("/mcp", "/other"), {"jsonrpc": "2.0", "id": 6, "method": "ping"})[0] == 404


def initialize(url, id_=1):
    return post(url, {"jsonrpc": "2.0", "id": id_, "method": "initialize",
                      "params": {"protocolVersion": "2025-06-18"}})


def tool(url, sid, name, **arguments):
    return post(url, {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                      "params": {"name": name, "arguments": arguments}}, **{"Mcp-Session-Id": sid})[2]


def test_a_second_session_is_refused_until_the_first_closes(http):
    sid = initialize(http)[1]["Mcp-Session-Id"]
    tool(http, sid, "modify_house", width=14)
    status, headers, body = initialize(http, id_=7)
    assert status == 200 and "Mcp-Session-Id" not in headers
    assert body["id"] == 7 and body["error"]["code"] == -32000
    text = body["error"]["message"]
    assert "one MCP session per instance" in text and "DELETE /mcp" in text and "600 s" in text
    # the first session goes on with its house
    assert tool(http, sid, "get_house")["result"]["structuredContent"]["house"]["house"]["width"] == 14
    # closed: a new session starts (with a new house: there is no editor here)
    assert post(http, None, method="DELETE", **{"Mcp-Session-Id": sid})[0] == 204
    status, headers, body = initialize(http)
    new = headers["Mcp-Session-Id"]
    assert status == 200 and new != sid and "result" in body
    assert tool(http, new, "get_house")["result"]["structuredContent"]["house"]["house"]["width"] == 10
    assert post(http, {"jsonrpc": "2.0", "id": 4, "method": "ping"}, **{"Mcp-Session-Id": sid})[0] == 404


def test_an_idle_session_is_released_after_the_timeout(http):
    server.Handler.timeout = 0.3
    sid = initialize(http)[1]["Mcp-Session-Id"]
    assert "error" in initialize(http)[2]  # still active
    time.sleep(0.5)
    status, headers, body = initialize(http)  # the idle one is released, this one starts
    assert status == 200 and "result" in body and headers["Mcp-Session-Id"] != sid
    status, _, body = post(http, {"jsonrpc": "2.0", "id": 4, "method": "ping"}, **{"Mcp-Session-Id": sid})
    assert status == 404 and "released" in body["error"]["message"]


def test_a_busy_session_is_not_idle_and_zero_means_never():
    handler = server.Handler
    handler.sessions, handler.seen, handler.busy, handler.timeout = {"a": object()}, {"a": 0.0}, {"a": 1}, 10
    handler.expire(now=1000.0)  # a long render: a request is running
    assert "a" in handler.sessions and "busy now" in handler.refusal(now=1000.0)
    handler.busy["a"] = 0
    handler.timeout = 0
    handler.expire(now=1e9)
    assert "a" in handler.sessions and "never by itself" in handler.refusal(now=1e9)
    handler.timeout = 10
    handler.expire(now=1000.0)
    assert handler.sessions == {} and handler.refusal() is None


def human(url, body, token="secret"):
    return post(url.replace("/mcp", "/human"), body, **({"X-Human-Token": token} if token else {}))


def test_the_command_box_works_on_the_house_of_the_active_session(http):
    assert human(http, {"text": "add 2 trees"}, token=None)[0] == 403
    assert human(http, {"text": "add 2 trees"}, token="wrong")[0] == 403
    assert human(http, ["add 2 trees"])[0] == 400
    assert human(http, {"text": 5})[0] == 400

    # no agent: the humans have a house of their own
    status, _, alone = human(http, {"text": "haz la casa de 12 x 9"})
    assert status == 200 and alone["agent"] is False and alone["language"] == "es"
    assert alone["commands"] == [{"action": "modify_house", "width": 12.0, "depth": 9.0}] and not alone["error"]
    assert alone["history"]["last"] == "web: modify_house"

    sid = initialize(http)[1]["Mcp-Session-Id"]
    tool(http, sid, "create_house", example="cottage")
    status, _, done = human(http, {"text": "add a window to the living room and add 3 trees"})
    assert status == 200 and done["agent"] is True and done["language"] == "en" and not done["error"]
    assert [c["action"] for c in done["commands"]] == ["add_window", "add_tree"]
    assert done["changes"] and done["history"]["undo"] == 2
    # the agent sees the human's change, and can undo it like its own
    house = tool(http, sid, "get_house")["result"]["structuredContent"]
    assert house["history"]["last"] == "web: add_window (+1)"

    # a question comes back with its options, nothing runs
    _, _, asked = human(http, {"text": "pon ventanas en la habitación"})
    assert asked["question"]["options"] and asked["question"]["options"][0]["say"]
    assert asked["history"]["undo"] == 2 and not asked["changes"]
    # refused: why, and the house stays
    _, _, bad = human(http, {"text": "tejado con pendiente de 85 grados"})
    assert "10 to 60 degrees" in bad["error"] and bad["history"]["undo"] == 2
    _, _, unknown = human(http, {"text": "hola qué tal"})
    assert unknown["error"].startswith("No lo he entendido")
    # undo / redo buttons, and "deshaz" in a sentence
    _, _, back = human(http, {"undo": 1})
    assert back["changes"] == ["undone: web: add_window (+1)"] and back["history"]["redo"] == 1
    _, _, again = human(http, {"redo": 1})
    assert again["changes"] == ["redone: web: add_window (+1)"]
    _, _, said = human(http, {"text": "deshaz"})
    assert said["changes"] and said["history"]["redo"] == 1
    _, _, nothing = human(http, {"redo": 5})
    _, _, none_left = human(http, {"redo": 1})
    assert none_left["error"] == "there is nothing to redo"
    # {} is only the state (for the buttons)
    _, _, state = human(http, {})
    assert state["history"] == none_left["history"] and not state["changes"]
    # what only the tools do is said, not done
    _, _, video = human(http, {"text": "anima la construcción"})
    assert any("MCP" in n for n in video["notes"]) and video["history"] == state["history"]


def test_a_new_session_and_the_command_box_take_the_house_in_the_editor(tmp_path):
    """One live editor shared by the sessions in a row: each one starts from the house the
    editor shows (the one the session before or the web's command box left)."""
    from blender import live

    class Editor:  # the live link as a Pusher sees it: it keeps the house it was sent
        house = None

        def __init__(self):
            self.listener = live.Listener(self.answer, "127.0.0.1", 0, timeout=5).start()
            self.stop = threading.Event()
            threading.Thread(target=self.pump, daemon=True).start()

        def answer(self, request):
            if request["cmd"] == "set_house":
                self.house = request["house"]
                return {"ok": True}
            return {"ok": True, "house": self.house}

        def pump(self):
            while not self.stop.is_set():
                self.listener.pump()
                time.sleep(0.01)

    editor = Editor()
    pusher = live.Pusher("127.0.0.1:%d" % editor.listener.address[1])
    renderer = FakeRenderer(str(tmp_path))
    make = lambda: server.HouseSession(renderer, os.path.join(REPO, "examples"), pusher)  # noqa: E731
    try:
        first = make()
        call(first, "create_house", example="cottage")
        assert pusher.wait(10)
        second = make()  # the next agent: its own history, the editor's house
        data = call(second, "get_house")["structuredContent"]
        assert data["house"]["house"]["name"] == "cottage" and data["history"]["last"] == "set_house_json"
        box = make()  # the web's own house (no agent session)
        assert box.command("add 2 trees")["history"]["undo"] == 2  # adopted, then the trees
        assert pusher.wait(10)
        assert House.from_dict(editor.house).to_dict() == box.house.to_dict()
        # the agent takes the human's change before its next tool
        assert call(second, "get_house")["structuredContent"]["house"] == box.house.to_dict()
    finally:
        editor.stop.set()
        editor.listener.stop()
        pusher.close()


def test_the_command_box_is_off_without_a_token(http):
    server.Handler.human_token = ""
    assert human(http, {"text": "add 2 trees"})[0] == 403
    assert human(http, {"text": "add 2 trees"}, token="")[0] == 403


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
    # a tool of README 18 that renders: a room built on to the house, with a door to it
    call(session, "create_room", name="porch", width=3, depth=2.6)
    wall = next(w["id"] for w in call(session, "get_house")["structuredContent"]["walls"]
                if "porch" in w["rooms"] and not w["exterior"])
    result = call(session, "add_door", wall=wall, render="draft")
    assert not result["isError"], result["content"][0]["text"]
    files = result["structuredContent"]["render"]["files"]
    assert set(files) == {"png", "json", "blend", "glb"}
    assert open(files["png"], "rb").read(8) == PNG[:8] and open(files["glb"], "rb").read(4) == b"glTF"


def test_construction_tools(session):
    """The construction and the site: tools, commands, one undo step, the walls follow."""
    c = call(session, "get_construction")["structuredContent"]
    assert c["explicit"] is False and c["site"]["zone_resolved"] == "D3"
    assert set(c["elements"]) == {"exterior_wall", "interior_wall", "roof", "ground_floor",
                                  "intermediate_floor"}
    result = call(session, "set_insulation", thickness=0.12, material="xps")
    assert not result["isError"], result["content"][0]["text"]
    house = result["structuredContent"]["house"]
    assert house["construction"]["exterior_wall"][1] == {"material": "xps", "thickness": 0.12}
    assert house["floors"][0]["wall_thickness"] == 0.29
    after = call(session, "get_construction")["structuredContent"]
    assert after["explicit"] is True
    assert after["elements"]["exterior_wall"]["u"] < c["elements"]["exterior_wall"]["u"]
    batch = call(session, "execute_commands", commands=[
        {"action": "set_structure", "material": "concrete", "thickness": 0.2},
        {"action": "set_windows", "glazing": "triple_low_e", "frame": "pvc"},
        {"action": "set_site", "zone": "E1", "facing": "north"}])
    assert not batch["isError"], batch["content"][0]["text"]
    assert batch["structuredContent"]["house"]["site"] == {"north": 180.0, "zone": "E1"}
    call(session, "undo")
    assert call(session, "get_house")["structuredContent"]["house"]["floors"][0]["wall_thickness"] == 0.29
    bad = call(session, "set_insulation", thickness=0.1, material="granite")
    assert bad["isError"]
    bad = call(session, "set_site", zone="Z9")
    assert bad["isError"] and "zone" in bad["content"][0]["text"]
    said = call(session, "interpret", text="pon 10 cm de lana mineral en el tejado y triple vidrio")
    assert said["structuredContent"]["commands"] == [
        {"action": "set_insulation", "element": "roof", "thickness": 0.1, "material": "mineral_wool"},
        {"action": "set_windows", "glazing": "triple_low_e"}]


def test_energy_study(session):
    call(session, "create_house", example="cottage")
    madrid = call(session, "energy_study")["structuredContent"]
    assert madrid["zone"] == "D3" and len(madrid["monthly"]) == 12
    assert madrid["heating_kwh_m2"] > 0 and {c["check"] for c in madrid["checks"]} >= {"K", "q_sol;jul", "n50"}
    call(session, "set_site", province="Burgos")
    burgos = call(session, "energy_study")["structuredContent"]
    assert burgos["zone"] == "E1" and burgos["heating_kwh_m2"] > madrid["heating_kwh_m2"]
    call(session, "set_insulation", thickness=0.16)
    better = call(session, "energy_study")["structuredContent"]
    assert better["heating_kwh_m2"] < burgos["heating_kwh_m2"]
    assert better["h_breakdown"]["wall"] < burgos["h_breakdown"]["wall"]


def test_export_energyplus(session, monkeypatch):
    call(session, "create_house", example="cottage")
    result = call(session, "export_energyplus")
    assert not result["isError"], result["content"][0]["text"]
    data = result["structuredContent"]
    assert data["zone"] == "D3" and data["run"] is None
    text = open(data["files"]["idf"]).read()
    assert text.startswith("Version,") and "ZoneHVAC:IdealLoadsAirSystem" in text
    monkeypatch.setattr(server.energyplus, "available", lambda: False)
    refused = call(session, "export_energyplus", run=True)
    assert refused["isError"] and "not installed" in refused["content"][0]["text"]


def test_acoustic_study(session):
    call(session, "create_house", example="cottage")
    quiet = call(session, "acoustic_study")["structuredContent"]
    assert quiet["ld"] == 60 and {r["room"] for r in quiet["rooms"]} == {"salon", "cocina", "dormitorio"}
    call(session, "set_site", ld=72)
    loud = call(session, "acoustic_study")["structuredContent"]
    assert loud["ld"] == 72
    bedroom = next(r for r in loud["rooms"] if r["room"] == "dormitorio")
    assert bedroom["facade"]["limit"] == 42 and bedroom["kind"] == "dormitorio"
    kitchen = next(r for r in loud["rooms"] if r["room"] == "cocina")
    assert kitchen["protected"] is False and kitchen["facade"]["pass"] is None


def test_daylight_study(session):
    call(session, "create_house", example="cottage")
    open_site = call(session, "daylight_study")["structuredContent"]
    assert open_site["theta"] == 90 and len(open_site["rooms"]) == 3
    call(session, "set_site", obstruction=30)
    shaded = call(session, "daylight_study")["structuredContent"]
    assert shaded["theta"] == 60
    for a, b in zip(open_site["rooms"], shaded["rooms"]):
        assert b["df"] == pytest.approx(a["df"] * 60 / 90, abs=0.011)


def test_condensation_study_and_vapour_barrier(session):
    call(session, "create_house", example="cottage")
    call(session, "set_assembly", preset="modern")
    before = call(session, "condensation_study")["structuredContent"]
    assert before["zone"] == "D3" and not before["interstitial"]["roof"]["pass"]
    result = call(session, "set_vapour_barrier", element="roof")
    assert not result["isError"], result["content"][0]["text"]
    after = call(session, "condensation_study")["structuredContent"]
    assert after["interstitial"]["roof"]["pass"] and after["interstitial"]["roof"]["max_g_m2"] == 0


def test_the_tools_change_the_house_of_the_live_editor(tmp_path):
    """Every session shares one live.Pusher: the editor shows the house of the last change."""
    from blender import live

    got = {}
    listener = live.Listener(lambda d: got.update(d) or {"ok": True, "house": None, "summary": ""},
                             "127.0.0.1", 0, timeout=5.0).start()
    stop = threading.Event()
    threading.Thread(target=lambda: [listener.pump() or stop.wait(0.01) for _ in iter(stop.is_set, True)],
                     daemon=True).start()
    pusher = live.Pusher("127.0.0.1:%d" % listener.address[1])
    try:
        session = server.HouseSession(FakeRenderer(str(tmp_path)), os.path.join(REPO, "examples"), pusher)
        result = call(session, "add_window")
        assert not result["isError"]
        assert pusher.wait(10) and got["cmd"] == "set_house"
        assert got["house"] == result["structuredContent"]["house"]
    finally:
        pusher.close()
        stop.set()
        listener.stop()


class EditorBlender:
    """A live link whose requests a thread runs (in Blender: a timer on the main thread)."""

    def __init__(self, house=None):
        from blender import live

        self.house, self.sets = house, 0
        self.listener = live.Listener(self.handle, "127.0.0.1", 0, timeout=5.0).start()
        self.address = "127.0.0.1:%d" % self.listener.address[1]
        self.running = True
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while self.running:
            self.listener.pump()
            time.sleep(0.01)

    def handle(self, data):
        if data["cmd"] == "get_house":
            return {"ok": True, "house": self.house}
        House.from_dict(data["house"]).validate()
        self.house, self.sets = data["house"], self.sets + 1
        return {"ok": True, "summary": "", "objects": 0, "seconds": 0.0}

    def close(self):
        self.running = False
        self.listener.stop()


def windows(house_dict):
    return sum(len(f.get("windows", [])) for f in house_dict["floors"])


def test_the_tools_take_the_house_of_the_live_editor_first(tmp_path):
    """The web editor opens with its own house and a human can change it in Blender: a tool
    adopts that house (one undo step) before it changes it, and Blender gets the result."""
    from blender import live

    opened = House.load(os.path.join(REPO, "examples", "cottage.json")).to_dict()
    editor = EditorBlender(opened)
    pusher = live.Pusher(editor.address)
    try:
        session = server.HouseSession(FakeRenderer(str(tmp_path)), os.path.join(REPO, "examples"), pusher)
        assert editor.sets == 0  # a new session does not replace the editor's house
        data = call(session, "add_window")["structuredContent"]
        # the session took the house the editor opened with, then added the window to it
        assert House.from_dict(data["house"]).name == "cottage"
        assert windows(data["house"]) == windows(opened) + 1
        assert data["history"]["undo"] == 2  # set_house_json (the editor's house) + add_window
        # one rebuild in Blender: the window (the adopted house is not sent back)
        assert pusher.wait(10) and editor.house == data["house"] and editor.sets == 1
        call(session, "undo")  # undo is a change too
        assert pusher.wait(10) and windows(editor.house) == windows(opened)
        # the human loads another house in Blender: the next tool starts from it
        small = House.load(os.path.join(REPO, "examples", "small_house.json")).to_dict()
        editor.house = small
        adopted = call(session, "get_house")["structuredContent"]["house"]
        assert House.from_dict(adopted).name == House.from_dict(small).name == "small_house"
        data = call(session, "add_window")["structuredContent"]
        assert windows(data["house"]) == windows(small) + 1
        assert pusher.wait(10) and editor.house == data["house"]
        call(session, "undo", steps=2)  # the window, then back to the cottage of before
        assert pusher.wait(10) and House.from_dict(editor.house).name == "cottage"
        # interpret reads the editor's house too, and changes nothing
        editor.house = small
        meant = call(session, "interpret", text="add a window")["structuredContent"]
        assert meant["commands"] and editor.house == small
    finally:
        pusher.close()
        editor.close()


def test_without_the_editor_the_tools_do_not_wait(tmp_path):
    from blender import live

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    pusher = live.Pusher("127.0.0.1:%d" % port)  # nobody listens there
    try:
        session = server.HouseSession(FakeRenderer(str(tmp_path)), os.path.join(REPO, "examples"), pusher)
        started = time.monotonic()
        result = call(session, "add_window")
        assert time.monotonic() - started < 2 and not result["isError"]
        assert result["structuredContent"]["history"]["undo"] == 1  # nothing adopted
    finally:
        pusher.close()


def test_a_spanish_sentence_through_interpret_and_execute_commands(session):
    """The README example (section 19): interpret gives the commands, execute_commands runs them."""
    meant = call(session, "interpret", text="Crea una casa de 120 m², con dos plantas, tres dormitorios "
                                            "y un tejado a dos aguas")["structuredContent"]
    assert meant["language"] == "es" and meant["question"] is None
    data = call(session, "execute_commands", commands=meant["commands"])["structuredContent"]
    house = House.from_dict(data["house"])
    assert len(house.floors) == 2 and house.area == pytest.approx(120, rel=0.01)
    assert data["history"]["undo"] == 1



def builder(url, **body):
    return human(url, {"builder": body})


def test_the_3d_view_runs_structured_commands_on_the_active_house(http):
    """POST /human {"builder"}: what the mouse made in the 3D view of the web (web/builder/), on
    the house of the active session, with its history; the canonical house comes back."""
    assert human(http, {"builder": []})[0] == 400
    assert builder(http, commands="x")[0] == 400
    assert builder(http, since=5)[0] == 400
    status, _, first = builder(http)
    assert status == 200 and first["agent"] is False and first["error"] is None
    house, version = first["house"], first["version"]
    assert house["floors"][0]["rooms"][0]["name"] == "main" and first["walls"]
    env = first["environment"]
    assert len(env["trees"]) == house["house"]["tree_count"] and env["path"] and len(env["pad"]) == 4
    # the same version: only that
    _, _, same = builder(http, since=version)
    assert same["same"] is True and "house" not in same and same["version"] == version
    # a room drawn west and south of the house: the house moves so that it starts at (0, 0)
    _, _, drawn = builder(http, commands=[{"action": "create_room", "name": "porch", "x": -3, "y": -1,
                                           "width": 3, "depth": 4}])
    assert drawn["error"] is None and drawn["version"] != version
    rooms = {r["name"]: r for r in drawn["house"]["floors"][0]["rooms"]}
    assert (rooms["porch"]["x"], rooms["porch"]["y"], rooms["main"]["x"], rooms["main"]["y"]) == (0, 0, 3, 1)
    assert drawn["history"]["last"] == "web: create_room" and drawn["changes"]
    # refused: why, and the house as it stays (the view snaps back to it)
    _, _, refused = builder(http, commands=[{"action": "create_room", "name": "x1", "x": 4, "y": 2,
                                             "width": 3, "depth": 3}])
    assert "overlap" in refused["error"] and refused["house"] == drawn["house"]
    assert refused["history"]["undo"] == 1
    # a slid window is one batch: one undo step
    _, _, slid = builder(http, commands=[
        {"action": "remove_window", "wall": "L0_main:north", "position": 0.5},
        {"action": "add_window", "wall": "L0_main:north", "position": 0.25, "width": 1.4, "height": 1.2, "sill": 0.9}])
    assert slid["error"] is None and slid["history"]["undo"] == 2
    windows = [w for w in slid["house"]["floors"][0]["windows"] if w["wall"] == "L0_main:north"]
    assert [w["position"] for w in windows] == [0.25]
    # undo / redo of the view: the same history as the tools and the command box
    _, _, back = builder(http, undo=1)
    assert back["changes"] == ["undone: web: remove_window (+1)"] and back["house"] == drawn["house"]
    _, _, none = builder(http, redo=3)
    assert none["history"]["redo"] == 0
    _, _, empty = builder(http, redo=1)
    assert empty["error"] == "there is nothing to redo"
    # an agent's session: the view works on its house, and the agent sees the change
    sid = initialize(http)[1]["Mcp-Session-Id"]
    tool(http, sid, "create_house", example="cottage")
    _, _, agent = builder(http, commands=[{"action": "add_tree", "count": 2}])
    assert agent["agent"] is True and agent["house"]["house"]["name"] == "cottage"
    assert tool(http, sid, "get_house")["result"]["structuredContent"]["history"]["last"] == "web: add_tree"


def test_a_poll_of_the_3d_view_does_not_wait_for_a_render(http):
    status, _, first = builder(http)
    session = server.Handler.human
    with session.lock:  # a tool (a render) holds the house
        _, _, poll = builder(http, since=first["version"])
        assert poll["busy"] is True
    assert builder(http, since=first["version"])[2]["same"] is True


def test_a_change_right_after_another_sessions_change_starts_from_it(tmp_path):
    """The web's 3D view undoes just after an agent's tool, while that tool's house is still on
    its way to a slow editor: the view's session first waits for it (Pusher.settle), adopts it,
    and its undo takes back that adoption, not its own change before."""
    from blender import live

    class SlowEditor:
        house = None

        def __init__(self):
            self.listener = live.Listener(self.answer, "127.0.0.1", 0, timeout=5).start()
            self.stop = threading.Event()
            threading.Thread(target=self.pump, daemon=True).start()

        def answer(self, request):
            if request["cmd"] == "set_house":
                time.sleep(0.8)  # Blender rebuilding the house
                self.house = request["house"]
                return {"ok": True}
            return {"ok": True, "house": self.house}

        def pump(self):
            while not self.stop.is_set():
                self.listener.pump()
                time.sleep(0.01)

    editor = SlowEditor()
    pusher = live.Pusher("127.0.0.1:%d" % editor.listener.address[1])
    renderer = FakeRenderer(str(tmp_path))
    make = lambda: server.HouseSession(renderer, os.path.join(REPO, "examples"), pusher)  # noqa: E731
    try:
        web = make()
        web.builder([{"action": "add_tree", "count": 1}])  # the human's change
        assert pusher.wait(10)
        trees = web.house.tree_count
        agent = make()
        call(agent, "add_tree", count=3)  # on its way to the editor for 0.8 s
        out = web.builder(undo=1)
        assert out["changes"] == ["undone: set_house_json"] and out["house"]["house"]["tree_count"] == trees
        assert web.history.state()["last"] == "web: add_tree"  # its own change is still there
    finally:
        editor.stop.set()
        editor.listener.stop()
        pusher.close()


def test_any_plan_through_the_view_and_the_tools(http, session):
    """PR #22 round 2: a polygon room, an angled wall, trees at a place, roof types; the view gets
    the roof faces of any plan (environment.roof)."""
    _, _, first = builder(http)
    assert first["environment"]["roof"]["legacy"] is True  # a rectangle: the gable roof of always
    _, _, bay = builder(http, commands=[{"action": "create_room", "name": "bay",
                                         "points": [[10, 1], [12, 2], [12, 6], [10, 7]]}])
    assert bay["error"] is None, bay["error"]
    room = next(r for r in bay["house"]["floors"][0]["rooms"] if r["name"] == "bay")
    assert room["points"] == [[10, 1], [12, 2], [12, 6], [10, 7]]
    assert any(w["id"] == "L0_bay:e0" for w in bay["walls"])
    roof = bay["environment"]["roof"]
    assert roof["legacy"] is False and roof["type"] == "gable" and len(roof["faces"]) >= 6
    _, _, hip = builder(http, commands=[{"action": "modify_roof", "type": "hip"},
                                        {"action": "add_tree", "x": -4, "y": -4}])
    assert hip["error"] is None and hip["environment"]["roof"]["type"] == "hip"
    assert not any(f["kind"] == "gable" for f in hip["environment"]["roof"]["faces"])
    assert any(abs(t["x"] + 4) < 1e-6 and abs(t["y"] + 4) < 1e-6 for t in hip["environment"]["trees"])
    _, _, cut = builder(http, commands=[{"action": "create_wall", "room": "main", "start": [0, 1], "end": [10, 6]}])
    assert cut["error"] is None and len(cut["house"]["floors"][0]["rooms"]) == 3
    # the same through the MCP tools of an agent (stdio session)
    out = call(session, "create_room", name="bay", points=[[10, 1], [12, 2], [12, 6], [10, 7]])
    assert not out.get("isError"), out
    out = call(session, "modify_roof", type="flat")
    assert not out.get("isError") and out["structuredContent"]["house"]["roof"]["type"] == "flat"
    out = call(session, "add_tree", x=-4.5, y=13)
    assert not out.get("isError") and out["structuredContent"]["house"]["terrain"]["trees"][-1] == {"x": -4.5, "y": 13.0}


def test_the_interior_tools(session):
    """Room kinds and furniture (blender/interior/): tools and commands, in the outputs, undo."""
    call(session, "create_house", example="cottage")
    empty = call(session, "get_house")["structuredContent"]
    assert empty["interior"] == {"rooms": [], "pieces": 0, "missing": []}
    done = call(session, "auto_furnish")["structuredContent"]
    assert done["house"]["house"]["furnished"] is True and "interior doors" in done["changes"][0]
    rooms = {r["room"]: r for r in done["interior"]["rooms"]}
    assert rooms["cocina"]["kind"] == "kitchen" and rooms["cocina"]["auto"] is True
    assert {"sink", "stove", "fridge"} <= {p["type"] for p in rooms["cocina"]["pieces"]}
    bed = next(p for p in rooms["dormitorio"]["pieces"] if p["type"] == "bed")
    assert set(bed) >= {"id", "type", "x", "y", "z", "rotation", "width", "depth", "height", "auto"}
    added = call(session, "add_furniture", type="plant", room="dormitorio")["structuredContent"]
    room = next(r for r in added["house"]["floors"][0]["rooms"] if r["name"] == "dormitorio")
    assert room["furniture"][-1]["type"] == "plant"
    refused = call(session, "move_furniture", item="bed", dx=-30)
    assert refused["isError"] and "does not fit inside the room" in refused["content"][0]["text"]
    # the bed's group goes with it (its nightstands): one change, one step of undo
    bed = next(p for p in rooms["dormitorio"]["pieces"] if p["type"] == "bed")
    stands = {p["id"]: p for p in rooms["dormitorio"]["pieces"] if p.get("parent") == bed["id"]}
    for dx, dy in ((0.05, 0), (-0.05, 0), (0, 0.05), (0, -0.05)):
        moved = call(session, "move_furniture", item="bed", dx=dx, dy=dy)
        if not moved["isError"]:
            after = next(r for r in moved["structuredContent"]["interior"]["rooms"] if r["room"] == "dormitorio")
            for p in after["pieces"]:
                if p["id"] in stands:
                    assert (p["x"], p["y"]) == pytest.approx((stands[p["id"]]["x"] + dx, stands[p["id"]]["y"] + dy), abs=2e-3)
            assert "with its nightstand" in moved["structuredContent"]["changes"][0]
            call(session, "undo", steps=1)
            break
    else:
        pytest.fail("the bed's group cannot move 5 cm anywhere")
    kind = call(session, "set_room_kind", room="cocina", kind="dining")["structuredContent"]
    assert next(r for r in kind["interior"]["rooms"] if r["room"] == "cocina")["kind"] == "dining"
    gone = call(session, "remove_furniture", item="plant", room="dormitorio")["structuredContent"]
    assert gone["changes"] == ["removed the plant of dormitorio"]
    cleared = call(session, "clear_furniture")["structuredContent"]
    assert cleared["house"]["house"].get("furnished") is None and cleared["interior"]["pieces"] == 0
    back = call(session, "undo", steps=1)["structuredContent"]
    assert back["interior"]["pieces"] > 0
    batch = call(session, "execute_commands", commands=[
        {"action": "clear_furniture", "room": "salon"}, {"action": "add_furniture", "type": "sofa", "room": "salon"}])
    assert not batch["isError"]
    salon = next(r for r in batch["structuredContent"]["interior"]["rooms"] if r["room"] == "salon")
    assert [p["type"] for p in salon["pieces"]] == ["sofa"]


def test_the_style_of_the_house_restyles_its_furniture_in_one_step(session, http):
    """modify_house style: the furniture follows (its look, not its places): one change, one undo;
    the same from the 3D view of the web (POST /human builder)."""
    call(session, "create_house", example="cottage")
    done = call(session, "auto_furnish")["structuredContent"]
    for style in ("medieval", "modern", "fantasy", "scandinavian"):
        styled = call(session, "modify_house", style=style)["structuredContent"]
        assert styled["house"]["house"]["style"] == style
        assert styled["interior"] == done["interior"]  # the same pieces in the same places
        assert styled["history"]["undo"] == done["history"]["undo"] + 1
        back = call(session, "undo", steps=1)["structuredContent"]
        assert back["house"] == done["house"] and back["interior"] == done["interior"]
    _, _, first = builder(http, commands=[{"action": "create_house", "example": "cottage"}, {"action": "auto_furnish"}])
    _, _, view = builder(http, commands=[{"action": "modify_house", "style": "medieval"}])
    assert view["error"] is None and view["house"]["house"]["style"] == "medieval"
    assert view["history"]["undo"] == first["history"]["undo"] + 1 and view["history"]["last"] == "web: modify_house"
    _, _, back = builder(http, undo=1)
    assert back["house"]["house"]["style"] == "cottage" and back["house"]["floors"] == first["house"]["floors"]


def test_the_interior_render_is_a_cutaway(session):
    call(session, "create_house", example="cottage")
    call(session, "auto_furnish")
    shot = call(session, "render_house", quality="draft", interior=True, include_image=False)
    assert not shot["isError"] and session.renderer.interior is True
    call(session, "render_house", quality="draft", include_image=False)
    assert session.renderer.interior is False
    said = session.command(text="render borrador del interior")
    assert said["error"] is None and session.renderer.interior is True


def test_the_3d_view_gets_the_furniture(http):
    _, _, furnished = builder(http, commands=[{"action": "auto_furnish"}])
    assert furnished["error"] is None and furnished["interior"]["pieces"] > 0
    piece = furnished["interior"]["rooms"][0]["pieces"][0]
    room = furnished["house"]["floors"][0]["rooms"][0]
    _, _, moved = builder(http, commands=[{"action": "move_furniture", "item": piece["id"], "room": room["name"],
                                           "x": round(piece["x"] - room["x"], 3), "y": round(piece["y"] - room["y"], 3),
                                           "rotation": piece["rotation"]}])
    assert moved["error"] is None or "fit" in moved["error"]
    _, _, back = builder(http, undo=1)
    assert back["error"] is None


def test_furniture_in_a_polygon_room_through_the_tools(session):
    """#23 on #22 round 2: an office whose longest wall is angled; its desk takes that angle (any
    rotation in the interior output and in the room's own list), the tool schema takes any angle."""
    call(session, "create_house", example="cottage")
    out = call(session, "create_room", name="despacho", points=[[12, 0], [17, 0], [17, 1], [12, 5]])
    assert not out.get("isError"), out
    done = call(session, "auto_furnish", room="despacho")["structuredContent"]
    room = next(r for r in done["interior"]["rooms"] if r["room"] == "despacho")
    desk = next(p for p in room["pieces"] if p["type"] == "desk")
    assert desk["rotation"] % 90 != 0, desk
    turned = call(session, "move_furniture", item="desk", room="despacho", rotation=desk["rotation"])
    assert not turned["isError"]
    plant = call(session, "add_furniture", type="plant", room="despacho", x=0.5, y=0.5, rotation=12.5)
    assert not plant["isError"], plant["content"][0]["text"]
    mine = next(r for r in plant["structuredContent"]["house"]["floors"][0]["rooms"] if r["name"] == "despacho")
    assert mine["furniture"][-1]["rotation"] == 12.5


def test_stair_tools_one_undo_step_each(session):
    """add_stair / move_stair / set_stair_type / remove_stair: the house and its stairs (where
    they stand, their openings) in the output, one undo step each."""
    assert not call(session, "create_house", width=10, depth=8, floors=2)["isError"]
    added = call(session, "add_stair", type="U")
    assert not added["isError"], added["content"][0]["text"]
    data = added["structuredContent"]
    (stair,) = data["stairs"]
    assert stair["type"] == "U" and stair["upper"] and stair["hole_area"] > 3
    assert stair["rules"]["riser"] <= 0.19 and stair["rules"]["going"] >= 0.25
    assert data["house"]["stairs"][0]["id"] == "stair"
    turned = call(session, "set_stair_type", type="spiral")["structuredContent"]
    assert turned["house"]["stairs"][0]["type"] == "spiral"
    moved = call(session, "move_stair", dx=-0.5)
    assert not moved["isError"] or "cannot go there" in moved["content"][0]["text"]
    bad = call(session, "move_stair", x=0.1, y=0.1)
    assert bad["isError"] and "cannot go there" in bad["content"][0]["text"]
    gone = call(session, "remove_stair")["structuredContent"]
    assert "stairs" not in gone["house"] and "stairs" not in gone
    back = call(session, "undo")["structuredContent"]
    assert back["house"]["stairs"][0]["type"] == "spiral"
    view = session.view()
    assert view["stairs"][0]["type"] == "spiral"


# -- the architectural rules (README section 21, blender/model/rules.py) -------------------------

def test_check_house_and_the_warnings_of_each_change(session):
    clean = call(session, "check_house")["structuredContent"]
    assert clean["ok"] is True and clean["problems"] == [] and clean["text"] == "no problems"
    # the cottage has no interior doors: two rooms nobody reaches (warned by the change itself)
    made = call(session, "create_house", example="cottage")["structuredContent"]
    assert sorted((w["code"], w["room"]) for w in made["warnings"]) == \
        [("room_unreachable", "cocina"), ("room_unreachable", "dormitorio")]
    assert made["problems"] == {"error": 2, "warning": 0, "info": 0}
    checked = call(session, "check_house")["structuredContent"]
    assert checked["ok"] is False and checked["counts"]["error"] == 2 and checked["text"] == "2 errors"
    p = checked["problems"][0]
    assert p["severity"] == "error" and p["es"].startswith("ninguna puerta lleva a") and len(p["at"]) == 2
    # a door between the salon and the kitchen: one error less, no new warning
    wall = [w for w in session.state()["walls"] if sorted(w["rooms"]) == ["cocina", "salon"]][0]
    fixed = call(session, "add_door", wall=wall["id"])["structuredContent"]
    assert fixed["warnings"] == [] and fixed["problems"]["error"] == 1
    # a warning never refuses a change: a bathroom of 1.5 x 1.6 m is made, and said
    small = call(session, "create_room", name="bano", x=12, y=0, width=1.5, depth=1.6)["structuredContent"]
    assert {w["code"] for w in small["warnings"]} == {"room_too_small", "room_unreachable"}
    # undo says nothing new
    back = call(session, "undo")["structuredContent"]
    assert back["warnings"] == [] and back["problems"]["error"] == 1


def test_check_house_of_a_house_given(session):
    other = House.simple(10, 8, floors=2).to_dict()
    data = call(session, "check_house", house=other)["structuredContent"]
    assert data["ok"] is False and [p["code"] for p in data["problems"]] == ["floor_unreachable"]
    broken = House.simple(10, 8).to_dict()
    broken["floors"][0]["rooms"].append({"name": "x", "x": 5, "y": 2, "width": 4, "depth": 4})
    data = call(session, "check_house", house=broken)["structuredContent"]
    assert data["problems"][0]["code"] == "invalid" and "overlap" in data["problems"][0]["message"]
    assert session.house.to_dict() != broken  # the session's house did not change
    assert call(session, "check_house", house={"floors": 3})["isError"] is True


def test_the_command_box_and_the_3d_view_get_the_problems(session):
    said = session.command(text="revisa la casa")
    assert said["error"] is None and said["check"]["ok"] is True and said["check"]["text"] == "sin problemas"
    said = session.command(text="ejemplo cottage")
    assert said["error"] is None and len(said["warnings"]) == 2
    said = session.command(text="check the house")
    assert said["check"]["text"] == "2 errors" and len(said["check"]["problems"]) == 2
    view = session.builder()
    assert view["problems"]["es"] == "2 errores"
    assert view["problems"]["counts"]["error"] == 2 and view["problems"]["problems"][0]["room"] in ("cocina", "dormitorio")
    built = session.builder([{"action": "auto_furnish"}])  # connects the rooms with doors
    assert built["error"] is None and built["warnings"] == [] and built["problems"]["ok"] is True
