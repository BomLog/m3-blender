# -*- coding: utf-8 -*-
"""Helpers for tests that must run inside Blender."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDONS = ROOT / "addons"
DATA = ROOT / "tests" / "data"

sys.path.insert(0, str(ADDONS))
sys.path.insert(0, str(ROOT / "tools"))

import bpy  # noqa: E402

import sc2_m3  # noqa: E402

STATE = {"registered": False}


def setup():
    """Register the add-on once and start from an empty scene."""
    if not STATE["registered"]:
        sc2_m3.register()
        STATE["registered"] = True
    bpy.ops.wm.read_factory_settings(use_empty=True)


def sample(name):
    path = DATA / name
    return path if path.exists() else None


def tmp_path(name):
    """A stable scratch path; bpy.app.tempdir moves between file reloads."""
    directory = ROOT / "tests" / ".tmp"
    directory.mkdir(parents=True, exist_ok=True)
    return str(directory / name)


def import_model(path):
    before = {obj.name for obj in bpy.data.objects if obj.type == 'ARMATURE'}
    op = getattr(bpy.ops.sc2_m3, "import")
    result = op(filepath=str(path))
    if result != {'FINISHED'}:
        raise RuntimeError(f'import failed: {result}')
    for obj in bpy.data.objects:
        if obj.type == 'ARMATURE' and obj.name not in before:
            return obj
    armatures = [obj for obj in bpy.data.objects if obj.type == 'ARMATURE']
    return armatures[-1]


def model_meshes(armature):
    """The model's own meshes (hit test volumes are meshes as well)."""
    return [child for child in armature.children
            if child.type == 'MESH' and 'sc2_m3_region' in child]


def region_objects(armature):
    """The model's own meshes only: hit test volumes are meshes too."""
    objs = [child for child in armature.children
            if child.type == 'MESH' and 'sc2_m3_region' in child]
    return sorted(objs, key=lambda obj: int(obj.get('sc2_m3_region', 0)))


def positions(obj):
    return sorted((round(v.co.x, 4), round(v.co.y, 4), round(v.co.z, 4))
                  for v in obj.data.vertices)


def triangle_positions(obj):
    """Position triples per polygon.

    Comparing these instead of raw vertex lists keeps the test honest when the
    exporter splits a vertex in two (same surface, more buffer entries).
    """
    mesh = obj.data
    triangles = []
    for poly in mesh.polygons:
        corners = [mesh.vertices[index].co for index in poly.vertices]
        rounded = tuple(sorted((round(co.x, 4), round(co.y, 4), round(co.z, 4))
                               for co in corners))
        triangles.append(rounded)
    return sorted(triangles)
