"""Identity and interpolation boundaries for authored parameter animation."""
import unittest
from pathlib import Path

import bpy

import test_blender_parameter_animation as base
from blender_support import DATA, import_model, setup
from sc2_m3.blender import animations, nodes, parameter_animation as params, scene_model, track_sets
from sc2_m3.core import animations as core_anim


class TestParameterBoundaries(unittest.TestCase):
    setUp = base.TestParameterAnimation.setUp
    action = base.TestParameterAnimation.action
    key = base.TestParameterAnimation.key
    write = base.TestParameterAnimation.write

    def test_material_name_and_two_actions_survive_save_reopen(self):
        prop = params.bind_material(self.arm, self.mat, 'diff', 'uv_offset')
        stand = self.action('Stand'); stand.use_fake_user = True
        self.key(prop, 0, (0., 0.)); self.key(prop, 30, (1., 2.))
        self.write()
        walk = self.action('Walk'); walk.use_fake_user = True
        self.key(prop, 0, (0., 0.)); self.key(prop, 30, (3., 4.))
        before = self.write()
        reference = before[before[before.model.materials_standard][0].layer_diff][0].uv_offset
        self.mat.name = 'RenamedHull'
        blend = str(Path(self.folder.name) / 'parameter-boundaries.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)
        self.arm = next(obj for obj in bpy.data.objects if obj.type == 'ARMATURE')
        for _ in range(2):
            doc = self.write()
            current = doc[doc[doc.model.materials_standard][0].layer_diff][0].uv_offset
            self.assertEqual(current.header.id, reference.header.id)
            clips = {clip.name: clip for clip in core_anim.read_clips(doc)}
            self.assertEqual(clips['Stand'].tracks[current.header.id].values[-1], (1., 2.))
            self.assertEqual(clips['Walk'].tracks[current.header.id].values[-1], (3., 4.))

    def test_renaming_inactive_action_retains_its_clip(self):
        prop = params.bind_node(self.arm, self.node, 'emit_rate')
        stand = self.action('Stand'); stand.use_fake_user = True
        self.key(prop, 0, 1.); self.key(prop, 30, 2.)
        self.write()
        walk = self.action('Walk'); walk.use_fake_user = True
        self.key(prop, 0, 3.); self.key(prop, 30, 4.)
        self.write()
        stand.name = 'StandRenamed'
        doc = self.write()
        clips = {clip.name: clip for clip in core_anim.read_clips(doc)}
        self.assertEqual(set(clips), {'StandRenamed', 'Walk'})

    def test_new_node_on_imported_model_accepts_parameter_binding(self):
        setup()
        self.arm = import_model(DATA / 'Marine.m3')
        lamp = nodes.add(bpy.context, self.arm, 'light', self.arm.data.bones[0].name)
        prop = params.bind_node(self.arm, lamp, 'intensity')
        self.key(prop, 0, 1.); self.key(prop, 30, 8.)
        doc = self.write()
        light = doc[doc.model.lights][-1]
        clip_name = self.arm.animation_data.action.get(animations.CLIP_PROP)
        clips = {clip.name: clip for clip in core_anim.read_clips(doc)}
        self.assertIn(light.intensity.header.id, clips[clip_name].tracks)

    def test_copied_material_can_have_independent_animation(self):
        original = params.bind_material(self.arm, self.mat, 'diff', 'color_multiply')
        duplicate = self.mat.copy()
        duplicate.name = 'IndependentHull'
        mesh = scene_model.candidate_meshes(self.arm)[0]
        mesh.data.materials.append(duplicate)
        mesh.data.polygons[0].material_index = 1
        copied = params.bind_material(self.arm, duplicate, 'diff', 'color_multiply')
        self.assertNotEqual(original, copied, 'Copying a material must not alias its parameter binding')
        self.action('Stand')
        self.key(original, 0, 1.); self.key(original, 30, 2.)
        self.key(copied, 0, 3.); self.key(copied, 30, 4.)
        doc = self.write()
        layers = [doc[m.layer_diff][0] for m in doc[doc.model.materials_standard]]
        identifiers = [layer.color_multiply.header.id for layer in layers]
        self.assertEqual(len(set(identifiers)), 2)
        clip = core_anim.read_clips(doc)[0]
        self.assertEqual([clip.tracks[i].values[-1] for i in identifiers], [2., 4.])

    def test_copied_node_can_have_independent_animation(self):
        original = params.bind_node(self.arm, self.node, 'emit_rate')
        duplicate = self.node.copy()
        bpy.context.collection.objects.link(duplicate)
        duplicate.name = 'IndependentEmitter'
        copied = params.bind_node(self.arm, duplicate, 'emit_rate')
        self.assertNotEqual(original, copied, 'Copying an emitter must not alias its parameter binding')

    def test_default_track_switch_applies_without_custom_layout(self):
        prop = params.bind_node(self.arm, self.node, 'emit_rate')
        self.action('Glow'); self.key(prop, 0, 1.); self.key(prop, 30, 10.)
        track_sets.set_export_default(self.arm, 'Glow', False)
        doc = self.write()
        self.assertEqual(core_anim.track_sets_for(doc, 'Glow'), [])

    def test_switching_active_action_does_not_change_exported_interpolation(self):
        prop = params.bind_node(self.arm, self.node, 'emit_rate')
        step = self.action('Step')
        self.key(prop, 0, 0.); self.key(prop, 30, 10.)
        for curve in scene_model._curves_of(step, self.arm.animation_data.action_slot):
            for point in curve.keyframe_points: point.interpolation = 'CONSTANT'
        self.write()
        ramp = self.action('Ramp')
        self.key(prop, 0, 0.); self.key(prop, 30, 10.)
        first = self.write()
        self.arm.animation_data.action = step
        second = self.write()
        first_ref = first[first.model.particle_systems][0].emit_rate
        second_ref = second[second.model.particle_systems][0].emit_rate
        self.assertEqual(first_ref.header.id, second_ref.header.id)
        self.assertEqual(first_ref.header.interpolation, second_ref.header.interpolation,
                         'Active Action selection must not change shared channel interpolation')
        for doc in (first, second):
            ref = doc[doc.model.particle_systems][0].emit_rate
            clips = {clip.name: clip for clip in core_anim.read_clips(doc)}
            for name, expected in (('Step', 0.), ('Ramp', 5.)):
                track = clips[name].tracks[ref.header.id]
                left = max(i for i, time in enumerate(track.frames) if time <= 500)
                value = track.values[left]
                if ref.header.interpolation and left + 1 < len(track.frames):
                    fraction = (500-track.frames[left])/(track.frames[left+1]-track.frames[left])
                    value += fraction * (track.values[left+1]-value)
                self.assertAlmostEqual(value, expected, places=5, msg=name)


if __name__ == '__main__':
    unittest.main()
