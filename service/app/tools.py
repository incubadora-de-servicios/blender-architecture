"""The tools of the house (README sections 17 and 18): one list, two users.

The MCP server (mcp/server.py) lists them to its clients, and the structured commands of the
natural language (README section 20, app/commands.py) are the tools that change the house:
a command is ``{"action": <tool name>, <tool arguments>...}``, and its JSON Schema is the
input schema of the tool (``COMMAND_SCHEMAS``), not a second list.
"""

from blender.interior import catalogue
from blender.interior import edits as interior_edits
from blender.model import construction, edits, program, rules, siteplan, stairs, terrace
from blender.physics import materials

from .render import ANIMATION, QUALITY

#: Changes that undo can take back (and redo bring again).
HISTORY = 20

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
    "style": {"type": "string", "enum": ["cottage", "medieval", "modern", "fantasy", "scandinavian"],
              "description": "cottage / medieval: stone; modern: plaster, plain windows; fantasy: "
                             "pastel render, blue tiles, red door, teal frames, a steep roof "
                             "(at least 50 degrees). The furniture follows the style (medieval: "
                             "dark oak, benches at the table; modern: white lacquer, slim metal legs; "
                             "fantasy: its palette; scandinavian: birch, white paint, grey wool, "
                             "open-backed chairs); same sizes, same layout, one undo step. "
                             "scandinavian: Falu red walls, white frames, black tiles, plain gables."},
    "stone_walls": {"type": "boolean"},
    "trees": {"type": "integer", "description": "Trees around the house (0 to 60)."},
    "seed": {"type": "integer", "description": "Seed of the environment (another layout)."},
    "add_windows": {"type": "integer", "description": "Windows to add on the largest free walls."},
    "remove_windows": {"type": "integer", "description": "Windows to remove."},
    "layout": {"type": "array", "minItems": 1, "maxItems": 10,
               "items": {"type": "string", "enum": list(program.KINDS)},
               "description": "Lay out a one-floor house again from its rooms, e.g. [\"bedroom\", "
                              "\"bedroom\", \"living\", \"kitchen\"]: a day band on the south "
                              "(the living room at its east end, the entrance in it), a night band "
                              "on the north (a hall between them when the living room cannot reach "
                              "every night room), sizes from the usual area of each kind, interior "
                              "doors so every room is reached, a window per room (or windows)."},
    "windows": {"type": "integer", "minimum": 0, "maximum": 30,
                "description": "Exactly this many windows in the house, the bedrooms first, then "
                               "the living room, office, dining room, kitchen, bathroom."},
    "name": {"type": "string", "description": "Name of the house: letters, digits, _ or -."},
    "language": {"type": "string", "enum": list(edits.LANGUAGES),
                 "description": "Language of the room names that rooms / bedrooms make "
                                "(default en: living, kitchen, bedroom_1...)."},
}
STEPS = {"type": "integer", "minimum": 1, "default": 1,
         "description": "How many changes (the history keeps the last %d)." % HISTORY}
HOUSE_OUT = {"type": "object", "properties": {
    "summary": {"type": "string"}, "changes": {"type": "array", "items": {"type": "string"}},
    "history": {"type": "object", "description": "undo / redo: how many changes each can take "
                                                 "back, and the last one."},
    "house": {"type": "object"},
    "walls": {"type": "array", "items": {"type": "object"},
              "description": "The walls (derived from the rooms): id, level, exterior, rooms, "
                             "length, start, end and how many windows and doors they have."},
    "interior": {"type": "object", "description": "The furniture where it stands (blender/"
                                                  "interior/layout.py): per room its kind, auto "
                                                  "(the automatic layout) or its own list, the "
                                                  "pieces (id, type, centre x / y in the house, "
                                                  "rotation, size) and what did not fit."},
    "stairs": {"type": "array", "items": {"type": "object"},
               "description": "The stairs where they stand (blender/model/stairs.py): id, type, "
                              "room, levels, the room of the floor above their opening is in, "
                              "their rules (risers, riser, going, 2R+T...), footprint, free "
                              "space and opening (world x, y) and its area."},
    "terraces": {"type": "array", "items": {"type": "object"},
                 "description": "The terraces where they are (blender/model/terrace.py): the "
                                "model, rect [x0, y0, x1, y1], the top of the deck, railing, how "
                                "many metres lean on a wall (touching) and the doors onto it; "
                                "legs (side, rect, floor) when it turns a corner; steps_down "
                                "(side, at, width, risers, riser, tread, foot, door) when it has "
                                "steps."},
    "render": {"type": "object", "description": "With render: quality, seconds and files."},
    "warnings": {"type": "array", "items": {"type": "object"},
                 "description": "After a change: the problems of the soft rules (check_house) it "
                                "added. They never refuse a change; the hard rules do."},
    "problems": {"type": "object", "description": "After a change: how many problems the house has "
                                                  "now, per severity (error, warning, info)."}},
    "required": ["summary", "house", "walls"]}
FILES_OUT = {"type": "object", "properties": {
    "summary": {"type": "string"}, "quality": {"type": "string"}, "seconds": {"type": "number"},
    "files": {"type": "object", "additionalProperties": {"type": "string"}}},
    "required": ["summary", "files"]}

ANIMATION_OUT = {"type": "object", "properties": {
    "summary": {"type": "string"}, "quality": {"type": "string"}, "seconds": {"type": "number"},
    "frames": {"type": "integer"}, "fps": {"type": "integer"},
    "files": {"type": "object", "additionalProperties": {"type": "string"}}},
    "required": ["summary", "files", "frames", "fps"]}

TOOLS = [
    {"name": "get_house", "title": "Get the house",
     "description": "The current house: a summary and its JSON model (mcp/schemas/house_schema.json).",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": HOUSE_OUT, "annotations": {"readOnlyHint": True}},
    {"name": "check_house", "title": "Check the house (architectural rules)",
     "description": "What is wrong with the house, and where (README section 21; "
                    "blender/model/rules.py). Hard rules refuse an edit (rooms overlapping, "
                    "openings off their wall or overlapping, stairs that do not fit...): a kept "
                    "house never breaks them; a house given here that does gets an 'invalid' "
                    "error. Soft rules only warn: " + "; ".join(
                        "%s (%s): %s" % (code, sev, what) for code, (sev, what) in rules.RULES.items()
                        if code != "invalid") + ". Each problem has code, severity, message "
                    "(English), es (Spanish), and where: level, room, wall, opening {kind, index "
                    "in floors[].doors / windows}, stair, at [x, y] (world), value and limit. "
                    "house: check this house JSON instead of the session's (nothing changes).",
     "inputSchema": {"type": "object", "properties": {"house": {"type": "object"}},
                     "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "summary": {"type": "string"}, "ok": {"type": "boolean"}, "text": {"type": "string"},
         "counts": {"type": "object"}, "problems": {"type": "array", "items": {"type": "object"}}},
         "required": ["summary", "ok", "counts", "problems"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "get_construction", "title": "Get the construction",
     "description": "What the house is made of: the layers of each element (exterior and "
                    "interior walls, roof, ground floor, floors between storeys) with their "
                    "thermal resistance and U value (CTE DA DB-HE/1), the windows (Uw by ISO "
                    "10077-1, g), the doors and the site (CTE climate zone). explicit false: "
                    "the house has no construction yet and these are the defaults of its style. "
                    "materials lists the material library (lambda, density, heat capacity, mu).",
     "inputSchema": {"type": "object", "properties": {
         "materials": {"type": "boolean", "default": False}}, "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "summary": {"type": "string"}, "explicit": {"type": "boolean"},
         "elements": {"type": "object"}, "window": {"type": "object"},
         "door_u": {"type": "number"}, "site": {"type": "object"},
         "materials": {"type": "object"}},
         "required": ["summary", "elements", "window", "site"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "energy_study", "title": "Energy study (CTE DB-HE)",
     "description": "An estimate of the energy of the house by the monthly method of UNE-EN ISO "
                    "13790 with the CTE reference climate of its zone (set_site): heat transfer "
                    "of the envelope (U A of each element + thermal bridges), ventilation (DB-HS 3) "
                    "and infiltration (n50), monthly heating and cooling demand with the operating "
                    "conditions and internal gains of DB-HE Anejo D, and the CTE DB-HE checks: U "
                    "limits, K, q_sol;jul and n50, with pass / fail. Not a certified CTE tool.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "summary": {"type": "string"}, "zone": {"type": "string"},
         "heating_kwh_m2": {"type": "number"}, "cooling_kwh_m2": {"type": "number"},
         "heating_kwh": {"type": "number"}, "cooling_kwh": {"type": "number"},
         "h_tr": {"type": "number"}, "h_ve": {"type": "number"}, "h_breakdown": {"type": "object"},
         "monthly": {"type": "array", "items": {"type": "object"}},
         "checks": {"type": "array", "items": {"type": "object"}}},
         "required": ["summary", "zone", "heating_kwh_m2", "cooling_kwh_m2", "monthly", "checks"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "condensation_study", "title": "Condensation study (CTE DA DB-HE/2)",
     "description": "The condensation risk of the envelope in the climate zone of the house: "
                    "surface condensation (f_Rsi = 1 - 0.25 U against f_Rsi,min of DA DB-HE/2 "
                    "table 1) of the walls, roof and ground floor, and interstitial condensation "
                    "by the Glaser method (temperatures by thermal resistance, vapour pressures "
                    "by Sd = e mu of each layer) in January and month by month (UNE-EN ISO 13788 "
                    "balance: where water gathers, how much, and whether it dries out). Inside "
                    "20 C and 55 %. Not a certified tool; no thermal bridges.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "summary": {"type": "string"}, "zone": {"type": "string"},
         "surface": {"type": "array", "items": {"type": "object"}},
         "interstitial": {"type": "object"},
         "checks": {"type": "array", "items": {"type": "object"}}},
         "required": ["summary", "zone", "surface", "interstitial", "checks"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "daylight_study", "title": "Daylight study",
     "description": "The natural light of every room: its average daylight factor under an "
                    "overcast sky (BRE 209 / BS 8206-2 formula: glazed area, light transmittance "
                    "of the glazing, visible sky angle with the obstructions of the site "
                    "(set_site obstruction), area and mean reflectance of the room surfaces), "
                    "against the usual minimums: kitchens 2 %, living rooms 1.5 %, bedrooms 1 %. "
                    "An estimate, not a simulation.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "summary": {"type": "string"}, "transmittance": {"type": "number"},
         "theta": {"type": "number"}, "rooms": {"type": "array", "items": {"type": "object"}},
         "checks": {"type": "array", "items": {"type": "object"}}},
         "required": ["summary", "rooms", "checks"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "acoustic_study", "title": "Acoustic study (CTE DB-HR)",
     "description": "An estimate of the acoustics of the house with CTE DB-HR as the reference: "
                    "airborne sound insulation R_A of each element (mass law of DB-HR + the "
                    "mass-spring-mass correction of UNE-EN ISO 12354-1 for double leaves), the "
                    "facade and roof insulation D2m,nT,Atr of every room against DB-HR table 2.1 "
                    "for the outdoor noise Ld of the site (set_site ld, default 60 dBA), the "
                    "interior walls against R_A >= 33 dBA, and the reverberation time of every "
                    "room (Sabine, empty). Not a certified DB-HR tool.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "summary": {"type": "string"}, "ld": {"type": "number"}, "elements": {"type": "object"},
         "rooms": {"type": "array", "items": {"type": "object"}},
         "checks": {"type": "array", "items": {"type": "object"}}},
         "required": ["summary", "ld", "elements", "rooms", "checks"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "create_house", "title": "Create a house",
     "description": "Start a new house: 10 x 8 m with one floor, or an example, then apply the "
                    "optional changes. The old house can come back with undo.",
     "inputSchema": {"type": "object", "properties": dict(
         {"example": {"type": "string", "enum": edits.EXAMPLES}}, **CHANGES),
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
    {"name": "undo", "title": "Undo",
     "description": "Undo the last change of the house (a batch of execute_commands is one "
                    "change), or the last steps changes. redo brings them back.",
     "inputSchema": {"type": "object", "properties": {"steps": STEPS},
                     "additionalProperties": False},
     "outputSchema": HOUSE_OUT},
    {"name": "redo", "title": "Redo",
     "description": "Redo what undo took back (a new change forgets it).",
     "inputSchema": {"type": "object", "properties": {"steps": STEPS},
                     "additionalProperties": False},
     "outputSchema": HOUSE_OUT},
    {"name": "render_house", "title": "Render the house",
     "description": "Build the house in headless Blender and render it with Cycles on the CPU. "
                    "draft: 640x480, 8 samples (seconds); normal: 1024x768, 24; high: 1600x1200, 64. "
                    "Writes house.png, house.json, house.blend and house.glb; returns their paths "
                    "and the PNG.",
     "inputSchema": {"type": "object", "properties": {
         "quality": {"type": "string", "enum": list(QUALITY), "default": "draft"},
         "include_image": {"type": "boolean", "default": True},
         "interior": {"type": "boolean", "default": False,
                      "description": "A cutaway to see inside: no roof and no upper floors "
                                     "(the ground floor and its furniture), the camera higher."}},
         "additionalProperties": False},
     "outputSchema": FILES_OUT},
    {"name": "animate_house", "title": "Animate the construction",
     "description": "Render the construction of the house (README section 16) as an MP4 video: "
                    "foundations, walls course by course (stone by stone with stone walls), "
                    "windows, doors, the roof tiled from the eaves up, then the garden grows on "
                    "the bare earth and (evening, default true) the sun sets and the windows "
                    "light up. Cycles on the CPU; draft: 480x360, 4 samples, 24 fps (180-250 "
                    "frames, about 1.5 min on 8 CPUs); normal: 640x480, 8; high: 960x720, "
                    "16. speed 2 = half the frames. Writes house.mp4 and house.json.",
     "inputSchema": {"type": "object", "properties": {
         "quality": {"type": "string", "enum": list(ANIMATION), "default": "draft"},
         "speed": {"type": "number", "minimum": 0.5, "maximum": 4, "default": 1},
         "evening": {"type": "boolean", "default": True}},
         "additionalProperties": False},
     "outputSchema": ANIMATION_OUT},
    {"name": "export_energyplus", "title": "Export to EnergyPlus",
     "description": "Write the house as an EnergyPlus model (house.idf: one zone, the "
                    "constructions of its assemblies, windows, the thermostat and internal gains "
                    "of CTE DB-HE Anejo D, ideal loads) and, when the CTE climate files are here "
                    "(CTE_CLIMATE_DIR), the EPW of its climate zone. run: also simulate it when "
                    "EnergyPlus is installed (compose profile energyplus) and compare the annual "
                    "demand with energy_study.",
     "inputSchema": {"type": "object", "properties": {"run": {"type": "boolean", "default": False}},
                     "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "summary": {"type": "string"}, "zone": {"type": "string"},
         "files": {"type": "object", "additionalProperties": {"type": "string"}},
         "run": {"type": ["object", "null"]}},
         "required": ["summary", "files"]}},
    {"name": "export_house", "title": "Export the house",
     "description": "Write the house as files: json (no Blender), blend (Blender scene) and glb "
                    "(binary glTF). blend and glb come from a draft render.",
     "inputSchema": {"type": "object", "properties": {"formats": {
         "type": "array", "items": {"type": "string", "enum": ["json", "blend", "glb"]},
         "default": ["json", "blend", "glb"]}}, "additionalProperties": False},
     "outputSchema": FILES_OUT},
]
# -- the tools of README section 18: rooms, walls, openings, roof, environment ----------------
# They call blender.model.edits (the same functions as the sentences of app/intents.py) through
# the executor of the commands (app/commands.py): the change is kept only if House.validate()
# passes, and undo goes back.

LEVEL = {"type": "integer", "minimum": 0, "description": "Floor level (0 = ground floor)."}
ROOM = {"type": "string", "description": "Room name (see house.floors[].rooms)."}
WALL = {"type": "string", "description": "Wall id, such as L0_living:south (see walls)."}
POSITION = dict(NUMBER, minimum=0, maximum=1,
                description="Along the wall: 0 = its start, 1 = its end (default: the middle "
                            "of its largest free part).")
RENDER = {"type": "string", "enum": list(QUALITY),
          "description": "Render the house after the change (as render_house) and return the PNG."}
ROTATION = {"type": "number",
            "description": "Degrees counter-clockwise: 0 its front faces north (+y), 90 west, "
                           "180 south, 270 east; any angle (a piece against an angled wall of a "
                           "polygon room takes the angle of that wall: see interior)."}
ITEM = {"type": "string", "description": "A piece: its id (bed, counter_2: see interior) or "
                                         "its type (sofa)."}


def _tool(name, title, description, properties, required=()):
    properties = dict(properties, render=RENDER)
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return {"name": name, "title": title, "description": description, "inputSchema": schema,
            "outputSchema": HOUSE_OUT}


POINT = {"type": "array", "items": NUMBER, "minItems": 2, "maxItems": 2, "description": "[x, y], metres."}
POINTS = {"type": "array", "items": POINT, "minItems": 3, "maxItems": 40,
          "description": "Corners [[x, y], ...] of a room of any shape (straight walls, any angle; "
                         "instead of x, y, width, depth). A rectangle is stored as one."}
ROOF_TYPE = {"type": "string", "enum": ["gable", "hip", "flat"],
             "description": "gable: two slopes per wing, gables at the ends; hip: every eave slopes; flat."}
ELEMENT = {"type": "string", "enum": list(construction.ELEMENTS),
           "description": "exterior_wall (default), interior_wall, roof, ground_floor or "
                          "intermediate_floor."}
LAYERS = {"type": "array", "minItems": 1, "maxItems": construction.MAX_LAYERS,
          "description": "From the outside (or below) to the inside (or above).",
          "items": {"type": "object", "properties": {
              "material": {"type": "string", "enum": list(materials.MATERIALS) + [materials.AIR_GAP]},
              "thickness": dict(NUMBER, description="Metres (0.001 to 1).")},
              "required": ["material", "thickness"], "additionalProperties": False}}
INSULATIONS = [k for k, m in materials.MATERIALS.items() if m.group == "insulation"]
STRUCTURES = [k for k, m in materials.MATERIALS.items() if m.group not in ("insulation", "membrane")]
ROOF = {"pitch": dict(NUMBER, description="Degrees, 10 to 60."),
        "overhang": dict(NUMBER, description="Metres past the walls, 0 to 2."),
        "thickness": dict(NUMBER, description="Metres, 0.05 to 0.5."),
        "ridge_axis": {"type": "string", "enum": ["auto", "x", "y"],
                       "description": "auto: along the longer side of the house."}}
MODEL_TOOLS = [
    _tool("delete_house", "Delete the house",
          "Throw the house away and start again from the default one (10 x 8 m, one floor). "
          "undo brings it back.", {}),
    # rooms
    _tool("create_room", "Create a room",
          "A new rectangular room, or with points a room of any shape with straight walls at any "
          "angle (its corners [[x, y], ...]). Without x and y it is built on to the east side of its floor. "
          "The footprint of the house grows to hold it; the new room must not overlap another. "
          "A room west or south of the house (x or y < 0) moves the whole house east / north so "
          "that it starts at (0, 0) again.",
          {"name": dict(ROOM, description="Name: a letter, then letters, digits, _ or - "
                                          "(default room_N)."),
           "level": LEVEL, "x": dict(NUMBER, description="West side, metres (< 0: the house moves east)."),
           "y": dict(NUMBER, description="South side, metres (< 0: the house moves north)."),
           "width": dict(NUMBER, description="Along X, metres (1.5 to 40, default 4)."),
           "depth": dict(NUMBER, description="Along Y, metres (1.5 to 40, default 3)."),
           "side": {"type": "string", "enum": list(edits.SIDES),
                    "description": "Without x and y: the side of the floor it is built on to "
                                   "(default east). south / west move the house to make room."},
           "points": POINTS}),
    _tool("delete_room", "Delete a room",
          "Remove a room (not the last one of its floor), with the doors and windows of the walls "
          "that go with it.", {"name": ROOM, "level": LEVEL}, ["name"]),
    _tool("resize_room", "Resize a room",
          "New width and/or depth (or width_delta / depth_delta metres more, - for less); the "
          "south-west corner stays. Doors and windows keep their place. push: the rooms east "
          "(width) or north (depth) of it move with its wall instead of being in the way.",
          {"name": ROOM, "level": LEVEL, "width": NUMBER, "depth": NUMBER,
           "width_delta": NUMBER, "depth_delta": NUMBER,
           "push": {"type": "boolean", "default": False}}, ["name"]),
    _tool("move_room", "Move a room",
          "Move a room to (x, y) or by (dx, dy) metres. Doors and windows go with its walls. "
          "West or south of (0, 0), the whole house moves so that it starts at (0, 0) again.",
          {"name": ROOM, "level": LEVEL, "x": NUMBER, "y": NUMBER, "dx": NUMBER, "dy": NUMBER,
           "side": {"type": "string", "enum": list(edits.SIDES),
                    "description": "Instead of x / y: to that side of the house, the end of its row "
                                   "of rooms (the others slide over; its windows and outside door "
                                   "go with it, interior doors are made again)."}},
          ["name"]),
    _tool("scale_room", "Scale a room",
          "Make a room's area factor times as large (1.2: 20 % larger, 0.9: 10 % smaller) by "
          "moving one of its walls, the one that changes the other rooms least: the rooms beyond "
          "it move, the rooms across its line stretch by as much, so a rectangular house stays "
          "rectangular. Ties: its shorter side grows, then north, east, west, south.",
          {"name": ROOM, "level": LEVEL,
           "factor": dict(NUMBER, minimum=0.5, maximum=2.0, description="Area ratio, 0.5 to 2.")},
          ["name", "factor"]),
    # walls
    _tool("create_wall", "Create a wall",
          "A wall across a room, at x (it runs south-north) or at y (west-east), or along the "
          "straight line through start and end (any angle): the room is split in two and the part "
          "east / north of the wall (with start/end: on the right of start -> end) is a new room.",
          {"room": ROOM, "level": LEVEL, "x": NUMBER, "y": NUMBER, "start": POINT, "end": POINT,
           "name": dict(ROOM, description="Name of the new room (default <room>_2).")}, ["room"]),
    _tool("modify_wall", "Modify a wall",
          "offset: move the wall that many metres (+ = east for a south-north wall, north for a "
          "west-east one); the rooms on both sides follow. thickness (0.1 to 0.6 m) and height "
          "(2.4 to 4.5 m) are the ones of the whole floor of the wall.",
          {"wall": WALL, "offset": NUMBER, "thickness": NUMBER, "height": NUMBER}, ["wall"]),
    _tool("delete_wall", "Delete a wall",
          "Remove an interior wall: its two rooms become one (they must make a rectangle). "
          "Exterior walls close the house: move them, or delete their room.",
          {"wall": WALL}, ["wall"]),
    # openings
    _tool("add_window", "Add a window",
          "A window on a wall, or on the exterior walls of a room (default: the largest free "
          "part of an exterior wall). count: that many, one after the other.",
          {"wall": WALL, "room": dict(ROOM, description="Instead of wall: a room (its exterior "
                                                         "walls)."),
           "level": LEVEL, "position": POSITION, "width": NUMBER, "height": NUMBER,
           "sill": dict(NUMBER, description="Height of its bottom above the floor, metres."),
           "size": {"type": "string", "enum": list(edits.WINDOW_SIZES),
                    "description": "Instead of width and height: %s." % ", ".join(
                        "%s %g x %g m" % (k, w, h) for k, (w, h) in edits.WINDOW_SIZES.items())},
           "count": {"type": "integer", "minimum": 1, "maximum": 12, "default": 1}}),
    _tool("remove_window", "Remove a window",
          "The window of the wall nearest to position, or the last one of a room (default: the "
          "last window of the house). count: that many.",
          {"wall": WALL, "room": ROOM, "level": LEVEL, "position": POSITION,
           "count": {"type": "integer", "minimum": 1, "maximum": 12, "default": 1}}),
    _tool("add_door", "Add a door",
          "A door on a wall (default: the largest free part of an exterior wall of the ground "
          "floor), or of a room (outside if it has an exterior wall, else to a neighbour). On "
          "an interior wall it joins two rooms.",
          {"wall": WALL, "room": dict(ROOM, description="Instead of wall: a room."),
           "level": LEVEL, "position": POSITION, "width": NUMBER, "height": NUMBER}),
    _tool("remove_door", "Remove a door",
          "The door of the wall nearest to position, or the last one of a room (default: the "
          "last door of the house).",
          {"wall": WALL, "room": ROOM, "level": LEVEL, "position": POSITION}),
    # terraces and balconies (blender/model/terrace.py)
    _tool("add_terrace", "Add a terrace",
          "A terrace outside a facade of a floor (side, default south), or in front of a room "
          "(its facade and centre); on an upper level a balcony (a slab with a railing). It leans "
          "on the outermost line of its floor on that side, centred at position (0..1 along the "
          "facade, like a door on a wall), width along the facade, depth out from it. railing "
          "(default: on a balcony), cover none / pergola / roof (a covered porch). door: a door "
          "from the room behind onto it when there is none. It follows the house when rooms move. "
          "wrap: it turns the corner onto the next facades (an L: [east] after south; a U: two "
          "sides; or {side, width}), mitred at each corner; its first leg then runs from the corner. "
          "height: a ground deck raised above the garden (absent: level with the floor); steps: "
          "auto (a raised deck gets steps down, in line with the front door when it opens onto it "
          "and the garden path starts at their foot, else toward the door, else on the longest "
          "free edge), none, or the side they face; risers <= 0.17 m. Balconies have no steps. "
          "Rules: it must lean on an outside wall (terrace_detached), a door should open onto it "
          "(terrace_no_door), a raised deck should have steps (terrace_no_steps). The physics "
          "studies ignore terraces.",
          {"side": {"type": "string", "enum": list(terrace.SIDES)}, "level": LEVEL,
           "room": dict(ROOM, description="The room it is in front of (its facade, its centre)."),
           "width": dict(NUMBER, description="Along the facade, %g to %g m (default %g; a balcony %g)."
                         % (terrace.WIDTH + (terrace.DECK[0], terrace.BALCONY[0]))),
           "depth": dict(NUMBER, description="Out from the facade, %g to %g m (default %g; a balcony %g)."
                         % (terrace.DEPTH + (terrace.DECK[1], terrace.BALCONY[1]))),
           "position": dict(POSITION, description="Its centre along the facade, 0 (west / south end) to 1."),
           "railing": {"type": "boolean"},
           "cover": {"type": "string", "enum": list(terrace.COVERS), "default": "none"},
           "door": {"type": "boolean", "default": False},
           "id": {"type": "string", "description": "Its id (default terrace, terrace_2...)."},
           "wrap": {"type": "array", "maxItems": terrace.WRAPS,
                    "items": {"anyOf": [{"type": "string", "enum": list(terrace.SIDES)},
                                        {"type": "object", "required": ["side"],
                                         "properties": {"side": {"type": "string", "enum": list(terrace.SIDES)},
                                                        "width": NUMBER}}]},
                    "description": "The next facades round the corners, in order (an L: one, a U: two)."},
           "height": dict(NUMBER, description="A ground deck: its top above the garden, %g to %g m." % terrace.HEIGHT),
           "steps": {"type": "string", "enum": list(terrace.STEPS), "default": "auto"}}),
    _tool("remove_terrace", "Remove a terrace",
          "Take a terrace or balcony away: by id, or the one on a side (and level); without "
          "either, the last one.",
          {"id": {"type": "string"}, "side": {"type": "string", "enum": list(terrace.SIDES)},
           "level": LEVEL}),
    # roof
    _tool("create_roof", "Create the roof",
          "A new roof over the whole house, with the default values for what is not given: gable "
          "(a gable per wing; the classic one on a rectangle), hip or flat, over any plan "
          "(the straight skeleton of the outline, docs/FREE_FORM.md).",
          dict({"type": ROOF_TYPE}, **ROOF)),
    _tool("modify_roof", "Modify the roof", "Change some values of the roof (its type too).",
          dict({"type": ROOF_TYPE}, **ROOF)),
    # environment
    _tool("create_terrain", "Create the terrain",
          "A new terrain (README section 14), with the default values for what is not given: "
          "size 50 m, resolution 64, relief 0.8 m, a path, grass, 10 rocks.",
          {"size": dict(NUMBER, description="Side of the terrain, metres (10 to 400)."),
           "resolution": {"type": "integer", "description": "Grid cells per side (8 to 256)."},
           "relief": dict(NUMBER, description="Height of the hills, metres (0 to 10)."),
           "path": {"type": "boolean"}, "grass": {"type": "boolean"},
           "rocks": {"type": "integer", "description": "0 to 500."},
           "garden": dict(NUMBER, description="Garden around the house, metres (0 to 30).")}),
    _tool("add_tree", "Add trees",
          "More trees in the garden (at most 60). With x and y (metres, house coordinates like "
          "the rooms) one tree exactly there: the trees become placed trees (terrain.trees; the "
          "automatic ones stay where they were). Without x and y, where the garden puts them "
          "(the seed).",
          {"count": {"type": "integer", "minimum": 1, "default": 1},
           "x": dict(NUMBER, description="East, metres (with y: one tree exactly there)."),
           "y": dict(NUMBER, description="North, metres."),
           "kind": {"type": "string", "enum": ["tree_round", "tree_round_b", "tree_pine"]}}),
    _tool("remove_tree", "Remove a tree",
          "Take away the tree nearest to (x, y), within reach metres (default 1.5); without x "
          "and y, the last count trees.",
          {"x": NUMBER, "y": NUMBER, "reach": NUMBER,
           "count": {"type": "integer", "minimum": 1, "default": 1}}),
    _tool("move_tree", "Move a tree",
          "Move the tree nearest to (x, y) (within reach metres) to (to_x, to_y).",
          {"x": NUMBER, "y": NUMBER, "to_x": NUMBER, "to_y": NUMBER, "reach": NUMBER},
          ["x", "y", "to_x", "to_y"]),
    _tool("add_vegetation", "Add vegetation",
          "Grass and flowers on or off, and how many rocks and trees (what is not given stays).",
          {"grass": {"type": "boolean"}, "rocks": {"type": "integer"},
           "trees": {"type": "integer"}}),
    _tool("add_path", "Add the path",
          "The path from the front door to the edge of the terrain (path false takes it away).",
          {"path": {"type": "boolean", "default": True}}),
    # construction and site (blender/model/construction.py): the walls are as thick as their
    # assembly, and the studies read them
    _tool("set_assembly", "Set the layers of an element",
          "What an element is made of: its layers from the outside (or below) to the inside (or "
          "above), or preset: the construction of a style (of that element, or of all of them "
          "and the windows when element is not given). The exterior and interior walls of the "
          "house become as thick as their layers.",
          {"element": ELEMENT, "layers": LAYERS,
           "preset": {"type": "string", "enum": list(construction.PRESETS)}}),
    _tool("set_insulation", "Set the insulation",
          "thickness metres of insulation in an element (default the exterior walls); 0 takes "
          "it away. Without insulation yet, it goes just inside the main layer. The walls grow "
          "or shrink with it.",
          {"element": ELEMENT, "thickness": dict(NUMBER, description="Metres, 0 to 0.4."),
           "material": {"type": "string", "enum": INSULATIONS}}, ["thickness"]),
    _tool("set_structure", "Set the main material",
          "The material (and thickness) of the main layer of an element (default the exterior "
          "walls): brick, stone, concrete, wood... Stone on the exterior walls turns the stones "
          "of the render on (stone_walls), another material turns them off.",
          {"element": ELEMENT, "material": {"type": "string", "enum": STRUCTURES},
           "thickness": dict(NUMBER, description="Metres.")}, ["material"]),
    _tool("set_vapour_barrier", "Set a vapour barrier",
          "A vapour barrier (1 mm polyethylene sheet) on the warm side of an element (default the "
          "exterior walls), just inside its insulation: what stops interstitial condensation "
          "(condensation_study). on false takes it away.",
          {"element": ELEMENT, "on": {"type": "boolean", "default": True}}),
    _tool("set_windows", "Set the windows",
          "The glazing and the frame of all the windows (or measured u and g of the product), "
          "and the U of the doors.",
          {"glazing": {"type": "string", "enum": list(materials.GLAZINGS)},
           "frame": {"type": "string", "enum": list(materials.FRAMES)},
           "frame_fraction": dict(NUMBER, description="Share of the window that is frame, "
                                                      "0.05 to 0.6 (default 0.25)."),
           "u": dict(NUMBER, description="Measured U of the window, W/m2K."),
           "g": dict(NUMBER, description="Measured g (solar factor) of the glazing."),
           "door_u": dict(NUMBER, description="U of the exterior doors, W/m2K.")}),
    _tool("set_site", "Set the site",
          "Where the house is (CTE DB-HE climate zone, directly or from a Spanish province and "
          "altitude), where north is, and how airtight it is.",
          {"zone": {"type": "string", "description": "CTE climate zone: A3, B4, C2, D3, E1, "
                                                     "alfa3... (wins over province)."},
           "province": {"type": "string", "description": "A Spanish province (or its capital)."},
           "altitude": dict(NUMBER, description="Metres above sea level (default: the capital's)."),
           "north": dict(NUMBER, description="Azimuth of the model's +y (north side), degrees "
                                             "clockwise from true north."),
           "facing": {"type": "string", "enum": list(construction.FACING),
                      "description": "Instead of north: where the front (south side) faces."},
           "n50": dict(NUMBER, description="Air changes per hour at 50 Pa."),
           "q50": dict(NUMBER, description="Air permeability at 50 Pa, m3/h per m2 of envelope."),
           "ld": dict(NUMBER, description="Day noise index outside, Ld in dBA (CTE DB-HR; "
                                          "default 60)."),
           "obstruction": dict(NUMBER, description="Angle of the obstructions in front of the "
                                                   "windows, degrees above the horizon (default 0).")}),
    # the interior (blender/interior/): room kinds and furniture. A furnished house has the
    # automatic furniture of each room's kind unless the room has its own list (the pieces
    # added, moved or removed by hand); house.floors[].rooms[].furniture is that list, and the
    # interior of the outputs is every piece where it stands.
    _tool("set_room_kind", "Set the kind of a room",
          "What a room is for; its automatic furniture follows (auto: from its name again, as "
          "cocina, dormitorio, bano, despacho, garaje... in Spanish or English). other: no "
          "automatic furniture.",
          {"room": ROOM, "level": LEVEL,
           "kind": {"type": "string", "enum": list(interior_edits.KIND_CHOICES)}},
          ["room", "kind"]),
    _tool("auto_furnish", "Furnish automatically",
          "The automatic furniture of a room, or of every room (without room): what its kind "
          "needs (a bed against the wall opposite the door with nightstands and a wardrobe; a "
          "sink under the window, a stove, a fridge and counters along the walls, an island in a "
          "big kitchen; a sofa facing the window with a coffee table and a TV unit; a toilet, a "
          "washbasin and a shower or a bath...), only where it fits: door swings and the space "
          "in front of the windows stay free, nothing overlaps, and what does not fit is said. "
          "It replaces the pieces placed by hand in those rooms. doors (default true): first an "
          "interior door to every room that cannot be reached.",
          {"room": dict(ROOM, description="A room (default: every room)."), "level": LEVEL,
           "doors": {"type": "boolean", "default": True}}),
    _tool("clear_furniture", "Clear the furniture",
          "Take the furniture out of a room (it stays empty), or out of the whole house.",
          {"room": dict(ROOM, description="A room (default: the whole house)."), "level": LEVEL}),
    _tool("add_furniture", "Add a piece of furniture",
          "A piece of furniture in a room: at x, y (its centre, metres from the south-west "
          "corner of the room) or, without them, where it fits best (against a wall, or in the "
          "middle for a table, an island or a car). Without a room: the first room of a kind "
          "that has that piece. It must fit: inside the room, not on another piece, not in a "
          "door swing; nothing taller than a sill in front of a window.",
          {"type": {"type": "string", "enum": sorted(catalogue.TYPES)},
           "room": ROOM, "level": LEVEL, "x": NUMBER, "y": NUMBER, "rotation": ROTATION,
           "width": dict(NUMBER, description="Metres along its front (default: of its type)."),
           "depth": dict(NUMBER, description="Metres from its back to its front."),
           "height": NUMBER}, ["type"]),
    _tool("move_furniture", "Move a piece of furniture",
          "Move a piece (item: its id, as bed or counter_2, or its type) to x, y in its room "
          "(from the room's south-west corner) or by dx, dy metres, and/or turn it. Its group "
          "goes with it, keeping its places around it (turned around its centre): a bed with "
          "its nightstands, a sofa with its coffee table and armchairs. The whole group must "
          "fit there, or nothing moves. A nightstand or an armchair moved on its own leaves "
          "its group when it ends up away from its bed or table.",
          {"item": ITEM, "room": ROOM, "level": LEVEL, "x": NUMBER, "y": NUMBER, "dx": NUMBER,
           "dy": NUMBER, "rotation": ROTATION}, ["item"]),
    _tool("remove_furniture", "Remove a piece of furniture",
          "Take a piece away (item: its id, or its type: the last of that type in the room), "
          "with its group (a bed's nightstands, a sofa's coffee table and armchairs).",
          {"item": ITEM, "room": ROOM, "level": LEVEL}, ["item"]),
    # the stairs (blender/model/stairs.py): from a room of one floor up to the next; the floor
    # above gets an opening (with a guard rail) over every tread with less than 2 m headroom.
    _tool("add_stair", "Add a stair",
          "A stair from a room up to the next floor: straight, L (a landing, turning left), U "
          "(a landing, back beside the first flight) or spiral (around a column). Its steps "
          "follow the floor height by building-code rules (risers <= 0.19 m, treads >= 0.25 m, "
          "2R + T = 0.63 m, 2 m headroom; a spiral: risers <= 0.22 m, treads >= 0.20 m on the "
          "walk line). At x, y (its centre, metres from the room's south-west corner; rotation: "
          "0 = the first flight climbs north) or, without them, where it fits best (against "
          "the walls, away from the doors). Without a room: a hall, a living room or the "
          "largest room of the floor (level, default the ground floor). It must fit: inside "
          "the room, clear of the door swings, the other stairs and the furniture placed by "
          "hand, with free space in front of its first step; its opening must be inside one "
          "room of the floor above (it never cuts a wall). The automatic furniture moves away.",
          {"type": {"type": "string", "enum": list(stairs.TYPES), "default": "straight"},
           "room": ROOM, "level": dict(LEVEL, description="The floor it starts on."),
           "x": NUMBER, "y": NUMBER, "rotation": ROTATION,
           "width": dict(NUMBER, description="Clear width of the flights (of the treads of a "
                                             "spiral), %g to %g m (default 0.9; spiral 0.8)."
                         % (stairs.MIN_WIDTH, stairs.MAX_WIDTH))}),
    _tool("move_stair", "Move a stair",
          "Move a stair (item: its id, as stair or stair_2; without it: the only stair) to x, y "
          "in its room or by dx, dy metres, and/or turn it (rotation in degrees); room: into "
          "another room of the same floor (where it fits best without x, y). Its opening "
          "moves with it. It must fit there, or nothing moves.",
          {"item": dict(ITEM, description="The stair: its id (see house.stairs)."), "room": ROOM,
           "x": NUMBER, "y": NUMBER, "dx": NUMBER, "dy": NUMBER, "rotation": ROTATION}),
    _tool("remove_stair", "Remove a stair",
          "Take a stair away (item: its id; without it: the only stair); its opening closes.",
          {"item": dict(ITEM, description="The stair: its id (see house.stairs).")}),
    _tool("set_stair_type", "Change the type of a stair",
          "Make a stair straight, L, U or spiral (and/or another width): in the same place if "
          "it fits there, else where it fits best in its room.",
          {"type": {"type": "string", "enum": list(stairs.TYPES)},
           "item": dict(ITEM, description="The stair: its id (see house.stairs)."),
           "width": NUMBER}, ["type"]),
]
_at = [t["name"] for t in TOOLS].index("create_house") + 1
TOOLS[_at:_at] = MODEL_TOOLS[:1]  # delete_house after create_house
_at = [t["name"] for t in TOOLS].index("redo") + 1
TOOLS[_at:_at] = MODEL_TOOLS[1:]  # then the model tools, before render / animate / export
TOOL = {t["name"]: t for t in TOOLS}
MODEL_NAMES = {t["name"] for t in MODEL_TOOLS} - {"delete_house"}
TYPES = {"number": (int, float), "integer": (int,), "string": (str,), "boolean": (bool,),
         "object": (dict,), "array": (list,)}


class ArgumentError(ValueError):
    """Arguments that do not match the input schema of a tool (or of a command)."""


def check_arguments(schema, arguments):
    """The checks of an input schema that the operations do not make themselves: required,
    unknown names, types, enum and const. Integers given as 2.0 become 2 (in place)."""
    if not isinstance(arguments, dict):
        raise ArgumentError("arguments must be an object")
    for name in schema.get("required", []):
        if name not in arguments:
            raise ArgumentError("missing argument: %s" % name)
    for name, value in arguments.items():
        spec = schema["properties"].get(name)
        if spec is None:
            raise ArgumentError("unknown argument: %s" % name)
        kinds = TYPES[spec["type"]]
        if spec["type"] == "integer" and isinstance(value, float) and value.is_integer():
            value = arguments[name] = int(value)  # 2.0 from a client that has only numbers
        if isinstance(value, bool) and bool not in kinds or not isinstance(value, kinds):
            raise ArgumentError("%s must be of type %s" % (name, spec["type"]))
        if "const" in spec and value != spec["const"]:
            raise ArgumentError("%s must be %s" % (name, spec["const"]))
        if "enum" in spec and value not in spec["enum"]:
            raise ArgumentError("%s must be one of %s" % (name, ", ".join(spec["enum"])))
        if spec["type"] == "array":
            allowed = spec["items"].get("enum")
            if allowed and any(v not in allowed for v in value):
                raise ArgumentError("%s items must be among %s" % (name, ", ".join(allowed)))


# -- a site of many buildings (docs/MULTI_BUILDING.md) -------------------------------------
# Every tool about one house takes an optional ``building`` (its id b2, its name or its number
# from 1; default the active building); the site tools add, remove, move, turn and choose them.

BUILDING = {"type": "string", "description": "The building (id such as b2, its name, or its number "
                                             "from 1); default: the active building. Only needed "
                                             "in a site of several buildings (list_buildings)."}
SIDE = {"type": "string", "enum": list(siteplan.SIDES),
        "description": "Where the new building goes next to building `of` (default east)."}
SITE_TOOLS = [
    _tool("add_building", "Add a building",
          "A new building on the site: an example, a new house (style, width, depth, floors) or "
          "a copy of another building; next to building `of` (default the active one) on `side` "
          "(north / south / east / west, %g m away, further if that place is taken), or its "
          "centre at x, y (site metres). It becomes the active building. The first one added "
          "turns the house into a site: the terrain, the trees and the climate become the "
          "site's, shared by every building." % siteplan.DEFAULT_GAP,
          {"example": {"type": "string", "enum": edits.EXAMPLES},
           "style": CHANGES["style"], "width": CHANGES["width"], "depth": CHANGES["depth"],
           "floors": CHANGES["floors"],
           "copy": dict(BUILDING, description="Copy this building (same house, same rotation)."),
           "side": SIDE, "of": dict(BUILDING, description="The building the new one goes next to."),
           "x": dict(NUMBER, description="Site x (east) of the new building's centre."),
           "y": dict(NUMBER, description="Site y (north) of the new building's centre."),
           "rotation": dict(NUMBER, description="Degrees counter-clockwise."),
           "name": CHANGES["name"],
           "activate": {"type": "boolean", "default": True,
                        "description": "Make it the active building (default true)."}}),
    _tool("remove_building", "Remove a building",
          "Take a building away (not the last one). With one building left the site is a house "
          "again (its JSON is a plain house JSON).", {"building": BUILDING}),
    _tool("move_building", "Move a building",
          "Move a building by dx, dy (site metres: +x east, +y north), or its centre to x, y. "
          "Refused if it would overlap another building.",
          {"building": BUILDING, "dx": NUMBER, "dy": NUMBER,
           "x": dict(NUMBER, description="Site x of its centre."),
           "y": dict(NUMBER, description="Site y of its centre.")}),
    _tool("rotate_building", "Rotate a building",
          "Turn a building about its centre: `by` degrees more (counter-clockwise; -90 = a "
          "quarter turn clockwise) or to `rotation` degrees. Its studies use its own north.",
          {"building": BUILDING, "by": NUMBER, "rotation": NUMBER}),
    _tool("set_active_building", "Work on a building",
          "Make a building the active one: the tools that name no building work on it. Not an "
          "undo step (it is a selection).", {"building": BUILDING}, ["building"]),
]
_at = [t["name"] for t in TOOLS].index("set_stair_type") + 1
TOOLS[_at:_at] = SITE_TOOLS
#: The tools of one house that take ``building`` (the commands, the reads and the studies).
BUILDING_TOOLS = (["get_house", "check_house", "get_construction", "energy_study",
                   "condensation_study", "daylight_study", "acoustic_study", "create_house",
                   "delete_house", "modify_house", "set_house_json", "render_house",
                   "animate_house", "export_energyplus", "export_house"]
                  + [t["name"] for t in MODEL_TOOLS])
for _t in TOOLS:
    if _t["name"] in BUILDING_TOOLS:
        _t["inputSchema"]["properties"]["building"] = BUILDING
for _name, _what in (("render_house", "the whole site (every building, the shared ground)"),
                     ("animate_house", "the building (default the active one) built among the "
                                       "others, already standing")):
    TOOL[_name]["inputSchema"]["properties"]["site"] = {
        "type": "boolean", "default": False, "description": "In a site of several buildings: %s." % _what}
TOOLS.extend([
    {"name": "list_buildings", "title": "List the buildings",
     "description": "The buildings of the site: id, name, x / y (where its local origin is), "
                    "rotation, centre, size, floors, rooms, style; and the active one. A house is "
                    "a site of one building (b1).",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "active": {"type": "string"}, "count": {"type": "integer"},
         "buildings": {"type": "array", "items": {"type": "object"}}},
         "required": ["active", "buildings"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "get_site", "title": "Get the site",
     "description": "The JSON of the whole site plan (load it with set_house_json): with one "
                    "building, the house JSON itself; with several, the shared ground (terrain, "
                    "trees, climate) and the buildings (id, x, y, rotation, house).",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "summary": {"type": "string"}, "site": {"type": "object"}, "buildings": {"type": "object"}},
         "required": ["summary", "site"]},
     "annotations": {"readOnlyHint": True}},
])
TOOL = {t["name"]: t for t in TOOLS}
MODEL_NAMES |= {t["name"] for t in SITE_TOOLS}

# -- the structured commands (README section 20) -------------------------------------------
# A command is a tool that changes the house, as {"action": <name>, <arguments>}; its schema
# is the input schema of the tool without render (a render is not a change of the house).

COMMAND_TOOLS = ["create_house", "delete_house", "modify_house", "set_house_json"] + \
    [t["name"] for t in MODEL_TOOLS if t["name"] != "delete_house"] + [t["name"] for t in SITE_TOOLS]


def command_schema(name):
    tool = TOOL[name]["inputSchema"]
    properties = {"action": {"type": "string", "const": name}}
    properties.update((k, v) for k, v in tool["properties"].items() if k != "render")
    return {"type": "object", "title": TOOL[name]["title"], "properties": properties,
            "required": ["action"] + list(tool.get("required", [])),
            "additionalProperties": False}


COMMAND_SCHEMAS = {name: command_schema(name) for name in COMMAND_TOOLS}

COMMAND_TOOLS_OUT = dict(HOUSE_OUT, properties=dict(
    HOUSE_OUT["properties"], commands={"type": "array", "items": {"type": "object"}}))
_at = [t["name"] for t in TOOLS].index("redo") + 1
TOOLS[_at:_at] = [
    {"name": "execute_commands", "title": "Execute structured commands",
     "description": "Run a list of structured commands (README section 20) on the house, all or "
                    "nothing: each command is {\"action\": <tool>, <arguments of that tool>} "
                    "for a tool that changes the house (%s). Every command is checked against its "
                    "schema and the house is validated after each one; if one is refused, the "
                    "house stays as it was and the error names the command. A batch is one undo "
                    "step." % ", ".join(COMMAND_TOOLS),
     "inputSchema": {"type": "object", "properties": {
         "commands": {"type": "array", "minItems": 1, "maxItems": 50,
                      "items": {"oneOf": [COMMAND_SCHEMAS[n] for n in COMMAND_TOOLS]}},
         "render": RENDER}, "required": ["commands"], "additionalProperties": False},
     "outputSchema": COMMAND_TOOLS_OUT},
    {"name": "interpret", "title": "Interpret a sentence",
     "description": "What the natural language parser (app/intents.py, rules, no AI model) understands of a sentence "
                    "(English or Spanish), without changing the house: the intents, the "
                    "structured commands (for execute_commands), or the question it would ask "
                    "when the sentence is ambiguous.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}},
                     "required": ["text"], "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "language": {"type": "string"}, "intents": {"type": "array", "items": {"type": "object"}},
         "commands": {"type": "array", "items": {"type": "object"}},
         "question": {"type": ["object", "null"]}, "other": {"type": "object"}},
         "required": ["commands"]},
     "annotations": {"readOnlyHint": True}},
]
TOOL.update((t["name"], t) for t in TOOLS[_at:_at + 2])
