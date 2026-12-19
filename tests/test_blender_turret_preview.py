"""Turret orientation, weights and limits must act in the authored frame."""
import math
import unittest
import bpy
from mathutils import Matrix,Vector
import test_blender_trackset_authoring as base
from sc2_m3.blender import behaviour_rig,exporter
from sc2_m3.blender.convert import rot_fix_matrix_transpose


class TestTurretPreview(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write

    def test_legacy_constraints_restore_and_multiple_targets(self):
        from sc2_m3.blender import turret_preview
        arm=self.fresh();behaviour_rig.configure(arm,'LowerAim',['Lower']);behaviour_rig.configure(arm,'UpperAim',['Upper'])
        bpy.ops.object.empty_add(location=(4,-6,5));first=bpy.context.object
        bpy.ops.object.empty_add(location=(-4,-6,2));second=bpy.context.object
        old=arm.pose.bones['Lower'].constraints.new('TRACK_TO');old.name='SC2 Aim';old.target=second
        turret_preview.build(bpy.context,arm,'LowerAim',first)
        self.assertTrue(old.mute)
        turret_preview.build(bpy.context,arm,'UpperAim',second)
        self.assertEqual(sum(c.name.startswith(turret_preview.PREFIX) for b in arm.pose.bones for c in b.constraints),2)
        turret_preview.clear(arm,'UpperAim');self.assertTrue(old.mute)
        turret_preview.clear(arm);self.assertFalse(old.mute)
        shear=list(v for row in Matrix.Identity(4) for v in row);shear[1]=.5
        with self.assertRaises(ValueError):behaviour_rig.set_part(arm,'LowerAim','Lower',{'forward':shear})
        shear[1]=float('nan')
        with self.assertRaises(ValueError):behaviour_rig.set_part(arm,'LowerAim','Lower',{'forward':shear})

    def test_local_frame_weights_limits_and_degenerate_target(self):
        from sc2_m3.blender.turret_preview import aim_matrix
        base_matrix=Matrix.Translation((2,3,4))@Matrix.Rotation(.4,4,'Z')
        frame=base_matrix@Matrix.Rotation(.3,4,'Y')
        goal=frame@Vector((4,0,4))
        result=aim_matrix(base_matrix,frame,goal,{'yaw_weight':.5,'pitch_weight':1.})
        delta=frame.inverted().to_3x3()@result.to_3x3()@base_matrix.to_3x3().inverted()@frame.to_3x3()
        forward=delta@Vector((0,-1,0))
        self.assertAlmostEqual(math.atan2(forward.x,-forward.y),math.pi/4,places=5)
        self.assertAlmostEqual(math.atan2(forward.z,math.hypot(forward.x,forward.y)),math.pi/4,places=5)
        limited=aim_matrix(Matrix.Identity(4),Matrix.Identity(4),Vector((10,0,10)),
            {'yaw_limited':True,'yaw_min':-.2,'yaw_max':.2,'pitch_weight':0.})
        self.assertAlmostEqual(limited.to_euler().z,.2,places=5)
        self.assertEqual(aim_matrix(base_matrix,frame,frame.translation,{}),base_matrix)

    def test_preview_targets_follow_and_export_is_unchanged(self):
        from sc2_m3.blender import turret_preview
        arm=self.fresh()
        behaviour_rig.configure(arm,'Head',['Upper'],yaw_weight=1.,pitch_weight=1.)
        bpy.ops.object.empty_add(location=(4,-6,5));target=bpy.context.object
        before=exporter.build_document(bpy.context,arm).to_bytes()
        turret_preview.build(bpy.context,arm,'Head',target)
        for location in ((4,-6,5),(-3,-4,2)):
            target.location=location;bpy.context.view_layer.update();turret_preview.update()
            bone=arm.matrix_world@arm.pose.bones['Upper'].matrix@rot_fix_matrix_transpose
            direction=(target.matrix_world.translation-bone.translation).normalized()
            self.assertGreater((bone.to_3x3()@Vector((0,-1,0))).normalized().dot(direction),.999)
        self.assertEqual(exporter.build_document(bpy.context,arm).to_bytes(),before)
        turret_preview.clear(arm)
        self.assertFalse(any(c.name.startswith(turret_preview.PREFIX) for b in arm.pose.bones for c in b.constraints))
        bpy.context.view_layer.objects.active=arm
        self.assertEqual(bpy.ops.sc2_m3.turret_preview(behavior='Head',target=target.name),{'FINISHED'})
        self.assertEqual(bpy.ops.sc2_m3.turret_preview(disable=True),{'FINISHED'})

    def test_parent_child_main_direction_and_weights_update(self):
        from sc2_m3.blender import turret_preview
        arm=self.fresh();behaviour_rig.configure(arm,'Chain',['Lower','Upper'])
        behaviour_rig.set_part(arm,'Chain','Lower',{'main':False,'yaw_weight':.35,'pitch_weight':.35})
        behaviour_rig.set_part(arm,'Chain','Upper',{'main':True,'yaw_weight':1.,'pitch_weight':1.})
        bpy.ops.object.empty_add(location=(6,-8,5));target=bpy.context.object
        turret_preview.build(bpy.context,arm,'Chain',target)
        upper=arm.matrix_world@arm.pose.bones['Upper'].matrix@rot_fix_matrix_transpose
        facing=(upper.to_3x3()@Vector((0,-1,0))).normalized()
        self.assertGreater(facing.dot((target.location-upper.translation).normalized()),.999)
        before=arm.pose.bones['Lower'].matrix.copy()
        behaviour_rig.set_part(arm,'Chain','Lower',{'yaw_weight':0.,'pitch_weight':0.})
        turret_preview.update()
        self.assertGreater(max(abs(before[r][c]-arm.pose.bones['Lower'].matrix[r][c]) for r in range(3) for c in range(3)),.01)

    def test_part_main_group_metadata_and_invalid_duplicate_main(self):
        arm=self.fresh()
        behaviour_rig.configure(arm,'Look',['Lower','Upper'])
        behaviour_rig.set_part(arm,'Look','Lower',{'main':False,'group_id':7})
        behaviour_rig.set_part(arm,'Look','Upper',{'main':True,'group_id':7})
        doc=self.write(arm);parts=list(doc[doc.model.turret_parts])
        self.assertFalse(parts[0].flags&1);self.assertTrue(parts[1].flags&1)
        self.assertEqual([p.group_id for p in parts],[7,7])
        with self.assertRaisesRegex(ValueError,'主炮塔'):
            behaviour_rig.set_part(arm,'Look','Lower',{'main':True,'group_id':7})
