"""Attached engine particles must retain clip and world-space placement."""
import unittest
import bpy
from types import SimpleNamespace
from blender_support import setup, import_model, sample
from sc2_m3.blender import animations, archive, particle_bake, reference_sim, particle_preview, importer


class TestThrusterBake(unittest.TestCase):
    def setUp(self):
        setup()

    def test_static_glow_texture_does_not_scroll_without_a_track(self):
        material = particle_bake._material({'name': 'StaticGlow', 'blend': 'ADD'}, '', None)
        mapping = material.node_tree.nodes.new('ShaderNodeMapping')
        material['sc2_m3_mapping'] = mapping.name
        layer = {'uv_offset': (.1, .2), 'uv_tiling': (1, 1),
                 'uv_offset_ref': SimpleNamespace(header=SimpleNamespace(id=123))}
        self.assertFalse(particle_bake._animate_material_uv(
            material, layer, None, [0, 15, 30], 1000, 0, []))
        self.assertAlmostEqual(mapping.inputs['Location'].default_value.x, .1)
        self.assertAlmostEqual(mapping.inputs['Location'].default_value.y, .2)

    def test_sampled_poses_hold_until_next_baked_frame(self):
        mesh = bpy.data.meshes.new('Card')
        mesh.from_pydata([(0,0,0)], [], [])
        obj = bpy.data.objects.new('Card', mesh)
        bpy.context.scene.collection.objects.link(obj)
        obj.shape_key_add(name='basis')
        for frame in (0, 4, 8):
            obj.shape_key_add(name=f'f{frame}')
        particle_bake._animate_shape_keys(obj, [0,4,8])
        for frame in range(9):
            bpy.context.scene.frame_set(frame)
            active = [k.name for k in mesh.shape_keys.key_blocks if k.name != 'basis' and k.value > .5]
            self.assertEqual(active, [f'f{frame//4*4}'])

    def test_baked_uvs_do_not_apply_layer_transform_twice(self):
        arm = bpy.data.objects.new('EmitterRoot', None)
        bpy.context.scene.collection.objects.link(arm)
        group = {'material': {'name': 'OffsetGlow', 'blend': 'ADD'},
                 'texture': '', 'layer': {'uv_offset': (.1, .2),
                                         'uv_tiling': (.5, .5)},
                 'frames': {0: [(0, 0, 0, 0, 1, (1, 1, 1, 1))]}}
        obj = particle_bake._build_mesh(bpy.context, arm,
            bpy.context.scene.collection, group, 1, [0], None, None)
        values = {round(v, 5) for item in obj.data.uv_layers.active.data for v in item.uv}
        self.assertEqual(values, {0.0, 1.0})

    def test_reference_backend_uses_selected_clip(self):
        path = sample('Battlecruiser.m3')
        if path is None or not reference_sim.available():
            self.skipTest('Local reference simulator and Battlecruiser required')
        arm = import_model(path)
        self.assertTrue(animations.assign_clip(arm, 'Walk'))
        sim = reference_sim.ReferenceSimulator(arm, archive.load(arm))
        self.assertEqual(sim._clip.name, 'Walk')
        sim.advance(4 / 30)
        self.assertAlmostEqual(sim.time, sim._simulator.time)
        sim.reset()
        self.assertEqual(sim.time, sim._simulator.time)
        sim.advance(4 / 30)
        self.assertAlmostEqual(sim.time, sim._simulator.time)

    def test_preview_restarts_when_selected_clip_changes(self):
        path = sample('Battlecruiser.m3')
        if path is None:
            self.skipTest('Battlecruiser required')
        arm = import_model(path)
        original = particle_preview.prepare(arm, importer.bone_order(arm))
        try:
            self.assertTrue(animations.assign_clip(arm, 'Walk'))
            particle_preview._tick()
            self.assertEqual(particle_preview.STATE['clip_name'], 'Walk')
            self.assertIsNot(particle_preview.STATE['simulator'], original)
        finally:
            particle_preview.stop()

    def test_reference_particle_has_stable_identity_between_reads(self):
        if not reference_sim.available():
            self.skipTest('Local reference simulator required')
        path = sample('Battlecruiser.m3')
        if path is None:
            self.skipTest('Battlecruiser required')
        arm = import_model(path)
        sim = reference_sim.ReferenceSimulator(arm, archive.load(arm))
        for _ in range(30):
            sim.advance(1 / 30)
        emitter = next(e for e in sim.emitters if e.particles)
        first, second = emitter.particles, emitter.particles
        self.assertTrue(all(hasattr(p, 'identity') for p in first))
        self.assertEqual([p.identity for p in first], [p.identity for p in second])
        self.assertEqual(len({p.identity for p in first}), len(first))

    def test_attached_bake_does_not_move_particles_to_ground(self):
        path = sample('Battlecruiser.m3')
        if path is None:
            self.skipTest('Battlecruiser required')
        arm = import_model(path)
        animations.assign_clip(arm, 'Walk')
        objects = particle_bake.bake_armature(bpy.context, arm, duration=.3,
                                               use_reference=False)
        self.assertTrue(objects)
        self.assertTrue(all(obj.location.length < 1e-6 for obj in objects),
                        'Attached particles must remain at their engine positions')
