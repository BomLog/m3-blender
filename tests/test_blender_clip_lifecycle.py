"""Clip lifecycle preserves independent scene actions and all native tracks."""
import json
import unittest
from pathlib import Path
import bpy
from blender_support import DATA, import_model, setup
import test_blender_trackset_authoring as base
from sc2_m3.blender import animations, clip_lifecycle as clips, clip_edit, event_edit, track_sets
from sc2_m3.core import animations as core_anim


class TestClipLifecycle(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write
    collections=base.TestTracksetAuthoring.collections
    payloads=base.TestTracksetAuthoring.payloads

    def test_native_duplicate_keeps_all_tracks_and_survives_source_removal(self):
        arm=import_model(DATA/'Marine.m3')
        before=self.write(arm)
        expected=self.payloads(before,'Cover')
        action=animations.action_for_clip(arm,'Cover')
        clips.duplicate(arm,'Cover','Cover Work')
        copied=animations.action_for_clip(arm,'Cover Work')
        self.assertNotEqual(copied,action)
        self.assertNotEqual(copied[animations.ACTION_ID_PROP],action[animations.ACTION_ID_PROP])
        for _ in range(2):
            doc=self.write(arm)
            self.assertEqual(self.payloads(doc,'Cover Work'),expected)
            self.assertEqual(self.payloads(doc,'Cover'),expected)
        clips.remove(arm,'Cover')
        self.assertIn(action.name,bpy.data.actions)
        doc=self.write(arm)
        self.assertNotIn('Cover',[c.name for c in core_anim.read_clips(doc)])
        self.assertEqual(self.payloads(doc,'Cover Work'),expected)
        clip_edit.rename(arm,'Cover Work','Cover New')
        blend=str(Path(self.folder.name)/'clips.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend);bpy.ops.wm.open_mainfile(filepath=blend)
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        self.assertEqual(self.payloads(self.write(arm),'Cover New'),expected)

    def test_copy_pending_events_layout_and_delete_definition_preserves_action(self):
        arm=self.fresh()
        track_sets.configure(arm,'Stand','UpperBody',bone_channels={'Upper':['location']})
        event_edit.add(bpy.context,arm,'Stand','Evt_Copy',payload='keep',time_ms=100)
        before=self.payloads(self.write(arm),'Stand')
        clips.duplicate(arm,'Stand','Stand Work')
        self.assertEqual(track_sets.configured(arm)['Stand'],track_sets.configured(arm)['Stand Work'])
        after=self.payloads(self.write(arm),'Stand Work')
        # New scene event groups receive distinct IDs; times and EVNT payloads
        # must agree while bone/parameter channel identities remain unchanged.
        normalize=lambda values: sorted((0 if row[1]=='sdev' else row[0],)+row[1:] for row in values)
        self.assertEqual(normalize(after),normalize(before))
        original=animations.action_for_clip(arm,'Stand')
        clips.remove(arm,'Stand')
        self.assertIn(original.name,bpy.data.actions)
        self.assertNotIn('Stand',animations.clip_names(arm))
        self.assertEqual({c.name for c in core_anim.read_clips(self.write(arm))},{'Stand Work','Walk'})
        self.assertEqual({o[event_edit.CLIP_PROP] for o in event_edit.events(arm)},{'Stand Work'})

    def test_native_new_empty_clip_can_receive_keys_and_name_reuse(self):
        arm=import_model(DATA/'Marine.m3')
        clips.create(arm,'New Work',0,1000)
        action=animations.action_for_clip(arm,'New Work')
        bone=arm.pose.bones[0]
        for frame,x in ((0,0.),(30,2.)):
            bone.location.x=x;bone.keyframe_insert('location',frame=frame)
        clip=next(c for c in core_anim.read_clips(self.write(arm)) if c.name=='New Work')
        self.assertTrue(clip.tracks)
        clips.remove(arm,'New Work')
        clips.create(arm,'New Work',0,500)
        self.assertNotEqual(animations.action_for_clip(arm,'New Work'),action)
        self.assertEqual(next(c.end_ms for c in core_anim.read_clips(self.write(arm)) if c.name=='New Work'),500)

    def test_invalid_names_do_not_create_or_remove_anything(self):
        arm=self.fresh();before=set(bpy.data.actions.keys())
        for name in ('Walk','','bad\nname'):
            with self.assertRaises(ValueError):clips.duplicate(arm,'Stand',name)
        with self.assertRaises(ValueError):clips.remove(arm,'Missing')
        with self.assertRaises(ValueError):clips.create(arm,'New',100,50)
        self.assertEqual(set(bpy.data.actions.keys()),before)

    def test_native_copy_edit_isolated_and_m3a_split_reimport(self):
        from sc2_m3.blender import m3a_export,split_export,scene_model
        from sc2_m3.core.document import M3Document
        arm=import_model(DATA/'Marine.m3');before=self.payloads(self.write(arm),'Cover')
        self.assertEqual(bpy.ops.sc2_m3.clip_manage(operation='COPY',clip='Cover',name='Cover Work'),{'FINISHED'})
        action=animations.action_for_clip(arm,'Cover Work')
        curve=next(c for c in scene_model._curves_of(action) if c.data_path.endswith('.location'))
        curve.keyframe_points[-1].co.y+=2.
        doc=self.write(arm)
        self.assertEqual(self.payloads(doc,'Cover'),before)
        copied=self.payloads(doc,'Cover Work');self.assertNotEqual(copied,before)
        path=str(Path(self.folder.name)/'copy.m3a')
        m3a_export.export_m3a(bpy.context,arm,path)
        self.assertEqual(self.payloads(M3Document.load(path),'Cover Work'),copied)
        setup();arm=import_model(self.path)
        self.assertEqual(self.payloads(self.write(arm),'Cover Work'),copied)

    def test_multislot_copy_remembers_target_after_switch_and_reload(self):
        arm=self.fresh();source=animations.action_for_clip(arm,'Stand')
        original=next(s for a,s in animations.model_actions(arm) if a==source)
        source.slots.new(id_type='OBJECT',name='Unrelated')
        clone=clips.duplicate(arm,'Stand','Stand Shared')
        animations.assign_action(arm,animations.action_for_clip(arm,'Walk'))
        slot=next(s for a,s in animations.model_actions(arm) if a==clone)
        self.assertEqual(slot.identifier,original.identifier)
        identifier=slot.identifier
        blend=str(Path(self.folder.name)/'slots.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend);bpy.ops.wm.open_mainfile(filepath=blend)
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        clone=animations.action_for_clip(arm,'Stand Shared');animations.assign_action(arm,clone)
        self.assertEqual(arm.animation_data.action_slot.identifier,identifier)
        self.write(arm)

    def test_copy_effect_actions_independent_and_remove_cleans_bindings(self):
        from sc2_m3.blender import nodes,effect_transforms as transforms
        arm=self.fresh();node=nodes.add(bpy.context,arm,'particle','Lower')
        action=transforms.bind_action(node,arm,'Stand')
        for frame,x in ((1,0.),(30,2.)):
            node.location.x=x;node.keyframe_insert('location',frame=frame)
        clips.duplicate(arm,'Stand','Stand Work')
        linked=transforms.actions(node)
        self.assertEqual(set(linked),{'Stand','Stand Work'})
        self.assertNotEqual(linked['Stand'][0],linked['Stand Work'][0])
        doc=self.write(arm)
        index=doc[doc.model.particle_systems][0].bone
        identifier=doc[doc.model.bones][index].location.header.id
        data={c.name:c for c in core_anim.read_clips(doc)}
        self.assertEqual(data['Stand'].tracks[identifier].values,data['Stand Work'].tracks[identifier].values)
        clips.remove(arm,'Stand')
        self.assertEqual(set(transforms.actions(node)),{'Stand Work'})
        self.write(arm)


if __name__=='__main__':unittest.main()
