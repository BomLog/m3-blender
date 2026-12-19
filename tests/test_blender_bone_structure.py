"""Native bone append retains old data and accepts skinning and animation."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch
import bpy
from blender_support import DATA,import_model,setup
import test_blender_bone_rename as base
from sc2_m3.blender import animations,archive,importer,scene_model
from sc2_m3.core import animations as core_anim
from sc2_m3.core.document import M3Document


class TestNativeBoneAdd(unittest.TestCase):
    setUp=base.TestBoneRename.setUp
    fresh=base.TestBoneRename.fresh
    write=base.TestBoneRename.write
    collections=base.TestBoneRename.collections
    payloads=base.TestBoneRename.payloads

    def test_native_append_preserves_every_existing_track_and_rest(self):
        from sc2_m3.blender import bone_structure,attachment_edit
        arm=import_model(DATA/'Marine.m3');before=self.write(arm)
        names=importer.bone_order(arm)
        expected={c.name:self.payloads(before,c.name) for c in core_anim.read_clips(before)}
        bone_structure.add(arm,'Accessory',names[3],(0,0,2),(0,0,2.5))
        self.assertEqual(importer.bone_order(arm),names+['Accessory'])
        attachment_edit.add(bpy.context,arm,'Accessory','Ref_Accessory')
        after=self.write(arm)
        self.assertEqual(len(after[after.model.bones]),len(names)+1)
        for field in ('bones','bone_rests'):
            old=before[getattr(before.model,field)];new=after[getattr(after.model,field)]
            if field=='bones':
                self.assertEqual([b.parent for b in old],[b.parent for b in new][:-1])
                for old_bone,new_bone in zip(old,new):
                    for channel in ('location','rotation','scale','batching'):
                        a=getattr(old_bone,channel);b=getattr(new_bone,channel)
                        self.assertEqual(a.desc.instances_to_bytearray([a]),b.desc.instances_to_bytearray([b]))
            else:self.assertEqual(old.desc.instances_to_bytearray(old.content),new.desc.instances_to_bytearray(new.content[:-1]))
        for name,payload in expected.items():self.assertEqual(self.payloads(after,name),payload,name)
        setup();arm=import_model(self.path)
        self.assertEqual(arm.data.bones['Accessory'].parent.name,names[3])
        reopened=self.write(arm)
        for name,payload in expected.items():self.assertEqual(self.payloads(reopened,name),payload,name)

    def test_new_bone_weights_and_keys_survive_reimport(self):
        from sc2_m3.blender import bone_structure
        self.fresh();setup();arm=import_model(self.path)
        bone_structure.add(arm,'Accessory','Upper',(0,0,3),(0,0,3.5))
        animations.assign_clip(arm,'Stand')
        bone=arm.pose.bones['Accessory'];bone.rotation_mode='QUATERNION'
        for frame,x in ((1,0),(30,1)):
            bone.location=(x,0,0);bone.keyframe_insert('location',frame=frame)
        mesh=scene_model.region_meshes(arm)[0];mesh.vertex_groups.clear()
        mesh.vertex_groups.new(name='Accessory').add(list(range(len(mesh.data.vertices))),1,'REPLACE')
        def positions(obj):
            result=[]
            for frame in (1,15,30):
                bpy.context.scene.frame_set(frame)
                evaluated=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
                result.append(sorted(tuple(v.co) for v in evaluated.data.vertices))
            return result
        before=positions(mesh);self.write(arm)
        setup();arm=import_model(self.path);animations.assign_clip(arm,'Stand')
        after=positions(scene_model.region_meshes(arm)[0])
        for frame_a,frame_b in zip(before,after):
            self.assertEqual(len(frame_a),len(frame_b))
            for a,b in zip(frame_a,frame_b):
                for x,y in zip(a,b):self.assertAlmostEqual(x,y,places=4)

    def test_archive_failure_rolls_back_added_bone_and_baselines(self):
        from sc2_m3.blender import bone_structure
        arm=import_model(DATA/'Marine.m3');names=importer.bone_order(arm)
        raw=archive.load(arm);signatures={a.name:a[animations.REST_PROP] for a,_ in animations.model_actions(arm)}
        with patch.object(archive,'store',side_effect=RuntimeError('injected')):
            with self.assertRaisesRegex(RuntimeError,'injected'):
                bone_structure.add(arm,'Accessory',names[0],(0,0,0),(0,0,1))
        self.assertEqual(importer.bone_order(arm),names);self.assertEqual(archive.load(arm),raw)
        self.assertNotIn('Accessory',arm.data.bones)
        self.assertEqual({a.name:a[animations.REST_PROP] for a,_ in animations.model_actions(arm)},signatures)

    def test_animation_allocator_does_not_reuse_material_id(self):
        from sc2_m3.blender import anim_export
        from sc2_m3.core import model_builder
        identity=[[float(i==j) for j in range(4)] for i in range(4)]
        doc=model_builder.build('Ids',[dict(name='Bone',matrix=identity)],[],[])
        mat=doc.section_for_reference(doc.model,'materials_standard',version=15).content_add()
        layer=doc.section_for_reference(mat,'layer_diff',version=25).content_add()
        layer.uv_offset.header.id=1
        doc.resolve();doc.sync_reference_counts()
        allocated=anim_export._ensure_ids({(0,'location')},doc[doc.model.bones],{},doc,['Bone'])
        self.assertNotEqual(allocated[(0,'location')],1)
        self.assertEqual(layer.uv_offset.header.id,1)

    def test_operator_pose_mode_save_reopen_m3a_and_split(self):
        from sc2_m3.blender import m3a_export,split_export
        arm=self.fresh();setup();arm=import_model(self.path)
        bpy.context.view_layer.objects.active=arm;arm.select_set(True)
        bpy.ops.object.mode_set(mode='POSE');arm.data.bones.active=arm.data.bones['Upper']
        self.assertEqual(bpy.ops.sc2_m3.bone_add(name='Accessory',parent='Upper',head=(0,0,3),tail=(0,0,4)),{'FINISHED'})
        self.assertEqual(bpy.context.mode,'POSE');self.assertEqual(arm.data.bones.active.name,'Upper')
        bpy.ops.object.mode_set(mode='OBJECT')
        blend=str(Path(self.folder.name)/'expanded.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend);bpy.ops.wm.open_mainfile(filepath=blend)
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        for kind in ('m3a','split'):
            path=str(Path(self.folder.name)/('expanded.'+('m3a' if kind=='m3a' else 'm3')))
            if kind=='m3a':m3a_export.export_m3a(bpy.context,arm,path)
            else:split_export.export_split(bpy.context,arm,'particles',path)
            doc=M3Document.load(path)
            self.assertEqual(doc[doc[doc.model.bones][-1].name].content_to_string(),'Accessory')
            self.assertEqual(len(doc[doc.model.bone_rests]),3)

    def test_invalid_append_and_preexisting_rest_edit_are_preserved(self):
        from sc2_m3.blender import bone_structure
        arm=self.fresh();setup();arm=import_model(self.path)
        before=archive.load(arm)
        for name,parent,head,tail in [('Upper','',(0,0,0),(0,0,1)),('New','Missing',(0,0,0),(0,0,1)),
                                      ('New','',(0,0,0),(0,0,0)),('New','',(float('nan'),0,0),(0,0,1))]:
            with self.assertRaises(ValueError):bone_structure.add(arm,name,parent,head,tail)
            self.assertEqual(archive.load(arm),before)
        action,_=animations.model_actions(arm)[0];baseline=action[animations.REST_PROP]
        bpy.context.view_layer.objects.active=arm;bpy.ops.object.mode_set(mode='EDIT')
        arm.data.edit_bones['Upper'].head.x+=.2;bpy.ops.object.mode_set(mode='OBJECT')
        bone_structure.add(arm,'New','Upper',(0,0,3),(0,0,4))
        self.assertEqual(action[animations.REST_PROP],baseline)
        self.assertNotEqual(animations.rest_signature(arm),baseline)


if __name__=='__main__':unittest.main()
