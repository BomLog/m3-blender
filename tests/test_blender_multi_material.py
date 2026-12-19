# -*- coding: utf-8 -*-
"""A mesh with several materials becomes several M3 regions."""

import os
import tempfile
import unittest

import bpy

from blender_support import setup

from sc2_m3.core import materials as core_materials
from sc2_m3.core.document import M3Document


def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for action in list(bpy.data.actions):
        bpy.data.actions.remove(action)

class TestMultiMaterial(unittest.TestCase):

    def setUp(self):
        setup()
        clear_scene()

    def test_two_materials_become_two_regions(self):
        bpy.ops.mesh.primitive_cube_add(size=2.0)
        cube = bpy.context.active_object
        cube.name = 'Body'
        cube.data.uv_layers.new(name='uv0')
        cube.data.materials.append(bpy.data.materials.new('red'))
        cube.data.materials.append(bpy.data.materials.new('blue'))
        for index, polygon in enumerate(cube.data.polygons):
            polygon.material_index = index % 2

        bpy.ops.object.armature_add()
        armature = bpy.context.active_object
        armature.name = 'Rig'
        bpy.ops.object.mode_set(mode='EDIT')
        armature.data.edit_bones[0].name = 'Main'
        bpy.ops.object.mode_set(mode='OBJECT')

        cube.parent = armature
        group = cube.vertex_groups.new(name='Main')
        group.add([vertex.index for vertex in cube.data.vertices], 1.0, 'REPLACE')
        cube.modifiers.new('Armature', 'ARMATURE').object = armature

        folder = tempfile.mkdtemp(prefix='sc2m3_multi_')
        out = os.path.join(folder, 'multi.m3')
        bpy.context.view_layer.objects.active = armature
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        self.assertEqual(bpy.ops.sc2_m3.convert_to_m3(filepath=out),
                         {'FINISHED'})

        doc = M3Document.load(out)
        model = doc.model
        regions = doc[doc[model.divisions][0].regions]
        self.assertEqual(len(regions), 2, '两个材质应当是两个分区')
        self.assertEqual(sum(region.face_count for region in regions), 36,
                         '十二个三角面应当分到两个分区里')
        names = [record['name'] for record in core_materials.read_materials(doc)]
        self.assertEqual(sorted(names), ['blue', 'red'])

        # the split copies exist, the original is hidden so it is not drawn twice
        self.assertTrue(cube.hide_viewport or cube.hide_get())
        parts = [obj for obj in bpy.data.objects
                 if obj.type == 'MESH' and obj is not cube and 'sc2_m3_region' in obj]
        self.assertEqual(len(parts), 2)

        clear_scene()
        getattr(bpy.ops.sc2_m3, 'import')(filepath=out)
        meshes = [obj for obj in bpy.data.objects
                  if obj.type == 'MESH' and obj.data.uv_layers]
        self.assertEqual(len(meshes), 2)
        materials = sorted(slot.material.name.split('.')[0]
                           for obj in meshes for slot in obj.material_slots)
        self.assertEqual(materials, ['blue', 'red'])


if __name__ == '__main__':
    unittest.main()
