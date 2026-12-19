"""Bake actual shader graphs, inspect independent DDS pixels, then export."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import bpy
import numpy as np
from blender_support import setup
from sc2_m3.blender import dds_write,exporter,scene_model


class TestMaterialBake(unittest.TestCase):
    def setUp(self):
        setup()
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name)
        bpy.ops.mesh.primitive_plane_add(size=2)
        self.obj=bpy.context.object
        self.mat=bpy.data.materials.new('PBR')
        if self.mat.node_tree is None:self.mat.use_nodes=True
        self.obj.data.materials.append(self.mat)
        tree=self.mat.node_tree;shader=tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value=(.8,.2,.1,1)
        tex=tree.nodes.new('ShaderNodeTexCoord');split=tree.nodes.new('ShaderNodeSeparateXYZ')
        tree.links.new(tex.outputs['UV'],split.inputs[0])
        tree.links.new(split.outputs['X'],shader.inputs['Metallic'])
        tree.links.new(split.outputs['Y'],shader.inputs['Roughness'])
        shader.inputs['Emission Color'].default_value=(.1,.2,.3,1)
        shader.inputs['Emission Strength'].default_value=2
        shader.inputs['Alpha'].default_value=.6

    def decode(self,path):
        image=bpy.data.images.load(str(path),check_existing=False)
        image.colorspace_settings.name='Non-Color';image.alpha_mode='CHANNEL_PACKED'
        data=dds_write.pixels(image);bpy.data.images.remove(image)
        return data

    def test_actual_pbr_pixels_export_and_original_graph_survives(self):
        from sc2_m3.blender import material_bake
        original_nodes=len(self.mat.node_tree.nodes);original_engine=bpy.context.scene.render.engine
        baked=material_bake.bake(bpy.context,self.obj,self.root/'textures',size=16,format='RGBA8')
        self.assertIsNot(self.obj.active_material,self.mat)
        self.assertEqual(len(self.mat.node_tree.nodes),original_nodes)
        self.assertEqual(bpy.context.scene.render.engine,original_engine)
        self.assertIs(bpy.context.object,self.obj)
        maps=baked[0]
        def linear(value):return np.where(value<=.04045,value/12.92,((value+.055)/1.055)**2.4)
        diffuse=linear(self.decode(maps['diff'])[...,:3]);spec=linear(self.decode(maps['spec'])[...,:3])
        for x in (3,12):
            metal=(x+.5)/16
            np.testing.assert_allclose(diffuse[8,x],np.array((.8,.2,.1))*(1-metal),atol=.02)
            np.testing.assert_allclose(spec[8,x],.04*(1-metal)+np.array((.8,.2,.1))*metal,atol=.02)
        self.assertAlmostEqual(float(self.decode(maps['gloss'])[3,8,0]),3.5/16,delta=.02)
        np.testing.assert_allclose(linear(self.decode(maps['emis1'])[8,8,:3]),(.2,.4,.6),atol=.02)
        self.assertAlmostEqual(float(self.decode(maps['alpha1'])[8,8,0]),.6,delta=.01)
        arm=scene_model.ensure_armature(bpy.context,[self.obj]);scene_model.prepare_archive(arm,str(self.root/'baked.m3'),[self.obj])
        from sc2_m3.blender import material_preview
        original_document=exporter.build_document(bpy.context,arm).to_bytes()
        material_preview.enable(arm)
        self.assertFalse(arm.get('sc2_m3_material_preview_error'))
        graph=self.obj.active_material.node_tree
        self.assertTrue(all(n.uv_map==self.obj.data.uv_layers[0].name for n in graph.nodes if n.type in ('UVMAP','NORMAL_MAP')))
        self.assertEqual(exporter.build_document(bpy.context,arm).to_bytes(),original_document)
        material_preview.disable(arm)
        bpy.context.scene[dds_write.PACKAGE_PROP]=True
        exporter.export_m3(bpy.context,arm,str(self.root/'baked.m3'))
        before=(self.root/'baked.m3').read_bytes()
        bpy.ops.wm.save_as_mainfile(filepath=str(self.root/'baked.blend'))
        bpy.ops.wm.open_mainfile(filepath=str(self.root/'baked.blend'))
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        exporter.export_m3(bpy.context,arm,str(self.root/'baked.m3'))
        self.assertEqual((self.root/'baked.m3').read_bytes(),before)
        self.assertEqual(len(list((self.root/'Assets/Textures').glob('*.dds'))),6)

    def test_failure_restores_scene_materials_files_and_datablocks(self):
        from sc2_m3.blender import material_bake
        collections=('scenes','objects','meshes','materials','images')
        previous={key:set(getattr(bpy.data,key)) for key in collections}
        from sc2_m3.blender.export_transaction import ExportTransaction
        original=ExportTransaction.write;calls=[]
        def fail(transaction,path,data):
            calls.append(path)
            if len(calls)==3:raise OSError('injected bake write failure')
            return original(transaction,path,data)
        with patch.object(ExportTransaction,'write',fail),self.assertRaisesRegex(OSError,'injected'):
            material_bake.bake(bpy.context,self.obj,self.root/'textures',size=8,format='RGBA8')
        self.assertIs(self.obj.active_material,self.mat)
        self.assertFalse(list(self.root.rglob('*.dds')))
        for key in collections:self.assertEqual(set(getattr(bpy.data,key)),previous[key],key)

    def test_missing_uv_and_unsupported_closure_are_actionable(self):
        from sc2_m3.blender import material_bake
        self.obj.data.uv_layers.remove(self.obj.data.uv_layers[0])
        with self.assertRaisesRegex(ValueError,'UV'):material_bake.bake(bpy.context,self.obj,self.root,size=8)
        self.obj.data.uv_layers.new()
        tree=self.mat.node_tree;emission=tree.nodes.new('ShaderNodeEmission')
        tree.links.new(emission.outputs[0],tree.nodes.get('Material Output').inputs['Surface'])
        with self.assertRaisesRegex(ValueError,'Principled'):material_bake.bake(bpy.context,self.obj,self.root,size=8)

    def test_rebake_shared_material_hdr_normal_and_user_file_protection(self):
        from sc2_m3.blender import material_bake
        other=self.obj.copy();other.data=self.obj.data.copy();bpy.context.scene.collection.objects.link(other)
        shader=self.mat.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Emission Strength'].default_value=20
        normal=self.mat.node_tree.nodes.new('ShaderNodeNormalMap')
        normal.inputs['Color'].default_value=(.8,.5,.9,1)
        self.mat.node_tree.links.new(normal.outputs[0],shader.inputs['Normal'])
        maps=material_bake.bake(bpy.context,self.obj,self.root,size=8,format='RGBA8')[0]
        self.assertIs(other.active_material,self.mat)
        self.assertAlmostEqual(self.obj.active_material['sc2_m3_standard']['hdr_emis'],6.,delta=.02)
        actual=self.decode(maps['norm'])
        self.assertAlmostEqual(float(actual[4,4,3]),.8,delta=.04)
        before={key:Path(path).read_bytes() for key,path in maps.items()}
        again=material_bake.bake(bpy.context,self.obj,self.root,size=8,format='RGBA8')[0]
        self.assertEqual(again,maps)
        self.assertEqual({key:Path(path).read_bytes() for key,path in again.items()},before)
        Path(maps['diff']).write_bytes(b'user DDS replacement')
        current=self.obj.active_material
        with self.assertRaisesRegex(ValueError,'用户文件'):
            material_bake.bake(bpy.context,self.obj,self.root,size=8,format='RGBA8')
        self.assertIs(self.obj.active_material,current)
        self.assertEqual(Path(maps['diff']).read_bytes(),b'user DDS replacement')

    def test_ui_operator_is_registered(self):
        self.assertIn('mesh',bpy.ops.sc2_m3.material_bake.get_rna_type().properties)
        result=bpy.ops.sc2_m3.material_bake(mesh=self.obj.name,directory=str(self.root),size='128',format='RGBA8')
        self.assertEqual(result,{'FINISHED'})
        self.assertIn('sc2_m3_layer_diff',self.obj.active_material)
