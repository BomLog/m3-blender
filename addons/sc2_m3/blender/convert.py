# -*- coding: utf-8 -*-
"""Conversions between M3 and Blender value conventions.

M3 stores matrices with row vectors (translation in the last row) while Blender
uses column vectors, so a matrix needs transposing.  M3 also has its own facing
axis, which is why the bone rest matrices are rotated by ``rot_fix_matrix``.
These helpers are ported from m3studio so the numbers keep matching models that
were already verified in 3ds Max / the SC2 editor.
"""

import mathutils

# Maps M3's bone axes onto Blender's: (x, y, z) -> (y, -x, z)
rot_fix_matrix = mathutils.Matrix(((0.0, 1.0, 0.0, 0.0),
                                   (-1.0, 0.0, 0.0, 0.0),
                                   (0.0, 0.0, 1.0, 0.0),
                                   (0.0, 0.0, 0.0, 1.0)))
rot_fix_matrix_transpose = rot_fix_matrix.transposed()

UV_SCALE = 32768.0


def to_bl_matrix(m3_matrix):
    """M3 Matrix44 (row vectors) -> Blender Matrix (column vectors)."""
    return mathutils.Matrix((
        (m3_matrix.x.x, m3_matrix.y.x, m3_matrix.z.x, m3_matrix.w.x),
        (m3_matrix.x.y, m3_matrix.y.y, m3_matrix.z.y, m3_matrix.w.y),
        (m3_matrix.x.z, m3_matrix.y.z, m3_matrix.z.z, m3_matrix.w.z),
        (m3_matrix.x.w, m3_matrix.y.w, m3_matrix.z.w, m3_matrix.w.w),
    ))


def to_m3_matrix(bl_matrix):
    """Blender Matrix -> M3 Matrix44 fields, as a plain 4x4 row list."""
    return [[bl_matrix[row][col] for col in range(4)] for row in range(4)]


def to_bl_vec3(m3_vector):
    return mathutils.Vector((m3_vector.x, m3_vector.y, m3_vector.z))


def to_bl_quat(m3_quat):
    return mathutils.Quaternion((m3_quat.w, m3_quat.x, m3_quat.y, m3_quat.z))


def to_bl_uv(m3_uv, uv_multiply, uv_offset):
    """M3 stores UVs as int16; the region supplies multiply/offset and V is flipped."""
    return (m3_uv.x * uv_multiply / UV_SCALE + uv_offset,
            -m3_uv.y * uv_multiply / UV_SCALE - uv_offset + 1.0)


def to_m3_uv(bl_u, bl_v, uv_multiply, uv_offset):
    """Inverse of :func:`to_bl_uv`, returning a float pair to be packed as int16."""
    return ((bl_u - uv_offset) * UV_SCALE / uv_multiply,
            (1.0 - bl_v - uv_offset) * UV_SCALE / uv_multiply)


def unpack_u8n(value):
    """Packed 0..255 normal component -> -1..1."""
    return value / 127.5 - 1.0


def pack_u8n(value):
    """-1..1 -> packed 0..254 (the editor never emits 255)."""
    return max(0, min(254, int(round((value + 1.0) * 127.5))))


def unpack_color(col):
    """COL is stored BGRA."""
    return (col.r / 255.0, col.g / 255.0, col.b / 255.0, col.a / 255.0)
