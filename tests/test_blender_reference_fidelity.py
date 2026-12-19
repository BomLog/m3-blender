"""Reference particles must preserve the viewer's shader inputs."""
import unittest
from types import SimpleNamespace
import bpy
from mathutils import Matrix,Vector
from blender_support import setup
from sc2_m3.blender import reference_sim, particle_preview, particle_bake

class TestReferenceFidelity(unittest.TestCase):
    def setUp(self):
        setup()
        if not reference_sim.available():
            self.skipTest('Local reference viewer required')
        _,self.module=reference_sim._import_viewer()

    def particle(self):
        system=SimpleNamespace(acceleration=(0,0,0),drag=.01,world_space=False,
            mid_times=(.5,.5,.25,.5),hold_times=(0,0,0,0),
            size_interp=0,color_interp=0,rotation_interp=0,instance_type=0)
        packed=self.module._PARTICLE.pack(0,0,0,0, 1,0,0,1,
            2,2,2,1, 0,1,2,0,
            1,0,0,0, 0,1,0,1, 0,0,1,0,
            1,0,0,1, 0,1,0,0)
        matrix=Matrix.Rotation(1.57079632679,4,'Z')@Matrix.Scale(2,4)
        flat=[matrix[r][c] for c in range(4) for r in range(4)]
        return reference_sim.ReferenceParticle(packed,system,self.module,flat)

    def test_colour_ramps_use_packed_keys_and_independent_alpha_midpoint(self):
        p=self.particle()
        for actual,expected in zip(p.color(.25),(.5,.5,0,1)):
            self.assertAlmostEqual(actual,expected,places=5)

    def test_velocity_has_drag_and_emitter_world_transform(self):
        import math
        p=self.particle()
        expected=(0,2*math.exp(-.01*.25),0)
        for actual,wanted in zip(p.velocity(.25),expected):
            self.assertAlmostEqual(actual,wanted,places=5)

    def test_billboard_uses_authored_rotation_and_bone_scale(self):
        p=self.particle()
        right,up,half=p.billboard(.25,Vector((1,0,0)),Vector((0,1,0)))
        import math
        self.assertAlmostEqual(half,2)
        self.assertAlmostEqual(right.x,math.cos(.5),places=5)
        self.assertAlmostEqual(right.y,-math.sin(.5),places=5)
        self.assertAlmostEqual(right.dot(up),0,places=5)

    def test_preview_axes_follow_world_to_camera_rows(self):
        import math
        p = self.particle()
        emitter = SimpleNamespace(_emitter=SimpleNamespace(system=p._system),
                                  layers=[], particles=[p])
        view = Matrix.Rotation(math.pi / 2, 4, 'Z')
        positions, colours, _, _ = particle_preview._reference_quads(emitter, .25, view)
        right = (Vector(positions[1]) - Vector(positions[0])) / 4
        self.assertAlmostEqual(right.x, -math.sin(.5), places=5)
        self.assertAlmostEqual(right.y, -math.cos(.5), places=5)
        self.assertAlmostEqual(colours[0][3], 1)

    def test_baked_slot_colour_changes_after_save_and_reopen(self):
        import tempfile
        from pathlib import Path
        arm = bpy.data.objects.new('ColourRoot', None)
        bpy.context.scene.collection.objects.link(arm)
        group = {'reference': True, 'texture': '', 'material': {
                    'name': 'AnimatedColour', 'blend': 'ALPHAA'},
                 'frames': {0: [(0, 0, 0, 0, 1, (1, 0, 0, 1))],
                            4: [(0, 0, 0, 0, 1, (0, 1, 0, .25))],
                            8: [(0, 0, 0, 0, 1, (0, 0, 1, .75))]}}
        obj = particle_bake._build_mesh(bpy.context, arm, bpy.context.scene.collection,
            group, 1, [0, 4, 8], None, None, brightness=1)
        name = obj.name
        with tempfile.TemporaryDirectory() as folder:
            filename = str(Path(folder) / 'colour.blend')
            bpy.ops.wm.save_as_mainfile(filepath=filename)
            bpy.ops.wm.open_mainfile(filepath=filename)
            mat = bpy.data.objects[name].data.materials[0]
            sample = mat.node_tree.nodes['ParticleColours']
            self.assertIsNotNone(sample.image.packed_file)
            pixels = list(sample.image.pixels)
            self.assertEqual(pixels, [1,0,0,1, 0,1,0,.25, 0,0,1,.75])
            row = next(n for n in mat.node_tree.nodes if n.bl_idname == 'ShaderNodeCombineXYZ')
            for frame, expected in ((0, .5/3), (3, .5/3), (4, 1.5/3), (8, 2.5/3)):
                bpy.context.scene.frame_set(frame)
                self.assertAlmostEqual(row.inputs['Y'].default_value, expected)

    def test_reference_bake_preserves_the_camera_used_for_billboards(self):
        from unittest.mock import patch
        from blender_support import import_model, sample
        from sc2_m3.blender import animations
        path = sample('Battlecruiser.m3')
        if path is None:
            self.skipTest('Battlecruiser required')
        arm = import_model(path)
        animations.assign_clip(arm, 'Walk')
        bpy.ops.object.camera_add(location=(7, 8, 4), rotation=(.8, 0, 2))
        camera = bpy.context.object
        bpy.context.scene.camera = camera
        with patch.object(reference_sim, 'enabled', return_value=True):
            objects = particle_bake.bake_armature(bpy.context, arm, duration=.2,
                                                 use_reference=True)
        self.assertTrue(objects)
        self.assertEqual(bpy.context.scene.camera, camera)

    def test_reference_shader_vertices_and_ubo_offscreen_draw(self):
        from unittest.mock import patch
        import gpu
        from blender_support import import_model, sample
        from test_blender_particles import perspective
        from sc2_m3.blender import importer, reference_shader

        p = self.particle()
        verts = reference_shader.build_vertices([p], 0.25)
        for name, kind in reference_shader.ATTRIBUTES:
            self.assertEqual(len(verts[name]), 6, name)
            expected_width = 2 if kind == 'VEC2' else 4
            self.assertEqual(len(verts[name][0]), expected_width, name)

        path = sample('PsiStorm.m3')
        if path is None:
            self.skipTest('PsiStorm.m3 required')
        particle_preview.stop()
        arm = import_model(path)
        bpy.context.view_layer.update()
        names = importer.bone_order(arm)
        with patch.object(reference_sim, 'enabled', return_value=True):
            sim = particle_preview.prepare(arm, names)
        self.assertEqual(particle_preview.STATE.get('backend'), 'reference')
        for index, matrix in particle_preview._update_matrices(arm, names).items():
            sim.set_matrix(index, matrix)
        sim.preroll(1.0)
        self.assertGreater(sim.particle_count, 0)

        try:
            cam_data = bpy.data.cameras.new('ubo_test_cam')
            cam = bpy.data.objects.new('ubo_test_cam', cam_data)
            bpy.context.scene.collection.objects.link(cam)
            cam.location = (3.0, -3.0, 2.0)
            bpy.context.scene.camera = cam
            bpy.context.scene.render.engine = 'BLENDER_EEVEE'
            bpy.context.scene.render.resolution_x = 32
            bpy.context.scene.render.resolution_y = 32
            bpy.ops.render.render()
        except RuntimeError as error:
            self.skipTest(f'no GPU context: {error}')

        points = sim.positions()[0]
        centre = [sum(axis) / len(points) for axis in zip(*points)]
        view = Matrix.Translation((0.0, 0.0, -3.5)) @ Matrix.Translation(
            tuple(-value for value in centre))
        proj = perspective(1.0, 1.0, 0.1, 100.0)

        reference_shader.clear()
        particle_preview.STATE['error'] = ''
        offscreen = gpu.types.GPUOffScreen(256, 256)
        try:
            with offscreen.bind():
                fb = gpu.state.active_framebuffer_get()
                fb.clear(color=(0.0, 0.0, 0.0, 1.0))
                gpu.state.viewport_set(0, 0, 256, 256)
                particle_preview._draw_reference(sim, view, proj)
                rows = fb.read_color(0, 0, 256, 256, 4, 0, 'FLOAT').to_list()
        finally:
            offscreen.free()
            particle_preview.stop()

        self.assertEqual(particle_preview.status()['error'], '')
        lit = sum(1 for row in rows for px in row
                  if px[0] > 0.05 or px[1] > 0.05 or px[2] > 0.05)
        self.assertGreater(lit, 50, 'reference UBO shader drew no visible particles')
