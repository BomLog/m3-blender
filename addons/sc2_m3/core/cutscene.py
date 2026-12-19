"""Cutscene XML from Art Tools' SavePreviewCutscene (Export.ms:1880-2006).

This is a file format writer, not the undocumented SetDataForPreviewer IPC.
"""
from pathlib import Path
import secrets
import xml.etree.ElementTree as ET


def guid(node=True):
    # GenCutSceneGuid: node bit 64 on / bit 63 off; element the reverse.
    return str(secrets.randbits(62) | (1 << (63 if node else 62)))


def actor(asset):
    node = ET.Element('CCutsceneNodeActor', {
        'guid': guid(), 'name': asset['name'], 'position': '0,0,0',
        'followTerrain': '1', 'followTerrainOffset': f"{asset.get('terrain_offset', 0.0):.6f}",
        'modelPath': str(Path(asset['path']).resolve()), 'fromArchive': '0',
        'teamColorDiffuse': '0.705800,0.078300,0.117600,1.000000',
        'teamColorEmissive': '0.545100,0.062700,0.086100,1.000000',
    })
    clip = asset.get('clip')
    duration = str(max(1, int(clip['duration']))) if clip else '5000'
    ET.SubElement(node, 'CCutsceneElementObject', {
        'guid': guid(False), 'duration': duration, 'lockedToEnd': '1',
    })
    if clip:
        layer = ET.SubElement(node, 'CCutsceneNodeAnimLayer', {
            'guid': guid(), 'name': 'Animation Layer',
        })
        ET.SubElement(layer, 'CCutsceneElementAnim', {
            'guid': guid(False), 'duration': duration, 'lockedToEnd': '1',
            'anim': clip['name'], 'originalDuration': duration,
        })
    return node


def build(assets, template=None):
    """Preserve template cameras/lights/animation; replace matching actors by name.

    Unmatched assets are appended. Template-relative file references become
    absolute so moving the generated scene into a cache cannot break them.
    """
    if template:
        template = Path(template).resolve()
        root = ET.parse(template).getroot()
        if root.tag != 'CutsceneState':
            raise ValueError('模板根节点必须为 CutsceneState')
        for node in root.iter():
            for key in ('modelPath', 'filePath'):
                path = node.get(key)
                if path and node.get('fromArchive', '1') == '0' and not Path(path).is_absolute():
                    node.set(key, str((template.parent / path).resolve()))
    else:
        root = ET.Element('CutsceneState', {'cutsceneVersion': '1.200000'})
    for asset in assets:
        matches = [n for n in root.iter('CCutsceneNodeActor') if n.get('name') == asset['name']]
        if matches:
            for node in matches:
                node.set('modelPath', str(Path(asset['path']).resolve()))
                node.set('fromArchive', '0')
        else:
            root.append(actor(asset))
    ET.indent(root, space='  ')
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def choose_clip(clips, preferred=''):
    """Active animation if requested, otherwise Art Tools' Stand/first fallback."""
    if not clips:
        return None
    clip = next((c for c in clips if c.name == preferred), None)
    if clip is None:
        clip = next((c for c in clips if c.name.lower().startswith('stand')), clips[0])
    return {'name': clip.name, 'duration': max(1, clip.end_ms - clip.start_ms)}


def editor_path(game_dir, override='', use_32bit=False):
    import os
    if override:
        path = Path(override).expanduser()
        if not path.is_file() or (os.name == 'nt' and path.suffix.lower() != '.exe'):
            raise ValueError('SC2 编辑器路径无效：' + str(path))
        return path.resolve()
    root = Path(game_dir)
    names = ('Support/SC2Editor.exe',) if use_32bit else (
        'Support64/SC2Editor_x64.exe', 'SC2Editor_x64.exe',
        'StarCraft II Editor_x64.exe', 'StarCraft II Editor.exe',
        'StarCraft II Editor.app/Contents/MacOS/StarCraft II Editor',
    )
    for name in names:
        if (root / name).is_file():
            return (root / name).resolve()
    raise ValueError('找不到 SC2 编辑器；请在预览设置中指定编辑器程序或游戏目录')


def command(executable, scene):
    scene = Path(scene).resolve()
    if not scene.is_file():
        raise ValueError('预览场景不存在：' + str(scene))
    # Retail editor's file-loading route; -previewer waits for native IPC.
    return [str(Path(executable).resolve()), '-cutscene', str(scene)]
