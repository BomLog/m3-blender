"""Independent emitter placement and clip transforms survive export and preview."""
import math
import unittest

import bpy
from mathutils import Matrix
import test_blender_parameter_animation as base
from blender_support import DATA, import_model, setup
from sc2_m3.blender import animations, exporter, nodes, particle_preview, scene_model
from sc2_m3.blender.convert import rot_fix_matrix_transpose, to_bl_matrix
from sc2_m3.core import animations as core_anim


class TestEffectTransforms(unittest.TestCase):
    setUp = base.TestParameterAnimation.setUp
    action = base.TestParameterAnimation.action
    write = base.TestParameterAnimation.write

    def enable(self, obj=None):
        from sc2_m3.blender import effect_transforms
        effect_transforms.enable(obj or self.node)
        return effect_transforms

    def matrix_equal(self, actual, expected):
        self.assertLess(max(abs(actual[r][c]-expected[r][c])
                            for r in range(4) for c in range(4)), 1e-5)

    def test_static_position_rotation_scale_and_reimport(self):
        self.enable()
        self.node.location = (2., 3., 4.)
        self.node.rotation_euler = (.2, -.3, .4)
        self.node.scale = (1.2, 1.2, 1.2)
        bpy.context.view_layer.update()
        expected = self.arm.matrix_world.inverted() @ self.node.matrix_world @ rot_fix_matrix_transpose
        for _ in range(2):
            doc = self.write()
            self.assertEqual(len(doc[doc.model.bones]), 2)
            index = doc[doc.model.particle_systems][0].bone
            self.assertEqual(index, 1)
            self.matrix_equal(to_bl_matrix(doc[doc.model.bone_rests][index].matrix).inverted(), expected)
        setup()
        self.arm = import_model(self.path)
        doc = self.write()
        index = doc[doc.model.particle_systems][0].bone
        self.assertEqual(len(doc[doc.model.bones]), 2)
        self.matrix_equal(to_bl_matrix(doc[doc.model.bone_rests][index].matrix).inverted(), expected)

    def test_clips_have_distinct_object_motion_and_preview_uses_selected_clip(self):
        module = self.enable()
        for name, distance in (('Stand', 2.), ('Walk', 6.)):
            action = self.action(name)
            bone = self.arm.pose.bones[0]
            for frame in (0, 30):
                bone.location = (0., 0., 0.)
                bone.keyframe_insert('location', frame=frame)
            self.write()
            node_action = module.bind_action(self.node, self.arm, name)
            for frame, x in ((0, 0.), (30, distance)):
                self.node.location.x = x
                self.node.keyframe_insert('location', frame=frame)
            for curve in scene_model._curves_of(node_action):
                for point in curve.keyframe_points:
                    point.interpolation = 'LINEAR'
        doc = self.write()
        entry = doc[doc.model.bones][doc[doc.model.particle_systems][0].bone]
        clips = {clip.name: clip for clip in core_anim.read_clips(doc)}
        # Blender bone X maps to M3 local -Y.
        self.assertAlmostEqual(clips['Stand'].tracks[entry.location.header.id].values[-1][1], -2.)
        self.assertAlmostEqual(clips['Walk'].tracks[entry.location.header.id].values[-1][1], -6.)
        self.arm.animation_data.action = bpy.data.actions['Stand']
        bpy.context.scene.frame_set(15)
        simulator = particle_preview.prepare(self.arm, [b.name for b in self.arm.data.bones])
        self.assertIsNotNone(simulator)
        names = particle_preview.STATE['bone_names']
        self.assertEqual(len(names), 2)
        actual = Matrix(particle_preview._update_matrices(self.arm, names)[1])
        self.assertAlmostEqual(actual.translation.x, 1.)
        self.assertEqual(self.node.animation_data.action, node_action, 'Preview must not switch the user action')
        expected = {name: clips[name].tracks[entry.location.header.id].values for name in clips}
        bpy.context.scene.frame_set(7)
        again = self.write()
        identifier = again[again.model.bones][1].location.header.id
        self.assertEqual({clip.name: clip.tracks[identifier].values
                          for clip in core_anim.read_clips(again)}, expected)

    def test_added_node_on_native_model_does_not_edit_scene_skeleton(self):
        setup()
        self.arm = import_model(DATA / 'Marine.m3')
        before = len(self.arm.data.bones)
        self.node = nodes.add(bpy.context, self.arm, 'light', self.arm.data.bones[0].name)
        self.enable()
        self.node.location.x = 3.
        doc = self.write()
        self.assertEqual(len(self.arm.data.bones), before)
        self.assertEqual(len(doc[doc.model.bones]), before + 1)
        self.assertEqual(doc[doc.model.lights][-1].bone, before)

    def test_deleting_node_removes_helper_and_invalid_scale_preserves_file(self):
        self.enable()
        self.write()
        from pathlib import Path
        before = Path(self.path).read_bytes()
        self.node.scale.x = 0.
        with self.assertRaisesRegex(ValueError, '缩放'):
            self.write()
        self.assertEqual(Path(self.path).read_bytes(), before)
        bpy.data.objects.remove(self.node, do_unlink=True)
        doc = self.write()
        self.assertEqual(len(doc[doc.model.bones]), 1)
        self.assertEqual(len(doc[doc.model.particle_systems]), 0)

    def clip(self, name='Stand'):
        bpy.context.view_layer.objects.active = self.arm
        self.assertEqual(bpy.ops.sc2_m3.parameter_clip(name=name, start=0, end=30), {'FINISHED'})
        # A real model channel keeps the clip exportable before object binding.
        bone = self.arm.pose.bones[0]
        for frame in (0, 30):
            bone.keyframe_insert('location', frame=frame)

    def test_ui_adopts_existing_action_and_rotation_scale_survive_save_and_m3a(self):
        from pathlib import Path
        from sc2_m3.blender import effect_transforms, m3a_export
        from sc2_m3.core.document import M3Document
        self.clip()
        bpy.context.view_layer.objects.active = self.node
        self.assertEqual(bpy.ops.sc2_m3.effect_transform(operation='ENABLE'), {'FINISHED'})
        self.node.rotation_mode = 'QUATERNION'
        for frame, angle, size in ((0, 0., 1.), (30, .8, 1.5)):
            self.node.rotation_quaternion = (math.cos(angle/2), 0., 0., math.sin(angle/2))
            self.node.scale = (size, size, size)
            self.node.keyframe_insert('rotation_quaternion', frame=frame)
            self.node.keyframe_insert('scale', frame=frame)
        action = self.node.animation_data.action
        self.assertEqual(bpy.ops.sc2_m3.effect_transform(operation='BIND', clip='Stand'), {'FINISHED'})
        self.assertEqual(self.node.animation_data.action, action)
        doc = self.write()
        bone = doc[doc.model.bones][1]
        clip = core_anim.read_clips(doc)[0]
        for component in clip.tracks[bone.scale.header.id].values[-1]:
            self.assertAlmostEqual(component, 1.5, places=5)
        self.assertAlmostEqual(abs(clip.tracks[bone.rotation.header.id].values[-1][0]), math.cos(.4), places=5)
        blend = str(Path(self.folder.name)/'transforms.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)
        self.arm = next(obj for obj in bpy.data.objects if obj.type == 'ARMATURE')
        doc = self.write()
        path = str(Path(self.folder.name)/'transforms.m3a')
        m3a_export.export_m3a(bpy.context, self.arm, path)
        self.assertEqual(core_anim.read_clips(M3Document.load(path))[0].tracks[bone.scale.header.id].values,
                         core_anim.read_clips(doc)[0].tracks[bone.scale.header.id].values)

    def test_baked_particles_use_independent_offset(self):
        from sc2_m3.blender import particle_bake
        import os
        from unittest.mock import patch
        self.enable()
        self.node.location.x = 7.
        values = dict(self.node[nodes.VALUE_PROP])
        values.update(emit_rate=30., emit_speed=0., size=(.1, .1, .1))
        self.node[nodes.VALUE_PROP] = values
        with patch.dict(os.environ, {'SC2M3_BACKEND': 'builtin'}):
            result = particle_bake.bake_armature(bpy.context, self.arm, duration=.3, hide_source=False)
        self.assertTrue(result)
        bpy.context.scene.frame_set(4)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        vertices = []
        for obj in result:
            evaluated = obj.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            vertices.extend(mesh.vertices[index].co.x for polygon in mesh.polygons
                            if polygon.area > 1e-8 for index in polygon.vertices)
            evaluated.to_mesh_clear()
        self.assertTrue(vertices)
        self.assertGreater(min(vertices), 6.)
        self.assertLess(max(vertices), 8.)

    def test_constant_motion_keeps_hold_before_jump_and_rejects_negative_key(self):
        module = self.enable()
        self.clip()
        action = module.bind_action(self.node, self.arm, 'Stand')
        for frame, x in ((0, 0.), (30, 2.)):
            self.node.location.x = x
            self.node.keyframe_insert('location', frame=frame)
        for curve in scene_model._curves_of(action):
            for point in curve.keyframe_points:
                point.interpolation = 'CONSTANT'
        doc = self.write()
        reference = doc[doc.model.bones][1].location
        track = core_anim.read_clips(doc)[0].tracks[reference.header.id]
        self.assertIn(999, track.frames)
        self.assertAlmostEqual(track.values[track.frames.index(999)][1], 0.)
        self.assertAlmostEqual(track.values[-1][1], -2.)
        self.node.scale = (-1., -1., 1.)
        self.node.keyframe_insert('scale', frame=15)
        self.node.scale = (1., 1., 1.)
        with self.assertRaisesRegex(ValueError, '缩放'):
            self.write()

    def test_shared_native_collection_does_not_receive_other_clip_motion(self):
        from sc2_m3.blender import archive
        from sc2_m3.core import animation_edit as edit
        from sc2_m3.core.document import M3Document
        setup()
        self.arm = import_model(DATA / 'Marine.m3')
        raw = M3Document.load_bytes(archive.load(self.arm))
        groups = edit.clip_groups(raw)
        names = list(groups)[:2]
        shared = list(raw[groups[names[0]].stc_indices])
        edit.replace_section(raw, groups[names[1]], 'stc_indices', content=shared)
        archive.store(self.arm, raw.to_bytes(), str(DATA / 'Marine.m3'))
        self.node = nodes.add(bpy.context, self.arm, 'particle', self.arm.data.bones[0].name)
        module = self.enable()
        module.bind_action(self.node, self.arm, names[0])
        for frame, x in ((0, 0.), (30, 2.)):
            self.node.location.x = x
            self.node.keyframe_insert('location', frame=frame)
        doc = self.write()
        identifier = doc[doc.model.bones][-1].location.header.id
        clips = {clip.name: clip for clip in core_anim.read_clips(doc)}
        self.assertIn(identifier, clips[names[0]].tracks)
        self.assertNotIn(identifier, clips[names[1]].tracks)

    def test_scene_frame_rate_change_keeps_motion_endpoint(self):
        module = self.enable()
        self.clip()
        module.bind_action(self.node, self.arm, 'Stand')
        for frame, x in ((0, 0.), (30, 3.)):
            self.node.location.x = x
            self.node.keyframe_insert('location', frame=frame)
        bpy.context.scene.render.fps = 60
        # Explicitly choose a half-second clip at the new scene rate.
        self.arm.animation_data.action[animations.CLIP_END_PROP] = 500
        doc = self.write()
        reference = doc[doc.model.bones][1].location
        track = core_anim.read_clips(doc)[0].tracks[reference.header.id]
        self.assertEqual(track.frames[-1], 500)
        self.assertAlmostEqual(track.values[-1][1], -3.)

    def test_object_only_clip_does_not_need_dummy_bone_keys(self):
        module = self.enable()
        bpy.context.view_layer.objects.active = self.arm
        self.assertEqual(bpy.ops.sc2_m3.parameter_clip(name='Stand', start=0, end=30), {'FINISHED'})
        module.bind_action(self.node, self.arm, 'Stand')
        for frame, x in ((0, 0.), (30, 4.)):
            self.node.location.x = x
            self.node.keyframe_insert('location', frame=frame)
        doc = self.write()
        clip = core_anim.read_clips(doc)[0]
        self.assertEqual(clip.name, 'Stand')
        entry = doc[doc.model.bones][1]
        self.assertEqual(set(clip.tracks), {getattr(entry, field).header.id
                                           for field in ('location', 'rotation', 'scale')})

    def test_binding_existing_action_retains_selected_slot(self):
        module = self.enable()
        self.clip()
        action = bpy.data.actions.new('SharedObjectAction')
        action.slots.new(id_type='OBJECT', name='OtherObject')
        chosen = action.slots.new(id_type='OBJECT', name=self.node.name)
        self.node.animation_data_create()
        self.node.animation_data.action = action
        self.node.animation_data.action_slot = chosen
        for frame, x in ((0, 0.), (30, 5.)):
            self.node.location.x = x
            self.node.keyframe_insert('location', frame=frame)
        module.bind_action(self.node, self.arm, 'Stand')
        self.assertEqual(self.node.animation_data.action_slot, chosen)
        doc = self.write()
        identifier = doc[doc.model.bones][1].location.header.id
        self.assertAlmostEqual(core_anim.read_clips(doc)[0].tracks[identifier].values[-1][1], -5.)

    def test_bake_samples_motion_at_nonzero_clip_start(self):
        from sc2_m3.blender import particle_bake
        import os
        from unittest.mock import patch
        module = self.enable()
        bpy.context.view_layer.objects.active = self.arm
        bpy.ops.sc2_m3.parameter_clip(name='Stand', start=30, end=60)
        action = module.bind_action(self.node, self.arm, 'Stand')
        for frame, x in ((30, 7.), (60, 10.)):
            self.node.location.x = x
            self.node.keyframe_insert('location', frame=frame)
        for curve in scene_model._curves_of(action):
            for key in curve.keyframe_points:
                key.interpolation = 'LINEAR'
        values = dict(self.node[nodes.VALUE_PROP])
        values.update(emit_rate=30., emit_speed=0., size=(.01, .01, .01))
        self.node[nodes.VALUE_PROP] = values
        with patch.dict(os.environ, {'SC2M3_BACKEND': 'builtin'}):
            result = particle_bake.bake_armature(bpy.context, self.arm, duration=.3, hide_source=False)
        self.assertTrue(result)
        points = [vertex.co.x for obj in result for vertex in obj.data.shape_keys.key_blocks['f4'].data]
        self.assertGreater(max(points), 7.3, 'Bake must start at source frame 30, not frame 0')


if __name__ == '__main__':
    unittest.main()
