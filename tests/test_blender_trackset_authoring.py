"""Track-set authoring partitions real channels without changing their samples."""
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import bpy

from blender_support import DATA, import_model, setup
from sc2_m3.blender import animations, exporter, track_sets
from sc2_m3.core import animations as core_animations
from sc2_m3.core.document import M3Document


class TestTracksetAuthoring(unittest.TestCase):
    def setUp(self):
        setup()
        animations.set_frame_rate(30)
        bpy.context.scene.render.fps = 30
        bpy.context.scene.render.fps_base = 1
        self.folder = tempfile.TemporaryDirectory(prefix='sc2m3_tracksets_')
        self.addCleanup(self.folder.cleanup)
        self.path = str(Path(self.folder.name) / 'model.m3')

    def fresh(self):
        bpy.ops.mesh.primitive_cube_add()
        mesh = bpy.context.object
        bpy.ops.object.armature_add()
        arm = bpy.context.object
        bpy.ops.object.mode_set(mode='EDIT')
        lower = arm.data.edit_bones[0]
        lower.name = 'Lower'
        upper = arm.data.edit_bones.new('Upper')
        upper.head, upper.tail = (0, 0, 1), (0, 0, 2)
        upper.parent = lower
        bpy.ops.object.mode_set(mode='OBJECT')
        mesh.parent = arm
        mesh.vertex_groups.new(name='Lower').add(list(range(8)), 1, 'REPLACE')
        mesh.modifiers.new('Armature', 'ARMATURE').object = arm
        arm.animation_data_create()
        for name, distance in (('Stand', 1), ('Walk', 3)):
            action = bpy.data.actions.new(name)
            arm.animation_data.action = action
            for bone in arm.pose.bones:
                bone.rotation_mode = 'QUATERNION'
                for frame, value in ((1, 0), (30, distance)):
                    bone.location = (value, value * .2, 0)
                    bone.keyframe_insert('location', frame=frame)
                    bone.scale = (1 + value * .1, 1, 1)
                    bone.keyframe_insert('scale', frame=frame)
            track = arm.animation_data.nla_tracks.new()
            track.mute = True
            track.strips.new(name, 1, action)
        bpy.context.scene.frame_set(1)
        bpy.ops.object.select_all(action='DESELECT')
        arm.select_set(True)
        bpy.context.view_layer.objects.active = arm
        self.assertEqual(bpy.ops.sc2_m3.convert_to_m3(filepath=self.path), {'FINISHED'})
        return arm

    def write(self, arm):
        exporter.export_m3(bpy.context, arm, self.path)
        return M3Document.load(self.path)

    def collections(self, doc, clip):
        entries = core_animations.track_sets_for(doc, clip)
        return {entry['name']: doc[doc.model.sequence_transformation_collections][entry['index']]
                for entry in entries}

    def payloads(self, doc, clip):
        """Keep duplicate IDs visible; read_clips alone overwrites duplicate IDs."""
        result = Counter()
        for collection in self.collections(doc, clip).values():
            for anim_id, reference in zip(doc[collection.anim_ids], doc[collection.anim_refs]):
                field = core_animations.TRACK_SECTIONS[reference >> 16]
                block = doc[getattr(collection, field)][reference & 0xffff]
                frames = tuple(doc[block.frames])
                values = core_animations._decode_keys(doc, block)
                if field == 'sdev':
                    values = [(core_animations.text_of(doc[value.name]), value.bone,
                               core_animations.text_of(doc[value.payload]), value.flags)
                              for value in values]
                else:
                    values = [bytes(value.desc.instances_to_bytearray([value]))
                              if hasattr(value, 'desc') else value for value in values]
                result[(int(anim_id), field, frames, tuple(values), block.flags)] += 1
        return result

    def bone_ids(self, doc, name):
        bones = doc[doc.model.bones]
        return {anim_id for anim_id, (index, _field, _interpolation)
                in core_animations.bone_animation_ids(doc).items()
                if core_animations.text_of(doc[bones[index].name]) == name}

    def assert_sts(self, doc, clip):
        sts = doc[doc.model.sts]
        for collection in self.collections(doc, clip).values():
            self.assertLess(collection.sts_index, len(sts))
            self.assertEqual(collection.sts_index_fb, collection.sts_index)
            self.assertEqual(set(doc[sts[collection.sts_index].anim_ids]),
                             set(doc[collection.anim_ids]))

    def assert_membership(self, doc, clip, name, wanted):
        collections = self.collections(doc, clip)
        self.assertIn(name, collections)
        self.assertEqual(set(doc[collections[name].anim_ids]), wanted)
        for other_name, collection in collections.items():
            if other_name != name:
                self.assertTrue(wanted.isdisjoint(doc[collection.anim_ids]))
        self.assert_sts(doc, clip)
        return collections[name]

    def test_bone_membership_only_splits_requested_clip_and_roundtrips(self):
        arm = self.fresh()
        baseline = self.write(arm)
        before = {clip: self.payloads(baseline, clip) for clip in ('Stand', 'Walk')}
        wanted = self.bone_ids(baseline, 'Upper') & {item[0] for item in before['Stand']}
        self.assertGreaterEqual(len(wanted), 2)
        track_sets.configure(arm, 'Stand', 'UpperBody', bones=('Upper',),
                             concurrent=True, priority=7)
        for _ in range(2):
            doc = self.write(arm)
            part = self.assert_membership(doc, 'Stand', 'UpperBody', wanted)
            self.assertEqual((part.concurrent, part.priority), (1, 7))
            self.assertNotIn('UpperBody', self.collections(doc, 'Walk'))
            for clip in before:
                self.assertEqual(self.payloads(doc, clip), before[clip])
        setup()
        arm = import_model(self.path)
        imported_sets = track_sets.sets_for_clip(arm, 'Stand')
        self.assertIn('UpperBody', [entry['name'] for entry in imported_sets])
        doc = self.write(arm)
        part = self.assert_membership(doc, 'Stand', 'UpperBody', wanted)
        self.assertEqual((part.concurrent, part.priority), (1, 7))
        self.assertNotIn('UpperBody', self.collections(doc, 'Walk'))
        for clip in before:
            self.assertEqual(self.payloads(doc, clip), before[clip], clip)

    def test_reconfigure_membership_and_remove_restore_default_collection(self):
        arm = self.fresh()
        baseline = self.write(arm)
        before = self.payloads(baseline, 'Stand')
        upper = self.bone_ids(baseline, 'Upper') & {item[0] for item in before}
        lower = self.bone_ids(baseline, 'Lower') & {item[0] for item in before}
        track_sets.configure(arm, 'Stand', 'Split', bones=('Upper',))
        self.assert_membership(self.write(arm), 'Stand', 'Split', upper)
        track_sets.configure(arm, 'Stand', 'Split', bones=('Lower',), concurrent=False, priority=13)
        for _ in range(2):
            doc = self.write(arm)
            part = self.assert_membership(doc, 'Stand', 'Split', lower)
            self.assertEqual((part.concurrent, part.priority), (0, 13))
            self.assertEqual(self.payloads(doc, 'Stand'), before)
        track_sets.remove(arm, 'Stand', 'Split')
        for _ in range(2):
            doc = self.write(arm)
            self.assertNotIn('Split', self.collections(doc, 'Stand'))
            self.assertEqual(self.payloads(doc, 'Stand'), before)
            self.assertEqual(len(self.collections(doc, 'Stand')), 1)
            self.assert_sts(doc, 'Stand')

    def test_explicit_animation_ids_move_only_the_selected_channel(self):
        arm = self.fresh()
        baseline = self.write(arm)
        before = self.payloads(baseline, 'Walk')
        selected = min(self.bone_ids(baseline, 'Upper') & {item[0] for item in before})
        track_sets.configure(arm, 'Walk', 'OneChannel', anim_ids=(selected,))
        for _ in range(2):
            doc = self.write(arm)
            self.assert_membership(doc, 'Walk', 'OneChannel', {selected})
            self.assertEqual(self.payloads(doc, 'Walk'), before)

    def test_native_cover_group_edit_preserves_all_other_tracks(self):
        arm = import_model(DATA / 'Marine.m3')
        baseline = self.write(arm)
        names = [clip.name for clip in core_animations.read_clips(baseline)]
        before = {name: self.payloads(baseline, name) for name in names}
        existing = self.collections(baseline, 'Cover')['Cover_Shield']
        old_ids = set(baseline[existing.anim_ids])
        other_ids = {item[0] for item in before['Cover']} - old_ids
        self.assertTrue(other_ids)
        wanted = old_ids | {min(other_ids)}
        track_sets.configure(arm, 'Cover', 'Cover_Shield', anim_ids=tuple(sorted(wanted)), priority=15)
        for _ in range(2):
            doc = self.write(arm)
            self.assert_membership(doc, 'Cover', 'Cover_Shield', wanted)
            for name in names:
                self.assertEqual(self.payloads(doc, name), before[name], name)
        setup()
        arm = import_model(self.path)
        # Edit the native group again after reimport, returning its extra member.
        track_sets.configure(arm, 'Cover', 'Cover_Shield', anim_ids=tuple(sorted(old_ids)))
        doc = self.write(arm)
        self.assert_membership(doc, 'Cover', 'Cover_Shield', old_ids)
        for name in names:
            self.assertEqual(self.payloads(doc, name), before[name], name)


if __name__ == '__main__':
    unittest.main()
