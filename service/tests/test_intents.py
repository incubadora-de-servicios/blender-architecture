"""Tests of the intent parser (README section 20): sentences -> structured commands."""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "service"))
sys.path.insert(0, REPO)

from app import commands as cmds  # noqa: E402
from app import intents  # noqa: E402
from blender.model import House  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


def house(name="cottage"):
    # cottage: salon (0,0) 7x6, cocina (7,0) 5x6, dormitorio (0,6) 12x4; 12 x 10 m
    return House.load(os.path.join(EXAMPLES, name + ".json"))


def understand(text, lang, h=None, focus=None):
    return intents.understand(text, h or house(), lang=lang, focus=focus, examples=EXAMPLES)


ES, EN = 1, 0
TABLE = [
    # README section 19
    ("Quiero una casa de campo de 100 m²", ES,
     [{"action": "create_house", "style": "cottage", "area": 100.0}]),
    ("Añade un salón grande al sur y dos dormitorios al norte.", ES,
     [{"action": "create_room", "name": "salon_2", "width": 6.5, "depth": 5.0, "side": "south"},
      {"action": "create_room", "name": "dormitorio_2", "width": 4.0, "depth": 3.0, "side": "north"},
      {"action": "create_room", "name": "dormitorio_3", "width": 4.0, "depth": 3.0, "x": 4.0, "y": 15.0}]),
    ("Haz el tejado más inclinado.", ES, [{"action": "modify_roof", "pitch": 43.0}]),
    ("Pon 3 ventanas grandes en el salón", ES,
     [{"action": "add_window", "room": "salon", "size": "large", "count": 3}]),
    # README section 20: relative values
    ("make the kitchen 1.5 m wider", EN,
     [{"action": "resize_room", "name": "cocina", "width_delta": 1.5, "push": True}]),
    ("haz la cocina un metro más ancha", ES,
     [{"action": "resize_room", "name": "cocina", "width_delta": 1, "push": True}]),
    ("haz el dormitorio medio metro menos profundo", ES,
     [{"action": "resize_room", "name": "dormitorio", "depth_delta": -0.5, "push": True}]),
    ("make the bedroom bigger", EN,
     [{"action": "resize_room", "name": "dormitorio", "width_delta": 1.0, "depth_delta": 1.0, "push": True}]),
    ("el salón de 8 x 6", ES, [{"action": "resize_room", "name": "salon", "width": 8.0, "depth": 6.0}]),
    ("make the house 2 m wider", EN, [{"action": "modify_house", "width": 14.0, "depth": 10.0}]),
    ("más grande", ES, [{"action": "modify_house", "width": 14.5, "depth": 12.0}]),
    ("10 grados más inclinado", ES, [{"action": "modify_roof", "pitch": 48.0}]),
    # multi-step: one batch, a pronoun for what the clause before made
    ("añade un porche y ponle una puerta", ES,
     [{"action": "create_room", "name": "porche", "width": 4.0, "depth": 2.0},
      {"action": "add_door", "room": "porche"}]),
    ("add a kitchen to the north and give it a large window", EN,
     [{"action": "create_room", "name": "kitchen", "width": 4.0, "depth": 3.0, "side": "north"},
      {"action": "add_window", "room": "kitchen", "size": "large"}]),
    ("añade una habitación de 4 x 3 y ponle 2 ventanas", ES,
     [{"action": "create_room", "width": 4.0, "depth": 3.0},
      {"action": "add_window", "room": "room_4", "count": 2}]),
    ("añade una puerta y dos ventanas", ES,
     [{"action": "add_door"}, {"action": "add_window", "count": 2}]),
    # rooms, walls, openings
    ("quita el dormitorio", ES, [{"action": "delete_room", "name": "dormitorio"}]),
    ("remove room cocina", EN, [{"action": "delete_room", "name": "cocina"}]),
    ("mueve la cocina 1 m al norte", ES, [{"action": "move_room", "name": "cocina", "dx": 0, "dy": 1.0}]),
    ("quita la pared entre la cocina y el salón", ES,
     [{"action": "delete_wall", "wall": "L0_cocina:west"}]),
    ("divide el dormitorio en dos", ES, [{"action": "create_wall", "room": "dormitorio", "x": 6.0}]),
    ("quita las ventanas del salón", ES, [{"action": "remove_window", "room": "salon", "count": 2}]),
    ("add a door to the kitchen", EN, [{"action": "add_door", "room": "cocina"}]),
    # the house, the roof and the environment
    ("Crea una casa de 120 m², con dos plantas, tres dormitorios y un tejado a dos aguas", ES,
     [{"action": "create_house", "area": 120.0, "floors": 2, "bedrooms": 3, "language": "es"}]),
    ("12 x 9, pitch 40, style medieval, stone walls on, 8 trees, seed 4", EN,
     [{"action": "modify_house", "width": 12.0, "depth": 9.0, "style": "medieval", "stone_walls": True,
       "trees": 8, "seed": 4},
      {"action": "modify_roof", "pitch": 40.0}]),
    ("grosor de pared 30 cm, alero 0,8", ES,
     [{"action": "modify_wall", "wall": "L0_salon:south", "thickness": 0.3},
      {"action": "modify_roof", "overhang": 0.8}]),
    ("sin camino y 20 rocas", ES,
     [{"action": "add_path", "path": False}, {"action": "add_vegetation", "rocks": 20}]),
    ("terreno 60, relieve 1.5, sin hierba, 20 rocas", ES,
     [{"action": "create_terrain", "size": 60.0, "resolution": 64, "relief": 1.5, "path": True, "grass": True,
       "rocks": 10},
      {"action": "add_vegetation", "grass": False, "rocks": 20}]),
    ("añade 2 árboles", ES, [{"action": "add_tree", "count": 2}]),
    ("pon un árbol en (16, -3)", ES, [{"action": "add_tree", "count": 1, "x": 16.0, "y": -3.0}]),
    ("add a tree at 15.5 12", EN, [{"action": "add_tree", "count": 1, "x": 15.5, "y": 12.0}]),
    ("quita el árbol en 16, -3", ES, [{"action": "remove_tree", "x": 16.0, "y": -3.0}]),
    ("quita 2 árboles", ES, [{"action": "remove_tree", "count": 2}]),
    ("estilo fantasía", ES, [{"action": "modify_house", "style": "fantasy"}]),
    ("make it a fairy tale house", EN, [{"action": "modify_house", "style": "fantasy"}]),
    ("ejemplo medieval, añade una planta", ES,
     [{"action": "create_house", "example": "medieval_house", "floors": 3}]),
]


@pytest.mark.parametrize("text, lang, expected", TABLE, ids=[t[0][:40] for t in TABLE])
def test_sentences_to_commands(text, lang, expected):
    u = understand(text, lang)
    assert u.question is None, u.question
    assert u.commands == expected
    assert u.intents  # the intents are kept (README section 20: Intent -> command)


def test_every_command_of_the_table_is_valid_for_the_executor():
    for text, lang, expected in TABLE:
        for command in expected:
            cmds.check(command)


@pytest.mark.parametrize("text, lang, words, options", [
    ("make the bedroom 1 m wider", EN, "Which one", ["dormitorio", "bedroom_1", "bedroom_2"]),
    ("Pon ventanas grandes en el salón", ES, "¿Cuántas ventanas", ["1", "2", "3"]),
    ("mueve el porche 1 m al este", ES, "No encuentro", ["salon", "cocina", "dormitorio"]),
    ("quita la habitación", ES, "¿Cuál", ["salon", "cocina", "dormitorio"]),
])
def test_ambiguity_asks_instead_of_guessing(text, lang, words, options):
    h = house()
    if "bedroom" in text:
        h, _ = cmds.execute(h, [{"action": "create_room", "name": "bedroom_1"},
                                {"action": "create_room", "name": "bedroom_2"}], EXAMPLES)
    u = understand(text, lang, h)
    assert u.commands == [] and u.question is not None
    assert words in u.question.text[lang]
    assert [label for label, _ in u.question.options][:len(options)] == options
    # each option is a sentence that the parser understands without asking again
    for label, say in u.question.options[:2]:
        again = understand(say, lang, h)
        assert again.question is None and again.commands, say


def test_the_option_sentences():
    u = understand("Pon ventanas grandes en el salón", ES)
    assert u.question.options[1] == ("2", "Pon 2 ventanas grandes en el salón")
    u = understand("haz el porche más ancho", ES)
    assert u.question.options[0][1] == "haz salon más ancho"


def test_a_kind_names_the_room_just_made():
    h, _ = cmds.execute(house(), [{"action": "create_room", "name": "porche"}], EXAMPLES)
    u = understand("añade un porche al norte y pon una ventana en el porche", ES, h)
    assert u.commands[1] == {"action": "add_window", "room": "porche_2"}
    u = understand("Pon ventanas en el dormitorio", ES)
    assert [o[1] for o in u.question.options][:2] == ["Pon 1 ventana en el dormitorio",
                                                      "Pon 2 ventanas en el dormitorio"]


def test_the_pronoun_reaches_the_room_of_the_last_message():
    u = understand("ponle una ventana", ES, focus="cocina")
    assert u.commands == [{"action": "add_window", "room": "cocina"}]


def test_other_wishes_and_whole_messages():
    u = understand("añade una puerta y renderiza en borrador", ES)
    assert u.commands == [{"action": "add_door"}] and u.render == "draft"
    u = understand("anima la construcción", ES)
    assert u.animate == "draft" and u.commands == []
    assert understand("deshaz 3", ES).undo == 3 and understand("redo", EN).redo == 1
    assert understand("ayuda", ES).help
    u = understand('{"action": "add_door", "room": "cocina"}', EN)
    assert u.commands == [{"action": "add_door", "room": "cocina"}]
    u = understand("flat roof please", EN)
    assert u.commands == [{"action": "modify_roof", "type": "flat"}]
    assert understand("tejado a cuatro aguas", ES).commands == [{"action": "modify_roof", "type": "hip"}]
    assert understand("pon un tejado plano", ES).commands == [{"action": "modify_roof", "type": "flat"}]
    assert understand("haz un tejado con torre", ES).notes


def test_understanding_to_dict_is_json():
    import json
    d = understand("añade un porche y ponle una puerta", ES).to_dict()
    assert d["language"] == "es" and [c["action"] for c in d["commands"]] == ["create_room", "add_door"]
    assert [i["intent"] for i in d["intents"]] == ["add_room", "add_door"]
    json.dumps(d)


def test_a_parser_can_be_replaced():
    """Another parser (an LLM behind it, say) only gives an Understanding; the executor checks it."""
    class Fixed(intents.Parser):
        def understand(self, text, house, lang=0, focus=None, examples=None):
            return intents.Understanding(lang=lang, commands=[{"action": "modify_roof", "pitch": 99}])

    u = intents.understand("whatever", house(), parser=Fixed())
    with pytest.raises(cmds.CommandError):
        cmds.execute(house(), u.commands, EXAMPLES)


@pytest.mark.parametrize("text, lang, commands", [
    ("pon 8 cm de aislamiento en las fachadas", 1,
     [{"action": "set_insulation", "element": "exterior_wall", "thickness": 0.08}]),
    ("set the walls to brick with mineral wool", 0,
     [{"action": "set_structure", "element": "exterior_wall", "material": "brick_perforated"},
      {"action": "set_insulation", "element": "exterior_wall", "material": "mineral_wool", "thickness": 0.08}]),
    ("10 cm de lana mineral en el tejado", 1,
     [{"action": "set_insulation", "element": "roof", "thickness": 0.1, "material": "mineral_wool"}]),
    ("sin aislamiento en el suelo", 1, [{"action": "set_insulation", "element": "ground_floor", "thickness": 0.0}]),
    ("muros de hormigón de 20 cm", 1,
     [{"action": "set_structure", "element": "exterior_wall", "material": "concrete", "thickness": 0.2}]),
    ("ventanas de triple vidrio con carpintería de PVC", 1,
     [{"action": "set_windows", "glazing": "triple_low_e", "frame": "pvc"}]),
    ("double glazing with wooden frames", 0, [{"action": "set_windows", "glazing": "double", "frame": "wood"}]),
    ("la casa está en Burgos a 900 m", 1, [{"action": "set_site", "province": "Burgos", "altitude": 900.0}]),
    ("zona climática d3, orientada al norte", 1, [{"action": "set_site", "zone": "D3", "facing": "north"}]),
    ("in Madrid at 700 m, facing south", 0,
     [{"action": "set_site", "province": "Madrid", "altitude": 700.0, "facing": "south"}]),
    ("n50 de 3", 1, [{"action": "set_site", "n50": 3.0}]),
    # "muros de piedra" stays the stones of the render
    ("muros de piedra", 1, [{"action": "modify_house", "stone_walls": True}]),
])
def test_construction_sentences(text, lang, commands):
    u = understand(text, lang)
    assert u.commands == commands
    done, _ = cmds.execute(house(), u.commands, EXAMPLES)
    done.validate()


def test_construction_question_is_a_study():
    for text, lang in (("¿de qué está hecha?", 1), ("what is it made of?", 0), ("valores U", 1)):
        u = understand(text, lang)
        assert u.study == "construction" and u.commands == []


def test_energy_question_is_a_study():
    for text, lang in (("estudio energético", 1), ("¿cuánta energía gasta?", 1), ("heating demand", 0)):
        u = understand(text, lang)
        assert u.study == "energy" and u.commands == []
    u = understand("la casa está en Burgos y haz el estudio energético", 1)
    assert u.study == "energy" and u.commands == [{"action": "set_site", "province": "Burgos"}]


def test_energyplus_is_an_export():
    for text, lang in (("exporta a EnergyPlus", 1), ("export the house to energyplus", 0), ("dame el IDF", 1)):
        u = understand(text, lang)
        assert u.export == "energyplus" and u.study is None and u.commands == []


def test_acoustic_question_and_outdoor_noise():
    u = understand("ruido exterior de 68 dBA", 1)
    assert u.study == "acoustic" and u.commands == [{"action": "set_site", "ld": 68.0}]
    assert understand("acoustic study", 0).study == "acoustic"


def test_daylight_question_and_obstruction():
    u = understand("obstrucción de 25 grados y luz natural", 1)
    assert u.study == "daylight" and u.commands == [{"action": "set_site", "obstruction": 25.0}]
    assert understand("how much natural light?", 0).study == "daylight"


def test_condensation_question_and_vapour_barrier():
    u = understand("pon barrera de vapor en la cubierta y mira las condensaciones", 1)
    assert u.study == "condensation" and u.commands == [{"action": "set_vapour_barrier", "element": "roof"}]
    assert understand("quita la barrera de vapor", 1).commands == [
        {"action": "set_vapour_barrier", "element": "exterior_wall", "on": False}]
    assert understand("is there a risk of mould?", 0).study == "condensation"


def test_language_of_a_sentence():
    """The MCP tool interpret reads a sentence in the language that has more of its words."""
    assert intents.language("añade una ventana al salón") == 1
    assert intents.language("add a window to the living room") == 0
    assert intents.language("12 x 9") == 0 and intents.language("12 x 9", 1) == 1  # a tie keeps it


# -- the interior (blender/interior/) ------------------------------------------------------


def furnished_house():
    h, _ = cmds.execute(house(), [{"action": "auto_furnish"}], EXAMPLES)
    return h


@pytest.mark.parametrize("text, lang, expected", [
    ("pon una isla en la cocina", ES, [{"action": "add_furniture", "type": "island", "room": "cocina"}]),
    ("añade una cama al dormitorio", ES, [{"action": "add_furniture", "type": "bed", "room": "dormitorio"}]),
    ("amuebla la casa", ES, [{"action": "auto_furnish"}]),
    ("amuebla el salón", ES, [{"action": "auto_furnish", "room": "salon"}]),
    ("furnish the house", EN, [{"action": "auto_furnish"}]),
    ("quita el sofá", ES, [{"action": "remove_furniture", "item": "sofa"}]),
    ("remove the wardrobe from the bedroom", EN, [{"action": "remove_furniture", "item": "wardrobe", "room": "dormitorio"}]),
    ("la cocina es un comedor", ES, [{"action": "set_room_kind", "room": "cocina", "kind": "dining"}]),
    ("the kitchen is an office", EN, [{"action": "set_room_kind", "room": "cocina", "kind": "office"}]),
    ("convierte el dormitorio en despacho", ES, [{"action": "set_room_kind", "room": "dormitorio", "kind": "office"}]),
    ("vacía el salón", ES, [{"action": "clear_furniture", "room": "salon"}]),
    ("quita todos los muebles", ES, [{"action": "clear_furniture"}]),
    ("mueve la cama 50 cm al oeste", ES, [{"action": "move_furniture", "item": "bed", "dx": -0.5, "dy": 0}]),
    ("pon dos sillones en el salón", ES, [{"action": "add_furniture", "type": "armchair", "room": "salon"}] * 2),
    ("add a coffee table to the living room and remove the bookshelf", EN,
     [{"action": "add_furniture", "type": "coffee_table", "room": "salon"},
      {"action": "remove_furniture", "item": "bookshelf"}]),
    ("añade un dormitorio", ES, [{"action": "create_room", "name": "dormitorio_2", "width": 4.0, "depth": 3.0}]),
])
def test_furniture_sentences(text, lang, expected):
    u = understand(text, lang, h=furnished_house())
    assert u.question is None, u.question
    assert u.commands == expected


def test_the_office_is_a_bedroom():
    h = house()
    h.floors[0].rooms[1].name = "despacho"  # cocina -> despacho
    h.floors[0].windows = [w for w in h.floors[0].windows if "cocina" not in w.wall]
    u = understand("el despacho es un dormitorio", ES, h=h)
    assert u.commands == [{"action": "set_room_kind", "room": "despacho", "kind": "bedroom"}]


def test_turn_a_piece_from_its_rotation():
    h = furnished_house()
    u = understand("gira la cama", ES, h=h)
    bed = next(p for p in __import__("blender.interior.layout", fromlist=["x"]).furnish(h).pieces() if p.id == "bed")
    assert u.commands == [{"action": "move_furniture", "item": "bed", "rotation": (bed.rotation + 90) % 360}]


def test_a_room_with_an_explicit_kind_is_found_by_that_kind():
    h = house()
    h.floors[0].rooms[1].name = "room_2"
    h.floors[0].rooms[1].kind = "kitchen"
    h.floors[0].windows = [w for w in h.floors[0].windows if "cocina" not in w.wall]
    u = understand("pon una isla en la cocina", ES, h=h)
    assert u.commands == [{"action": "add_furniture", "type": "island", "room": "room_2"}]


def test_render_of_the_interior():
    u = understand("render del interior", ES)
    assert u.render == "normal" and u.interior and u.to_dict()["other"]["interior"] is True
    assert not understand("render", EN).interior


# -- stairs (blender/model/stairs.py) -----------------------------------------------------------------


def two_storey():
    """The cottage with a floor above (a copy of the ground floor)."""
    from blender.model import edits

    h = house()
    edits.set_floors(h, 2)
    edits.snap(h)
    return h


@pytest.mark.parametrize("text, lang, expected", [
    ("añade una escalera de caracol en el salón", ES, [{"action": "add_stair", "room": "salon", "type": "spiral"}]),
    ("pon una escalera en L en la cocina", ES, [{"action": "add_stair", "room": "cocina", "type": "L"}]),
    ("añade una escalera en U", ES, [{"action": "add_stair", "type": "U"}]),
    ("añade una escalera", ES, [{"action": "add_stair", "type": "straight"}]),
    ("add a spiral staircase in the living room", EN, [{"action": "add_stair", "room": "salon", "type": "spiral"}]),
    ("add a straight stair", EN, [{"action": "add_stair", "type": "straight"}]),
])
def test_add_a_stair(text, lang, expected):
    h = two_storey()
    u = understand(text, lang, h=h)
    assert u.question is None, u.question
    assert u.commands == expected
    done, _ = cmds.execute(h, u.commands, EXAMPLES)
    assert len(done.stairs) == 1 and done.stairs[0].type == expected[0]["type"]


@pytest.mark.parametrize("text, lang, expected", [
    ("cambia la escalera a una en U", ES, [{"action": "set_stair_type", "type": "U"}]),
    ("haz la escalera de caracol", ES, [{"action": "set_stair_type", "type": "spiral"}]),
    ("la escalera es recta", ES, [{"action": "set_stair_type", "type": "straight"}]),
    ("change the stairs to a spiral", EN, [{"action": "set_stair_type", "type": "spiral"}]),
    ("quita la escalera", ES, [{"action": "remove_stair"}]),
    ("remove the stairs", EN, [{"action": "remove_stair"}]),
    ("mueve la escalera 50 cm al oeste", ES, [{"action": "move_stair", "dx": -0.5, "dy": 0}]),
])
def test_change_move_or_remove_the_stair(text, lang, expected):
    from blender.model import edits

    h = two_storey()
    edits.add_stair(h, type="L", room="salon")
    u = understand(text, lang, h=h)
    assert u.question is None, u.question
    assert u.commands == expected


def test_turn_the_stair_from_its_rotation():
    from blender.model import edits

    h = two_storey()
    edits.add_stair(h, type="spiral", room="salon")
    u = understand("gira la escalera", ES, h=h)
    assert u.commands == [{"action": "move_stair", "rotation": (h.stairs[0].rotation + 90) % 360}]
