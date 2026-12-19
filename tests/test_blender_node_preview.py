"""Visible light/camera animation and projector clipping against mesh surfaces."""
import math
import unittest
import bpy
from mathutils import Matrix,Vector
import test_blender_parameter_animation as base
from sc2_m3.blender import nodes,node_preview as preview,parameter_animation as params,exporter,scene_model


class TestNodePreview(unittest.TestCase):
    setUp=base.TestParameterAnimation.setUp
    action=base.TestParameterAnimation.action
    key=base.TestParameterAnimation.key

    def test_projector_inactive_attack_interruption_and_deterministic_ranges(self):
        from types import SimpleNamespace
        from sc2_m3.core import animations
        obj=nodes.add(bpy.context,self.arm,'projection',self.arm.data.bones[0].name,
            values={'active':0,'lifetime_attack':2.,'lifetime_attack_to':0.,'lifetime_hold':10.,'lifetime_hold_to':0.,
                'lifetime_decay':2.,'lifetime_decay_to':0.,'alpha_init':0.,'alpha_mid':1.})
        doc=exporter.build_document(bpy.context,self.arm);entry=doc.scene_nodes[obj.name]
        self.assertEqual(preview.projection_alpha(entry,None,3000),0.)
        clip=SimpleNamespace(start_ms=0,tracks={entry.active.header.id:animations.TrackKeys('sdu3',[0,1000,2000],[0,1,0],0)})
        self.assertAlmostEqual(preview.projection_alpha(entry,clip,2000),.5)
        self.assertAlmostEqual(preview.projection_alpha(entry,clip,3000),.25)
        self.assertEqual(preview.projection_alpha(entry,clip,4000),0.)
        entry.active.default=1;entry.lifetime_attack=0;entry.lifetime_hold=1;entry.lifetime_hold_to=3
        alpha=preview.projection_alpha(entry,None,2000)
        preview.projection_alpha(entry,None,5000)
        self.assertEqual(preview.projection_alpha(entry,None,2000),alpha)

    def test_static_projector_uses_birth_pose_and_attenuation_plane(self):
        from sc2_m3.core import animations
        obj=nodes.add(bpy.context,self.arm,'projection',self.arm.data.bones[0].name,values={'flags':1})
        action=self.action('Stand');bone=self.arm.pose.bones[0]
        bone.location=(0,0,0);bone.keyframe_insert('location',frame=0)
        bone.location=(10,0,0);bone.keyframe_insert('location',frame=30)
        doc=exporter.build_document(bpy.context,self.arm);entry=doc.scene_nodes[obj.name];clip=animations.read_clips(doc)[0]
        from sc2_m3.blender.spline_dynamics import MatrixTimeline
        timeline=MatrixTimeline(doc,clip,{},0)
        current=timeline.raw(1000)[entry.bone]
        result=preview.projection_world(entry,current,doc,clip,1000)
        initial=timeline.raw(0)[entry.bone]
        self.assertLess((result.translation-initial.translation).length,1e-5)
        entry.flags=0
        self.assertEqual(preview.projection_world(entry,current,doc,clip,1000),current)
        entry.attenuation_distance=2.
        self.assertEqual(preview.projection_depth_alpha(entry,.5,0,2),1.)
        self.assertAlmostEqual(preview.projection_depth_alpha(entry,1.5,0,2),.5)
        self.assertEqual(preview.projection_depth_alpha(entry,2,0,2),0.)

    def test_alive_off_decays_from_transition_and_reactivation_restarts(self):
        from sc2_m3.core import animations
        obj=nodes.add(bpy.context,self.arm,'projection',self.arm.data.bones[0].name,
            values={'alpha_init':1.,'alpha_mid':1.,'alpha_end':0.,'lifetime_hold':10.,'lifetime_hold_to':0.,'lifetime_decay':1.,'lifetime_decay_to':0.})
        prop=params.bind_node(self.arm,obj,'active');self.action('Stand')
        for frame,value in ((0,1),(30,0),(90,1),(120,1)):self.key(prop,frame,value)
        from sc2_m3.blender import scene_model
        for curve in scene_model._curves_of(self.arm.animation_data.action,self.arm.animation_data.action_slot):
            for key in curve.keyframe_points:key.interpolation='CONSTANT'
        doc=exporter.build_document(bpy.context,self.arm);entry=doc.scene_nodes[obj.name];clip=animations.read_clips(doc)[0]
        self.assertAlmostEqual(preview.projection_alpha(entry,clip,1500),.5)
        self.assertEqual(preview.projection_alpha(entry,clip,2500),0.)
        self.assertAlmostEqual(preview.projection_alpha(entry,clip,3100),1.)

    def test_light_camera_preview_uses_current_animated_fields(self):
        bone=self.arm.data.bones[0].name
        camera=nodes.add(bpy.context,self.arm,'camera',bone,values={'fov':60.,'near':.2,'far':70.,'depth_of_field':.7,'focal_depth':6.})
        light=nodes.add(bpy.context,self.arm,'light',bone,values={'shape':2,'falloff':1.,'hotspot':.4})
        prop=params.bind_node(self.arm,light,'intensity');self.action('Stand')
        self.key(prop,0,0.);self.key(prop,30,4.)
        self.arm[preview.ENABLED]=True
        bpy.context.scene.frame_set(0);preview.refresh(self.arm,force=True)
        self.assertEqual(light.data.energy,0.)
        bpy.context.scene.frame_set(30);preview.refresh(self.arm)
        self.assertAlmostEqual(light.data.energy,160.)
        self.assertAlmostEqual(light.data.spot_size,1.)
        self.assertAlmostEqual(light.data.spot_blend,.6)
        self.assertAlmostEqual(camera.data.angle,math.radians(60),places=5)
        self.assertAlmostEqual(camera.data.clip_end,70.)
        self.assertTrue(camera.data.dof.use_dof)
        self.assertAlmostEqual(camera.data.dof.focus_distance,6.)
        self.arm[preview.ENABLED]=False

    def test_projected_surface_clips_uv_and_respects_accept_splats(self):
        projector=nodes.add(bpy.context,self.arm,'projection',self.arm.data.bones[0].name,
            values={'alpha_init':1.,'alpha_mid':1.,'alpha_end':0.,'lifetime_hold':10.,
                    'box_offset_z_bottom':-2.,'box_offset_z_top':2.,
                    'box_offset_x_left':-.5,'box_offset_x_right':.5,
                    'box_offset_y_front':-.5,'box_offset_y_back':.5})
        doc=exporter.build_document(bpy.context,self.arm);entry=doc.scene_nodes[projector.name]
        output=preview.projected_geometry(bpy.context,entry,Matrix.Identity(4),None,0)
        self.assertEqual(output[1],[])
        self.mat['sc2_m3_flags']=0x200000
        verts,faces,uvs,colors=preview.projected_geometry(bpy.context,entry,Matrix.Identity(4),None,0)
        self.assertTrue(faces)
        self.assertTrue(all(-.501<=v[0]<=.501 and -.501<=v[1]<=.501 for v in verts))
        self.assertTrue(all(-1e-6<=u<=1.000001 for uv in uvs for u in uv))
        self.assertTrue(all(c[3]==1. for c in colors))
        self.assertEqual(preview.projection_alpha(entry,None,12000),0.)
        # Perspective clips in homogeneous planes before dividing by depth.
        entry.projection_type=1;entry.field_of_view.default=math.pi/2
        entry.near.default=.1;entry.far.default=3.;entry.aspect_ratio.default=1.
        planes,uv,*_=preview.projection_volume(entry,None,0)
        clipped=preview.clip_polygon([Vector((-3,-1,1)),Vector((3,-1,1)),Vector((0,3,1))],planes)
        self.assertTrue(clipped)
        self.assertTrue(all(-1e-6<=c<=1.000001 for p in clipped for c in uv(p)))
