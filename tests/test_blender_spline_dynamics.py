"""Art Tools chapter 21: endpoint gravity, post-tangent noise and animated RGBA."""
import math
import unittest
from pathlib import Path
import bpy
from mathutils import Matrix, Vector
import test_blender_spline_authoring as base
from sc2_m3.blender import spline_geometry as geometry, spline_authoring, nodes, exporter


class TestSplineDynamics(unittest.TestCase):
    setUp = base.TestSplineAuthoring.setUp

    def doc(self, **values):
        spline_authoring.update(self.obj, 0, offset=(4., 0., 0.), velocity=0.)
        settings = dict(self.obj[nodes.VALUE_PROP])
        settings.update(speed=0., scale=(.1,.2,.4), color_base=(1.,0.,0.,1.),
                        color_mid=(0.,1.,0.,.5), color_tip=(0.,0.,1.,0.),
                        scale_anim_mid=.25, color_anim_mid=.25, alpha_anim_mid=.75)
        settings.update(values)
        self.obj[nodes.VALUE_PROP] = settings
        doc = exporter.build_document(bpy.context, self.arm)
        return doc, doc[doc.model.ribbons][0]

    def test_midpoints_use_length_and_separate_rgb_alpha_positions(self):
        doc, ribbon = self.doc()
        result = geometry.surface(doc, ribbon, {0: Matrix.Identity(4)}, None, 0., 8)
        # Smoothstep Bezier positions are not uniformly spaced in distance.
        i = 2
        center = (Vector(result['vertices'][i*2])+Vector(result['vertices'][i*2+1]))/2
        factor = center.x/4.
        width = (Vector(result['vertices'][i*2])-center).length
        self.assertAlmostEqual(width, .1 + .1*factor/.25, places=5)
        color = result['ring_colors'][i]
        self.assertAlmostEqual(color[1], factor/.25, places=5)
        self.assertAlmostEqual(color[3], 1.+(128/255.-1.)*factor/.75, places=5)

    def test_noise_zero_speed_static_edge_suppression_and_zero_amplitude(self):
        doc, ribbon = self.doc(noise_amplitude=.6, noise_frequency=2., noise_cohesion=0., noise_edge=.5)
        args = (doc, ribbon, {0: Matrix.Identity(4)}, None)
        first = geometry.surface(*args, 0., 16)
        later = geometry.surface(*args, 1000., 16)
        self.assertEqual(first['vertices'], later['vertices'])
        ribbon.noise_amplitude = 0.
        clean = geometry.surface(*args, 0., 16)
        self.assertEqual(first['vertices'][:2], clean['vertices'][:2])
        self.assertNotEqual(first['vertices'][8:], clean['vertices'][8:])
        ribbon.noise_amplitude = .6; ribbon.noise_cohesion = 1.
        self.assertNotEqual(first['vertices'], geometry.surface(*args, 1000., 16)['vertices'])
        # Post-tangent displacement moves both edges by the same vector.
        for i in range(0, len(clean['vertices']), 2):
            a = Vector(first['vertices'][i])-Vector(clean['vertices'][i])
            b = Vector(first['vertices'][i+1])-Vector(clean['vertices'][i+1])
            self.assertLess((a-b).length, 1e-6)

    def test_gravity_moves_endpoints_but_unused_mass_drag_world_flags_do_not(self):
        doc, ribbon = self.doc(gravity=-2.)
        args = (doc, ribbon, {0: Matrix.Identity(4)}, None)
        points = geometry.centerline(*args, 1000., 8)
        self.assertAlmostEqual(points[0].z, -1., places=5)
        self.assertAlmostEqual(points[-1].z, -1., places=5)
        ribbon.mass=100.; ribbon.drag=100.; ribbon.flags=0x6
        self.assertEqual(points, geometry.centerline(*args, 1000., 8))

    def test_unused_hold_smoothing_twist_do_not_change_spline(self):
        doc, ribbon = self.doc()
        args = (doc, ribbon, {0: Matrix.Identity(4)}, None, 0., 8)
        before = geometry.surface(*args)
        ribbon.scale_anim_mid_time=.6; ribbon.color_anim_mid_time=.6
        ribbon.scale_smoothing=3; ribbon.color_smoothing=3
        ribbon.twist.default.x=1.; ribbon.twist.default.y=2.
        self.assertEqual(before, geometry.surface(*args))

    def test_force_masks_range_falloff_and_endpoint_integration(self):
        from sc2_m3.blender import spline_dynamics as dynamics
        doc, ribbon = self.doc(local_forces=1)
        force = nodes.add(bpy.context, self.arm, 'force', 'Main', values={
            'force_type':0, 'channels':1, 'flags':4, 'strength':2.})
        doc = exporter.build_document(bpy.context,self.arm)
        ribbon = doc[doc.model.ribbons][0]; entry=doc[doc.model.forces][0]
        points=geometry.centerline(doc,ribbon,{0:Matrix.Identity(4)},None,1000.,8)
        self.assertAlmostEqual(points[0].z,1.,places=4)
        self.assertAlmostEqual(points[-1].z,1.,places=4)
        ribbon.local_forces=2
        self.assertAlmostEqual(geometry.centerline(doc,ribbon,{0:Matrix.Identity(4)},None,1000.,8)[0].z,0.)
        entry.flags=1; entry.width.default=2.
        self.assertAlmostEqual(dynamics.force_weight(entry,Vector((1.,0.,0.)),None,0.),.5)
        self.assertEqual(dynamics.force_weight(entry,Vector((3.,0.,0.)),None,0.),0.)
        entry.shape=2; entry.height.default=2.; entry.length.default=2.
        self.assertEqual(dynamics.force_weight(entry,Vector((.8,0.,0.)),None,0.),1.)

    def test_force_shapes_damping_vortex_and_world_channel_separation(self):
        from sc2_m3.blender import spline_dynamics as dynamics
        from types import SimpleNamespace as N
        force=N(shape=0, flags=0, force_type=0, width=N(default=2.),
                height=N(default=2.),length=N(default=2.),strength=N(default=2.))
        for shape, inside, outside in ((0,(0,0,-1),(0,0,3)),
                (1,(1,0,1),(1,0,3)),(2,(.5,.5,.5),(1.1,0,0)),
                (3,(0,0,1),(0,0,-1)),(4,(0,0,1),(0,0,-1))):
            force.shape=shape
            self.assertGreater(dynamics.force_weight(force,Vector(inside),None,0.),0.)
            self.assertEqual(dynamics.force_weight(force,Vector(outside),None,0.),0.)
        force.shape=0;force.flags=4;force.force_type=2
        delta=dynamics.force_acceleration(force,Matrix.Identity(4),Vector((1,0,0)),Vector((3,0,0)),None,0.)
        self.assertLess(delta.x,0.)
        force.force_type=3
        delta=dynamics.force_acceleration(force,Matrix.Identity(4),Vector((1,0,0)),Vector(),None,0.)
        self.assertGreater(delta.y,0.)
        self.assertEqual(delta.z,0.)
        force.shape=2
        self.assertEqual(dynamics.force_acceleration(force,Matrix.Identity(4),Vector((1,0,0)),Vector(),None,0.),Vector())
        self.assertTrue(dynamics.matches_channels(1,0,1,True))
        self.assertFalse(dynamics.matches_channels(1,0,1,False))
        self.assertTrue(dynamics.matches_channels(0,1,1<<16,False))
        self.assertFalse(dynamics.matches_channels(1,0,1<<16,True))

    def test_animated_color_bake_is_packed_and_survives_reopen(self):
        from sc2_m3.blender import parameter_animation
        self.doc()
        bpy.context.scene.render.fps=30
        prop=parameter_animation.bind_node(self.arm, self.obj, 'color_base')
        self.arm.animation_data_create()
        self.arm.animation_data.action=bpy.data.actions.new('ColorChange')
        for frame, color in ((0,(1.,0.,0.,1.)), (30,(0.,0.,1.,.25))):
            self.arm[prop]=color
            self.arm.keyframe_insert(data_path=f'["{prop}"]',frame=frame)
        bpy.context.scene.frame_set(0)
        obj=geometry.bake(bpy.context,self.arm,0,30,30,8)[0]
        material=obj.data.materials[0]
        atlas=material.node_tree.nodes['SplineColours'].image
        self.assertTrue(atlas.packed_file)
        width,height=atlas.size
        self.assertEqual(height,2)
        pixels=list(atlas.pixels)
        self.assertEqual(tuple(pixels[:4]),(1.,0.,0.,1.))
        self.assertAlmostEqual(pixels[width*4+3],64/255.,places=5)
        self.assertEqual(tuple(pixels[width*4:width*4+3]),(0.,0.,1.))
        name=material.name
        path=str(Path(self.folder.name)/'colors.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        material=bpy.data.materials[name]
        self.assertEqual(list(material.node_tree.nodes['SplineColours'].image.pixels),pixels)
        for frame, expected in ((0,.25),(29,.25),(30,.75),(0,.25)):
            bpy.context.scene.frame_set(frame)
            self.assertAlmostEqual(material.node_tree.nodes['SplineColourFrame'].inputs['Y'].default_value,expected)

    def test_simulation_settings_operator_exports_and_imported_edits_preserve_source(self):
        from blender_support import import_model, setup
        from sc2_m3.blender import particle_preview
        self.doc()
        bpy.context.view_layer.objects.active=self.obj
        self.assertEqual(bpy.ops.sc2_m3.spline_simulation(noise_amplitude=.25,noise_frequency=2.,
            noise_cohesion=.5,noise_edge=.3,gravity=-2.,local_forces=3,
            color_anim_mid=.3,alpha_anim_mid=.6,scale_anim_mid=.7),{'FINISHED'})
        exporter.export_m3(bpy.context,self.arm,self.path)

        setup(); self.arm=import_model(self.path)
        self.obj=next(o for o in self.arm.children if 'sc2_m3_ribbon' in o)
        bpy.context.view_layer.objects.active=self.obj
        self.assertEqual(bpy.ops.sc2_m3.spline_simulation(noise_amplitude=.75,noise_frequency=2.,
            noise_cohesion=.5,noise_edge=.3,gravity=-2.,local_forces=3,
            color_anim_mid=.3,alpha_anim_mid=.6,scale_anim_mid=.7),{'FINISHED'})
        doc=particle_preview.built_document(self.arm);ribbon=doc[doc.model.ribbons][0]
        self.assertAlmostEqual(ribbon.noise_amplitude,.75)
        self.assertEqual(ribbon.local_forces,3)
        self.assertAlmostEqual(ribbon.color_anim_mid,.3)
        self.assertEqual(len(doc[ribbon.spline]),1)
        exporter.export_m3(bpy.context,self.arm,self.path)

    def test_new_node_settings_have_rna_compatible_integer_masks(self):
        self.doc()
        bpy.context.view_layer.objects.active=self.obj
        settings=spline_authoring.settings(self.obj)
        self.assertIsInstance(settings['local_forces'],int)
        self.assertIsInstance(settings['world_forces'],int)
        self.assertEqual(bpy.ops.sc2_m3.spline_simulation(**settings),{'FINISHED'})

    def test_animated_force_strength_replays_independently_of_sampling_order(self):
        from sc2_m3.core.animations import TrackKeys
        from types import SimpleNamespace as N
        self.doc(local_forces=1)
        nodes.add(bpy.context,self.arm,'force','Main',values={'force_type':0,'channels':1,'flags':4,'strength':0.})
        doc=exporter.build_document(bpy.context,self.arm);ribbon=doc[doc.model.ribbons][0]
        force=doc[doc.model.forces][0];force.strength.header.id=991
        clip=N(start_ms=0.,tracks={991:TrackKeys('sdr3',[0,1000],[0.,6.])})
        args=(doc,ribbon,{0:Matrix.Identity(4)},clip)
        later=geometry.centerline(*args,1000.,8)
        self.assertAlmostEqual(later[0].z,1.,places=3)  # integral of a(t)=6t twice
        geometry.centerline(*args,500.,8)
        self.assertEqual(later,geometry.centerline(*args,1000.,8))

    def test_force_bone_animation_changes_direction_and_strong_damping_stays_finite(self):
        from sc2_m3.core.animations import TrackKeys
        from types import SimpleNamespace as N
        self.doc(local_forces=1,gravity=-2.)
        nodes.add(bpy.context,self.arm,'force','Main',values={
            'force_type':2,'channels':1,'flags':4,'strength':1000.})
        doc=exporter.build_document(bpy.context,self.arm);ribbon=doc[doc.model.ribbons][0]
        result=geometry.centerline(doc,ribbon,{0:Matrix.Identity(4)},None,1000.,8)
        expected=-2./1000.+2.*(1.-math.exp(-1000.))/(1000.**2)
        self.assertAlmostEqual(result[0].z,expected,places=6)
        force=doc[doc.model.forces][0];force.force_type=0;force.strength.default=2.
        ribbon.gravity=0.
        bone=doc[doc.model.bones][0];bone.rotation.header.id=992
        clip=N(start_ms=0.,tracks={992:TrackKeys('sd4q',[0,1000],[(1.,0.,0.,0.),(0.,1.,0.,0.)])})
        # Current force points down at t=1; previous orientations are replayed.
        result=geometry.centerline(doc,ribbon,{0:Matrix.Rotation(math.pi,4,'X')},clip,1000.,8)
        self.assertGreater(result[0].z,0.)
        self.assertGreater(abs(result[0].y),.1)

    def test_cross_model_world_force_is_not_a_local_force(self):
        from sc2_m3.blender import scene_model
        self.doc(world_forces=1)
        bpy.ops.mesh.primitive_cube_add()
        other=scene_model.ensure_armature(bpy.context,[bpy.context.object],name='WindSource')
        scene_model.prepare_archive(other,self.path,list(other.children))
        force=nodes.add(bpy.context,other,'force','Main',values={
            'force_type':0,'channels':1<<16,'flags':4,'strength':2.})
        bpy.context.scene.render.fps=30
        bpy.context.scene.frame_set(30)
        doc, ribbons, names=geometry.context_data(self.arm)
        with_force=geometry.sample(doc,ribbons[0][1],self.arm,names,8,None)
        values=dict(force[nodes.VALUE_PROP]);values['channels']=1;force[nodes.VALUE_PROP]=values
        without_force=geometry.sample(doc,ribbons[0][1],self.arm,names,8,None)
        self.assertGreater((Vector(with_force['vertices'][0])-Vector(without_force['vertices'][0])).length,.9)

    def test_noise_is_in_model_space_and_bake_sampling_step_does_not_change_motion(self):
        doc, ribbon=self.doc(noise_amplitude=.5,noise_frequency=1.,noise_cohesion=.5,gravity=-.5)
        names=geometry.context_data(self.arm)[2]
        bpy.context.scene.frame_set(10)
        original=geometry.sample(doc,ribbon,self.arm,names,8,None)
        self.arm.location=(4.,7.,9.)
        bpy.context.view_layer.update()
        moved=geometry.sample(doc,ribbon,self.arm,names,8,None)
        for a,b in zip(original['vertices'],moved['vertices']):
            self.assertLess((Vector(a)-Vector(b)).length,3e-6)
        first=geometry.bake(bpy.context,self.arm,0,10,1,8)[0]
        second=geometry.bake(bpy.context,self.arm,0,10,5,8)[0]
        for a,b in zip(first.data.shape_keys.key_blocks['f10'].data,second.data.shape_keys.key_blocks['f10'].data):
            self.assertLess((a.co-b.co).length,1e-6)

    def test_vortex_orbits_without_spiral_and_overrides_gravity(self):
        self.doc(local_forces=1,gravity=-100.)
        nodes.add(bpy.context,self.arm,'force','Main',values={
            'force_type':3,'channels':1,'flags':4,'strength':math.pi/2})
        doc=exporter.build_document(bpy.context,self.arm);ribbon=doc[doc.model.ribbons][0]
        result=geometry.centerline(doc,ribbon,{0:Matrix.Identity(4)},None,1000.,8)
        self.assertAlmostEqual(result[-1].length,4.,places=4)
        self.assertLess((result[-1]-Vector((0.,4.,0.))).length,1e-4)

    def test_preview_and_bake_have_same_positions_and_rgba(self):
        self.doc(noise_amplitude=.2,noise_frequency=2.,noise_cohesion=.5,gravity=-1.)
        bpy.context.scene.render.fps=30
        bpy.context.scene.frame_set(15)
        preview=geometry.preview(bpy.context,self.arm,8)[0]
        baked=geometry.bake(bpy.context,self.arm,0,30,15,8)[0]
        geometry.update_preview(bpy.context.scene)
        for a,b in zip(preview.data.vertices,baked.data.shape_keys.key_blocks['f15'].data):
            self.assertLess((a.co-b.co).length,1e-6)
        image=baked.data.materials[0].node_tree.nodes['SplineColours'].image
        width=image.size[0]
        pixels=list(image.pixels)[width*4:width*8]
        ring=2
        for loop,color in zip(preview.data.loops,preview.data.color_attributes['Col'].data):
            start=(loop.vertex_index//ring)*4
            for a,b in zip(color.color,pixels[start:start+4]):
                self.assertAlmostEqual(a,b,places=6)


if __name__ == '__main__': unittest.main()
