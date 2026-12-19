import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from _bootstrap import load_core
load_core()
from m3core import cutscene


class TestCutscene(unittest.TestCase):
    def test_default_preview_follows_the_editor_terrain(self):
        asset = {'name': 'Marine', 'path': 'marine.m3', 'clip': {'name': 'Walk', 'duration': 667}}
        root = ET.fromstring(cutscene.build([asset]))
        self.assertEqual([node.tag for node in root], ['CCutsceneNodeActor'])
        self.assertEqual(root[0].get('position'), '0,0,0')
        self.assertEqual(root[0].get('followTerrain'), '1')
        self.assertEqual(float(root[0].get('followTerrainOffset')), 0.0)
        self.assertEqual(root[0].find('.//CCutsceneElementAnim').get('anim'), 'Walk')

    def test_actor_animation_and_guid_types(self):
        root = ET.fromstring(cutscene.build([{'name': '模型 & <A>', 'path': 'model.m3',
                                             'clip': {'name': 'Stand', 'duration': 1234}}]))
        self.assertEqual(root.attrib, {'cutsceneVersion': '1.200000'})
        node = root[0]
        self.assertEqual(node.get('name'), '模型 & <A>')
        self.assertEqual(node.get('fromArchive'), '0')
        self.assertEqual(node.find('CCutsceneElementObject').get('duration'), '1234')
        self.assertEqual(node.find('.//CCutsceneElementAnim').get('anim'), 'Stand')
        ids = []
        for element in root.iter():
            if 'guid' not in element.attrib:
                continue
            value = int(element.get('guid')); ids.append(value)
            self.assertEqual(value >> 62, 2 if 'Node' in element.tag else 1)
        self.assertEqual(len(set(ids)), len(ids))

    def test_default_animation_matches_original(self):
        clips = [SimpleNamespace(name=n, start_ms=100, end_ms=650) for n in ('Walk', 'Stand Work')]
        self.assertEqual(cutscene.choose_clip(clips), {'name': 'Stand Work', 'duration': 550})
        self.assertEqual(cutscene.choose_clip(clips, 'Walk')['name'], 'Walk')
        self.assertIsNone(cutscene.choose_clip([]))
        node = ET.fromstring(cutscene.build([{'name': 'Static', 'path': 'model.m3'}]))[0]
        self.assertEqual(node[0].get('duration'), '5000')
        self.assertIsNone(node.find('CCutsceneNodeAnimLayer'))

    def test_template_preserves_environment_and_does_not_overwrite_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'template.SC2Cutscene'
            original = b'<CutsceneState cutsceneVersion="1.3"><CCutsceneNodeCamera name="Camera"/><CCutsceneNodeActor name="Ship" position="1,2,3" modelPath="old.m3" fromArchive="0"><CCutsceneNodeAnimLayer name="custom"/></CCutsceneNodeActor><CCutsceneNodeActor name="Other" modelPath="other.m3" fromArchive="0"/></CutsceneState>'
            path.write_bytes(original)
            root = ET.fromstring(cutscene.build([{'name': 'Ship', 'path': 'new.m3'},
                                                {'name': 'Added', 'path': 'added.m3'}], path))
            self.assertEqual(path.read_bytes(), original)
            self.assertIsNotNone(root.find('CCutsceneNodeCamera'))
            self.assertIsNone(root.find('CCutsceneNodeDirector'))
            self.assertEqual(root[1].get('position'), '1,2,3')
            self.assertIsNone(root[1].get('followTerrain'))
            self.assertEqual(root[-1].get('followTerrain'), '1')
            self.assertEqual(root[1][0].get('name'), 'custom')
            self.assertEqual(root[2].get('modelPath'), str((Path(folder) / 'other.m3').resolve()))
            self.assertEqual(len(root.findall('CCutsceneNodeActor')), 3)
            path.write_text('<not_cutscene/>')
            with self.assertRaises(ValueError):
                cutscene.build([], path)

    def test_editor_bitness_explicit_override_and_quoted_arguments(self):
        with tempfile.TemporaryDirectory(prefix='preview space ') as folder:
            root = Path(folder)
            for name in ('Support/SC2Editor.exe', 'Support64/SC2Editor_x64.exe'):
                path = root / name; path.parent.mkdir(); path.touch()
            self.assertEqual(cutscene.editor_path(root).name, 'SC2Editor_x64.exe')
            self.assertEqual(cutscene.editor_path(root, use_32bit=True).name, 'SC2Editor.exe')
            with self.assertRaises(ValueError):
                cutscene.editor_path(root, override=str(root / 'missing.exe'))
            scene = root / '测试 空格.SC2Cutscene'; scene.touch()
            args = cutscene.command(cutscene.editor_path(root), scene)
            self.assertEqual(args[1:], ['-cutscene', str(scene.resolve())])
            with self.assertRaises(ValueError):
                cutscene.command(args[0], root / 'missing.SC2Cutscene')
