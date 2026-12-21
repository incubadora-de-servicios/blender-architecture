"""README section 29: "Añade una terraza orientada al sur" is a terrace (not the site's facing)."""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "service"))
sys.path.insert(0, REPO)

from app import commands as cmds  # noqa: E402
from app import intents  # noqa: E402
from blender.model import House, rules, terrace  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


def cottage():
    return House.load(os.path.join(EXAMPLES, "cottage.json"))


@pytest.mark.parametrize("text,lang,expected", [
    ("Añade una terraza orientada al sur", 1, [{"action": "add_terrace", "side": "south", "door": True}]),
    ("añade una terraza al sur", 1, [{"action": "add_terrace", "side": "south", "door": True}]),
    ("terraza orientada al este", 1, [{"action": "add_terrace", "side": "east", "door": True}]),
    ("add a south-facing terrace", 0, [{"action": "add_terrace", "side": "south", "door": True}]),
    ("add a terrace facing west with a pergola", 0,
     [{"action": "add_terrace", "side": "west", "cover": "pergola", "door": True}]),
    ("pon una terraza de 5 x 3 en la cocina", 1,
     [{"action": "add_terrace", "width": 5.0, "depth": 3.0, "room": "cocina", "door": True}]),
    ("añade un porche cubierto al oeste", 1, [{"action": "add_terrace", "side": "west", "cover": "roof", "door": True}]),
    ("add a covered porch to the north without a door", 0,
     [{"action": "add_terrace", "side": "north", "cover": "roof", "door": False}]),
    ("quita la terraza del este", 1, [{"action": "remove_terrace", "side": "east"}]),
    ("remove the terrace", 0, [{"action": "remove_terrace"}]),
])
def test_terrace_sentences(text, lang, expected):
    u = intents.understand(text, cottage(), lang=lang, examples=EXAMPLES)
    assert u.question is None
    assert u.commands == expected


def test_a_balcony_upstairs_and_a_porch_is_still_a_room():
    two = House.simple(floors=2)
    u = intents.understand("añade un balcón al norte", two, lang=1, examples=EXAMPLES)
    assert u.commands == [{"action": "add_terrace", "side": "north", "level": 1, "door": True}]
    u = intents.understand("añade un porche", cottage(), lang=1, examples=EXAMPLES)
    assert u.commands[0]["action"] == "create_room"  # a plain porch: a room, as before


def test_readme_29_end_to_end():
    h = cottage()
    u = intents.understand("Añade una terraza orientada al sur", h, lang=1, examples=EXAMPLES)
    new, changes = cmds.execute(h, u.commands, EXAMPLES)
    (p,) = terrace.placed(new)
    assert p.terrace.side == "south" and terrace.doors_onto(new, p)
    assert new.site is None or new.site.to_dict() == (h.site.to_dict() if h.site else None)  # not the facing
    assert not {"terrace_detached", "terrace_no_door"} & {q.code for q in rules.check(new)}
    again = intents.understand("Crea una casa con una terraza al sur", House.simple(), lang=1, examples=EXAMPLES)
    assert [c["action"] for c in again.commands] == ["create_house", "add_terrace"]


@pytest.mark.parametrize("text,lang,expected", [
    ("Añade una terraza en L al sur y al este", 1,
     {"action": "add_terrace", "side": "south", "wrap": ["east"], "door": True}),
    ("añade una terraza al sur que da la vuelta a la esquina", 1,
     {"action": "add_terrace", "side": "south", "wrap": ["east"], "door": True}),
    ("añade una terraza en U al oeste", 1,
     {"action": "add_terrace", "side": "west", "wrap": ["south", "east"], "door": True}),
    ("add an L-shaped terrace on the south and east", 0,
     {"action": "add_terrace", "side": "south", "wrap": ["east"], "door": True}),
    ("add a terrace facing north wrapping round the corner", 0,
     {"action": "add_terrace", "side": "north", "wrap": ["west"], "door": True}),
    ("añade una terraza al sur elevada 60 cm", 1,
     {"action": "add_terrace", "side": "south", "height": 0.6, "door": True}),
    ("añade una terraza elevada al este con escalones al norte", 1,
     {"action": "add_terrace", "side": "east", "height": 0.5, "steps": "north", "door": True}),
    ("add a terrace to the west raised 0.8 m without steps", 0,
     {"action": "add_terrace", "side": "west", "height": 0.8, "steps": "none", "door": True}),
    ("Añade una terraza en L al sur y al este elevada 60 cm", 1,
     {"action": "add_terrace", "side": "south", "wrap": ["east"], "height": 0.6, "door": True}),
])
def test_round_the_corner_raised_and_steps(text, lang, expected):
    """Josemi's answer 3 on #35: terraces round the corners, raised decks and their steps."""
    u = intents.understand(text, cottage(), lang=lang, examples=EXAMPLES)
    assert u.question is None and u.commands == [expected], (u.commands, u.question)


def test_an_l_with_steps_runs_and_a_plain_porche_stays_a_room():
    h = cottage()
    u = intents.understand("Añade una terraza en L al sur y al este elevada 60 cm", h, lang=1, examples=EXAMPLES)
    new, changes = cmds.execute(h, u.commands, EXAMPLES)
    (p,) = terrace.placed(new)
    assert [g.side for g in p.legs] == ["south", "east"] and p.steps is not None
    assert p.terrace.has_railing  # 0.6 m above the garden
    assert not {"terrace_no_steps", "terrace_detached", "terrace_no_door"} & {x.code for x in rules.check(new)}
    porche = intents.understand("añade un porche", cottage(), lang=1, examples=EXAMPLES)
    assert all(c["action"] != "add_terrace" for c in porche.commands)
