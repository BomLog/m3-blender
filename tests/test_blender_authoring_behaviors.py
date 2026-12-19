"""Aiming helpers must write game behavior, not just viewport constraints."""
import tempfile
import unittest
from pathlib import Path

import bpy

from blender_support import setup
from sc2_m3.blender import behaviour_rig, exporter
from sc2_m3.core import behaviors
from sc2_m3.core.document import M3Document


class TestAuthoredBehaviors(unittest.TestCase):
    def setUp(self):
        setup()
        self.folder = tempfile.TemporaryDirectory(prefix='sc2m3_behaviors_')
        self.addCleanup(self.folder.cleanup)
        self.path = str(Path(self.folder.name) / 'model.m3')
        bpy.ops.mesh.primitive_cube_add()
        self.assertEqual(bpy.ops.sc2_m3.convert_to_m3(
            filepath=self.path, export_animation=False), {'FINISHED'})
        self.arm = next(obj for obj in bpy.data.objects if obj.type == 'ARMATURE')
        self.bone = self.arm.data.bones[0].name

    def write(self):
        exporter.export_m3(bpy.context, self.arm, self.path)
        return M3Document.load(self.path)

    def assert_behavior(self, doc, name):
        records = behaviors.read_turrets(doc)
        self.assertEqual([record['name'] for record in records], [name])
        self.assertEqual(len(records[0]['parts']), 1)
        parts = doc[doc.model.turret_parts]
        self.assertEqual(len(parts), 1)
        index = records[0]['parts'][0]
        self.assertLess(index, len(parts))
        self.assertEqual(parts[index].bone, 0)
        self.assertEqual(behaviors.read_turret_parts(doc)[index]['bone_name'], self.bone)
        return parts[index]

    def test_turret_exports_linked_game_records_repeatedly(self):
        target = behaviour_rig.setup_turret(bpy.context, self.arm, self.bone)
        self.assertIsNotNone(target)
        for _ in range(2):
            self.assert_behavior(self.write(), 'Turret_Behavior')
        self.assertEqual(len(self.arm.pose.bones[self.bone].constraints), 2)

    def test_lookat_exports_head_and_keeps_preview_constraints(self):
        target = behaviour_rig.setup_lookat(bpy.context, self.arm, self.bone)
        self.assertIsNotNone(target)
        for _ in range(2):
            self.assert_behavior(self.write(), 'Head')
            constraints = self.arm.pose.bones[self.bone].constraints
            self.assertEqual(sorted(item.type for item in constraints), ['LIMIT_ROTATION', 'TRACK_TO'])
            self.assertEqual(next(item for item in constraints if item.type == 'TRACK_TO').target, target)

    def test_custom_behavior_name_and_limits_are_written(self):
        behaviour_rig.setup_turret(bpy.context, self.arm, self.bone,
                                   behavior_name='Turret_Custom')
        values = self.arm['sc2_m3_turret_behaviors']['Turret_Custom']
        values['yaw_min'], values['yaw_max'] = -.7, .8
        values['pitch_min'], values['pitch_max'] = -.2, .4
        values['yaw_limited'], values['pitch_limited'] = True, True
        for _ in range(2):
            part = self.assert_behavior(self.write(), 'Turret_Custom')
            self.assertTrue(part.yaw_flags & 2)
            self.assertTrue(part.pitch_flags & 2)
            for name, expected in (('yaw_min', -.7), ('yaw_max', .8),
                                   ('pitch_min', -.2), ('pitch_max', .4)):
                self.assertAlmostEqual(getattr(part, name), expected, places=5)

    def test_part_weights_axes_and_native_management(self):
        from mathutils import Matrix
        from blender_support import setup,import_model
        behaviour_rig.configure(self.arm,'Turret_Custom',[self.bone])
        matrix=Matrix.Rotation(.4,4,'Z')
        behaviour_rig.set_part(self.arm,'Turret_Custom',self.bone,{'yaw_weight':.3,'pitch_weight':.8,
            'forward':[v for row in matrix for v in row]})
        for _ in range(2):
            part=self.assert_behavior(self.write(),'Turret_Custom')
            self.assertAlmostEqual(part.yaw_weight,.3,places=6)
            self.assertAlmostEqual(part.pitch_weight,.8,places=6)
            self.assertAlmostEqual(part.matrix_forward.x.y,matrix[0][1])
        setup();self.arm=import_model(self.path)
        behaviour_rig.rename_behavior(self.arm,'Turret_Custom','Turret_Renamed')
        self.assert_behavior(self.write(),'Turret_Renamed')
        behaviour_rig.remove_behavior(self.arm,'Turret_Renamed')
        doc=self.write();self.assertEqual(len(doc[doc.model.turrets]),0)
        self.assertEqual(len(doc[doc.model.turret_parts]),0)

    def test_legacy_part_upgrade_retains_axis_and_writes_new_weights(self):
        from blender_support import import_model
        behaviour_rig.configure(self.arm,'Turret_Old',[self.bone],yaw_min=-.4,yaw_max=.5,yaw_limited=True)
        doc=self.write();parts=doc[doc.model.turret_parts]
        parts.desc=parts.desc.history.get_version(1)
        for part in parts:part.desc=parts.desc
        Path(self.path).write_bytes(doc.to_bytes());setup();self.arm=import_model(self.path)
        behaviour_rig.set_part(self.arm,'Turret_Old',self.bone,{'yaw_weight':.25,'pitch_weight':.75})
        part=self.assert_behavior(self.write(),'Turret_Old')
        self.assertEqual(part.desc.version,4)
        self.assertAlmostEqual(part.yaw_weight,.25);self.assertAlmostEqual(part.pitch_weight,.75)
        self.assertAlmostEqual(part.yaw_min,-.4);self.assertAlmostEqual(part.yaw_max,.5)


if __name__ == '__main__':
    unittest.main()
