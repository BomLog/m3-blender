"""Convex topology, native mesh reference retention and double joint frames."""
import json
import struct
import unittest
from pathlib import Path
import bpy
from mathutils import Matrix,Vector
from blender_support import setup,import_model,ROOT
import test_blender_trackset_authoring as base
from sc2_m3.blender import nodes,physics_authoring as physics
from sc2_m3.blender.convert import rot_fix_matrix_transpose
from sc2_m3.core.document import M3Document


class TestPhysicsAuthoring(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write

    def test_native_v3_body_dynamic_state_upgrade_keeps_geometry_and_values(self):
        from sc2_m3.blender import native_nodes
        arm=self.fresh();nodes.add(bpy.context,arm,'physics','Lower',values={'mass':7.,'bounce':.4})
        doc=self.write(arm);section=doc[doc.model.physics_rigidbodies]
        section.desc=section.desc.history.get_version(3)
        for entry in section:entry.desc=section.desc
        Path(self.path).write_bytes(doc.to_bytes());setup();arm=import_model(self.path)
        obj=next(o for o in arm.children if 'sc2_m3_physics' in o)
        native_nodes.set_values(obj,{'unknown8de065e8':1})
        result=self.write(arm);body=result[result.model.physics_rigidbodies][0]
        self.assertEqual(body.desc.version,4)
        self.assertEqual(body.unknown8de065e8.default,1)
        self.assertAlmostEqual(body.mass,7.);self.assertAlmostEqual(body.bounce,.4)
        self.assertEqual(result[body.physics_shape][0].shape,0)

    def test_convex_geometry_closed_topology_volume_and_save_reopen(self):
        arm=self.fresh();body=nodes.add(bpy.context,arm,'physics','Lower',values={'shape':4})
        bpy.ops.mesh.primitive_cube_add(size=2);source=bpy.context.object
        source.location=(3,2,4);source.rotation_euler=(.2,.3,.1)
        before=[tuple(v.co) for v in source.data.vertices]
        physics.pick_mesh(body,source)
        self.assertEqual(before,[tuple(v.co) for v in source.data.vertices])
        for _ in range(2):
            doc=self.write(arm);shape=doc[doc[doc.model.physics_rigidbodies][0].physics_shape][0]
            self.assertEqual(shape.shape,4);self.assertEqual(shape.vertices_count,8)
            self.assertEqual(shape.polygons_count,6);self.assertEqual(shape.loops_count,24)
            self.assertAlmostEqual(shape.unknown8d41b3f8,8.,places=4)
            self.assertAlmostEqual(shape.unknown56fece2,24.,places=4)
            loops=list(doc[shape.loops]);seen=set()
            for polygon,start in enumerate(doc[shape.polygons]):
                i=start;face=[]
                while i not in seen:
                    seen.add(i);loop=loops[i];self.assertEqual(loop.polygon,polygon)
                    self.assertEqual(loops[i^1].vertex,loops[loop.loop].vertex)
                    face.append(loop.vertex);i=loop.loop
                self.assertEqual(i,start);self.assertEqual(len(face),4)
            self.assertEqual(len(seen),24)
        blend=str(Path(self.folder.name)/'physics.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend);bpy.ops.wm.open_mainfile(filepath=blend)
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE');self.write(arm)
        setup();arm=import_model(self.path);doc=self.write(arm)
        self.assertEqual(doc[doc[doc.model.physics_rigidbodies][0].physics_shape][0].loops_count,24)

    def test_joint_frames_align_in_world_and_invalid_binding_keeps_file(self):
        arm=self.fresh()
        for name in ('Lower','Upper'):nodes.add(bpy.context,arm,'physics',name)
        joint=nodes.add(bpy.context,arm,'joint','Lower',values={'joint_type':1})
        joint.location=(.4,.3,1.);joint.rotation_euler=(.3,.1,.5)
        bpy.context.view_layer.update();expected=joint.matrix_world.copy()
        physics.bind_joint(joint,'Lower','Upper')
        doc=self.write(arm);entry=doc[doc.model.physics_joints][0]
        for name,field in (('Lower','matrix1'),('Upper','matrix2')):
            raw=getattr(entry,field);matrix=Matrix([[getattr(getattr(raw,a),b) for b in 'xyzw'] for a in 'xyzw']).transposed()
            actual=arm.matrix_world@arm.pose.bones[name].matrix@rot_fix_matrix_transpose@matrix
            self.assertLess(max(abs(actual[i][j]-expected[i][j]) for i in range(4) for j in range(4)),1e-5)
        before=Path(self.path).read_bytes();saved=joint[physics.FRAMES]
        with self.assertRaises(ValueError):physics.bind_joint(joint,'Lower','Lower')
        self.assertEqual(joint[physics.FRAMES],saved);self.assertEqual(Path(self.path).read_bytes(),before)

    def test_native_v3_mesh_references_remain_reachable_after_serialization(self):
        path=ROOT/'tests/output/physics-reference/protoss_base_pads_death_00.m3'
        if not path.exists():self.skipTest('本机 CASC 原生碰撞网格样本不可用')
        doc=M3Document.load(path);shape=doc[doc[doc.model.physics_rigidbodies][0].physics_shape][0]
        self.assertEqual((shape.mesh_vertices.entries,shape.mesh_faces32.entries),(24,44))
        references=('mesh_bvh','mesh_vertices','mesh_faces16','mesh_faces32')
        expected={name:doc[getattr(shape,name)].desc.instances_to_bytearray(list(doc[getattr(shape,name)]))
                  for name in references if getattr(shape,name).entries}
        after=M3Document.load_bytes(doc.to_bytes());other=after[after[after.model.physics_rigidbodies][0].physics_shape][0]
        for name,raw in expected.items():
            section=after[getattr(other,name)];self.assertEqual(section.desc.instances_to_bytearray(list(section)),raw)
        # Cross-check fields against raw on-disk offsets, independently of names.
        raw=other.desc.instances_to_bytearray([other])
        for offset,name in zip((184,196,208,220),references):
            self.assertEqual(struct.unpack_from('<II',raw,offset),(getattr(other,name).entries,getattr(other,name).index))
