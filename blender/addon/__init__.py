"""AI GLADE Blender addon: the UI of the add-on that the package ``blender`` is.

Registers a small property group on the Scene, an N-panel in the 3D viewport
and four operators (Generate / Load JSON / Save JSON / Clear).

``blender/__init__.py`` holds ``bl_info`` (classic add-on loader) and
``blender/blender_manifest.toml`` the manifest (extensions of 4.2+): the add-on
is the whole package, because the operators import ``..geometry`` and
``..model``.

The addon is a thin shell: all it does is turn panel values into a
:class:`blender.model.House` and hand it to the generator. No geometry logic
lives here.
"""

from __future__ import annotations

from . import operators, panels, properties

_MODULES = (properties, operators, panels)


def register() -> None:
    for module in _MODULES:
        module.register()


def unregister() -> None:
    for module in reversed(_MODULES):
        module.unregister()
