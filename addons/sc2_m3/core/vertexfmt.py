# -*- coding: utf-8 -*-
"""M3 vertex layout.

``structures.xml`` does not describe the vertex buffer: its layout is implied by
``MODL.vertex_flags``.  This module synthesises the structure description for a
given flag word, so the generic schema code can read and write vertices.

The element order is

    pos | weight0..3 | lookup0..3 | normal | [color] | uv0..uvN | tangent | [extras]

which agrees with the independent parser in ``dds_viewer/m3_model.py``.
"""

from .schema import (M3FieldInt, M3FieldStructure, M3StructureDescription,
                     M3StructureHistory, structures)

# --- flag bits -------------------------------------------------------------
FLAG_POS = 0x00000001
FLAG_SKIN0 = 0x00000020          # two weight/lookup pairs
FLAG_SKIN1 = 0x00000040          # two more
FLAG_NORMAL_FLOAT = 0x00000080   # VEC3 float normal
FLAG_NORMAL = 0x00800000         # packed 3xuint8 + sign byte
FLAG_COLOR = 0x00000200
FLAG_UV0 = 0x00020000
FLAG_UV1 = 0x00040000
FLAG_UV2 = 0x00080000
FLAG_UV3 = 0x00100000
FLAG_EXTRA_UV = 0x40000000       # fifth UV set
FLAG_TANGENT_FLOAT = 0x00400000
FLAG_TANGENT = 0x01000000        # packed 3xuint8 + unused byte

UV_BITS = (FLAG_UV0, FLAG_UV1, FLAG_UV2, FLAG_UV3)


def uv_layer_count(vertex_flags):
    """How many UV sets the vertex buffer carries."""
    return sum(1 for bit in UV_BITS if vertex_flags & bit)


def has_color(vertex_flags):
    return bool(vertex_flags & FLAG_COLOR)


def has_tangent(vertex_flags):
    return bool(vertex_flags & (FLAG_TANGENT | FLAG_TANGENT_FLOAT))


def has_normal(vertex_flags):
    return bool(vertex_flags & (FLAG_NORMAL | FLAG_NORMAL_FLOAT))


def vertex_stride(vertex_flags):
    """Byte size of one vertex for the given flags."""
    return vertex_description(vertex_flags).size


def vertex_description(vertex_flags):
    """Build an :class:`M3StructureDescription` for a vertex flag word."""
    size = 0
    fields = []

    if vertex_flags & FLAG_POS:
        fields.append({0: M3FieldStructure('pos', structures['VEC3'].get_version(0))})
        size += 12

    lookup_pairs = 0
    if vertex_flags & FLAG_SKIN0:
        lookup_pairs += 2
    if vertex_flags & FLAG_SKIN1:
        lookup_pairs += 2

    for ii in range(lookup_pairs):
        fields.append({0: M3FieldInt('weight' + str(ii), 'uint8')})
        size += 1

    for ii in range(lookup_pairs):
        fields.append({0: M3FieldInt('lookup' + str(ii), 'uint8')})
        size += 1

    if vertex_flags & FLAG_NORMAL_FLOAT:
        fields.append({0: M3FieldStructure('normalf', structures['VEC3'].get_version(0))})
        size += 12

    if vertex_flags & FLAG_NORMAL:
        fields.append({0: M3FieldStructure('normal', structures['Vector3As3uint8'].get_version(0))})
        fields.append({0: M3FieldInt('sign', 'uint8')})
        size += 4

    # must come before the color component
    if vertex_flags & 0x100:
        fields.append({0: M3FieldInt('test100', 'uint32', 0)})
        size += 4

    if vertex_flags & FLAG_COLOR:
        fields.append({0: M3FieldStructure('col', structures['COL'].get_version(0))})
        size += 4

    if vertex_flags & 0x400:
        fields.append({0: M3FieldInt('test400', 'uint32', 0x00000000)})
        size += 4

    if vertex_flags & 0x800:
        fields.append({0: M3FieldInt('test800', 'uint32', 0xFFFFFFFF)})
        size += 4

    if vertex_flags & 0x1000:
        fields.append({0: M3FieldInt('test1000', 'uint32', 0xFFFFFFFF)})
        size += 4

    if vertex_flags & 0x2000:
        fields.append({0: M3FieldStructure('fuv0', structures['VEC2'].get_version(0))})
        size += 8
    if vertex_flags & 0x4000:
        fields.append({0: M3FieldStructure('fuv1', structures['VEC2'].get_version(0))})
        size += 8
    if vertex_flags & 0x8000:
        fields.append({0: M3FieldStructure('fuv2', structures['VEC2'].get_version(0))})
        size += 8
    if vertex_flags & 0x10000:
        fields.append({0: M3FieldStructure('fuv3', structures['VEC2'].get_version(0))})
        size += 8

    uv_coords = uv_layer_count(vertex_flags)
    if vertex_flags & FLAG_EXTRA_UV:
        uv_coords += 1

    for ii in range(uv_coords):
        fields.append({0: M3FieldStructure('uv' + str(ii),
                                           structures['Vector2As2int16'].get_version(0))})
        size += 4

    if vertex_flags & 0x200000:
        fields.append({0: M3FieldStructure('normalf', structures['VEC3'].get_version(0))})
        size += 12

    if vertex_flags & FLAG_TANGENT_FLOAT:
        fields.append({0: M3FieldStructure('tanf', structures['VEC3'].get_version(0))})
        size += 12

    if vertex_flags & FLAG_TANGENT:
        fields.append({0: M3FieldStructure('tan', structures['Vector3As3uint8'].get_version(0))})
        fields.append({0: M3FieldInt('unused', 'uint8')})
        size += 4

    for bit, count in ((0x2000000, 1), (0x4000000, 3), (0x8000000, 3), (0x10000000, 1),
                       (0x20000000, 1)):
        if vertex_flags & bit:
            for ii in range(count):
                name = 'test' + hex(bit)[2:] + ('' if count == 1 else str(ii))
                fields.append({0: M3FieldInt(name, 'uint32', 10000)})
                size += 4

    history = M3StructureHistory('VertexFormat' + hex(vertex_flags).zfill(8),
                                 {0: size}, fields)
    return history.get_version(0)
