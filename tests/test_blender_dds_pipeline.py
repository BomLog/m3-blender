"""Independent Blender DDS decoder and actual exported texture dependencies."""
import struct
import tempfile
import unittest
from pathlib import Path
import numpy as np
import bpy
from blender_support import setup
from sc2_m3.core import dds,materials as core_materials
from sc2_m3.core.document import M3Document
from sc2_m3.blender import dds_write,exporter
import test_blender_parameter_animation as base


class TestDDSCodec(unittest.TestCase):
    def setUp(self):
        setup();self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)

    def decode(self,raw):
        path=Path(self.folder.name)/'decode.dds';path.write_bytes(raw)
        image=bpy.data.images.load(str(path),check_existing=False)
        image.colorspace_settings.name='Non-Color';image.alpha_mode='CHANNEL_PACKED'
        result=dds_write.pixels(image);bpy.data.images.remove(image)
        return result

    def test_bc1_bc3_real_pixels_orientation_alpha_and_all_mip_sizes(self):
        pixels=np.ones((8,8,4),np.float32)
        pixels[:4,:,:3]=(.8,.1,.05);pixels[4:,:,:3]=(.1,.7,.2)
        for format in ('BC1','BC3','RGBA8'):
            pixels[...,3]=.35 if format=='BC3' else 1.
            raw=dds.encode(pixels,format,True)
            self.assertEqual(struct.unpack_from('<I',raw,28)[0],4)
            expected=sum(max(1,(n+3)//4)**2*(8 if format=='BC1' else 16) for n in (8,4,2,1)) if format!='RGBA8' else sum(n*n*4 for n in (8,4,2,1))
            self.assertEqual(len(raw),128+expected)
            actual=self.decode(raw)
            self.assertLess(float(np.max(np.abs(actual-pixels))),.04)

    def test_normal_x_alpha_y_green_mips_renormalize_and_srgb(self):
        normal=np.tile(np.array([.8,.5,.9,1.],np.float32),(7,5,1))
        raw=dds.encode(normal,'BC3N',True)
        actual=self.decode(raw)
        self.assertAlmostEqual(float(actual[0,0,3]),.8,delta=.02)
        self.assertAlmostEqual(float(actual[0,0,1]),.5,delta=.02)
        levels=dds.mipmaps(normal,True)
        self.assertEqual([p.shape[:2] for p in levels],[(7,5),(3,2),(1,1)])
        for level in levels:self.assertTrue(np.allclose(np.linalg.norm(level[...,:3]*2-1,axis=-1),1))
        color=np.full((4,4,4),.214041,np.float32);color[...,3]=1
        self.assertAlmostEqual(float(self.decode(dds.encode(color,'BC3',False,True))[0,0,0]),.5,delta=.025)

    def test_streamed_rows_preserve_odd_edges_orientation_and_input(self):
        pixels=np.ones((130,257,4),np.float32)
        pixels[...,0]=np.linspace(0,1,257)[None,:];pixels[...,1]=np.linspace(0,1,130)[:,None]
        pixels[...,2]=.25;pixels[...,3]=.7;original=pixels.copy()
        for codec in ('BC3','RGBA8'):
            actual=self.decode(dds.encode(pixels,codec,True))
            self.assertEqual(actual.shape,pixels.shape)
            np.testing.assert_allclose(actual,pixels,atol=.04)
            np.testing.assert_array_equal(pixels,original)


class TestTexturePackage(unittest.TestCase):
    setUp=base.TestParameterAnimation.setUp
    action=base.TestParameterAnimation.action
    key=base.TestParameterAnimation.key
    write=base.TestParameterAnimation.write

    def image(self,name,color):
        path=Path(self.path).parent/name;path.parent.mkdir(parents=True,exist_ok=True)
        image=bpy.data.images.new(name,width=8,height=8,alpha=True)
        image.colorspace_settings.name='Non-Color';image.pixels=list(color)*64
        image.file_format='PNG';image.filepath_raw=str(path);image.save()
        return image

    def test_explicit_and_node_images_convert_and_package_and_commit(self):
        diff=self.image('base.png',(.2,.4,.6,1.));normal=self.image('normal.png',(.8,.5,.9,1.))
        self.mat['sc2_m3_layer_norm']={'path':normal.filepath,'constant':False,'channels':0}
        node=self.mat.node_tree.nodes.new('ShaderNodeTexImage');node.label='diff';node.image=diff
        scene=bpy.context.scene;scene[dds_write.MAKE_DDS_PROP]=True;scene[dds_write.PACKAGE_PROP]=True
        scene['sc2_m3_commit_path']=str(Path(self.path).parent/'commit')
        out=Path(self.path).parent/'package'/'model.m3';out.parent.mkdir()
        exporter.export_m3(bpy.context,self.arm,str(out))
        doc=M3Document.load(out)
        paths={l['path'] for r in core_materials.read_materials(doc) for l in r['layers'].values() if not l['constant']}
        self.assertEqual(paths,{'Assets/Textures/base.dds','Assets/Textures/normal.dds'})
        for path in paths:
            self.assertEqual((out.parent/path).read_bytes(),(Path(scene['sc2_m3_commit_path'])/path).read_bytes())
        self.assertEqual((out.parent/'Assets/Textures/normal.dds').read_bytes()[84:88],b'DXT5')
        # Repeated export does not re-encode a packed normal or mutate source PNG.
        before=out.read_bytes();exporter.export_m3(bpy.context,self.arm,str(out));self.assertEqual(before,out.read_bytes())
        # Editing the original source propagates through both managed folders.
        packaged=out.parent/'Assets/Textures/base.dds';old=packaged.read_bytes()
        self.image('base.png',(.9,.1,.1,1.))
        exporter.export_m3(bpy.context,self.arm,str(out))
        self.assertNotEqual(packaged.read_bytes(),old)
        self.assertEqual(packaged.read_bytes(),(Path(scene['sc2_m3_commit_path'])/'Assets/Textures/base.dds').read_bytes())
        packaged.write_bytes(b'user replacement')
        self.image('base.png',(.1,.9,.1,1.))
        with self.assertRaisesRegex(ValueError,'资源包'):exporter.export_m3(bpy.context,self.arm,str(out))
        self.assertEqual(packaged.read_bytes(),b'user replacement')

    def test_conflicting_basenames_and_missing_sources_leave_old_model(self):
        a=self.image('a/same.png',(1.,0.,0.,1.));b=self.image('b/same.png',(0.,1.,0.,1.))
        for slot,img in (('diff',a),('emis1',b)):
            self.mat['sc2_m3_layer_'+slot]={'path':img.filepath,'constant':False,'channels':0}
        scene=bpy.context.scene;scene[dds_write.MAKE_DDS_PROP]=True;scene[dds_write.PACKAGE_PROP]=True
        target=Path(self.path);target.write_bytes(b'keep old')
        with self.assertRaisesRegex(ValueError,'重名|冲突'):exporter.export_m3(bpy.context,self.arm,self.path)
        self.assertEqual(target.read_bytes(),b'keep old')
        self.mat['sc2_m3_layer_emis1']['path']=str(target.parent/'missing.dds')
        with self.assertRaisesRegex(ValueError,'找不到'):exporter.export_m3(bpy.context,self.arm,self.path)
        self.assertEqual(target.read_bytes(),b'keep old')

    def test_same_stem_different_extensions_rejected_before_writes(self):
        a=self.image('same.png',(1.,0.,0.,1.));b=self.image('same.tga',(0.,1.,0.,1.))
        for slot,img in (('diff',a),('emis1',b)):
            self.mat['sc2_m3_layer_'+slot]={'path':img.filepath,'constant':False,'channels':0}
        with self.assertRaisesRegex(ValueError,'重名|冲突'):dds_write.convert_materials(self.arm)
        self.assertFalse((Path(self.path).parent/'same.dds').exists())
        self.assertTrue(self.mat['sc2_m3_layer_diff']['path'].endswith('.png'))

    def test_same_source_can_be_encoded_for_color_and_normal_layers(self):
        image=self.image('shared.png',(.8,.4,.2,1.))
        for slot in ('diff','norm'):
            self.mat['sc2_m3_layer_'+slot]={'path':image.filepath,'constant':False,'channels':0}
        scene=bpy.context.scene;scene[dds_write.MAKE_DDS_PROP]=True;scene[dds_write.PACKAGE_PROP]=True
        scene['sc2_m3_commit_path']=str(Path(self.path).parent/'commit')
        target=Path(self.folder.name)/'shared.m3';exporter.export_m3(bpy.context,self.arm,str(target))
        record=core_materials.read_materials(M3Document.load(target))[0]
        self.assertEqual(record['layers']['diff']['path'],'Assets/Textures/shared.dds')
        self.assertEqual(record['layers']['norm']['path'],'Assets/Textures/shared_normal.dds')
        color=(target.parent/record['layers']['diff']['path']).read_bytes()
        normal=(target.parent/record['layers']['norm']['path']).read_bytes()
        self.assertNotEqual(color,normal)
        self.assertEqual(normal[84:88],b'DXT5')
        for relative in (record['layers']['diff']['path'],record['layers']['norm']['path']):
            self.assertEqual((target.parent/relative).read_bytes(),(Path(scene['sc2_m3_commit_path'])/relative).read_bytes())
        first=target.read_bytes();exporter.export_m3(bpy.context,self.arm,str(target))
        self.assertEqual(target.read_bytes(),first)

    def test_unconnected_unlabelled_images_are_not_dependencies(self):
        unused=self.image('unused.png',(1.,0.,0.,1.));used=self.image('used.png',(0.,1.,0.,1.))
        tree=self.mat.node_tree;shader=next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED')
        a=tree.nodes.new('ShaderNodeTexImage');a.image=unused
        b=tree.nodes.new('ShaderNodeTexImage');b.image=used
        tree.links.new(b.outputs['Color'],shader.inputs['Base Color'])
        self.assertEqual([(s,Path(p).name) for m,s,p,i,n in dds_write.sources(self.arm)],[('diff','used.png')])

    def test_shared_node_image_is_split_per_color_space_and_undoes_on_failure(self):
        image=self.image('shared-node.png',(.8,.4,.2,1.));tree=self.mat.node_tree
        diffuse=tree.nodes.new('ShaderNodeTexImage');diffuse.label='diff';diffuse.image=image
        normal=tree.nodes.new('ShaderNodeTexImage');normal.label='norm';normal.image=image
        shader=next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED')
        tree.links.new(diffuse.outputs['Color'],shader.inputs['Base Color'])
        normal_map=tree.nodes.new('ShaderNodeNormalMap');tree.links.new(normal.outputs['Color'],normal_map.inputs['Color'])
        tree.links.new(normal_map.outputs['Normal'],shader.inputs['Normal'])
        scene=bpy.context.scene;scene[dds_write.MAKE_DDS_PROP]=True;scene[dds_write.PACKAGE_PROP]=True
        target=Path(self.folder.name)/'node.m3'
        from unittest.mock import patch
        from sc2_m3.blender import export_settings
        scene[export_settings.COMMIT_PROP]=str(Path(self.folder.name)/'commit')
        with patch.object(export_settings,'commit',side_effect=OSError('late commit failure')):
            with self.assertRaisesRegex(OSError,'late commit failure'):exporter.export_m3(bpy.context,self.arm,str(target))
        self.assertIs(diffuse.image,image);self.assertIs(normal.image,image)
        self.assertEqual(image.filepath,str(Path(self.folder.name)/'shared-node.png'))
        exporter.export_m3(bpy.context,self.arm,str(target))
        self.assertIsNot(diffuse.image,normal.image)
        record=core_materials.read_materials(M3Document.load(target))[0]
        self.assertEqual(record['layers']['diff']['path'],'Assets/Textures/shared-node.dds')
        self.assertEqual(record['layers']['norm']['path'],'Assets/Textures/shared-node_normal.dds')
        self.assertEqual((target.parent/record['layers']['diff']['path']).read_bytes()[84:88],b'DXT1')
        self.assertEqual((target.parent/record['layers']['norm']['path']).read_bytes()[84:88],b'DXT5')
