"""Natural language -> intents -> structured commands (README section 20). No AI model.

    understanding = RuleParser().understand("añade un porche y ponle una puerta", house, lang=1)
    understanding.commands  # [{"action": "create_room", "name": "porche", ...},
                            #  {"action": "add_door", "room": "porche"}]

The sentence is cut into clauses ("y", "and", "then", commas...). Each clause gives intents (what
the user wants, with the words that name a room or a relative value still unresolved), and each
intent becomes structured commands (app/commands.py: the tools that change the house) once its
room is found in the house and its relative values are worked out ("1.5 m wider" ->
``width_delta``). The clauses are read in order on a scratch copy of the house, so a clause can
name what an earlier one made ("ponle una puerta": the porch just added). When the sentence is
ambiguous (two bedrooms and "the bedroom", "windows" without how many) the parser does not
guess: it returns a question with the sentences that would answer it.

Nothing here changes the house: the commands go through the executor (validation, all or
nothing, undo). Another parser (an LLM behind it, for example) only has to give the same
``Understanding``: see ``Parser``.
"""

import copy
import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from blender.interior import catalogue as furniture_catalogue
from blender.interior import layout as interior_layout
from blender.model import construction, edits
from blender.physics import climate, materials

from . import commands as cmds

NUM = r"(\d+(?:[.,]\d+)?)"
#: A signed number (coordinates).
SNUM = r"(-?\d+(?:[.,]\d+)?)"
WORDS = {
    "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "another": 1,
    "uno": 1, "una": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
    "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "otra": 1, "otro": 1,
}
COUNT = r"(\d+|" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")"
AMOUNTS = {"medio": 0.5, "half a": 0.5, "half": 0.5}
AMOUNT = (r"(\d+(?:[.,]\d+)?|medio|half a|half|un|una|one|a|dos|two|tres|three|cuatro|four|cinco|five)"
          r"\s*(?:m|metros?|metres?|meters?)\b")
STYLES = dict(edits.STYLES, **{"de campo": "cottage", "country": "cottage", "campestre": "cottage"})
PRESETS = {"small": "small_house", "pequena": "small_house", "cottage": "cottage",
           "medieval": "medieval_house"}
SIDES = {"norte": "north", "north": "north", "sur": "south", "south": "south", "este": "east",
         "east": "east", "oeste": "west", "west": "west"}
SIDE = r"(?:al|en el|hacia el|to the|on the|at the)\s+(?:lado\s+)?(norte|sur|este|oeste|north|south|east|west)\b(?:\s+side)?"
ORDINALS = {"primer": 1, "primero": 1, "primera": 1, "first": 1, "segundo": 2, "segunda": 2,
            "second": 2, "tercer": 3, "tercero": 3, "tercera": 3, "third": 3, "cuarto": 4,
            "cuarta": 4, "fourth": 4}

#: The kinds of room the parser knows: (English name, Spanish name, the words that name it,
#: the beginnings of the room names of that kind, the default size in metres).
ROOM_TYPES = {
    "living": ("living", "salon", r"salon(?:es)?|sala de estar|sala|living rooms?|living|lounge",
               ("salon", "living", "sala", "lounge", "hall"), (5.0, 4.0)),
    "kitchen": ("kitchen", "cocina", r"cocinas?|kitchens?", ("cocina", "kitchen"), (4.0, 3.0)),
    "bedroom": ("bedroom", "dormitorio", r"dormitorios?|bedrooms?|recamaras?",
                ("dormitorio", "bedroom", "recamara"), (4.0, 3.0)),
    "bathroom": ("bathroom", "bano", r"banos?|aseos?|bathrooms?|toilets?", ("bano", "aseo", "bathroom"),
                 (2.5, 2.0)),
    "porch": ("porch", "porche", r"porches?|porch", ("porch", "porche"), (4.0, 2.0)),
    "garage": ("garage", "garaje", r"garajes?|garages?", ("garaje", "garage"), (3.5, 5.5)),
    "office": ("office", "despacho", r"despachos?|oficinas?|estudios?|offices?|study|studies",
               ("despacho", "oficina", "estudio", "office", "study"), (3.0, 3.0)),
    "dining": ("dining", "comedor", r"comedor(?:es)?|dining rooms?", ("comedor", "dining"), (4.0, 3.5)),
}
GENERIC = r"habitacion(?:es)?|cuartos?|estancias?|rooms?"
ROOM_WORD = r"(?:%s|%s)" % ("|".join(t[2] for t in ROOM_TYPES.values()), GENERIC)

ADD = re.compile(r"\b(anade\w*|agrega\w*|pon|ponle|ponme|ponles|crea|create|add|another|one more|"
                 r"otra|otro|nueva|nuevo|new|put|place|build|construye|mete|incluye|include|give it|"
                 r"haz(?:me)? (?:un|una|otro|otra)|make (?:a|an|another))\b")
REMOVE = re.compile(r"\b(quita\w*|elimina\w*|borra\w*|remove|delete|saca|one less|take away|"
                    r"get rid of|tira|derriba\w*)\b")
CREATE_HOUSE = re.compile(r"\b(?:(?:crea|create|quiero|i want|i would like|i'd like|hazme|haz|make me|"
                          r"build|construye|disena|design|dame|give me)\s+(?:una|a|an|me a)\s+"
                          r"(?:nueva\s+|new\s+)?(?:casa|house|home|cottage)|new house|nueva casa|"
                          r"casa nueva|empezar de nuevo|start again|reset)\b")
MERGE = ("create_terrain", "modify_roof", "add_vegetation", "set_site", "set_windows")
UNITS = {"cm": 0.01, "mm": 0.001, "m": 1.0}
#: Questions about the house that a study answers (the *_study tools of the MCP server), no change.
STUDIES = [
    ("construction", r"\b(de que esta hecha|de que esta construida|materiales|envolvente|transmitancias?|valores u|"
                     r"u[- ]values?|what is it made of|what's it made of|construction report|capas|layers|"
                     r"la construccion de la casa|informe de construccion)\b"),
    ("condensation", r"\b(condensacion\w*|humedad\w*|moho|glaser|condensation\w*|mou?ld|damp\w*)\b"),
    ("daylight", r"\b(luz natural|luz diurna|factor de luz\w*|iluminacion natural|luminosidad|cuanta luz|"
                 r"daylight\w*|natural light|how much light|how bright)\b"),
    ("acoustic", r"\b(acustic\w*|estudio acustico|ruido|ruidos|reverberacion|eco|db-?hr|aislamiento acustico|"
                 r"acoustic\w*|noise|sound insulation|reverberation|echo)\b"),
    ("energy", r"(?<!energy)(?<!energy )\b(estudio energetico|estudio de energia|energia|energetic\w*|demanda|calefaccion|"
               r"refrigeracion|consumo|cuanto gasta|energy|heating|cooling|db-?he|eficiencia energetica)\b"),
]


def _words(keys):
    return {w: k for k in keys for w in materials.WORDS[k].split("|")}


MATERIAL_OF = _words(materials.WORDS)
INSULATION = "|".join(sorted(_words(k for k in materials.WORDS if materials.MATERIALS[k].group == "insulation"),
                             key=len, reverse=True))
# "piedra" / "stone" alone stays the stones of the render (stone_walls); "caliza", "granito"...
STRUCTURE = "|".join(sorted((w for w, k in MATERIAL_OF.items() if materials.MATERIALS[k].group not in
                             ("insulation", "membrane") and w not in ("piedra", "stone")), key=len, reverse=True))
ELEMENTS = [
    ("interior_wall", r"tabiques?|paredes interiores|muros interiores|interior walls?|partitions?"),
    ("intermediate_floor", r"forjados?|entre plantas|between (?:the )?floors|floors? between"),
    ("ground_floor", r"suelos?|solera|planta baja|ground floor|floor slab|slab|floor"),
    ("roof", r"tejado|cubierta|techo|roof"),
    ("exterior_wall", r"fachadas?|muros exteriores|paredes exteriores|paredes|muros|exterior walls?|facades?|walls?"),
]
ELEMENT_WORDS = "|".join(w for _, w in ELEMENTS)
PROVINCE = "|".join(re.escape(n) for n in climate.province_names())
FACINGS = {"norte": "north", "sur": "south", "este": "east", "oeste": "west", "noreste": "northeast",
           "noroeste": "northwest", "sureste": "southeast", "suroeste": "southwest"}
FACINGS.update((v, v) for v in list(FACINGS.values()))
IT = r"(?:ponle|anadele|agregale|dale|le|les|it|to it|in it|give it)"
#: The interior (blender/interior/): furnish, empty, the kind of a room, one piece.
FURNISH = re.compile(r"\b(amuebla\w*|furnish\w*|(?:pon|ponle|anade|mete)\s+(?:los\s+)?muebles|"
                     r"add (?:the )?furniture|put (?:the )?furniture|decora\w*)\b")
CLEAR_FURNITURE = re.compile(r"\b(vacia\w*|desamuebla\w*|sin muebles|no furniture|empty|"
                             r"(?:quita\w*|saca\w*|elimina\w*|borra\w*)\s+(?:todos\s+)?(?:los\s+)?muebles|"
                             r"(?:remove|clear|take out)\s+(?:all\s+)?(?:the\s+)?furniture|clear)\b")
KIND_IS = re.compile(r"\b(?:es|sera|is|will be|en|into|como|as)\s+(?:un|una|a|an|el|la|the|mi|my)?\s*(%s)\b"
                     % "|".join("(?P<k_%s>%s)" % (k, w) for k, w in furniture_catalogue.KIND_WORDS.items()))
PIECES = [(t, re.compile(r"\b(?:%s)\b" % spec.words)) for t, spec in furniture_catalogue.TYPES.items()]
STAIR = re.compile(r"\b(escaleras?|stairs?|staircases?|stairways?|stair case)\b")
#: The types of stair by their words (in a stair clause), the most specific first.
STAIR_TYPES = [("spiral", r"\b(?:de caracol|caracol|helicoidal|spiral|circular|winding)\b"),
               ("U", r"\b(?:en u|u-shaped|u shaped|de ida y vuelta|forma de u|una u|a u)\b"),
               ("L", r"\b(?:en l|en ele|l-shaped|l shaped|forma de l|una l|an l)\b"),
               ("straight", r"\b(?:rect[ao]s?|straight|de un tramo|de un solo tramo)\b")]
STAIR_CHANGE = re.compile(r"\b(cambia\w*|change|convierte|convert|haz|hazla|make|que sea|sea|ahora|now|"
                          r"turn it into|into|tipo|type)\b")
MOVE_PIECE = re.compile(r"\b(mueve\w*|move|desplaza\w*|shift|lleva\w*|gira\w*|rota\w*|turn|rotate|"
                        r"da(?:le)? la vuelta)\b")


#: Words that tell the language of a sentence (folded: no accents, lower case).
SPANISH_WORDS = re.compile(r"\b(casa|planta|plantas|ancho|ancha|fondo|tejado|ventana|ventanas|renderiza|hola|ayuda|"
                     r"dormitorios?|habitaciones?|arboles|estilo|piedra|nueva|deshacer|deshaz|rehacer|rehaz|quita|"
                     r"anade|pon|ponle|quiero|haz|hazla|muestra|ensename|mas|metros?|con|una|dos|tres|anima|"
                     r"construccion|construyela|puerta|puertas|terreno|camino|hierba|rocas|alero|relieve|grosor|"
                     r"pared|paredes|salon|cocina|dormitorio|porche|bano|mueve|divide|entre|norte|sur|oeste|"
                     r"grande|grandes|inclinado|cual|el|la|los|las|del|al|aislamiento|fachadas?|ladrillo|hormigon|vidrio|"
                     r"zona|orientada|materiales|envolvente|tabiques|cubierta|madera|estudio|energetico|energia|"
                     r"calefaccion|refrigeracion|demanda|ejemplo|cuanta|cuanto|acustico|ruido|exporta|luz|natural|"
                     r"obstruccion|enfrente|condensaciones|humedad|moho)\b")
ENGLISH_WORDS = re.compile(r"\b(the|house|floors?|render|width|depth|please|add|with|and|make|wider|bigger|"
                     r"kitchen|room|rooms|door|window|windows|redo|move|remove|steeper|it|energy|study|"
                     r"heating|cooling|insulation|walls|made|glazing|frames|zone|facing|acoustic|noise|export|"
                     r"daylight|light|obstruction|condensation|mould|mold|damp)\b")


def fold(text):
    """Lower case with no accents, for the matching only (same length as the text)."""
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c)).replace("²", "2")


def language(text, current=0):
    """0 (English) or 1 (Spanish): the one with more of its words; a tie keeps ``current``."""
    low = fold(text)
    es, en = len(SPANISH_WORDS.findall(low)), len(ENGLISH_WORDS.findall(low))
    return 1 if es > en else 0 if en > es else current


def num(value):
    return float(value.replace(",", "."))


def count(value):
    return WORDS[value] if value in WORDS else int(value)


def amount(value):
    return AMOUNTS.get(value) or (WORDS[value] if value in WORDS else num(value))


def g(value):
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


@dataclass
class Intent:
    """What a clause asks for, before it is a command: a name and its slots."""
    name: str
    slots: Dict = field(default_factory=dict)
    text: str = ""

    def to_dict(self):
        return {"intent": self.name, "slots": self.slots, "text": self.text}


@dataclass
class Question:
    """A question instead of a guess: the text (en, es) and the sentences that answer it."""
    text: Tuple[str, str]
    options: List[Tuple[str, str]] = field(default_factory=list)  # (label, sentence to send)

    def to_dict(self, lang=0):
        return {"text": self.text[lang], "options": [{"label": a, "say": b} for a, b in self.options]}


@dataclass
class Understanding:
    """What a sentence means: structured commands, a question, or the other wishes in it
    (render, animate, a study, an export: the MCP tools that do them)."""
    lang: int = 0
    intents: List[Intent] = field(default_factory=list)
    commands: List[Dict] = field(default_factory=list)
    question: Optional[Question] = None
    render: Optional[str] = None
    #: the render is a cutaway (no roof, no upper floors): the furniture is seen from above
    interior: bool = False
    animate: Optional[str] = None
    json: bool = False
    help: bool = False
    undo: int = 0
    redo: int = 0
    notes: List[Tuple[str, str]] = field(default_factory=list)
    #: A study of the house to show: construction (layers and U values), ...
    study: Optional[str] = None
    #: A file of the house to export: energyplus (house.idf).
    export: Optional[str] = None
    focus: Optional[str] = None  # the room the message was last about
    raw: str = ""  # the text, for the sentences of a question

    def to_dict(self):
        other = {k: v for k, v in (("render", self.render), ("interior", self.interior),
                                   ("animate", self.animate),
                                   ("json", self.json), ("help", self.help), ("undo", self.undo),
                                   ("study", self.study), ("export", self.export),
                                   ("redo", self.redo)) if v}
        if self.notes:
            other["notes"] = [n[self.lang] for n in self.notes]
        return {"language": ("en", "es")[self.lang], "intents": [i.to_dict() for i in self.intents],
                "commands": self.commands,
                "question": self.question.to_dict(self.lang) if self.question else None,
                "other": other}


class Parser:
    """The interface of a natural language parser: ``understand`` and nothing else.

    It gets the text, the current house (to read, never to change) and the language, and
    returns an Understanding. Whatever it returns goes through the executor, so a parser
    cannot do more than the tools of the house allow."""

    def understand(self, text, house, lang=0, focus=None, examples=None):
        raise NotImplementedError


class Ask(Exception):
    def __init__(self, question):
        super().__init__(question.text[0])
        self.question = question


class Clause:
    """A part of the sentence, folded; what was read is blanked out (offsets stay)."""

    def __init__(self, text, low, start):
        self.text, self.low, self.start = text, low, start

    def find(self, pattern, flags=0):
        return re.search(pattern, self.low, flags)

    def cut(self, m, group=0):
        a, b = m.span(group)
        self.low = self.low[:a] + " " * (b - a) + self.low[b:]

    def take(self, pattern):
        m = re.search(pattern, self.low)
        if m:
            self.cut(m)
        return m

    def rest(self):
        return re.sub(r"\s+", " ", self.low).strip()


def split(text, low):
    """The clauses of a sentence: commas, ';', 'y', 'and', 'then', 'luego', '.'."""
    sep = re.compile(r"\s*(?:;|\.(?=\s)|,(?!\d)|\by luego\b|\by despues\b|\band then\b|\bthen\b|"
                     r"\bluego\b|\bdespues\b|\by\b|\band\b)\s*")
    clauses, start = [], 0
    for m in sep.finditer(low):
        if m.start() > start:
            clauses.append(Clause(text[start:m.start()], low[start:m.start()], start))
        start = m.end()
    if start < len(low):
        clauses.append(Clause(text[start:], low[start:], start))
    # "la pared entre el salón y la cocina": 'y' inside "entre ... y ..." does not split
    out = []
    for c in clauses:
        # "un árbol en 16, -3": the comma of a point (x, y) does not split either
        point = out and re.search(r"\b(?:trees?|arbol(?:es)?)\s+(?:at|en|a)\s*\(?\s*-?\d+(?:[.,]\d+)?\s*$",
                                  out[-1].low) and re.match(r"\s*-?\d", c.low)
        if point or out and re.search(r"\b(entre|between)\b(?!.*\b(y|and)\b)", out[-1].low) \
                and not re.search(r"\b(entre|between)\b\s*$", out[-1].low):
            prev = out.pop()
            joined = text[prev.start:c.start + len(c.low)]
            out.append(Clause(joined, low[prev.start:c.start + len(c.low)], prev.start))
            continue
        out.append(c)
    return [c for c in out if c.low.strip()]


class RuleParser(Parser):
    """The rules of the parser, in English and Spanish."""

    def understand(self, text, house, lang=0, focus=None, examples=None):
        u = Understanding(lang=lang, focus=focus, raw=text)
        low = fold(text)
        self.examples = examples
        if re.fullmatch(r"\s*(help|ayuda|hola|hi|hello|hey|start|menu|\?|que puedes hacer\??|"
                        r"what can you do\??)\s*[.!]?\s*", low):
            u.help = True
            return u
        m = re.fullmatch(r"\s*(undo|deshacer|deshaz|redo|rehacer|rehaz)(?:lo)?\s*(?:" + COUNT +
                         r"\s*(?:veces|times|pasos|steps|cambios|changes)?)?\s*[.!]?\s*", low)
        if m:
            n = count(m.group(2)) if m.group(2) else 1
            if m.group(1).startswith(("undo", "desh")):
                u.undo = n
            else:
                u.redo = n
            u.intents.append(Intent("undo" if u.undo else "redo", {"steps": n}, text))
            return u
        if "{" in text and "}" in text:
            first = min(i for i in (text.find("{"), text.find("[")) if i >= 0)
            raw = text[first:text.rindex("]" if text[first] == "[" else "}") + 1]
            try:
                data = json.loads(raw)
            except ValueError as error:
                u.notes.append(("That JSON is not valid: %s." % error, "Ese JSON no es válido: %s." % error))
                return u
            if isinstance(data, dict) and "action" in data:
                u.commands = [data]  # a structured command, as is
            elif isinstance(data, list) and all(isinstance(c, dict) and "action" in c for c in data):
                u.commands = data
            else:
                u.commands = [{"action": "set_house_json", "house": data}]
            u.intents.append(Intent("structured" if "action" in raw else "load_json", {}, ""))
            return u
        self.flags(u, low)
        try:
            self.clauses(u, text, low, house)
        except Ask as ask:
            u.question, u.commands = ask.question, []
        return u

    # -- whole message ------------------------------------------------------------------------

    def flags(self, u, low):
        if re.search(r"\b(json|modelo|model)\b", low) and not re.search(r"\bmodel\w* (de|of)\b", low):
            u.json = True
        if re.search(r"\b(render\w*|dibuja\w*|draw|picture|imagen|preview|vista previa|show me|"
                     r"ensename|ensenamela)\b", low):
            u.render = "normal"
            if re.search(r"\b(draft|borrador|quick|rapido|rapida|fast)\b", low):
                u.render = "draft"
            elif re.search(r"\b(high|alta|hd|detail\w*|detalle)\b", low):
                u.render = "high"
            if re.search(r"\b(interior|interiores|por dentro|dentro|inside|indoors|cutaway|corte|seccion|"
                         r"section|sin tejado|without (?:the )?roof|muebles|furniture)\b", low):
                u.interior = True
        if re.search(r"\b(anima\w*|video|videos|time[ -]?lapse|construccion|construction|build it|"
                     r"construyela|watch it (?:being )?built)\b", low):
            u.render = None
            u.animate = "draft"
            if re.search(r"\b(high|alta|hd)\b", low):
                u.animate = "high"
            elif re.search(r"\b(normal|better|mejor)\b", low):
                u.animate = "normal"
        if re.search(r"\b(energy ?plus|e\+|idf)\b", low):
            u.export = "energyplus"
        for study, pattern in STUDIES:
            if re.search(pattern, low):
                u.study = study
                break
        if re.search(r"\b(tower|torre)\b", low):
            u.notes.append(("Towers do not exist yet (roofs: gable, hip, flat).",
                            "Las torres no existen todavía (tejados: a dos aguas, a cuatro aguas, plano)."))

    # -- the clauses --------------------------------------------------------------------------

    def clauses(self, u, text, low, house):
        scratch = copy.deepcopy(house)
        house_ops, house_at = {}, None
        verb = None
        for c in split(text, low):
            c.low = re.sub(r"\b(render\w*|dibuja\w*|anima\w*|la construccion|the construction|"
                           r"json|draft|borrador|alta|high)\b", lambda m: " " * len(m.group(0)), c.low)
            own = ("house" if CREATE_HOUSE.search(c.low) else "add" if ADD.search(c.low)
                   else "remove" if REMOVE.search(c.low) else None)
            verb = own or verb
            intents = self.read(c, verb, scratch, u)
            new = []
            for intent in intents:
                u.intents.append(intent)
                if intent.name in ("create_house", "modify_house"):
                    if house_at is None:
                        house_at = len(u.commands) + len(new)
                    if intent.name == "create_house":
                        house_ops["create"] = True
                    house_ops.update(intent.slots)
                    continue
                new.extend(self.resolve(intent, scratch, u, c))
            # the clause on the scratch house, so the next one sees it
            step = [dict({"action": i.name}, **i.slots) for i in intents
                    if i.name in ("create_house", "modify_house")] + new
            if step:
                done, _ = self.try_run(scratch, step)
                scratch = done or scratch  # a refused step: the executor says why, later
            for command in new:
                last = u.commands[-1] if u.commands else {}
                if last.get("action") == command["action"] in MERGE and (
                        command["action"] == "create_terrain" or not set(last) & set(command) - {"action"}):
                    last.update(command)  # "terreno 60, relieve 1.5": one command
                else:
                    u.commands.append(command)
        if house_ops:
            u.commands.insert(house_at or 0, self.house_command(house_ops, []))
        if u.commands and u.commands[0].get("action") != "create_house":
            for i, command in enumerate(u.commands):  # a new house first, then the rest
                if command.get("action") == "create_house":
                    u.commands.insert(0, u.commands.pop(i))
                    break

    def house_command(self, ops, intents=()):
        ops = dict(ops)
        create = ops.pop("create", False)
        return dict({"action": "create_house" if create else "modify_house"}, **ops)

    # -- one clause -> intents ----------------------------------------------------------------

    def read(self, c, verb, h, u):
        out = []

        def add(name, **slots):
            out.append(Intent(name, slots, c.text.strip()))

        m = c.take(r"\b(?:example|ejemplo|preset|plantilla|load|carga)\s+(?:de\s+|the\s+|la\s+|el\s+)?"
                   r"(small|pequena|cottage|medieval)")
        if m:
            add("create_house", example=PRESETS[m.group(1)])
        if CREATE_HOUSE.search(c.low):
            c.take(CREATE_HOUSE.pattern)
            if not out:
                add("create_house")
            m = c.take(r"\b(?:de campo|country|campestre)\b")
            if m:
                out[-1].slots["style"] = "cottage"

        self.construction(c, verb, h, add)
        self.stairs(c, verb, h, u, add)
        self.interior(c, verb, h, u, add)
        self.walls(c, verb, h, add)
        self.rooms(c, verb, h, u, add)
        self.openings(c, verb, h, u, add)
        self.roof(c, h, add)
        self.environment(c, verb, h, add)
        ops = self.house(c, verb, h, u)
        if ops:
            if out and out[-1].name == "create_house":
                out[-1].slots.update(ops)
            else:
                add("modify_house", **ops)
        return out

    # construction and site (blender/model/construction.py) ------------------------------------

    def construction(self, c, verb, h, add):
        """Insulation, the material of the walls, the windows, the site, the airtightness."""
        # insulation: "8 cm de aislamiento", "10 cm of mineral wool", "sin aislamiento"
        m = c.take(r"(?:\b(?:sin|quita(?:le)? el|elimina el|no|remove the|without)\s+(?:aislamiento|aislante|"
                   r"insulation)\b)")
        if m:
            add("set_insulation", element=self.element(c), thickness=0.0)
        else:
            m = c.find(NUM + r"\s*(cm|mm|m)\s+(?:de\s+|of\s+)?(?:(?:aislamiento|aislante|insulation)"
                       r"(?:\s+(?:de\s+|of\s+)?(?P<m1>" + INSULATION + r"))?|(?P<m2>" + INSULATION + r"))\b") \
                or c.find(r"\b(?:aislamiento|aislante|insulation)(?:\s+(?:de\s+|of\s+)?(?P<m1>" + INSULATION +
                          r"))?\s+(?:de\s+|of\s+)?" + NUM + r"\s*(cm|mm|m)\b")
            if m:
                value, unit = (m.group(1), m.group(2)) if m.re.pattern.startswith(NUM) else (m.group(2), m.group(3))
                material = m.groupdict().get("m1") or m.groupdict().get("m2")
                c.cut(m)
                slots = {"element": self.element(c), "thickness": round(num(value) * UNITS[unit], 4)}
                if material:
                    slots["material"] = MATERIAL_OF[material]
                add("set_insulation", **slots)
        # the main material: "paredes de ladrillo", "set the walls to brick with mineral wool"
        m = c.find(r"\b(?:" + ELEMENT_WORDS + r")\s+(?:de|of|in|en|to|a|al|como|as)\s+(?:(?:el|la|the)\s+)?(?P<s>" +
                   STRUCTURE + r")\b(?:\s+(?:de\s+|of\s+)?" + NUM + r"\s*(?P<u>cm|mm|m)\b)?")
        if m:
            element = self.element(c, m.group(0))
            c.cut(m)
            slots = {"element": element, "material": MATERIAL_OF[m.group("s")]}
            if m.group(2) or m.group("u"):
                slots["thickness"] = round(num(m.group(m.re.groups - 1)) * UNITS[m.group("u")], 4)
            add("set_structure", **slots)
            n = c.take(r"\b(?:con|with|y|and|mas|plus)\s+(?P<m>" + INSULATION + r")\b")
            if n:
                add("set_insulation", element=element, material=MATERIAL_OF[n.group("m")])
        # the construction of a style: "usa los materiales del estilo modern"
        m = c.take(r"\b(?:materiales|capas|materials|layers|construction)\s+(?:del estilo|de estilo|de la casa|of the|of|"
                   r"of a|like a|como (?:una casa|la casa)?)\s*(?:style\s+)?(cottage|medieval|modern|moderno|moderna|"
                   r"rustico|rustica|de campo)\b(?:\s+(?:style|house))?")
        if m:
            add("set_assembly", preset=STYLES[m.group(1)])
        # a vapour barrier: "pon barrera de vapor en la cubierta", "no vapour barrier"
        m = c.take(r"\b(?:(sin|quita(?:le)? la|elimina la|no|remove the|without)\s+)?(?:una\s+|a\s+|la\s+|the\s+)?"
                   r"(?:barrera (?:contra el |de |anti)?vapor|vapou?r barrier)\b")
        if m:
            off = bool(m.group(1)) or verb == "remove"
            add("set_vapour_barrier", **dict({"element": self.element(c)}, **({"on": False} if off else {})))
        # windows: glazing and frame
        win = {}
        for key, words in materials.GLAZING_WORDS.items():
            m = c.take(r"(?:\b(?:las\s+|the\s+)?(?:ventanas?|windows?|ventanales?)\s+(?:de|con|with|to|a)\s+)?\b(?:" +
                       words + r")\b")
            if m:
                win["glazing"] = key
                break
        for key, words in materials.FRAME_WORDS.items():
            m = c.take(r"(?:\b(?:las\s+|the\s+)?(?:ventanas?|windows?|carpinterias?|marcos?|frames?)\s+"
                       r"(?:de|con|with|to|in|en)\s+)?\b(?:" + words + r")\b(?:\s+(?:frames?|windows?))?")
            if m:
                win["frame"] = key
                break
        if win:
            c.take(r"\b(?:las ventanas|ventanas|the windows|windows)\b")
            add("set_windows", **win)
        # the site
        site = {}
        m = c.take(r"\b(?:zona climatica|zona|climate zone|zone)\s*[:=]?\s*(alfa\s*[1-4]|α\s*[1-4]|[a-e]\s*[1-4]c?)\b")
        if m:
            site["zone"] = m.group(1).replace(" ", "").upper().replace("ALFA", "alfa")
        m = c.find(r"\b(?:en|in|esta en|is in|located in|situada en|ubicada en)\s+(?P<p>" + PROVINCE + r")\b"
                   r"(?:[\s,]+(?:a|at)\s+" + NUM + r"\s*m(?:etros|etres|eters)?\b)?")
        if m:
            c.cut(m)
            site["province"] = climate.province(m.group("p"))
            if m.group(2):
                site["altitude"] = num(m.group(2))
        m = c.take(NUM + r"\s*m(?:etros|etres|eters)?\s+(?:de altitud|de altura sobre el nivel del mar|sobre el nivel "
                   r"del mar|above sea level|de altitud sobre el nivel del mar)\b") \
            or c.take(r"\b(?:altitud|altitude)\s*(?:de|of|=|:)?\s*" + NUM + r"\s*m?\b")
        if m:
            site["altitude"] = num(m.group(1))
        m = c.take(r"\b(?:orientada|orientado|mirando|mira|da|faces|facing|oriented)\s+(?:al|hacia el|a|to the|to)?\s*"
                   r"(norte|sur|este|oeste|noreste|noroeste|sureste|suroeste|north|south|east|west|northeast|"
                   r"northwest|southeast|southwest)\b")
        if m:
            site["facing"] = FACINGS[m.group(1)]
            c.take(r"\b(?:la fachada principal|la fachada|la puerta|la casa|the front|the house|the door)\b")
        m = c.take(r"\b(?:norte|north)\s+(?:a|at|=|:)\s*" + NUM + r"\s*(?:grados|degrees|deg|°)")
        if m:
            site["north"] = num(m.group(1))
        for key in ("n50", "q50"):
            m = c.take(r"\b" + key + r"\s*(?:de|of|=|:|a|is)?\s*" + NUM)
            if m:
                site[key] = num(m.group(1))
        m = c.find(r"\b(?:obstruccion(?:es)?|obstaculos?|edificios? (?:de )?enfrente|obstructions?|"
                   r"buildings? opposite)\s*(?:de|of|a|at|=|:)?\s*" + NUM + r"\s*(?:grados|degrees|deg|°)?")
        if m:
            c.cut(m)
            site["obstruction"] = num(m.group(1))
        m = c.find(r"\b(?:ruido(?: exterior| de la calle| del trafico)?|ld|outdoor noise|traffic noise|noise)\s*"
                   r"(?:de|of|=|:|a|is)?\s*" + NUM + r"\s*(?:dba|db)?\b")
        if m:
            c.cut(m)
            site["ld"] = num(m.group(1))
        if site:
            c.take(r"\b(?:la casa|the house|esta|is)\b")
            add("set_site", **site)

    def element(self, c, text=None):
        """The construction element a clause speaks of (exterior walls when it does not say)."""
        low = fold(text) if text is not None else c.low
        for element, words in ELEMENTS:
            m = re.search(r"\b(?:" + words + r")\b", low)
            if m:
                if text is None:
                    c.cut(m)
                return element
        return "exterior_wall"

    # walls ---------------------------------------------------------------------------------

    def walls(self, c, verb, h, add):
        wall_word = r"(?:pared|paredes|muro|muros|wall|walls|tabique)"
        m = c.find(r"\b" + wall_word + r"\s+(?:entre|between)\s+(?:el |la |the )?(.+?)\s+(?:y|and)\s+"
                   r"(?:el |la |the )?(.+?)\s*$")
        if m and verb == "remove":
            a = self.ref(c, m.group(1), h, m.start(1))
            b = self.ref(c, m.group(2), h, m.start(2))
            c.cut(m)
            add("delete_wall", between=[a, b])
            return
        m = c.find(r"\b(?:L\d+_[a-z0-9_-]+:[a-z]+(?:_\d+)?)", re.I)
        if m:
            wall = self.wall_id(h, c.text[m.start():m.end()])
            if verb == "remove":
                c.cut(m)
                add("delete_wall", wall=wall)
                return
            n = c.find(r"\b(?:mueve|move|desplaza|shift)\b.*?" + AMOUNT + r"(?:\s+(?:hacia |al |to the )?"
                       r"(norte|sur|este|oeste|north|south|east|west))?")
            if n:
                offset = amount(n.group(1)) * (-1 if n.group(2) and SIDES[n.group(2)] in ("south", "west") else 1)
                c.cut(m)
                c.cut(n)
                add("modify_wall", wall=wall, offset=offset)
                return
        m = c.find(r"\b(?:divide|split|separa)\s+(?P<w>(?:el |la |the )?(?:" + ROOM_WORD + r"|[a-z][a-z0-9_-]*))")
        if m:
            add("split_room", room=self.ref(c, m.group("w"), h, m.start("w")))
            c.cut(m)
            c.take(r"\b(?:en dos|in two|in half|por la mitad|con una pared|with a wall)\b")
        thickness = value_after(c, r"wall thickness|walls? (?:are |is )?thick|grosor de (?:las |los )?"
                                   r"(?:paredes|pared|muros|muro)|espesor de (?:las |los )?(?:paredes|pared|muros|muro)")
        if thickness:
            add("wall_thickness", thickness=thickness / 100.0 if thickness > 1 else thickness)

    # stairs (blender/model/stairs.py): add one (its type, its room), change its type, move,
    # turn or remove it ------------------------------------------------------------------------

    def stairs(self, c, verb, h, u, add):
        m = c.find(STAIR.pattern)
        if not m:
            return
        kind = None
        for t, words in STAIR_TYPES:
            found = c.find(words)
            if found:
                kind = t
                c.cut(found)
                break
        c.cut(m)
        move = MOVE_PIECE.search(c.low)
        own = ADD.search(c.low) or REMOVE.search(c.low)
        if REMOVE.search(c.low) or (verb == "remove" and not own):
            c.take(REMOVE.pattern)
            add("remove_stair")
            return
        if move and not ADD.search(c.low):
            c.cut(move)
            slots = {}
            where = (r"\s+(?:hacia el |hacia |al |a la |to the |)\s*(norte|sur|este|oeste|north|south|"
                     r"east|west|izquierda|derecha|left|right)\b")
            cm = c.take(r"\b(\d+(?:[.,]\d+)?)\s*(?:cm|centimetros?|centimetres?|centimeters?)" + where)
            step = cm or c.take(AMOUNT + where)
            if step:
                d = num(step.group(1)) / 100.0 if cm else amount(step.group(1))
                side = {"izquierda": "west", "left": "west", "derecha": "east", "right": "east"}.get(
                    step.group(2), SIDES.get(step.group(2)))
                slots["dx"], slots["dy"] = {"east": (d, 0), "west": (-d, 0), "north": (0, d),
                                            "south": (0, -d)}[side]
            if re.search(r"gira|rota|turn|rotate|vuelta", move.group(0)):
                deg = c.take(r"\b(\d+)\s*(?:grados|degrees|deg)\b")
                slots["turn"] = int(deg.group(1)) if deg else (
                    180 if c.take(r"\b(media vuelta|half|da la vuelta|dale la vuelta)\b") or "vuelta" in move.group(0)
                    else 90)
            ref = self.find_ref(c, h, u)
            if ref:
                slots["room"] = ref
            add("move_stair", **slots)
            return
        if (verb == "add" or ADD.search(c.low)) and not (STAIR_CHANGE.search(c.low) and h.stairs and not ADD.search(c.low)):
            c.take(ADD.pattern)
            ref = self.find_ref(c, h, u, pronoun=True)
            slots = {"type": kind or "straight"}
            if ref:
                slots["room"] = ref
            add("add_stair", **slots)
            return
        if kind:
            c.take(STAIR_CHANGE.pattern)
            add("set_stair_type", type=kind)


    def interior(self, c, verb, h, u, add):
        whole = r"\b(?:toda la casa|la casa entera|la casa|todo|everything|the whole house|the house|whole house)\b"
        m = c.find(FURNISH.pattern)
        if m:
            c.cut(m)
            everything = c.take(whole)
            ref = None if everything else self.find_ref(c, h, u)
            add("auto_furnish", **({"room": ref} if ref else {}))
            return
        m = c.find(CLEAR_FURNITURE.pattern)
        if m and (re.search(r"muebles|furniture|vacia|empty|desamuebla", m.group(0))):
            c.cut(m)
            everything = c.take(whole)
            ref = None if everything else self.find_ref(c, h, u)
            add("clear_furniture", **({"room": ref} if ref else {}))
            return
        m = KIND_IS.search(c.low)
        if m and not ADD.search(c.low) and not REMOVE.search(c.low):
            kind = next(k[2:] for k, v in m.groupdict().items() if v)
            head = Clause(c.text, c.low[:m.start()], c.start)
            ref = self.find_ref(head, h, u)
            if ref is not None:
                c.cut(m)
                c.low = head.low + c.low[m.start():]
                add("set_room_kind", room=ref, kind=kind)
                return
        best = None
        for t, pattern in PIECES:
            for found in pattern.finditer(c.low):
                key = (found.start(), -(found.end() - found.start()))
                if best is None or key < best[0]:
                    best = (key, t, found)
        if best is None:
            return
        _, t, m = best
        move = MOVE_PIECE.search(c.low)
        if verb not in ("add", "remove") and not move:
            return
        before = re.search(COUNT + r"\s+(?:(?:mas|more|otr[oa]s?)\s+)?$", c.low[:m.start()])
        n = count(before.group(1)) if before else 1
        if before:
            c.cut(before, 1)
        c.cut(m)
        if move:
            c.cut(move)
            ref = self.find_ref(c, h, u)
            slots = {"item": t}
            if ref:
                slots["room"] = ref
            where = (r"\s+(?:hacia el |hacia |al |a la |to the |)\s*(norte|sur|este|oeste|north|south|"
                     r"east|west|izquierda|derecha|left|right)\b")
            cm = c.take(r"\b(\d+(?:[.,]\d+)?)\s*(?:cm|centimetros?|centimetres?|centimeters?)" + where)
            step = cm or c.take(AMOUNT + where)
            if step:
                d = num(step.group(1)) / 100.0 if cm else amount(step.group(1))
                side = {"izquierda": "west", "left": "west", "derecha": "east", "right": "east"}.get(
                    step.group(2), SIDES.get(step.group(2)))
                slots["dx"], slots["dy"] = {"east": (d, 0), "west": (-d, 0), "north": (0, d),
                                            "south": (0, -d)}[side]
            if re.search(r"gira|rota|turn|rotate|vuelta", move.group(0)) or c.find(r"\b(?:\d+\s*(?:grados|degrees)|media vuelta|half)\b"):
                deg = c.take(r"\b(\d+)\s*(?:grados|degrees|deg)\b")
                slots["turn"] = int(deg.group(1)) if deg else (180 if c.take(r"\b(media vuelta|half|da la vuelta|dale la vuelta)\b")
                                                              or "vuelta" in move.group(0) else 90)
            add("move_furniture", **slots)
            return
        ref = self.find_ref(c, h, u, pronoun=True)
        slots = {"type": t}
        if ref:
            slots["room"] = ref
        if verb == "remove":
            slots = {"item": t, **({"room": ref} if ref else {})}
            for _ in range(min(n, 6)):
                add("remove_furniture", **slots)
            return
        for _ in range(min(n, 6)):
            add("add_furniture", **slots)

    # rooms ---------------------------------------------------------------------------------

    def rooms(self, c, verb, h, u, add):
        kinds = "|".join("(?P<%s>%s)" % (k, t[2]) for k, t in ROOM_TYPES.items())
        if verb == "add" and not c.find(r"\b(puertas?|doors?|ventanas?|windows?|ventanales?|arboles?|trees?)\b"):
            m = c.find(r"(?:\b" + COUNT + r"\s+)?(?:(?:mas|more|new|nuevos?|nuevas?|grandes?|big|large|small|"
                       r"pequenos?|pequenas?)\s+)?\b(?:" + kinds + r"|(?P<generic>" + GENERIC + r"))\b")
            if m and not re.search(r"\b(planta|piso|floor|storey)\b", c.low[max(0, m.start() - 2):m.start()]):
                kind = next((k for k in ROOM_TYPES if m.group(k)), None)
                n = count(m.group(1)) if m.group(1) else 1
                slots = {"kind": kind or "room", "count": n}
                c.cut(m)
                size = c.take(r"\b(?:de|of)?\s*" + NUM + r"\s*(?:m)?\s*(?:x|×|por|by)\s*" + NUM + r"\s*m?\b")
                if size:
                    slots["width"], slots["depth"] = num(size.group(1)), num(size.group(2))
                big = c.take(r"\b(grandes?|big|large|amplios?|amplias?|enormes?|huge)\b")
                small = c.take(r"\b(pequenos?|pequenas?|small|little|chicos?|chicas?)\b")
                if big or small:
                    slots["size"] = "large" if big else "small"
                side = c.take(r"\b" + SIDE)
                if side:
                    slots["side"] = SIDES[side.group(1)]
                level = c.take(r"\b(?:en la planta|en el piso|on floor|on level|upstairs|arriba)\s*(\d)?")
                if level:
                    slots["level"] = int(level.group(1)) if level.group(1) else 1
                named = c.take(r"\b(?:llamad[oa]|called|named)\s+\"?([a-z][a-z0-9_-]*)")
                if named:
                    slots["name"] = named.group(1)
                add("add_room", **slots)
                return
        if verb == "remove":
            m = c.find(r"\b(?:el |la |los |las |the |a |an |un |una )?(?:" + ROOM_WORD + r")\b(?:\s+([a-z][a-z0-9_-]*))?")
            if m and not c.find(r"\b(puertas?|doors?|ventanas?|windows?|pared|paredes|wall|walls)\b"):
                add("delete_room", room=self.ref(c, c.low[m.start():m.end()], h, m.start(), level=self.level(c)))
                c.cut(m)
                return
        move = c.find(r"\b(?:mueve|move|desplaza|shift|lleva)\b")
        if move:
            m = c.find(AMOUNT + r"\s+(?:hacia el |hacia |al |to the |)\s*(norte|sur|este|oeste|north|south|east|west)\b")
            if m:
                room = self.ref(c, c.low[move.end():m.start()], h, move.end(), level=self.level(c))
                side, d = SIDES[m.group(2)], amount(m.group(1))
                dx, dy = {"east": (d, 0), "west": (-d, 0), "north": (0, d), "south": (0, -d)}[side]
                c.cut(m)
                c.cut(move)
                add("move_room", room=room, dx=dx, dy=dy)
                return
        # resize: a room and a comparative ("1.5 m wider") or a size ("de 5 x 4", "5 m wide")
        comparative = c.find(r"\b(mas anch[oa]|wider|mas estrech[oa]|menos anch[oa]|narrower|"
                             r"mas profund[oa]|mas larg[oa]|deeper|longer|menos profund[oa]|mas cort[oa]|"
                             r"shallower|shorter|mas grande|bigger|larger|agranda\w*|amplia\w*|enlarge|"
                             r"mas pequen[oa]|smaller|reduce\w*|encoge|shrink)\b")
        size = c.find(r"\b(?:de|to|a)?\s*" + NUM + r"\s*(?:m)?\s*(?:x|×|por|by)\s*" + NUM + r"\s*m?\b")
        wide = c.find(NUM + r"\s*m?\s+(?:de ancho|wide|de fondo|deep|de largo|long)\b")
        if comparative or size or wide:
            ref = self.find_ref(c, h, u)
            if ref is None:
                return
            slots = {"room": ref}
            if comparative:
                word = comparative.group(1)
                a = c.find(AMOUNT)
                d = amount(a.group(1)) if a else 1.0
                if re.search(r"estrech|menos|narrower|shallower|shorter|cort|pequen|smaller|reduc|encoge|shrink", word):
                    d = -d
                if re.search(r"anch|wider|estrech|narrower", word):
                    slots["width_delta"] = d
                elif re.search(r"profund|larg|deeper|longer|shallower|shorter|cort", word):
                    slots["depth_delta"] = d
                else:
                    slots["width_delta"] = slots["depth_delta"] = d
                c.cut(comparative)
                if a:
                    c.cut(a)
            elif size:
                slots["width"], slots["depth"] = num(size.group(1)), num(size.group(2))
                c.cut(size)
            else:
                key = "width" if re.search(r"ancho|wide", wide.group(0)) else "depth"
                slots[key] = num(wide.group(1))
                c.cut(wide)
            c.take(r"\b(?:haz|hazla|hazlo|make|pon|deja|set)\b")
            add("resize_room", **slots)

    # doors and windows ---------------------------------------------------------------------

    def openings(self, c, verb, h, u, add):
        for kind, word in (("door", r"puertas?|doors?"), ("window", r"ventanas?|windows?|ventanales?")):
            m = c.find(r"(?:\b" + COUNT + r"\s+)?(?:(?:mas|more|nuevas?|new|grandes?|big|large|small|"
                       r"pequenas?|medianas?|medium)\s+)?\b(" + word + r")\b")
            if not m or verb not in ("add", "remove") and not re.search(r"\b(mas|more)\b", c.low):
                continue
            noun = m.group(2)
            plural = noun in ("puertas", "doors", "ventanas", "windows", "ventanales")
            n = count(m.group(1)) if m.group(1) else None
            inner = c.low[m.start():m.end()]
            c.cut(m)
            slots = {}
            if kind == "window":
                after = c.take(r"\b(grandes?|big|large|pequenas?|small|little|medianas?|medium)\b")
                found = after.group(1) if after else next((w for w in ("grande", "large", "big", "pequena", "small",
                                                                         "mediana", "medium") if w in inner), None)
                if "ventanal" in inner:
                    found = "large"
                if found:
                    slots["size"] = ("large" if found.startswith(("grand", "large", "big", "ventanal"))
                                     else "small" if found.startswith(("pequen", "small", "little")) else "medium")
            room = self.find_ref(c, h, u, pronoun=True)
            if room is not None:
                slots["room"] = room
            if n is None and plural:
                if verb == "remove" and room is not None:
                    n = "all"
                else:
                    where = (" (%s)" % room.get("name", room.get("words"))) if room else ""
                    things = ("doors", "windows")[kind == "window"], ("puertas", "ventanas")[kind == "window"]
                    raise Ask(Question(
                        ("How many %s%s?" % (things[0], where), "¿Cuántas %s%s?" % (things[1], where)),
                        [(str(k), self.with_count(u.raw, c, m, k)) for k in (1, 2, 3)]))
            slots["count"] = n or 1
            add(("remove_" if verb == "remove" else "add_") + kind, **slots)

    def with_count(self, text, c, m, k):
        """The sentence again with k before the noun of the match (the options of a question)."""
        at = c.start + m.start(2)
        head = re.sub(r"\b(unas|unos|some|las|los|the)\s*$", "", text[:at], flags=re.I)
        tail = text[at:]
        if k == 1:  # "1 ventana grande", "1 window"
            tail = re.sub(r"^(\w+?)(es|s)\b", lambda w: w.group(1) + ("" if w.group(1).lower().endswith(
                ("ventana", "puerta", "window", "door")) else w.group(2)), tail, count=1)
            tail = re.sub(r"\b(grande|pequeña|pequena|mediana)s\b", r"\1", tail, count=1)
        return (head.rstrip() + " %d " % k + tail).strip()

    # roof ------------------------------------------------------------------------------------

    def roof(self, c, h, add):
        slots = {}
        pitch = value_after(c, r"pitch|slope|pendiente|inclinacion|angulo")
        if pitch is None:
            m = c.take(r"(?:" + NUM + r"\s*(?:grados|degrees|deg)\s+)?\b(steeper|mas inclinado|mas pendiente|mas empinado|"
                       r"flatter|less steep|menos inclinado|menos pendiente)\b")
            if m:
                d = num(m.group(1)) if m.group(1) else 5.0
                pitch = float(h.roof.pitch) + (-d if re.search(r"flatter|less|menos", m.group(2)) else d)
                c.take(r"\b(?:haz|make|el tejado|the roof|tejado|roof)\b")
        if pitch is not None:
            slots["pitch"] = pitch
        overhang = value_after(c, r"overhang|eaves|alero|aleros|voladizo")
        if overhang is not None:
            slots["overhang"] = overhang
        # the type of roof: "tejado a cuatro aguas", "flat roof", "tejado a dos aguas"
        m = c.take(r"\b(?:(?:un |el |a |the )?(?:tejado|cubierta|roof)\s+)?(a cuatro aguas|cuatro aguas|hip(?:ped)?|"
                   r"plan[oa]|flat|a dos aguas|dos aguas|gable)(?:\s+(?:roof|tejado))?\b")
        if m and (re.search(r"tejado|cubierta|roof|aguas|hip|gable", m.group(0))):
            kind = m.group(1)
            slots["type"] = ("hip" if re.search(r"cuatro|hip", kind) else
                             "flat" if re.search(r"plan|flat", kind) else "gable")
            if slots["type"] == h.roof.type and len(slots) == 1:
                slots = {}
        if slots:
            add("modify_roof", **slots)
        c.take(r"\b(?:tejado a dos aguas|a dos aguas|gable roof|gable)\b")

    # environment -----------------------------------------------------------------------------

    def environment(self, c, verb, h, add):
        terrain = {"size": value_after(c, r"terrain|terreno"), "relief": value_after(c, r"relief|hills|relieve|colinas")}
        terrain = {k: v for k, v in terrain.items() if v is not None}
        if terrain:
            add("terrain", **terrain)
        if c.take(r"\b(no path|without (?:a )?path|sin camino|quita el camino|remove the path)\b"):
            add("path", path=False)
        elif c.take(r"\b(add a path|with a path|con camino|anade un camino|pon un camino|un camino|a path)\b"):
            add("path", path=True)
        if c.take(r"\b(no grass|without grass|sin hierba|sin cesped)\b"):
            add("grass", grass=False)
        elif c.take(r"\b(add grass|with grass|con hierba|anade hierba|pon hierba|hierba|grass)\b"):
            add("grass", grass=True)
        m = c.take(COUNT + r"\s+(?:rocks?|rocas?|piedras)\b")
        if m:
            add("rocks", rocks=count(m.group(1)))
        # a tree at a place: "pon un árbol en (12, -3)", "add a tree at 4.5 20"
        m = c.take(r"\b(?:an? |un |el |the )?(?:trees?|arbol)\s+(?:at|en|a)\s*\(?\s*" + SNUM
                   + r"(?:\s*;\s*|,\s+|\s+)" + SNUM + r"\s*\)?")
        if m:
            if verb == "remove":
                add("remove_tree", x=num(m.group(1)), y=num(m.group(2)))
            else:
                add("add_trees", count=1, x=num(m.group(1)), y=num(m.group(2)))
        elif verb == "remove" and c.find(r"\b(trees?|arboles?|arbol)\b"):
            m = c.take(r"(?:\b" + COUNT + r"\s+)?(?:trees?|arboles?|arbol)\b")
            if m:
                add("remove_tree", count=count(m.group(1)) if m.group(1) else 1)
        if verb == "add" or c.find(r"\b(plant|planta|one more|otro|mas|more)\b.{0,12}\b(trees?|arboles?)\b"):
            m = c.take(r"(?:\b" + COUNT + r"\s+)?(?:more |mas )?(?:trees?|arboles?)\b")
            if m:
                add("add_trees", count=count(m.group(1)) if m.group(1) else 1)

    # the house -------------------------------------------------------------------------------

    def house(self, c, verb, h, u):
        """create_house / modify_house: the changes of the whole house (edits.change_house)."""
        ops = {}
        m = c.take(r"\b(?:name|nombre|call it|llamala)\s*[:=]?\s*\"?([a-z0-9][a-z0-9_-]{0,39})")
        if m:
            ops["name"] = m.group(1)
        m = c.find(COUNT + r"\s+(?:floors?|storeys?|stories|levels?|plantas?|pisos?|niveles?|alturas)\b") \
            or c.find(r"\b(?:floors?|storeys?|plantas?|pisos?)\s*[:=]?\s*(\d+)\b")
        if verb == "add" and c.find(r"\b(floor|storey|planta|piso)\b") and not m:
            ops["floors"] = len(h.floors) + 1
            c.take(r"\b(floor|storey|planta|piso)\b")
        elif verb == "remove" and c.find(r"\b(floor|storey|planta|piso)\b") and not m:
            ops["floors"] = len(h.floors) - 1
            c.take(r"\b(floor|storey|planta|piso)\b")
        elif m:
            n = count(m.group(1))
            if verb == "add":  # "añade una planta", "add 2 more floors"
                n += len(h.floors)
            ops["floors"] = n
            c.cut(m)
        m = c.take(r"\b" + NUM + r"\s*(?:m)?\s*(?:x|×|por|by)\s*" + NUM + r"\b")
        if m:
            ops["width"], ops["depth"] = num(m.group(1)), num(m.group(2))
        else:
            m = c.take(r"\b" + NUM + r"\s*(?:m2|m 2|sq ?m|square met\w*|metros cuadrados|metros2)")
            if m:
                ops["area"] = num(m.group(1))
            width = value_after(c, r"width|wide|ancho|anchura")
            depth = value_after(c, r"depth|deep|fondo|profundidad|long|largo")
            if width:
                ops["width"] = width
            if depth:
                ops["depth"] = depth
            comparative = c.take(r"\b(bigger|larger|mas grande|smaller|mas pequen[oa]|mas chica|wider|mas anch[oa]|"
                                 r"narrower|mas estrech[oa]|deeper|longer|mas profund[oa]|mas larg[oa])\b")
            if comparative and not ops.get("width") and not ops.get("depth"):
                word = comparative.group(1)
                a = c.take(AMOUNT)
                w, d = float(h.width), float(h.depth)
                if a:
                    step = amount(a.group(1))
                    grow = -step if re.search(r"small|pequen|chica|narrow|estrech", word) else step
                    if re.search(r"bigger|larger|grande|small|pequen|chica", word):
                        w, d = w + grow, d + grow
                    elif re.search(r"wide|anch|narrow|estrech", word):
                        w += grow
                    else:
                        d += grow
                elif re.search(r"bigger|larger|grande", word):
                    w, d = round(w * 1.2 * 2) / 2, round(d * 1.2 * 2) / 2
                elif re.search(r"small|pequen|chica", word):
                    w, d = round(w * 0.8 * 2) / 2, round(d * 0.8 * 2) / 2
                elif re.search(r"wide|anch", word):
                    w += 2
                elif re.search(r"narrow|estrech", word):
                    w -= 2
                else:
                    d += 2
                ops["width"], ops["depth"] = round(w, 2), round(d, 2)
        m = c.take(COUNT + r"\s+(rooms?|bedrooms?|habitaciones?|dormitorios?|cuartos?)\b")
        if m:
            key = "bedrooms" if m.group(2).startswith(("bed", "dorm")) else "rooms"
            ops[key] = count(m.group(1))
            if u.lang == 1:
                ops["language"] = "es"
        height = value_after(c, r"floor height|ceiling|altura de planta|altura")
        if height:
            ops["floor_height"] = height
        m = c.take(r"\b(?:style|estilo)\s*[:=]?\s*(cottage|rustic|rustico|rustica|medieval|modern|moderno|moderna|"
                   r"fantasy|fantasia|fantastica|fantastico)\b") \
            or c.take(r"\b(medieval|modern|moderno|moderna|rustic|rustico|rustica|de campo|campestre|"
                      r"fantasy|fantasia|fantastica|fantastico|de cuento|fairy tale)\b")
        if m:
            ops["style"] = STYLES[m.group(1)]
        m = c.take(r"\b(?:stone walls?|muros? de piedra|paredes de piedra)\s*[:=]?\s*(on|off|yes|no|si)?\b")
        if m or c.take(r"\b(sin piedra|no stone)\b"):
            ops["stone_walls"] = bool(m) and (m.group(1) or "on") in ("on", "yes", "si")
        if c.take(r"\b(no trees|sin arboles)\b"):
            ops["trees"] = 0
        else:
            m = c.take(COUNT + r"\s+(?:trees?|arboles?)\b") or c.take(r"\b(?:trees?|arboles?)\s*[:=]?\s*(\d+)\b")
            if m:
                ops["trees"] = count(m.group(1))
        m = c.take(r"\b(?:seed|semilla)\s*[:=]?\s*(\d+)\b")
        if m:
            ops["seed"] = int(m.group(1))
        elif c.take(r"\b(another layout|other layout|otra variacion|otra version|shuffle|baraja)\b"):
            ops["seed"] = int(h.seed) + 1
        return ops

    # -- intents -> commands ------------------------------------------------------------------

    def resolve(self, intent, h, u, c):
        s = dict(intent.slots)
        n = intent.name
        if n == "add_room":
            return self.add_rooms(s, h, u)
        if n in ("add_stair", "move_stair", "remove_stair", "set_stair_type"):
            command = {"action": n}
            if "room" in s:
                name, level = self.pick(s.pop("room"), h, u, c)
                command["room"] = name
                if level is not None and n == "add_stair":
                    command["level"] = level
            turn = s.pop("turn", None)
            command.update(s)
            if turn is not None and h.stairs:
                stair = h.stairs[-1] if len(h.stairs) == 1 else None
                if stair is not None:
                    command["rotation"] = furniture_catalogue.rotation(stair.rotation + int(turn))
            return [command]
        if n in ("auto_furnish", "clear_furniture", "set_room_kind", "add_furniture",
                 "remove_furniture", "move_furniture"):
            command = {"action": n}
            if "room" in s:
                name, level = self.pick(s.pop("room"), h, u, c)
                command["room"] = name
                if level is not None:
                    command["level"] = level
            turn = s.pop("turn", None)
            command.update(s)
            if turn is not None:
                found = [p for p in interior_layout.furnish(h).pieces()
                         if (p.id == s["item"] or p.type == s["item"])
                         and ("room" not in command or p.room == command["room"])]
                if found:
                    command["rotation"] = furniture_catalogue.rotation(found[-1].rotation + int(turn))
            return [command]
        if n == "delete_room":
            name, level = self.pick(s["room"], h, u, c)
            u.focus = None
            return [dict({"action": "delete_room", "name": name}, **({"level": level} if level is not None else {}))]
        if n == "resize_room":
            name, level = self.pick(s.pop("room"), h, u, c)
            command = dict({"action": "resize_room", "name": name}, **s)
            if "width_delta" in s or "depth_delta" in s:
                command["push"] = True
            if level is not None:
                command["level"] = level
            return [command]
        if n == "move_room":
            name, level = self.pick(s.pop("room"), h, u, c)
            return [dict({"action": "move_room", "name": name, "dx": s["dx"], "dy": s["dy"]},
                         **({"level": level} if level is not None else {}))]
        if n in ("add_door", "add_window", "remove_door", "remove_window"):
            command = {"action": n}
            if "room" in s:
                name, level = self.pick(s.pop("room"), h, u, c)
                command["room"] = name
                if level is not None:
                    command["level"] = level
            k = s.get("count", 1)
            if k == "all":
                level = command.get("level", self._level_of(h, command["room"]))
                ids = {w["id"] for w in edits.walls(h) if command["room"] in w["rooms"] and w["level"] == level}
                f = h.floor(level)
                k = max(1, sum(1 for op in (f.doors if n.endswith("door") else f.windows) if op.wall in ids))
            if s.get("size"):
                command["size"] = s["size"]
            if n.endswith("door"):  # the door tools have no count
                return [dict(command) for _ in range(int(k))]
            if k != 1:
                command["count"] = k
            return [command]
        if n == "delete_wall":
            if "wall" in s:
                return [{"action": "delete_wall", "wall": s["wall"]}]
            (a, la), (b, lb) = (self.pick(r, h, u, c) for r in s["between"])
            for w in edits.walls(h):
                if set(w["rooms"]) == {a, b} and not w["exterior"]:
                    return [{"action": "delete_wall", "wall": w["id"]}]
            u.notes.append(("Rooms %s and %s share no wall." % (a, b), "%s y %s no comparten ninguna pared." % (a, b)))
            return []
        if n == "modify_wall":
            return [{"action": "modify_wall", "wall": s["wall"], "offset": s["offset"]}]
        if n == "split_room":
            name, level = self.pick(s["room"], h, u, c)
            f, r = edits.find_room(h, name, level)
            along_x = float(r.width) >= float(r.depth)
            at = round((float(r.x) + float(r.width) / 2) if along_x else (float(r.y) + float(r.depth) / 2), 2)
            command = {"action": "create_wall", "room": name, ("x" if along_x else "y"): at}
            if level is not None:
                command["level"] = level
            return [command]
        if n == "wall_thickness":
            return [{"action": "modify_wall", "wall": f.walls()[0].id, "thickness": s["thickness"]}
                    for f in sorted(h.floors, key=lambda f: f.level)]
        if n == "set_insulation" and "thickness" not in s:
            # "paredes de ladrillo con lana mineral": the insulation it has, or 8 cm
            a = construction.effective(h).assembly(s["element"])
            i = a.insulation()
            s["thickness"] = float(a.layers[i].thickness) if i is not None else 0.08
        if n in construction.TOOLS:
            return [dict({"action": n}, **s)]
        if n == "modify_roof":
            return [dict({"action": "modify_roof"}, **s)]
        if n == "terrain":
            now = {k: v for k, v in h.terrain.to_dict().items() if k != "trees"}  # trees stay
            return [dict({"action": "create_terrain"}, **dict(now, **s))]
        if n == "path":
            return [{"action": "add_path", "path": s["path"]}]
        if n == "grass":
            return [{"action": "add_vegetation", "grass": s["grass"]}]
        if n == "rocks":
            return [{"action": "add_vegetation", "rocks": s["rocks"]}]
        if n == "add_trees":
            return [dict({"action": "add_tree"}, **s)]
        if n == "remove_tree":
            return [dict({"action": "remove_tree"}, **s)]
        return []

    def add_rooms(self, s, h, u):
        kind, n = s["kind"], int(s.get("count", 1))
        if not 1 <= n <= 6:
            raise Ask(Question(("At most 6 rooms at a time.", "Como mucho 6 habitaciones cada vez."), []))
        names = {r.name for f in h.floors for r in f.rooms}
        out = []
        width, depth = (s.get("width"), s.get("depth"))
        if width is None:
            width, depth = ROOM_TYPES[kind][4] if kind in ROOM_TYPES else (4.0, 3.0)
            factor = {"large": 1.3, "small": 0.75}.get(s.get("size"), 1.0)
            width, depth = (max(1.5, round(width * factor * 2) / 2), max(1.5, round(depth * factor * 2) / 2))
        level = s.get("level", 0)
        previous = None
        for i in range(n):
            command = {"action": "create_room"}
            name = s.get("name") if n == 1 else None
            if name is None and kind in ROOM_TYPES:
                base = ROOM_TYPES[kind][u.lang]
                name, k = base, 1
                while name in names:
                    k += 1
                    name = "%s_%d" % (base, k)
            if name:
                command["name"] = name
                names.add(name)
            if level:
                command["level"] = level
            command["width"], command["depth"] = width, depth
            if previous is None:
                if s.get("side"):
                    command["side"] = s["side"]
            else:  # the next ones beside the first, in a row along its side
                side = s.get("side", "east")
                px, py = previous
                if side in ("north", "south"):
                    command["x"], command["y"] = round(px + width * i, 3), py
                else:
                    command["x"], command["y"] = px, round(py + depth * i, 3)
            out.append(command)
            if previous is None and n > 1:
                probe, _ = self.try_run(h, [command])
                if probe is None:
                    return out + [dict(command, name="%s_%d" % (name or "room", j + 2)) for j in range(n - 1)]
                r = probe.floor(level).rooms[-1]
                previous = (float(r.x), float(r.y))
        made, _ = self.try_run(h, out)
        if made is not None:
            new = [r.name for f in made.floors for r in f.rooms if not any(
                o.name == r.name for g_ in h.floors if g_.level == f.level for o in g_.rooms)]
            u.focus = new[-1] if new else u.focus
        return out

    def try_run(self, h, commands_):
        try:
            return cmds.execute(h, commands_, self.examples)
        except cmds.CommandError:
            return None, None

    # -- the rooms a clause names ---------------------------------------------------------------

    def level(self, c):
        m = c.take(r"\b(?:de la |en la |on |of )?(?:planta|piso|floor|level)\s+(\d)\b")
        return int(m.group(1)) if m else None

    def find_ref(self, c, h, u, pronoun=False):
        """The room a clause names (a name, a kind, 'it'), or None."""
        level = self.level(c)
        if u.focus:  # "añade un porche y pon una ventana en el porche": the porch just made
            for kind, t in ROOM_TYPES.items():
                m = c.find(r"\b(?:%s)\b(?!\s*_)" % t[2])
                if m and fold(u.focus).startswith(t[3]) and c.low[m.start():m.end()] != fold(u.focus):
                    c.cut(m)
                    return {"name": u.focus, "level": level}
        names = sorted({r.name for f in h.floors for r in f.rooms}, key=len, reverse=True)
        for name in names:
            m = re.search(r"(?<![a-z0-9_])" + re.escape(fold(name)) + r"(?![a-z0-9_])", c.low)
            if m:
                c.cut(m)
                return {"name": name, "level": level}
        m = c.find(r"(?:\b(" + "|".join(ORDINALS) + r")\s+)?\b(" + ROOM_WORD + r")\b"
                   r"(?:\s+(\d+)(?![.,]?\d|\s*(?:m\b|metr|x\b|por\b|by\b|veces|times)))?")
        if m:
            ref = self.ref(c, c.low[m.start():m.end()], h, m.start(), level)
            c.cut(m)
            return ref
        if pronoun and u.focus and re.search(r"\b" + IT + r"\b", c.low) or \
                pronoun and u.focus and re.search(r"(ponle|anadele|agregale|dale)", c.low):
            return {"name": u.focus, "level": level}
        return None

    def ref(self, c, words, h, at, level=None):
        """A reference to a room from its words: {"words", "kind", "number", "name", "level"}."""
        lead = len(words) - len(words.lstrip())
        words = words.strip()
        out = {"words": words, "level": level, "at": at + lead + c.start, "len": len(words)}
        for kind, t in ROOM_TYPES.items():
            if re.search(r"\b(?:%s)\b" % t[2], words):
                out["kind"] = kind
        m = re.search(r"\b(" + "|".join(ORDINALS) + r")\b", words)
        n = re.search(r"\b(\d+)\s*$", words)
        if m or n:
            out["number"] = ORDINALS[m.group(1)] if m else int(n.group(1))
        explicit = re.search(r"\b(?:" + GENERIC + r")\s+([a-z][a-z0-9_-]*)\s*$", words)
        if explicit and explicit.group(1) not in WORDS:
            out["name"] = explicit.group(1)
        for name in {r.name for f in h.floors for r in f.rooms}:
            if re.search(r"(?<![a-z0-9_])" + re.escape(fold(name)) + r"(?![a-z0-9_])", words):
                out["name"] = name
        return out

    def pick(self, ref, h, u, c):
        """(room name, level or None) of a reference; a question when it is not one room."""
        if ref.get("name"):
            name = ref["name"]
            real = [(f.level, r.name) for f in h.floors for r in f.rooms if r.name == name]
            if ref.get("level") is None and len(real) > 1:
                raise Ask(self.which(ref, [(n, lv) for lv, n in real], u, c, levels=True))
            return name, ref.get("level")
        rooms = [(r.name, f.level) for f in sorted(h.floors, key=lambda f: f.level) for r in f.rooms
                 if ref.get("level") is None or f.level == ref["level"]]
        kind = ref.get("kind")
        if kind:
            stems = ROOM_TYPES[kind][3]
            kinds = {(r.name, f.level): r.kind for f in h.floors for r in f.rooms}
            found = [(n, lv) for n, lv in rooms if (fold(n).startswith(stems) and kinds.get((n, lv)) in (None, kind))
                     or kinds.get((n, lv)) == kind]
        else:
            found = rooms
        number = ref.get("number")
        if number is not None and found:
            exact = [(n, lv) for n, lv in found if re.search(r"_%d$" % number, n)]
            found = exact or (found[number - 1:number] if number <= len(found) else [])
        if len(found) == 1:
            u.focus = found[0][0]
            same = sum(1 for n, _ in rooms if n == found[0][0]) > 1
            return found[0][0], (found[0][1] if same else ref.get("level"))
        if not found:
            raise Ask(Question(
                ("I find no room \"%s\" in the house. Which one do you mean?" % ref["words"],
                 "No encuentro «%s» en la casa. ¿Qué habitación quieres decir?" % ref["words"]),
                self.options(ref, rooms, u, c)))
        raise Ask(self.which(ref, found, u, c))

    def which(self, ref, found, u, c, levels=False):
        if levels:
            text = ("Room %s is on several floors: which one?" % found[0][0],
                    "Hay una habitación %s en varias plantas: ¿cuál?" % found[0][0])
        else:
            text = ("Which one: %s?" % ", ".join(n for n, _ in found),
                    "¿Cuál: %s?" % ", ".join(n for n, _ in found))
        return Question(text, self.options(ref, found, u, c, levels=levels))

    def options(self, ref, rooms, u, c, levels=False):
        """The sentence again with each room instead of the words of the reference."""
        out = []
        dup = {n for n, _ in rooms if sum(1 for m, _ in rooms if m == n) > 1}
        for name, level in rooms[:6]:
            target = name + ((" de la planta %d" if u.lang else " on floor %d") % level
                             if levels or name in dup else "")
            say = u.raw[:ref["at"]] + target + u.raw[ref["at"] + ref["len"]:]
            out.append((target, re.sub(r"\b(el|la|the)\s+(?=" + re.escape(name) + r"\b)", "", say, count=1)))
        return out

    def wall_id(self, h, words):
        ids = {fold(w["id"]): w["id"] for w in edits.walls(h)}
        return ids.get(fold(words), words)

    def _level_of(self, h, room):
        for f in sorted(h.floors, key=lambda f: f.level):
            if any(r.name == room for r in f.rooms):
                return f.level
        return 0


def value_after(c, names):
    m = c.find(r"\b(?:" + names + r")\b\s*(?:of|de|a|to|=|:|is|es)?\s*" + NUM) \
        or c.find(NUM + r"\s*m?\s+(?:" + names + r")\b")
    if not m:
        return None
    c.cut(m)
    return num(m.group(1))


def understand(text, house, lang=0, focus=None, examples=None, parser=None):
    """``parser`` (RuleParser by default) on the text: an Understanding."""
    return (parser or RuleParser()).understand(text, house, lang=lang, focus=focus, examples=examples)
