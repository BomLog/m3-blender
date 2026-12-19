import unittest
import bpy
import test_blender_trackset_authoring as base
from sc2_m3.blender import animations,event_edit,exporter,scene_model,nodes,export_settings
from sc2_m3.core import animations as core_anim


class TestCameraCut(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write

    def test_cut_adds_one_ms_keys_only_to_bound_bone_and_survives_compression(self):
        arm=self.fresh();action=animations.action_for_clip(arm,'Stand')
        for curve in scene_model._curves_of(action):
            curve.keyframe_points[0].interpolation='CONSTANT'
        nodes.add_camera(bpy.context,arm,'Upper')
        event_edit.add(bpy.context,arm,'Stand','Evt_CameraCut',bone_name='Upper',time_ms=1000)
        bpy.context.scene[export_settings.TOLERANCE_PROP]=.1
        for _ in range(2):
            doc=self.write(arm);clip=next(c for c in core_anim.read_clips(doc) if c.name=='Stand')
            bones={core_anim.text_of(doc[b.name]):b for b in doc[doc.model.bones]}
            upper=clip.tracks[bones['Upper'].location.header.id]
            lower=clip.tracks[bones['Lower'].location.header.id]
            self.assertIn(999,upper.frames);self.assertIn(1000,upper.frames)
            self.assertNotIn(999,lower.frames)
            for a,b in zip(upper.values[upper.frames.index(999)],upper.values[0]):self.assertAlmostEqual(a,b,places=4)
            self.assertAlmostEqual(sum((a-b)**2 for a,b in zip(upper.values[-1],upper.values[0]))**.5,1.04**.5,places=4)

    def test_unbound_cut_all_bones_and_deleted_event_does_not_add_keys(self):
        arm=self.fresh()
        event=event_edit.add(bpy.context,arm,'Stand','CameraCut',time_ms=500)
        doc=self.write(arm);clip=next(c for c in core_anim.read_clips(doc) if c.name=='Stand')
        for bone in doc[doc.model.bones]:
            if bone.location.header.id in clip.tracks:self.assertIn(499,clip.tracks[bone.location.header.id].frames)
        event_edit.queue_delete(arm,'CameraCut')
        doc=self.write(arm);clip=next(c for c in core_anim.read_clips(doc) if c.name=='Stand')
        for bone in doc[doc.model.bones]:
            if bone.location.header.id in clip.tracks:self.assertNotIn(499,clip.tracks[bone.location.header.id].frames)

    def test_unbound_cut_samples_independent_camera_motion(self):
        from sc2_m3.blender import effect_transforms
        arm=self.fresh();camera=nodes.add_camera(bpy.context,arm,'Upper')
        effect_transforms.enable(camera)
        action=effect_transforms.bind_action(camera,arm,'Stand')
        for frame,x in ((1,0.),(30,4.)):
            camera.location.x=x;camera.keyframe_insert('location',frame=frame)
        event_edit.add(bpy.context,arm,'Stand','Evt_CameraCut',time_ms=500)
        doc=self.write(arm);clip=next(c for c in core_anim.read_clips(doc) if c.name=='Stand')
        bone=doc[doc.model.bones][doc[doc.model.cameras][0].bone]
        self.assertIn(499,clip.tracks[bone.location.header.id].frames)
