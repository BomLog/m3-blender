# -*- coding: utf-8 -*-
"""Material import in Blender, and writing edits back on export."""

import unittest

import bpy

from blender_support import import_model, model_meshes, sample, setup, tmp_path

from sc2_m3.blender import exporter, materials
from sc2_m3.core.document import M3Document


def material_text(doc, material_index=0):
    from sc2_m3.core import materials as core_materials
    return core_materials.read_materials(doc)[material_index]


class TestBlenderMaterials(unittest.TestCase):

    def setUp(self):
        setup()

    def test_material_gets_textures(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        armature = import_model(path)
        mesh = model_meshes(armature)[0]
        material = mesh.material_slots[0].material

        self.assertIsNotNone(material)
        self.assertEqual(material.name, 'marine')

        bsdf = material.node_tree.nodes.get('Principled BSDF')
        self.assertTrue(bsdf.inputs['Base Color'].is_linked)
        self.assertTrue(bsdf.inputs['Normal'].is_linked)

        images = [node.image for node in material.node_tree.nodes
                  if node.bl_idname == 'ShaderNodeTexImage']
        self.assertEqual(len(images), 2)
        self.assertTrue(all(image.size[0] > 0 for image in images))

        diffuse = next(image for image in images if 'diffuse' in image.name.lower())
        self.assertEqual(diffuse.colorspace_settings.name, 'sRGB')
        normal = next(image for image in images if 'normal' in image.name.lower())
        self.assertEqual(normal.colorspace_settings.name, 'Non-Color')

    def test_surface_is_connected(self):
        """A material whose output is not wired renders black; guard against it."""
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        armature = import_model(path)
        mesh = model_meshes(armature)[0]
        material = mesh.material_slots[0].material

        output = next(node for node in material.node_tree.nodes
                      if node.bl_idname == 'ShaderNodeOutputMaterial')
        self.assertTrue(output.inputs['Surface'].is_linked)
        source = output.inputs['Surface'].links[0].from_node
        self.assertEqual(source.bl_idname, 'ShaderNodeBsdfPrincipled')

    def test_diffuse_colour_follows_the_texture(self):
        """Solid-mode colour is sampled from the diffuse texture, not left grey."""
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        armature = import_model(path)
        mesh = model_meshes(armature)[0]
        material = mesh.material_slots[0].material

        colour = material.diffuse_color
        self.assertNotAlmostEqual(colour[0], 0.8, places=2)
        self.assertGreater(colour[0], 0.0)

    def test_finds_nodes_in_a_translated_ui(self):
        """Node labels are translated on a Chinese Blender; lookups must use bl_idname."""
        from sc2_m3.blender.materials import _find_node

        material = bpy.data.materials.new('Localised')
        if material.node_tree is None:
            material.use_nodes = True
        nodes = material.node_tree.nodes
        for node in nodes:
            if node.bl_idname == 'ShaderNodeBsdfPrincipled':
                node.name = '原理化 BSDF'
            elif node.bl_idname == 'ShaderNodeOutputMaterial':
                node.name = '材质输出'

        # the English labels must be gone, yet the type lookup still works
        self.assertIsNone(nodes.get('Principled BSDF'))
        self.assertIsNotNone(_find_node(nodes, 'ShaderNodeBsdfPrincipled'))
        self.assertIsNotNone(_find_node(nodes, 'ShaderNodeOutputMaterial'))

    def test_emissive_material_gets_emission(self):
        path = sample('Zealot.m3')
        if path is None:
            self.skipTest('Zealot.m3 not present')

        armature = import_model(path)
        emissive = [material for mesh in armature.children if mesh.type == 'MESH'
                    for material in (slot.material for slot in mesh.material_slots)
                    if material is not None
                    and material.node_tree.nodes.get('Principled BSDF')
                    and material.node_tree.nodes['Principled BSDF']
                    .inputs['Emission Color'].is_linked]
        self.assertTrue(emissive, 'expected at least one emissive material')

    def test_rename_is_written_back(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        armature = import_model(path)
        mesh = model_meshes(armature)[0]
        mesh.material_slots[0].material.name = 'marine_edited'

        out = tmp_path('material_rename.m3')
        exporter.export_m3(bpy.context, armature, out)

        record = material_text(M3Document.load(out))
        self.assertEqual(record['name'], 'marine_edited')

    def test_untouched_material_keeps_original_strings(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        armature = import_model(path)
        out = tmp_path('material_same.m3')
        exporter.export_m3(bpy.context, armature, out)

        original = material_text(M3Document.load(str(path)))
        written = material_text(M3Document.load(out))
        self.assertEqual(original['name'], written['name'])
        for slot, layer in original['layers'].items():
            self.assertEqual(written['layers'][slot]['path'], layer['path'])

    def test_swapped_texture_is_written_back(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        replacement = sample('Zealot.m3')
        if replacement is None:
            self.skipTest('Zealot.m3 not present')

        armature = import_model(path)
        mesh = model_meshes(armature)[0]
        material = mesh.material_slots[0].material

        diffuse_node = next(node for node in material.node_tree.nodes
                            if node.bl_idname == 'ShaderNodeTexImage'
                            and node.label.endswith('[diff]'))
        texture = (path.parent / 'Assets' / 'Textures' / 'Zealot_Diffuse.dds')
        if not texture.is_file():
            self.skipTest('Zealot_Diffuse.dds not extracted')
        diffuse_node.image = bpy.data.images.load(str(texture), check_existing=True)

        out = tmp_path('material_swapped.m3')
        exporter.export_m3(bpy.context, armature, out)

        record = material_text(M3Document.load(out))
        self.assertEqual(record['layers']['diff']['path'],
                         'Assets/Textures/Zealot_Diffuse.dds')


if __name__ == '__main__':
    unittest.main()
