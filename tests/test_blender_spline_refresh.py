"""Changes to spline authoring data refresh the cached preview without export loops."""
import unittest
from unittest.mock import patch
import bpy
from mathutils import Vector
import test_blender_spline_geometry as base
from sc2_m3.blender import (spline_geometry as geometry, spline_authoring as controls,
    parameter_animation as params, nodes, exporter, scene_model)


class TestSplineRefresh(unittest.TestCase):
    setUp=base.TestSplineGeometry.setUp
    doc=base.TestSplineGeometry.doc

    def objects(self):return [o for o in self.arm.children if o.get(geometry.PREVIEW)]
    def vertices(self):return [v.co.copy() for v in self.objects()[0].data.vertices]

    def test_static_edit_and_topology_refresh_without_rebuilding_on_playback(self):
        self.doc();geometry.preview(bpy.context,self.arm,8)
        before=self.vertices()
        controls.update(self.obj,0,velocity_end_fac=4.)
        geometry.refresh_previews()
        self.assertGreater(max((a-b).length for a,b in zip(before,self.vertices())),.1)
        controls.add(self.obj,offset=(4.,4.,0.))
        geometry.refresh_previews()
        self.assertEqual(len(self.vertices()),17*2)
        with patch.object(exporter,'build_document',wraps=exporter.build_document) as build:
            for frame in (1,2,3):
                bpy.context.scene.frame_set(frame);geometry.refresh_previews()
            self.assertEqual(build.call_count,0)
        controls.remove(self.obj,1);geometry.refresh_previews()
        self.assertEqual(len(self.vertices()),9*2)
        geometry.clear_preview(self.arm)
        self.assertIsNone(geometry.refresh_previews())
        self.assertFalse(bpy.app.timers.is_registered(geometry.refresh_previews))

    def test_curve_edit_refreshes_same_frame_without_polluting_export(self):
        self.doc();bpy.context.view_layer.objects.active=self.obj
        bpy.ops.sc2_m3.parameter_clip(name='Stand',start=0,end=30)
        prop=params.bind_spline(self.arm,self.obj,0,'velocity_end_fac')
        for frame,value in ((0,1.),(30,2.)):
            self.arm[prop]=value;self.arm.keyframe_insert(data_path=f'["{prop}"]',frame=frame)
        bpy.context.scene.frame_set(30);geometry.preview(bpy.context,self.arm,8)
        before=self.vertices()
        curve=next(c for c in scene_model._curves_of(self.arm.animation_data.action,self.arm.animation_data.action_slot)
                   if c.data_path==f'["{prop}"]')
        curve.keyframe_points[-1].co.y=5.;curve.update()
        source=exporter.build_document(bpy.context,self.arm).to_bytes()
        geometry.refresh_previews()
        self.assertGreater(max((a-b).length for a,b in zip(before,self.vertices())),.1)
        self.assertEqual(bpy.context.scene.frame_current,30)
        self.assertEqual(exporter.build_document(bpy.context,self.arm).to_bytes(),source)

    def test_invalid_edit_keeps_last_valid_preview_and_recovers(self):
        self.doc();geometry.preview(bpy.context,self.arm,8)
        before=self.vertices()
        import json
        items=controls.controls(self.obj);items[0]['bone']='Missing'
        self.obj[controls.CONTROLS]=json.dumps(items)
        geometry.refresh_previews()
        self.assertEqual(self.vertices(),before)
        self.assertIn('骨骼',self.arm.get('sc2_m3_spline_preview_error',''))
        controls.update(self.obj,0,bone='Main',offset=(6.,0.,0.))
        geometry.refresh_previews()
        self.assertNotEqual(self.vertices(),before)
        self.assertNotIn('sc2_m3_spline_preview_error',self.arm)
        bpy.data.objects.remove(self.obj,do_unlink=True)
        geometry.refresh_previews()
        self.assertFalse(self.objects())


if __name__=='__main__':unittest.main()
