"""The interior of the house: room kinds and furniture.

:mod:`.catalogue` (the kinds of room and the pieces of furniture), :mod:`.shapes` (the boxes
of each piece), :mod:`.layout` (where every piece stands: the automatic layout by room kind)
and :mod:`.edits` (the tools: set_room_kind, add / move / remove_furniture, auto_furnish,
clear_furniture) are pure Python, tested with plain pytest. :mod:`.furniture` turns the layout
into Blender meshes; it is the only one that needs ``bpy`` and is not imported here, so
``blender.interior.layout`` imports anywhere.
"""
