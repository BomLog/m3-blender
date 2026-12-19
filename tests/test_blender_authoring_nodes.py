# -*- coding: utf-8 -*-
"""Effect and physics authoring parameters survive actual file serialization."""
import tempfile
import unittest
from pathlib import Path

import bpy
from mathutils import Matrix

from blender_support import setup
from sc2_m3.blender import exporter, nodes
from sc2_m3.blender.convert import rot_fix_matrix_transpose
from sc2_m3.core.document import M3Document


class TestAuthoringNodeParameters(unittest.TestCase):
    def setUp(self):
        setup()
        self.folder = tempfile.TemporaryDirectory(prefix='sc2m3_node_values_')
        self.addCleanup(self.folder.cleanup)
        self.path = str(Path(self.folder.name) / 'model.m3')
        bpy.ops.mesh.primitive_cube_add()
        self.assertEqual(bpy.ops.sc2_m3.convert_to_m3(
            filepath=self.path, export_animation=False), {'FINISHED'})
        self.arm = next(obj for obj in bpy.data.objects if obj.type == 'ARMATURE')
        self.bone = self.arm.data.bones[0].name

    def add(self, kind, values):
        return nodes.add(bpy.context, self.arm, kind, self.bone, values=values)

    def write(self):
        exporter.export_m3(bpy.context, self.arm, self.path)
        return M3Document.load(self.path)

    def assert_vec(self, value, expected):
        for actual, wanted in zip((value.x, value.y, value.z), expected):
            self.assertAlmostEqual(actual, wanted, places=5)

    def assert_color(self, value, expected):
        for actual, wanted in zip((value.r, value.g, value.b, value.a), expected):
            self.assertAlmostEqual(actual / 255, wanted, delta=1 / 255)

    def test_particle_shape_size_and_rgba_are_written(self):
        node = self.add('particle', {
            'emit_rate': 20, 'emit_max': 80, 'emit_shape': 1,
            'emit_shape_size': (2, 3, 4), 'size': (1, 2, 3),
            'color_init': (1, .2, .3, .8), 'color_mid': (.5, .6, .7, .4),
            'color_end': (0, 0, 1, 0),
        })
        for _ in range(2):
            doc = self.write()
            particle = doc[doc.model.particle_systems][0]
            self.assertEqual((particle.emit_shape, particle.emit_max), (1, 80))
            self.assert_vec(particle.emit_shape_size.default, (2, 3, 4))
            self.assert_vec(particle.size.default, (1, 2, 3))
            self.assert_color(particle.color_init.default, (1, .2, .3, .8))
            self.assert_color(particle.color_mid.default, (.5, .6, .7, .4))
            self.assert_color(particle.color_end.default, (0, 0, 1, 0))
        node[nodes.VALUE_PROP]['size'] = (3, 2, 1)
        doc = self.write()
        self.assert_vec(doc[doc.model.particle_systems][0].size.default, (3, 2, 1))

    def test_ribbon_scale_color_and_length_are_written(self):
        self.add('ribbon', {'scale': (.5, 1, 2), 'color_base': (.2, .4, .6, .8),
                            'color_tip': (1, 0, 0, 0), 'ribbon_type': 2, 'length': 7})
        for _ in range(2):
            doc = self.write()
            ribbon = doc[doc.model.ribbons][0]
            self.assertEqual(ribbon.ribbon_type, 2)
            self.assertAlmostEqual(ribbon.length.default, 7)
            self.assert_vec(ribbon.scale.default, (.5, 1, 2))
            self.assert_color(ribbon.color_base.default, (.2, .4, .6, .8))
            self.assert_color(ribbon.color_tip.default, (1, 0, 0, 0))

    def test_physics_body_uses_requested_simulation_parameters(self):
        self.add('physics', {'simulation_type': 0, 'mass': 25, 'friction': .35,
                            'bounce': .2, 'damping_linear': .15, 'damping_angular': .25,
                            'gravity_factor': .5, 'flags': 9, 'local_forces': 2,
                            'world_forces': 4})
        for _ in range(2):
            doc = self.write()
            body = doc[doc.model.physics_rigidbodies][0]
            self.assertEqual(body.simulation_type, 0)
            self.assertEqual((body.flags, body.local_forces, body.world_forces), (9, 2, 4))
            for name, expected in (('mass', 25), ('friction', .35), ('bounce', .2),
                                   ('damping_linear', .15), ('damping_angular', .25),
                                   ('gravity_factor', .5)):
                self.assertAlmostEqual(getattr(body, name), expected, places=5)

    def test_physics_primitive_size_and_transform_are_written(self):
        node = self.add('physics', {'shape': 0, 'size': (2, 3, 4)})
        node.location = (7, 8, 9)
        node.rotation_euler = (.2, -.3, .4)
        bpy.context.view_layer.update()
        expected = node.matrix_world.copy()
        for _ in range(2):
            doc = self.write()
            body = doc[doc.model.physics_rigidbodies][0]
            shape = doc[body.physics_shape][0]
            self.assertEqual((shape.size0, shape.size1, shape.size2), (2, 3, 4))
            rows = [getattr(shape.matrix, key) for key in ('x', 'y', 'z', 'w')]
            matrix = Matrix([[getattr(row, key) for key in ('x', 'y', 'z', 'w')]
                             for row in rows]).transposed()
            world = (self.arm.matrix_world @ self.arm.pose.bones[self.bone].matrix
                     @ rot_fix_matrix_transpose @ matrix)
            self.assertLess(max(abs(world[i][j] - expected[i][j])
                                for i in range(4) for j in range(4)), 1e-4)

    def test_empty_convex_shape_is_rejected_without_replacing_file(self):
        self.add('physics', {'shape': 4, 'mass': 25})
        before = Path(self.path).read_bytes()
        with self.assertRaisesRegex((ValueError, exporter.ExportError), 'convex|凸包|几何|网格'):
            self.write()
        self.assertEqual(Path(self.path).read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
