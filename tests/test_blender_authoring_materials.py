"""Ordinary material/vertex data must be represented in the written M3."""
import tempfile
import unittest
from pathlib import Path
import bpy
from blender_support import setup, import_model, DATA
from sc2_m3.blender import scene_model, exporter
from sc2_m3.core import materials, vertexfmt
from sc2_m3.core.document import M3Document


class TestAuthoringMaterials(unittest.TestCase):
    def setUp(self):
        setup()
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'model.m3'
        bpy.ops.mesh.primitive_cube_add()
        self.mesh = bpy.context.object
        self.mat = bpy.data.materials.new('Surface')
        if self.mat.node_tree is None:
            self.mat.use_nodes = True
        self.mesh.data.materials.append(self.mat)

    def export(self):
        arm = scene_model.ensure_armature(bpy.context, [self.mesh])
        scene_model.prepare_archive(arm, str(self.path), [self.mesh])
        exporter.export_m3(bpy.context, arm, str(self.path))
        return M3Document.load(str(self.path))

    def test_constant_color_and_alpha_are_written(self):
        shader = self.mat.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value = (.2,.6,.8,1)
        shader.inputs['Alpha'].default_value = .4
        record = materials.read_materials(self.export())[0]
        self.assertIn('diff', record['layers'])
        self.assertTrue(record['layers']['diff']['constant'])
        for actual, expected in zip(record['layers']['diff']['color'][:3], (.2,.6,.8)):
            self.assertAlmostEqual(actual, expected, delta=1/255)
        self.assertIn('alpha1', record['layers'])

    def test_principled_roughness_and_metallic_convert_to_gloss_and_colored_specular(self):
        shader=self.mat.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value=(.7,.4,.1,1.)
        shader.inputs['Metallic'].default_value=1.;shader.inputs['Roughness'].default_value=.2
        record=materials.read_materials(self.export())[0]
        self.assertEqual(record['layers']['diff']['color'][:3],(0.,0.,0.))
        self.assertAlmostEqual(record['layers']['gloss']['color'][0],.8,delta=1/255)
        self.assertEqual(record['layers']['gloss']['channels'],3)
        for actual,expected in zip(record['layers']['spec']['color'][:3],(.7,.4,.1)):
            self.assertAlmostEqual(actual,expected,delta=1/255)

    def test_disabled_principled_emission_does_not_become_a_white_emissive_layer(self):
        self.mat['sc2_m3_standard']={'specularity':48.,'hdr_emis':1.}
        shader=self.mat.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Emission Color'].default_value=(1.,1.,1.,1.)
        shader.inputs['Emission Strength'].default_value=0.
        self.assertNotIn('emis1',materials.read_materials(self.export())[0]['layers'])

    def test_explicit_sc2_layers_and_uv_channels_are_written(self):
        for slot in ('diff','norm','spec','gloss','emis1','alpha1','decal'):
            node = self.mat.node_tree.nodes.new('ShaderNodeTexImage')
            node.image = bpy.data.images.new(slot+'.dds',width=4,height=4)
            node.image.filepath = '//'+slot+'.dds'
            node.label = '['+slot+']'
        uv = self.mesh.data.uv_layers.new(name='DecalUV')
        for item in uv.data: item.uv = (.2,.8)
        color = self.mesh.data.color_attributes.new(name='Color',type='FLOAT_COLOR',domain='CORNER')
        for item in color.data: item.color = (.2,.4,.6,.8)
        doc = self.export()
        record = materials.read_materials(doc)[0]
        self.assertTrue({'diff','norm','spec','gloss','emis1','alpha1','decal'} <= set(record['layers']))
        self.assertEqual(vertexfmt.uv_layer_count(doc.model.vertex_flags),2)
        self.assertTrue(vertexfmt.has_color(doc.model.vertex_flags))
        self.assertTrue(vertexfmt.has_tangent(doc.model.vertex_flags))
        desc = vertexfmt.vertex_description(doc.model.vertex_flags)
        raw = bytes(doc[doc.model.vertices])
        from sc2_m3.core.schema import M3StructureData
        vertex = M3StructureData(desc, buffer=raw)
        self.assertAlmostEqual(vertex.uv1.x*16/32768,.2,delta=.001)
        self.assertAlmostEqual(1-vertex.uv1.y*16/32768,.8,delta=.001)
        self.assertAlmostEqual(vertex.col.r/255,.2,delta=1/255)


class TestImportedMaterialAuthoring(unittest.TestCase):
    def setUp(self):
        setup()
        self.folder = tempfile.TemporaryDirectory(prefix='sc2m3_imported_material_')
        self.addCleanup(self.folder.cleanup)
        self.path = str(Path(self.folder.name) / 'edited.m3')

    def load(self, path=None):
        self.arm = import_model(path or DATA / 'Marine.m3')
        self.material = next(slot.material for obj in self.arm.children
                             if obj.type == 'MESH' and 'sc2_m3_region' in obj
                             for slot in obj.material_slots if slot.material)

    def write(self):
        exporter.export_m3(bpy.context, self.arm, self.path)
        return M3Document.load(self.path)

    def test_explicit_diffuse_path_and_color_override_imported_texture(self):
        self.load()
        self.material['sc2_m3_layer_diff'] = {'path': 'Assets/Textures/replacement.dds',
                                             'channels': 0, 'uv_source': 0}
        for _ in range(2):
            layer = materials.read_materials(self.write())[0]['layers']['diff']
            self.assertEqual(layer['path'], 'Assets/Textures/replacement.dds')
            self.assertFalse(layer['constant'])
        self.material['sc2_m3_layer_diff'] = {'constant': True, 'color': (.2, .4, .6, .8)}
        for _ in range(2):
            layer = materials.read_materials(self.write())[0]['layers']['diff']
            self.assertTrue(layer['constant'])
            self.assertFalse(layer['path'], 'Constant replacement must remove the old bitmap path')
            for actual, expected in zip(layer['color'], (.2, .4, .6, .8)):
                self.assertAlmostEqual(actual, expected, delta=1/255)

    def test_new_layer_can_be_disabled_after_export(self):
        self.load()
        self.material['sc2_m3_layer_decal'] = {'path': 'Assets/Textures/new_decal.dds'}
        first = materials.read_materials(self.write())[0]
        self.assertEqual(first['layers']['decal']['path'], 'Assets/Textures/new_decal.dds')
        self.material['sc2_m3_layer_decal'] = {'disabled': True}
        for _ in range(2):
            self.assertNotIn('decal', materials.read_materials(self.write())[0]['layers'])

    def test_editor_load_preserves_source_uv_flipbook_and_fresnel(self):
        from sc2_m3.blender import material_authoring
        doc = M3Document.load(DATA / 'Marine.m3')
        standard = doc[doc.model.materials_standard][0]
        standard.specularity, standard.hdr_spec, standard.hdr_emis = 18, 2, 3
        layer = doc[standard.layer_diff][0]
        layer.uv_offset.default.x, layer.uv_offset.default.y = .125, -.25
        layer.uv_tiling.default.x, layer.uv_tiling.default.y = 2, 3
        layer.uv_angle.default.x, layer.uv_angle.default.y, layer.uv_angle.default.z = .1, .2, .3
        layer.uv_flipbook_rows, layer.uv_flipbook_cols = 4, 8
        layer.fresnel_type, layer.fresnel_exponent = 1, 6
        layer.fresnel_min, layer.fresnel_max_offset = .2, .7
        source = Path(self.folder.name) / 'source.m3'
        source.write_bytes(doc.to_bytes())
        self.load(source)
        record = material_authoring.editable_record(self.material, self.arm)
        self.assertEqual((record['specularity'], record['hdr_spec'], record['hdr_emis']), (18, 2, 3))
        expected = {'uv_offset': (.125, -.25), 'uv_tiling': (2, 3), 'uv_angle': (.1, .2, .3),
                    'uv_flipbook_rows': 4, 'uv_flipbook_cols': 8, 'fresnel_type': 1,
                    'fresnel_exponent': 6, 'fresnel_min': .2, 'fresnel_max_offset': .7}
        for name, wanted in expected.items():
            actual = record['layers']['diff'][name]
            if isinstance(wanted, tuple):
                for value, target in zip(actual, wanted):
                    self.assertAlmostEqual(value, target, places=5)
            else:
                self.assertAlmostEqual(actual, wanted, places=5)
        self.material['sc2_m3_layer_diff'] = {'path': 'Assets/Textures/replacement.dds'}
        edited = material_authoring.editable_record(self.material, self.arm)
        self.assertEqual(edited['layers']['diff']['path'], 'Assets/Textures/replacement.dds')
        self.assertEqual(edited['layers']['diff']['uv_tiling'], (2, 3))
