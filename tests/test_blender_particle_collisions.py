import unittest
import bpy
from mathutils import Matrix,Vector
from sc2_m3.blender import particle_collisions as collisions,particle_preview,native_nodes
import test_blender_particle_forces as force_tests


class TestParticleCollisions(unittest.TestCase):
    setUp=force_tests.TestParticleForces.setUp
    prepare=force_tests.TestParticleForces.prepare

    def ground(self,kind=2):
        bpy.ops.mesh.primitive_plane_add(size=20)
        ground=bpy.context.object
        if kind==2:self.arm[collisions.TERRAIN]=ground.name
        else:
            collection=bpy.data.collections.new('Collision objects')
            bpy.context.scene.collection.children.link(collection)
            collection.objects.link(ground);self.arm[collisions.OBJECTS]=collection.name
        return ground

    def simulation(self,flags=2,bounce=1.,friction=0.,limit=0):
        force,sim,p=self.prepare(strength=0.)
        native_nodes.set_values(self.node,{'world_space':1,'flags':flags,'bounce':bounce,
            'friction':friction,'collide_events_cull':limit})
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30);p=sim.emitters[0].particles[0]
        p.px=p.py=0.;p.pz=1.;p.vx=1.;p.vy=0.;p.vz=-2.
        if p.motion is not None:p.motion.index=-1
        return sim,p

    def test_bounce_friction_and_disabled_flags(self):
        self.ground();sim,p=self.simulation()
        self.assertGreater(p.position(1)[2],.8)
        self.assertGreater(p.velocity(1)[2],1.9)
        x=p.position(1)[0]
        native_nodes.set_values(self.node,{'friction':1.,'bounce':0.})
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30);p=sim.emitters[0].particles[0]
        p.px=p.py=0.;p.pz=1.;p.vx=1.;p.vy=0.;p.vz=-2.
        if p.motion is not None:p.motion.index=-1
        self.assertAlmostEqual(p.position(1)[2],0.,delta=.001)
        self.assertLess(p.position(1)[0],x*.6)
        native_nodes.set_values(self.node,{'flags':0})
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30);p=sim.emitters[0].particles[0]
        p.pz=1.;p.vz=-2.
        self.assertLess(p.position(1)[2],-.9)

    def test_object_gate_culling_and_deterministic_replay(self):
        self.ground(kind=4);sim,p=self.simulation(flags=2)
        self.assertLess(p.position(1)[2],-.9)
        native_nodes.set_values(self.node,{'flags':6,'collide_events_cull':1})
        sim=particle_preview.prepare(self.arm,[]);sim.advance(1/30);p=sim.emitters[0].particles[0]
        p.pz=1.;p.vz=-2.
        if p.motion is not None:p.motion.index=-1
        p.position(1);death=p.death
        self.assertAlmostEqual(death,.5,delta=.01)
        p.position(.1);self.assertGreater(p.death,1.)
        p.position(1);self.assertEqual(p.death,death)
        for _ in range(30):sim.advance(1/30)
        self.assertEqual(sim.particle_count,0)

    def test_surface_edit_refresh_and_invalid_target_preserves_preview(self):
        ground=self.ground();sim,p=self.simulation()
        from sc2_m3.blender.particle_forces import input_signature
        before=input_signature(self.arm);ground.data.vertices[0].co.z+=1
        self.assertNotEqual(input_signature(self.arm),before)
        particle_preview.STATE['input_signature']=input_signature(self.arm)
        self.arm[collisions.TERRAIN]='missing terrain'
        self.assertFalse(particle_preview.refresh_inputs())
        self.assertIs(particle_preview.STATE['simulator'],sim)
        self.assertIn('地形',particle_preview.STATE['error'])

    def test_target_dialog_and_baked_collisions(self):
        ground=self.ground();sim,p=self.simulation()
        bpy.context.view_layer.objects.active=self.arm
        result=bpy.ops.sc2_m3.particle_collision_targets(terrain=ground.name,objects='')
        self.assertEqual(result,{'FINISHED'})
        native_nodes.set_values(self.node,{'emit_type':4,'emit_speed':-2.,'gravity':0.,'bounce':1.,'friction':0.})
        # Start the model above the plane; world-space emission moves toward it.
        from sc2_m3.blender.convert import rot_fix_matrix_transpose
        self.arm.matrix_world=Matrix.Translation((0,0,1))@(self.arm.pose.bones[0].matrix@rot_fix_matrix_transpose).inverted()
        bpy.context.view_layer.update()
        from sc2_m3.blender import particle_bake
        objects=particle_bake.bake_armature(bpy.context,self.arm,duration=1.,bake_ribbons=False)
        self.assertTrue(objects)
        heights=[sum(v.co.z for v in key.data[:6])/6 for key in objects[0].data.shape_keys.key_blocks[1:]]
        self.assertGreater(heights[0],.8)
        self.assertLess(min(heights),.1)
        self.assertGreater(heights[-1],.8)

    def test_squirt_collision_culls_during_first_advance(self):
        self.ground()
        self.prepare(strength=0.)
        native_nodes.set_values(self.node,{'world_space':1,'flags':2,'collide_events_cull':1,
            'emit_type':4,'emit_speed':-2.,'gravity':0.})
        from sc2_m3.blender.convert import rot_fix_matrix_transpose
        self.arm.matrix_world=Matrix.Translation((0,0,.02))@(self.arm.pose.bones[0].matrix@rot_fix_matrix_transpose).inverted()
        bpy.context.view_layer.update()
        sim=particle_preview.prepare(self.arm,[])
        sim.advance(1/30)
        self.assertEqual(sim.particle_count,0)

    def test_moving_surface_hits_stationary_particle_and_replays(self):
        from sc2_m3.blender.scene_model import _curves_of
        ground=self.ground();scene=bpy.context.scene;scene.render.fps=30
        for frame,z in ((0,0.),(30,2.)):
            ground.location.z=z;ground.keyframe_insert('location',frame=frame)
        for curve in _curves_of(ground.animation_data.action,ground.animation_data.action_slot):
            for key in curve.keyframe_points:key.interpolation='LINEAR'
        scene.frame_set(0);sim,p=self.simulation();p.vx=p.vy=p.vz=0.;p.motion.index=-1
        before=scene.frame_current
        at_one=p.position(1.)
        self.assertGreater(at_one[2],2.8);self.assertGreater(p.velocity(1.)[2],3.9)
        p.position(.2);self.assertEqual(p.position(1.),at_one)
        self.assertEqual(scene.frame_current,before)
        original=collisions.signature(self.arm)
        curve=_curves_of(ground.animation_data.action,ground.animation_data.action_slot)[2]
        curve.keyframe_points[-1].co.y=3.
        self.assertNotEqual(collisions.signature(self.arm),original)

