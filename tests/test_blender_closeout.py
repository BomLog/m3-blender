"""Closeout regressions for the supported editing entry points."""
import unittest
from pathlib import Path
from unittest.mock import patch
import bpy
import test_blender_bone_rename as base
from blender_support import DATA,import_model,setup
from sc2_m3.blender import animations,archive,bone_edit,importer,scene_model,authoring
from sc2_m3.core import animations as core_anim


class TestCloseout(unittest.TestCase):
    setUp=base.TestBoneRename.setUp
    fresh=base.TestBoneRename.fresh
    write=base.TestBoneRename.write
    collections=base.TestBoneRename.collections
    payloads=base.TestBoneRename.payloads

    def test_escaped_bone_names_preserve_tracks_and_resolvable_curves(self):
        for native in (False,True):
            arm=import_model(DATA/'Marine.m3') if native else self.fresh()
            old=importer.bone_order(arm)[4] if native else 'Lower'
            new='Bone"\\Work'
            before=self.write(arm)
            expected={c.name:self.payloads(before,c.name) for c in core_anim.read_clips(before)}
            bone_edit.rename(arm,old,new)
            after=self.write(arm)
            for clip,payload in expected.items():self.assertEqual(self.payloads(after,clip),payload,(native,clip))
            setup();arm=import_model(self.path)
            for action,slot in animations.model_actions(arm):
                for curve in scene_model._curves_of(action,slot):
                    arm.path_resolve(curve.data_path)
            reopened=self.write(arm)
            for clip,payload in expected.items():self.assertEqual(self.payloads(reopened,clip),payload,(native,clip))
            setup()

    def test_native_preset_and_humanoid_buttons_keep_model_exportable(self):
        arm=import_model(DATA/'Marine.m3');before=self.write(arm)
        expected={c.name:self.payloads(before,c.name) for c in core_anim.read_clips(before)}
        self.assertEqual(bpy.ops.sc2_m3.add_preset_bone(preset='BoneChest'),{'FINISHED'})
        self.assertIn('BoneChest',importer.bone_order(arm))
        self.assertEqual(bpy.ops.sc2_m3.add_humanoid_rig(),{'FINISHED'})
        self.assertTrue(set(authoring.BONE_PRESETS)<=set(importer.bone_order(arm)))
        after=self.write(arm)
        for clip,payload in expected.items():self.assertEqual(self.payloads(after,clip),payload)
        again=authoring.add_humanoid_rig(bpy.context,arm);self.assertEqual(again,[])

    def test_native_preset_chain_failure_restores_entire_operation(self):
        self.fresh();setup();arm=import_model(self.path)
        before=archive.load(arm);order=importer.bone_order(arm)
        signatures={a.name:a[animations.REST_PROP] for a,_ in animations.model_actions(arm)}
        real=archive.store;count=0
        def fail(*args):
            nonlocal count
            count+=1
            if count==2:raise RuntimeError('second bone')
            return real(*args)
        with patch.object(archive,'store',side_effect=fail):
            with self.assertRaisesRegex(RuntimeError,'second bone'):
                authoring.add_humanoid_rig(bpy.context,arm)
        self.assertEqual(archive.load(arm),before);self.assertEqual(importer.bone_order(arm),order)
        self.assertEqual(set(arm.data.bones.keys()),set(order))
        self.assertEqual({a.name:a[animations.REST_PROP] for a,_ in animations.model_actions(arm)},signatures)

    def test_escaped_imported_default_bone_can_be_removed_cleanly(self):
        from sc2_m3.blender import bone_structure,bone_remove
        arm=self.fresh();setup();arm=import_model(self.path)
        name='Unused"\\Leaf';bone_structure.add(arm,name,'',(0,0,3),(0,0,4))
        self.write(arm);setup();arm=import_model(self.path)
        prefix=animations.bone_path(name)
        self.assertTrue(any(c.data_path.startswith(prefix) for a,s in animations.model_actions(arm) for c in scene_model._curves_of(a,s)))
        bone_remove.remove(arm,name)
        self.assertFalse(any(c.data_path.startswith(prefix) for a,s in animations.model_actions(arm) for c in scene_model._curves_of(a,s)))
        self.write(arm)

    def test_camera_cut_survives_m3a_and_split_repeated_exports(self):
        from sc2_m3.blender import event_edit,export_settings,m3a_export,split_export
        from sc2_m3.core.document import M3Document
        arm=self.fresh()
        event_edit.add(bpy.context,arm,'Stand','Evt_CameraCut',bone_name='Upper',time_ms=500)
        bpy.context.scene[export_settings.TOLERANCE_PROP]=.1
        before=self.write(arm);expected=self.payloads(before,'Stand')
        for kind in ('m3a','lights'):
            path=str(Path(self.folder.name)/(kind+'.m3a' if kind=='m3a' else kind+'.m3'))
            for _ in range(2):
                if kind=='m3a':m3a_export.export_m3a(bpy.context,arm,path)
                else:split_export.export_split(bpy.context,arm,kind,path)
                doc=M3Document.load(path)
                self.assertEqual(self.payloads(doc,'Stand'),expected)
                bone=next(b for b in doc[doc.model.bones] if core_anim.text_of(doc[b.name])=='Upper')
                clip=next(c for c in core_anim.read_clips(doc) if c.name=='Stand')
                self.assertTrue({499,500}<=set(clip.tracks[bone.location.header.id].frames))

    def test_native_preset_preflight_failure_leaves_context_unchanged(self):
        self.fresh();setup();arm=import_model(self.path)
        original=archive.load(arm);names=list(arm.data.bones.keys())
        active=bpy.context.object;mode=bpy.context.mode
        arm.hide_set(True)
        with self.assertRaises(ValueError):authoring.add_humanoid_rig(bpy.context,arm)
        self.assertEqual(archive.load(arm),original);self.assertEqual(list(arm.data.bones.keys()),names)
        self.assertEqual(bpy.context.mode,mode);self.assertEqual(bpy.context.object,active)


if __name__=='__main__':unittest.main()
