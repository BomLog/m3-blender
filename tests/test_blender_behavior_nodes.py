"""Authored behaviors survive export, native editing and scene reload."""
import unittest
from pathlib import Path
import bpy
from blender_support import setup,import_model
import test_blender_trackset_authoring as base
from sc2_m3.blender import nodes,native_nodes,effect_transforms
from sc2_m3.core import behaviors


class TestBehaviorNodes(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write

    def test_warp_shadow_billboard_edit_delete_copy_reopen(self):
        arm=self.fresh()
        warp=nodes.add(bpy.context,arm,'warp','Lower',values={'radius':2.,'strength':.3})
        effect_transforms.enable(warp);warp.location.x=3
        nodes.add(bpy.context,arm,'shadow_box','Upper',values={'length':7.,'width':4.,'height':3.})
        nodes.add(bpy.context,arm,'billboard','Upper',values={'billboard_type':4,'camera_look_at':0})
        for _ in range(2):
            doc=self.write(arm)
            self.assertEqual(behaviors.read_shadow_box(doc)['length'],7.)
            self.assertEqual(behaviors.read_warps(doc)[0]['radius'],2.)
            self.assertEqual(doc[doc.model.billboards][0].camera_look_at,0)
        setup();arm=import_model(self.path)
        warp=next(o for o in arm.children if 'sc2_m3_warp' in o)
        box=next(o for o in arm.children if 'sc2_m3_shadow_box' in o)
        native_nodes.set_values(warp,{'radius':5.})
        clone=native_nodes.duplicate(warp);native_nodes.set_values(clone,{'radius':8.})
        native_nodes.remove(box)
        blend=str(Path(self.folder.name)/'behaviors.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend);bpy.ops.wm.open_mainfile(filepath=blend)
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        doc=self.write(arm)
        self.assertEqual(sorted(r['radius'] for r in behaviors.read_warps(doc)),[5.,8.])
        self.assertIsNone(behaviors.read_shadow_box(doc))

    def test_shadow_singleton_and_billboard_uniqueness(self):
        arm=self.fresh()
        one=nodes.add(bpy.context,arm,'shadow_box','Lower')
        two=nodes.add(bpy.context,arm,'shadow_box','Upper')
        with self.assertRaisesRegex(ValueError,'ShadowBox'):self.write(arm)
        native_nodes.remove(two);native_nodes.remove(one)
        nodes.add(bpy.context,arm,'billboard','Lower')
        nodes.add(bpy.context,arm,'billboard','Lower')
        with self.assertRaisesRegex(ValueError,'Billboard'):self.write(arm)

    def test_ik_chain_dependents_and_invalid_chain(self):
        arm=self.fresh()
        bpy.context.view_layer.objects.active=arm;bpy.ops.object.mode_set(mode='EDIT')
        tip=arm.data.edit_bones.new('Tip');tip.parent=arm.data.edit_bones['Upper']
        tip.head=(0,0,2);tip.tail=(0,0,3)
        bpy.ops.object.mode_set(mode='OBJECT')
        ik=nodes.add(bpy.context,arm,'ik','Lower')
        ik['sc2_m3_ik_bone_base']='Lower';ik['sc2_m3_ik_bone_target']='Tip'
        doc=self.write(arm);entry=doc[doc.model.ik_joints][0]
        self.assertEqual(list(doc[entry.dependents]),[1,2])
        ik['sc2_m3_ik_bone_target']='Upper'
        with self.assertRaisesRegex(ValueError,'三根'):self.write(arm)

    def test_billboard_preview_tracks_camera_without_exporting_constraint(self):
        from sc2_m3.blender import exporter,behavior_preview as preview
        from mathutils import Vector
        arm=self.fresh();nodes.add(bpy.context,arm,'billboard','Upper',values={'billboard_type':6,'camera_look_at':1})
        before=exporter.build_document(bpy.context,arm).to_bytes()
        bpy.ops.object.camera_add(location=(4,5,6));camera=bpy.context.object;bpy.context.scene.camera=camera
        preview.build(bpy.context,arm);bpy.context.view_layer.update()
        bone=arm.pose.bones['Upper'];world=arm.matrix_world@bone.matrix
        direction=(camera.matrix_world.translation-world.translation).normalized()
        # M3 -Y faces the camera; the imported Blender bone uses +X.
        from sc2_m3.blender.convert import rot_fix_matrix_transpose
        forward=((world@rot_fix_matrix_transpose).to_3x3()@Vector((0,-1,0))).normalized()
        self.assertGreater(forward.dot(direction),.99)
        camera.location.x=-6;bpy.context.view_layer.update();preview.update()
        world=arm.matrix_world@bone.matrix
        forward=((world@rot_fix_matrix_transpose).to_3x3()@Vector((0,-1,0))).normalized()
        self.assertGreater(forward.dot((camera.matrix_world.translation-world.translation).normalized()),.99)
        self.assertEqual(exporter.build_document(bpy.context,arm).to_bytes(),before)
        preview.clear(arm)
        self.assertFalse(any(c.name.startswith(preview.PREFIX) for b in arm.pose.bones for c in b.constraints))

    def test_billboard_parallel_and_world_local_rotation_axes(self):
        from sc2_m3.blender import behavior_preview as preview
        from mathutils import Matrix,Vector
        import math
        camera=Matrix.Rotation(.4,4,'Y');camera.translation=(7,8,9)
        base=Matrix.Rotation(.7,4,'X');base.translation=(2,1,3)
        # Function accepts M3 world matrices and returns the same convention.
        parallel=preview.billboard_matrix(base,camera,6,False)
        self.assertGreater((parallel.to_3x3()@Vector((0,-1,0))).dot(camera.to_3x3()@Vector((0,0,1))),.999)
        self.assertGreater((parallel.to_3x3()@Vector((0,0,1))).dot(camera.to_3x3()@Vector((0,1,0))),.999)
        shifted=camera.copy();shifted.translation.x+=40
        for mode in range(7):
            self.assertLess(sum(abs(a-b) for ra,rb in zip(preview.billboard_matrix(base,camera,mode,False),preview.billboard_matrix(base,shifted,mode,False)) for a,b in zip(ra,rb)),1e-5)
        for mode in range(6):
            result=preview.billboard_matrix(base,camera,mode,True)
            delta=result.to_quaternion()@base.to_quaternion().inverted()
            locked=Vector((mode%3==0,mode%3==1,mode%3==2))
            if mode>=3:locked=base.to_3x3()@locked
            self.assertLess((delta@locked-locked).length,1e-5)
            self.assertLess((result.translation-base.translation).length,1e-5)

    def test_ik_terrain_search_speed_and_export_isolation(self):
        from sc2_m3.blender import behavior_preview as preview,exporter
        from mathutils import Vector
        arm=self.fresh()
        bpy.context.view_layer.objects.active=arm;bpy.ops.object.mode_set(mode='EDIT')
        tip=arm.data.edit_bones.new('Tip');tip.parent=arm.data.edit_bones['Upper']
        tip.head=(0,0,2);tip.tail=(0,0,3)
        bpy.ops.object.mode_set(mode='OBJECT')
        node=nodes.add(bpy.context,arm,'ik','Lower',values={'search_up':.5,'search_down':3.,'search_speed':.2,'goal_threshold':.01})
        node['sc2_m3_ik_bone_base']='Lower';node['sc2_m3_ik_bone_target']='Tip'
        arm.animation_data.action=None
        for bone in arm.pose.bones:
            bone.location=(0,0,0);bone.scale=(1,1,1)
        bpy.ops.mesh.primitive_plane_add(size=200);ground=bpy.context.object
        before=exporter.build_document(bpy.context,arm).to_bytes()
        targets=preview.build(bpy.context,arm,terrain=ground,start=1,end=12)
        target=targets[0];positions=[]
        for frame in range(1,13):
            bpy.context.scene.frame_set(frame);bpy.context.view_layer.update()
            positions.append(target.matrix_world.translation.copy())
        self.assertTrue(all((b-a).length<=.2001 for a,b in zip(positions,positions[1:])))
        self.assertLess(positions[-1].z,positions[0].z-1)
        self.assertAlmostEqual(positions[-1].z,0.,places=4)
        self.assertIsNone(preview.ground_hit(ground,Vector((0,0,4)),.1,.5))
        self.assertIsNotNone(preview.ground_hit(ground,Vector((0,0,2)),.1,3.))
        bpy.context.scene.frame_set(1)
        self.assertEqual(exporter.build_document(bpy.context,arm).to_bytes(),before)
        preview.clear(arm)
        self.assertFalse(any(c.name.startswith(preview.PREFIX) for b in arm.pose.bones for c in b.constraints))
