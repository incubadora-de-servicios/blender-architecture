"""AI GLADE - procedural house builder for Blender.

This package is intentionally split in two halves:

* ``blender.model``  - pure Python, **no** ``bpy`` import. It is the parametric
  description of the house and can be unit tested with plain pytest.
* everything else (``geometry``, ``materials``, ``environment``, ``addon``) -
  the Blender side that turns the model into scene objects.

See README.md section 3: "La casa no sera una simple malla".

The whole package is also the Blender add-on (``addon`` is its UI): every import inside it is
relative, so Blender can load it under any name. ``bl_info`` serves the classic add-on loader,
``blender_manifest.toml`` the extensions of 4.2+; ``blender --command extension build
--source-dir blender`` makes the zip to install (``docker compose run --rm addon``).
"""

__version__ = "0.1.0"

bl_info = {
    "name": "AI GLADE - Procedural House",
    "author": "ai-glade contributors",
    "version": (0, 1, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar (N) > AI GLADE",
    "description": "Parametric procedural house builder (Milestone 1)",
    "category": "Add Mesh",
}


def register():
    # Imported here: ``blender.model`` must stay importable with no ``bpy``.
    from . import addon

    addon.register()


def unregister():
    from . import addon

    addon.unregister()
