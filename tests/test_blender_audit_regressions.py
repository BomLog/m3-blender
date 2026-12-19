# -*- coding: utf-8 -*-
"""Regression coverage for the 2026-10-25 project assessment."""
import math
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bpy
from mathutils import Euler, Quaternion, Vector

from blender_support import setup, import_model, sample
from sc2_m3.blender import animations, anim_export, exporter
from sc2_m3.core import animations as core_animations, vertexfmt
from sc2_m3.core.document import M3Document
from sc2_m3.ui import SC2M3_OT_convert_to_m3


def select(obj):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def make_rig(bone_count=1):
    bpy.ops.mesh.primitive_cube_add()
    mesh = bpy.context.object
    bpy.ops.object.armature_add()
    arm = bpy.context.object
    bpy.ops.object.mode_set(mode='EDIT')
    arm.data.edit_bones[0].name = 'B0'
    for index in range(1, bone_count):
        bone = arm.data.edit_bones.new(f'B{index}')
        bone.head = (index, 0, 0)
        bone.tail = (index, 0, 1)
    bpy.ops.object.mode_set(mode='OBJECT')
    mesh.parent = arm
    mesh.modifiers.new('Armature', 'ARMATURE').object = arm
    mesh.vertex_groups.new(name='B0').add(list(range(8)), 1, 'REPLACE')
    return mesh, arm


def make_action(arm, name, end=2, rotation=False, sparse=False):
    arm.animation_data_create()
    action = bpy.data.actions.new(name)
    arm.animation_data.action = action
    bone = arm.pose.bones[0]
    channel = 'rotation_euler' if rotation else 'location'
    if rotation:
        bone.rotation_mode = 'XYZ'
    for frame, value in ((1, 0), (30, end)):
        setattr(bone, channel, (0, 0, value))
        bone.keyframe_insert(channel, frame=frame, index=2 if sparse else -1)
    track = arm.animation_data.nla_tracks.new()
    track.name = name
    track.mute = True
    track.strips.new(name, 1, action)
    bpy.context.scene.frame_set(1)
    return action


class TestAuditRegressions(unittest.TestCase):
    def test_fractional_clip_boundary_is_not_rounded_to_whole_frame(self):
        times = anim_export._sample_frames(SimpleNamespace(start_ms=42, end_ms=1995), 30)
        self.assertEqual(times[0], 42)
        self.assertEqual(times[-1], 1995)
        self.assertTrue(all(42 <= value <= 1995 for value in times))

    def setUp(self):
        setup()
        animations.set_frame_rate(30)
        bpy.context.scene.render.fps = 30
        bpy.context.scene.render.fps_base = 1
        self.directory = tempfile.TemporaryDirectory(prefix='sc2m3_audit_')
        self.addCleanup(self.directory.cleanup)
        self.path = str(Path(self.directory.name) / 'model.m3')

    def convert(self, obj, animation=True):
        select(obj)
        self.assertEqual(bpy.ops.sc2_m3.convert_to_m3(
            filepath=self.path, export_animation=animation), {'FINISHED'})
        return M3Document.load(self.path)

    def vertices(self, doc):
        desc = vertexfmt.vertex_description(doc.model.vertex_flags)
        data = bytes(doc[doc.model.vertices])
        return desc.instances(buffer=data, count=len(data) // desc.size)

    def assert_cancelled(self, **kwargs):
        try:
            result = bpy.ops.sc2_m3.convert_to_m3(**kwargs)
        except RuntimeError:
            return  # Blender raises for an operator's ERROR report.
        self.assertEqual(result, {'CANCELLED'})

    def assert_pristine_cube(self, cube):
        self.assertEqual(list(bpy.data.objects), [cube])
        self.assertIsNone(cube.parent)
        self.assertEqual(len(cube.vertex_groups), 0)
        self.assertEqual(len(cube.modifiers), 0)
        self.assertNotIn('sc2_m3_region', cube)
        self.assertEqual(bpy.context.active_object, cube)
        self.assertTrue(cube.select_get())

    def test_conversion_does_not_steal_existing_model_regions(self):
        old_mesh, old_arm = make_rig()
        old_mesh['sc2_m3_region'] = 0
        new_mesh, new_arm = make_rig()
        self.convert(new_arm, animation=False)
        self.assertEqual(old_mesh.parent, old_arm)
        self.assertEqual(new_mesh.parent, new_arm)
        self.assertIn('sc2_m3_region', new_mesh)

    def test_unrigged_selection_does_not_use_unrelated_only_armature(self):
        old_mesh, old_arm = make_rig()
        old_mesh['sc2_m3_region'] = 0
        bpy.ops.mesh.primitive_cube_add(size=7)
        cube = bpy.context.object
        doc = self.convert(cube, animation=False)
        self.assertEqual(old_mesh.parent, old_arm)
        self.assertIn('sc2_m3_region', cube)
        self.assertNotEqual(cube.parent, old_arm)
        self.assertAlmostEqual(doc.model.boundings.max.x, 3.5, places=4)

    def test_empty_path_leaves_scene_unchanged(self):
        bpy.ops.mesh.primitive_cube_add()
        cube = bpy.context.object
        self.assert_cancelled(filepath='')
        self.assert_pristine_cube(cube)

    def test_export_failure_restores_scene(self):
        bpy.ops.mesh.primitive_cube_add()
        cube = bpy.context.object
        with patch.object(exporter, 'export_m3', side_effect=OSError('disk full')):
            self.assert_cancelled(filepath=self.path)
        self.assert_pristine_cube(cube)
        self.assertFalse(Path(self.path).exists())

    def test_failed_replace_preserves_existing_file_and_scene(self):
        bpy.ops.mesh.primitive_cube_add()
        cube = bpy.context.object
        original = b'previous model must survive'
        Path(self.path).write_bytes(original)
        with patch.object(exporter.os, 'replace', side_effect=PermissionError('file locked')):
            self.assert_cancelled(filepath=self.path)
        self.assertEqual(Path(self.path).read_bytes(), original)
        self.assertEqual([item.name for item in Path(self.directory.name).iterdir()], ['model.m3'])
        self.assert_pristine_cube(cube)

    def test_invoke_opens_file_selector_without_changing_scene(self):
        bpy.ops.mesh.primitive_cube_add()
        cube = bpy.context.object
        manager = Mock()
        context = SimpleNamespace(window_manager=manager, blend_data=bpy.data)
        operator = SimpleNamespace(filepath=self.path, filename_ext='.m3')
        result = SC2M3_OT_convert_to_m3.invoke(operator, context, None)
        self.assertEqual(result, {'RUNNING_MODAL'})
        manager.fileselect_add.assert_called_once_with(operator)
        self.assert_pristine_cube(cube)

    def test_failed_conversion_restores_split_mesh_and_properties(self):
        mesh, arm = make_rig()
        for name in ('First', 'Second'):
            mesh.data.materials.append(bpy.data.materials.new(name))
        mesh.data.polygons[0].material_index = 1
        action = make_action(arm, 'Move')
        arm['sc2_m3_source'] = 'original archive'
        mesh['sc2_m3_region'] = 7
        before = {obj.name for obj in bpy.data.objects}
        select(arm)
        with patch.object(exporter, 'export_m3', side_effect=OSError('disk full')):
            self.assert_cancelled(filepath=self.path)
        self.assertEqual({obj.name for obj in bpy.data.objects}, before)
        self.assertFalse(mesh.hide_get())
        self.assertFalse(mesh.hide_viewport)
        self.assertEqual(mesh.parent, arm)
        self.assertEqual(mesh['sc2_m3_region'], 7)
        self.assertEqual(arm['sc2_m3_source'], 'original archive')
        self.assertNotIn(animations.CLIP_PROP, action)
        self.assertEqual(bpy.context.active_object, arm)

    def test_default_uvmap_survives_roundtrip(self):
        bpy.ops.mesh.primitive_cube_add()
        cube = bpy.context.object
        expected = {tuple(round(v, 4) for v in item.uv)
                    for item in cube.data.uv_layers.active.data}
        self.convert(cube, animation=False)
        setup()
        loaded = import_model(self.path)
        mesh = next(child for child in loaded.children
                    if child.type == 'MESH' and 'sc2_m3_region' in child)
        actual = {tuple(round(v, 4) for v in item.uv)
                  for item in mesh.data.uv_layers['uv0'].data}
        self.assertEqual(actual, expected)

    def test_four_weights_survive_conversion(self):
        mesh, arm = make_rig(4)
        weights = (.4, .3, .2, .1)
        for index, weight in enumerate(weights):
            group = mesh.vertex_groups.get(f'B{index}') or mesh.vertex_groups.new(name=f'B{index}')
            group.add(list(range(8)), weight, 'REPLACE')
        doc = self.convert(arm, animation=False)
        vertex = self.vertices(doc)[0]
        actual = [getattr(vertex, f'weight{i}', 0) / 255 for i in range(4)]
        for value, expected in zip(actual, weights):
            self.assertAlmostEqual(value, expected, delta=1 / 255)

    def test_scene_fps_base_controls_clip_duration(self):
        bpy.context.scene.render.fps = 60
        bpy.context.scene.render.fps_base = 1.001
        _mesh, arm = make_rig()
        make_action(arm, 'At60fps')
        doc = self.convert(arm)
        clip = core_animations.read_clips(doc)[0]
        self.assertAlmostEqual(clip.end_ms - clip.start_ms, 29 / (60 / 1.001) * 1000, delta=1)

    def test_each_owned_action_keeps_its_pose(self):
        _mesh, arm = make_rig()
        expected = {}
        for name, end in (('MoveA', 2), ('MoveB', 4)):
            action = make_action(arm, name, end=end)
            animations.assign_action(arm, action)
            bpy.context.scene.frame_set(30)
            expected[name] = arm.pose.bones[0].matrix_basis.copy()
        self.convert(arm)
        setup()
        loaded = import_model(self.path)
        for name, wanted in expected.items():
            with self.subTest(clip=name):
                self.assertTrue(animations.assign_clip(loaded, name))
                bpy.context.scene.frame_set(30)
                actual = loaded.pose.bones[0].matrix_basis
                self.assertLess(max(abs(actual[i][j] - wanted[i][j])
                                    for i in range(4) for j in range(4)), .01)

    def test_euler_animation_survives_as_rotation(self):
        _mesh, arm = make_rig()
        make_action(arm, 'EulerSpin', end=math.pi / 2, rotation=True)
        self.convert(arm)
        setup()
        loaded = import_model(self.path)
        self.assertTrue(animations.assign_clip(loaded, 'EulerSpin'))
        bpy.context.scene.frame_set(30)
        actual = loaded.pose.bones[0].matrix_basis.to_quaternion()
        expected = Euler((0, 0, math.pi / 2)).to_quaternion()
        self.assertLess(actual.rotation_difference(expected).angle, .01)

    def test_other_models_actions_do_not_become_clips(self):
        _mesh, first = make_rig()
        make_action(first, 'FirstOnly')
        _mesh, second = make_rig()
        make_action(second, 'SecondOnly')
        doc = self.convert(first)
        self.assertEqual([clip.name for clip in core_animations.read_clips(doc)], ['FirstOnly'])

    def test_shared_action_uses_target_slot_frame_range(self):
        _mesh, arm = make_rig()
        action = bpy.data.actions.new('Shared')
        target_slot = action.slots.new(id_type='OBJECT', name='Target')
        other_slot = action.slots.new(id_type='OBJECT', name='Other')
        strip = action.layers.new('Base').strips.new(type='KEYFRAME')
        for slot, frames in ((target_slot, (1, 30)), (other_slot, (100, 200))):
            bag = strip.channelbag(slot, ensure=True)
            curve = bag.fcurves.new('pose.bones["B0"].location', index=2)
            curve.keyframe_points.insert(frames[0], 0)
            curve.keyframe_points.insert(frames[1], 2)
        arm.animation_data_create()
        arm.animation_data.action = action
        arm.animation_data.action_slot = target_slot
        doc = self.convert(arm)
        clip = core_animations.read_clips(doc)[0]
        self.assertEqual((clip.start_ms, clip.end_ms), (33, 1000))

    def test_same_named_imported_clips_remain_isolated(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 sample unavailable')
        first = import_model(path)
        animations.assign_clip(first, 'Stand')
        bpy.context.scene.frame_set(10)
        wanted = first.pose.bones['BoneSpine02'].matrix_basis.copy()
        second = import_model(path)
        animations.assign_clip(second, 'Stand')
        bpy.context.scene.frame_set(10)
        bone = second.pose.bones['BoneSpine02']
        bone.rotation_quaternion = Euler((1, 0, 0)).to_quaternion()
        bone.keyframe_insert('rotation_quaternion', frame=10)
        select(first)
        self.assertEqual(bpy.ops.sc2_m3.export(filepath=self.path), {'FINISHED'})
        setup()
        loaded = import_model(self.path)
        animations.assign_clip(loaded, 'Stand')
        bpy.context.scene.frame_set(10)
        actual = loaded.pose.bones['BoneSpine02'].matrix_basis
        self.assertLess(max(abs(actual[i][j] - wanted[i][j])
                            for i in range(4) for j in range(4)), .01)

    def test_unapplied_modifier_is_not_silently_discarded(self):
        bpy.ops.mesh.primitive_cube_add()
        cube = bpy.context.object
        cube.modifiers.new('Subdivision', 'SUBSURF').levels = 2
        # Safe rejection is supported until evaluated geometry is implemented.
        try:
            result = bpy.ops.sc2_m3.convert_to_m3(filepath=self.path, export_animation=False)
        except RuntimeError as error:
            self.assertRegex(str(error).lower(), 'modifier|修改器|subdivision')
            self.assertEqual(cube.parent, None)
            return
        if result == {'CANCELLED'}:
            self.assertIsNone(cube.parent)
            return
        doc = M3Document.load(self.path)
        division = doc[doc.model.divisions][0]
        self.assertGreater(len(doc[division.faces]) // 3, 12)

    def test_point_colors_use_vertex_indices(self):
        bpy.ops.mesh.primitive_cube_add()
        cube = bpy.context.object
        color = cube.data.color_attributes.new(name='Color', type='FLOAT_COLOR', domain='POINT')
        for index, item in enumerate(color.data):
            item.color = (index / 8, 0, 0, 1)
        vertices, _faces, _bones = exporter._gather_region(
            cube, ['uv0'], 4, {}, False, True, True, 16, 0)
        expected = {tuple(vertex.co): index / 8 for index, vertex in enumerate(cube.data.vertices)}
        for vertex in vertices:
            self.assertAlmostEqual(vertex['color'][0], expected[vertex['pos']], places=6)

    def test_sparse_curve_respects_array_index(self):
        _mesh, arm = make_rig()
        action = make_action(arm, 'SparseZ', end=2, sparse=True)
        bag = action.layers[0].strips[0].channelbag(action.slots[0])
        curves = anim_export._curves_for(bag, 'B0')
        matrix = anim_export._basis_at(curves, 30, (
            Vector((0, 0, 0)), Quaternion((1, 0, 0, 0)), Vector((1, 1, 1))))
        self.assertLess((matrix.translation - Vector((0, 0, 2))).length, 1e-6)

    def test_sparse_rotation_and_scale_keep_component_defaults(self):
        _mesh, arm = make_rig()
        arm.animation_data_create()
        action = bpy.data.actions.new('SparseQuaternion')
        arm.animation_data.action = action
        bone = arm.pose.bones[0]
        bone.rotation_mode = 'QUATERNION'
        bone.rotation_quaternion = Quaternion((1, 0, 0, .5))
        bone.keyframe_insert('rotation_quaternion', index=3, frame=30)
        bone.scale = (1, 2, 1)
        bone.keyframe_insert('scale', index=1, frame=30)
        bag = action.layers[0].strips[0].channelbag(action.slots[0])
        matrix = anim_export._basis_at(anim_export._curves_for(bag, 'B0'), 30, (
            Vector((0, 0, 0)), Quaternion((1, 0, 0, 0)), Vector((1, 1, 1))))
        expected = Quaternion((1, 0, 0, .5)).to_matrix().to_4x4()
        for row in range(3):
            expected[row][1] *= 2
        self.assertLess(max(abs(matrix[i][j] - expected[i][j])
                            for i in range(4) for j in range(4)), 1e-6)

    def test_sparse_motion_on_rotated_rest_bone_roundtrips(self):
        _mesh, arm = make_rig()
        select(arm)
        bpy.ops.object.mode_set(mode='EDIT')
        bone = arm.data.edit_bones[0]
        bone.head = (1, 2, 3)
        bone.tail = (2, 3, 4)
        bone.roll = .4
        bpy.ops.object.mode_set(mode='OBJECT')
        make_action(arm, 'SparseZ', end=2, sparse=True)
        bpy.context.scene.frame_set(30)
        expected = arm.pose.bones[0].matrix.copy()
        self.convert(arm)
        setup()
        loaded = import_model(self.path)
        self.assertTrue(animations.assign_clip(loaded, 'SparseZ'))
        bpy.context.scene.frame_set(30)
        actual = loaded.pose.bones[0].matrix
        self.assertLess(max(abs(actual[i][j] - expected[i][j])
                            for i in range(4) for j in range(4)), .01)

    def test_sparse_motion_preserves_unkeyed_pose_components(self):
        _mesh, arm = make_rig()
        make_action(arm, 'SparseZ', end=2, sparse=True)
        bone = arm.pose.bones[0]
        bone.location.x = 3
        bpy.context.scene.frame_set(30)
        expected = bone.matrix.copy()
        self.convert(arm)
        setup()
        loaded = import_model(self.path)
        self.assertTrue(animations.assign_clip(loaded, 'SparseZ'))
        bpy.context.scene.frame_set(30)
        actual = loaded.pose.bones[0].matrix
        self.assertLess(max(abs(actual[i][j] - expected[i][j])
                            for i in range(4) for j in range(4)), .01)


class TestRoundtripComparison(unittest.TestCase):
    def test_vertex_after_first_500_is_checked(self):
        from roundtrip_all import compare
        before = {'points': [(float(i), 0, 0) for i in range(600)]}
        after = {'points': list(before['points'])}
        after['points'][550] = (10000, 0, 0)
        problems, worst = compare(before, after)
        self.assertTrue(problems)
        self.assertGreater(worst, 9000)

    def test_missing_source_vertex_is_checked_in_reverse(self):
        from roundtrip_all import compare
        before = {'points': [(0, 0, 0), (5, 0, 0)]}
        after = {'points': [(0, 0, 0)]}
        problems, worst = compare(before, after)
        self.assertTrue(problems)
        self.assertEqual(worst, 5)

    def test_missing_triangle_is_detected_with_same_vertex_cloud(self):
        from roundtrip_all import compare
        points = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        before = {'points': points, 'triangles': Counter({tuple(points): 2})}
        after = {'points': points, 'triangles': Counter({tuple(points): 1})}
        problems, worst = compare(before, after)
        self.assertTrue(any('triangles' in problem for problem in problems))
        self.assertEqual(worst, 0)


if __name__ == '__main__':
    unittest.main()
