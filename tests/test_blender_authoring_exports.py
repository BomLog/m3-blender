# -*- coding: utf-8 -*-
"""Current-scene exports remain complete across repeated authoring edits."""
import tempfile
import math
import unittest
from pathlib import Path
from unittest.mock import patch

import bpy

from blender_support import setup, import_model
from sc2_m3.blender import (animations, event_edit, exporter, m3a_export,
                            nodes, scene_model, split_export)
from sc2_m3.core import animations as core_animations
from sc2_m3.core.document import M3Document


class TestAuthoringExports(unittest.TestCase):
    def setUp(self):
        setup()
        animations.set_frame_rate(30)
        bpy.context.scene.render.fps = 30
        bpy.context.scene.render.fps_base = 1
        self.folder = tempfile.TemporaryDirectory(prefix='sc2m3_authoring_')
        self.addCleanup(self.folder.cleanup)
        self.path = str(Path(self.folder.name) / 'model.m3')

    def fresh(self, animated=False):
        bpy.ops.mesh.primitive_cube_add()
        mesh = bpy.context.object
        arm = scene_model.ensure_armature(bpy.context, [mesh], name='Model')
        if animated:
            self.action(arm, 'Stand')
        bpy.ops.object.select_all(action='DESELECT')
        arm.select_set(True)
        bpy.context.view_layer.objects.active = arm
        self.assertEqual(bpy.ops.sc2_m3.convert_to_m3(filepath=self.path), {'FINISHED'})
        return arm

    def action(self, arm, name, end=1):
        arm.animation_data_create()
        action = bpy.data.actions.new(name)
        arm.animation_data.action = action
        bone = arm.pose.bones[0]
        for frame, value in ((1, 0), (30, end)):
            bone.location = (value, 0, 0)
            bone.keyframe_insert('location', frame=frame)
        bpy.context.scene.frame_set(1)
        return action

    def write(self, arm):
        exporter.export_m3(bpy.context, arm, self.path)
        return M3Document.load(self.path)

    def records(self, doc, kind):
        return doc[getattr(doc.model, nodes.SECTION_FIELD[kind])]

    def add_node(self,arm,kind):
        if kind=='joint':
            bpy.context.view_layer.objects.active=arm
            bpy.ops.object.mode_set(mode='EDIT')
            bone=arm.data.edit_bones.new('Second');bone.head=(0,0,1);bone.tail=(0,0,2)
            bpy.ops.object.mode_set(mode='OBJECT')
            for name in (arm.data.bones[0].name,'Second'):nodes.add(bpy.context,arm,'physics',name)
        return nodes.add(bpy.context,arm,kind,arm.data.bones[0].name,
                         values={'bone1':0,'bone2':1} if kind=='joint' else None)

    def test_all_nine_node_kinds_survive_two_exports(self):
        for kind in ('light', 'camera', 'force', 'projection', 'particle',
                     'ribbon', 'physics', 'joint', 'spline_ribbon'):
            with self.subTest(kind=kind):
                setup()
                arm = self.fresh()
                node = self.add_node(arm,kind)
                for iteration in range(2):
                    doc = self.write(arm)
                    records = self.records(doc, kind)
                    self.assertEqual(len(records), 1, (kind, iteration))
                    if kind == 'spline_ribbon':
                        self.assertEqual(len(doc[records[0].spline]), 1)
                self.assertIsNotNone(bpy.data.objects.get(node.name))

    def test_camera_parameter_change_and_deletion_are_exported(self):
        arm = self.fresh()
        node = nodes.add_camera(bpy.context, arm, arm.data.bones[0].name, fov=45)
        first = self.write(arm)
        self.assertAlmostEqual(self.records(first, 'camera')[0].field_of_view.default, math.radians(45))
        node[nodes.VALUE_PROP]['fov'] = 70
        for _ in range(2):
            doc = self.write(arm)
            self.assertEqual(len(self.records(doc, 'camera')), 1)
            self.assertAlmostEqual(self.records(doc, 'camera')[0].field_of_view.default, math.radians(70))
        bpy.data.objects.remove(node, do_unlink=True)
        self.assertEqual(len(self.records(self.write(arm), 'camera')), 0)

    def test_each_node_kind_updates_parameters_and_can_be_deleted(self):
        cases = (
            ('light', 'intensity', 'intensity', 6.5),
            ('camera', 'fov', 'field_of_view', 70),
            ('force', 'strength', 'strength', 9),
            ('projection', 'fov', 'field_of_view', 65),
            ('particle', 'emit_rate', 'emit_rate', 12),
            ('ribbon', 'lifespan', 'lifespan', 4),
            ('physics', 'mass', 'mass', 23),
            ('joint', 'limit_min', 'limit_min', -.5),
            ('spline_ribbon', 'velocity', 'velocity', 8),
        )
        for kind, property_name, field, value in cases:
            with self.subTest(kind=kind):
                setup()
                arm = self.fresh()
                node = self.add_node(arm,kind)
                self.write(arm)
                node[nodes.VALUE_PROP][property_name] = value
                for _ in range(2):
                    doc = self.write(arm)
                    self.assertEqual(len(self.records(doc, kind)), 1)
                    record = self.records(doc, kind)[0]
                    if kind == 'spline_ribbon':
                        record = doc[record.spline][0]
                    actual = getattr(record, field)
                    self.assertAlmostEqual(getattr(actual, 'default', actual), math.radians(value) if property_name=='fov' else value)
                bpy.data.objects.remove(node, do_unlink=True)
                self.assertEqual(len(self.records(self.write(arm), kind)), 0)

    def test_reimport_does_not_duplicate_archived_camera(self):
        arm = self.fresh()
        nodes.add_camera(bpy.context, arm, arm.data.bones[0].name, fov=45, name='First')
        self.write(arm)
        setup()
        arm = import_model(self.path)
        nodes.add_camera(bpy.context, arm, arm.data.bones[0].name, fov=70, name='Second')
        for _ in range(2):
            doc = self.write(arm)
            cameras = self.records(doc, 'camera')
            self.assertEqual(len(cameras), 2)
            for actual,degrees in zip(sorted(camera.field_of_view.default for camera in cameras),(45,70)):
                self.assertAlmostEqual(actual,math.radians(degrees))

    def event_values(self, doc):
        found = []
        for collection in doc[doc.model.sequence_transformation_collections]:
            for block in doc[collection.sdev]:
                for time, entry in zip(doc[block.frames], doc[block.keys]):
                    found.append((core_animations.text_of(doc[entry.name]),
                                  core_animations.text_of(doc[entry.payload]), int(time)))
        return found

    def test_event_repeated_export_edit_and_delete(self):
        arm = self.fresh(animated=True)
        event = event_edit.add(bpy.context, arm, 'Stand', 'Sound', payload='First', time_ms=100)
        for _ in range(2):
            self.assertEqual(self.event_values(self.write(arm)), [('Sound', 'First', 100)])
        event[event_edit.PAYLOAD_PROP] = 'Second'
        event[event_edit.TIME_PROP] = 200
        for _ in range(2):
            self.assertEqual(self.event_values(self.write(arm)), [('Sound', 'Second', 200)])
        bpy.data.objects.remove(event, do_unlink=True)
        self.assertEqual(self.event_values(self.write(arm)), [])

    def test_failed_write_does_not_consume_nodes_or_events(self):
        arm = self.fresh(animated=True)
        nodes.add_camera(bpy.context, arm, arm.data.bones[0].name)
        event_edit.add(bpy.context, arm, 'Stand', 'Sound', payload='Retry', time_ms=100)
        old_bytes = Path(self.path).read_bytes()
        with patch.object(exporter.os, 'replace', side_effect=OSError('write failed')):
            with self.assertRaises(OSError):
                self.write(arm)
        self.assertEqual(Path(self.path).read_bytes(), old_bytes)
        doc = self.write(arm)
        self.assertEqual(len(self.records(doc, 'camera')), 1)
        self.assertEqual(self.event_values(doc), [('Sound', 'Retry', 100)])

    def test_reimport_then_add_event_has_distinct_track_ids(self):
        arm=self.fresh(animated=True)
        event_edit.add(bpy.context,arm,'Stand','First',time_ms=100)
        self.write(arm)
        setup()
        arm=import_model(self.path)
        event_edit.add(bpy.context,arm,'Stand','Second',time_ms=200)
        doc=self.write(arm)
        for collection in doc[doc.model.sequence_transformation_collections]:
            ids=list(doc[collection.anim_ids])
            self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(sorted(name for name,_,_ in self.event_values(doc)),['First','Second'])

    def test_new_event_can_be_renamed_before_first_export(self):
        arm=self.fresh(animated=True)
        event_edit.add(bpy.context,arm,'Stand','First',time_ms=100)
        event_edit.queue_rename(arm,'First','Renamed')
        for _ in range(2):
            self.assertEqual(self.event_values(self.write(arm)),[('Renamed','',100)])

    def test_m3a_uses_current_animation_and_events(self):
        arm = self.fresh(animated=True)
        bone = arm.pose.bones[0]
        bone.location = (4, 0, 0)
        bone.keyframe_insert('location', frame=30)
        event_edit.add(bpy.context, arm, 'Stand', 'Sound', payload='Current', time_ms=100)
        path = str(Path(self.folder.name) / 'animation.m3a')
        m3a_export.export_m3a(bpy.context, arm, path)
        doc = M3Document.load(path)
        clips = core_animations.read_clips(doc)
        self.assertEqual([clip.name for clip in clips], ['Stand'])
        tracks = [track for track in clips[0].tracks.values() if track.kind == 'sd3v']
        self.assertEqual(len(tracks), 1)
        self.assertAlmostEqual(max(abs(value) for value in tracks[0].values[-1]), 4, places=3)
        self.assertEqual(self.event_values(doc), [('Sound', 'Current', 100)])
        self.assertEqual(len(doc[doc.model.vertices]), 0)

    def test_split_exports_include_current_new_nodes(self):
        arm = self.fresh()
        nodes.add_light(bpy.context, arm, arm.data.bones[0].name, intensity=3.5)
        nodes.add(bpy.context, arm, 'particle', arm.data.bones[0].name,
                  values={'emit_rate': 12})
        for kind, field, other in (('lights', 'lights', 'particle_systems'),
                                   ('particles', 'particle_systems', 'lights')):
            with self.subTest(kind=kind):
                path = str(Path(self.folder.name) / f'{kind}.m3')
                split_export.export_split(bpy.context, arm, kind, path)
                doc = M3Document.load(path)
                self.assertEqual(len(doc[getattr(doc.model, field)]), 1)
                self.assertEqual(len(doc[getattr(doc.model, other)]), 0)
                self.assertEqual(len(doc[doc.model.vertices]), 0)
                entry = doc[getattr(doc.model, field)][0]
                if kind == 'lights':
                    self.assertAlmostEqual(entry.intensity.default, 3.5)
                else:
                    self.assertAlmostEqual(entry.emit_rate.default, 12)

    def test_new_action_after_conversion_is_exported(self):
        arm = self.fresh()
        self.action(arm, 'Walk', end=3)
        for _ in range(2):
            clips = core_animations.read_clips(self.write(arm))
            self.assertEqual([clip.name for clip in clips], ['Walk'])
            self.assertTrue(clips[0].tracks)
            self.assertAlmostEqual(max(abs(value) for value in
                                       next(iter(clips[0].tracks.values())).values[-1]), 3, places=3)

    def test_new_bone_is_written_or_explicitly_rejected(self):
        arm = self.fresh()
        previous = Path(self.path).read_bytes()
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode='EDIT')
        bone = arm.data.edit_bones.new('NewBone')
        bone.head = (0, 0, 1)
        bone.tail = (0, 0, 2)
        bone.parent = arm.data.edit_bones[0]
        bpy.ops.object.mode_set(mode='OBJECT')
        try:
            doc = self.write(arm)
        except (ValueError, exporter.ExportError) as error:
            self.assertRegex(str(error).lower(), 'bone|骨骼|骨架|结构')
            self.assertEqual(Path(self.path).read_bytes(), previous)
            return
        names = [core_animations.text_of(doc[bone.name]) for bone in doc[doc.model.bones]]
        self.assertIn('NewBone', names)
        self.assertEqual(len(names), 2)


if __name__ == '__main__':
    unittest.main()
