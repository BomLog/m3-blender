"""Compound bodies preserve untouched native shapes and independent edits."""
import unittest
from pathlib import Path
import bpy
from mathutils import Matrix
from blender_support import setup,import_model,ROOT
import test_blender_trackset_authoring as base
from sc2_m3.blender import nodes,native_nodes
from sc2_m3.core.document import M3Document


class TestPhysicsShapes(unittest.TestCase):
    def test_v1_primitive_compound_preserves_version_and_native_fields(self):
        from sc2_m3.blender import physics_shapes as shapes
        from sc2_m3.core import animation_edit
        arm=self.fresh();body=nodes.add(bpy.context,arm,'physics','Lower')
        doc=self.write(arm);native=doc[doc.model.physics_rigidbodies][0]
        old=doc[native.physics_shape][0]
        section=animation_edit.replace_section(doc,native,'physics_shape',version=1)
        shape=section.content_add();shape.matrix=old.matrix;shape.shape=0;shape.size0=shape.size1=shape.size2=1.
        shape.unknown64=123456
        Path(self.path).write_bytes(doc.to_bytes());setup();arm=import_model(self.path)
        body=next(o for o in arm.children if 'sc2_m3_physics' in o)
        shapes.edit(body,0,size=(2,3,4));shapes.duplicate(body,0)
        shapes.edit(body,1,matrix=Matrix.Translation((5,0,0)))
        shapes.add(body,1,(.5,0,0))
        for _ in range(2):
            doc=self.write(arm);entries=doc[doc[doc.model.physics_rigidbodies][0].physics_shape]
            self.assertEqual(entries.desc.version,1)
            self.assertEqual([s.shape for s in entries],[0,0,1])
            self.assertEqual(entries[0].unknown64,123456);self.assertEqual(entries[1].unknown64,123456)
            self.assertEqual(entries[1].matrix.w.x,5.)
            self.assertEqual([entries[0].size0,entries[0].size1,entries[0].size2],[2,3,4])

    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write

    def test_compound_edit_duplicate_delete_reopen_and_body_copy(self):
        from sc2_m3.blender import physics_shapes as shapes
        arm=self.fresh();body=nodes.add(bpy.context,arm,'physics','Lower')
        shapes.add(body,1,(.4,0,0),Matrix.Translation((2,3,4)))
        shapes.add(body,2,(.2,1,0),Matrix.Identity(4))
        shapes.edit(body,1,size=(.7,0,0))
        shapes.duplicate(body,1);shapes.remove(body,0)
        doc=self.write(arm);items=doc[doc[doc.model.physics_rigidbodies][0].physics_shape]
        self.assertEqual([s.shape for s in items],[1,2,1])
        self.assertAlmostEqual(items[0].size0,.7)
        self.assertEqual((items[0].matrix.w.x,items[0].matrix.w.y,items[0].matrix.w.z),(2,3,4))
        first=Path(self.path).read_bytes();self.write(arm);self.assertEqual(Path(self.path).read_bytes(),first)
        blend=str(Path(self.folder.name)/'compound.blend');bpy.ops.wm.save_as_mainfile(filepath=blend);bpy.ops.wm.open_mainfile(filepath=blend)
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE');self.write(arm)
        self.assertEqual(Path(self.path).read_bytes(),first)
        setup();arm=import_model(self.path);body=next(o for o in arm.children if 'sc2_m3_physics' in o)
        shapes.edit(body,2,size=(1.5,0,0));clone=native_nodes.duplicate(body)
        shapes.remove(clone,1);doc=self.write(arm)
        self.assertEqual(sorted(len(doc[b.physics_shape]) for b in doc[doc.model.physics_rigidbodies]),[2,3])

    def test_native_mesh_survives_sibling_edits_without_bvh_changes(self):
        from sc2_m3.blender import physics_shapes as shapes
        path=ROOT/'tests/output/physics-reference/protoss_base_pads_death_00.m3'
        if not path.exists():self.skipTest('Native CASC sample unavailable')
        original=M3Document.load(path);entry=original[original[original.model.physics_rigidbodies][0].physics_shape][0]
        # Isolate the real PHSH payload from unrelated material/animation versions
        # in this campaign asset, using the already verified ordinary mesh carrier.
        from sc2_m3.blender.clip_lifecycle import _clone
        from sc2_m3.core.animation_edit import replace_section
        arm=self.fresh();nodes.add(bpy.context,arm,'physics','Lower');carrier=self.write(arm)
        replace_section(carrier,carrier[carrier.model.physics_rigidbodies][0],'physics_shape',version=3,content=[_clone(original,carrier,entry)])
        Path(self.path).write_bytes(carrier.to_bytes());setup();arm=import_model(self.path)
        body=next(o for o in arm.children if 'sc2_m3_physics' in o)
        fields=('mesh_bvh','mesh_vertices','mesh_faces16','mesh_faces32')
        expected={f:original[getattr(entry,f)].desc.instances_to_bytearray(list(original[getattr(entry,f)])) for f in fields if getattr(entry,f).entries}
        shapes.add(body,0,(1,2,3),Matrix.Translation((0,0,2)))
        shapes.edit(body,1,size=(3,2,1));shapes.duplicate(body,0)
        doc=self.write(arm);result=doc[doc[doc.model.physics_rigidbodies][0].physics_shape]
        self.assertEqual([s.shape for s in result],[5,0,5])
        for item in (result[0],result[2]):
            for field,raw in expected.items():
                section=doc[getattr(item,field)]
                self.assertEqual(section.desc.instances_to_bytearray(list(section)),raw)

    def test_invalid_or_last_shape_removal_keeps_scene_and_file(self):
        from sc2_m3.blender import physics_shapes as shapes
        arm=self.fresh();body=nodes.add(bpy.context,arm,'physics','Lower')
        self.write(arm);before=Path(self.path).read_bytes()
        with self.assertRaisesRegex(ValueError,'至少'):shapes.remove(body,0)
        with self.assertRaises(ValueError):shapes.add(body,5,(1,1,1),Matrix.Identity(4))
        with self.assertRaises(ValueError):shapes.edit(body,0,size=(-1,1,1))
        self.write(arm);self.assertEqual(Path(self.path).read_bytes(),before)

    def test_second_convex_ui_mesh_edit_targets_selected_shape(self):
        from sc2_m3.blender import physics_shapes as shapes,physics_authoring as physics
        arm=self.fresh();body=nodes.add(bpy.context,arm,'physics','Lower')
        bpy.context.view_layer.objects.active=body
        self.assertEqual(bpy.ops.sc2_m3.physics_shape(operation='ADD',kind='4',location=(3,0,0)),{'FINISHED'})
        bpy.ops.mesh.primitive_cube_add(size=2);source=bpy.context.object;source.location=(3,0,0)
        physics.pick_mesh(body,source)
        doc=self.write(arm);items=doc[doc[doc.model.physics_rigidbodies][0].physics_shape]
        self.assertEqual([s.shape for s in items],[0,4]);self.assertAlmostEqual(items[1].unknown8d41b3f8,8.,places=4)
        display=physics.edit_mesh(body)
        for v in display.data.vertices:v.co*=.5
        bpy.context.view_layer.objects.active=display
        self.assertEqual(bpy.ops.sc2_m3.physics_mesh(operation='SAVE'),{'FINISHED'})
        doc=self.write(arm);items=doc[doc[doc.model.physics_rigidbodies][0].physics_shape]
        self.assertEqual(items[0].size0,1);self.assertAlmostEqual(items[1].unknown8d41b3f8,1.,places=4)
        self.assertEqual(items[1].matrix.w.x,3)
        shapes.duplicate(body,1);shapes.edit(body,2,matrix=Matrix.Translation((6,0,0)))
        doc=self.write(arm);items=doc[doc[doc.model.physics_rigidbodies][0].physics_shape]
        self.assertNotEqual(items[1].vertices.index,items[2].vertices.index)
        self.assertEqual(items[1].matrix.w.x,3);self.assertEqual(items[2].matrix.w.x,6)

    def test_compound_preview_keeps_separated_child_shapes(self):
        from sc2_m3.blender import physics_shapes as shapes,physics_preview as preview
        arm=self.fresh();body=nodes.add(bpy.context,arm,'physics','Lower',values={'unknown8de065e8':1})
        shapes.edit(body,0,size=(.3,.3,.3),matrix=Matrix.Translation((-2,0,0)))
        shapes.add(body,0,(.3,.3,.3),Matrix.Translation((2,0,0)))
        before=self.write(arm).to_bytes()
        proxies=preview.build(bpy.context,arm,start=1,end=5)
        self.assertEqual(proxies[0].rigid_body.collision_shape,'COMPOUND')
        children=[o for o in proxies[0].children if o.rigid_body]
        self.assertEqual(len(children),2)
        centers=[sum(v.co.x for v in o.data.vertices)/len(o.data.vertices) for o in children]
        self.assertGreater(abs(centers[0]-centers[1]),3.9)
        bpy.context.scene.frame_set(1);self.assertEqual(self.write(arm).to_bytes(),before)
        preview.clear(arm)
        self.assertFalse(any(o.get(preview.PROP) for o in bpy.data.objects))

    def test_bullet_sphere_falls_through_compound_gap(self):
        from sc2_m3.blender import physics_shapes as shapes,physics_preview as preview
        from mathutils import Vector
        arm=self.fresh();arm.animation_data.action=None
        for bone in arm.pose.bones:bone.location=(0,0,0);bone.scale=(1,1,1)
        body=nodes.add(bpy.context,arm,'physics','Lower',values={'simulation_type':0})
        shapes.edit(body,0,size=(.4,.4,.4),matrix=Matrix.Translation((-2,0,0)))
        shapes.add(body,0,(.4,.4,.4),Matrix.Translation((2,0,0)))
        proxies=preview.build(bpy.context,arm,start=1,end=35)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=.2,location=(0,0,2));sphere=bpy.context.object
        bpy.ops.rigidbody.object_add();sphere.rigid_body.collision_shape='SPHERE'
        for frame in range(1,36):bpy.context.scene.frame_set(frame);bpy.context.view_layer.update()
        actual=sphere.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.z
        self.assertLess(actual,-1.)
        preview.clear(arm)

    def test_shared_native_shape_is_detached_before_legacy_size_edit(self):
        from sc2_m3.blender import physics_shapes as shapes
        arm=self.fresh()
        for bone in ('Lower','Upper'):nodes.add(bpy.context,arm,'physics',bone)
        doc=self.write(arm);bodies=doc[doc.model.physics_rigidbodies]
        first=doc[bodies[0].physics_shape];second=bodies[1].physics_shape
        for section in doc:section.references[:]=[r for r in section.references if r is not second]
        first.references.append(second);second.index=bodies[0].physics_shape.index;second.entries=1
        Path(self.path).write_bytes(doc.to_bytes());setup();arm=import_model(self.path)
        body=next(o for o in arm.children if o.get('sc2_m3_physics')==0)
        native_nodes.set_values(body,{'size':(3,2,1)})
        shapes.add(body,1,(.2,0,0),Matrix.Identity(4))
        result=self.write(arm);bodies=result[result.model.physics_rigidbodies]
        self.assertEqual(result[bodies[0].physics_shape][0].size0,3.)
        self.assertEqual(result[bodies[1].physics_shape][0].size0,1.)
