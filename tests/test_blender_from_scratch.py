# -*- coding: utf-8 -*-
"""Build an M3 from ordinary Blender objects - no imported .m3 needed."""

import os
import tempfile
import unittest

import bpy

from blender_support import setup

from sc2_m3.core import attachments as core_attachments
from sc2_m3.core import materials as core_materials
from sc2_m3.core.document import M3Document


def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for action in list(bpy.data.actions):
        bpy.data.actions.remove(action)

class TestFromScratch(unittest.TestCase):

    def setUp(self):
        setup()
        clear_scene()

    def _convert(self, path):
        bpy.ops.object.select_all(action='DESELECT')
        if bpy.context.active_object is not None:
            bpy.context.active_object.select_set(True)
        return bpy.ops.sc2_m3.convert_to_m3(filepath=path)

    def test_plain_mesh_gets_a_bone_and_exports(self):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0)
        sphere = bpy.context.active_object
        sphere.name = 'Prop'
        sphere.data.uv_layers.new(name='uv0')

        folder = tempfile.mkdtemp(prefix='sc2m3_scratch_')
        out = os.path.join(folder, 'prop.m3')
        bpy.context.view_layer.objects.active = sphere
        result = self._convert(out)
        self.assertEqual(result, {'FINISHED'})
        self.assertTrue(os.path.getsize(out) > 1000)

        doc = M3Document.load(out)
        model = doc.model
        self.assertEqual(len(doc[model.bones]), 1, '没有骨架时应当自动建一根骨骼')
        self.assertEqual(len(doc[doc[model.divisions][0].regions]), 1)
        self.assertGreater(len(doc[model.vertices]), 0, '顶点应当被写进去')
        # the bounds make the game able to cull the model
        self.assertLess(model.boundings.min.x, -0.5)
        self.assertGreater(model.boundings.max.x, 0.5)

        clear_scene()
        getattr(bpy.ops.sc2_m3, 'import')(filepath=out)
        mesh = next(obj for obj in bpy.data.objects
                    if obj.type == 'MESH' and obj.data.uv_layers)
        self.assertGreater(len(mesh.data.vertices), 100)
        self.assertAlmostEqual(mesh.dimensions.x, 2.0, places=2)
        self.assertEqual([layer.name for layer in mesh.data.uv_layers][0], 'uv0')

    def test_static_mesh_has_native_vertex_format_and_complete_standard_material(self):
        bpy.ops.mesh.primitive_cube_add()
        mesh = bpy.context.active_object
        while mesh.data.uv_layers:
            mesh.data.uv_layers.remove(mesh.data.uv_layers[0])
        mesh.data.materials.append(bpy.data.materials.new('Rock'))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'rock.m3')
            self.assertEqual(self._convert(path), {'FINISHED'})
            doc = M3Document.load(path)
        self.assertEqual(doc.model.vertex_flags, 0x0182007D)
        bone, = doc[doc.model.bones]
        self.assertTrue(bone.bit_get('flags', 'skinned'))
        self.assertEqual((bone.batching.default, bone.batching.null), (1, 1))
        self.assertEqual(bone.rotation.null.w, 1)
        self.assertEqual((bone.scale.null.x, bone.scale.null.y, bone.scale.null.z), (1, 1, 1))
        material, = doc[doc.model.materials_standard]
        self.assertTrue(material.bit_get('flags', 'geometry_visible'))
        for field in material.desc.fields:
            if field.startswith('layer_'):
                layer, = doc[getattr(material, field)]
                self.assertEqual((layer.color_multiply.null, layer.color_brightness.null), (1, 1), field)
                self.assertEqual((layer.uv_tiling.null.x, layer.uv_tiling.null.y), (1, 1), field)
        self.assertEqual(doc[material.layer_alpha1][0].flags, 0)

    def test_explicit_shadow_only_material_keeps_draw_geometry_off(self):
        bpy.ops.mesh.primitive_cube_add()
        material = bpy.data.materials.new('Shadow only')
        material['sc2_m3_flags'] = 0
        bpy.context.active_object.data.materials.append(material)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'shadow.m3')
            self.assertEqual(self._convert(path), {'FINISHED'})
            doc = M3Document.load(path)
        exported, = doc[doc.model.materials_standard]
        self.assertFalse(exported.bit_get('flags', 'geometry_visible'))

    def test_armature_material_and_attachment_survive(self):
        bpy.ops.mesh.primitive_cube_add(size=2.0)
        cube = bpy.context.active_object
        cube.name = 'Body'
        cube.data.uv_layers.new(name='uv0')

        image = bpy.data.images.new('scratch', 4, 4, alpha=True)
        image.pixels = [0.5, 0.5, 0.5, 1.0] * 16
        texture_folder = tempfile.mkdtemp(prefix='sc2m3_tex_')
        image.filepath_raw = os.path.join(texture_folder, 'body.png')
        image.file_format = 'PNG'
        image.save()

        material = bpy.data.materials.new('body_mat')
        node = material.node_tree.nodes.new('ShaderNodeTexImage')
        node.image = image
        node.label = 'diff'
        cube.data.materials.append(material)

        bpy.ops.object.armature_add()
        armature = bpy.context.active_object
        armature.name = 'Rig'
        bpy.ops.object.mode_set(mode='EDIT')
        main = armature.data.edit_bones[0]
        main.name = 'Main'
        child = armature.data.edit_bones.new('BoneSpine01')
        child.head = (0.0, 0.0, 1.0)
        child.tail = (0.0, 0.0, 2.0)
        child.parent = main
        bpy.ops.object.mode_set(mode='OBJECT')

        cube.parent = armature
        group = cube.vertex_groups.new(name='Main')
        group.add([vertex.index for vertex in cube.data.vertices], 1.0, 'REPLACE')
        modifier = cube.modifiers.new('Armature', 'ARMATURE')
        modifier.object = armature

        empty = bpy.data.objects.new('Ref_Test', None)
        bpy.context.scene.collection.objects.link(empty)
        empty.parent = armature
        empty.parent_type = 'BONE'
        empty.parent_bone = 'BoneSpine01'
        empty['sc2_m3_attachment'] = 0

        folder = tempfile.mkdtemp(prefix='sc2m3_scratch2_')
        out = os.path.join(folder, 'rig.m3')
        bpy.context.view_layer.objects.active = armature
        self.assertEqual(self._convert(out), {'FINISHED'})

        doc = M3Document.load(out)
        model = doc.model
        bones = [doc[bone.name].content_to_string() for bone in doc[model.bones]]
        self.assertEqual(bones, ['Main', 'BoneSpine01'])

        records = core_materials.read_materials(doc)
        paths = [layer['path'] for record in records
                 for layer in record['layers'].values()]
        self.assertTrue(any(path.endswith('body.png') for path in paths),
                        f'材质应当带贴图路径，实际 {paths}')

        points = core_attachments.read_attachments(doc)
        self.assertEqual([(item['name'], item['bone']) for item in points],
                         [('Ref_Test', 1)], '附加点应当挂在 BoneSpine01 上')

        clear_scene()
        getattr(bpy.ops.sc2_m3, 'import')(filepath=out)
        mesh = next(obj for obj in bpy.data.objects
                    if obj.type == 'MESH' and obj.data.uv_layers)
        # eight corners, split into 24 because every face needs its own normal/uv
        self.assertEqual(len(mesh.data.vertices), 24)
        self.assertAlmostEqual(mesh.dimensions.x, 2.0, places=2)
        empty = next((obj for obj in bpy.data.objects
                      if 'sc2_m3_attachment' in obj.keys()), None)
        self.assertIsNotNone(empty)
        self.assertEqual(empty.parent_bone, 'BoneSpine01')


    def test_attachment_can_be_added_before_converting(self):
        bpy.ops.mesh.primitive_cube_add(size=2.0)
        cube = bpy.context.active_object
        cube.data.uv_layers.new(name='uv0')
        bpy.ops.object.armature_add()
        armature = bpy.context.active_object
        armature.name = 'Rig'
        bpy.ops.object.mode_set(mode='EDIT')
        edit_bones = armature.data.edit_bones
        edit_bones[0].name = 'Main'
        child = edit_bones.new('BoneSpine01')
        child.head = (0.0, 0.0, 1.0)
        child.tail = (0.0, 0.0, 2.0)
        child.parent = edit_bones[0]
        bpy.ops.object.mode_set(mode='OBJECT')

        cube.parent = armature
        group = cube.vertex_groups.new(name='Main')
        group.add([vertex.index for vertex in cube.data.vertices], 1.0, 'REPLACE')
        cube.modifiers.new('Armature', 'ARMATURE').object = armature

        bpy.context.view_layer.objects.active = armature
        armature.data.bones.active = armature.data.bones['BoneSpine01']
        self.assertEqual(bpy.ops.sc2_m3.attachment_add(), {'FINISHED'})
        empty = next(obj for obj in bpy.data.objects if obj.type == 'EMPTY')
        self.assertEqual(empty.parent_bone, 'BoneSpine01')

        folder = tempfile.mkdtemp(prefix='sc2m3_attach_')
        out = os.path.join(folder, 'attached.m3')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        self.assertEqual(bpy.ops.sc2_m3.convert_to_m3(filepath=out),
                         {'FINISHED'})

        doc = M3Document.load(out)
        points = core_attachments.read_attachments(doc)
        self.assertEqual([(item['name'], item['bone']) for item in points],
                         [(empty.name, 1)])


if __name__ == '__main__':
    unittest.main()
