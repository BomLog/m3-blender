"""User-facing authoring operators write the same fields as the exporter."""
import tempfile
import unittest
from pathlib import Path

import bpy
from blender_support import setup
from sc2_m3.blender import nodes,exporter,node_parameters
from sc2_m3.core.document import M3Document


class TestAuthoringUI(unittest.TestCase):
    def setUp(self):
        setup()
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path=str(Path(self.folder.name)/'unit.m3')
        bpy.ops.mesh.primitive_cube_add()
        self.mat=bpy.data.materials.new('Surface')
        bpy.context.object.data.materials.append(self.mat)
        bpy.ops.sc2_m3.convert_to_m3(filepath=self.path,export_animation=False)
        self.arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        self.bone=self.arm.data.bones[0].name

    def test_particle_parameter_dialog_operator_writes_rate_size_and_color(self):
        bpy.context.view_layer.objects.active=self.arm
        self.assertEqual(bpy.ops.sc2_m3.add_node(kind='particle',bone=self.bone),{'FINISHED'})
        self.assertEqual(bpy.context.object.get(nodes.NODE_PROP),'particle')
        self.assertEqual(bpy.ops.sc2_m3.node_settings(bone=self.bone,
            particle_emit_rate=12.,particle_size=(.1,.5,1.),particle_color_init=(1.,.5,0.,1.)),{'FINISHED'})
        doc=exporter.build_document(bpy.context,self.arm)
        part=doc[doc.model.particle_systems][0]
        self.assertEqual(part.emit_rate.default,12.)
        self.assertAlmostEqual(part.size.default.x,.1,places=5)
        self.assertEqual(part.color_init.default.g,128)

    def test_dialog_fields_have_exportable_schema_targets(self):
        aliases={'material','fov','near','far','aspect','shape','size','velocity'}
        from sc2_m3.core.schema import structures
        tags={'light':'LITE','camera':'CAM_','force':'FOR_','projection':'PROJ','particle':'PAR_',
              'particle_copy':'PARC',
              'ribbon':'RIB_','spline_ribbon':'RIB_','physics':'PHRB','joint':'PHYJ',
              'warp':'WRP_','shadow_box':'SHBX','billboard':'BBSC','ik':'IKJT'}
        for kind,parameters in node_parameters.PARAMETERS.items():
            desc=structures[tags[kind]].get_version(nodes.SECTION_VERSION[kind])
            bit_fields=set(desc.fields['additional_flags'].bit_mask_map or ()) if (kind=='particle' and 'additional_flags' in desc.fields) else set()
            for key in parameters:
                self.assertTrue(key in desc.fields or key in aliases or key in bit_fields,(kind,key))

    def test_material_layer_operator_exports_selected_constant_slot(self):
        self.assertEqual(bpy.ops.sc2_m3.material_layer(material=self.mat.name,slot='emis1',
            constant=True,color=(.25,.5,1.,1.),uv_source='1',uv_tiling=(2.,3.)),{'FINISHED'})
        doc=exporter.build_document(bpy.context,self.arm)
        material=doc[doc.model.materials_standard][0]
        layer=doc[material.layer_emis1][0]
        self.assertTrue(layer.flags & 0x400)
        self.assertEqual(layer.color_value.default.r,64)
        self.assertEqual(layer.uv_source,1)
        self.assertEqual((layer.uv_tiling.default.x,layer.uv_tiling.default.y),(2.,3.))

    def test_local_texture_path_becomes_game_relative_path(self):
        bpy.ops.sc2_m3.material_layer(material=self.mat.name,slot='diff',
            path='E:/Art/paint.dds',constant=False)
        doc=exporter.build_document(bpy.context,self.arm)
        material=doc[doc.model.materials_standard][0]
        layer=doc[material.layer_diff][0]
        self.assertEqual(doc[layer.color_bitmap].content_to_string(),'Assets/Textures/paint.dds')


if __name__=='__main__':unittest.main()
