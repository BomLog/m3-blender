"""Spline geometry follows endpoints and can bake without any particle emitters."""
import unittest
import bpy
from mathutils import Matrix, Vector
import test_blender_spline_authoring as base
from sc2_m3.blender import nodes, exporter, scene_model, spline_authoring as controls


class TestSplineGeometry(unittest.TestCase):
    setUp = base.TestSplineAuthoring.setUp

    def doc(self):
        controls.update(self.obj, 0, offset=(4., 0., 0.), velocity=1.)
        values = dict(self.obj[nodes.VALUE_PROP])
        values.update(scale=(.1, .1, .1), speed=1., sides=6, star_ratio=.25)
        self.obj[nodes.VALUE_PROP] = values
        return exporter.build_document(bpy.context, self.arm)

    def test_curve_reaches_endpoints_and_bends_with_direction(self):
        from sc2_m3.blender import spline_geometry as geometry
        doc = self.doc()
        ribbon = doc[doc.model.ribbons][0]
        points = geometry.centerline(doc, ribbon, {0: Matrix.Identity(4)}, None, 0., 8)
        self.assertEqual(tuple(points[0]), (0., 0., 0.))
        self.assertEqual(tuple(points[-1]), (4., 0., 0.))
        self.assertGreater(max(abs(p.z) for p in points[1:-1]), .1)
        controls.add(self.obj, offset=(4., 4., 0.), velocity=1.)
        doc = exporter.build_document(bpy.context, self.arm)
        points = geometry.centerline(doc, doc[doc.model.ribbons][0], {0: Matrix.Identity(4)}, None, 0., 8)
        self.assertEqual(tuple(points[-1]), (4., 4., 0.))
        self.assertEqual(tuple(points[8]), (4., 0., 0.))

    def test_surface_modes_have_finite_uvs_and_correct_radius(self):
        from sc2_m3.blender import spline_geometry as geometry
        doc = self.doc(); ribbon = doc[doc.model.ribbons][0]
        for kind, ring_size in ((0, 2), (1, 2), (2, 6), (3, 12)):
            ribbon.ribbon_type = kind
            result = geometry.surface(doc, ribbon, {0: Matrix.Identity(4)}, None, 0., 8, Vector((0, -10, 5)))
            self.assertEqual(len(result['vertices']), 9*ring_size)
            self.assertEqual(len(result['uvs']), len(result['faces'])*4)
            self.assertTrue(all(0. <= value <= 1. for uv in result['uvs'] for value in uv))
            radii = [Vector(v).length for v in result['vertices'][:ring_size]]
            self.assertAlmostEqual(max(radii), .1, places=5)
            if kind == 3:self.assertAlmostEqual(min(radii), .025, places=5)

    def test_time_based_lifetime_culls_geometry_with_stable_bake_topology(self):
        from sc2_m3.blender import spline_geometry as geometry
        doc=self.doc();ribbon=doc[doc.model.ribbons][0]
        ribbon.cull_method=0;ribbon.lifespan.default=.5
        before=geometry.surface(doc,ribbon,{0:Matrix.Identity(4)},None,100,8)
        after=geometry.surface(doc,ribbon,{0:Matrix.Identity(4)},None,600,8)
        self.assertEqual(before['faces'],after['faces'])
        self.assertTrue(all(c[3]==0 for c in after['ring_colors']))
        self.assertLess(max((Vector(p)-Vector(after['vertices'][0])).length for p in after['vertices']),1e-6)
        ribbon.cull_method=1
        infinite=geometry.surface(doc,ribbon,{0:Matrix.Identity(4)},None,600,8)
        self.assertGreater(max(Vector(p).length for p in infinite['vertices']),3.)

    def test_speed_factors_scale_each_segment_handle_without_moving_anchors(self):
        from sc2_m3.blender import spline_geometry as geometry
        doc=self.doc();ribbon=doc[doc.model.ribbons][0];point=doc[ribbon.spline][0]
        def curve():return geometry.centerline(doc,ribbon,{0:Matrix.Identity(4)},None,0.,4)
        self.assertEqual(point.velocity_base_fac.default,1.)
        self.assertEqual(point.velocity_end_fac.default,1.)
        neutral=curve()
        point.velocity_base_fac.default=0.;point.velocity_end_fac.default=0.
        flat=curve()
        self.assertTrue(all(abs(p.z)<1e-6 for p in flat))
        point.velocity_base_fac.default=2.
        start_only=curve()
        self.assertAlmostEqual(start_only[1].z,2.*3.*.75*.75*.25,places=6)
        point.velocity_base_fac.default=0.;point.velocity_end_fac.default=-2.
        end_only=curve()
        self.assertAlmostEqual(end_only[1].z,2.*3.*.75*.25*.25,places=6)
        for result in (flat,start_only,end_only):
            self.assertEqual(result[0],neutral[0]);self.assertEqual(result[-1],neutral[-1])
        controls.add(self.obj,offset=(4.,4.,0.),velocity=1.)
        doc=exporter.build_document(bpy.context,self.arm);ribbon=doc[doc.model.ribbons][0]
        before=curve();doc[ribbon.spline][1].velocity_base_fac.default=3.
        after=curve()
        self.assertEqual(before[:5],after[:5])
        self.assertNotEqual(before[5:8],after[5:8])

    def test_animated_factors_match_live_preview_and_baked_vertices(self):
        from sc2_m3.blender import spline_geometry as geometry, parameter_animation as params
        from pathlib import Path
        self.doc();bpy.context.scene.render.fps=30
        bpy.context.view_layer.objects.active=self.obj
        bpy.ops.sc2_m3.parameter_clip(name='Stand',start=0,end=30)
        for field,values in (('velocity_base_fac',(0.,3.)),('velocity_end_fac',(2.,0.))):
            prop=params.bind_spline(self.arm,self.obj,0,field)
            for frame,value in zip((0,30),values):
                self.arm[prop]=value;self.arm.keyframe_insert(data_path=f'["{prop}"]',frame=frame)
        bpy.context.scene.frame_set(0)
        preview=geometry.preview(bpy.context,self.arm,8)[0]
        poses={}
        for frame in (0,15,30):
            bpy.context.scene.frame_set(frame)
            poses[frame]=[v.co.copy() for v in preview.data.vertices]
        self.assertGreater(max((a-b).length for a,b in zip(poses[0],poses[30])),.1)
        before=exporter.build_document(bpy.context,self.arm).to_bytes()
        baked=geometry.bake(bpy.context,self.arm,0,30,15,8)[0]
        self.assertEqual(exporter.build_document(bpy.context,self.arm).to_bytes(),before)
        for frame,vertices in poses.items():
            actual=baked.data.shape_keys.key_blocks[f'f{frame}'].data
            self.assertLess(max((a-b.co).length for a,b in zip(vertices,actual)),1e-5)
        blend=str(Path(self.folder.name)/'factors.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend);bpy.ops.wm.open_mainfile(filepath=blend)
        baked=next(o for o in bpy.data.objects if o.get(geometry.GENERATED) and not o.get(geometry.PREVIEW))
        for frame,vertices in poses.items():
            bpy.context.scene.frame_set(frame)
            evaluated=baked.evaluated_get(bpy.context.evaluated_depsgraph_get())
            self.assertLess(max((a-b.co).length for a,b in zip(vertices,evaluated.data.vertices)),1e-5)

    def test_preview_refresh_and_frame_update_do_not_pollute_export(self):
        from sc2_m3.blender import spline_geometry as geometry
        self.doc()
        before = exporter.build_document(bpy.context, self.arm).to_bytes()
        preview = geometry.preview(bpy.context, self.arm, segments=8)
        self.assertEqual(len(preview), 1)
        self.assertNotIn(preview[0], scene_model.candidate_meshes(self.arm))
        original = preview[0].data.vertices[0].co.copy()
        self.arm.pose.bones['Main'].location.x = 2.
        bpy.context.view_layer.update()
        geometry.update_preview(bpy.context.scene)
        self.assertGreater((preview[0].data.vertices[0].co-original).length, 1.)
        self.arm.pose.bones['Main'].location.x = 0.
        bpy.context.view_layer.update()
        self.assertEqual(exporter.build_document(bpy.context, self.arm).to_bytes(), before)
        self.assertEqual(len(geometry.preview(bpy.context, self.arm, segments=8)), 1)
        geometry.clear_preview(self.arm)
        self.assertFalse(any(o.get(geometry.PREVIEW) for o in self.arm.children))

    def test_ribbon_only_bake_has_motion_uvs_and_one_active_shape(self):
        from sc2_m3.blender import spline_geometry as geometry
        self.doc()
        self.arm.animation_data_create()
        action = bpy.data.actions.new('Stand');self.arm.animation_data.action = action
        bone = self.arm.pose.bones['Main']
        for frame, value in ((10, 0.), (12, 2.)):
            bone.location.x = value;bone.keyframe_insert('location', frame=frame)
        bpy.context.scene.frame_set(11)
        baked = geometry.bake(bpy.context, self.arm, start=10, end=12, step=1, segments=8)
        self.assertEqual(bpy.context.scene.frame_current, 11)
        self.assertEqual(len(baked), 1)
        obj=baked[0]
        self.assertNotIn(obj, scene_model.candidate_meshes(self.arm))
        self.assertTrue(obj.data.uv_layers)
        keys=obj.data.shape_keys.key_blocks
        self.assertGreater((keys['f12'].data[0].co-keys['f10'].data[0].co).length, 1.)
        for frame in (10, 11, 12):
            bpy.context.scene.frame_set(frame)
            self.assertEqual(sum(k.value > .99 for k in keys if k.name!='Basis'), 1)

    def test_zero_length_endpoints_do_not_create_nan_and_invalid_range_is_atomic(self):
        from sc2_m3.blender import spline_geometry as geometry
        doc=self.doc();ribbon=doc[doc.model.ribbons][0]
        point=doc[ribbon.spline][0];point.emission_offset.x=0;point.velocity.default=0;ribbon.speed.default=0
        result=geometry.surface(doc,ribbon,{0:Matrix.Identity(4)},None,0.,8,Vector((0,0,0)))
        import math
        self.assertTrue(all(math.isfinite(v) for p in result['vertices'] for v in p))
        before=set(bpy.data.objects.keys())
        with self.assertRaises(ValueError):geometry.bake(bpy.context,self.arm,start=4,end=1)
        with self.assertRaisesRegex(ValueError, '过大'):
            geometry.bake(bpy.context,self.arm,start=0,end=10**12)
        self.assertEqual(set(bpy.data.objects.keys()),before)

    def test_animated_width_speed_and_low_byte_color(self):
        from sc2_m3.blender import spline_geometry as geometry
        from sc2_m3.core.animations import TrackKeys
        from types import SimpleNamespace
        doc = self.doc(); ribbon = doc[doc.model.ribbons][0]
        ribbon.scale.header.id = 91; ribbon.speed.header.id = 92
        for channel in 'rgba':
            setattr(ribbon.color_base.default, channel, 1)
        clip = SimpleNamespace(tracks={
            91: TrackKeys('sd3v', [0, 1000], [(.1, .1, .1), (.5, .5, .5)]),
            92: TrackKeys('sdr3', [0, 1000], [1., 5.])})
        first = geometry.surface(doc, ribbon, {0: Matrix.Identity(4)}, clip, 0, 8)
        last = geometry.surface(doc, ribbon, {0: Matrix.Identity(4)}, clip, 1000, 8)
        self.assertAlmostEqual(first['colors'][0][3], 1/255.)
        self.assertEqual(geometry.rgba((1, 1, 1, 1)), (1/255.,)*4)
        self.assertAlmostEqual(Vector(last['vertices'][0]).length, .5)
        self.assertGreater(max(v[2] for v in last['vertices']), max(v[2] for v in first['vertices']))

    def test_explicit_endpoint_bone_and_object_transform_applied_once(self):
        from sc2_m3.blender import spline_geometry as geometry, effect_transforms
        self.doc()
        effect_transforms.enable(self.obj)
        self.obj.location.x = 2.
        controls.update(self.obj, 0, bone='Main', offset=(4., 0., 0.))
        self.arm.location = (10., 3., 0.)
        self.arm.scale = (2., 2., 2.)
        bpy.context.view_layer.update()
        doc, ribbons, names = geometry.context_data(self.arm)
        result = geometry.sample(doc, ribbons[0][1], self.arm, names, 8, None)
        start = sum((Vector(v) for v in result['vertices'][:2]), Vector())/2
        end = sum((Vector(v) for v in result['vertices'][-2:]), Vector())/2
        self.assertAlmostEqual(start.x, 2., places=5)
        # Main points along Blender +Z. M3 local +X follows that bone axis
        # after the format's 90-degree bone correction.
        self.assertLess((end-Vector((0., 0., 4.))).length, 1e-5)

    def test_operator_bake_survives_reopen_and_preview_can_refresh(self):
        from pathlib import Path
        from sc2_m3.blender import spline_geometry as geometry
        self.doc()
        bpy.context.view_layer.objects.active = self.obj
        self.assertEqual(bpy.ops.sc2_m3.spline_geometry(operation='PREVIEW', segments=8), {'FINISHED'})
        self.assertEqual(bpy.ops.sc2_m3.spline_geometry(operation='BAKE', start=1, end=4, step=2, segments=8), {'FINISHED'})
        path = str(Path(self.folder.name)/'geometry.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        baked = next(o for o in bpy.data.objects if o.get(geometry.GENERATED) and not o.get(geometry.PREVIEW))
        self.assertEqual(set(baked.data.shape_keys.key_blocks.keys()), {'Basis', 'f1', 'f3', 'f4'})
        self.assertEqual(len(geometry._previews), 0)
        self.assertEqual(bpy.ops.sc2_m3.spline_geometry(operation='PREVIEW', segments=8), {'FINISHED'})
        self.assertEqual(bpy.ops.sc2_m3.spline_geometry(operation='CLEAR'), {'FINISHED'})
        self.assertFalse(any(o.get(geometry.PREVIEW) for o in bpy.data.objects))
        self.assertIn(baked.name, bpy.data.objects)

    def test_ordinary_ribbon_baker_does_not_make_fake_spline_trail(self):
        from sc2_m3.blender import particle_bake
        from sc2_m3.core import effects
        doc = self.doc()
        result = particle_bake._bake_ribbons(bpy.context, self.arm, bpy.context.collection,
            doc, effects.read_ribbons(doc), {0: [(0,0,0), (1,0,0)]}, [0,1], {}, '', Vector(), None)
        self.assertEqual(result, [])

    def test_combined_baker_routes_splines_without_particles_and_can_clear(self):
        from sc2_m3.blender import particle_bake, spline_geometry
        self.doc()
        objects = particle_bake.bake_armature(bpy.context, self.arm, step=2, duration=.2, bake_ribbons=True)
        self.assertEqual(len(objects), 1)
        self.assertTrue(objects[0].get(spline_geometry.GENERATED))
        self.assertTrue(objects[0].get(particle_bake.BAKED_PROP))
        self.assertGreater(len(objects[0].data.shape_keys.key_blocks), 2)
        particle_bake.clear(self.arm)
        self.assertFalse(any(o.get(spline_geometry.GENERATED) for o in self.arm.children))


if __name__=='__main__':unittest.main()
