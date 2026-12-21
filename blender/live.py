"""Live link: a running Blender (the editor of docker-compose.yml, or a desktop Blender with the
add-on) takes the house from the MCP tools, and rebuilds it in the open scene.

The protocol is TCP, one JSON object per line, one JSON reply per line:

    {"cmd": "ping"}                       -> {"ok": true, "blender": "5.1.2", "summary": "..."|null,
                                              "scene": {"windows": n, "doors": n, "furniture": n, "objects": n,
                                                        "furniture_style": "cottage"|...|null}}
    {"cmd": "get_house"}                  -> {"ok": true, "house": {...}|null}
    {"cmd": "set_house", "house": {...}}  -> {"ok": true, "summary": "...", "objects": N, "seconds": s}
    anything wrong                        -> {"ok": false, "error": "..."}

Only house models travel (the JSON of ``House.to_dict``), never code.

Blender's data may only be touched from its main thread. The socket threads of :class:`Listener`
put each request in a queue and wait; :meth:`Listener.pump` runs the queued requests. In Blender a
``bpy.app.timers`` function calls it every 0.1 s (:func:`start`), so the rebuild happens between
two redraws of the window, as if the user had pressed Generate House.

:class:`Pusher` is the other end, in the MCP server (no ``bpy``): it sends
the newest house to the editor in the background, the latest one wins, and it sends it again
when the editor comes (back) up.

Everything above :func:`blender_handler` is plain Python (tests/test_live.py); the module imports
``bpy`` only inside the functions that need it.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import socket
import socketserver
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

PORT = 9876
#: The largest request line (a house JSON is ~10-60 kB).
MAX_LINE = 8 << 20
#: Seconds between two runs of the queue in Blender.
INTERVAL = 0.1

log = logging.getLogger("live")

Handler = Callable[[Dict[str, Any]], Dict[str, Any]]


def error(text: str) -> Dict[str, Any]:
    return {"ok": False, "error": text}


class _Request:
    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.done = threading.Event()
        self.reply: Optional[Dict[str, Any]] = None


class Listener:
    """A TCP server whose requests run in the thread that calls :meth:`pump`."""

    def __init__(self, handle: Handler, host: str = "127.0.0.1", port: int = PORT,
                 timeout: float = 300.0):
        self.handle = handle
        self.timeout = timeout
        self.pending: "queue.Queue[_Request]" = queue.Queue()
        listener = self

        class Connection(socketserver.StreamRequestHandler):
            def handle(self):
                while True:
                    line = self.rfile.readline(MAX_LINE + 1)
                    if not line:
                        return
                    reply = listener.submit(line)
                    self.wfile.write((json.dumps(reply) + "\n").encode())
                    self.wfile.flush()

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self.server = Server((host, port), Connection)
        self.address: Tuple[str, int] = self.server.server_address[:2]
        self.thread: Optional[threading.Thread] = None

    def start(self) -> "Listener":
        self.thread = threading.Thread(target=self.server.serve_forever, name="aig-live",
                                       daemon=True)
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        # nobody will pump any more: answer the waiting requests
        while True:
            try:
                request = self.pending.get_nowait()
            except queue.Empty:
                break
            request.reply = error("the live link stopped")
            request.done.set()

    def submit(self, line: bytes) -> Dict[str, Any]:
        """One request line, from a socket thread: queue it and wait for :meth:`pump`."""
        if len(line) > MAX_LINE:
            return error("request too large (max %d bytes)" % MAX_LINE)
        try:
            data = json.loads(line)
        except ValueError as exc:
            return error("bad JSON: %s" % exc)
        if not isinstance(data, dict) or not isinstance(data.get("cmd"), str):
            return error('a request is a JSON object with "cmd"')
        request = _Request(data)
        self.pending.put(request)
        if not request.done.wait(self.timeout):
            return error("timeout: Blender did not run the request in %.0f s" % self.timeout)
        return request.reply or error("no reply")

    def pump(self) -> int:
        """Run the queued requests here (Blender's main thread). Return how many ran."""
        count = 0
        while True:
            try:
                request = self.pending.get_nowait()
            except queue.Empty:
                return count
            try:
                request.reply = self.handle(request.data)
            except Exception as exc:  # noqa: BLE001 (the reply carries it)
                log.exception("live request %s", request.data.get("cmd"))
                request.reply = error("%s: %s" % (type(exc).__name__, exc))
            request.done.set()
            count += 1


# -- the client side (MCP server, web gateway): no bpy --------------------------------------------

def parse_address(address: str) -> Tuple[str, int]:
    host, _, port = address.rpartition(":")
    return (host or "127.0.0.1"), int(port or PORT)


def send(address: str, data: Dict[str, Any], timeout: float = 5.0) -> Dict[str, Any]:
    """One request to a live Blender at host:port; raise OSError if it is not there."""
    with socket.create_connection(parse_address(address), timeout=timeout) as conn:
        conn.sendall((json.dumps(data) + "\n").encode())
        reader = conn.makefile("rb")
        line = reader.readline(MAX_LINE + 1)
    if not line:
        raise ConnectionError("the live Blender closed the connection")
    return json.loads(line)


def canonical(house: Optional[Dict[str, Any]]) -> Optional[str]:
    """A house dict as a comparable string (key order does not matter)."""
    return None if house is None else json.dumps(house, sort_keys=True, separators=(",", ":"))


class Pusher:
    """Keeps a live Blender on the newest house, from a background thread.

    :meth:`push` only stores the house; the thread sends it. A house that the editor already
    has is not sent again. When the editor is not there the thread tries again after a pause
    (up to ``retry_max`` s), so an editor started later gets the current house."""

    def __init__(self, address: str, timeout: float = 120.0, retry_max: float = 10.0):
        self.address = address
        self.timeout = timeout
        self.retry_max = retry_max
        self.lock = threading.Condition()
        self.wanted: Optional[str] = None  # canonical JSON of the newest house
        self.sent: Optional[str] = None  # what the editor has (as far as we know)
        self.connected = False
        self.last_error: Optional[str] = None
        self.pushes = 0
        self.sending = False  # a set_house is on its way
        self.generation = 0  # +1 for each set_house sent
        self.closed = False
        self.thread = threading.Thread(target=self._run, name="aig-live-push", daemon=True)
        self.thread.start()

    @classmethod
    def from_env(cls, name: str = "EDITOR_ADDR") -> Optional["Pusher"]:
        """A Pusher to $EDITOR_ADDR (host:port), or None when it is not set."""
        address = os.environ.get(name, "").strip()
        return cls(address) if address else None

    def push(self, house: Dict[str, Any]) -> None:
        with self.lock:
            self.wanted = canonical(house)
            self.lock.notify_all()

    def wait(self, timeout: float = 10.0) -> bool:
        """Block until the newest house reached the editor (tests, tools). False on timeout."""
        end = time.monotonic() + timeout
        with self.lock:
            while self.sent != self.wanted:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self.lock.wait(left)
            return True

    def settle(self, timeout: float = 5.0) -> bool:
        """Wait (up to ``timeout`` s) until a house on its way to a connected editor is there, so
        that a :meth:`pull` right after another session's change reads that change, not the house
        before it (the web's 3D view undoing just after an agent's tool). No wait when the editor
        is not reachable. False on timeout."""
        end = time.monotonic() + timeout
        with self.lock:
            while self.connected and not self.closed and self.wanted != self.sent:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self.lock.wait(left)
            return True

    def pull(self, timeout: float = 1.0, mine: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """The house the editor has now, if it is there and differs from what we sent.

        The editor opens with its own house, and a user can change it in Blender (the add-on
        panel, Load JSON): the caller adopts that house before it changes the house again.
        With ``mine`` (the caller's house), also when the editor has what we sent but that is
        not ``mine``: the Pusher is shared, so the house sent by the session before (or by the
        web's command box) is new to this one.
        None when the editor is not there (a refused connection or an unknown host answer at
        once), has our house, or our newest house is still on its way (its house is stale)."""
        with self.lock:
            if self.sending or self.wanted != self.sent:
                return None  # our house is on its way: what the editor has now is stale
            generation = self.generation
        try:
            reply = send(self.address, {"cmd": "get_house"}, timeout=timeout)
        except (OSError, ValueError):
            return None
        house = reply.get("house") if reply.get("ok") else None
        if house is None:
            return None
        theirs = canonical(house)
        with self.lock:
            if self.sending or self.generation != generation:
                return None
            if theirs in (self.sent, self.wanted) and (mine is None or canonical(mine) == theirs):
                return None
        return house

    def adopted(self, house: Dict[str, Any]) -> None:
        """The caller took this house from the editor (pull): the editor has it, do not send it."""
        with self.lock:
            self.sent = canonical(house)
            self.lock.notify_all()

    def close(self) -> None:
        with self.lock:
            self.closed = True
            self.lock.notify_all()

    def _run(self) -> None:
        pause = 0.5
        while True:
            with self.lock:
                while not self.closed and (self.wanted is None or self.wanted == self.sent):
                    self.lock.wait()
                if self.closed:
                    return
                wanted = self.wanted
                self.sending = True
                self.generation += 1
            try:
                reply = send(self.address, {"cmd": "set_house", "house": json.loads(wanted)},
                             timeout=self.timeout)
            except (OSError, ValueError) as exc:
                with self.lock:
                    self.sending = False
                    if self.connected or self.last_error is None:
                        log.info("editor %s not reachable (%s): will retry", self.address, exc)
                    self.connected, self.last_error = False, str(exc)
                    self.lock.notify_all()  # settle() stops waiting for an editor that is gone
                    self.lock.wait(pause)
                pause = min(self.retry_max, pause * 2)
                continue
            pause = 0.5
            with self.lock:
                self.sending = False
                self.connected = True
                self.pushes += 1
                if reply.get("ok"):
                    self.last_error = None
                    log.info("editor %s: %s in %.1f s", self.address, reply.get("summary"),
                             reply.get("seconds", 0.0))
                else:  # the editor refused this house: do not send it again
                    self.last_error = str(reply.get("error"))
                    log.warning("editor %s refused the house: %s", self.address, self.last_error)
                self.sent = wanted
                self.lock.notify_all()


# -- the Blender side -----------------------------------------------------------------------------

def blender_handler() -> Handler:
    """The requests of the protocol, on the scene of the running Blender (main thread only)."""

    def handle(data: Dict[str, Any]) -> Dict[str, Any]:
        import bpy

        from .geometry import generator
        from .model import ValidationError

        scene = bpy.context.scene
        cmd = data.get("cmd")
        if cmd == "ping":
            site = generator.load_site(scene)
            return {"ok": True, "blender": bpy.app.version_string,
                    "summary": site.summary() if site else None, "scene": scene_counts(scene)}
        if cmd == "get_house":  # (a site of several buildings: the site plan's JSON)
            site = generator.load_site(scene)
            return {"ok": True, "house": site.to_dict() if site else None}
        if cmd == "set_house":
            from .geometry import siteplan as site_geo
            from .model.siteplan import SitePlan

            raw = data.get("house")
            if not isinstance(raw, dict):
                return error('set_house needs "house": the JSON object of a house')
            try:
                plan = SitePlan.from_dict(raw)
                plan.validate()
            except (ValidationError, ValueError, KeyError, TypeError, AttributeError) as exc:
                return error("invalid house: %s" % exc)
            started = time.monotonic()
            props = getattr(scene, "aig_house", None)
            environment = bool(getattr(props, "environment", True))
            if not plan.single:  # docs/MULTI_BUILDING.md: only the buildings that changed
                stats = site_geo.generate_site(plan, scene=scene, environment=environment)
                redraw()
                return {"ok": True, "summary": plan.summary(), "objects": stats["instances"],
                        "site": stats, "seconds": round(time.monotonic() - started, 3)}
            house = plan.house
            if bpy.data.collections.get(site_geo.SITE) is not None or site_geo._cache:
                site_geo.clear_site()  # a site of before
            created = generator.generate_house(house, scene=scene, environment=environment)
            if props is not None:
                from .addon import scene_manager

                scene_manager.model_to_props(house, props)
            redraw()
            return {"ok": True, "summary": house.summary(),
                    "objects": sum(len(items) for items in created.values()),
                    "seconds": round(time.monotonic() - started, 3)}
        return error("unknown cmd %r (ping, get_house, set_house)" % cmd)

    return handle


def scene_counts(scene) -> Dict[str, object]:
    """What the generator built in the scene: its objects, windows (one glass each) and doors
    (one leaf each), its furniture and the style it is dressed in (None: no furniture, "mixed").
    A client checks with it that the scene follows the house it sent."""
    kinds = [obj.get("aig_type") for obj in scene.objects if obj.get("aig_type")]
    styles = {str(obj.get("aig_style")) for obj in scene.objects if obj.get("aig_type") == "furniture"}
    return {"windows": kinds.count("window_glass"), "doors": kinds.count("door_leaf"),
            "furniture": kinds.count("furniture"), "stairs": kinds.count("stair"), "terraces": kinds.count("terrace"),
            "stair_types": sorted(str(obj.get("aig_stair")) for obj in scene.objects
                                  if obj.get("aig_type") == "stair"),
            "furniture_style": (styles.pop() if len(styles) == 1 else "mixed") if styles else None,
            "objects": len(kinds)}


def redraw() -> None:
    import bpy

    wm = getattr(bpy.context, "window_manager", None)
    for window in getattr(wm, "windows", ()):
        for area in window.screen.areas:
            area.tag_redraw()


_listener: Optional[Listener] = None


def _tick():
    if _listener is None:
        return None  # stop the timer
    _listener.pump()
    return INTERVAL


def start(host: Optional[str] = None, port: Optional[int] = None) -> Tuple[str, int]:
    """Start the live link in this Blender (idempotent). Return the address it listens on.

    The host defaults to $AIG_LIVE_HOST or 127.0.0.1, the port to $AIG_LIVE_PORT or 9876."""
    global _listener
    import bpy

    if _listener is None:
        host = host or os.environ.get("AIG_LIVE_HOST", "127.0.0.1")
        port = int(port if port is not None else os.environ.get("AIG_LIVE_PORT", PORT))
        _listener = Listener(blender_handler(), host, port).start()
        print("[live] listening on %s:%d" % _listener.address, flush=True)
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=INTERVAL, persistent=True)
    return _listener.address


def stop() -> None:
    global _listener
    if _listener is None:
        return
    import bpy

    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    _listener.stop()
    _listener = None


def running() -> Optional[Tuple[str, int]]:
    return _listener.address if _listener is not None else None


def pump() -> int:
    """Run the queued requests now (a --background Blender has no timers: tests call this)."""
    return _listener.pump() if _listener is not None else 0
