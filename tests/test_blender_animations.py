# -*- coding: utf-8 -*-
"""Animation import: actions, bone order and poses.

The pose expectations come from an independent reference implementation
(``PoseEvaluator``): bone world positions computed straight from the M3 tracks.
Our baked Blender pose matches those matrices element for element.
"""

import unittest

import bpy
from mathutils import Vector

from blender_support import import_model, model_meshes, sample, setup

from sc2_m3.blender import animations, importer

#: bone world positions for Marine "Stand" at frame 0, from the reference evaluator
STAND_POSE = {
    'Main': (0.0, 0.0, 0.0),
    'BoneSpine01': (-0.0041, 0.0091, 0.5332),
    'BoneHandR': (-0.1449, -0.1458, 0.5319),
    'Shield': (0.3096, 0.0075, 0.6186),
    'BoneFootL': (0.1767, 0.0722, 0.0902),
}


class TestBlenderAnimations(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        return import_model(path)

    def test_actions_are_created(self):
        armature = self._import()
        actions = [action for action in bpy.data.actions
                   if action.get('sc2_m3_clip') is not None]
        self.assertEqual(len(actions), 24)
        names = sorted(action.get('sc2_m3_clip') for action in actions)
        self.assertIn('Stand', names)
        self.assertIn('Walk', names)
        self.assertIn('Attack', names)

    def test_default_action_is_assigned(self):
        armature = self._import()
        self.assertIsNotNone(armature.animation_data)
        self.assertIsNotNone(armature.animation_data.action)
        self.assertEqual(armature.animation_data.action.get('sc2_m3_clip'), 'Stand')

    def test_bone_order_is_preserved(self):
        """Blender reorders bones, so the M3 order has to be recorded explicitly."""
        armature = self._import()
        order = importer.bone_order(armature)
        self.assertEqual(len(order), 38)
        self.assertEqual(order[0], 'Main')
        self.assertEqual(sorted(order), sorted(bone.name for bone in armature.data.bones))
        # the raw Blender order is hierarchical and must not be used as the M3 order
        self.assertNotEqual([bone.name for bone in armature.data.bones], order)

    def test_stand_pose_matches_reference(self):
        armature = self._import()
        animations.assign_action(armature, bpy.data.actions['Stand'])
        bpy.context.scene.frame_set(0)
        bpy.context.view_layer.update()

        for name, expected in STAND_POSE.items():
            pose_bone = armature.pose.bones.get(name)
            self.assertIsNotNone(pose_bone, name)
            delta = (pose_bone.head - Vector(expected)).length
            self.assertLess(delta, 1e-3, f'{name} is not where the M3 data puts it')

    def test_actions_drive_the_skeleton(self):
        armature = self._import()
        scene = bpy.context.scene

        positions = {}
        for clip in ('Stand', 'Walk'):
            action = bpy.data.actions.get(clip)
            self.assertIsNotNone(action, clip)
            animations.assign_action(armature, action)
            scene.frame_set(0)
            bpy.context.view_layer.update()
            positions[clip] = armature.pose.bones['BoneFootL'].head.copy()

        animations.assign_action(armature, bpy.data.actions['Walk'])
        scene.frame_set(12)
        bpy.context.view_layer.update()
        moved = armature.pose.bones['BoneFootL'].head.copy()

        self.assertGreater((positions['Stand'] - positions['Walk']).length, 1e-4,
                           'both clips produced the same pose')
        self.assertGreater((positions['Walk'] - moved).length, 1e-4,
                           'the walk cycle does not move the foot')

    def test_action_curves_are_slotted(self):
        """Blender 4.4+ keeps curves inside slot channelbags, not on the action."""
        armature = self._import()
        action = bpy.data.actions['Stand']
        self.assertFalse(hasattr(action, 'fcurves'))
        slot = action.slots[0]
        bag = action.layers[0].strips[0].channelbag(slot)
        self.assertGreater(len(bag.fcurves), 0)
        self.assertEqual(armature.animation_data.action_slot, slot)

    def test_clip_list_drives_the_animation(self):
        """The panel list picks a clip by index, like clicking a row."""
        armature = self._import()
        items = armature.sc2_m3_clip_items
        self.assertEqual(len(items), 24)
        self.assertEqual(armature.sc2_m3_clip_index, 2)
        self.assertEqual(items[2].clip_name, 'Stand')

        armature.sc2_m3_clip_index = 3
        self.assertEqual(items[3].clip_name, 'Attack')
        self.assertEqual(armature.animation_data.action.name, 'Attack')
        self.assertEqual(getattr(armature, 'sc2_m3_clip'), 'Attack')

        self.assertEqual(bpy.ops.sc2_m3.clip_step(direction=1), {'FINISHED'})
        self.assertEqual(armature.animation_data.action.name, 'Stand 01')

        self.assertEqual(bpy.ops.sc2_m3.clip_select(name='Walk'), {'FINISHED'})
        self.assertEqual(armature.animation_data.action.name, 'Walk')
        self.assertEqual(armature.sc2_m3_clip_index, 0)

    def test_clips_are_pushed_to_nla(self):
        """Blender's own animation library: one muted NLA track per clip."""
        armature = self._import()
        tracks = armature.animation_data.nla_tracks

        self.assertEqual(len(tracks), 24)
        self.assertEqual(tracks[0].name, 'Walk')
        self.assertTrue(all(strip.mute for track in tracks for strip in track.strips))

        first = tracks[0].strips[0]
        self.assertIsNotNone(first.action)
        self.assertIsNotNone(first.action_slot)

        # the assigned action still plays; the muted library must not disturb it
        self.assertEqual(armature.animation_data.action.name, 'Stand')

    def test_nla_playback_matches_the_action(self):
        armature = self._import()
        scene = bpy.context.scene

        def foot_position():
            scene.frame_set(12)
            bpy.context.view_layer.update()
            return armature.pose.bones['BoneFootL'].head.copy()

        animations.assign_action(armature, bpy.data.actions['Walk'])
        direct = foot_position()

        armature.animation_data.action = None
        for track in armature.animation_data.nla_tracks:
            for strip in track.strips:
                strip.mute = track.name != 'Walk'
        through_nla = foot_position()

        self.assertLess((direct - through_nla).length, 1e-6,
                        'NLA playback differs from the action itself')

    def test_clip_index_and_dropdown(self):
        """All clips must be reachable, not just the assigned one."""
        armature = self._import()
        names = animations.clip_names(armature)
        self.assertEqual(len(names), 24)
        self.assertEqual(getattr(armature, 'sc2_m3_clip', None), 'Stand')

        armature.sc2_m3_clip = 'Walk'
        self.assertEqual(armature.animation_data.action.name, 'Walk')

        self.assertTrue(animations.assign_clip(armature, 'Attack'))
        self.assertEqual(armature.animation_data.action.name, 'Attack')
        self.assertEqual(animations.clip_names(armature)[0], 'Walk')

    def test_clip_index_does_not_leak_between_models(self):
        armature = self._import()
        first = animations.clip_names(armature)

        path = sample('Zealot.m3')
        if path is None:
            self.skipTest('Zealot.m3 not present')
        second_armature = import_model(path)

        self.assertEqual(len(first), 24)
        self.assertEqual(len(animations.clip_names(second_armature)), 20)
        self.assertEqual(animations.clip_names(armature), first)

    def test_panel_finds_the_model_when_a_mesh_is_selected(self):
        """Clicking the model selects the mesh child; the panel must still work."""
        from sc2_m3 import ui

        armature = self._import()
        mesh = model_meshes(armature)[0]

        # deselect everything, then select only the mesh like a viewport click
        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = mesh

        resolved = ui._model_object(bpy.context)
        self.assertEqual(resolved, armature)
        self.assertEqual(len(animations.clip_names(resolved)), 24)
        self.assertEqual(getattr(resolved, 'sc2_m3_clip', None), 'Stand')

        # an attachment empty is parented to the armature too
        from sc2_m3.blender import attachments

        empty = attachments.attachment_objects(armature)[0]
        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        empty.select_set(True)
        bpy.context.view_layer.objects.active = empty
        self.assertEqual(ui._model_object(bpy.context), armature)


if __name__ == '__main__':
    unittest.main()
