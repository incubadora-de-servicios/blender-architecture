"""MCP server of blender-architecture: the house of the chat as tools for an MCP client.

    python3 mcp/server.py                       # stdio (a client starts it as a subprocess)
    python3 mcp/server.py --http 0.0.0.0:8765   # Streamable HTTP on http://<host>:8765/mcp

It is a thin layer (README section 17: MCP -> Python -> Blender). The tools call the code of the
chat service, not a copy of it: `service/app/architect.py` changes and validates the house
(`Architect.change`, `load`, `revert`, the same checks and limits as a chat sentence) and
`service/app/render.py` runs `build_house.py` in headless Blender. Only the Python standard
library: JSON-RPC 2.0 of MCP over newline-delimited stdio, or over HTTP POST with JSON
answers (no server-initiated stream, so GET /mcp is 405).

One house per client: stdio has one; over HTTP each session (Mcp-Session-Id) has its own.
Renders go to WORK_DIR (docker-compose.yml: ./out/mcp/<date-time>/render-NNN/).
"""

import argparse
import base64
import json
import logging
import os
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("REPO_DIR") or os.path.dirname(HERE)
for path in (os.path.join(REPO, "service"), REPO):
    if path not in sys.path:
        sys.path.insert(0, path)

from app import architect as arch  # noqa: E402
from app.render import QUALITY, Renderer, RenderError  # noqa: E402

VERSION = "0.1.0"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
log = logging.getLogger("mcp")

# -- the tools ----------------------------------------------------------------------------

NUMBER = {"type": "number"}
CHANGES = {
    "width": dict(NUMBER, description="Footprint along X in metres (5 to 40)."),
    "depth": dict(NUMBER, description="Footprint along Y in metres (5 to 40)."),
    "area": dict(NUMBER, description="Built area in m2 (20 to 1200), shared by the floors; "
                                     "ignored when width or depth is given."),
    "floors": {"type": "integer", "description": "Number of floors (1 to 4)."},
    "rooms": {"type": "integer", "description": "Lay out each floor again as a row of N rooms (1 to 8)."},
    "bedrooms": {"type": "integer", "description": "Lay out again: a living room (and a kitchen "
                                                   "with 2+ floors) and N bedrooms (1 to 8)."},
    "floor_height": dict(NUMBER, description="Height of each floor in metres (2.4 to 4.5)."),
    "roof_pitch": dict(NUMBER, description="Pitch of the gable roof in degrees (10 to 60)."),
    "style": {"type": "string", "enum": ["cottage", "medieval", "modern"]},
    "stone_walls": {"type": "boolean"},
    "trees": {"type": "integer", "description": "Trees around the house (0 to 60)."},
    "seed": {"type": "integer", "description": "Seed of the environment (another layout)."},
    "add_windows": {"type": "integer", "description": "Windows to add on the largest free walls."},
    "remove_windows": {"type": "integer", "description": "Windows to remove."},
    "name": {"type": "string", "description": "Name of the house: letters, digits, _ or -."},
}
HOUSE_OUT = {"type": "object", "properties": {
    "summary": {"type": "string"}, "changes": {"type": "array", "items": {"type": "string"}},
    "house": {"type": "object"}}, "required": ["summary", "house"]}
FILES_OUT = {"type": "object", "properties": {
    "summary": {"type": "string"}, "quality": {"type": "string"}, "seconds": {"type": "number"},
    "files": {"type": "object", "additionalProperties": {"type": "string"}}},
    "required": ["summary", "files"]}

TOOLS = [
    {"name": "get_house", "title": "Get the house",
     "description": "The current house: a summary and its JSON model (mcp/schemas/house_schema.json).",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": HOUSE_OUT, "annotations": {"readOnlyHint": True}},
    {"name": "create_house", "title": "Create a house",
     "description": "Start a new house: 10 x 8 m with one floor, or an example, then apply the "
                    "optional changes. The old house can come back with undo.",
     "inputSchema": {"type": "object", "properties": dict(
         {"example": {"type": "string", "enum": arch.EXAMPLES}}, **CHANGES),
         "additionalProperties": False},
     "outputSchema": HOUSE_OUT},
    {"name": "modify_house", "title": "Modify the house",
     "description": "Change the house. Every change is checked (House.validate) before it is "
                    "kept; if one fails, the house stays as it was and the tool returns an error.",
     "inputSchema": {"type": "object", "properties": CHANGES, "additionalProperties": False},
     "outputSchema": HOUSE_OUT},
    {"name": "set_house_json", "title": "Load a house JSON",
     "description": "Replace the house by a house model (the JSON of get_house or examples/*.json).",
     "inputSchema": {"type": "object", "properties": {"house": {"type": "object"}},
                     "required": ["house"], "additionalProperties": False},
     "outputSchema": HOUSE_OUT},
    {"name": "undo", "title": "Undo", "description": "Undo the last change of the house.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": HOUSE_OUT},
    {"name": "render_house", "title": "Render the house",
     "description": "Build the house in headless Blender and render it with Cycles on the CPU. "
                    "draft: 640x480, 8 samples (seconds); normal: 1024x768, 24; high: 1600x1200, 64. "
                    "Writes house.png, house.json, house.blend and house.glb; returns their paths "
                    "and the PNG.",
     "inputSchema": {"type": "object", "properties": {
         "quality": {"type": "string", "enum": list(QUALITY), "default": "draft"},
         "include_image": {"type": "boolean", "default": True}}, "additionalProperties": False},
     "outputSchema": FILES_OUT},
    {"name": "export_house", "title": "Export the house",
     "description": "Write the house as files: json (no Blender), blend (Blender scene) and glb "
                    "(binary glTF). blend and glb come from a draft render.",
     "inputSchema": {"type": "object", "properties": {"formats": {
         "type": "array", "items": {"type": "string", "enum": ["json", "blend", "glb"]},
         "default": ["json", "blend", "glb"]}}, "additionalProperties": False},
     "outputSchema": FILES_OUT},
]
TOOL = {t["name"]: t for t in TOOLS}
TYPES = {"number": (int, float), "integer": (int,), "string": (str,), "boolean": (bool,),
         "object": (dict,), "array": (list,)}


class ToolError(Exception):
    """A tool that cannot do what it was asked: an MCP result with isError, not a protocol error."""


def check_arguments(tool, arguments):
    schema = tool["inputSchema"]
    if not isinstance(arguments, dict):
        raise ToolError("arguments must be an object")
    for name in schema.get("required", []):
        if name not in arguments:
            raise ToolError("missing argument: %s" % name)
    for name, value in arguments.items():
        spec = schema["properties"].get(name)
        if spec is None:
            raise ToolError("unknown argument: %s" % name)
        kinds = TYPES[spec["type"]]
        if spec["type"] == "integer" and isinstance(value, float) and value.is_integer():
            value = arguments[name] = int(value)  # 2.0 from a client that has only numbers
        if isinstance(value, bool) and bool not in kinds or not isinstance(value, kinds):
            raise ToolError("%s must be of type %s" % (name, spec["type"]))
        if "enum" in spec and value not in spec["enum"]:
            raise ToolError("%s must be one of %s" % (name, ", ".join(spec["enum"])))
        if spec["type"] == "array":
            allowed = spec["items"].get("enum")
            if allowed and any(v not in allowed for v in value):
                raise ToolError("%s items must be among %s" % (name, ", ".join(allowed)))


class HouseSession:
    """One house of a client: an Architect of the chat (same rules), with no chat around it."""

    def __init__(self, renderer, examples=None):
        self.architect = arch.Architect(renderer, examples_dir=examples)
        self.renderer = renderer
        self.lock = threading.Lock()

    def call(self, name, arguments):
        tool = TOOL.get(name)
        if tool is None:
            raise KeyError(name)
        check_arguments(tool, arguments)
        with self.lock:
            try:
                data = getattr(self, "tool_" + name)(**arguments)
            except (ValueError, KeyError, TypeError) as error:  # ValidationError is a ValueError
                raise ToolError(str(error)) from error
            except RenderError as error:
                raise ToolError("the render failed: %s" % error) from error
        image = data.pop("_image", None)
        content = [{"type": "text", "text": json.dumps(data, indent=1)}]
        if image:
            content.append({"type": "image", "mimeType": "image/png", "data": image})
        return {"content": content, "structuredContent": data, "isError": False}

    def state(self, changes=None):
        a = self.architect
        data = {"summary": a.summary(), "house": a.house.to_dict()}
        if changes is not None:
            data["changes"] = changes
        return data

    def tool_get_house(self):
        return self.state()

    def tool_create_house(self, example=None, **changes):
        return self.state(self.architect.change(example=example, new=not example, **changes))

    def tool_modify_house(self, **changes):
        return self.state(self.architect.change(**changes))

    def tool_set_house_json(self, house):
        self.architect.load(house)
        return self.state(["loaded"])

    def tool_undo(self):
        if not self.architect.revert():
            raise ToolError("there is nothing to undo")
        return self.state(["undone"])

    def tool_render_house(self, quality="draft", include_image=True):
        result = self.renderer.render(self.architect.house.to_json(), quality)
        files = {k: result[k] for k in ("png", "json", "blend", "glb") if result.get(k)}
        data = {"summary": self.architect.summary(), "quality": quality,
                "seconds": round(result["seconds"], 1), "files": files}
        if include_image:
            with open(result["png"], "rb") as handle:
                data["_image"] = base64.b64encode(handle.read()).decode()
        return data

    def tool_export_house(self, formats=("json", "blend", "glb")):
        formats = list(dict.fromkeys(formats)) or ["json"]
        if formats == ["json"]:
            with self.renderer.lock:
                self.renderer.count += 1
                run = os.path.join(self.renderer.work, "export-%03d" % self.renderer.count)
            os.makedirs(run, exist_ok=True)
            path = os.path.join(run, "house.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.architect.house.to_json())
            return {"summary": self.architect.summary(), "files": {"json": path}}
        data = self.tool_render_house("draft", include_image=False)
        missing = [f for f in formats if f not in data["files"]]
        if missing:
            raise ToolError("Blender did not write: %s" % ", ".join(missing))
        data["files"] = {f: data["files"][f] for f in formats}
        return data


# -- JSON-RPC 2.0 of MCP --------------------------------------------------------------------

def error(id_, code, message):
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def handle(house, message):
    """One JSON-RPC message of the client -> the answer, or None for a notification/response."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return error(None, -32600, "invalid request")
    method, id_ = message.get("method"), message.get("id")
    if method is None:  # a response of the client (we send no requests): nothing to do
        return None
    if "id" not in message:  # a notification: notifications/initialized, cancelled, ...
        return None
    params = message.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                  "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": "blender-architecture", "title": "blender-architecture",
                                 "version": VERSION},
                  "instructions": "Design a small house (blender.model.House) and render it in "
                                  "headless Blender. Change it with create_house/modify_house; "
                                  "render_house gives the PNG and the files."}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            result = house.call(params.get("name"), params.get("arguments") or {})
        except KeyError:
            return error(id_, -32602, "unknown tool: %s" % params.get("name"))
        except ToolError as problem:
            result = {"content": [{"type": "text", "text": str(problem)}], "isError": True}
    else:
        return error(id_, -32601, "method not found: %s" % method)
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def answer(house, body):
    """A parsed body (one message or a batch) -> the answer body, or None."""
    if isinstance(body, list):
        out = [r for r in (handle(house, m) for m in body) if r is not None]
        return out or None
    return handle(house, body)


def serve_stdio(make_house, stdin=sys.stdin, stdout=sys.stdout):
    house = make_house()
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            body = json.loads(line)
        except ValueError:
            reply = error(None, -32700, "parse error")
        else:
            reply = answer(house, body)
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()


class Handler(BaseHTTPRequestHandler):
    """Streamable HTTP (MCP 2025-03-26 and later) with JSON answers only."""

    server_version = "blender-architecture-mcp"
    protocol_version = "HTTP/1.1"
    make_house = None
    sessions = {}
    lock = threading.Lock()

    def log_message(self, fmt, *args):
        log.debug("%s " + fmt, self.address_string(), *args)

    def reply(self, status, body=None, headers=()):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        """Only /mcp, and no page of another site (DNS rebinding): Origin must be local."""
        if urlsplit(self.path).path != "/mcp":
            self.reply(404, error(None, -32600, "the endpoint is /mcp"))
            return False
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).hostname not in ("localhost", "127.0.0.1", "::1"):
            self.reply(403, error(None, -32600, "origin not allowed"))
            return False
        return True

    def do_GET(self):
        if self.allowed():
            self.reply(405, headers=[("Allow", "POST, DELETE")])

    def do_DELETE(self):
        if self.allowed():
            with self.lock:
                gone = self.sessions.pop(self.headers.get("Mcp-Session-Id", ""), None)
            self.reply(204 if gone else 404)

    def do_POST(self):
        if not self.allowed():
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        except ValueError:
            return self.reply(400, error(None, -32700, "parse error"))
        messages = body if isinstance(body, list) else [body]
        starts = any(isinstance(m, dict) and m.get("method") == "initialize" for m in messages)
        sid = self.headers.get("Mcp-Session-Id")
        headers = []
        with self.lock:
            if starts:
                sid = uuid.uuid4().hex
                self.sessions[sid] = self.make_house()
                headers.append(("Mcp-Session-Id", sid))
            elif not sid:
                return self.reply(400, error(None, -32600, "Mcp-Session-Id header required"))
            house = self.sessions.get(sid)
        if house is None:
            return self.reply(404, error(None, -32600, "unknown session"))
        out = answer(house, body)
        if out is None:
            return self.reply(202, headers=headers)
        self.reply(200, out, headers)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--http", metavar="HOST:PORT", help="Streamable HTTP instead of stdio")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    # Outside a container: the build_house.py of this checkout, renders in ./out/mcp.
    renderer = Renderer(script=os.environ.get("BUILD_HOUSE") or os.path.join(REPO, "build_house.py"),
                        work=os.environ.get("WORK_DIR") or os.path.join(REPO, "out", "mcp"))
    os.makedirs(renderer.work, exist_ok=True)
    examples = os.path.join(REPO, "examples")

    def make_house():
        return HouseSession(renderer, examples)

    if not args.http:
        log.info("MCP on stdio; renders in %s", renderer.work)
        return serve_stdio(make_house)
    host, _, port = args.http.rpartition(":")
    Handler.make_house = staticmethod(make_house)
    server = ThreadingHTTPServer((host or "0.0.0.0", int(port)), Handler)
    server.daemon_threads = True
    log.info("MCP on http://%s:%s/mcp; renders in %s", host or "0.0.0.0", port, renderer.work)
    server.serve_forever()


if __name__ == "__main__":
    main()
