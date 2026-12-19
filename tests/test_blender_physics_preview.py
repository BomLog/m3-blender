"""Bullet preview moves proxies without altering authored actions or M3 output."""
import unittest
import bpy
import test_blender_trackset_authoring as base
from sc2_m3.blender import nodes,physics_preview as preview,exporter,event_edit,physics_authoring
from sc2_m3.core import animations


class TestPhysicsPreview(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write

    def test_dynamic_body_falls_and_clear_preserves_export(self):
        arm=self.fresh()
        nodes.add(bpy.context,arm,'physics','Upper',values={'unknown8de065e8':1,'size':(.1,.1,.1)})
        before=exporter.build_document(bpy.context,arm).to_bytes()
        proxies=preview.build(bpy.context,arm,start=1,end=30)
        self.assertEqual(len(proxies),1)
        initial=proxies[0].evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.z
        for frame in range(1,31):bpy.context.scene.frame_set(frame);bpy.context.view_layer.update()
        actual=proxies[0].evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.z
        self.assertLess(actual,initial-.2)
        bpy.context.scene.frame_set(1)
        self.assertEqual(exporter.build_document(bpy.context,arm).to_bytes(),before)
        preview.clear(arm)
        self.assertFalse(any(c.name==preview.CONSTRAINT for b in arm.pose.bones for c in b.constraints))
        self.assertEqual(exporter.build_document(bpy.context,arm).to_bytes(),before)

    def test_dynamic_state_animation_and_ignore_simulate(self):
        arm=self.fresh();body=nodes.add(bpy.context,arm,'physics','Upper')
        doc=exporter.build_document(bpy.context,arm);entry=doc[doc.model.physics_rigidbodies][0]
        self.assertFalse(preview.dynamic(entry,None,100,200))
        self.assertTrue(preview.dynamic(entry,None,200,200))
        entry.flags|=0x100
        self.assertFalse(preview.dynamic(entry,None,200,200))
        entry.unknown8de065e8.default=1
        self.assertTrue(preview.dynamic(entry,None,200,200))
        entry.simulation_type=0
        self.assertFalse(preview.dynamic(entry,None,200,200))

    def test_clear_restores_existing_world_and_removes_new_empty_world(self):
        arm=self.fresh()
        nodes.add(bpy.context,arm,'physics','Upper',values={'unknown8de065e8':1})
        scene=bpy.context.scene
        if scene.rigidbody_world:bpy.ops.rigidbody.world_remove()
        preview.build(bpy.context,arm,start=2,end=8)
        preview.clear(arm)
        self.assertIsNone(scene.rigidbody_world)
        bpy.ops.rigidbody.world_add()
        world=scene.rigidbody_world
        world.point_cache.frame_start=5;world.point_cache.frame_end=170
        world.substeps_per_frame=7
        preview.build(bpy.context,arm,start=2,end=8)
        preview.clear(arm)
        self.assertEqual((world.point_cache.frame_start,world.point_cache.frame_end),(5,170))
        self.assertEqual(world.substeps_per_frame,7)
