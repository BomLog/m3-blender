"""Independent mip decoding and lifecycle checks for same-source texture variants."""
import json
import struct
import unittest
from pathlib import Path
from unittest.mock import patch
import bpy
from sc2_m3.blender import dds_write,exporter,export_settings
from sc2_m3.core.document import M3Document
from sc2_m3.core import materials as core_materials
import test_blender_dds_pipeline as base


class TestTextureColorspaces(unittest.TestCase):
    setUp=base.TestTexturePackage.setUp
    image=base.TestTexturePackage.image

    def configure(self):
        source=self.image('shared.png',(0.,0.,0.,1.))
        source.pixels=[v for y in range(8) for x in range(8)
                       for v in ((1.,1.,1.,1.) if x%2 else (0.,0.,0.,1.))]
        source.save()
        self.nodes={}
        for slot,space in (('diff','sRGB'),('emis1','Non-Color'),('spec','Linear Rec.709')):
            image=bpy.data.images.load(source.filepath,check_existing=False)
            image.colorspace_settings.name=space
            node=self.mat.node_tree.nodes.new('ShaderNodeTexImage');node.label=slot;node.image=image
            self.nodes[slot]=node
        scene=bpy.context.scene
        scene[dds_write.MAKE_DDS_PROP]=True;scene[dds_write.PACKAGE_PROP]=True
        scene[dds_write.FORMAT_PROP]='RGBA8'
        scene[export_settings.COMMIT_PROP]=str(Path(self.folder.name)/'commit')

    def write(self):
        exporter.export_m3(bpy.context,self.arm,self.path)
        return {slot:layer['path'] for slot,layer in
                core_materials.read_materials(M3Document.load(self.path))[0]['layers'].items()
                if not layer['constant'] and layer['path']}

    def snapshot(self):
        root=Path(self.folder.name)
        return {p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob('*') if p.is_file()}

    def test_independent_space_mips_commit_repeat_and_saved_reopen(self):
        self.configure();paths=self.write();root=Path(self.folder.name)
        self.assertEqual(len(set(paths.values())),3)
        expected={'diff':188,'emis1':128,'spec':128}
        for slot,value in expected.items():
            data=(root/paths[slot]).read_bytes()
            self.assertEqual(struct.unpack_from('<I',data,28)[0],4)
            # RGBA8 first mip follows the 8*8*4 base pixels. Raw DDS is BGRA.
            self.assertLessEqual(abs(data[128+8*8*4]-value),1)
            self.assertEqual(data,(root/'commit'/paths[slot]).read_bytes())
        before=self.snapshot();self.assertEqual(self.write(),paths);self.assertEqual(self.snapshot(),before)
        source_list=dds_write.sources(self.arm)
        with patch.object(dds_write,'sources',return_value=list(reversed(source_list))):
            self.assertEqual(self.write(),paths)
        self.assertEqual(self.snapshot(),before)
        blend=root/'spaces.blend';bpy.ops.wm.save_as_mainfile(filepath=str(blend))
        bpy.ops.wm.open_mainfile(filepath=str(blend))
        self.arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        self.mat=bpy.data.materials['Hull']
        self.assertEqual(self.write(),paths)
        for name,data in before.items():self.assertEqual((root/name).read_bytes(),data)

    def test_space_change_and_role_removal_retarget_nodes_with_rollback(self):
        self.configure();self.write();root=Path(self.folder.name)
        self.mat.node_tree.nodes.remove(self.nodes['diff'])
        self.mat.node_tree.nodes.remove(self.nodes['spec'])
        node=self.nodes['emis1'];old_path=node.image.filepath
        node.image.colorspace_settings.name='sRGB'
        before=self.snapshot();pixels=tuple(node.image.pixels[:])
        with patch.object(export_settings,'commit',side_effect=OSError('late failure')):
            with self.assertRaisesRegex(OSError,'late failure'):self.write()
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(node.image.filepath,old_path)
        self.assertEqual(node.image.colorspace_settings.name,'sRGB')
        self.assertEqual(tuple(node.image.pixels[:]),pixels)
        paths=self.write()
        self.assertEqual(paths['emis1'],'Assets/Textures/shared.dds')
        self.assertEqual(Path(node.image.filepath).name,'shared.dds')
        self.assertLessEqual(abs((root/paths['emis1']).read_bytes()[128+8*8*4]-188),1)
        again=self.snapshot();self.write();self.assertEqual(self.snapshot(),again)

    def test_new_variant_name_collision_preserves_all_files_and_nodes(self):
        self.configure()
        extra=self.image('shared_noncolor.png',(.1,.3,.5,1.))
        node=self.mat.node_tree.nodes.new('ShaderNodeTexImage');node.label='emis2';node.image=extra
        before=self.snapshot();paths={n:n.image.filepath for n in self.nodes.values()}
        with self.assertRaisesRegex(ValueError,'冲突'):self.write()
        self.assertEqual(self.snapshot(),before)
        self.assertEqual({n:n.image.filepath for n in self.nodes.values()},paths)

    def test_explicit_layers_can_select_colorspace(self):
        self.configure()
        source=str(Path(self.folder.name)/'shared.png')
        for slot,space in (('diff','sRGB'),('emis1','Non-Color'),('spec','Linear Rec.709')):
            self.mat['sc2_m3_layer_'+slot]={'path':source,'constant':False,'channels':0,'colorspace':space}
        paths=self.write();self.assertEqual(len(set(paths.values())),3)
        saved=json.loads(self.mat[dds_write.PROVENANCE])
        self.assertEqual(saved['emis1']['colorspace'],'Non-Color')
        self.assertEqual(saved['spec']['colorspace'],'Linear Rec.709')
        self.assertEqual(self.write(),paths)

    def test_unsupported_space_rejected_before_output(self):
        self.configure()
        self.mat['sc2_m3_layer_diff']={'path':str(Path(self.folder.name)/'shared.png'),
            'constant':False,'colorspace':'Unverified custom space'}
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,'色彩空间'):self.write()
        self.assertEqual(self.snapshot(),before)

    def test_dialog_space_does_not_change_other_image_users(self):
        self.configure();source=str(Path(self.folder.name)/'shared.png')
        original=self.nodes['diff'].image;space=original.colorspace_settings.name
        result=bpy.ops.sc2_m3.material_layer(material=self.mat.name,slot='emis1',
            path=source,constant=False,colorspace='Non-Color')
        self.assertEqual(result,{'FINISHED'})
        self.assertEqual(original.colorspace_settings.name,space)
        self.assertEqual(self.mat['sc2_m3_layer_emis1']['colorspace'],'Non-Color')
        self.assertEqual(self.nodes['emis1'].image.colorspace_settings.name,'Non-Color')
        paths=self.write();self.assertEqual(len(set(paths.values())),3)

    def test_adding_normal_role_retargets_existing_dds_and_deduplicates_same_space(self):
        self.configure();self.write()
        self.mat['sc2_m3_layer_norm']={'path':str(Path(self.folder.name)/'shared.png'),'constant':False}
        same=self.mat.node_tree.nodes.new('ShaderNodeTexImage');same.label='emis2';same.image=self.nodes['diff'].image
        paths=self.write();self.assertEqual(paths['diff'],paths['emis2'])
        self.assertEqual(len(set(paths.values())),4)
        self.assertTrue(paths['norm'].endswith('_normal.dds'))
        first=self.snapshot();self.write();self.assertEqual(self.snapshot(),first)
