"""Spline endpoint editing preserves order, bindings and native payloads."""
import tempfile
import unittest
from pathlib import Path

import bpy
from blender_support import setup, import_model, DATA
from sc2_m3.blender import nodes, scene_model, exporter
from sc2_m3.core.document import M3Document


class TestSplineAuthoring(unittest.TestCase):
    def setUp(self):
        setup()
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = str(Path(self.folder.name) / 'spline.m3')
        bpy.ops.mesh.primitive_cube_add()
        mesh = bpy.context.object
        self.arm = scene_model.ensure_armature(bpy.context, [mesh])
        scene_model.prepare_archive(self.arm, self.path, [mesh])
        self.obj = nodes.add(bpy.context, self.arm, 'spline_ribbon', 'Main', values={'velocity': 6.})

    def write(self):
        exporter.export_m3(bpy.context, self.arm, self.path)
        doc = M3Document.load(self.path)
        return doc, doc[doc[doc.model.ribbons][0].spline]

    def test_multiple_points_modify_reorder_delete_and_repeat(self):
        from sc2_m3.blender import spline_authoring as spline
        self.assertEqual(len(spline.controls(self.obj)), 1)
        spline.add(self.obj, offset=(1., 2., 3.), velocity=8.)
        spline.add(self.obj, offset=(4., 5., 6.), velocity=9.)
        spline.move(self.obj, 2, -1)
        spline.update(self.obj, 0, yaw=.5, pitch=-.2)
        for _ in range(2):
            doc, points = self.write()
            self.assertEqual([p.velocity.default for p in points], [6., 9., 8.])
            self.assertEqual(tuple(getattr(points[1].emission_offset, a) for a in 'xyz'), (4., 5., 6.))
            self.assertAlmostEqual(points[0].pitch.default, -.2)
        spline.remove(self.obj, 1)
        self.assertEqual([p.velocity.default for p in self.write()[1]], [6., 8.])

    def test_explicit_bone_and_follow_node_remain_distinct_with_helper(self):
        from sc2_m3.blender import spline_authoring as spline, effect_transforms
        effect_transforms.enable(self.obj)
        self.obj.location.x = 4.
        spline.add(self.obj, bone='Main', offset=(1., 0., 0.))
        doc, points = self.write()
        self.assertEqual(doc[doc.model.ribbons][0].bone, 1)
        self.assertEqual([point.bone for point in points], [1, 0])

    def test_reimport_edit_preserves_unknown_fields_and_animation_header(self):
        from sc2_m3.blender import spline_authoring as spline, archive
        spline.add(self.obj, velocity=9.)
        doc, points = self.write()
        points[0].unknown02 = 123.5
        points[0].velocity.header.id = 987654
        points[0].velocity.header.flags = 6
        points[0].velocity.header.interpolation = 1
        Path(self.path).write_bytes(doc.to_bytes())
        setup()
        self.arm = import_model(self.path)
        self.obj = next(o for o in self.arm.children if 'sc2_m3_ribbon' in o)
        spline.update(self.obj, 0, offset=(7., 8., 9.))
        spline.move(self.obj, 1, -1)
        for _ in range(2):
            doc, points = self.write()
            self.assertEqual(len(points), 2)
            self.assertAlmostEqual(points[1].unknown02, 123.5)
            self.assertEqual(points[1].velocity.header.id, 987654)
            self.assertEqual(points[1].velocity.header.flags, 6)
            self.assertEqual(points[1].emission_offset.x, 7.)

    def test_save_reopen_and_split_export_use_current_control_list(self):
        from sc2_m3.blender import spline_authoring as spline, split_export
        spline.add(self.obj, velocity=12.)
        blend = str(Path(self.folder.name) / 'spline.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)
        self.arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
        out = str(Path(self.folder.name) / 'split.m3')
        split_export.export_split(bpy.context, self.arm, 'particles', out)
        doc = M3Document.load(out)
        self.assertEqual([p.velocity.default for p in doc[doc[doc.model.ribbons][0].spline]], [6., 12.])

    def test_invalid_control_does_not_replace_existing_file(self):
        from sc2_m3.blender import spline_authoring as spline
        self.write()
        previous = Path(self.path).read_bytes()
        with self.assertRaisesRegex(ValueError, '方向'):
            spline.add(self.obj, direction=(0., 0., 0.))
        with self.assertRaisesRegex(ValueError, '骨骼'):
            spline.add(self.obj, bone='Missing')
        with self.assertRaisesRegex(ValueError, '至少'):
            spline.remove(self.obj, 0)
        self.assertEqual(Path(self.path).read_bytes(), previous)
        self.assertEqual(len(spline.controls(self.obj)), 1)

    def test_ui_operator_updates_only_selected_control(self):
        bpy.context.view_layer.objects.active = self.obj
        self.assertEqual(bpy.ops.sc2_m3.spline_control(operation='ADD'), {'FINISHED'})
        self.assertEqual(bpy.ops.sc2_m3.spline_control(operation='EDIT', index=1,
            offset=(2., 3., 4.), direction=(0., 1., 0.), velocity=10., yaw=.3), {'FINISHED'})
        doc, points = self.write()
        self.assertEqual(len(points), 2)
        self.assertEqual(points[0].velocity.default, 6.)
        self.assertEqual(points[1].velocity.default, 10.)
        self.assertEqual(points[1].emission_vector.y, 1.)

    def test_native_spinecrawler_reorder_preserves_exact_records_and_animation(self):
        from sc2_m3.blender import spline_authoring as spline, archive
        from sc2_m3.core import animations
        setup()
        self.arm = import_model(DATA / 'SpineCrawler.m3')
        original = M3Document.load_bytes(archive.load(self.arm))
        ribbons = original[original.model.ribbons]
        candidates = [obj for obj in self.arm.children if 'sc2_m3_ribbon' in obj
                      and ribbons[obj['sc2_m3_ribbon']].spline.entries]
        self.assertTrue(candidates, 'Native sample must contain spline controls')
        obj = candidates[0]
        index = obj['sc2_m3_ribbon']
        source = list(original[ribbons[index].spline])
        items = spline.controls(obj)
        self.assertEqual(len(items), len(source))
        # Adding then removing a new point activates the editor without altering
        # any original SRIB values, even when the native sample has one endpoint.
        spline.add(obj, velocity=17.)
        spline.remove(obj, len(source))
        if len(source) > 1:
            spline.move(obj, len(source)-1, -(len(source)-1))
            source.insert(0, source.pop())
        doc = exporter.build_document(bpy.context, self.arm)
        points = list(doc[doc[doc.model.ribbons][index].spline])
        self.assertEqual([bytes(p.desc.instances_to_bytearray([p])) for p in points],
                         [bytes(p.desc.instances_to_bytearray([p])) for p in source])
        identifiers = {getattr(p, field).header.id for p in source for field in spline.SCALARS}
        def tracks(document):
            return {clip.name: {key: (track.frames, track.values) for key, track in clip.tracks.items()
                                if key in identifiers} for clip in animations.read_clips(document)}
        self.assertEqual(tracks(doc), tracks(original))

    def test_invalid_stored_bone_rejects_export_and_preserves_file(self):
        from sc2_m3.blender import spline_authoring as spline
        import json
        spline.add(self.obj)
        self.write()
        previous = Path(self.path).read_bytes()
        values = spline.controls(self.obj)
        values[1]['bone'] = 'Missing'
        self.obj[spline.CONTROLS] = json.dumps(values)
        with self.assertRaisesRegex(ValueError, '骨骼'):
            self.write()
        self.assertEqual(Path(self.path).read_bytes(), previous)

    def test_copied_spline_and_deleted_spline_keep_independent_lists(self):
        from sc2_m3.blender import spline_authoring as spline
        spline.add(self.obj, velocity=11.)
        duplicate = self.obj.copy()
        bpy.context.collection.objects.link(duplicate)
        spline.update(duplicate, 1, velocity=22.)
        doc, _points = self.write()
        ribbons = doc[doc.model.ribbons]
        self.assertEqual(len(ribbons), 2)
        self.assertEqual(sorted(doc[r.spline][1].velocity.default for r in ribbons), [11., 22.])
        bpy.data.objects.remove(duplicate, do_unlink=True)
        doc, points = self.write()
        self.assertEqual(len(doc[doc.model.ribbons]), 1)
        self.assertEqual(points[1].velocity.default, 11.)

    def test_reimported_edits_reach_current_preview_document(self):
        from sc2_m3.blender import spline_authoring as spline, particle_preview
        spline.add(self.obj, velocity=13.)
        self.write()
        setup()
        self.arm = import_model(self.path)
        obj = next(o for o in self.arm.children if 'sc2_m3_ribbon' in o)
        spline.update(obj, 1, velocity=19.)
        doc = particle_preview.built_document(self.arm)
        self.assertEqual(doc[doc[doc.model.ribbons][0].spline][1].velocity.default, 19.)

    def test_ordinary_and_spline_ribbon_share_one_output_section(self):
        from sc2_m3.blender import spline_authoring as spline
        nodes.add(bpy.context, self.arm, 'ribbon', 'Main')
        spline.add(self.obj, velocity=7.)
        for _ in range(2):
            doc = exporter.build_document(bpy.context, self.arm)
            written = M3Document.load_bytes(doc.to_bytes())
            ribbons = written[written.model.ribbons]
            self.assertEqual(len(ribbons), 2)
            self.assertEqual(sorted(r.spline.entries for r in ribbons), [0, 2])


if __name__ == '__main__':
    unittest.main()
