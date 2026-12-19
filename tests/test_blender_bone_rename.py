"""Bone rename preserves native indices, sparse tracks and pending authoring."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import bpy
import test_blender_trackset_authoring as base
from blender_support import DATA, import_model, setup
from sc2_m3.blender import (animations, archive, bone_edit, importer, scene_model,
                            track_sets, behaviour_rig)
from sc2_m3.core import animations as core_anim
from sc2_m3.core.document import M3Document


class TestBoneRename(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write
    collections=base.TestTracksetAuthoring.collections
    payloads=base.TestTracksetAuthoring.payloads

    def test_native_tracks_indices_skinning_and_reimport(self):
        arm=import_model(DATA/'Marine.m3')
        raw=archive.load(arm)
        before=self.write(arm)
        names=importer.bone_order(arm)
        old=names[1];new='Renamed_01'
        expected={c.name:self.payloads(before,c.name) for c in core_anim.read_clips(before)}
        bone_edit.rename(arm,old,new)
        self.assertNotEqual(archive.load(arm),raw)
        for _ in range(2):
            after=self.write(arm)
            self.assertEqual([core_anim.text_of(after[b.name]) for b in after[after.model.bones]],
                             [new if n==old else n for n in names])
            self.assertEqual(core_anim.bone_animation_ids(before),core_anim.bone_animation_ids(after))
            self.assertEqual([b.parent for b in before[before.model.bones]],
                             [b.parent for b in after[after.model.bones]])
            for field in ('vertices','bone_lookup','bone_rests'):
                a=before[getattr(before.model,field)];b=after[getattr(after.model,field)]
                self.assertEqual(a.desc.instances_to_bytearray(a.content),b.desc.instances_to_bytearray(b.content),field)
            for name,payload in expected.items():self.assertEqual(self.payloads(after,name),payload,name)
        setup();arm=import_model(self.path)
        self.assertIn(new,arm.data.bones)
        after=self.write(arm)
        for name,payload in expected.items():self.assertEqual(self.payloads(after,name),payload,name)

    def test_pending_bindings_and_escaped_paths_follow_rename(self):
        arm=self.fresh();old='Lower';new='Lower"\\Work'
        mesh=scene_model.region_meshes(arm)[0]
        helper=bpy.data.objects.new('Bindings',None);bpy.context.collection.objects.link(helper)
        helper.parent=arm;helper.parent_type='BONE';helper.parent_bone=old
        for field in bone_edit.NAME_FIELDS:helper[field]=old
        helper['sc2_m3_joint_bones']=json.dumps([old,'Upper'])
        helper['sc2_m3_spline_controls']=json.dumps([{'bone':old,'position':[0,1,2]}])
        track_sets.configure(arm,'Stand','Selected',bones=(old,),bone_channels={old:['location']})
        arm[behaviour_rig.BEHAVIORS_PROP]={'Aim':{'bones':[old],'parts':{old:{'weight':.5}}}}
        paths=[c.data_path for a,s in animations.model_actions(arm) for c in scene_model._curves_of(a,s)]
        bone_edit.rename(arm,old,new)
        self.assertEqual(helper.parent_bone,new)
        self.assertIn(new,mesh.vertex_groups)
        for field in bone_edit.NAME_FIELDS:self.assertEqual(helper[field],new)
        self.assertEqual(json.loads(helper['sc2_m3_joint_bones']),[new,'Upper'])
        self.assertEqual(json.loads(helper['sc2_m3_spline_controls'])[0]['bone'],new)
        spec=track_sets.configured(arm)['Stand']['Selected']
        self.assertEqual(spec['bones'],[new]);self.assertEqual(spec['bone_channels'],{new:['location']})
        self.assertEqual(list(arm[behaviour_rig.BEHAVIORS_PROP]['Aim']['parts']),[new])
        actual=[c.data_path for a,s in animations.model_actions(arm) for c in scene_model._curves_of(a,s)]
        self.assertEqual(actual,[bone_edit.path_name(p,old,new) for p in paths])
        # Remove synthetic authoring records before exercising an actual export.
        bpy.data.objects.remove(helper,do_unlink=True);del arm[behaviour_rig.BEHAVIORS_PROP]
        self.write(arm)
        bone_edit.rename(arm,new,old);self.write(arm)

    def test_failure_restores_archive_paths_groups_and_properties(self):
        arm=import_model(DATA/'Marine.m3');old=importer.bone_order(arm)[1];new='NewName'
        # A mesh containing only the destination group must not be changed on rollback.
        bpy.ops.mesh.primitive_cube_add();other=bpy.context.object;other.parent=arm
        other.vertex_groups.new(name=new)
        other.modifiers.new('Armature','ARMATURE').object=arm
        other.parent_type='BONE';other.parent_bone=new
        constraint=other.constraints.new('COPY_LOCATION');constraint.target=arm;constraint.subtarget=new
        driver=other.driver_add('scale',0).driver
        variable=driver.variables.new();variable.type='SINGLE_PROP'
        target=variable.targets[0];target.id=arm;target.data_path='pose.bones["NewName"].location.x'
        raw=archive.load(arm);order=importer.bone_order(arm)
        paths=[(c,c.data_path) for a,s in animations.model_actions(arm) for c in scene_model._curves_of(a,s)]
        with patch.object(archive,'store',side_effect=RuntimeError('injected')):
            with self.assertRaisesRegex(RuntimeError,'injected'):bone_edit.rename(arm,old,new)
        self.assertEqual(archive.load(arm),raw);self.assertEqual(importer.bone_order(arm),order)
        self.assertIn(old,arm.data.bones);self.assertNotIn(new,arm.data.bones)
        self.assertIn(new,other.vertex_groups);self.assertNotIn(old,other.vertex_groups)
        self.assertEqual(other.parent_bone,new);self.assertEqual(constraint.subtarget,new)
        self.assertEqual(target.data_path,'pose.bones["NewName"].location.x')
        self.assertNotIn(bone_edit.ORIGINAL,arm)
        for c,p in paths:self.assertEqual(c.data_path,p)

    def test_invalid_shared_data_and_shared_actions_are_rejected(self):
        arm=self.fresh()
        for old,new in [('Lower','Upper'),('Lower',''),('Missing','New'),('Lower','x'*64),
                        ('Lower','Bad\nName'),('Lower','骨骼')]:
            with self.assertRaises(ValueError):bone_edit.rename(arm,old,new)
        other=bpy.data.objects.new('Shared',arm.data);bpy.context.collection.objects.link(other)
        with self.assertRaises(ValueError):bone_edit.rename(arm,'Lower','New')
        other.data=arm.data.copy()
        other.animation_data_create().action=animations.model_actions(arm)[0][0]
        with self.assertRaises(ValueError):bone_edit.rename(arm,'Lower','New')
        self.assertIn('Lower',arm.data.bones)

    def test_edited_curves_and_rest_baselines_are_not_reset(self):
        arm=import_model(DATA/'Marine.m3');action,slot=animations.model_actions(arm)[0]
        curve=next(c for c in scene_model._curves_of(action,slot) if c.data_path.startswith('pose.bones['))
        old=next(n for n in importer.bone_order(arm) if bone_edit.path_name(curve.data_path,n,'New')!=curve.data_path)
        curve.keyframe_points[-1].co.y+=2
        baseline=json.loads(action[animations.CURVES_PROP]);old_rest=action[animations.REST_PROP]
        bone_edit.rename(arm,old,'New')
        self.assertEqual(json.loads(action[animations.CURVES_PROP]),
                         {bone_edit.path_name(k,old,'New'):v for k,v in baseline.items()})
        self.assertNotEqual(action[animations.REST_PROP],old_rest)
        self.assertEqual(action[animations.REST_PROP],animations.rest_signature(arm))
        self.assertNotEqual(animations.curve_signatures(action,slot),json.loads(action[animations.CURVES_PROP]))
        before=self.payloads(self.write(arm),action[animations.CLIP_PROP])
        bone_edit.rename(arm,'New',old)
        self.assertEqual(self.payloads(self.write(arm),action[animations.CLIP_PROP]),before)

    def test_operator_save_reopen_m3a_and_split(self):
        from sc2_m3.blender import m3a_export,split_export
        arm=import_model(DATA/'Marine.m3');old=importer.bone_order(arm)[1]
        before=self.write(arm)
        expected={c.name:self.payloads(before,c.name) for c in core_anim.read_clips(before)}
        self.assertEqual(bpy.ops.sc2_m3.bone_rename(old=old,new='WorkBone'),{'FINISHED'})
        original=arm[bone_edit.ORIGINAL]
        bone_edit.rename(arm,'WorkBone','FinalBone')
        self.assertEqual(arm[bone_edit.ORIGINAL],original)
        blend=str(Path(self.folder.name)/'renamed.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend);bpy.ops.wm.open_mainfile(filepath=blend)
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        self.assertIn('FinalBone',arm.data.bones)
        for name in ('renamed.m3a','split.m3'):
            path=str(Path(self.folder.name)/name)
            if name.endswith('m3a'):m3a_export.export_m3a(bpy.context,arm,path)
            else:split_export.export_split(bpy.context,arm,'particles',path)
            doc=M3Document.load(path)
            for clip,payload in expected.items():self.assertEqual(self.payloads(doc,clip),payload)
        after=self.write(arm)
        for clip,payload in expected.items():self.assertEqual(self.payloads(after,clip),payload)

    def test_existing_rest_edits_remain_detectable(self):
        arm=import_model(DATA/'Marine.m3');action,_=animations.model_actions(arm)[0]
        original=action[animations.REST_PROP];old=importer.bone_order(arm)[1]
        bpy.context.view_layer.objects.active=arm
        bpy.ops.object.mode_set(mode='EDIT')
        arm.data.edit_bones[old].head.x+=.1
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertNotEqual(animations.rest_signature(arm),original)
        bone_edit.rename(arm,old,'RestEdited')
        self.assertEqual(action[animations.REST_PROP],original)
        self.assertNotEqual(animations.rest_signature(arm),original)

    def test_unrelated_multislot_actions_do_not_block_rename(self):
        arm=self.fresh()
        other=bpy.data.objects.new('Other',None);bpy.context.collection.objects.link(other)
        action=bpy.data.actions.new('OtherAnimation')
        action.slots.new(id_type='OBJECT',name='First')
        action.slots.new(id_type='OBJECT',name='Second')
        other[animations.ACTIONS_PROP]={'Other':action.name}
        bone_edit.rename(arm,'Lower','Renamed')
        self.assertIn('Renamed',arm.data.bones)


if __name__=='__main__':unittest.main()
