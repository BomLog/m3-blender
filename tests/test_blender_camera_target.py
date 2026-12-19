"""Target-camera constraints bake into M3 helper rotation tracks."""
import unittest
import bpy
from mathutils import Vector
import test_blender_trackset_authoring as base
from sc2_m3.blender import nodes,exporter,animations,scene_model
from sc2_m3.core import animations as core_anim


class TestCameraTarget(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh

    def test_animated_target_bakes_to_selected_clip_and_export(self):
        from sc2_m3.blender import camera_target
        arm=self.fresh();camera=nodes.add_camera(bpy.context,arm,'Upper')
        for action,slot in animations.model_actions(arm):
            for curve in scene_model._curves_of(action,slot):
                if curve.data_path.endswith('.scale'):
                    for point in curve.keyframe_points:point.co.y=1.;point.interpolation='LINEAR'
                    curve.update()
        target=bpy.data.objects.new('Target',None);bpy.context.collection.objects.link(target)
        target.location=(4,3,2);target.keyframe_insert('location',frame=1)
        target.location=(-3,4,1);target.keyframe_insert('location',frame=10)
        camera_target.bind(camera,target)
        bpy.context.scene.frame_set(1);bpy.context.view_layer.update()
        expected={}
        for frame in (1,5,10):
            bpy.context.scene.frame_set(frame);bpy.context.view_layer.update()
            expected[frame]=camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.to_quaternion()
        clip=arm.animation_data.action.get(animations.CLIP_PROP,arm.animation_data.action.name)
        camera_target.bake(bpy.context,camera,clip,1,10)
        self.assertTrue(all(c.mute for c in camera.constraints))
        for frame,rotation in expected.items():
            bpy.context.scene.frame_set(frame);bpy.context.view_layer.update()
            actual=camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.to_quaternion()
            self.assertLess(actual.rotation_difference(rotation).angle,1e-4)
        doc=exporter.build_document(bpy.context,arm)
        entry=doc[doc.model.cameras][0];bone=doc[doc.model.bones][entry.bone]
        self.assertIn(bone.rotation.header.id,next(c for c in core_anim.read_clips(doc) if c.name==clip).tracks)

    def test_nonuniform_parent_shear_is_rejected_before_writing_keys(self):
        from sc2_m3.blender import camera_target
        arm=self.fresh();camera=nodes.add_camera(bpy.context,arm,'Upper')
        target=bpy.data.objects.new('Target',None);bpy.context.collection.objects.link(target);target.location=(4,3,2)
        constraint=camera_target.bind(camera,target)
        clip=arm.animation_data.action.get(animations.CLIP_PROP,arm.animation_data.action.name)
        with self.assertRaisesRegex(ValueError,'剪切'):camera_target.bake(bpy.context,camera,clip,1,10)
        self.assertFalse(constraint.mute)
        self.assertFalse(camera.animation_data and camera.animation_data.action)
