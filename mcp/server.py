"""MCP server of blender-architecture: the interface of the agents (humans use the web editor).

    python3 mcp/server.py                       # stdio (a client starts it as a subprocess)
    python3 mcp/server.py --http 0.0.0.0:8765   # Streamable HTTP on http://<host>:8765/mcp

It is a thin layer (README section 17: MCP -> Python -> Blender). Each tool that changes the
house is a structured command (README section 20) run by `service/app/commands.py` on
`blender/model/edits.py`: checked against its schema, validated after each command, all or
nothing, one step of undo; the tool schemas are `service/app/tools.py`; `interpret` is the rule
parser of `service/app/intents.py`; `service/app/render.py` runs `build_house.py` in headless
Blender. Only the Python standard library: JSON-RPC 2.0 of MCP over newline-delimited stdio,
or over HTTP POST with JSON answers (no server-initiated stream, so GET /mcp is 405).

One session at a time, because an instance has one editor (one Blender, one house): over HTTP a
session is an Mcp-Session-Id (from `initialize` until the client's DELETE /mcp, or until it sends
nothing for $MCP_SESSION_TIMEOUT seconds, 600 by default, 0 = never); a second `initialize`
while one is active gets a JSON-RPC error that says so. On stdio the session is the process.
With $EDITOR_ADDR (the live link of the web editor, blender/live.py) every new house is rebuilt
in the open Blender, and a change made there is taken before the next tool changes the house.

The human of the web page is not a second session: its command box (web/gateway.py ->
POST /human, with $HUMAN_TOKEN) works on the house of the active session, with its history,
like a human changing the house in Blender; with no agent session it has a house of its own.
Renders go to WORK_DIR (docker-compose.yml: ./out/mcp/<date-time>/render-NNN/).
"""

import argparse
import base64
import hashlib
import json
import logging
import math
import os
import sys
import hmac
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("REPO_DIR") or os.path.dirname(HERE)
for path in (os.path.join(REPO, "service"), REPO):
    if path not in sys.path:
        sys.path.insert(0, path)

from app import commands, intents, tools  # noqa: E402
from blender import live  # noqa: E402
from blender.environment import layout  # noqa: E402  (pure Python: where the path and trees are)
from blender.interior import layout as interior  # noqa: E402  (pure Python: where the furniture is)
from blender.model import roofs, rules, stairs, terrace  # noqa: E402  (pure Python: the roof of any plan, the rules, the stairs, the terraces)
from blender.model import House, construction, edits, siteplan  # noqa: E402
from blender.model.siteplan import SitePlan  # noqa: E402  (a site of many buildings)
from blender.environment.site_layout import SiteLayout  # noqa: E402
from blender.physics import acoustics, condensation, daylight, energy, energyplus  # noqa: E402
from blender.physics import materials as physics_materials  # noqa: E402
from app.render import Renderer, RenderError  # noqa: E402

VERSION = "1.3.0"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
log = logging.getLogger("mcp")

# The tools (and the structured commands, which are the tools that change the house) are
# described once, in service/app/tools.py.
TOOLS, TOOL = tools.TOOLS, tools.TOOL
#: Seconds without a request after which an MCP session over HTTP is released (0: never), so a
#: client that died without DELETE /mcp does not keep the instance.
SESSION_TIMEOUT = float(os.environ.get("MCP_SESSION_TIMEOUT") or 600)
#: Seconds a change waits for a house another session sent to reach the editor (from_editor).
SETTLE = 5.0
#: The wishes of a sentence that the command box of the web leaves to the agents' tools.
AGENT_ONLY = ("animate", "study", "export", "json")


def g(value):
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


class ToolError(Exception):
    """A tool that cannot do what it was asked: an MCP result with isError, not a protocol error."""


def check_arguments(tool, arguments):
    try:
        tools.check_arguments(tool["inputSchema"], arguments)
    except tools.ArgumentError as problem:
        raise ToolError(str(problem)) from None


class HouseSession:
    """One house of a client, its undo history, and the live editor.

    Every tool that changes the house is a structured command (README section 20) run by the
    executor (app/commands.py): checked, validated, all or nothing, one undo step."""

    def __init__(self, renderer, examples=None, editor=None, parser=None):
        self.renderer = renderer
        self.examples = examples or os.path.join(REPO, "examples")
        # editor: the live.Pusher of the web editor's Blender (blender/live.py), shared by every
        # session; None without $EDITOR_ADDR
        self.editor = editor
        self.parser = parser or intents.RuleParser()  # see intents.Parser: another one plugs in here
        # not through the setter: a new session does not replace the house of the editor; it
        # takes the editor's house before its first change (from_editor). The session holds a
        # site plan (docs/MULTI_BUILDING.md); with one building it is just the house.
        house = House.simple(width=10.0, depth=8.0, floors=1, name="house")
        house.validate()
        self._plan = SitePlan.of(house)
        self.history = commands.History()
        self.lock = threading.Lock()
        # the soft rules (blender/model/rules.py) of the last houses: id -> (house, problems); a
        # house is never changed in place (the executor works on a copy), so its id is its version
        self._checked = {}
        #: the problems the last change added (its warnings)
        self.warnings = []

    @property
    def plan(self):
        """The site plan: every building (one: the house)."""
        return self._plan

    @plan.setter
    def plan(self, value):
        # every change goes through here (execute, undo, redo): the editor follows
        self._plan = value
        if self.editor is not None:
            self.editor.push(value.to_dict())

    @property
    def house(self):
        """The house of the active building (the house, with one building)."""
        return self._plan.house

    @house.setter
    def house(self, value):
        plan = self._plan.shallow()
        plan.building().house = value
        self.plan = plan

    def subject(self, building=None):
        """The house a study, a render or an export is about: the building (default the active
        one) as a house of its own, with the site's climate and its own north."""
        return self._plan.standalone(building)

    def from_editor(self, settle=0.0):
        """Adopt the house of the live editor when it is not the one we sent (the house it opened
        with, or the user changed it in Blender: the add-on panel, Load JSON): one undo step,
        before a tool reads or changes the house. Return True if the house changed.

        ``settle``: first wait (seconds) for a house another session just sent to reach the
        editor; without it, a change right after an agent's tool would not see that tool's house
        (the editor still shows the one before) and would undo it.

        Design decision (reviewed in PR #22, documented in the README, "La casa del editor al
        empezar"): the adoption is a normal ``set_house_json`` command, so it is ONE undo step
        of its own. The first time a session touches the house (page load, first tool), the
        history may already hold that step before the first real change; undoing it goes back
        to the session's previous house. Nothing Blender changed is lost without an undo."""
        if self.editor is None:
            return False
        if settle:
            self.editor.settle(settle)
        theirs = self.editor.pull(mine=self._plan.to_dict())
        if theirs is None:
            return False
        self.editor.adopted(theirs)  # no need to send it back
        try:
            self.execute([{"action": "set_house_json", "house": theirs}])
        except commands.CommandError:
            return False
        return True

    def execute(self, batch, who=""):
        """Run structured commands, all or nothing (app/commands.py); one undo step.
        Return the list of changes; raise CommandError (the house stays) if one is refused.
        ``self.warnings``: the problems of the soft rules (blender/model/rules.py) the change
        added; they never refuse it."""
        plan, changes = commands.execute(self.plan, batch, self.examples)
        self.warnings = []
        if plan is not self.plan:
            before = self.problems()
            # choosing the active building is a selection, not an undo step
            if not all(isinstance(c, dict) and c.get("action") == "set_active_building" for c in
                       ([batch] if isinstance(batch, dict) else batch)):
                self.history.push(self.plan, who + commands.label(batch, self.plan))
            self.plan = plan
            self.warnings = rules.added(before, self.problems())
        return [c for done in changes for c in done]

    def problems(self, plan=None):
        """The soft rules of the site plan (default: the current one; of one building, its
        house's), cached per house: an edit of one building checks only that one again."""
        plan = self.plan if plan is None else plan
        hit = self._checked.get(("plan", id(plan)))
        if hit is not None and hit[0] is plan:
            return hit[1]
        problems = rules.check_site(plan, self._checked)
        self._checked[("plan", id(plan))] = (plan, problems)
        keep = 2 * len(plan.buildings) + 16
        while len(self._checked) > keep:
            self._checked.pop(next(iter(self._checked)))
        return problems

    def check(self, building=None):
        """rules.report of the current site (or of one ``building``), with the summary line."""
        problems = self.problems()
        if building is not None and not self.plan.single:
            b = self.plan.building(building).id
            problems = [p for p in problems if p.building == b or p.other == b]
        return dict(rules.report(self.house, problems), text=rules.summary(problems),
                    es=rules.summary(problems, 1))

    def undo_steps(self, steps=1):
        self.warnings = []
        self.plan, names = self.history.back(self.plan, steps)
        return names

    def redo_steps(self, steps=1):
        self.warnings = []
        self.plan, names = self.history.forward(self.plan, steps)
        return names

    def summary(self, building=None):
        b = self.plan.building(building)
        h = b.house
        rooms = sum(len(f.rooms) for f in h.floors)
        text = "%s x %s m, %d floor(s), %d room(s), %s" % (
            g(h.width), g(h.depth), len(h.floors), rooms, h.style)
        if not self.plan.single:
            text += " (building %s %s of %d)" % (b.id, b.name, len(self.plan.buildings))
        return text

    def call(self, name, arguments):
        tool = TOOL.get(name)
        if tool is None:
            raise KeyError(name)
        check_arguments(tool, arguments)
        with self.lock:
            try:
                self.from_editor(settle=SETTLE)  # the house of the live editor, if it changed
                data = getattr(self, "tool_" + name)(**arguments)
            except commands.CommandError as error:
                raise ToolError(error.text()) from error
            except (ValueError, KeyError, TypeError) as error:  # ValidationError is a ValueError
                raise ToolError(str(error)) from error
            except RenderError as error:
                raise ToolError("the render failed: %s" % error) from error
        image = data.pop("_image", None)
        content = [{"type": "text", "text": json.dumps(data, indent=1)}]
        if image:
            content.append({"type": "image", "mimeType": "image/png", "data": image})
        return {"content": content, "structuredContent": data, "isError": False}

    def command(self, text=None, undo=0, redo=0):
        """The command box of the web (the human): a sentence -> interpret -> execute_commands,
        or undo/redo; the same parser, executor and history as the tools. Never raises for a
        refused or not understood sentence: the answer says why ("error", "question")."""
        with self.lock:
            if text or undo or redo:  # (nothing: only the state, for the undo/redo buttons)
                self.from_editor(settle=SETTLE)
            out = {"text": text or "", "commands": [], "changes": [], "question": None,
                   "error": None, "notes": []}
            lang = intents.language(text or "")
            if text:
                understood = intents.understand(text, self.house, lang=lang, examples=self.examples,
                                                parser=self.parser, plan=self.plan)
                said = understood.to_dict()
                lang = understood.lang
                out.update(commands=said["commands"], question=said["question"],
                           notes=said["other"].get("notes", []))
                undo, redo = understood.undo, understood.redo
                other = said["other"]
                left = [k for k in AGENT_ONLY if other.get(k)]
                if left:
                    out["notes"].append(("Only the agents (MCP tools) do: %s." if lang == 0 else
                                         "Eso lo hacen los agentes (herramientas MCP): %s.")
                                        % ", ".join(left))
                if not (understood.commands or understood.question or undo or redo or left
                        or understood.render or understood.check or understood.buildings):
                    out["error"] = ("I did not understand it. Try: \"add a window to the kitchen\", "
                                    "\"make the house 12 m wide\", \"add 3 trees\"." if lang == 0 else
                                    "No lo he entendido. Prueba: \"añade una ventana a la cocina\", "
                                    "\"casa de 12 x 9\", \"añade 3 árboles\".")
            try:
                if text and understood.commands and not understood.question:
                    out["changes"] = self.execute(understood.commands, who="web: ")
                    out["warnings"] = [p.to_dict() for p in self.warnings]
                if undo:
                    names = self.undo_steps(undo)
                    out["changes"].append("undone: " + ", ".join(names) if names else "")
                    if not names:
                        out["error"] = "there is nothing to undo" if lang == 0 else "no hay nada que deshacer"
                if redo:
                    names = self.redo_steps(redo)
                    out["changes"].append("redone: " + ", ".join(names) if names else "")
                    if not names:
                        out["error"] = "there is nothing to redo" if lang == 0 else "no hay nada que rehacer"
                if text and understood.render and not out["error"]:
                    shot = self.tool_render_house(understood.render, include_image=False,
                                                  interior=understood.interior)
                    out["render"] = {k: shot[k] for k in ("quality", "seconds", "files")}
            except commands.CommandError as error:
                out["error"] = error.text()
            except RenderError as error:
                out["error"] = "the render failed: %s" % error
            out["changes"] = [c for c in out["changes"] if c]
            if text and understood.check:  # "revisa la casa": every problem of the house
                out["check"] = self.check()
                out["check"]["text"] = rules.summary(self.problems(), lang)
            if text and understood.buildings:  # "lista las casas"
                out["buildings"] = self.plan.list()
            out.update(language=("en", "es")[lang], summary=self.summary(),
                       history=self.history.state())
            return out

    def builder(self, batch=None, undo=0, redo=0, since=None, wait=True):
        """The 3D view of the web (web/builder/): what the mouse made, as structured commands
        (the same executor and history as the tools and the command box: validated, all or
        nothing, one undo step named ``web: <action>``), or undo/redo, or nothing (a poll).

        The house of the live editor is taken first (a change made in Blender reaches the
        view). The answer has the canonical house (``house``, ``walls``, ``environment``) and
        its ``version``; with ``since`` equal to that version only ``same: true``. A refused
        batch answers ``error`` (why) and the house as it stays. A poll (``wait`` False) does
        not wait for a tool that is running (a render): ``busy: true``."""
        if not self.lock.acquire(timeout=-1 if wait else 0.3):
            return {"busy": True, "error": None, "changes": []}
        try:
            out = {"changes": [], "error": None}
            try:
                self.from_editor(settle=SETTLE if (batch or undo or redo) else 0)
                if batch:
                    out["changes"] = self.execute(batch, who="web: ")
                    out["warnings"] = [p.to_dict() for p in self.warnings]
                for steps, move, word in ((undo, self.undo_steps, "undo"), (redo, self.redo_steps, "redo")):
                    if steps:
                        names = move(steps)
                        if not names:
                            out["error"] = "there is nothing to %s" % word
                        out["changes"].append("%s: %s" % ({"undo": "undone", "redo": "redone"}[word],
                                                         ", ".join(names)) if names else "")
            except commands.CommandError as error:
                out["error"] = error.text()
            out["changes"] = [c for c in out["changes"] if c]
            out.update(self.view(since))
            return out
        finally:
            self.lock.release()

    def view(self, since=None):
        """The house for the 3D view: its version (a hash of the site's JSON) and, unless the
        client has that version, the house of the active building, its walls and where the
        environment puts the path and the trees (blender/environment/layout.py, the same as in
        Blender). In a site of several buildings (docs/MULTI_BUILDING.md) everything is in the
        active building's coordinates, and ``site`` has the other buildings (their houses once
        per distinct house, ``houses``) and where they stand (x, y, rotation in the site)."""
        plan = self.plan
        version = hashlib.sha1(live.canonical(plan.to_dict()).encode()).hexdigest()[:16]
        data = {"version": version, "history": self.history.state(), "summary": self.summary()}
        if since == version:
            data["same"] = True
            return data
        house = self.house.to_dict()
        if plan.single:
            ground = layout.Layout(self.house)
            env = {"trees": self._trees(ground.trees()),
                   "path": [[round(x, 3), round(y, 3)] for x, y in ground.path],
                   "pad": [round(v, 3) for v in ground.pad], "garden": round(ground.garden, 3)}
        else:
            env = self._site_env(plan)
        # the roof of any plan (straight skeleton, blender/model/roofs.py): the view draws these
        # faces instead of computing a roof itself
        env["roof"] = roofs.geometry(self.house).to_dict()
        data.update(house=house, walls=edits.walls(self.house), environment=env,
                    interior=interior.furnish(self.house).to_dict(),
                    stairs=[p.to_dict() for p in stairs.placed(self.house)],
                    # the soft rules: markers on the offending elements and the list of problems
                    problems=self._view_problems())
        if not plan.single:
            data["site"] = self._site_view(plan)
        return data

    @staticmethod
    def _trees(trees, to=None):
        out = []
        for t in trees:
            x, y, turn = t["x"], t["y"], t["rotation"]
            if to is not None:  # site -> the active building's coordinates
                x, y = to.to_local(x, y)
                turn -= math.radians(float(to.rotation))
            out.append({"kind": t["kind"], "x": round(float(x), 3), "y": round(float(y), 3),
                        "scale": round(float(t["scale"]), 3), "rotation": round(float(turn), 3)})
        return out

    def _site_env(self, plan):
        """The ground of a site in the active building's coordinates: the trees, every path,
        the active building's pad and the others' (turned rectangles)."""
        b = plan.building()
        ground = SiteLayout(plan)
        local = lambda pts: [[round(v, 3) for v in b.to_local(x, y)] for x, y in pts]  # noqa: E731
        mine = layout.Layout(b.house)
        pads = []
        for pad in ground.pads():
            if pad["id"] == b.id:
                continue
            x, y = b.to_local(pad["x"], pad["y"])
            pads.append({"x": round(x, 3), "y": round(y, 3), "width": round(pad["width"], 3),
                         "depth": round(pad["depth"], 3),
                         "rotation": round(math.radians(pad["rotation"] - float(b.rotation)), 4)})
        return {"trees": self._trees(ground.trees(), b), "path": [],
                "paths": [local(p) for p in ground.paths],
                "pad": [round(v, 3) for v in mine.pad], "pads": pads,
                "garden": round(ground.garden, 3)}

    def _site_view(self, plan):
        """The other buildings for the view: each distinct house once (its JSON and roof), and
        per building its id, name, key and placement in the site."""
        houses, out = {}, []
        for b in plan.buildings:
            k = siteplan.key(b.house)
            if b.id != plan.active and k not in houses:
                houses[k] = {"house": b.house.to_dict(), "roof": roofs.geometry(b.house).to_dict()}
            out.append({"id": b.id, "name": b.name, "key": k, "x": round(float(b.x), 4),
                        "y": round(float(b.y), 4), "rotation": round(float(b.rotation), 4),
                        "centre": [round(v, 3) for v in b.centre()]})
        return {"active": plan.active, "name": plan.name, "buildings": out, "houses": houses}

    def _view_problems(self):
        """The problems for the view: of the active building (markers in its coordinates) and the
        ones between it and another building (the marker moved into its coordinates)."""
        if self.plan.single:
            return self.check()
        b = self.plan.building()
        mine = []
        for p in self.problems():
            if p.building != b.id and p.other != b.id:
                continue
            if p.other is not None and p.at is not None:
                p = rules.Problem(**{k: getattr(p, k) for k in p.__dataclass_fields__})
                p.at = b.to_local(*p.at)
            mine.append(p)
        report = self.check()
        report.update(rules.report(self.house, mine))
        return report

    def state(self, changes=None, building=None):
        house = self.plan.building(building).house
        # (of a site: the building as a house of its own, the site's terrain and climate)
        data = {"summary": self.summary(building), "house": self.subject(building).to_dict(),
                "walls": edits.walls(house), "history": self.history.state(),
                "interior": interior.furnish(house).to_dict()}
        if house.stairs:
            data["stairs"] = [p.to_dict() for p in stairs.placed(house)]
        if house.terraces:
            data["terraces"] = [terrace.to_dict(house, p) for p in terrace.placed(house)]
        if not self.plan.single:  # a site of several buildings: which one, and the others
            data["building"] = self.plan.building(building).id
            data["site"] = self.plan.list()
        if changes is not None:
            data["changes"] = changes
            # what the change broke of the soft rules (never refused: check_house lists them all)
            data["warnings"] = [p.to_dict() for p in self.warnings]
            data["problems"] = rules.counts(self.problems())
        return data

    def run(self, batch, render=None):
        """Structured commands on the house (one undo step), then the optional render."""
        data = self.state(self.execute(batch))
        if render:
            shot = self.tool_render_house(render)
            data["render"] = {k: shot[k] for k in ("quality", "seconds", "files")}
            data["_image"] = shot["_image"]
        return data

    def __getattr__(self, name):
        # tool_create_room, tool_add_window... -> the command {"action": "create_room", ...}
        if name.startswith("tool_") and name[5:] in tools.COMMAND_TOOLS:
            action = name[5:]
            return lambda render=None, **arguments: self.run([dict(arguments, action=action)], render)
        raise AttributeError(name)

    def tool_execute_commands(self, commands, render=None):
        data = self.run(commands, render)
        data["commands"] = commands
        return data

    def tool_interpret(self, text):
        return intents.understand(text, self.house, lang=intents.language(text), examples=self.examples,
                                  parser=self.parser, plan=self.plan).to_dict()

    def tool_get_house(self, building=None):
        return self.state(building=building)

    def tool_list_buildings(self):
        return self.plan.list()

    def tool_get_site(self):
        data = {"summary": self.plan.summary(), "site": self.plan.to_dict()}
        if not self.plan.single:
            data["buildings"] = self.plan.list()
        return data

    def tool_check_house(self, house=None, building=None):
        if house is None:
            return dict({"summary": self.summary(building)}, **self.check(building))
        try:
            other = House.from_dict(house)
        except (ValueError, KeyError, TypeError) as error:
            raise ToolError("not a house: %s" % error) from error
        problems = rules.check(other)
        return dict({"summary": "%s (the house given, not the session's)" % other.name},
                    text=rules.summary(problems), **rules.report(other, problems))

    def tool_condensation_study(self, building=None):
        return dict({"summary": self.summary(building)}, **condensation.study(self.subject(building)))

    def tool_daylight_study(self, building=None):
        return dict({"summary": self.summary(building)}, **daylight.study(self.subject(building)))

    def tool_acoustic_study(self, building=None):
        return dict({"summary": self.summary(building)}, **acoustics.study(self.subject(building)))

    def tool_energy_study(self, building=None):
        return dict({"summary": self.summary(building)}, **energy.study(self.subject(building)))

    def tool_get_construction(self, materials=False, building=None):
        data = dict({"summary": self.summary(building)}, **construction.report(self.subject(building)))
        if materials:
            data["materials"] = physics_materials.table()
        return data

    def tool_undo(self, steps=1):
        names = self.undo_steps(steps)
        if not names:
            raise ToolError("there is nothing to undo")
        return self.state(["undone: " + ", ".join(names)])

    def tool_redo(self, steps=1):
        names = self.redo_steps(steps)
        if not names:
            raise ToolError("there is nothing to redo")
        return self.state(["redone: " + ", ".join(names)])

    def _model_json(self, building=None, site=False):
        """What Blender builds: the house of a building (alone), or with ``site`` the whole
        site with that building as the active one (build_house.py takes both)."""
        if site and not self.plan.single:
            plan = self.plan.shallow()
            plan.active = plan.building(building).id
            return plan.to_json()
        return self.subject(building).to_json()

    def tool_render_house(self, quality="draft", include_image=True, interior=False, building=None,
                          site=False):
        result = self.renderer.render(self._model_json(building, site), quality, interior=bool(interior))
        files = {k: result[k] for k in ("png", "json", "blend", "glb") if result.get(k)}
        data = {"summary": self.summary(building) if not (site and not self.plan.single)
                else self.plan.summary(), "quality": quality,
                "seconds": round(result["seconds"], 1), "files": files}
        if include_image:
            with open(result["png"], "rb") as handle:
                data["_image"] = base64.b64encode(handle.read()).decode()
        return data

    def tool_animate_house(self, quality="draft", speed=1, evening=True, building=None, site=False):
        if not 0.5 <= float(speed) <= 4:
            raise ToolError("speed must be 0.5-4")
        result = self.renderer.animate(self._model_json(building, site), quality, speed=float(speed),
                                       evening=bool(evening))
        return {"summary": self.summary(building), "quality": quality,
                "seconds": round(result["seconds"], 1), "frames": int(result["frames"]),
                "fps": int(result["fps"]), "files": {"mp4": result["mp4"], "json": result["json"]}}

    def tool_export_energyplus(self, run=False, building=None):
        with self.renderer.lock:
            self.renderer.count += 1
            folder = os.path.join(self.renderer.work, "energyplus-%03d" % self.renderer.count)
        house = self.subject(building)
        data = {"summary": self.summary(building), "zone": energy.study(house)["zone"], "run": None}
        if run:
            if not energyplus.available():
                raise ToolError("EnergyPlus is not installed here: docker compose --profile energyplus "
                                "run --rm energyplus python3 -m blender.physics.energyplus house.json --run")
            try:
                result = energyplus.run(house, folder)
            except RuntimeError as error:
                raise ToolError(str(error)) from error
            data["files"] = result.pop("files")
            data["run"] = result
        else:
            data["files"] = energyplus.export(house, folder)
        return data

    def tool_export_house(self, formats=("json", "blend", "glb"), building=None):
        formats = list(dict.fromkeys(formats)) or ["json"]
        if formats == ["json"]:
            with self.renderer.lock:
                self.renderer.count += 1
                run = os.path.join(self.renderer.work, "export-%03d" % self.renderer.count)
            os.makedirs(run, exist_ok=True)
            path = os.path.join(run, "house.json")
            with open(path, "w", encoding="utf-8") as handle:  # (a site: the whole site plan)
                handle.write(self.plan.to_json() if building is None else self.subject(building).to_json())
            return {"summary": self.summary(building), "files": {"json": path}}
        data = self.tool_render_house("draft", include_image=False, building=building,
                                      site=building is None)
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
                                  "headless Blender. Change it with the tools (create_house, "
                                  "create_room, add_window...) or with execute_commands (several "
                                  "structured commands, all or nothing); interpret shows what a "
                                  "sentence means as commands; undo/redo; render_house gives the "
                                  "PNG and the files. When the web editor runs, a human sees each "
                                  "change in Blender and can change the house there: the next "
                                  "tool starts from that house."}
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
    """Streamable HTTP (MCP 2025-03-26 and later) with JSON answers only; one session at a time.

    POST /human is the command box of the web page (web/gateway.py), not MCP: a JSON object
    {"text"} or {"undo": n} or {"redo": n} with the header X-Human-Token = $HUMAN_TOKEN, run by
    HouseSession.command on the house of the active session (or the house of the humans)."""

    server_version = "blender-architecture-mcp"
    protocol_version = "HTTP/1.1"
    make_house = None
    sessions = {}  # Mcp-Session-Id -> HouseSession: at most one
    seen = {}  # Mcp-Session-Id -> time.monotonic() of its last request (or of its end)
    busy = {}  # Mcp-Session-Id -> requests running now (a long render is not idle)
    human = None  # the HouseSession of the web when no agent has a session
    human_token = os.environ.get("HUMAN_TOKEN", "")
    timeout = SESSION_TIMEOUT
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
        """Only /mcp (and /human), and no page of another site (DNS rebinding): Origin must be local."""
        if urlsplit(self.path).path not in ("/mcp", "/human"):
            self.reply(404, error(None, -32600, "the endpoint is /mcp"))
            return False
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).hostname not in ("localhost", "127.0.0.1", "::1"):
            self.reply(403, error(None, -32600, "origin not allowed"))
            return False
        return True

    @classmethod
    def expire(cls, now=None):
        """Forget the sessions idle for longer than the timeout (the caller holds the lock)."""
        if cls.timeout <= 0:
            return
        now = time.monotonic() if now is None else now
        for sid in [s for s in cls.sessions if not cls.busy.get(s)
                    and now - cls.seen.get(s, now) > cls.timeout]:
            log.info("MCP session %s… released after %.0f s without a request", sid[:8], now - cls.seen[sid])
            cls.end(sid)

    @classmethod
    def end(cls, sid):
        cls.seen.pop(sid, None)
        cls.busy.pop(sid, None)
        return cls.sessions.pop(sid, None)

    @classmethod
    def refusal(cls, now=None):
        """The text of the error for a second session, or None when a new one can start."""
        if not cls.sessions:
            return None
        sid = next(iter(cls.sessions))
        idle = (time.monotonic() if now is None else now) - cls.seen.get(sid, 0)
        timeout = ("after %d s without a request (MCP_SESSION_TIMEOUT)" % cls.timeout
                   if cls.timeout > 0 else "never by itself (MCP_SESSION_TIMEOUT=0)")
        return ("blender-architecture: one MCP session per instance, and another session is "
                "active (%s, idle for %d s). The instance has one editor (one Blender, one house) "
                "that the session changes. It is released when that client closes its session "
                "(DELETE /mcp) or %s. Try again later, or use another instance."
                % ("busy now" if cls.busy.get(sid) else "not busy", max(0, idle), timeout))

    def do_GET(self):
        if self.allowed():
            self.reply(405, headers=[("Allow", "POST, DELETE")])

    def do_DELETE(self):
        if self.allowed():
            with self.lock:
                gone = self.end(self.headers.get("Mcp-Session-Id", ""))
            self.reply(204 if gone else 404)

    def read_body(self):
        try:
            return True, json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        except ValueError:
            return False, None

    def do_POST(self):
        if not self.allowed():
            return
        ok, body = self.read_body()
        if not ok:
            return self.reply(400, error(None, -32700, "parse error"))
        if urlsplit(self.path).path == "/human":
            return self.do_human(body)
        messages = body if isinstance(body, list) else [body]
        starts = any(isinstance(m, dict) and m.get("method") == "initialize" for m in messages)
        sid = self.headers.get("Mcp-Session-Id")
        headers = []
        with self.lock:
            self.expire()
            if starts:
                refused = self.refusal()
                if refused:
                    log.info("a second MCP session refused")
                    first = next((m for m in messages if isinstance(m, dict)
                                  and m.get("method") == "initialize"), {})
                    return self.reply(200, error(first.get("id"), -32000, refused))
                sid = uuid.uuid4().hex
                self.sessions[sid] = self.make_house()
                self.seen[sid] = time.monotonic()
                headers.append(("Mcp-Session-Id", sid))
            elif not sid:
                return self.reply(400, error(None, -32600, "Mcp-Session-Id header required"))
            house = self.sessions.get(sid)
            if house is not None:
                self.busy[sid] = self.busy.get(sid, 0) + 1
        if house is None:
            return self.reply(404, error(None, -32600, "unknown session (closed, or released after "
                                                        "%d s without a request)" % self.timeout))
        try:
            out = answer(house, body)
        finally:
            with self.lock:
                if sid in self.sessions:
                    self.busy[sid] -= 1
                    self.seen[sid] = time.monotonic()
        if out is None:
            return self.reply(202, headers=headers)
        self.reply(200, out, headers)

    def do_human(self, body):
        """The command box of the web page on the house of the instance (see the class)."""
        token = self.headers.get("X-Human-Token", "")
        if not self.human_token or not hmac.compare_digest(token.encode(), self.human_token.encode()):
            return self.reply(403, {"error": "the command box needs $HUMAN_TOKEN (web/gateway.py sends it)"})
        if not isinstance(body, dict):
            return self.reply(400, {"error": "a JSON object: {\"text\"} or {\"undo\": 1} or {\"redo\": 1}"})
        builder = body.get("builder")  # the 3D view: {"builder": {"commands", "undo", "redo", "since"}}
        if builder is not None:
            return self.do_builder(builder)
        text = body.get("text")
        try:
            undo, redo = int(body.get("undo") or 0), int(body.get("redo") or 0)
        except (TypeError, ValueError):
            return self.reply(400, {"error": "undo and redo are numbers of steps"})
        if text is not None and (not isinstance(text, str) or len(text) > 2000):
            return self.reply(400, {"error": "text is a sentence (2000 characters at most)"})
        house, sid = self.active()
        out = house.command((text or "").strip() or None, undo=max(0, undo), redo=max(0, redo))
        out["agent"] = sid is not None  # the house of an agent's session, or the humans' own
        self.reply(200, out)

    def active(self):
        """(HouseSession, session id or None): the house of the active agent session, else the
        humans' own house."""
        with self.lock:
            self.expire()
            sid = next(iter(self.sessions), None)
            if sid is not None:
                return self.sessions[sid], sid
            cls = type(self)
            if cls.human is None:
                cls.human = self.make_house()
            return cls.human, None

    def do_builder(self, body):
        """The 3D view of the web page (web/builder/): HouseSession.builder on the active house."""
        if not isinstance(body, dict):
            return self.reply(400, {"error": "builder is an object: commands, undo, redo, since"})
        batch, since = body.get("commands"), body.get("since")
        if batch is not None and (not isinstance(batch, list) or len(batch) > 50):
            return self.reply(400, {"error": "commands is a list of structured commands (50 at most)"})
        try:
            undo, redo = int(body.get("undo") or 0), int(body.get("redo") or 0)
        except (TypeError, ValueError):
            return self.reply(400, {"error": "undo and redo are numbers of steps"})
        if since is not None and not isinstance(since, str):
            return self.reply(400, {"error": "since is a version string"})
        house, sid = self.active()
        changing = bool(batch) or undo > 0 or redo > 0
        out = house.builder(batch or None, undo=max(0, undo), redo=max(0, redo), since=since,
                            wait=changing)
        out["agent"] = sid is not None
        self.reply(200, out)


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
    # $EDITOR_ADDR (docker-compose.yml, the Celaut service): the Blender of the web editor
    # follows the house of the tools
    editor = live.Pusher.from_env()

    def make_house():
        return HouseSession(renderer, examples, editor)

    if not args.http:
        log.info("MCP on stdio; renders in %s", renderer.work)
        return serve_stdio(make_house)
    host, _, port = args.http.rpartition(":")
    Handler.make_house = staticmethod(make_house)
    server = ThreadingHTTPServer((host or "0.0.0.0", int(port)), Handler)
    server.daemon_threads = True
    log.info("MCP on http://%s:%s/mcp (one session; released after %s s idle); renders in %s; "
             "command box of the web %s", host or "0.0.0.0", port, g(SESSION_TIMEOUT) if SESSION_TIMEOUT > 0
             else "never", renderer.work, "on (/human)" if Handler.human_token else "off (no HUMAN_TOKEN)")
    server.serve_forever()


if __name__ == "__main__":
    main()
