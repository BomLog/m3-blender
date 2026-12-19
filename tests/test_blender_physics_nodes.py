# -*- coding: utf-8 -*-
"""Physics shapes and joints created in Blender reach the exported model."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import nodes
from sc2_m3.core.document import M3Document


class TestPhysicsNodes(unittest.TestCase):

    def setUp(self):
        setup()

    def _export(self, armature):
        folder = tempfile.mkdtemp(prefix='sc2m3_physics_')
        out = os.path.join(folder, 'physics.m3')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)
        return M3Document.load(out)

    def test_four_primitive_shapes_and_a_joint(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature
        from sc2_m3.blender.importer import bone_order
        bones=bone_order(armature);bone=bones[0]

        # An empty convex record is invalid collision geometry, not a fifth
        # working shape. Rejection is covered by test_blender_authoring_nodes.
        for shape in range(4):
            nodes.add(bpy.context, armature, 'physics', bones[shape%2],
                      values={'shape': shape, 'mass': 50.0 + shape})
        nodes.add(bpy.context, armature, 'joint', bone,
                  values={'joint_type': 1, 'limit_bool': 1,'bone1':0,'bone2':1})

        doc = self._export(armature)
        model = doc.model
        bodies = doc[model.physics_rigidbodies]
        self.assertEqual(len(bodies), 4)
        shapes = []
        for entry in bodies:
            section = doc[entry.physics_shape]
            shapes.append(section[0].shape)
        self.assertEqual(shapes, [0, 1, 2, 3])
        self.assertAlmostEqual(bodies[0].mass, 50.0, places=3)

        joints = doc[model.physics_joints]
        self.assertEqual(len(joints), 1)
        self.assertEqual(joints[0].joint_type, 1)
        self.assertEqual(joints[0].limit_bool, 1)


if __name__ == '__main__':
    unittest.main()
