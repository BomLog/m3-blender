"""Mesh emission exports actual regions and samples evaluated red-weighted faces."""
import random
import unittest
import bpy
import test_blender_parameter_animation as base
from sc2_m3.blender import particle_authoring as authored,particle_preview,nodes,scene_model


class TestParticleMesh(unittest.TestCase):
    setUp=base.TestParameterAnimation.setUp
    write=base.TestParameterAnimation.write

    def test_baked_particles_are_not_exported_as_model_regions(self):
        from sc2_m3.blender import particle_bake
        original=scene_model.candidate_meshes(self.arm)
        bpy.ops.mesh.primitive_plane_add()
        baked=bpy.context.object;baked.parent=self.arm
        baked[particle_bake.BAKED_PROP]=True
        self.assertEqual(scene_model.candidate_meshes(self.arm,[baked]),original)
        doc=self.write()
        self.assertNotIn(scene_model.REGION_PROP,baked)
        self.assertEqual(len(scene_model.region_meshes(self.arm)),1)

    def test_regions_red_probability_and_live_mesh_deformation(self):
        mesh=scene_model.candidate_meshes(self.arm)[0]
        # Two separated triangles, one entirely red-black (zero probability).
        mesh.data.clear_geometry();mesh.data.from_pydata([(0,0,0),(2,0,0),(0,2,0),(10,0,0),(12,0,0),(10,2,0)],[],[(0,1,2),(3,4,5)])
        color=mesh.data.color_attributes.new(name='Col',type='FLOAT_COLOR',domain='POINT')
        for i,c in enumerate(color.data):c.color=(1. if i<3 else 0.,0.,0.,1.)
        mesh.data.update();authored.bind_mesh(self.node,mesh)
        self.node[nodes.VALUE_PROP].update({'emit_type':4,'emit_rate':20.,'emit_speed':1.})
        doc=self.write();entry=doc[doc.model.particle_systems][0]
        self.assertEqual(list(doc[entry.emit_shape_regions]),[0]);self.assertEqual(entry.emit_shape,7)
        sample=authored.sampler(self.arm,{0});rng=random.Random(3)
        points=[sample(rng) for _ in range(300)]
        self.assertTrue(all(p[0][0]<2.01 for p in points))
        self.assertAlmostEqual(sum(p[0][0] for p in points)/300,2/3,delta=.1)
        for v in mesh.data.vertices:v.co.z=4
        mesh.data.update();bpy.context.scene.frame_set(2)
        self.assertAlmostEqual(sample(rng)[0][2],4.)
        simulator=particle_preview.prepare(self.arm,[b.name for b in self.arm.data.bones])
        self.addCleanup(particle_preview.stop)
        simulator.advance(.1)
        self.assertTrue(simulator.emitters[0].particles)
        self.assertAlmostEqual(simulator.emitters[0].particles[0].pz,4.)
        for c in color.data:c.color=(0,0,0,1)
        mesh.data.update();bpy.context.scene.frame_set(3)
        self.assertIsNone(sample(rng))
