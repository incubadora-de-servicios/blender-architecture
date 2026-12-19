"""The visual language: STONE, WOOD, PLASTER, ROOF, GLASS, GROUND, GRASS.

``get_or_create`` semantics: calling it twice with the same key returns the
same ``bpy.types.Material``, which is what makes house regeneration idempotent
(we never leak a "Material.001" trail).

Every material has procedural variations (README section 13): the node trees
are built by :mod:`.stone`, :mod:`.wood` and :mod:`.roof` (and the small
plaster one here). The colours of stone and roof tiles depend on the style of
the house: ``get_or_create("ROOF", "medieval")`` is ``AIG_ROOF_medieval``
(slate), the default ones (cottage) have no suffix. The flat ``color`` of each
spec stays the viewport colour and the fallback.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

import bpy

#: Prefix so our materials never collide with the user's own.
PREFIX = "AIG_"


@dataclass(frozen=True)
class MaterialSpec:
    key: str
    color: Tuple[float, float, float, float]
    roughness: float = 0.8
    metallic: float = 0.0
    #: 0 = opaque, 1 = fully transmissive (glass)
    transmission: float = 0.0
    alpha: float = 1.0


PALETTE: Dict[str, MaterialSpec] = {
    "STONE": MaterialSpec("STONE", (0.62, 0.60, 0.55, 1.0), roughness=0.90),
    "WOOD": MaterialSpec("WOOD", (0.36, 0.22, 0.12, 1.0), roughness=0.75),
    "PLASTER": MaterialSpec("PLASTER", (0.66, 0.60, 0.50, 1.0), roughness=0.95),
    "ROOF": MaterialSpec("ROOF", (0.42, 0.17, 0.14, 1.0), roughness=0.70),
    "GLASS": MaterialSpec(
        "GLASS", (0.55, 0.72, 0.80, 1.0), roughness=0.08, transmission=0.85, alpha=0.35
    ),
    "GROUND": MaterialSpec("GROUND", (0.26, 0.18, 0.10, 1.0), roughness=1.0),
    "GRASS": MaterialSpec("GRASS", (0.13, 0.25, 0.055, 1.0), roughness=1.0),
    # supporting colours used by frames / foliage / trunks
    "FRAME": MaterialSpec("FRAME", (0.28, 0.17, 0.10, 1.0), roughness=0.65),
    "FOLIAGE": MaterialSpec("FOLIAGE", (0.10, 0.22, 0.04, 1.0), roughness=1.0),
    # the environment (Milestone 2, README sections 14-15)
    "BARK": MaterialSpec("BARK", (0.12, 0.08, 0.05, 1.0), roughness=0.9),
    "ROCK": MaterialSpec("ROCK", (0.27, 0.26, 0.23, 1.0), roughness=0.85),
    "BLADE": MaterialSpec("BLADE", (0.12, 0.23, 0.05, 1.0), roughness=0.75),
    "FLOWER": MaterialSpec("FLOWER", (0.90, 0.80, 0.40, 1.0), roughness=0.6),
    "MUSHROOM": MaterialSpec("MUSHROOM", (0.55, 0.08, 0.04, 1.0), roughness=0.5),
    # Milestone 2: the stones of the stone walls, their joints, beams, the ridge
    "STONE_BLOCK": MaterialSpec("STONE_BLOCK", (0.62, 0.56, 0.46, 1.0), roughness=0.85),
    "MORTAR": MaterialSpec("MORTAR", (0.74, 0.70, 0.62, 1.0), roughness=0.95),
    "BEAM": MaterialSpec("BEAM", (0.25, 0.16, 0.09, 1.0), roughness=0.75),
    "ROOF_RIDGE": MaterialSpec("ROOF_RIDGE", (0.40, 0.14, 0.08, 1.0), roughness=0.65),
    # the interior (blender/interior/): furniture
    "FURNITURE": MaterialSpec("FURNITURE", (0.40, 0.24, 0.12, 1.0), roughness=0.6),
    "FABRIC": MaterialSpec("FABRIC", (0.19, 0.26, 0.32, 1.0), roughness=0.95),
    "CUSHION": MaterialSpec("CUSHION", (0.58, 0.46, 0.28, 1.0), roughness=0.95),
    "LINEN": MaterialSpec("LINEN", (0.83, 0.79, 0.71, 1.0), roughness=0.9),
    "CERAMIC": MaterialSpec("CERAMIC", (0.88, 0.86, 0.82, 1.0), roughness=0.15),
    "METAL": MaterialSpec("METAL", (0.34, 0.36, 0.38, 1.0), roughness=0.35, metallic=0.9),
    "COUNTERTOP": MaterialSpec("COUNTERTOP", (0.69, 0.66, 0.60, 1.0), roughness=0.3),
    "SCREEN": MaterialSpec("SCREEN", (0.02, 0.022, 0.025, 1.0), roughness=0.2),
    "CAR_PAINT": MaterialSpec("CAR_PAINT", (0.33, 0.05, 0.03, 1.0), roughness=0.25, metallic=0.4),
    "POT": MaterialSpec("POT", (0.47, 0.15, 0.06, 1.0), roughness=0.85),
}


def get_palette() -> Dict[str, MaterialSpec]:
    return dict(PALETTE)


def _set_input(node: "bpy.types.Node", name: str, value) -> bool:
    """Set a Principled BSDF socket if this Blender version exposes it.

    Socket names moved around between 3.x / 4.x / 5.x (``Transmission`` became
    ``Transmission Weight``), so we probe instead of assuming.
    """
    socket = node.inputs.get(name)
    if socket is None:
        return False
    socket.default_value = value
    return True


#: Plaster colour per style (linear RGBA); the others use PALETTE["PLASTER"].
PLASTER_COLORS = {
    # fantasy: a pastel mauve render, the cottages of the fairy tales
    "fantasy": (0.70, 0.55, 0.64, 1.0),
}


def _styled(key: str, style: Optional[str]) -> Optional[str]:
    """The style suffix of ``key``, or None when the style uses the default colours."""
    from . import roof, stone, wood

    table = {"STONE": stone.STONE_COLORS, "STONE_BLOCK": stone.STONE_COLORS,
             "ROOF": roof.TILE_COLORS, "ROOF_RIDGE": roof.TILE_COLORS,
             "PLASTER": PLASTER_COLORS, "WOOD": wood.STYLE_COLORS, "FRAME": wood.STYLE_COLORS}.get(key)
    if table is None or not style or style == "default" or style not in table:
        return None
    return style


def _build_plaster(mat, style: Optional[str] = None) -> None:
    from . import nodes as nd

    g = nd.Graph(mat.node_tree)
    coords = g.out(g.node("ShaderNodeTexCoord"), "Object")
    broad = g.node("ShaderNodeTexNoise", Vector=coords, Scale=1.6, Detail=3.0)
    fine = g.node("ShaderNodeTexNoise", Vector=coords, Scale=38.0, Detail=2.0)
    base = PLASTER_COLORS.get(style or "", PALETTE["PLASTER"].color)
    color = g.mix_color(g.math("MULTIPLY", g.out(broad, "Factor"), 0.22),
                        base, (0.55, 0.48, 0.36, 1.0), "OVERLAY")
    nd.principled(g, color, roughness=0.95,
                  normal=nd.bump(g, g.out(fine, "Factor"), strength=0.12, distance=0.005))


def _build(mat, key: str, style: Optional[str]) -> bool:
    """Build the procedural node tree of ``key``; False when it has none."""
    from . import nature, roof, stone, wood

    builders = {
        "GRASS": lambda: nature.build_ground(mat),
        "GROUND": lambda: nature.build_earth(mat),
        "FOLIAGE": lambda: nature.build_foliage(mat),
        "BARK": lambda: nature.build_bark(mat),
        "ROCK": lambda: nature.build_rock(mat),
        "BLADE": lambda: nature.build_blade(mat),
        "FLOWER": lambda: nature.build_flower(mat),
        "MUSHROOM": lambda: nature.build_mushroom(mat),
        "STONE": lambda: stone.build_masonry(mat, style),
        "STONE_BLOCK": lambda: stone.build_block(mat, style),
        "MORTAR": lambda: stone.build_mortar(mat, style),
        "WOOD": lambda: wood.build(mat, "WOOD", style),
        "FRAME": lambda: wood.build(mat, "FRAME", style),
        "BEAM": lambda: wood.build(mat, "BEAM"),
        "FURNITURE": lambda: wood.build(mat, "FURNITURE"),
        "ROOF": lambda: roof.build(mat, style),
        "ROOF_RIDGE": lambda: roof.build(mat, style, ridge=True),
        "PLASTER": lambda: _build_plaster(mat, style),
    }
    builder = builders.get(key)
    if builder is None:
        return False
    mat.node_tree.nodes.clear()
    builder()
    return True


def _flat_color(spec: MaterialSpec, style: Optional[str]):
    """The average colour of a procedural material (its stones, tiles...)."""
    from . import roof, stone, wood

    if spec.key in ("STONE", "STONE_BLOCK"):
        return stone.colors(style)[1]
    if spec.key in ("ROOF", "ROOF_RIDGE"):
        return roof.colors(style)[1]
    if spec.key == "MORTAR":
        return stone.MORTAR_COLOR
    if spec.key == "PLASTER" and style in PLASTER_COLORS:
        return PLASTER_COLORS[style]
    if spec.key in ("WOOD", "FRAME") and style in wood.STYLE_COLORS:
        return wood.STYLE_COLORS[style][spec.key][1]
    return spec.color


@contextlib.contextmanager
def flat_for_export():
    """Temporarily feed each procedural material its flat colour, for the glTF export.

    glTF has no procedural textures: a Base Color driven by nodes is exported as
    white. Inside this block the Principled BSDF of every ``AIG_`` material takes
    ``diffuse_color`` instead; the node links come back afterwards.
    """
    saved = []
    for mat in bpy.data.materials:
        if not mat.name.startswith(PREFIX) or not mat.use_nodes or mat.node_tree is None:
            continue
        for node in mat.node_tree.nodes:
            if node.bl_idname != "ShaderNodeBsdfPrincipled":
                continue
            socket = node.inputs.get("Base Color")
            if socket is None or not socket.is_linked:
                continue
            links = [(link.from_socket, link.to_socket) for link in socket.links]
            for link in list(socket.links):
                mat.node_tree.links.remove(link)
            old = tuple(socket.default_value)
            socket.default_value = tuple(mat.diffuse_color)
            saved.append((mat, socket, links, old))
    try:
        yield
    finally:
        for mat, socket, links, old in saved:
            socket.default_value = old
            for source, target in links:
                mat.node_tree.links.new(source, target)


def material_name(key: str, style: Optional[str] = None) -> str:
    spec = PALETTE.get(key.upper(), PALETTE["PLASTER"])
    suffix = _styled(spec.key, style)
    return f"{PREFIX}{spec.key}" + (f"_{suffix}" if suffix else "")


def get_or_create(key: str, style: Optional[str] = None) -> "bpy.types.Material":
    """Return the material for ``key`` (in ``style``), creating it on first use.

    Unknown keys fall back to PLASTER rather than raising, so a hand-written
    JSON with a typo still renders something.
    """
    spec = PALETTE.get(key.upper(), PALETTE["PLASTER"])
    name = material_name(spec.key, style)

    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    # viewport / Workbench colour, and the flat colour of the glTF export
    mat.diffuse_color = _flat_color(spec, style)
    if _build(mat, spec.key, _styled(spec.key, style)):
        return mat

    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        _set_input(bsdf, "Base Color", spec.color)
        _set_input(bsdf, "Roughness", spec.roughness)
        _set_input(bsdf, "Metallic", spec.metallic)
        if spec.transmission > 0.0:
            # 4.x/5.x name first, then the legacy one.
            if not _set_input(bsdf, "Transmission Weight", spec.transmission):
                _set_input(bsdf, "Transmission", spec.transmission)
            _set_input(bsdf, "Alpha", spec.alpha)
            mat.blend_method = "BLEND" if hasattr(mat, "blend_method") else mat.blend_method
        if spec.key == "GLASS":
            _window_light(mat, bsdf)

    return mat


#: a lit window (the construction animation, LIGHT_WINDOW): warm light behind the glass
WINDOW_LIGHT = (1.0, 0.55, 0.24, 1.0)
WINDOW_LIGHT_STRENGTH = 9.0


def _window_light(mat, bsdf) -> None:
    """Emission of the glass = the object's ``aig_light`` (0 when absent: a dark window)."""
    tree = mat.node_tree
    attr = tree.nodes.new("ShaderNodeAttribute")
    attr.name = "AIG_WindowLight"
    attr.attribute_type = "OBJECT"
    attr.attribute_name = "aig_light"
    scale = tree.nodes.new("ShaderNodeMath")
    scale.operation = "MULTIPLY"
    scale.inputs[1].default_value = WINDOW_LIGHT_STRENGTH
    tree.links.new(attr.outputs["Fac"], scale.inputs[0])
    _set_input(bsdf, "Emission Color", WINDOW_LIGHT)
    strength = bsdf.inputs.get("Emission Strength")
    if strength is not None:
        tree.links.new(scale.outputs[0], strength)


def assign(obj: "bpy.types.Object", key: str, style: Optional[str] = None) -> "bpy.types.Material":
    """Replace ``obj``'s material slots with the single palette material."""
    mat = get_or_create(key, style)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return mat


def reset_cache() -> None:
    """Delete every material (and node group) this package created (used by tests / Clear)."""
    for mat in list(bpy.data.materials):
        if mat.name.startswith(PREFIX):
            bpy.data.materials.remove(mat)
    for group in list(bpy.data.node_groups):
        if group.name.startswith(PREFIX):
            bpy.data.node_groups.remove(group)
