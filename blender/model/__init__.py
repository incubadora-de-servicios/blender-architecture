"""Parametric house model (pure Python, no bpy).

Import surface kept small on purpose - this is the contract the generator,
the CLI, the tests and (later) MCP all talk to.
"""

from .house import (
    Furniture,
    Door,
    Floor,
    House,
    Roof,
    Room,
    Terrain,
    ValidationError,
    Wall,
    Window,
)

__all__ = [
    "Furniture",
    "Door",
    "Floor",
    "House",
    "Roof",
    "Room",
    "Terrain",
    "ValidationError",
    "Wall",
    "Window",
]
