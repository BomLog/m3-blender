"""SC2Force must affect ordinary particles in preview and baked samples."""
import math
import unittest
from unittest.mock import patch
import bpy
from mathutils import Matrix,Vector
import test_blender_parameter_animation as base
from sc2_m3.blender import nodes,exporter,particle_preview,native_nodes
from sc2_m3.core import particle_sim


class TestParticleForces(unittest.TestCase):
    setUp=base.TestParameterAnimation.setUp

    def prepare(self,kind=0,strength=2.,channels=1,**particle):
        native_nodes.set_values(self.node,dict(emit_rate=0.,emit_count=1,emit_speed=0.,
            lifespan=5.,mass=1.,gravity=0.,drag=0.,local_forces=1,**particle))
        force=nodes.add(bpy.context,self.arm,'force',self.arm.data.bones[0].name,
            values={'force_type':kind,'channels':channels,'flags':4,'strength':strength})
        bpy.context.scene.frame_set(0)
        sim=particle_preview.prepare(self.arm,[])
        for index,matrix in particle_preview._update_matrices(self.arm,particle_preview.STATE['bone_names']).items():
            sim.set_matrix(index,matrix)
        sim.advance(1/30)
        return force,sim,sim.emitters[0].particles[0]

    def test_directional_mass_masks_and_reset(self):
        force,sim,p=self.prepare()
        axis=Matrix(sim.emitters[0].matrix).to_3x3()@Vector((0,0,1))
        origin=Vector(p.position(0));delta=Vector(p.position(1))-origin
        k=.01;expected=2*(1/k-(1-math.exp(-k))/(k*k))
        self.assertAlmostEqual(delta.dot(axis.normalized()),expected,places=4)
        original=p.position(1);sim.reset();sim.advance(1/30)
        self.assertEqual(sim.emitters[0].particles[0].position(1),original)
        native_nodes.set_values(self.node,{'mass':2.})
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30)
        self.assertLess((Vector(sim.emitters[0].particles[0].position(1))-origin).length,delta.length*.51)
        native_nodes.set_values(self.node,{'local_forces':2})
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30)
        self.assertLess((Vector(sim.emitters[0].particles[0].position(1))-origin).length,1e-6)

    def test_reference_backend_is_bypassed_only_for_matching_forces(self):
        with patch.dict('os.environ',{'SC2M3_BACKEND':'reference'}):
            force,sim,p=self.prepare()
            self.assertIsInstance(sim,particle_sim.Simulator)
            self.assertEqual(particle_preview.STATE['backend'],'builtin')

    def test_arbitrary_sample_order_damping_and_radius(self):
        force,sim,p=self.prepare(kind=2,strength=2.,emit_type=4)
        p.vx=2.;p.vy=p.vz=0.
        at_one=p.position(1);self.assertLess(Vector(p.velocity(1)).length,.3)
        p.position(.3);self.assertEqual(p.position(1),at_one)
        self.assertAlmostEqual(Vector(p.position(1)).length,2*(1-math.exp(-2.01))/2.01,places=4)

    def test_vortex_orbits_without_radial_drift_and_box_is_ignored(self):
        force,sim,p=self.prepare(kind=3,strength=math.pi/2)
        p.px=1.;p.py=p.pz=0.
        frame=Matrix(sim.emitters[0].matrix)
        initial=frame.inverted()@Vector(p.position(0))
        self.assertAlmostEqual(initial.x,1.,places=4)
        at_one=frame.inverted()@Vector(p.position(1))
        self.assertAlmostEqual(at_one.length,1.,places=4)
        self.assertAlmostEqual(at_one.x,0.,places=4)
        self.assertAlmostEqual(at_one.y,1.,places=4)
        native_nodes.set_values(force,{'shape':2})
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30);p=sim.emitters[0].particles[0]
        p.px=1.;p.py=p.pz=0.
        self.assertEqual(p.position(1),p.position(0))

    def test_radial_range_falloff_and_animated_strength(self):
        force,sim,p=self.prepare(kind=1)
        p.px=1.;p.py=p.pz=0.
        frame=Matrix(sim.emitters[0].matrix)
        self.assertGreater((frame.inverted()@Vector(p.position(1))).x,1.9)
        native_nodes.set_values(force,{'flags':0,'width':.5})
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30);p=sim.emitters[0].particles[0]
        p.px=1.;p.py=p.pz=0.
        self.assertEqual(p.position(1),p.position(0))
        # A directional field rising linearly 0 -> 6 produces near t^3 displacement.
        native_nodes.set_values(force,{'force_type':0,'flags':4,'strength':0.})
        from sc2_m3.blender import parameter_animation,scene_model
        prop=parameter_animation.bind_node(self.arm,force,'strength')
        self.arm.animation_data_create();self.arm.animation_data.action=bpy.data.actions.new('ForceRamp')
        for f,value in ((0,0.),(30,6.)):
            self.arm[prop]=value;self.arm.keyframe_insert(data_path=f'["{prop}"]',frame=f)
        for curve in scene_model._curves_of(self.arm.animation_data.action,self.arm.animation_data.action_slot):
            for point in curve.keyframe_points:point.interpolation='LINEAR'
        bpy.context.scene.frame_set(0)
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30);p=sim.emitters[0].particles[0]
        self.assertAlmostEqual(Vector(p.position(1)).length,1.,delta=.01)

    def test_external_world_channels_and_edit_signature(self):
        force,sim,p=self.prepare(strength=0.)
        from sc2_m3.blender import scene_model,particle_forces
        bpy.ops.mesh.primitive_cube_add();mesh=bpy.context.object
        other=scene_model.ensure_armature(bpy.context,[mesh]);scene_model.prepare_archive(other,'external.m3',[mesh])
        external=nodes.add(bpy.context,other,'force',other.data.bones[0].name,
            values={'force_type':0,'channels':1,'flags':4,'strength':2.})
        native_nodes.set_values(self.node,{'local_forces':1,'world_forces':1})
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30)
        self.assertLess(Vector(sim.emitters[0].particles[0].position(1)).length,1e-6)
        previous=particle_forces.input_signature(self.arm)
        native_nodes.set_values(external,{'channels':1<<16})
        self.assertNotEqual(particle_forces.input_signature(self.arm),previous)
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30)
        self.assertAlmostEqual(Vector(sim.emitters[0].particles[0].position(1)).length,.996675,places=4)
        native_nodes.set_values(self.node,{'world_forces':2})
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30)
        self.assertLess(Vector(sim.emitters[0].particles[0].position(1)).length,1e-6)

    def test_baked_vertices_match_preview_and_export_stays_unchanged(self):
        from sc2_m3.blender import particle_bake
        force,sim,p=self.prepare()
        before=exporter.build_document(bpy.context,self.arm).to_bytes()
        objects=particle_bake.bake_armature(bpy.context,self.arm,duration=1.,step=1,bake_ribbons=False)
        self.assertEqual(len(objects),1)
        vertices=objects[0].data.shape_keys.key_blocks[-1].data
        center=sum((v.co for v in vertices[:6]),Vector())/6
        expected=Vector(p.position(31/30))
        self.assertLess((center-expected).length,1e-4)
        self.assertEqual(exporter.build_document(bpy.context,self.arm).to_bytes(),before)
