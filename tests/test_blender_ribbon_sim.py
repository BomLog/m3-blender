"""RIB_ history must follow births, not a straight line attached to the head."""
import math
import unittest
import bpy
from mathutils import Matrix,Vector
import test_blender_spline_authoring as base
from sc2_m3.blender import exporter,nodes
from sc2_m3.core.ribbon_sim import Trail


class TestRibbonSimulation(unittest.TestCase):
    setUp=base.TestSplineAuthoring.setUp

    def ribbon(self):
        obj=nodes.add(bpy.context,self.arm,'ribbon','Main',values={})
        doc=exporter.build_document(bpy.context,self.arm)
        r=doc[doc.model.ribbons][-1]
        r.active.default=1;r.speed.default=0.;r.lifespan.default=2.
        r.divisions=10;r.cull_method=0;r.additional_flags=8
        r.scale.default.x=r.scale.default.y=r.scale.default.z=.2
        r.color_base.default.r=255;r.color_base.default.g=0;r.color_base.default.a=255
        r.color_mid.default.r=0;r.color_mid.default.g=255;r.color_mid.default.a=128
        r.color_tip.default.r=0;r.color_tip.default.g=0;r.color_tip.default.a=0
        r.color_anim_mid=r.alpha_anim_mid=.5
        return doc,r

    def test_birth_history_world_local_rewind_and_frame_independence(self):
        doc,r=self.ribbon()
        matrix=lambda t:Matrix.Translation((t,t*t,0))
        trail=Trail(r,matrix_at=matrix)
        rows=trail.at(1.)
        self.assertAlmostEqual(rows[-1]['position'][0],0.)
        self.assertAlmostEqual(rows[6]['position'][1],.25)
        self.assertGreater(rows[6]['color'][1],0.)
        for t in (.1,.2,.6,1.):actual=trail.at(t)
        self.assertEqual(rows,actual)
        r.additional_flags=0
        rows=Trail(r,matrix_at=matrix).at(1.)
        self.assertTrue(all(math.dist(row['position'],(1,1,0))<1e-6 for row in rows))

    def test_lifetime_length_secondary_cull_active_zero_width(self):
        doc,r=self.ribbon();matrix=lambda t:Matrix.Translation((t,0,0))
        r.lifespan.default=.25
        self.assertEqual(len(Trail(r,matrix_at=matrix).at(1.)),4)
        r.cull_method=1;r.length.default=.35
        rows=Trail(r,matrix_at=matrix).at(1.)
        self.assertAlmostEqual(rows[-1]['position'][0],.65,places=5)
        r.flags|=0x1000
        self.assertGreater(Trail(r,matrix_at=matrix).at(1.)[-1]['position'][0],.7)
        r.active.default=0
        self.assertEqual(Trail(r).at(1.),[])
        r.active.default=1;r.scale.default.x=r.scale.default.y=r.scale.default.z=0.
        self.assertTrue(all(row['width']==0 for row in Trail(r).at(.2)))

    def test_gravity_and_parent_velocity_are_applied_per_birth(self):
        doc,r=self.ribbon();r.gravity=-2.
        rows=Trail(r).at(1.)
        self.assertAlmostEqual(rows[-1]['position'][2],-.996675,places=4)
        r.gravity=0.;r.flags|=0x10;r.parent_velocity.default=1.
        rows=Trail(r,matrix_at=lambda t:Matrix.Translation((t,0,0))).at(1.)
        self.assertGreater(rows[-2]['position'][0],.99)

    def test_force_masks_and_collision_use_shared_dynamics(self):
        from sc2_m3.blender import particle_forces,particle_collisions
        nodes.add(bpy.context,self.arm,'force','Main',values={'force_type':0,'channels':1,'flags':4,'strength':2.})
        doc,r=self.ribbon();r.local_forces=1
        trail=Trail(r);particle_forces.Environment(self.arm,doc,None,[r]).configure(trail)
        self.assertGreater(Vector(trail.at(1.)[-1]['position']).length,.9)
        r.local_forces=2
        trail=Trail(r);particle_forces.Environment(self.arm,doc,None,[r]).configure(trail)
        self.assertLess(Vector(trail.at(1.)[-1]['position']).length,1e-5)
        bpy.ops.mesh.primitive_plane_add(size=20)
        self.arm[particle_collisions.TERRAIN]=bpy.context.object.name
        r.flags=2;r.gravity=-4.;r.bounce=1.
        trail=Trail(r,matrix_at=lambda t:Matrix.Translation((0,0,1)))
        particle_forces.Environment(self.arm,doc,None,[r]).configure(trail)
        rows=trail.at(1.)
        self.assertGreater(rows[-1]['position'][2],.5)
        self.assertTrue(all(row['position'][2]>=0 for row in rows))

    def test_prepump_and_speed_overlay_are_deterministic(self):
        doc,r=self.ribbon();r.speed.default=2.;r.flags|=0x800
        trail=Trail(r);rows=trail.at(0.)
        self.assertGreater(math.dist(rows[0]['position'],rows[-1]['position']),3.)
        trail.at(1.);self.assertEqual(trail.at(0.),rows)
        r.flags=0;r.length_var_shape=1;r.length_var_amplitude.default=2.;r.length_var_frequency.default=1.
        trail=Trail(r);trail.at(.5)
        speeds=[math.sqrt(p.vx*p.vx+p.vy*p.vy+p.vz*p.vz) for p in trail.emitter.particles]
        self.assertGreater(max(speeds),3.8);self.assertAlmostEqual(speeds[0],2.,places=5)

    def test_geometry_modes_have_fixed_topology_and_animated_rgba(self):
        from sc2_m3.blender import ribbon_geometry as geometry
        doc,r=self.ribbon();trail=Trail(r,matrix_at=lambda t:Matrix.Translation((t,t*t,0)))
        for kind,ring in ((0,2),(1,2),(2,6),(3,12)):
            r.ribbon_type=kind;r.sides=6
            a=geometry.surface(trail.at(.2),r,16);b=geometry.surface(trail.at(1.),r,16)
            self.assertEqual(len(b['vertices']),17*ring)
            self.assertEqual(a['faces'],b['faces'])
            self.assertNotEqual(a['ring_colors'],b['ring_colors'])
            self.assertTrue(all(math.isfinite(v) for p in b['vertices'] for v in p))

    def test_preview_bake_reopen_and_export_isolation(self):
        from pathlib import Path
        from sc2_m3.blender import ribbon_geometry as geometry,scene_model,parameter_animation,native_nodes
        doc,r=self.ribbon()
        obj=next(o for o in self.arm.children if o.get(nodes.NODE_PROP)=='ribbon')
        native_nodes.set_values(obj,{'active':1,'speed':0.,'lifespan':2.,'divisions':10.,'cull_method':0,
            'additional_flags':8,'scale':(.2,.1,0.),'color_base':(1.,0.,0.,1.),'color_tip':(0.,1.,0.,0.)})
        bpy.context.view_layer.objects.active=obj
        bpy.ops.sc2_m3.parameter_clip(name='Stand',start=0,end=30)
        bone=self.arm.pose.bones['Main']
        for frame,x,y in ((0,0.,0.),(15,.5,.25),(30,1.,1.)):
            bone.location=(x,y,0);bone.keyframe_insert('location',frame=frame)
        bpy.context.scene.render.fps=30;bpy.context.scene.frame_set(0)
        before=exporter.build_document(bpy.context,self.arm).to_bytes()
        obj_preview=geometry.preview(bpy.context,self.arm,16)[0];poses={}
        for frame in (0,15,30):
            bpy.context.scene.frame_set(frame);geometry.update(bpy.context.scene)
            poses[frame]=[v.co.copy() for v in obj_preview.data.vertices]
        self.assertGreater(max((a-b).length for a,b in zip(poses[0],poses[30])),.5)
        baked=geometry.bake(bpy.context,self.arm,0,30,15,16)[0]
        for frame,points in poses.items():
            self.assertLess(max((p-v.co).length for p,v in zip(points,baked.data.shape_keys.key_blocks[f'f{frame}'].data)),1e-5)
        bpy.context.scene.frame_set(0)
        self.assertEqual(exporter.build_document(bpy.context,self.arm).to_bytes(),before)
        atlas=baked.data.materials[0].node_tree.nodes['SplineColours'].image
        self.assertEqual(tuple(atlas.size),(17,3));self.assertIsNotNone(atlas.packed_file)
        geometry.clear(self.arm)
        path=str(Path(self.folder.name)/'ribbon.blend');name=baked.name
        bpy.ops.wm.save_as_mainfile(filepath=path);bpy.ops.wm.open_mainfile(filepath=path)
        baked=bpy.data.objects[name]
        for frame,points in poses.items():
            bpy.context.scene.frame_set(frame);evaluated=baked.evaluated_get(bpy.context.evaluated_depsgraph_get())
            self.assertLess(max((p-v.co).length for p,v in zip(points,evaluated.data.vertices)),1e-5)
