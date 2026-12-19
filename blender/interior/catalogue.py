"""The kinds of room and the pieces of furniture (pure Python, no bpy).

A room has a kind (``Room.kind``); without one it comes from its name, in Spanish or English
(``kind_of``): "cocina_2" is a kitchen, "dormitorio" a bedroom, "main" (the one room of
``House.simple``) a living room. The kind chooses the automatic furniture (blender/interior/
layout.py) and the palette of the web view.

A piece of furniture is a type of ``TYPES``: its default size (width along its front, depth
from its back to its front, height), the free space it needs in front of it (``front``: to sit,
open a door, walk) or all around it (``around``: a table, an island, a car) and whether it
stands against a wall. Sizes are metres; every piece can override width, depth and height.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

#: The kinds of room. "other": no automatic furniture.
KINDS = ("living", "kitchen", "dining", "bedroom", "bathroom", "hall", "garage", "office",
         "storage", "porch", "other")

#: Names of each kind, folded (no accents, lower case), Spanish and English: the words of a room
#: name that give its kind (kind_of), and the words of the sentences (service/app/intents.py).
KIND_WORDS: Dict[str, str] = {
    "kitchen": r"cocinas?|kitchens?|kitchenette",
    "dining": r"comedor(?:es)?|dining(?: rooms?)?",
    "bathroom": r"banos?|aseos?|bathrooms?|baths?|toilets?|wc|lavabos?|servicios?",
    "bedroom": r"dormitorios?|bedrooms?|recamaras?|habitacion(?:es)?|cuartos?|alcobas?|solar|"
               r"upper|guest ?rooms?|nursery",
    "hall": r"recibidor(?:es)?|entradas?|vestibulos?|pasillos?|zaguan|entrance|entry|foyer|"
            r"hallways?|corridors?|lobby",
    "garage": r"garajes?|garages?|cocheras?",
    "office": r"despachos?|oficinas?|estudios?|offices?|study|studies|workshop|taller",
    "storage": r"trasteros?|almacen(?:es)?|despensas?|lavaderos?|storage|stores?|pantry|"
               r"pantries|closets?|laundry|utility",
    "porch": r"porches?|porch|terrazas?|verandas?|galerias?",
    "living": r"salon(?:es)?|sala(?: de estar)?|estar|living(?: rooms?)?|lounge|hall|main|"
              r"family rooms?",
}
#: Spanish and English name of each kind (the answers, the web palette).
KIND_NAMES = {
    "living": ("living room", "salón"), "kitchen": ("kitchen", "cocina"),
    "dining": ("dining room", "comedor"), "bedroom": ("bedroom", "dormitorio"),
    "bathroom": ("bathroom", "baño"), "hall": ("hall", "recibidor"), "garage": ("garage", "garaje"),
    "office": ("office", "despacho"), "storage": ("storage", "trastero"),
    "porch": ("porch", "porche"), "other": ("room", "habitación"),
}


def fold(text: str) -> str:
    """Lower case, no accents, ``_`` and ``-`` as spaces."""
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[_\-]+", " ", text)


_KIND_RE = [(kind, re.compile(r"(?<![a-z])(?:%s)(?![a-z])" % words)) for kind, words in KIND_WORDS.items()]


def kind_of(name: str, kind: Optional[str] = None) -> str:
    """The kind of a room: ``kind`` when given, else the first kind word of its name (the
    earliest in the name wins), else living (as the daylight study reads an unknown name)."""
    if kind:
        return kind
    low = fold(name)
    best = None
    for k, pattern in _KIND_RE:
        m = pattern.search(low)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), k)
    return best[1] if best else "living"


@dataclass(frozen=True)
class Spec:
    """A type of furniture: default size, clearances, names."""
    width: float
    depth: float
    height: float
    #: Free space in front of it (metres): to sit, open its doors, walk.
    front: float = 0.0
    #: Free space all around it (free-standing pieces).
    around: float = 0.0
    #: Its back stands against a wall.
    wall: bool = True
    en: str = ""
    es: str = ""
    #: The words of the sentences (folded), Spanish and English.
    words: str = ""


TYPES: Dict[str, Spec] = {
    # bedroom
    "bed": Spec(1.6, 2.0, 0.55, front=0.6, en="double bed", es="cama",
                words=r"camas?(?: de matrimonio| doble)?|double beds?|beds?"),
    "bed_single": Spec(0.9, 2.0, 0.55, front=0.6, en="single bed", es="cama individual",
                       words=r"camas? (?:individual(?:es)?|sencillas?|pequenas?)|single beds?"),
    "nightstand": Spec(0.45, 0.4, 0.55, en="nightstand", es="mesita de noche",
                       words=r"mesitas?(?: de noche)?|mesillas?(?: de noche)?|nightstands?|"
                             r"bedside tables?"),
    "wardrobe": Spec(1.2, 0.6, 2.0, front=0.7, en="wardrobe", es="armario",
                     words=r"armarios?|roperos?|wardrobes?|closet"),
    # office
    "desk": Spec(1.2, 0.6, 0.75, front=0.8, en="desk", es="escritorio",
                 words=r"escritorios?|mesas? de trabajo|mesas? de estudio|desks?"),
    "bookshelf": Spec(0.9, 0.35, 1.9, front=0.5, en="bookshelf", es="estantería",
                      words=r"estanterias?|librerias?|bookshel(?:f|ves)|bookcases?"),
    # living
    "sofa": Spec(2.0, 0.9, 0.8, front=0.5, en="sofa", es="sofá", words=r"sofas?|couch(?:es)?"),
    "armchair": Spec(0.85, 0.85, 0.8, front=0.4, en="armchair", es="sillón",
                     words=r"sillon(?:es)?|butacas?|armchairs?"),
    "coffee_table": Spec(1.0, 0.55, 0.42, wall=False, en="coffee table", es="mesa baja",
                         words=r"mesas? bajas?|mesas? de centro|mesitas? de centro|coffee tables?"),
    "tv_unit": Spec(1.6, 0.45, 0.55, front=0.5, en="TV unit", es="mueble de la tele",
                    words=r"(?:mueble (?:de la |del |de )?)?(?:tele|television|tv)|tv units?|"
                          r"televisions?|tvs?"),
    # dining
    "dining_table": Spec(1.6, 2.0, 0.75, around=0.3, wall=False, en="dining table with chairs",
                         es="mesa de comedor con sillas",
                         words=r"mesas? de comedor|mesas?|dining tables?|tables?"),
    "sideboard": Spec(1.4, 0.45, 0.85, front=0.5, en="sideboard", es="aparador",
                      words=r"aparadores?|sideboards?|buffets?"),
    # kitchen
    "counter": Spec(1.2, 0.6, 0.9, front=0.9, en="counter", es="encimera",
                    words=r"encimeras?|muebles? de cocina|counters?|worktops?|cabinets?"),
    "sink": Spec(0.8, 0.6, 0.9, front=0.9, en="sink", es="fregadero",
                 words=r"fregaderos?|pilas?|sinks?"),
    "stove": Spec(0.6, 0.6, 0.9, front=0.9, en="stove", es="cocina de fuegos",
                  words=r"fogones|placas?|vitroceramicas?|hornillos?|hornos?|cocinas? de (?:gas|fuegos)|"
                        r"stoves?|cookers?|hobs?|ovens?"),
    "fridge": Spec(0.7, 0.7, 1.9, front=0.9, en="fridge", es="nevera",
                   words=r"neveras?|frigorificos?|frigos?|fridges?|refrigerators?"),
    "island": Spec(1.8, 0.9, 0.9, around=0.9, wall=False, en="kitchen island", es="isla",
                   words=r"islas?|islands?"),
    # bathroom
    "toilet": Spec(0.4, 0.7, 0.75, front=0.6, en="toilet", es="inodoro",
                   words=r"inodoros?|vateres?|vater|retretes?|toilets?|wc"),
    "washbasin": Spec(0.6, 0.45, 0.85, front=0.6, en="washbasin", es="lavabo",
                      words=r"lavabos?|washbasins?|basins?"),
    "shower": Spec(0.9, 0.9, 2.0, front=0.6, en="shower", es="ducha", words=r"duchas?|showers?"),
    "bathtub": Spec(1.7, 0.75, 0.55, front=0.6, en="bathtub", es="bañera",
                    words=r"baneras?|bathtubs?|tubs?"),
    # hall, porch
    "bench": Spec(1.2, 0.4, 0.45, front=0.4, en="bench", es="banco", words=r"bancos?|benches|bench"),
    "coat_rack": Spec(0.6, 0.35, 1.8, front=0.4, en="coat rack", es="perchero",
                      words=r"percheros?|coat racks?|coat stands?"),
    "plant": Spec(0.5, 0.5, 1.1, wall=False, en="plant", es="planta",
                  words=r"macetas?|plantas? de interior|potted plants?|plants?"),
    # garage, storage
    "car": Spec(1.9, 4.5, 1.45, around=0.5, wall=False, en="car", es="coche",
                words=r"coches?|cars?|automoviles?"),
    "workbench": Spec(1.6, 0.6, 0.9, front=0.8, en="workbench", es="banco de trabajo",
                      words=r"bancos? de trabajo|workbench(?:es)?"),
    "shelf": Spec(1.0, 0.4, 2.0, front=0.6, en="shelf", es="estante",
                  words=r"estantes?|baldas?|shel(?:f|ves)|shelving|racks?"),
}

#: The pieces of each kind of room (the automatic layout places most of them; the web palette
#: offers them; add_furniture without a room looks for a room of a kind that has the type).
KIND_TYPES: Dict[str, Tuple[str, ...]] = {
    "living": ("sofa", "coffee_table", "armchair", "tv_unit", "bookshelf", "dining_table", "sideboard",
               "plant"),
    "kitchen": ("sink", "stove", "fridge", "counter", "island", "dining_table"),
    "dining": ("dining_table", "sideboard", "plant"),
    "bedroom": ("bed", "bed_single", "nightstand", "wardrobe", "desk"),
    "bathroom": ("toilet", "washbasin", "shower", "bathtub"),
    "hall": ("coat_rack", "bench", "plant"),
    "garage": ("car", "workbench", "shelf"),
    "office": ("desk", "bookshelf", "armchair"),
    "storage": ("shelf",),
    "porch": ("bench", "plant"),
    "other": (),
}

#: A piece is turned counter-clockwise (0: its front faces north, +y): any angle (against an
#: angled wall of a polygon room it takes the angle of the wall); these are the right angles of
#: the walls of a rectangle.
ROTATIONS = (0, 90, 180, 270)
#: Size limits of a piece (metres).
MIN_SIZE, MAX_SIZE = 0.2, 6.0
MAX_PIECES = 40


def rotation(value):
    """A rotation in degrees in [0, 360), to 0.001 degree (a whole number of degrees: an int,
    so the JSON of the right angles stays 0, 90, 180, 270)."""
    v = float(value)
    if not math.isfinite(v):
        raise ValueError("a rotation is a number of degrees, not %r" % (value,))
    v = round(v % 360.0, 3)
    if v >= 360.0:
        v = 0.0
    return int(v) if v == int(v) else v


def spec(type_: str) -> Spec:
    try:
        return TYPES[type_]
    except KeyError:
        raise ValueError("there is no furniture %r; the types are %s"
                         % (type_, ", ".join(sorted(TYPES)))) from None


def name(type_: str, lang: int = 0) -> str:
    """English (0) or Spanish (1) name of a type."""
    s = TYPES.get(type_)
    return (s.es if lang else s.en) if s else type_.replace("_", " ")
