# -*- coding: utf-8 -*-
"""Import every sample, export it, re-import, and report what changed.

    blender --background --python tests/roundtrip_all.py

Checks the counts that must survive (bones, skinned meshes, materials, clips,
attachment points) and the geometry: every vertex of the re-imported model must exist
in the original.  Vertex *counts* may differ because the exporter splits vertices at
UV and normal seams, which is expected.
"""

import glob
import math
import os
import sys
from collections import Counter

import bpy
from mathutils.kdtree import KDTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDONS = os.path.join(ROOT, 'addons')
if ADDONS not in sys.path:
    sys.path.insert(0, ADDONS)
if not hasattr(bpy.ops, 'sc2_m3') or not hasattr(bpy.ops.sc2_m3, 'import'):
    import sc2_m3
    sc2_m3.register()

DATA = os.path.join(ROOT, 'tests', 'data')
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.tmp', 'roundtrip')


def clear():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    for action in list(bpy.data.actions):
        bpy.data.actions.remove(action)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)
    for image in list(bpy.data.images):
        if image.name != 'Render Result':
            bpy.data.images.remove(image)


def snapshot(armature):
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    skinned = [obj for obj in meshes
               if any(modifier.type == 'ARMATURE' for modifier in obj.modifiers)]
    points = []
    triangles = Counter()
    for obj in skinned:
        points.extend(tuple(vertex.co) for vertex in obj.data.vertices)
        obj.data.calc_loop_triangles()
        for triangle in obj.data.loop_triangles:
            triangles[tuple(sorted(tuple(round(value, 4) for value in obj.data.vertices[index].co)
                                   for index in triangle.vertices))] += 1
    return {
        'bones': len(armature.data.bones),
        'meshes': len(meshes),
        'skinned': len(skinned),
        'materials': len([material for material in bpy.data.materials
                          if material.get('sc2_m3_material') is not None]),
        'clips': len([action for action in bpy.data.actions
                      if action.get('sc2_m3_clip')]),
        'attachments': len([obj for obj in bpy.data.objects
                            if obj.get('sc2_m3_attachment') is not None]),
        'points': points,
        'triangles': triangles,
    }


def compare(before, after):
    problems = [f'{key}: {before[key]} -> {after[key]}'
                for key in before
                if key not in ('points', 'triangles') and before[key] != after[key]]
    missing = before.get('triangles', Counter()) - after.get('triangles', Counter())
    added = after.get('triangles', Counter()) - before.get('triangles', Counter())
    if missing or added:
        problems.append(f'triangles missing={sum(missing.values())}, added={sum(added.values())}')
    if not before['points'] or not after['points']:
        if before['points'] != after['points']:
            problems.append('points missing on one side')
        return problems, 0.0

    # All vertices, in both directions; seam splitting may change vertex counts.
    worst = 0.0
    for source, target in ((before['points'], after['points']),
                           (after['points'], before['points'])):
        tree = KDTree(len(target))
        for index, point in enumerate(target):
            tree.insert(point, index)
        tree.balance()
        worst = max(worst, max(tree.find(point)[2] for point in source))
    if worst > 0.001:
        problems.append(f'geometry moved by {worst:.4f} m')
    return problems, worst


def main():
    os.makedirs(OUT, exist_ok=True)
    results = []
    for path in sorted(glob.glob(os.path.join(DATA, '*.m3'))):
        name = os.path.basename(path)
        clear()
        try:
            getattr(bpy.ops.sc2_m3, 'import')(filepath=path)
            armature = next((obj for obj in bpy.data.objects
                             if obj.type == 'ARMATURE'), None)
            if armature is None:
                results.append((name, ['没有骨架'], 0.0))
                continue
            before = snapshot(armature)

            out = os.path.join(OUT, name)
            bpy.ops.object.select_all(action='DESELECT')
            armature.select_set(True)
            bpy.context.view_layer.objects.active = armature
            bpy.ops.sc2_m3.export(filepath=out)

            clear()
            getattr(bpy.ops.sc2_m3, 'import')(filepath=out)
            armature = next(obj for obj in bpy.data.objects
                            if obj.type == 'ARMATURE')
            after = snapshot(armature)
            problems, worst = compare(before, after)
            results.append((name, problems, worst))
        except Exception as error:  # noqa: BLE001 - report and continue
            results.append((name, [f'异常：{error}'], 0.0))

    print('=== 往返对比 ===')
    failures = 0
    for name, problems, worst in results:
        status = 'OK' if not problems else 'DIFF'
        if problems:
            failures += 1
        print(f'{name:34s} {status:5s} 几何偏差 {worst:.4f} m')
        for problem in problems:
            print('    ', problem)
    print(f'总计 {len(results)} 个模型，问题 {failures} 个')
    return failures


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
