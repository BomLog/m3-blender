"""Engine preview bundles preserve authoring and never commit source assets."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET

import bpy
from blender_support import setup, import_model, DATA, model_meshes
from sc2_m3.blender import editor_preview as preview, archive, animations, exporter
from sc2_m3.core.document import M3Document
from sc2_m3.core import animations as core_animations


class TestEditorPreview(unittest.TestCase):
    def setUp(self):
        setup()
        self.temp = tempfile.TemporaryDirectory(prefix='sc2 preview ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_actor_clearance_uses_mesh_bottom_without_moving_the_mesh(self):
        bpy.ops.mesh.primitive_cube_add(size=4)
        bpy.context.active_object.data.uv_layers.new(name='uv0')
        self.assertEqual(bpy.ops.sc2_m3.convert_to_m3(filepath=str(self.root / 'prop.m3')), {'FINISHED'})
        bpy.context.scene.sc2_m3_preview_clearance = 1.25
        result = preview.prepare(bpy.context, directory=self.root)
        actor, = ET.parse(result['cutscene']).getroot()
        doc = M3Document.load(result['assets'][0]['path'])
        self.assertAlmostEqual(doc.model.boundings.min.z, -2)
        self.assertEqual(actor.get('followTerrain'), '1')
        self.assertAlmostEqual(float(actor.get('followTerrainOffset')), 3.25)

    def test_marine_keeps_the_four_game_texture_references_with_local_dds_present(self):
        import_model(DATA / 'Marine.m3')
        expected = {'Assets/Textures/' + filename for filename in (
            'marine_diffuse_blood.dds', 'Decal_Terran_0000_01.dds',
            'Marine_Specular_Blood.dds', 'Marine_Normal_Blood.dds')}
        self.assertTrue(all((DATA / path).is_file() for path in expected))
        result = preview.prepare(bpy.context, directory=self.root)
        doc = M3Document.load(result['assets'][0]['path'])
        paths = {core_animations.text_of(doc[layer.color_bitmap]) for section in doc
                 if section.desc.history.name == 'LAYR' for layer in section if layer.color_bitmap.entries}
        self.assertEqual(paths - {''}, expected)
        self.assertEqual(set(result['game_texture_paths']), expected)
        self.assertEqual(result['texture_imports'], [])

    def test_explicit_dds_override_keeps_its_bytes_even_with_a_stock_filename(self):
        arm = import_model(DATA / 'Marine.m3')
        mat = model_meshes(arm)[0].data.materials[0]
        replacement = self.root / 'marine_diffuse_blood.dds'
        replacement.write_bytes((DATA / 'Assets/Textures/Decal_Terran_0000_01.dds').read_bytes())
        mat['sc2_m3_layer_diff'] = {'path': str(replacement), 'constant': False}
        result = preview.prepare(bpy.context, directory=self.root)
        texture, = result['texture_imports']
        doc = M3Document.load(result['assets'][0]['path'])
        layer = doc[doc[doc.model.materials_standard][0].layer_diff][0]
        self.assertEqual(core_animations.text_of(doc[layer.color_bitmap]), texture)
        staged = Path(result['cutscene']).parent / 'Base.SC2Assets' / texture
        self.assertEqual(staged.read_bytes(), replacement.read_bytes())

    def test_current_model_bundle_animation_and_no_commit(self):
        arm = import_model(DATA / 'Marine.m3')
        animations.assign_clip(arm, 'Walk')
        before = archive.load(arm)
        action = arm.animation_data.action
        scene = bpy.context.scene
        scene.frame_set(12, subframe=.25)
        scene['sc2_m3_commit_path'] = str(self.root / 'do-not-commit')
        scene['sc2_m3_make_dds'] = True
        result = preview.prepare(bpy.context, directory=self.root)
        self.assertFalse((self.root / 'do-not-commit').exists())
        self.assertEqual(archive.load(arm), before)
        self.assertEqual(arm.animation_data.action, action)
        self.assertEqual((scene.frame_current, scene.frame_subframe), (12, .25))
        self.assertEqual(result['assets'][0]['clip']['name'], 'Walk')
        doc = M3Document.load(result['assets'][0]['path'])
        self.assertIn('Walk', [c.name for c in core_animations.read_clips(doc)])
        root = ET.parse(result['cutscene']).getroot()
        self.assertEqual(root[0].get('modelPath'), result['assets'][0]['path'])
        self.assertFalse(result['editor_load_verified'])
        self.assertEqual(scene[preview.LAST_PROP], result['cutscene'])

    def test_selected_descendants_deduplicate_and_scene_scope(self):
        first = import_model(DATA / 'Marine.m3')
        second = import_model(DATA / 'Marine.m3')
        bpy.ops.object.select_all(action='DESELECT')
        for obj in (first, model_meshes(first)[0]):
            obj.select_set(True)
        self.assertEqual(preview.models(bpy.context, 'SELECTED'), [first])
        self.assertEqual(set(preview.models(bpy.context, 'SCENE')), {first, second})
        result = preview.prepare(bpy.context, scope='SCENE', directory=self.root)
        self.assertEqual(len(result['assets']), 2)
        self.assertEqual(len({a['path'] for a in result['assets']}), 2)
        root = ET.parse(result['cutscene']).getroot()
        self.assertEqual([node.tag for node in root], ['CCutsceneNodeActor'] * 2)

    def test_failure_rolls_back_whole_bundle_and_keeps_previous_preview(self):
        import_model(DATA / 'Marine.m3'); import_model(DATA / 'Marine.m3')
        bpy.context.scene[preview.LAST_PROP] = 'previous.SC2Cutscene'
        original = exporter.build_document
        calls = []
        def fail_second(context, arm):
            calls.append(arm)
            if len(calls) == 2:
                raise ValueError('injected second model failure')
            return original(context, arm)
        with patch.object(exporter, 'build_document', side_effect=fail_second):
            with self.assertRaisesRegex(ValueError, 'injected'):
                preview.prepare(bpy.context, 'SCENE', directory=self.root)
        self.assertEqual(list(self.root.rglob('*.m3')), [])
        self.assertEqual(list(self.root.rglob('*.SC2Cutscene')), [])
        self.assertEqual(bpy.context.scene[preview.LAST_PROP], 'previous.SC2Cutscene')

    def test_add_updates_the_open_scene_and_keeps_the_first_model(self):
        marine = import_model(DATA / 'Marine.m3')
        animations.assign_clip(marine, 'Walk')
        first = preview.prepare(bpy.context, directory=self.root)
        opened = Path(first['cutscene'])
        before = opened.read_bytes()
        old_model = Path(first['assets'][0]['path'])
        old_bytes = old_model.read_bytes()
        zealot = import_model(DATA / 'Zealot.m3')
        animations.assign_clip(zealot, 'Stand')
        added = preview.prepare_add(bpy.context, directory=self.root)
        self.assertEqual(added['cutscene'], str(opened))
        self.assertEqual(bpy.context.scene[preview.LAST_PROP], str(opened))
        actors = list(ET.parse(opened).getroot())
        self.assertEqual([actor.get('name') for actor in actors], ['Marine', 'Zealot'])
        self.assertEqual([actor.find('.//CCutsceneElementAnim').get('anim') for actor in actors], ['Walk', 'Stand'])
        self.assertEqual([asset['path'] for asset in json.loads(opened.with_name('preview.json').read_text('utf8'))['assets']],
                         [actor.get('modelPath') for actor in actors])
        self.assertEqual(old_model.read_bytes(), old_bytes)
        self.assertEqual(opened.with_name('Previous.SC2Cutscene').read_bytes(), before)

    def test_add_failure_preserves_open_scene_and_manifest(self):
        import_model(DATA / 'Marine.m3')
        first = preview.prepare(bpy.context, directory=self.root)
        opened = Path(first['cutscene'])
        before = {path: path.read_bytes() for path in opened.parent.rglob('*') if path.is_file()}
        import_model(DATA / 'Zealot.m3')
        write = preview.ExportTransaction.write
        def reject_scene(transaction, path, data):
            if Path(path) == opened:
                raise OSError('scene locked')
            write(transaction, path, data)
        with patch.object(preview.ExportTransaction, 'write', reject_scene):
            with self.assertRaisesRegex(OSError, 'scene locked'):
                preview.prepare_add(bpy.context, directory=self.root)
        self.assertEqual({path: path.read_bytes() for path in opened.parent.rglob('*') if path.is_file()}, before)
        self.assertEqual(bpy.context.scene[preview.LAST_PROP], str(opened))

    def test_png_is_encoded_in_cache_without_source_or_material_mutation(self):
        arm = import_model(DATA / 'Marine.m3')
        mesh = model_meshes(arm)[0]; mat = mesh.data.materials[0]
        image = bpy.data.images.new('Preview PNG', width=4, height=4)
        image.generated_color = (.2, .4, .8, 1)
        source = self.root / 'source.png'
        image.filepath_raw = str(source); image.file_format = 'PNG'; image.save()
        mat['sc2_m3_layer_diff'] = {'path': str(source), 'constant': False, 'channels': 0}
        before = source.read_bytes(); images = set(bpy.data.images)
        result = preview.prepare(bpy.context, directory=self.root / 'cache')
        self.assertEqual(source.read_bytes(), before)
        self.assertFalse(source.with_suffix('.dds').exists())
        self.assertEqual(mat['sc2_m3_layer_diff']['path'], str(source))
        self.assertEqual(set(bpy.data.images), images)
        doc = M3Document.load(result['assets'][0]['path'])
        paths = [core_animations.text_of(doc[layer.color_bitmap]) for section in doc
                 if section.desc.history.name == 'LAYR' for layer in section if layer.color_bitmap.entries]
        self.assertFalse(any(Path(p).is_absolute() for p in paths))
        imports = result['texture_imports']
        self.assertEqual(len(imports), 1)
        self.assertIn(imports[0], paths)
        self.assertTrue(imports[0].startswith('Assets/Textures/'))
        staged = Path(result['cutscene']).parent / 'Base.SC2Assets' / imports[0]
        self.assertTrue(staged.read_bytes().startswith(b'DDS '))

    def test_missing_local_texture_prevents_broken_preview(self):
        arm = import_model(DATA / 'Marine.m3')
        mat = model_meshes(arm)[0].data.materials[0]
        mat['sc2_m3_layer_diff'] = {'path': str(self.root / 'missing.dds'), 'constant': False}
        with self.assertRaisesRegex(ValueError, '贴图不存在'):
            preview.prepare(bpy.context, directory=self.root)
        self.assertEqual(list(self.root.rglob('*.SC2Cutscene')), [])

    def test_empty_selection_and_bad_template_write_nothing(self):
        with self.assertRaises(ValueError):
            preview.prepare(bpy.context, directory=self.root)
        import_model(DATA / 'Marine.m3')
        template = self.root / 'bad.SC2Cutscene'; template.write_text('<wrong/>')
        with self.assertRaises(ValueError):
            preview.prepare(bpy.context, template=str(template), directory=self.root)
        self.assertEqual(list(self.root.iterdir()), [template])

    def test_operator_offline_and_launch_uses_argument_list(self):
        import_model(DATA / 'Marine.m3')
        original = preview.prepare
        def prepare(*args, **kwargs):
            return original(*args, **kwargs, directory=self.root)
        with patch.object(preview, 'prepare', side_effect=prepare), patch.object(preview, 'launch') as launch:
            self.assertEqual(bpy.ops.sc2_m3.editor_preview(open_editor=False), {'FINISHED'})
            launch.assert_not_called()
        scene_path = bpy.context.scene[preview.LAST_PROP]
        with patch.object(preview, '_editor_running', return_value=False), patch.object(preview.subprocess, 'Popen') as popen:
            preview.launch(scene_path, self.root / 'Editor with spaces.exe')
        self.assertEqual(popen.call_args.args[0][1:], ['-cutscene', str(Path(scene_path).resolve())])
        self.assertFalse(popen.call_args.kwargs['shell'])

    def test_existing_editor_only_generates_bundle(self):
        import_model(DATA / 'Marine.m3')
        with (patch.object(preview, 'executable', return_value=self.root / 'Editor.exe'),
              patch.object(preview.tempfile, 'gettempdir', return_value=str(self.root)),
              patch.object(preview, '_editor_running', return_value=True),
              patch.object(preview.subprocess, 'Popen') as popen):
            result = bpy.ops.sc2_m3.editor_preview(open_editor=True)
        self.assertEqual(result, {'FINISHED'})
        self.assertTrue(Path(bpy.context.scene[preview.LAST_PROP]).is_file())
        popen.assert_not_called()

    def test_ui_and_registration(self):
        from test_blender_menu_workflow import Layout
        from types import SimpleNamespace
        from sc2_m3 import editor_preview_ui
        layout = Layout()
        editor_preview_ui.SC2M3_PT_editor_preview.draw(SimpleNamespace(layout=layout), bpy.context)
        calls = [i for i in layout.items if i[0] == 'operator' and i[1] == 'sc2_m3.editor_preview']
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(not i[2] for i in calls))
        import_model(DATA / 'Marine.m3'); layout = Layout()
        editor_preview_ui.SC2M3_PT_editor_preview.draw(SimpleNamespace(layout=layout), bpy.context)
        self.assertTrue(all(i[2] for i in layout.items if i[0] == 'operator' and i[1] == 'sc2_m3.editor_preview'))
