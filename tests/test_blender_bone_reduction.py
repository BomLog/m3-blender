# -*- coding: utf-8 -*-
"""Bone reduction: an unreferenced bone is removed and the indices are remapped."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import export_settings
from sc2_m3.core.document import M3Document


def add_dummy_bone(path):
    """Write a copy of the model with an extra bone in the middle of the list."""
    doc = M3Document.load(path)
    model = doc.model
    bones = doc[model.bones]

    # a fresh instance so it does not inherit the prototype's animation ids
    dummy = bones.desc.instance()
    doc.section_for_reference(dummy, 'name').content_from_string('Bone_Dummy')
    dummy.parent = -1
    dummy.flags = 0
    if hasattr(dummy, 'scale'):
        dummy.scale.default.x = 1.0
        dummy.scale.default.y = 1.0
        dummy.scale.default.z = 1.0
    if hasattr(dummy, 'rotation'):
        dummy.rotation.default.w = 1.0

    content = list(bones.content)
    content.insert(5, dummy)
    bones.content = content

    # keep the indices meaningful: everything at or after the insertion point moves
    for bone in content:
        parent = getattr(bone, 'parent', -1)
        if isinstance(parent, int) and parent >= 5:
            bone.parent = parent + 1
    lookup_section = doc[model.bone_lookup] if getattr(model.bone_lookup,
                                                       'entries', None) else None
    if lookup_section is not None:
        lookup_section.content = [value + 1 if value >= 5 else value
                                  for value in lookup_section.content]

    # node records point at bones too: shift them like the parents
    for field in ('attachment_points', 'lights', 'cameras', 'particle_systems',
                  'ribbons', 'forces', 'projections', 'physics_rigidbodies',
                  'turret_parts'):
        reference = getattr(model, field, None)
        if reference is None or not getattr(reference, 'entries', None):
            continue
        for entry in doc[reference]:
            bone = getattr(entry, 'bone', None)
            if isinstance(bone, int) and bone >= 5:
                entry.bone = bone + 1

    # The old fixture also omitted these references, masking corrupt output.
    if model.hittest_tight.bone>=5:model.hittest_tight.bone+=1
    for hit in doc[model.hittests]:
        if hit.bone>=5:hit.bone+=1
    for volume in doc[model.attachment_volumes]:
        for field in ('bone0','bone1','bone2'):
            value=getattr(volume,field)
            if value>=5:setattr(volume,field,value+1)
    for div in doc[model.divisions]:
        for region in doc[div.regions]:
            if region.root_bone>=5:region.root_bone+=1
        for batch in doc[div.batches]:
            if batch.bone>=5:batch.bone+=1
    from sc2_m3.core.bone_structure import records
    for record in records(doc):
        if record.desc.history.name=='EVNT' and record.bone>=5:record.bone+=1
    if model.skin_bone_count>5:model.skin_bone_count+=1

    # every bone needs a matching rest matrix
    rests = doc[model.bone_rests] if getattr(model.bone_rests, 'entries', None) else None
    if rests is not None:
        rest_content = list(rests.content)
        rest_content.insert(5, rest_content[3])
        rests.content = rest_content

    folder = tempfile.mkdtemp(prefix='sc2m3_dummy_')
    out = os.path.join(folder, 'with_dummy.m3')
    doc.to_bytes()
    with open(out, 'wb') as handle:
        handle.write(doc.to_bytes())
    return out


class TestBoneReduction(unittest.TestCase):

    def setUp(self):
        setup()
        bpy.context.scene[export_settings.REDUCE_PROP] = False

    def tearDown(self):
        bpy.context.scene[export_settings.REDUCE_PROP] = False

    def test_unreferenced_bone_is_removed(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        with_dummy = add_dummy_bone(path)
        original = M3Document.load(path)
        original_bones = len(original[original.model.bones])

        armature = import_model(with_dummy)
        self.assertEqual(len(armature.data.bones), original_bones + 1)

        folder = tempfile.mkdtemp(prefix='sc2m3_reduce_')
        out = os.path.join(folder, 'reduced.m3')
        bpy.context.scene[export_settings.REDUCE_PROP] = True
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        doc = M3Document.load(out)
        model = doc.model
        bones = doc[model.bones]
        self.assertEqual(len(bones), original_bones, '多余的骨骼应当被删掉')
        lookup = list(doc[model.bone_lookup]) if model.bone_lookup.entries else []
        self.assertTrue(all(0 <= value < len(bones) for value in lookup),
                        '骨骼查找表必须指向仍然存在的骨骼')
        self.assertEqual(len(doc[model.bone_rests]),len(bones),'静止矩阵必须与骨骼同步删除')
        expected=original[original.model.bone_rests]
        actual=doc[model.bone_rests]
        self.assertEqual(actual.desc.instances_to_bytearray(actual.content),
                         expected.desc.instances_to_bytearray(expected.content))
        self.assertEqual(model.hittest_tight.bone,original.model.hittest_tight.bone)
        self.assertEqual([h.bone for h in doc[model.hittests]],
                         [h.bone for h in original[original.model.hittests]])
        self.assertEqual(model.skin_bone_count,original.model.skin_bone_count)
        from sc2_m3.blender import animations
        animations.assign_clip(armature,'Walk');bpy.context.scene.frame_set(12)
        before={b.name:b.matrix.copy() for b in armature.pose.bones if b.name!='Bone_Dummy'}
        setup();reloaded=import_model(out);animations.assign_clip(reloaded,'Walk')
        bpy.context.scene.frame_set(12);bpy.context.view_layer.update()
        for bone in reloaded.pose.bones:
            self.assertLess(max(abs(before[bone.name][r][c]-bone.matrix[r][c]) for r in range(4) for c in range(4)),.0001)

    def test_new_binding_is_written_before_reduction(self):
        from sc2_m3.blender import attachment_edit,exporter,event_edit
        arm=import_model(add_dummy_bone(sample('Marine.m3')))
        attachment_edit.add(bpy.context,arm,'Bone_Dummy','Ref_New')
        event_edit.add(bpy.context,arm,'Stand','Evt_Test',bone_name='Bone_Dummy',time_ms=100)
        bpy.context.scene[export_settings.REDUCE_PROP]=True
        doc=exporter.build_document(bpy.context,arm)
        names=[doc[b.name].content_to_string() for b in doc[doc.model.bones]]
        self.assertIn('Bone_Dummy',names)
        point=next(a for a in doc[doc.model.attachment_points] if doc[a.name].content_to_string()=='Ref_New')
        self.assertEqual(names[point.bone],'Bone_Dummy')


if __name__ == '__main__':
    unittest.main()
