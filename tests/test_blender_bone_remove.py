"""Explicit leaf deletion edits the scene and every archived index together."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch
import bpy
from blender_support import DATA,import_model,setup
from test_blender_bone_reduction import add_dummy_bone
import test_blender_bone_rename as base
from sc2_m3.blender import animations,archive,importer,scene_model
from sc2_m3.core import animations as core_anim


class TestBoneRemove(unittest.TestCase):
    setUp=base.TestBoneRename.setUp
    fresh=base.TestBoneRename.fresh
    write=base.TestBoneRename.write
    collections=base.TestBoneRename.collections
    payloads=base.TestBoneRename.payloads

    def native(self):return import_model(add_dummy_bone(DATA/'Marine.m3'))

    def test_native_middle_delete_preserves_animation_and_reimport(self):
        from sc2_m3.blender import bone_remove
        arm=self.native();before=self.write(arm);names=importer.bone_order(arm)
        expected={c.name:self.payloads(before,c.name) for c in core_anim.read_clips(before)}
        bone_remove.remove(arm,'Bone_Dummy')
        self.assertEqual(importer.bone_order(arm),[n for n in names if n!='Bone_Dummy'])
        self.assertNotIn('Bone_Dummy',arm.data.bones)
        for action,slot in animations.model_actions(arm):
            self.assertFalse(any('Bone_Dummy' in c.data_path for c in scene_model._curves_of(action,slot)))
            self.assertEqual(action[animations.REST_PROP],animations.rest_signature(arm))
        after=self.write(arm)
        for field in ('vertices','bone_rests'):
            old=before[getattr(before.model,field)];new=after[getattr(after.model,field)]
            expected_values=old.content if field=='vertices' else old.content[:5]+old.content[6:]
            self.assertEqual(new.desc.instances_to_bytearray(new.content),old.desc.instances_to_bytearray(expected_values))
        # Event indices may change; ordinary transform tracks retain exact bytes.
        for name,payload in expected.items():
            self.assertEqual({k:v for k,v in self.payloads(after,name).items() if k[1]!='sdev'},
                             {k:v for k,v in payload.items() if k[1]!='sdev'})
        self.assertEqual(len(after[after.model.bone_rests]),38)
        setup();arm=import_model(self.path);self.assertNotIn('Bone_Dummy',arm.data.bones)
        self.write(arm)

    def test_append_then_delete_and_ordinary_model(self):
        from sc2_m3.blender import bone_remove,bone_structure
        for native in (False,True):
            arm=self.fresh()
            if native:setup();arm=import_model(self.path)
            before=self.write(arm)
            bone_structure.add(arm,'Unused','Upper',(0,0,3),(0,0,4))
            bone_remove.remove(arm,'Unused')
            self.assertEqual(set(arm.data.bones.keys()),{'Lower','Upper'})
            after=self.write(arm)
            for clip in core_anim.read_clips(before):self.assertEqual(self.payloads(after,clip.name),self.payloads(before,clip.name))
            setup()

    def test_refusal_keeps_weights_child_animation_and_external_bindings(self):
        from sc2_m3.blender import bone_remove,bone_structure,attachment_edit,track_sets
        arm=self.fresh();bone_structure.add(arm,'Unused','',(0,0,3),(0,0,4))
        for name in ('Lower','Upper','Missing'):
            with self.assertRaises(ValueError):bone_remove.remove(arm,name)
        helper=attachment_edit.add(bpy.context,arm,'Unused','Ref_Test')
        with self.assertRaises(ValueError):bone_remove.remove(arm,'Unused')
        bpy.data.objects.remove(helper,do_unlink=True)
        track_sets.configure(arm,'Stand','UnusedSet',bones=['Unused'])
        with self.assertRaises(ValueError):bone_remove.remove(arm,'Unused')
        del arm[track_sets.LAYOUT_PROP]
        other=bpy.data.objects.new('External',None);bpy.context.collection.objects.link(other)
        constraint=other.constraints.new('COPY_LOCATION');constraint.target=arm;constraint.subtarget='Unused'
        with self.assertRaises(ValueError):bone_remove.remove(arm,'Unused')
        other.constraints.remove(constraint)
        variable=other.driver_add('scale',0).driver.variables.new();variable.type='SINGLE_PROP'
        variable.targets[0].id=arm;variable.targets[0].data_path='pose.bones["Unused"].location.x'
        with self.assertRaises(ValueError):bone_remove.remove(arm,'Unused')
        self.assertIn('Unused',arm.data.bones)

    def test_changed_imported_default_curve_is_not_discarded(self):
        from sc2_m3.blender import bone_remove
        arm=self.native();action,slot=animations.model_actions(arm)[0]
        curve=next(c for c in scene_model._curves_of(action,slot) if 'Bone_Dummy' in c.data_path)
        curve.keyframe_points[0].co.y+=1
        raw=archive.load(arm)
        with self.assertRaises(ValueError):bone_remove.remove(arm,'Bone_Dummy')
        self.assertEqual(archive.load(arm),raw)

    def test_archive_failure_is_atomic(self):
        from sc2_m3.blender import bone_remove
        arm=self.native();raw=archive.load(arm);original=arm.data
        paths={a.name:animations.curve_signatures(a,s) for a,s in animations.model_actions(arm)}
        armatures=set(bpy.data.armatures);objects=set(bpy.data.objects)
        with patch.object(archive,'store',side_effect=RuntimeError('injected')):
            with self.assertRaisesRegex(RuntimeError,'injected'):bone_remove.remove(arm,'Bone_Dummy')
        self.assertIs(arm.data,original);self.assertEqual(archive.load(arm),raw)
        self.assertEqual(paths,{a.name:animations.curve_signatures(a,s) for a,s in animations.model_actions(arm)})
        self.assertEqual(set(bpy.data.armatures),armatures);self.assertEqual(set(bpy.data.objects),objects)

    def test_late_curve_failure_restores_every_key_and_property(self):
        from sc2_m3.blender import bone_remove
        arm=self.native();raw=archive.load(arm);original=arm.data
        baseline={a.name:animations.curve_signatures(a,s) for a,s in animations.model_actions(arm)}
        remover=bone_remove._remove_curve;count=0
        def fail(item):
            nonlocal count
            count+=1
            if count==4:raise RuntimeError('late failure')
            remover(item)
        with patch.object(bone_remove,'_remove_curve',side_effect=fail):
            with self.assertRaisesRegex(RuntimeError,'late failure'):bone_remove.remove(arm,'Bone_Dummy')
        self.assertIs(arm.data,original);self.assertEqual(archive.load(arm),raw)
        self.assertEqual(baseline,{a.name:animations.curve_signatures(a,s) for a,s in animations.model_actions(arm)})
        self.assertIn('Bone_Dummy',importer.bone_order(arm));self.write(arm)

    def test_remaining_pose_state_and_selection_survive(self):
        from sc2_m3.blender import bone_remove
        arm=self.native();root=arm.pose.bones['Main'];root['user_note']='keep'
        root.lock_location=(True,False,True)
        constraint=root.constraints.new('LIMIT_LOCATION');constraint.name='User Limit';constraint.use_min_x=True
        bpy.context.view_layer.objects.active=arm;arm.select_set(True)
        bpy.ops.object.mode_set(mode='POSE');arm.data.bones.active=arm.data.bones['Main'];root.select=True
        bone_remove.remove(arm,'Bone_Dummy')
        self.assertEqual(bpy.context.mode,'POSE');self.assertEqual(arm.data.bones.active.name,'Main')
        root=arm.pose.bones['Main'];self.assertTrue(root.select)
        self.assertEqual(root['user_note'],'keep');self.assertEqual(tuple(root.lock_location),(True,False,True))
        self.assertTrue(root.constraints['User Limit'].use_min_x)

    def test_numeric_pending_references_are_remapped_and_protected(self):
        from sc2_m3.blender import bone_remove
        arm=self.native();obj=bpy.data.objects.new('Pending',None);bpy.context.collection.objects.link(obj);obj.parent=arm
        obj['sc2_m3_node_values']={'bone1':6,'bone2':7,'joint_type':1}
        obj['sc2_m3_native_values']={'bone_base':6,'bone_target':8}
        obj['sc2_m3_node_values']['bone1']=5
        with self.assertRaises(ValueError):bone_remove.remove(arm,'Bone_Dummy')
        obj['sc2_m3_node_values']['bone1']=6
        bone_remove.remove(arm,'Bone_Dummy')
        self.assertEqual(dict(obj['sc2_m3_node_values']),{'bone1':5,'bone2':6,'joint_type':1})
        self.assertEqual(dict(obj['sc2_m3_native_values']),{'bone_base':5,'bone_target':7})

    def test_duplicate_snapshots_keep_event_target_after_deletion(self):
        from sc2_m3.blender import bone_remove,clip_lifecycle,event_edit,bone_structure
        from sc2_m3.core.document import M3Document
        arm=self.native();target=importer.bone_order(arm)[7]
        event_edit.add(bpy.context,arm,'Stand','Evt_Test',bone_name=target,time_ms=100)
        self.write(arm);setup();arm=import_model(self.path)
        clip_lifecycle.duplicate(arm,'Stand','Stand 98')
        bone_structure.add(arm,'AddedLater','',(0,0,3),(0,0,4))
        bone_remove.remove(arm,'AddedLater')
        bone_remove.remove(arm,'Bone_Dummy')
        doc=self.write(arm);names=[core_anim.text_of(doc[b.name]) for b in doc[doc.model.bones]]
        for clip in core_anim.read_clips(doc):
            if clip.name not in ('Stand','Stand 98'):continue
            events=[e for track in clip.tracks.values() if track.kind=='sdev' for e in track.values
                    if core_anim.text_of(doc[e.name])=='Evt_Test']
            self.assertTrue(events)
            self.assertEqual([names[e.bone] for e in events],[target])

    def test_operator_save_reopen_m3a_split_and_edit_baseline(self):
        from sc2_m3.blender import bone_structure,m3a_export,split_export
        from sc2_m3.core.document import M3Document
        arm=self.fresh();setup();arm=import_model(self.path)
        bone_structure.add(arm,'Unused','',(0,0,3),(0,0,4))
        action,slot=animations.model_actions(arm)[0]
        baseline=action[animations.REST_PROP]
        bpy.context.view_layer.objects.active=arm;bpy.ops.object.mode_set(mode='EDIT')
        arm.data.edit_bones['Upper'].head.x+=.1;bpy.ops.object.mode_set(mode='OBJECT')
        self.assertEqual(bpy.ops.sc2_m3.bone_remove(name='Unused'),{'FINISHED'})
        self.assertEqual(action[animations.REST_PROP],baseline)
        self.assertNotEqual(animations.rest_signature(arm),baseline)
        blend=str(Path(self.folder.name)/'deleted.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend);bpy.ops.wm.open_mainfile(filepath=blend)
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        for kind in ('m3a','split'):
            path=str(Path(self.folder.name)/(kind+'.m3a' if kind=='m3a' else kind+'.m3'))
            if kind=='m3a':m3a_export.export_m3a(bpy.context,arm,path)
            else:split_export.export_split(bpy.context,arm,'particles',path)
            doc=M3Document.load(path)
            self.assertEqual(len(doc[doc.model.bones]),2)
            self.assertEqual(len(doc[doc.model.bone_rests]),2)

    def test_armature_constraint_and_data_driver_protect_references(self):
        from sc2_m3.blender import bone_remove,bone_structure
        arm=self.fresh();bone_structure.add(arm,'Unused','',(0,0,3),(0,0,4))
        other=bpy.data.objects.new('Other',None);bpy.context.collection.objects.link(other)
        constraint=other.constraints.new('ARMATURE');target=constraint.targets.new()
        target.target=arm;target.subtarget='Unused'
        with self.assertRaises(ValueError):bone_remove.remove(arm,'Unused')
        other.constraints.remove(constraint)
        variable=other.driver_add('scale',0).driver.variables.new();variable.type='SINGLE_PROP'
        variable.targets[0].id=arm;variable.targets[0].data_path='data.bones["Unused"].hide'
        with self.assertRaises(ValueError):bone_remove.remove(arm,'Unused')

    def test_direct_datablock_driver_is_not_detached_on_delete(self):
        from sc2_m3.blender import bone_remove,bone_structure
        arm=self.fresh();bone_structure.add(arm,'Unused','',(0,0,3),(0,0,4))
        other=bpy.data.objects.new('Other',None);bpy.context.collection.objects.link(other)
        variable=other.driver_add('scale',0).driver.variables.new();variable.type='SINGLE_PROP'
        target=variable.targets[0];target.id_type='ARMATURE';target.id=arm.data
        target.data_path='bones["Upper"].hide';original=arm.data
        self.assertEqual(original.users,1)
        with self.assertRaises(ValueError):bone_remove.remove(arm,'Unused')
        self.assertIs(arm.data,original);self.assertIs(target.id,original)
        self.assertIn('Unused',arm.data.bones)


if __name__=='__main__':unittest.main()
