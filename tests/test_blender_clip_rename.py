"""Clip names are independent of Action labels and preserve linked animation."""
import json
import unittest
from pathlib import Path

import bpy
import test_blender_trackset_authoring as base
from blender_support import DATA, import_model, setup
from sc2_m3.blender import animations, clip_edit, event_edit, track_sets
from sc2_m3.core import animations as core_anim


class TestClipRename(unittest.TestCase):
    setUp = base.TestTracksetAuthoring.setUp
    fresh = base.TestTracksetAuthoring.fresh
    write = base.TestTracksetAuthoring.write
    collections = base.TestTracksetAuthoring.collections
    payloads = base.TestTracksetAuthoring.payloads

    def test_native_rename_preserves_every_track_and_metadata(self):
        arm = import_model(DATA / 'Marine.m3')
        before = self.write(arm)
        expected = {c.name: self.payloads(before, c.name) for c in core_anim.read_clips(before)}
        membership = track_sets.membership(arm, 'Cover', 'Cover_Shield')
        order = animations.clip_names(arm)
        clip_edit.rename(arm, 'Cover', 'Cover Alternate')
        self.assertEqual(animations.clip_names(arm), ['Cover Alternate' if n == 'Cover' else n for n in order])
        self.assertEqual(track_sets.membership(arm, 'Cover Alternate', 'Cover_Shield'), membership)
        for _ in range(2):
            after = self.write(arm)
            for name, payload in expected.items():
                self.assertEqual(self.payloads(after, 'Cover Alternate' if name == 'Cover' else name), payload)
            self.assertNotIn('Cover', [c.name for c in core_anim.read_clips(after)])
        setup()
        arm = import_model(self.path)
        self.assertIn('Cover Alternate', animations.clip_names(arm))
        self.assertEqual(self.payloads(self.write(arm), 'Cover Alternate'), expected['Cover'])

    def test_requested_name_survives_datablock_collision_and_reopen(self):
        arm = self.fresh()
        before = self.payloads(self.write(arm), 'Stand')
        unrelated = bpy.data.actions.new('Stand Alternate')
        unrelated.use_fake_user = True
        self.assertEqual(bpy.ops.sc2_m3.clip_rename(clip='Stand', name='Stand Alternate'), {'FINISHED'})
        self.assertEqual(unrelated.name, 'Stand Alternate')
        blend = str(Path(self.folder.name) / 'renamed.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)
        arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
        for _ in range(2):
            doc = self.write(arm)
            self.assertEqual({c.name for c in core_anim.read_clips(doc)}, {'Stand Alternate', 'Walk'})
            self.assertEqual(self.payloads(doc, 'Stand Alternate'), before)
            self.assertTrue(animations.assign_clip(arm, 'Stand Alternate'))

    def test_pending_events_and_trackset_settings_follow_clip(self):
        arm = self.fresh()
        track_sets.configure(arm, 'Stand', 'UpperBody', bones=('Upper',))
        track_sets.set_export_default(arm, 'Stand', True)
        event = event_edit.add(bpy.context, arm, 'Stand', 'Evt_Test', payload='kept', time_ms=100)
        before = self.payloads(self.write(arm), 'Stand')
        clip_edit.rename(arm, 'Stand', 'Stand Work')
        self.assertEqual(event[event_edit.CLIP_PROP], 'Stand Work')
        self.assertEqual(set(track_sets.configured(arm)), {'Stand Work'})
        self.assertEqual(json.loads(arm[track_sets.DEFAULT_PROP]), {'Stand Work': True})
        doc = self.write(arm)
        self.assertIn('UpperBody', self.collections(doc, 'Stand Work'))
        self.assertEqual(self.payloads(doc, 'Stand Work'), before)

    def test_native_swaps_and_restore_use_source_identity(self):
        arm = import_model(DATA / 'Marine.m3')
        before = self.write(arm)
        expected = {c: self.payloads(before, c) for c in ('Stand', 'Walk')}
        for old, new in (('Stand', 'Temporary'), ('Walk', 'Stand'), ('Temporary', 'Walk')):
            clip_edit.rename(arm, old, new)
        after = self.write(arm)
        self.assertEqual(self.payloads(after, 'Stand'), expected['Walk'])
        self.assertEqual(self.payloads(after, 'Walk'), expected['Stand'])
        for old, new in (('Stand', 'Temporary'), ('Walk', 'Stand'), ('Temporary', 'Walk')):
            clip_edit.rename(arm, old, new)
        self.assertFalse(json.loads(arm.get(clip_edit.RENAMES_PROP, '{}')))
        after = self.write(arm)
        for name, payload in expected.items():
            self.assertEqual(self.payloads(after, name), payload)

    def test_invalid_or_shared_action_rename_is_atomic(self):
        arm = self.fresh()
        snapshot = lambda: (arm[animations.ACTIONS_PROP].to_dict(), animations.clip_names(arm),
                            [(a.name, a.get(animations.CLIP_PROP)) for a, _ in animations.model_actions(arm)])
        before = snapshot()
        for old, new in (('Stand', ''), ('Stand', 'Walk'), ('Stand', 'Bad\nName'),
                         ('Stand', 'Bad\x00Name'), ('Stand', '站立'), ('Missing', 'New')):
            with self.assertRaises(ValueError):
                clip_edit.rename(arm, old, new)
            self.assertEqual(snapshot(), before)
        other = bpy.data.objects.new('OtherRig', arm.data.copy())
        bpy.context.collection.objects.link(other)
        other.animation_data_create().action = animations.action_for_clip(arm, 'Stand')
        with self.assertRaisesRegex(ValueError, '共用'):
            clip_edit.rename(arm, 'Stand', 'Stand New')
        self.assertEqual(snapshot(), before)

    def test_native_archive_preview_and_metadata_follow_renamed_clip(self):
        from sc2_m3.blender import particle_preview, anim_props, m3a_export
        from sc2_m3.core.document import M3Document
        arm = import_model(DATA / 'Marine.m3')
        action = animations.action_for_clip(arm, 'Cover')
        action[animations.SPEED_PROP] = 3.5
        action[animations.FREQUENCY_PROP] = 7
        action[animations.FLAGS_PROP] = 2
        action[animations.BLEND_PROP] = 240
        action[anim_props.SETS_PROP] = '1,3,7'
        clip_edit.rename(arm, 'Cover', 'Cover Work')
        animations.assign_clip(arm, 'Cover Work')
        preview = particle_preview.built_document(arm)
        self.assertEqual(particle_preview.current_clip(preview, arm).name, 'Cover Work')
        m3a = str(Path(self.folder.name) / 'renamed.m3a')
        m3a_export.export_m3a(bpy.context, arm, m3a)
        for doc in (self.write(arm), M3Document.load(m3a)):
            clip = next(c for c in core_anim.read_clips(doc) if c.name == 'Cover Work')
            self.assertEqual((clip.movement_speed, clip.frequency, clip.flags, clip.ms_blend), (3.5, 7, 2, 240))
            self.assertEqual(anim_props.read_anim_sets(doc)['Cover Work'], [1, 3, 7])

    def test_native_unloaded_clip_still_reserves_its_name(self):
        arm = import_model(DATA / 'Marine.m3')
        bpy.data.actions.remove(animations.action_for_clip(arm, 'Walk'), do_unlink=True)
        index = arm[animations.ACTIONS_PROP].to_dict()
        del index['Walk']
        arm[animations.ACTIONS_PROP] = index
        arm[animations.CLIPS_PROP] = '\n'.join(index)
        with self.assertRaisesRegex(ValueError, '已存在'):
            clip_edit.rename(arm, 'Stand', 'Walk')
        self.assertEqual(animations.action_for_clip(arm, 'Stand')[animations.CLIP_PROP], 'Stand')
        clip_edit.rename(arm, 'Stand', 'Stand Work')
        names = [c.name for c in core_anim.read_clips(self.write(arm))]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn('Walk', names)


class TestClipRenameEffects(unittest.TestCase):
    import test_blender_parameter_animation as fixture
    setUp = fixture.TestParameterAnimation.setUp
    action = fixture.TestParameterAnimation.action
    key = fixture.TestParameterAnimation.key
    write = fixture.TestParameterAnimation.write

    def test_effect_actions_preview_m3a_split_and_save(self):
        from sc2_m3.blender import effect_transforms as transforms, parameter_animation as params
        from sc2_m3.blender import particle_preview, m3a_export, split_export
        from sc2_m3.core.document import M3Document
        prop = params.bind_node(self.arm, self.node, 'emit_rate')
        for name, distance in (('Stand', 2.), ('Walk', 5.)):
            self.action(name)
            self.key(prop, 0, 2.)
            self.key(prop, 30, distance * 10.)
            self.write()
            transforms.bind_action(self.node, self.arm, name)
            for frame, value in ((0, 0.), (30, distance)):
                self.node.location.x = value
                self.node.keyframe_insert('location', frame=frame)
        before = self.write()
        identifier = before[before.model.bones][before[before.model.particle_systems][0].bone].location.header.id
        values = {c.name: c.tracks[identifier].values for c in core_anim.read_clips(before)}
        clip_edit.rename(self.arm, 'Stand', 'Stand Work')
        self.assertEqual(set(transforms.actions(self.node)), {'Stand Work', 'Walk'})
        self.assertIsNotNone(animations.action_for_clip(self.node, 'Stand Work'))
        blend = str(Path(self.folder.name) / 'effects.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)
        self.arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
        animations.assign_clip(self.arm, 'Stand Work')
        preview = particle_preview.built_document(self.arm)
        self.assertEqual(particle_preview.current_clip(preview, self.arm).name, 'Stand Work')
        for name in ('model.m3', 'model.m3a', 'split.m3'):
            path = str(Path(self.folder.name) / name)
            if name.endswith('m3a'):
                m3a_export.export_m3a(bpy.context, self.arm, path)
            elif name.startswith('split'):
                split_export.export_split(bpy.context, self.arm, 'particles', path)
            else:
                self.write()
            doc = M3Document.load(path)
            clips = {c.name: c for c in core_anim.read_clips(doc)}
            self.assertEqual(clips['Stand Work'].tracks[identifier].values, values['Stand'])
            self.assertEqual(clips['Walk'].tracks[identifier].values, values['Walk'])

    def test_binding_native_parameter_after_rename_restores_source_keys(self):
        from sc2_m3.blender import parameter_animation as params, scene_model
        prop = params.bind_material(self.arm, self.mat, 'diff', 'uv_offset')
        self.action('Stand')
        self.key(prop, 0, (0., 0.))
        self.key(prop, 30, (2., 3.))
        self.write()
        setup()
        self.arm = import_model(self.path)
        clip_edit.rename(self.arm, 'Stand', 'Stand Work')
        self.mat = next(slot.material for obj in self.arm.children if 'sc2_m3_region' in obj
                        for slot in obj.material_slots if slot.material)
        prop = params.bind_material(self.arm, self.mat, 'diff', 'uv_offset')
        curves = [c for c in scene_model._curves_of(self.arm.animation_data.action)
                  if c.data_path == f'["{prop}"]']
        self.assertEqual(tuple(c.evaluate(30) for c in curves), (2., 3.))
        self.key(prop, 30, (4., 5.))
        doc = self.write()
        layer = doc[doc[doc.model.materials_standard][0].layer_diff][0]
        clip = core_anim.read_clips(doc)[0]
        self.assertEqual(clip.name, 'Stand Work')
        self.assertEqual(clip.tracks[layer.uv_offset.header.id].values[-1], (4., 5.))


if __name__ == '__main__':
    unittest.main()
