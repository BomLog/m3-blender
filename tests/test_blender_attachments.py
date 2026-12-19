# -*- coding: utf-8 -*-
"""Attachment point objects and bone display styling."""

import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import animations, attachments, importer

EXPECTED_NAMES = ['Ref_Weapon', 'Ref_Hardpoint 02', 'Ref_Hardpoint 01', 'Ref_Head',
                  'Ref_Target', 'Ref_Hardpoint', 'Ref_Center', 'Ref_Origin',
                  'Ref_Overhead']


class TestBlenderAttachments(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self, name='Marine.m3'):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present')
        return import_model(path)

    def test_empties_are_created(self):
        armature = self._import()
        objects = attachments.attachment_objects(armature)
        self.assertEqual(len(objects), 9)
        self.assertEqual([obj.name for obj in objects], EXPECTED_NAMES)
        for obj in objects:
            self.assertEqual(obj.type, 'EMPTY')
            self.assertEqual(obj.parent, armature)
            self.assertEqual(obj.parent_type, 'BONE')
            self.assertTrue(obj.show_name)

    def test_empties_sit_on_the_bone_origin(self):
        armature = self._import()
        bpy.context.view_layer.update()

        for obj in attachments.attachment_objects(armature):
            pose_bone = armature.pose.bones.get(obj.parent_bone)
            self.assertIsNotNone(pose_bone)
            delta = (obj.matrix_world.translation - pose_bone.head).length
            self.assertLess(delta, 1e-4, f'{obj.name} is not on {obj.parent_bone}')

    def test_empties_follow_the_animation(self):
        armature = self._import()
        animations.assign_action(armature, bpy.data.actions['Walk'])
        bpy.context.scene.frame_set(0)
        bpy.context.view_layer.update()

        before = {obj.name: obj.matrix_world.translation.copy()
                  for obj in attachments.attachment_objects(armature)}
        bpy.context.scene.frame_set(10)
        bpy.context.view_layer.update()

        moved = max((obj.matrix_world.translation - before[obj.name]).length
                    for obj in attachments.attachment_objects(armature))
        self.assertGreater(moved, 0.02, 'attachment points did not follow the pose')

        # and they stay on their bones while animating
        for obj in attachments.attachment_objects(armature):
            pose_bone = armature.pose.bones.get(obj.parent_bone)
            delta = (obj.matrix_world.translation - pose_bone.head).length
            self.assertLess(delta, 1e-4, f'{obj.name} drifted off its bone')

    def test_visibility_toggle(self):
        armature = self._import()
        objects = attachments.attachment_objects(armature)
        self.assertFalse(any(obj.hide_viewport for obj in objects))

        armature.sc2_m3_show_attachments = False
        self.assertTrue(all(obj.hide_viewport for obj in objects))

        armature.sc2_m3_show_attachments = True
        self.assertFalse(any(obj.hide_viewport for obj in objects))

    def test_bone_display(self):
        armature = self._import()
        self.assertTrue(armature.show_in_front)
        self.assertEqual(armature.data.display_type, 'OCTAHEDRAL')

        skinned = [bone for bone in armature.data.bones
                   if bone.color.palette == attachments.COLOR_SKINNED]
        marked = [bone for bone in armature.data.bones
                  if bone.color.palette == attachments.COLOR_ATTACHMENT]
        self.assertGreater(len(skinned), 0, 'no skinned bone got its colour')
        self.assertGreater(len(marked), 0, 'no attachment bone got its colour')

    def test_selection_operator(self):
        armature = self._import()
        bpy.context.view_layer.objects.active = armature
        result = bpy.ops.sc2_m3.select_attachments()
        self.assertEqual(result, {'FINISHED'})
        selected = [obj for obj in bpy.context.selected_objects
                    if attachments.ATTACHMENT_INDEX_PROP in obj]
        self.assertEqual(len(selected), 9)

    def test_bone_collections_split_the_roles(self):
        """Helper bones exist only as anchors; keep them out of the deform skeleton."""
        armature = self._import()
        collections = armature.data.collections

        skinned = collections.get(attachments.BONE_COLLECTION_SKINNED)
        helpers = collections.get(attachments.BONE_COLLECTION_HELPER)
        marks = collections.get(attachments.BONE_COLLECTION_ATTACHMENT)
        self.assertIsNotNone(skinned)
        self.assertIsNotNone(helpers)
        self.assertIsNotNone(marks)

        self.assertEqual(len(skinned.bones), 20)
        self.assertEqual(len(helpers.bones), 9)
        self.assertEqual(len(marks.bones), 9)
        self.assertEqual(len(skinned.bones) + len(helpers.bones) + len(marks.bones),
                         len(armature.data.bones))

        self.assertIn('BoneSpine01', [bone.name for bone in skinned.bones])
        self.assertIn('Main', [bone.name for bone in helpers.bones])
        self.assertIn('Ref_Weapon', [bone.name for bone in marks.bones])

    def test_bone_collection_visibility(self):
        armature = self._import()
        collection = armature.data.collections[attachments.BONE_COLLECTION_HELPER]
        self.assertTrue(collection.is_visible)
        self.assertTrue(attachments.set_collection_visible(
            armature, attachments.BONE_COLLECTION_HELPER, False))
        self.assertFalse(collection.is_visible)
        attachments.set_collection_visible(armature,
                                           attachments.BONE_COLLECTION_HELPER, True)
        self.assertTrue(collection.is_visible)

    def test_bone_order_matches_attachment_bones(self):
        """Attachment empties must use the M3 bone names, not Blender's order."""
        armature = self._import()
        order = importer.bone_order(armature)
        for obj in attachments.attachment_objects(armature):
            self.assertIn(obj.parent_bone, order)


if __name__ == '__main__':
    unittest.main()
