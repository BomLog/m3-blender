# -*- coding: utf-8 -*-
"""Baking particles into renderable, animated meshes."""

import unittest

import bpy
from mathutils import Vector

from blender_support import import_model, model_meshes, sample, setup

from sc2_m3.blender import effects, importer, particle_bake, particle_preview


class TestParticleBake(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self, name='PsiStorm.m3'):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present')
        return import_model(path)

    def test_bake_creates_one_mesh_per_material(self):
        armature = self._import()
        objects = particle_bake.bake_armature(bpy.context, armature, step=4, bake_ribbons=True)

        self.assertGreaterEqual(len(objects), 2)
        for obj in objects:
            self.assertTrue(obj.get(particle_bake.BAKED_PROP))
            self.assertEqual(obj.type, 'MESH')
            self.assertIsNotNone(obj.data.materials[0] if obj.data.materials else None)
            self.assertIsNotNone(obj.data.shape_keys)
            self.assertGreater(len(obj.data.shape_keys.key_blocks), 1)

    def test_baked_mesh_moves_between_frames(self):
        armature = self._import()
        objects = particle_bake.bake_armature(bpy.context, armature, step=1)
        self.assertTrue(objects)

        obj = objects[0]
        first, _last = particle_bake._clip_frames(armature)

        def corners(frame):
            bpy.context.scene.frame_set(frame)
            bpy.context.view_layer.update()
            evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            mesh = evaluated.to_mesh()
            values = [tuple(round(value, 4) for value in vertex.co)
                      for vertex in mesh.vertices[:6]]
            evaluated.to_mesh_clear()
            return values

        try:
            start = corners(first + 1)
            later = corners(first + 8)
            self.assertNotEqual(start, later, 'the baked mesh does not animate')
        finally:
            bpy.context.scene.frame_set(first)

    def test_shape_keys_use_constant_interpolation(self):
        armature = self._import()
        objects = particle_bake.bake_armature(bpy.context, armature, step=6)
        self.assertTrue(objects)

        action = objects[0].data.shape_keys.animation_data.action
        slot = objects[0].data.shape_keys.animation_data.action_slot
        bag = action.layers[0].strips[0].channelbag(slot)
        self.assertIsNotNone(bag)
        for fcurve in bag.fcurves:
            for point in fcurve.keyframe_points:
                self.assertEqual(point.interpolation, 'CONSTANT')

    def test_baked_objects_are_not_model_geometry(self):
        armature = self._import()
        before = len(model_meshes(armature))
        particle_bake.bake_armature(bpy.context, armature, step=8, bake_ribbons=True)

        self.assertEqual(len(model_meshes(armature)), before)
        for obj in particle_bake.baked_objects(armature):
            self.assertNotIn('sc2_m3_region', obj)

    def test_model_without_particles_bakes_nothing(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        self.assertEqual(particle_bake.bake_armature(bpy.context, armature), [])

    def test_additive_materials_are_emissive(self):
        """Effect cards emit and fade by luminance so both engines soften edges."""
        armature = self._import()
        objects = particle_bake.bake_armature(bpy.context, armature, step=8, bake_ribbons=True)
        self.assertTrue(objects)

        material = objects[0].data.materials[0]
        names = {node.bl_idname for node in material.node_tree.nodes}
        self.assertIn("ShaderNodeEmission", names)
        self.assertIn("ShaderNodeMixShader", names)
        self.assertIn("ShaderNodeRGBToBW", names)
        self.assertNotIn("ShaderNodeBsdfPrincipled", names)
        self.assertEqual(material.surface_render_method, "BLENDED")

    def test_bake_uses_the_true_m3_size(self):
        """The viewport preview shrinks cards; the bake keeps the real size."""
        from sc2_m3.core import effects as core_effects
        from sc2_m3.core.document import M3Document

        armature = self._import()
        names = importer.bone_order(armature)
        simulator = particle_preview.prepare(armature, names)
        for index, matrix in particle_preview._update_matrices(armature, names).items():
            simulator.set_matrix(index, matrix)
        simulator.preroll(0.5)
        self.assertGreater(simulator.particle_count, 0)

        emitter = simulator.emitters[0]
        particle = emitter.particles[0]
        now = simulator.time
        self.assertGreater(particle.size_raw(now), particle.size(now))
        # M3 size is a (start, mid, end) ramp, so the half extent is size / 2
        self.assertAlmostEqual(particle.size_raw(now), emitter.sizes[0] * 0.5, places=4)
        self.assertGreater(particle.size_raw(now), 0.5)

    def test_oriented_card_types(self):
        """Types 2/3/7/8 rotate the quad instead of facing the camera."""
        from mathutils import Vector
        from sc2_m3.blender import particle_bake

        zero = (0.0, 0.0, 0.0)
        x_axis = Vector((1.0, 0.0, 0.0))
        y_axis = Vector((0.0, 1.0, 0.0))

        right, up, _half_w, _half_l = particle_bake._card_basis(
            None, Vector(zero), 0, 0, (0.0, 0.0, 5.0), 2, 1.0, 1.0)
        # the quad faces the velocity: its normal is right x up
        normal = right.cross(up)
        self.assertAlmostEqual(abs(normal.z), 1.0, places=4)

        right, up, _w, _l = particle_bake._card_basis(
            None, Vector(zero), 0, 0, zero, 7, 1.0, 1.0, x_axis, y_axis)
        self.assertAlmostEqual(right.x, 1.0, places=4)
        self.assertAlmostEqual(up.y, 1.0, places=4)

        right, up, _w, _l = particle_bake._card_basis(
            None, Vector(zero), 0, 0, zero, 3, 1.0, 1.0, x_axis, y_axis)
        # type 3 faces the emitter X axis
        normal = right.cross(up)
        self.assertAlmostEqual(abs(normal.x), 1.0, places=4)

    def test_trail_cards_stretch_with_speed(self):
        from mathutils import Vector
        from sc2_m3.blender import particle_bake

        _right, _up, half_w, half_l = particle_bake._card_basis(
            None, Vector((0.0, 0.0, 0.0)), 0, 0, (0.0, 0.0, 8.0), 1, 1.0, 1.0)
        self.assertAlmostEqual(half_w, 0.5, places=4)
        self.assertAlmostEqual(half_l, 4.0, places=4)

    def test_uv_animation_samples_the_clip(self):
        from sc2_m3.blender import particle_preview

        armature = self._import()
        from sc2_m3.blender import particle_preview as preview_module
        doc = preview_module.built_document(armature)
        clip = preview_module.current_clip(doc, armature)
        from sc2_m3.core import effects as core_effects
        materials = core_effects.effect_material_info(doc)
        layer = materials[0]['layers'][0]

        offset, frame = particle_preview.animated_layer_values(
            layer, 0.5, clip, max(1.0, clip.end_ms - clip.start_ms))
        self.assertEqual(len(offset), 2)
        self.assertTrue(frame is None or isinstance(frame, int))

    def test_ribbons_bake_into_strips(self):
        """RIB_ trails become real geometry, not just placeholder gizmos."""
        armature = self._import()
        objects = particle_bake.bake_armature(bpy.context, armature, step=4, bake_ribbons=True)
        ribbons = [obj for obj in objects if obj.name.startswith("FX_Ribbon")]
        self.assertGreaterEqual(len(ribbons), 8)

        for obj in ribbons:
            self.assertGreater(len(obj.data.vertices), 0)
            self.assertIsNotNone(obj.data.shape_keys)
            self.assertGreater(len(obj.data.shape_keys.key_blocks), 1)
            self.assertTrue(obj.get(particle_bake.BAKED_PROP))
            self.assertEqual(len(obj.data.materials), 1)

    def test_ribbon_strips_move_between_frames(self):
        armature = self._import()
        objects = particle_bake.bake_armature(bpy.context, armature, step=1,
                                              bake_ribbons=True)
        ribbons = [obj for obj in objects if obj.name.startswith("FX_Ribbon")]
        self.assertTrue(ribbons)

        obj = ribbons[0]
        first, _last = particle_bake._clip_frames(armature)

        def corners(frame):
            bpy.context.scene.frame_set(frame)
            bpy.context.view_layer.update()
            evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            mesh = evaluated.to_mesh()
            values = [tuple(round(value, 4) for value in vertex.co)
                      for vertex in mesh.vertices[:6]]
            evaluated.to_mesh_clear()
            return values

        try:
            sample = corners(first + 3)
            # the strip must have real length: a still bone still lays out a trail
            points = [Vector(value) for value in sample]
            span = max((a - b).length for a in points for b in points)
            self.assertGreater(span, 0.01, "the ribbon strip is degenerate")
            self.assertNotEqual(sample, [(0.0, 0.0, 0.0)] * 6)
        finally:
            bpy.context.scene.frame_set(first)

    def test_material_uv_animation_keyframes(self):
        """Flipbook layers get constant-interpolated mapping keyframes."""
        material = bpy.data.materials.new("FX_uv_test")
        if material.node_tree is None:
            material.use_nodes = True
        nodes = material.node_tree.nodes
        texture = nodes.new("ShaderNodeTexImage")
        coordinates = nodes.new("ShaderNodeTexCoord")
        mapping = nodes.new("ShaderNodeMapping")
        material.node_tree.links.new(coordinates.outputs["UV"], mapping.inputs["Vector"])
        material.node_tree.links.new(mapping.outputs["Vector"], texture.inputs["Vector"])
        material["sc2_m3_mapping"] = mapping.name

        layer = {"flipbook_rows": 2, "flipbook_cols": 2,
                 "uv_offset": (0.0, 0.0), "uv_tiling": (1.0, 1.0),
                 "uv_offset_ref": None, "uv_flipbook_ref": None}
        frames = list(range(1, 13))

        animated = particle_bake._animate_material_uv(material, layer, None, frames,
                                                      0.0, 1)
        self.assertTrue(animated)

        animation = material.node_tree.animation_data
        bag = animation.action.layers[0].strips[0].channelbag(animation.action_slot)
        curves = list(bag.fcurves)
        self.assertTrue(curves)
        values = {round(point.co[1], 3)
                  for fcurve in curves for point in fcurve.keyframe_points}
        self.assertGreater(len(values), 1, "the UV mapping never changes")
        for point in curves[0].keyframe_points:
            self.assertEqual(point.interpolation, "CONSTANT")

    def test_only_one_pose_is_active_per_frame(self):
        """Regression: shape keys used to extrapolate backwards, so at frame 0
        every pose was active and the mesh melted into a blend of all frames."""
        armature = self._import()
        objects = particle_bake.bake_armature(bpy.context, armature, step=1)
        obj = [item for item in objects if not item.name.startswith("FX_Ribbon")][0]
        first, last = particle_bake._clip_frames(armature)

        try:
            for frame in (first, first + 1, (first + last) // 2, last):
                bpy.context.scene.frame_set(frame)
                bpy.context.view_layer.update()
                active = [block.name for block in obj.data.shape_keys.key_blocks
                          if block.value > 0.01 and block.name != "basis"]
                self.assertEqual(len(active), 1,
                                 f"frame {frame} has {len(active)} active poses")
        finally:
            bpy.context.scene.frame_set(first)

    def test_clear_removes_the_baked_objects(self):
        armature = self._import()
        particle_bake.bake_armature(bpy.context, armature, step=8, bake_ribbons=True)
        self.assertTrue(particle_bake.baked_objects(armature))

        particle_bake.clear(armature)
        self.assertEqual(particle_bake.baked_objects(armature), [])


if __name__ == '__main__':
    unittest.main()
