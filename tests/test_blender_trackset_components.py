"""Bone TRS selections preserve native track payloads and independent clips."""
import unittest
from pathlib import Path
import bpy
from blender_support import setup,import_model,DATA
import test_blender_trackset_authoring as base
from sc2_m3.blender import track_sets,animations,m3a_export
from sc2_m3.core.document import M3Document
from sc2_m3.core import animations as core_anim


class TestTracksetComponents(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write
    collections=base.TestTracksetAuthoring.collections
    payloads=base.TestTracksetAuthoring.payloads
    assert_sts=base.TestTracksetAuthoring.assert_sts
    assert_membership=base.TestTracksetAuthoring.assert_membership
    def ids(self,doc,bone,fields):
        bones=doc[doc.model.bones]
        return {i for i,(index,field,_) in core_anim.bone_animation_ids(doc).items()
                if core_anim.text_of(doc[bones[index].name])==bone and field in fields}

    def test_split_same_bone_location_and_scale_into_separate_sets(self):
        arm=self.fresh();baseline=self.write(arm)
        before={c:self.payloads(baseline,c) for c in ('Stand','Walk')}
        track_sets.configure(arm,'Stand','Move',bone_channels={'Upper':['location']})
        track_sets.configure(arm,'Stand','Stretch',bone_channels={'Upper':['scale']})
        for _ in range(2):
            doc=self.write(arm)
            self.assert_membership(doc,'Stand','Move',self.ids(doc,'Upper',{'location'}))
            self.assert_membership(doc,'Stand','Stretch',self.ids(doc,'Upper',{'scale'}))
            for c in before:self.assertEqual(self.payloads(doc,c),before[c])

    def test_invalid_selection_is_atomic_and_overlap_preserves_output_file(self):
        arm=self.fresh();self.write(arm)
        for selection in ({'Missing':['location']},{'Upper':['x']},{'Upper':'location'}):
            before=track_sets.configured(arm)
            with self.assertRaises(ValueError):track_sets.configure(arm,'Stand','Bad',bone_channels=selection)
            self.assertEqual(track_sets.configured(arm),before)
        track_sets.configure(arm,'Stand','All',bones=['Upper'])
        track_sets.configure(arm,'Stand','Move',bone_channels={'Upper':['location']})
        original=Path(self.path).read_bytes()
        with self.assertRaisesRegex(ValueError,'多个'):self.write(arm)
        self.assertEqual(Path(self.path).read_bytes(),original)

    def test_saved_blend_m3a_reimport_and_member_edit(self):
        arm=self.fresh()
        track_sets.configure(arm,'Stand','Move',bone_channels={'Upper':['location']})
        path=str(Path(self.folder.name)/'channels.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path);bpy.ops.wm.open_mainfile(filepath=path)
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        doc=self.write(arm);wanted=self.ids(doc,'Upper',{'location'})
        out=str(Path(self.folder.name)/'channels.m3a')
        m3a_export.export_m3a(bpy.context,arm,out)
        self.assert_membership(M3Document.load(out),'Stand','Move',wanted)
        setup();arm=import_model(self.path)
        rule=track_sets.membership(arm,'Stand','Move')
        self.assertEqual(rule['bone_channels'],{'Upper':['location']})
        track_sets.configure(arm,'Stand','Move',bone_channels={'Upper':['scale']})
        doc=self.write(arm)
        self.assert_membership(doc,'Stand','Move',self.ids(doc,'Upper',{'scale'}))

    def test_native_membership_read_and_reapply_preserves_every_track(self):
        arm=import_model(DATA/'Marine.m3');doc=self.write(arm)
        before={c.name:self.payloads(doc,c.name) for c in core_anim.read_clips(doc)}
        rule=track_sets.membership(arm,'Cover','Cover_Shield')
        self.assertTrue(rule['bone_channels'])
        track_sets.configure(arm,'Cover','Cover_Shield',**rule)
        after=self.write(arm)
        for c in before:self.assertEqual(self.payloads(after,c),before[c])
        expected=set(doc[self.collections(doc,'Cover')['Cover_Shield'].anim_ids])
        self.assert_membership(after,'Cover','Cover_Shield',expected)

    def test_ui_collection_routes_rotation_without_full_bone_selection(self):
        arm=self.fresh()
        action=next(a for a,_ in animations.model_actions(arm) if a.get(animations.CLIP_PROP)=='Stand')
        animations.assign_action(arm,action)
        bone=arm.pose.bones['Upper']
        for frame,angle in ((1,0.),(30,.8)):
            bone.rotation_mode='XYZ';bone.rotation_euler.z=angle;bone.keyframe_insert('rotation_euler',frame=frame)
        result=bpy.ops.sc2_m3.trackset_members(clip='Stand',name='Turn',
            bone_channels=[dict(name='Upper',location=False,rotation=True,scale=False)])
        self.assertEqual(result,{'FINISHED'})
        doc=self.write(arm)
        self.assert_membership(doc,'Stand','Turn',self.ids(doc,'Upper',{'rotation'}))

    def test_ui_loads_native_and_legacy_members_without_selecting_extra_channels(self):
        from sc2_m3.animation_authoring_ui import SC2M3_OT_trackset_members
        from types import SimpleNamespace
        class Items(list):
            def add(self):
                item=SimpleNamespace();self.append(item);return item
        arm=self.fresh()
        track_sets.configure(arm,'Stand','Move',bone_channels={'Upper':['location']})
        self.write(arm);setup();arm=import_model(self.path)
        op=SimpleNamespace(clip='Stand',name='Move',bones='',channels=Items(),bone_channels=Items())
        SC2M3_OT_trackset_members.load_members(op,arm)
        upper=next(i for i in op.bone_channels if i.name=='Upper')
        self.assertEqual((upper.location,upper.rotation,upper.scale),(True,False,False))
        self.assertEqual(op.bones,'')
        track_sets.configure(arm,'Stand','Legacy',bones=['Lower'])
        op.name='Legacy';SC2M3_OT_trackset_members.load_members(op,arm)
        lower=next(i for i in op.bone_channels if i.name=='Lower')
        self.assertTrue(lower.location and lower.rotation and lower.scale)

    def test_empty_or_absent_components_and_default_mask(self):
        arm=self.fresh();baseline=self.write(arm)
        track_sets.configure(arm,'Stand','Empty',bone_channels={'Upper':[]})
        self.assert_membership(self.write(arm),'Stand','Empty',set())
        track_sets.configure(arm,'Stand','Move',bone_channels={'Upper':['location']})
        track_sets.set_export_default(arm,'Stand',False)
        doc=self.write(arm)
        self.assertEqual(set(self.collections(doc,'Stand')),{'Empty','Move'})
        clip=next(c for c in core_anim.read_clips(doc) if c.name=='Stand')
        self.assertEqual(set(clip.tracks),self.ids(doc,'Upper',{'location'}))
        self.assertEqual(self.payloads(doc,'Walk'),self.payloads(baseline,'Walk'))


if __name__=='__main__':unittest.main()
