"""Native campaign mesh bodies must import and preview without changing payloads."""
import unittest
import tempfile
from pathlib import Path
import bpy
from blender_support import setup,ROOT,import_model
from sc2_m3.core.document import M3Document
from sc2_m3.core import materials as core_materials,effects
from sc2_m3.blender import materials,material_authoring,viewer_materials,exporter


class TestNativeTriangle(unittest.TestCase):
    def setUp(self):setup()

    def sample(self):
        path=ROOT/'tests/output/physics-reference/protoss_base_pads_death_00.m3'
        if not path.exists():self.skipTest('Native CASC physics sample unavailable')
        return path

    def test_native_particle_vec2_and_full_asset_import(self):
        path=self.sample();doc=M3Document.load(path)
        records=effects.read_particles(doc)
        for record,entry in zip(records,doc[doc.model.particle_systems]):
            for name,ref in record['refs'].items():
                if not hasattr(ref,'default') or isinstance(ref.default,(int,float)):continue
                if hasattr(ref.default,'x') and not hasattr(ref.default,'z'):
                    self.assertEqual(record[name],(ref.default.x,ref.default.y))
        arm=import_model(path)
        self.assertGreater(len(arm.data.bones),0)
        self.assertTrue(any('sc2_m3_physics' in o for o in arm.children))
        from sc2_m3.blender import physics_preview as preview
        before=exporter.build_document(bpy.context,arm).to_bytes()
        proxies=preview.build(bpy.context,arm,start=1,end=4)
        self.assertTrue(any(o.rigid_body.collision_shape=='MESH' for o in proxies))
        bpy.context.scene.frame_set(1)
        self.assertEqual(exporter.build_document(bpy.context,arm).to_bytes(),before)
        preview.clear(arm)
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'native.m3';exporter.export_m3(bpy.context,arm,str(target))
            first=target.read_bytes();exporter.export_m3(bpy.context,arm,str(target))
            self.assertEqual(target.read_bytes(),first)
            written=M3Document.load(target)
            self.assertEqual([r['flags'] for r in core_materials.read_materials(written)],
                [r['flags'] for r in core_materials.read_materials(doc)])

    def test_mesh_collision_keeps_hole_and_solid_contact(self):
        from sc2_m3.blender import scene_model,nodes,archive,physics_preview as preview
        from sc2_m3.core import animation_edit
        from sc2_m3.core.model_builder import _write_matrix
        from mathutils import Matrix
        bpy.ops.mesh.primitive_cube_add();mesh=bpy.context.object
        arm=scene_model.ensure_armature(bpy.context,[mesh]);scene_model.prepare_archive(arm,'mesh.m3',[mesh],False)
        node=nodes.add(bpy.context,arm,'physics','Main',values={'simulation_type':0})
        doc=exporter.build_document(bpy.context,arm);body=doc[doc.model.physics_rigidbodies][0]
        section=animation_edit.replace_section(doc,body,'physics_shape',version=3);shape=section.content_add();shape.shape=5
        from sc2_m3.blender.convert import rot_fix_matrix_transpose
        _write_matrix(shape.matrix,(arm.pose.bones['Main'].matrix@rot_fix_matrix_transpose).inverted().transposed())
        vs=animation_edit.replace_section(doc,shape,'mesh_vertices')
        points=[(-3,-2,0),(-1,-2,0),(-1,2,0),(-3,2,0),(1,-2,0),(3,-2,0),(3,2,0),(1,2,0)]
        for co in points:v=vs.content_add();v.x,v.y,v.z=co
        fs=animation_edit.replace_section(doc,shape,'mesh_faces32')
        for face in ((0,1,2),(0,2,3),(4,5,6),(4,6,7)):
            f=fs.content_add();f.unknown4c11db70,f.unknown2e003dc5,f.unknownfa325055=face
        # A preview-only fixture: no game BVH is manufactured or exported.
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'fixture.m3';path.write_bytes(doc.to_bytes());setup();arm=import_model(path)
            proxies=preview.build(bpy.context,arm,start=1,end=40)
            self.assertEqual(proxies[0].rigid_body.collision_shape,'MESH')
            spheres=[]
            for x in (0,2):
                bpy.ops.mesh.primitive_uv_sphere_add(radius=.2,location=(x,0,2));sphere=bpy.context.object
                bpy.ops.rigidbody.object_add();sphere.rigid_body.collision_shape='SPHERE';spheres.append(sphere)
            for frame in range(1,41):bpy.context.scene.frame_set(frame);bpy.context.view_layer.update()
            graph=bpy.context.evaluated_depsgraph_get();heights=[o.evaluated_get(graph).matrix_world.translation.z for o in spheres]
            self.assertLess(heights[0],-1.)
            self.assertAlmostEqual(heights[1],.2,delta=.08)
            preview.clear(arm)

    def test_uint32_material_flags_survive_preview_toggle_and_settings(self):
        doc=M3Document.load(self.sample());record=core_materials.read_materials(doc)[0]
        record['flags']=0x80204001
        record['layers']={}
        mat=materials.build_material(record,Path('.'),[],{},materials.MaterialBuildResult())
        self.assertEqual(material_authoring.collect(mat)['flags'],record['flags'])
        viewer_materials.build(record,Path('.'),target=mat)
        self.assertEqual(material_authoring.collect(mat)['flags'],record['flags'])
        bpy.ops.mesh.primitive_cube_add();bpy.context.object.data.materials.append(mat)
        bpy.ops.sc2_m3.material_flag(flag=8)
        self.assertEqual(material_authoring.collect(mat)['flags'],record['flags']^8)
        bpy.ops.sc2_m3.standard_settings(material=mat.name,flags=0x204010)
        self.assertEqual(material_authoring.collect(mat)['flags'],0x80204010)

    def test_native_triangles_match_raw_payload_and_transform(self):
        import struct
        from mathutils import Matrix,Vector
        from sc2_m3.blender import physics_preview as preview
        from sc2_m3.core.model_builder import _write_matrix
        for path in sorted(self.sample().parent.glob('*0[0-3].m3')):
            doc=M3Document.load(path);body=doc[doc.model.physics_rigidbodies][0];shape=doc[body.physics_shape][0]
            original=doc.to_bytes();vertices,faces=preview.shape_geometry(doc,shape)
            vs=doc[shape.mesh_vertices];fs=doc[shape.mesh_faces32]
            raw=fs.desc.instances_to_bytearray(list(fs))
            expected=[struct.unpack_from('<3I',raw,i*28) for i in range(len(fs))]
            self.assertEqual([tuple(f) for f in faces],expected)
            self.assertEqual(len(vertices),len(vs));self.assertEqual(doc.to_bytes(),original)
            for v,point in zip(vs,vertices):
                for axis,value in zip('xyz',point):self.assertAlmostEqual(value,getattr(v,axis)+getattr(shape.mesh_offset,axis),places=6)
            self.assertTrue(all(0<=i<len(vertices) for face in faces for i in face))
            self.assertTrue(all((Vector(vertices[b])-Vector(vertices[a])).cross(Vector(vertices[c])-Vector(vertices[a])).length>1e-8 for a,b,c in faces))
            transform=Matrix.Translation((4,2,7))@Matrix.Diagonal((2.,3.,4.,1.))
            _write_matrix(shape.matrix,transform.transposed());moved,_=preview.shape_geometry(doc,shape)
            for before,after in zip(vertices,moved):self.assertLess((transform@Vector(before)-Vector(after)).length,1e-5)

    def test_mt16_decode_and_invalid_indices_leave_existing_preview(self):
        from sc2_m3.core import animation_edit
        from sc2_m3.blender import physics_preview as preview,archive
        path=self.sample();doc=M3Document.load(path)
        shape=doc[doc[doc.model.physics_rigidbodies][0].physics_shape][0]
        expected=preview.shape_geometry(doc,shape)
        faces=list(doc[shape.mesh_faces32]);short=animation_edit.replace_section(doc,shape,'mesh_faces16')
        for face in faces:
            item=short.content_add()
            for name in item.desc.fields:setattr(item,name,min(65535,getattr(face,name)))
        animation_edit.replace_section(doc,shape,'mesh_faces32')
        doc.resolve();doc.sync_reference_counts()
        self.assertEqual(preview.shape_geometry(doc,shape),expected)
        arm=import_model(path);objects=preview.build(bpy.context,arm,start=1,end=2)
        names=[o.name for o in objects]
        short[0].unknown4c11db70=65535
        archive.store(arm,doc.to_bytes(),str(path))
        with self.assertRaisesRegex(ValueError,'索引越界'):preview.build(bpy.context,arm,start=1,end=2)
        self.assertTrue(all(bpy.data.objects.get(name) for name in names))
        preview.clear(arm)
