"""Per-control SRIB animation keeps identity across list edits and roundtrips."""
import unittest
from pathlib import Path
import bpy
from blender_support import setup, import_model
import test_blender_spline_authoring as base
from sc2_m3.blender import (spline_authoring as spline, parameter_animation as params,
    exporter, scene_model, m3a_export, track_sets, spline_geometry)
from sc2_m3.core import animations
from sc2_m3.core.document import M3Document


class TestSplineAnimation(unittest.TestCase):
    setUp = base.TestSplineAuthoring.setUp

    def action(self, name='Stand'):
        bpy.context.scene.render.fps=30
        self.arm.animation_data_create()
        self.arm.animation_data.action=bpy.data.actions.new(name)

    def key(self, prop, start, end):
        for frame,value in ((0,start),(30,end)):
            self.arm[prop]=value
            self.arm.keyframe_insert(data_path=f'["{prop}"]',frame=frame)
        for curve in scene_model._curves_of(self.arm.animation_data.action,self.arm.animation_data.action_slot):
            for key in curve.keyframe_points:key.interpolation='LINEAR'

    def document(self):
        exporter.export_m3(bpy.context,self.arm,self.path)
        return M3Document.load(self.path)

    def test_point_identity_survives_reorder_repeated_export_and_rebind(self):
        spline.add(self.obj,velocity=9.)
        first=params.bind_spline(self.arm,self.obj,0,'velocity')
        second=params.bind_spline(self.arm,self.obj,1,'velocity')
        self.action();self.key(first,1.,2.);self.key(second,8.,12.)
        spline.move(self.obj,1,-1)
        self.assertEqual(params.bind_spline(self.arm,self.obj,0,'velocity'),second)
        self.assertIn('控制点 1',params.label(self.arm,params.bindings(self.arm)[second]))
        for _ in range(2):
            doc=self.document();points=doc[doc[doc.model.ribbons][0].spline]
            clip=animations.read_clips(doc)[0]
            self.assertEqual([clip.tracks[p.velocity.header.id].values[-1] for p in points],[12.,2.])
            self.assertNotEqual(points[0].velocity.header.id,points[1].velocity.header.id)

    def test_reimport_reorder_then_bind_restores_original_point_curves(self):
        spline.add(self.obj,velocity=9.)
        first=params.bind_spline(self.arm,self.obj,0,'velocity')
        second=params.bind_spline(self.arm,self.obj,1,'velocity')
        self.action();self.key(first,1.,3.);self.key(second,7.,11.)
        self.document()
        setup();self.arm=import_model(self.path)
        self.obj=next(o for o in self.arm.children if 'sc2_m3_ribbon' in o)
        spline.move(self.obj,1,-1)
        prop=params.bind_spline(self.arm,self.obj,0,'velocity')
        curves=scene_model._curves_of(self.arm.animation_data.action,self.arm.animation_data.action_slot)
        curve=next(c for c in curves if c.data_path==f'["{prop}"]')
        self.assertAlmostEqual(curve.evaluate(30),11.)
        self.key(prop,7.,15.)
        doc=self.document();points=doc[doc[doc.model.ribbons][0].spline];clip=animations.read_clips(doc)[0]
        self.assertEqual([clip.tracks[p.velocity.header.id].values[-1] for p in points],[15.,3.])

    def test_m3a_trackset_and_saved_blend_include_control_animation(self):
        prop=params.bind_spline(self.arm,self.obj,0,'yaw')
        self.action('Bend');self.key(prop,0.,1.)
        track_sets.configure(self.arm,'Bend','Endpoint',parameters=[prop])
        path=str(Path(self.folder.name)/'spline.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path);bpy.ops.wm.open_mainfile(filepath=path)
        self.arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        doc=self.document();point=doc[doc[doc.model.ribbons][0].spline][0]
        self.assertTrue(any(s['name']=='Endpoint' and point.yaw.header.id in [t['anim_id'] for t in s['tracks']]
                            for s in animations.read_track_sets(doc)))
        path=str(Path(self.folder.name)/'spline.m3a')
        m3a_export.export_m3a(bpy.context,self.arm,path)
        clip=animations.read_clips(M3Document.load(path))[0]
        self.assertEqual(clip.tracks[point.yaw.header.id].values[-1],1.)

    def test_remove_point_cleans_its_curves_and_trackset_members_only(self):
        spline.add(self.obj)
        first=params.bind_spline(self.arm,self.obj,0,'velocity')
        second=params.bind_spline(self.arm,self.obj,1,'pitch')
        self.action();self.key(first,1.,2.);self.key(second,0.,1.)
        track_sets.configure(self.arm,'Stand','Endpoint',parameters=[first,second])
        spline.remove(self.obj,0)
        self.assertNotIn(first,params.bindings(self.arm));self.assertNotIn(first,self.arm)
        self.assertIn(second,params.bindings(self.arm))
        self.assertEqual(track_sets.configured(self.arm)['Stand']['Endpoint']['parameters'],[second])
        self.assertFalse(any(c.data_path==f'["{first}"]' for c in
            scene_model._curves_of(self.arm.animation_data.action,self.arm.animation_data.action_slot)))
        self.document()

    def test_copied_nodes_bind_independently_even_for_different_fields(self):
        original=params.bind_spline(self.arm,self.obj,0,'velocity')
        duplicate=self.obj.copy();bpy.context.collection.objects.link(duplicate)
        copied=params.bind_spline(self.arm,duplicate,0,'pitch')
        self.assertNotEqual(self.obj[params.TOKEN],duplicate[params.TOKEN])
        self.action();self.key(original,1.,2.);self.key(copied,0.,1.)
        doc=self.document();ribbons=doc[doc.model.ribbons];clip=animations.read_clips(doc)[0]
        values=[p for ribbon in ribbons for p in doc[ribbon.spline]]
        self.assertEqual(sum(p.velocity.header.id in clip.tracks for p in values),1)
        self.assertEqual(sum(p.pitch.header.id in clip.tracks for p in values),1)

    def test_ui_bind_and_preview_use_control_curve(self):
        spline.update(self.obj,0,offset=(4.,0.,0.),velocity=1.)
        bpy.context.view_layer.objects.active=self.obj
        self.assertEqual(bpy.ops.sc2_m3.spline_parameter_bind(index=0,field='velocity'),{'FINISHED'})
        prop=next(iter(params.bindings(self.arm)))
        self.action();self.key(prop,1.,5.)
        bpy.context.scene.frame_set(0)
        preview=spline_geometry.preview(bpy.context,self.arm,8)[0]
        before=[v.co.copy() for v in preview.data.vertices]
        bpy.context.scene.frame_set(30)
        self.assertGreater(max((a-b.co).length for a,b in zip(before,preview.data.vertices)),.1)

    def test_shared_native_track_is_detached_only_for_edited_point(self):
        spline.add(self.obj)
        prop=params.bind_spline(self.arm,self.obj,0,'velocity')
        self.action();self.key(prop,1.,3.)
        self.document()
        self.action('Other');self.key(prop,4.,6.)
        doc=self.document();points=doc[doc[doc.model.ribbons][0].spline]
        original=points[0].velocity.header.id
        points[1].velocity.header.id=original
        points[1].velocity.header.flags=6
        points[1].velocity.header.interpolation=1
        Path(self.path).write_bytes(doc.to_bytes())
        setup();self.arm=import_model(self.path)
        self.obj=next(o for o in self.arm.children if 'sc2_m3_ribbon' in o)
        prop=params.bind_spline(self.arm,self.obj,0,'velocity')
        from sc2_m3.blender import animations as blender_anim
        for action,slot in blender_anim.model_actions(self.arm):
            if action.get(blender_anim.CLIP_PROP)=='Other':
                for layer in action.layers:
                    for strip in layer.strips:
                        bag=strip.channelbag(slot)
                        for curve in list(bag.fcurves):
                            if curve.data_path==f'["{prop}"]':bag.fcurves.remove(curve)
        self.key(prop,1.,15.)
        for _ in range(2):
            doc=self.document();points=doc[doc[doc.model.ribbons][0].spline]
            clips={c.name:c for c in animations.read_clips(doc)}
            clip=clips['Stand']
            self.assertNotEqual(points[0].velocity.header.id,original)
            self.assertEqual(points[1].velocity.header.id,original)
            self.assertEqual([clip.tracks[p.velocity.header.id].values[-1] for p in points],[15.,3.])
            self.assertEqual([clips['Other'].tracks[p.velocity.header.id].values[-1] for p in points],[6.,6.])

    def test_native_spinecrawler_binding_preserves_other_control_fields(self):
        from blender_support import DATA
        setup();self.arm=import_model(str(DATA/'SpineCrawler.m3'))
        original=M3Document.load(str(DATA/'SpineCrawler.m3'))
        self.obj=next(o for o in self.arm.children if 'sc2_m3_ribbon' in o and spline.controls(o))
        index=self.obj['sc2_m3_ribbon']
        prop=params.bind_spline(self.arm,self.obj,0,'velocity')
        self.obj.name='RenamedSpline'
        doc=self.document()
        before=original[original[original.model.ribbons][index].spline][0]
        after=doc[doc[doc.model.ribbons][index].spline][0]
        for field in ('velocity_base_fac','velocity_end_fac','yaw','pitch'):
            a,b=getattr(before,field),getattr(after,field)
            self.assertEqual(bytes(a.desc.instances_to_bytearray([a])),bytes(b.desc.instances_to_bytearray([b])))
        ids={getattr(before,field).header.id for field in spline.SCALARS if field!='velocity'}
        def tracks(document):
            return {clip.name:{i:(t.frames,t.values) for i,t in clip.tracks.items() if i in ids}
                    for clip in animations.read_clips(document)}
        self.assertEqual(tracks(original),tracks(doc))
        self.assertEqual(params.bind_spline(self.arm,self.obj,0,'velocity'),prop)

    def test_validation_and_last_point_removal_leave_binding_unchanged(self):
        before=spline.controls(self.obj)
        for index,field in ((-1,'velocity'),(10,'yaw'),(0,'gravity')):
            with self.assertRaises(ValueError):params.bind_spline(self.arm,self.obj,index,field)
        with self.assertRaises(ValueError):params.bind_spline(None,self.obj,0,'velocity')
        self.assertEqual(spline.controls(self.obj),before)
        self.assertFalse(params.bindings(self.arm))
        prop=params.bind_spline(self.arm,self.obj,0,'velocity')
        self.action();self.key(prop,1.,2.)
        with self.assertRaises(ValueError):spline.remove(self.obj,0)
        self.assertIn(prop,params.bindings(self.arm))
        self.document()

    def test_new_imported_point_has_no_borrowed_curves_and_all_fields_split_export(self):
        from sc2_m3.blender import split_export
        prop=params.bind_spline(self.arm,self.obj,0,'velocity')
        self.action();self.key(prop,1.,3.);self.document()
        setup();self.arm=import_model(self.path)
        self.obj=next(o for o in self.arm.children if 'sc2_m3_ribbon' in o)
        spline.add(self.obj,velocity=8.)
        point=spline.point_token(self.obj,1)
        spline.move(self.obj,1,-1)
        bpy.context.view_layer.objects.active=self.obj
        bpy.ops.sc2_m3.spline_parameter_bind(index=1,point=point,target_name=self.obj.name,field='velocity')
        prop=next(iter(params.bindings(self.arm)))
        self.assertEqual(self.arm[prop],8.)
        self.assertFalse(any(c.data_path==f'["{prop}"]' for c in
            scene_model._curves_of(self.arm.animation_data.action,self.arm.animation_data.action_slot)))
        for index,field in enumerate(spline.SCALARS):
            prop=params.bind_spline(self.arm,self.obj,0,field)
            self.key(prop,0.,float(index+1))
        path=str(Path(self.folder.name)/'split.m3')
        split_export.export_split(bpy.context,self.arm,'particles',path)
        doc=M3Document.load(path);points=doc[doc[doc.model.ribbons][0].spline]
        clip=animations.read_clips(doc)[0]
        for index,field in enumerate(spline.SCALARS):
            self.assertEqual(clip.tracks[getattr(points[0],field).header.id].values[-1],float(index+1))
        self.assertEqual(clip.tracks[points[1].velocity.header.id].values[-1],3.)


if __name__=='__main__':unittest.main()
