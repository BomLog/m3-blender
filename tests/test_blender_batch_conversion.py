"""Batch conversion isolates source objects and rolls back the whole batch."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import bpy
from blender_support import setup
from sc2_m3.blender import batch_conversion as batch,exporter
from sc2_m3.core.document import M3Document


class TestBatchConversion(unittest.TestCase):
    def setUp(self):
        setup();self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.roots=[]
        for i in range(2):
            root=bpy.data.objects.new('Group'+str(i),None);bpy.context.collection.objects.link(root);root.location.x=i*10
            bpy.ops.mesh.primitive_cube_add();mesh=bpy.context.object;mesh.parent=root;mesh.location=(1,0,0)
            self.roots.append(root)
        bpy.context.view_layer.update()

    def snapshot(self):
        return (set(bpy.data.objects),set(bpy.data.meshes),set(bpy.data.scenes),set(bpy.data.materials),set(bpy.data.actions),
                [(o.name,o.parent,tuple(v for row in o.matrix_world for v in row),list(o.keys())) for o in bpy.data.objects],
                bpy.context.view_layer.objects.active,set(bpy.context.selected_objects))

    def test_two_groups_pivots_source_isolation_repeat_and_ui(self):
        before=self.snapshot()
        paths=batch.convert(bpy.context,self.roots,self.folder.name)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual([Path(p).name for p in paths],['Group0.m3','Group1.m3'])
        payloads=[Path(p).read_bytes() for p in paths]
        for p in paths:
            doc=M3Document.load(p)
            self.assertEqual(len(doc[doc.model.bones]),1)
            self.assertAlmostEqual(doc.model.boundings.min.x,0.,places=4)
            self.assertAlmostEqual(doc.model.boundings.max.x,2.,places=4)
        batch.convert(bpy.context,self.roots,self.folder.name)
        self.assertEqual([Path(p).read_bytes() for p in paths],payloads)
        for obj in bpy.context.selected_objects:obj.select_set(False)
        for root in self.roots:root.select_set(True)
        self.assertEqual(bpy.ops.sc2_m3.batch_convert(directory=self.folder.name),{'FINISHED'})

    def test_second_write_failure_restores_first_and_all_scene_data(self):
        first=Path(self.folder.name)/'Group0.m3';first.write_bytes(b'original user file')
        before=self.snapshot();original=exporter.finish_document;calls=[]
        def fail(*args,**kwargs):
            calls.append(1)
            if len(calls)==2:raise OSError('injected second group failure')
            return original(*args,**kwargs)
        with patch.object(exporter,'finish_document',side_effect=fail):
            with self.assertRaisesRegex(OSError,'injected'):batch.convert(bpy.context,self.roots,self.folder.name)
        self.assertEqual(first.read_bytes(),b'original user file')
        self.assertEqual(set(p.name for p in Path(self.folder.name).iterdir()),{'Group0.m3'})
        self.assertEqual(self.snapshot(),before)

    def test_invalid_group_is_rejected_before_any_output(self):
        self.roots[1].name='bad:name';before=self.snapshot()
        with self.assertRaises(ValueError):batch.convert(bpy.context,self.roots,self.folder.name)
        self.assertEqual(list(Path(self.folder.name).iterdir()),[]);self.assertEqual(self.snapshot(),before)

    def test_dds_dependencies_commit_and_failure_preserve_shared_source(self):
        from sc2_m3.blender import dds_write
        from sc2_m3.core import materials
        image=bpy.data.images.new('source',width=8,height=8,alpha=True)
        image.colorspace_settings.name='Non-Color';image.pixels=[.2,.4,.6,1.]*64
        image.filepath_raw=str(Path(self.folder.name)/'source.png');image.file_format='PNG';image.save()
        material=bpy.data.materials.new('shared')
        if material.node_tree is None:material.use_nodes=True
        node=material.node_tree.nodes.new('ShaderNodeTexImage');node.image=image
        material.node_tree.links.new(node.outputs['Color'],material.node_tree.nodes.get('Principled BSDF').inputs['Base Color'])
        for root in self.roots:root.children[0].data.materials.append(material)
        scene=bpy.context.scene;scene[dds_write.MAKE_DDS_PROP]=True;scene[dds_write.PACKAGE_PROP]=True
        scene['sc2_m3_commit_path']=str(Path(self.folder.name)/'Mod')
        before=self.snapshot();source=image.filepath;pixels=list(image.pixels)
        paths=batch.convert(bpy.context,self.roots,self.folder.name)
        self.assertEqual(self.snapshot(),before);self.assertEqual(image.filepath,source);self.assertEqual(list(image.pixels),pixels)
        for path in paths:
            doc=M3Document.load(path)
            textures=[l['path'] for m in materials.read_materials(doc) for l in m['layers'].values() if not l['constant'] and l['path']]
            self.assertEqual(textures,['Assets/Textures/source.dds'])
            for texture in textures:self.assertEqual((Path(self.folder.name)/texture).read_bytes(),(Path(scene['sc2_m3_commit_path'])/texture).read_bytes())
        files={p:p.read_bytes() for p in Path(self.folder.name).rglob('*') if p.is_file()}
        original=exporter.finish_document;calls=[]
        def fail(*args,**kwargs):
            calls.append(1)
            if len(calls)==2:raise OSError('injected texture batch failure')
            return original(*args,**kwargs)
        with patch.object(exporter,'finish_document',side_effect=fail):
            with self.assertRaisesRegex(OSError,'injected'):batch.convert(bpy.context,self.roots,self.folder.name)
        self.assertEqual({p:p.read_bytes() for p in Path(self.folder.name).rglob('*') if p.is_file()},files)
        self.assertEqual(self.snapshot(),before);self.assertEqual(image.filepath,source)
