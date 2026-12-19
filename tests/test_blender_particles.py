# -*- coding: utf-8 -*-
"""Particle preview plumbing (the drawing itself needs a real GPU context)."""

import math
import unittest
from pathlib import Path

import bpy
from mathutils import Matrix

from blender_support import import_model, sample, setup

from sc2_m3.blender import effects, importer, particle_preview


def perspective(fov, aspect, near, far):
    """mathutils has no perspective helper."""
    factor = 1.0 / math.tan(fov / 2.0)
    return Matrix((
        (factor / aspect, 0.0, 0.0, 0.0),
        (0.0, factor, 0.0, 0.0),
        (0.0, 0.0, (far + near) / (near - far), (2.0 * far * near) / (near - far)),
        (0.0, 0.0, -1.0, 0.0),
    ))


PSISTORM = Path(__file__).resolve().parent / 'data' / 'PsiStorm.m3'


class TestReferenceBackend(unittest.TestCase):
    """The viewer's own simulator can drive the preview."""

    def setUp(self):
        import bpy
        from sc2_m3.blender import reference_sim

        if not reference_sim.available():
            self.skipTest('viewer sources not available')

    def test_reference_backend_spawns_particles(self):
        import bpy
        from sc2_m3.blender import importer, reference_sim

        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        particle_preview.stop()
        getattr(bpy.ops.sc2_m3, 'import')(
            filepath=str(PSISTORM))
        armature = next(o for o in bpy.data.objects if o.type == 'ARMATURE')

        raw = None
        from sc2_m3.blender import archive
        raw = archive.load(armature)
        simulator = reference_sim.ReferenceSimulator(armature, raw)
        self.assertGreater(len(simulator.emitters), 0)

        for _ in range(20):
            simulator.advance(1.0 / 30.0)

        self.assertGreater(simulator.particle_count, 0)
        points, colors, sizes = simulator.positions()
        self.assertGreater(len(points), 0)
        self.assertEqual(len(points), len(colors))
        self.assertEqual(len(points), len(sizes))
        self.assertGreater(max(sizes), 0.0)


class TestParticlePreviewSetup(unittest.TestCase):

    def setUp(self):
        setup()
        particle_preview.stop()

    def tearDown(self):
        particle_preview.stop()

    def _import(self, name='PsiStorm.m3'):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present')
        return import_model(path)

    def test_simulator_is_built_from_the_archived_model(self):
        armature = self._import()
        simulator = particle_preview.prepare(armature, importer.bone_order(armature))

        self.assertIsNotNone(simulator)
        self.assertEqual(len(simulator.emitters), 7)
        self.assertTrue(any(emitter.spawn_rate > 0 for emitter in simulator.emitters))

    def test_model_without_particles_returns_none(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        self.assertIsNone(particle_preview.prepare(armature,
                                                   importer.bone_order(armature)))

    def test_bone_matrices_are_supplied(self):
        armature = self._import()
        names = importer.bone_order(armature)
        simulator = particle_preview.prepare(armature, names)
        matrices = particle_preview._update_matrices(armature, names)

        self.assertEqual(len(matrices), len(names))
        self.assertEqual(len(matrices[0]), 4)
        self.assertEqual(len(matrices[0][0]), 4)

        for index, matrix in matrices.items():
            simulator.set_matrix(index, matrix)
        simulator.advance(1.0 / 30.0)
        self.assertGreaterEqual(simulator.particle_count, 0)

    def test_status_and_stop_are_safe(self):
        status = particle_preview.status()
        self.assertIn('running', status)
        self.assertFalse(status['running'])
        particle_preview.stop()  # stopping twice must not raise
        self.assertFalse(particle_preview.is_running())

    def test_billboards_are_built_for_each_particle(self):
        from mathutils import Matrix
        from sc2_m3.blender import particle_preview as preview

        positions, colors = preview._billboards(
            [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)],
            [(1.0, 0.0, 0.0, 1.0), (0.0, 1.0, 0.0, 1.0)],
            [0.5, 0.25],
            Matrix.Identity(4))

        self.assertEqual(len(positions), 12)   # two triangles per particle
        self.assertEqual(len(colors), 12)
        size = (positions[1][0] ** 2 + positions[1][1] ** 2 + positions[1][2] ** 2) ** 0.5
        self.assertGreater(size, 0.0)

    def test_emitters_bind_their_m3_material(self):
        armature = self._import()
        simulator = particle_preview.prepare(armature, importer.bone_order(armature))

        emitters = simulator.emitters
        self.assertEqual(emitters[0].material_name, "trail rings")
        self.assertEqual(emitters[0].blend, "ADD")
        self.assertIn("LightningBlue4x2.dds", emitters[0].texture_path)

        used = {emitter.texture_path for emitter in emitters}
        self.assertGreaterEqual(len(used), 3, "emitters should use several textures")

    def test_blend_states_are_valid_gpu_names(self):
        valid = {"NONE", "ALPHA", "ALPHA_PREMULT", "ADDITIVE", "ADDITIVE_PREMULT",
                 "MULTIPLY", "SUBTRACT", "INVERT"}
        for name, state in particle_preview.BLEND_STATES.items():
            self.assertIn(state, valid, name)

    def test_layer_uv_transforms(self):
        flipbook = {"flipbook_rows": 2, "flipbook_cols": 2}
        first = particle_preview._layer_uvs(flipbook, 0.0)
        second = particle_preview._layer_uvs(flipbook, 0.1)  # 20 fps -> frame 2
        self.assertEqual(first[0], (0.0, 0.0))
        self.assertEqual(first[1], (0.5, 0.0))
        self.assertEqual(second[0], (0.0, 0.5))

        tiled = particle_preview._layer_uvs(
            {"uv_offset": (0.25, 0.5), "uv_tiling": (2.0, 2.0)}, 0.0)
        self.assertEqual(tiled[0], (0.25, 0.5))
        self.assertEqual(tiled[1], (2.25, 0.5))

    def test_layer_modes(self):
        self.assertEqual(particle_preview._layer_mode(None), 0)
        self.assertEqual(particle_preview._layer_mode({"slot": "emis1"}), 1)
        self.assertEqual(particle_preview._layer_mode({"slot": "diff", "add": True}), 1)
        self.assertEqual(particle_preview._layer_mode({"slot": "diff", "multiply": True}), 2)

    def test_emitters_expose_their_layers(self):
        armature = self._import()
        simulator = particle_preview.prepare(armature, importer.bone_order(armature))
        layer_counts = [len(emitter.layers) for emitter in simulator.emitters]
        self.assertEqual(min(layer_counts), 1)
        self.assertGreaterEqual(max(layer_counts), 2)

    def test_fallback_uses_the_gpu_view_matrix(self):
        """draw() without arguments takes the matrices from the GPU stack.

        Regression: the fallback used to invert the model-view matrix, which put
        every particle off screen.
        """
        import gpu

        armature = self._import()
        bpy.context.view_layer.update()
        names = importer.bone_order(armature)
        simulator = particle_preview.prepare(armature, names)
        particle_preview.STATE["bone_names"] = names
        for index, matrix in particle_preview._update_matrices(armature, names).items():
            simulator.set_matrix(index, matrix)
        simulator.preroll(1.0)
        self.assertGreater(simulator.particle_count, 0)
        particle_preview.STATE["armature"] = armature
        particle_preview.STATE["simulator"] = simulator

        try:
            camera_data = bpy.data.cameras.new("dummy camera")
            camera = bpy.data.objects.new("dummy camera", camera_data)
            bpy.context.scene.collection.objects.link(camera)
            camera.location = (3.0, -3.0, 2.0)
            bpy.context.scene.camera = camera
            bpy.context.scene.render.engine = "BLENDER_EEVEE"
            bpy.context.scene.render.resolution_x = 32
            bpy.context.scene.render.resolution_y = 32
            bpy.ops.render.render()
        except RuntimeError as error:
            self.skipTest(f"no GPU context: {error}")

        points = simulator.positions()[0]
        centre = [sum(axis) / len(points) for axis in zip(*points)]
        view = Matrix.Translation((0.0, 0.0, -2.2)) @ Matrix.Translation(
            tuple(-value for value in centre))
        projection = perspective(1.0, 1.0, 0.1, 100.0)

        offscreen = gpu.types.GPUOffScreen(256, 256)
        try:
            with offscreen.bind():
                frame_buffer = gpu.state.active_framebuffer_get()
                frame_buffer.clear(color=(0.0, 0.0, 0.0, 1.0))
                gpu.state.viewport_set(0, 0, 256, 256)
                gpu.matrix.push()
                try:
                    gpu.matrix.load_matrix(view)
                    gpu.matrix.load_projection_matrix(projection)
                    particle_preview.draw()
                finally:
                    gpu.matrix.pop()
                rows = frame_buffer.read_color(0, 0, 256, 256, 4, 0, "FLOAT").to_list()
        finally:
            offscreen.free()

        self.assertEqual(particle_preview.status()["error"], "")
        lit = sum(1 for row in rows for pixel in row
                  if pixel[0] > 0.05 or pixel[1] > 0.05 or pixel[2] > 0.05)
        self.assertGreater(lit, 50, "the fallback matrices put the particles off screen")

    def test_start_prerolls_and_hides_gizmos(self):
        armature = self._import()
        names = importer.bone_order(armature)

        count = particle_preview.start(bpy.context, armature, names)
        try:
            self.assertGreater(count, 0, "the preview should start already filled")
            self.assertTrue(particle_preview.is_running())
            hidden = [obj for obj in effects.all_objects(armature) if obj.hide_viewport]
            self.assertGreater(len(hidden), 0, "placeholder gizmos should be hidden")
        finally:
            particle_preview.stop()

        self.assertFalse(particle_preview.is_running())
        visible = [obj for obj in effects.all_objects(armature) if not obj.hide_viewport]
        self.assertEqual(len(visible), 18, "the gizmos should come back on stop")

    def test_shader_descriptor_is_valid(self):
        """Building the descriptor needs no GPU; only compiling it does."""
        info = particle_preview._create_info()
        self.assertIsNotNone(info)
        self.assertIn('mvp', particle_preview.VERTEX_SHADER)
        self.assertIn('v_color', particle_preview.FRAGMENT_SHADER)

    def test_draw_puts_pixels_on_screen(self):
        """End to end: simulate, draw into an offscreen buffer, expect light."""
        import gpu
        from mathutils import Matrix

        armature = self._import()
        bpy.context.view_layer.update()
        names = importer.bone_order(armature)
        simulator = particle_preview.prepare(armature, names)
        for index, matrix in particle_preview._update_matrices(armature, names).items():
            simulator.set_matrix(index, matrix)
        simulator.preroll(1.0)
        self.assertGreater(simulator.particle_count, 0)

        # offscreen drawing needs an initialised GPU context
        try:
            camera_data = bpy.data.cameras.new('dummy camera')
            camera = bpy.data.objects.new('dummy camera', camera_data)
            bpy.context.scene.collection.objects.link(camera)
            camera.location = (3.0, -3.0, 2.0)
            bpy.context.scene.camera = camera
            bpy.context.scene.render.engine = 'BLENDER_EEVEE'
            bpy.context.scene.render.resolution_x = 32
            bpy.context.scene.render.resolution_y = 32
            bpy.ops.render.render()
        except RuntimeError as error:
            self.skipTest(f'no GPU context: {error}')

        points = simulator.positions()[0]
        centre = [sum(axis) / len(points) for axis in zip(*points)]
        view = Matrix.Translation((0.0, 0.0, -3.0)) @ Matrix.Translation(
            tuple(-value for value in centre))
        projection = perspective(1.0, 1.0, 0.1, 100.0)

        offscreen = gpu.types.GPUOffScreen(256, 256)
        try:
            with offscreen.bind():
                frame_buffer = gpu.state.active_framebuffer_get()
                frame_buffer.clear(color=(0.0, 0.0, 0.0, 1.0))
                gpu.state.viewport_set(0, 0, 256, 256)
                particle_preview.draw(view, projection)
                rows = frame_buffer.read_color(0, 0, 256, 256, 4, 0, 'FLOAT').to_list()
        finally:
            offscreen.free()

        self.assertEqual(particle_preview.status()['error'], '')
        lit = sum(1 for row in rows for pixel in row
                  if pixel[0] > 0.05 or pixel[1] > 0.05 or pixel[2] > 0.05)
        self.assertGreater(lit, 50, 'the particles were not drawn at all')

    def test_operator_is_registered(self):
        self.assertTrue(hasattr(bpy.ops.sc2_m3, 'particle_preview'))


if __name__ == '__main__':
    unittest.main()
