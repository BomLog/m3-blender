"""Authoring sets are export masks, not invented SEQS.anim_sets bytes."""
import unittest
from pathlib import Path
import bpy
import test_blender_trackset_authoring as base
from blender_support import DATA,import_model
from sc2_m3.blender import exporter,animations,clip_edit,clip_lifecycle,m3a_export
from sc2_m3.core import animations as core_anim
from sc2_m3.core.document import M3Document


class TestAnimationSets(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    def output(self,arm,name='set.m3'):
        path=str(Path(self.folder.name)/name)
        if name.endswith('.m3a'):m3a_export.export_m3a(bpy.context,arm,path)
        else:exporter.export_m3(bpy.context,arm,path)
        return M3Document.load(path)

    def test_named_masks_copy_invert_and_default_export(self):
        from sc2_m3.blender import animation_sets as sets
        arm=self.fresh();sets.create(arm,'Game');sets.toggle(arm,'Walk')
        self.assertEqual([c.name for c in core_anim.read_clips(self.output(arm))],['Stand'])
        self.assertEqual([c.name for c in core_anim.read_clips(self.output(arm,'set.m3a'))],['Stand'])
        self.assertEqual(set(animations.clip_names(arm)),{'Stand','Walk'})
        sets.create(arm,'Portrait');sets.invert(arm)
        self.assertEqual([c.name for c in core_anim.read_clips(self.output(arm))],['Walk'])
        sets.select(arm,'Game');self.assertFalse(sets.enabled(arm,'Walk'))
        sets.remove(arm,'Game');self.assertEqual(sets.active(arm),sets.DEFAULT)
        self.assertEqual({c.name for c in core_anim.read_clips(self.output(arm))},{'Stand','Walk'})
        with self.assertRaises(ValueError):sets.remove(arm,sets.DEFAULT)

    def test_native_rename_copy_delete_reopen_does_not_lose_hidden_clips(self):
        from sc2_m3.blender import animation_sets as sets
        arm=import_model(DATA/'Marine.m3');total=len(animations.clip_names(arm))
        sets.create(arm,'Subset');sets.toggle(arm,'Cover')
        clip_edit.rename(arm,'Cover','Cover Renamed');self.assertFalse(sets.enabled(arm,'Cover Renamed'))
        clip_lifecycle.duplicate(arm,'Cover Renamed','Cover Copy');self.assertFalse(sets.enabled(arm,'Cover Copy'))
        clip_lifecycle.remove(arm,'Cover Copy');clip_lifecycle.create(arm,'Cover Copy',0,500)
        self.assertTrue(sets.enabled(arm,'Cover Copy'))
        self.assertEqual(len(core_anim.read_clips(self.output(arm))),total)
        path=str(Path(self.folder.name)/'sets.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path);bpy.ops.wm.open_mainfile(filepath=path)
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        self.assertFalse(sets.enabled(arm,'Cover Renamed'))
        sets.select(arm,sets.DEFAULT)
        self.assertEqual(len(core_anim.read_clips(self.output(arm))),total+1)

    def test_timeline_sort_and_ui(self):
        from sc2_m3.blender import animation_sets as sets
        arm=self.fresh();bpy.context.view_layer.objects.active=arm
        bpy.context.scene.frame_start=6;bpy.context.scene.frame_end=42
        animations.assign_clip(arm,'Walk');sets.adopt_range(bpy.context.scene,arm)
        action=animations.action_for_clip(arm,'Walk')
        self.assertEqual((action[animations.CLIP_START_PROP],action[animations.CLIP_END_PROP]),(200,1400))
        arm[sets.TIMELINE]=True
        animations.assign_clip(arm,'Stand')
        self.assertEqual((bpy.context.scene.frame_start,bpy.context.scene.frame_end),(1,30))
        self.assertEqual(sets.ordered(arm,True),['Stand','Walk'])
        self.assertEqual(bpy.ops.sc2_m3.animation_set(operation='CREATE',name='UI set'),{'FINISHED'})
        self.assertEqual(sets.active(arm),'UI set')

    def test_all_disabled_and_split_keep_editable_source_clips(self):
        from sc2_m3.blender import animation_sets as sets,split_export
        arm=self.fresh();sets.create(arm,'Static')
        for name in animations.clip_names(arm):sets.toggle(arm,name)
        for name in ('static.m3','static.m3a'):
            doc=self.output(arm,name)
            self.assertEqual(core_anim.read_clips(doc),[])
            self.assertEqual(len(doc[doc.model.sequence_transformation_collections]),0)
        path=str(Path(self.folder.name)/'particles.m3')
        split_export.export_split(bpy.context,arm,'particles',path)
        self.assertEqual(core_anim.read_clips(M3Document.load(path)),[])
        self.assertEqual(set(animations.clip_names(arm)),{'Stand','Walk'})
        sets.select(arm,sets.DEFAULT)
        self.assertEqual(len(core_anim.read_clips(self.output(arm))),2)
