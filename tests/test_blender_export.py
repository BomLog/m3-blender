# -*- coding: utf-8 -*-
"""Import -> export -> import must preserve the model."""

import collections
import unittest

import bpy

from blender_support import (model_meshes, import_model, region_objects, sample, setup, tmp_path,
                             triangle_positions)

from sc2_m3.blender import exporter
from sc2_m3.core.document import M3Document

# sections whose element count is allowed to change when geometry is rebuilt
GEOMETRY_SECTIONS = {'U8__', 'U16_', 'REGN', 'BAT_', 'MSEC'}
#: rebuilt by the animation exporter (frames and key values)
ANIMATION_SECTIONS = {'I32_', 'VEC3', 'QUAT', 'VEC4', 'SD3V', 'SD4Q',
                      'SEQS', 'STC_', 'STG_', 'U32_'}


def skinning_multiset(path):
    """Counter of (rounded position, bone names) read straight from the M3 file.

    A counter rather than a dict: several M3 vertices can share a position after
    rounding, and dropping the duplicates would hide mismatches.
    """
    from sc2_m3.core import vertexfmt
    from sc2_m3.core.document import M3Document

    doc = M3Document.load(str(path))
    model = doc.model
    division = doc[model.divisions][0]
    region = doc[division.regions][0]
    bone_lookup = doc[model.bone_lookup]
    bone_names = [''.join(chr(c) for c in doc[bone.name] if c != 0)
                  for bone in doc[model.bones]]

    desc = vertexfmt.vertex_description(model.vertex_flags)
    section = doc[model.vertices]
    raw = section.raw_bytes if section.raw_bytes is not None \
        else desc.instances_to_bytearray(section.content)
    vertices = desc.instances(buffer=bytes(raw), count=len(raw) // desc.size)

    first_lookup = region.first_bone_lookup_index
    result = collections.Counter()
    for index in range(region.first_vertex_index,
                       region.first_vertex_index + region.vertex_count):
        vertex = vertices[index]
        position = (round(vertex.pos.x, 2), round(vertex.pos.y, 2), round(vertex.pos.z, 2))
        weights = []
        for slot in range(region.vertex_lookups_used):
            weight = getattr(vertex, 'weight' + str(slot), 0)
            if not weight:
                continue
            local = getattr(vertex, 'lookup' + str(slot), 0)
            global_index = bone_lookup[first_lookup + local] if local < region.bone_lookup_count else -1
            name = bone_names[global_index] if 0 <= global_index < len(bone_names) else '?'
            weights.append((name, weight))
        result[(position, tuple(sorted(name for name, _weight in weights)))] += 1
    return result


class TestBlenderExport(unittest.TestCase):

    def setUp(self):
        setup()

    def _export(self, name):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present')

        armature = import_model(path)
        out = tmp_path(name)
        exporter.export_m3(bpy.context, armature, out)
        return path, out, armature

    def test_written_file_keeps_structure(self):
        source, out, _armature = self._export('Marine.m3')

        original = M3Document.load(str(source))
        written = M3Document.load(out)

        def layout(doc):
            return [(section.desc.history.name, section.desc.version) for section in doc]

        def counts(doc):
            return {section.desc.history.name: len(section) for section in doc
                    if section.desc.history.name not in GEOMETRY_SECTIONS}

        # The animation exporter resamples every track, so the key sections get
        # rebuilt: their values change and new ones are added.  Everything else
        # must keep the original layout.
        def stable(entries):
            return [entry for entry in entries if entry[0] not in ANIMATION_SECTIONS]

        self.assertEqual(stable(layout(original)), stable(layout(written)))
        self.assertEqual(
            {name: count for name, count in counts(original).items()
             if name not in ANIMATION_SECTIONS},
            {name: count for name, count in counts(written).items()
             if name not in ANIMATION_SECTIONS})

    def test_geometry_survives(self):
        _source, out, _armature = self._export('Marine.m3')

        setup()
        reimported = import_model(out)
        self.assertEqual(len(reimported.data.bones), 38)

        objects = region_objects(reimported)
        self.assertEqual(len(objects), 2)
        self.assertEqual([len(obj.data.vertices) for obj in objects], [1560, 126])

    def test_positions_are_identical(self):
        _source, out, armature = self._export('Marine.m3')
        before = [triangle_positions(obj) for obj in region_objects(armature)]

        setup()
        reimported = import_model(out)
        after = [triangle_positions(obj) for obj in region_objects(reimported)]

        self.assertEqual(len(before), len(after))
        for index, (old, new) in enumerate(zip(before, after)):
            self.assertEqual(len(old), len(new), f'region {index} lost triangles')
            self.assertEqual(old, new, f'region {index} geometry changed')

    def test_export_without_archive_is_rejected(self):
        armature_data = bpy.data.armatures.new('Empty')
        armature = bpy.data.objects.new('Empty', armature_data)
        bpy.context.scene.collection.objects.link(armature)

        with self.assertRaises(exporter.ExportError):
            exporter.export_m3(bpy.context, armature, tmp_path('nothing.m3'))

    def test_zealot_roundtrip(self):
        _source, out, _armature = self._export('Zealot.m3')
        setup()
        reimported = import_model(out)
        self.assertEqual(len(reimported.data.bones), 43)
        self.assertEqual(len(region_objects(reimported)), 2)

    def test_export_works_with_a_mesh_selected(self):
        """Export should not force the user to select the armature itself."""
        import os

        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        armature = import_model(path)
        mesh = model_meshes(armature)[0]
        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = mesh

        out = tmp_path('mesh_selected.m3')
        self.assertEqual(bpy.ops.sc2_m3.export(filepath=out), {'FINISHED'})
        self.assertGreater(os.path.getsize(out), 1000)

    def test_skin_weights_keep_their_bones(self):
        """Vertex weights must name the same bones after a round-trip.

        Blender reorders bones by hierarchy, so a name->index mapping done from
        ``armature.bones`` silently scrambles the skinning; this guards that.
        """
        source, out, _armature = self._export('Marine.m3')

        before = skinning_multiset(source)
        after = skinning_multiset(out)

        total = sum(before.values())
        self.assertGreater(total, 1500)

        only_before = before - after
        only_after = after - before
        mismatched = sum(only_before.values())
        self.assertLessEqual(mismatched, max(5, int(total * 0.02)),
                             f'weights moved to other bones: {only_before.most_common(3)} '
                             f'{only_after.most_common(3)}')


if __name__ == '__main__':
    unittest.main()
