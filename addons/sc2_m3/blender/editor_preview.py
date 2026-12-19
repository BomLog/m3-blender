"""Export an isolated preview bundle and open the retail SC2 Cutscene editor."""
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import uuid

import bpy
from ..core import animations as core_animations, cutscene
from . import animations, archive, exporter, progress, texture_paths
from .export_transaction import ExportTransaction

LAST_PROP = 'sc2_m3_editor_preview_file'


def has_last_preview(context):
    """Safely check whether the scene records an existing Preview.SC2Cutscene file."""
    scene = getattr(context, 'scene', None)
    if scene is None:
        return False
    raw = str(scene.get(LAST_PROP, '') or '').strip()
    if not raw:
        return False
    try:
        return Path(raw).is_file()
    except OSError:
        return False


def models(context, scope='CURRENT'):
    from ..ui import _model_object
    if scope == 'CURRENT':
        candidates = [_model_object(context)]
    elif scope == 'SELECTED':
        from types import SimpleNamespace
        candidates = [_model_object(SimpleNamespace(active_object=obj)) for obj in context.selected_objects]
    elif scope == 'SCENE':
        candidates = list(context.scene.objects)
    else:
        raise ValueError('未知预览范围：' + scope)
    result = []
    for arm in candidates:
        if arm and arm.type == 'ARMATURE' and archive.has_source(arm) and arm not in result:
            result.append(arm)
    if not result:
        raise ValueError('所选范围中没有已导入或已转换的 M3 模型')
    return result


def _imported_texture_paths(arm):
    from ..core.document import M3Document
    if arm.get('sc2_m3_from_scene'):
        return set()
    original = M3Document.load_bytes(archive.load(arm), lazy=True)
    return {core_animations.text_of(original[layer.color_bitmap]).replace('\\', '/').casefold()
            for index, entry in enumerate(original.index_entries) if original.tag_of(entry) == 'LAYR'
            for layer in original[index] if layer.color_bitmap.entries}


def _textures(doc, arm, directory, transaction):
    """Copy local images into cache; leave game archive paths for the SC2 engine.

    Change only the delivery document. PNG conversion must not retarget Blender
    materials or write DDS files beside the user's original source textures.
    """
    from . import dds_write, importer
    from ..core import materials
    candidates = {}
    local_overrides = set()
    imported_paths = _imported_texture_paths(arm)
    model_dir = Path(archive.info(arm)['path']).parent
    search_roots = importer.texture_roots()
    for mat, slot, path, image, _node in dds_write.sources(arm):
        key = materials.texture_name(path).casefold()
        spec = mat.get('sc2_m3_layer_' + slot, {})
        colorspace = spec.get('colorspace', image.colorspace_settings.name if image else 'sRGB')
        candidates.setdefault(key, []).append((path, colorspace, slot == 'norm'))
        if (spec.get('path') or image is None) and Path(path).is_absolute():
            local_overrides.add((key, slot == 'norm'))
    normal_layers = {record['layers']['norm']['reference_index']
                     for record in materials.read_materials(doc) if 'norm' in record['layers']}
    # Include every LAYR, also those on currently uneditable special materials.
    layers = [(index, layer) for index, section in enumerate(doc)
              if section.desc.history.name == 'LAYR' for layer in section]
    game_paths = set()
    imports = set()
    for index, layer in layers:
        if not layer.color_bitmap.entries:
            continue
        path = core_animations.text_of(doc[layer.color_bitmap])
        if not path:
            continue
        source = None; colorspace = 'sRGB'; normal = index in normal_layers
        key = materials.texture_name(path).casefold()
        choices = candidates.get(key, [])
        choices = [choice for choice in choices if choice[2] == normal]
        if Path(path).is_absolute() or path.startswith('//'):
            physical = Path(bpy.path.abspath(path))
            if not physical.is_file():
                raise ValueError('预览本地贴图不存在：' + path)
            source = physical.resolve()
        elif choices:
            # Authoring exports may flatten paths into Assets/Textures. Prefer
            # actual material sources over a same-named file beside the old M3.
            resolved = []
            for physical, candidate_colorspace, is_normal in choices:
                if Path(physical).is_absolute() and not Path(physical).is_file():
                    raise ValueError('预览本地贴图不存在：' + physical)
                try:
                    resolved.append((dds_write._physical(physical, arm), candidate_colorspace, is_normal))
                except ValueError:
                    continue
            unique = {str(p.resolve()).casefold() for p, _image, _normal in resolved}
            if len(unique) > 1:
                raise ValueError('预览贴图重名，请在材质图层指定完整路径：' + path)
            if resolved:
                source, colorspace, normal = resolved[0]
        else:
            try:
                source = dds_write._physical(path, arm)
            except ValueError:
                pass
        if source is not None:
            for physical, candidate_colorspace, _normal in choices:
                if Path(physical).resolve() == source.resolve():
                    colorspace = candidate_colorspace
                    break
        if source is None:
            # Absolute or Blender-relative references cannot be game assets.
            if Path(path).is_absolute() or path.startswith('//') or any(Path(p).is_absolute() for p, _c, _n in choices):
                raise ValueError('预览本地贴图不存在：' + path)
            game_paths.add(path)
            continue
        if (not Path(path).is_absolute() and not path.startswith('//')
                and path.replace('\\', '/').casefold() in imported_paths
                and (key, normal) not in local_overrides):
            expected = materials.resolve_texture(path, model_dir, search_roots)
            if not choices or (expected and source == Path(expected).resolve()):
                game_paths.add(path)
                continue
        if source.suffix.lower() == '.dds':
            data = source.read_bytes()
        else:
            temporary = bpy.data.images.load(str(source), check_existing=False)
            try:
                if colorspace not in dds_write.COLORSPACES:
                    raise ValueError('预览 DDS 尚不支持此色彩空间：' + colorspace)
                temporary.colorspace_settings.name = colorspace
                if normal:
                    temporary.colorspace_settings.name = 'Non-Color'
                data = dds_write.encoded(temporary, mips=True, normal=normal)
            finally:
                bpy.data.images.remove(temporary)
        asset_path = 'Assets/Textures/sc2m3_' + hashlib.sha256(data).hexdigest() + '.dds'
        target = directory / 'Base.SC2Assets' / asset_path
        if not target.exists():
            transaction.write(target, data)
        doc.set_string(layer.color_bitmap, asset_path)
        imports.add(asset_path)
    return game_paths, imports


def prepare(context, scope='CURRENT', template='', active_animation=True, directory=None):
    parent = Path(directory) if directory else Path(tempfile.gettempdir()) / 'SC2M3Preview'
    return _write_preview(context, scope, template, active_animation, parent / uuid.uuid4().hex)


def _write_preview(context, scope, template, active_animation, folder, previous=None):
    if context.mode not in ('OBJECT', 'POSE'):
        raise ValueError('请先退出编辑模式')
    arms = models(context, scope)
    # Validate template before expensive export or writes.
    if template:
        cutscene.build([], bpy.path.abspath(template))
    output = folder / 'Preview.SC2Cutscene'
    before = output.read_bytes() if previous is not None else None
    version = uuid.uuid4().hex + '_' if previous is not None else ''
    previous = previous or {}
    assets = []
    game_paths = set(previous.get('game_texture_paths', []))
    imports = set(previous.get('texture_imports', []))
    scene = context.scene
    frame, subframe = scene.frame_current, scene.frame_subframe
    try:
        with ExportTransaction() as transaction:
            for index, arm in enumerate(arms):
                # build_document retains all existing authoring/validation passes;
                # finish_document would also commit and modify DDS sources.
                doc = exporter.build_document(context, arm)
                from . import animation_sets
                animation_sets.apply(doc, arm)
                model_game_paths, model_imports = _textures(doc, arm, folder, transaction)
                game_paths.update(model_game_paths)
                imports.update(model_imports)
                action = arm.animation_data.action if arm.animation_data else None
                preferred = str(action.get(animations.CLIP_PROP, '')) if action and active_animation else ''
                clip = cutscene.choose_clip(core_animations.read_clips(doc), preferred)
                path = folder / f'model_{version}{index:03d}.m3'
                exporter.write_document(doc, path, transaction)
                mesh_bottom = doc.model.boundings.min.z if doc.model.vertices.entries else 0.0
                assets.append({'name': arm.name, 'path': str(path.resolve()), 'clip': clip,
                               'terrain_offset': scene.sc2_m3_preview_clearance - mesh_bottom})
            xml = cutscene.build(assets, bpy.path.abspath(template) if template else None)
            if before is not None:
                if output.read_bytes() != before:
                    raise ValueError('预览场景在追加期间已被修改，请重试')
                transaction.write(folder / 'Previous.SC2Cutscene', before)
            combined = {item['name']: item for item in previous.get('assets', [])}
            combined.update((item['name'], item) for item in assets)
            manifest = {'cutscene': str(output.resolve()), 'assets': list(combined.values()),
                        'game_texture_paths': sorted(game_paths), 'texture_imports': sorted(imports),
                        'transport': 'command-line-cutscene', 'editor_load_verified': False}
            transaction.write(folder / 'preview.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8'))
            transaction.write(output, xml)
        scene[LAST_PROP] = str(output.resolve())
        return manifest
    finally:
        if scene.frame_current != frame or scene.frame_subframe != subframe:
            scene.frame_set(frame, subframe=subframe)
        progress.end()


def prepare_add(context, scope='CURRENT', active_animation=True, directory=None):
    """Append current/selected model(s) onto the last generated Preview.SC2Cutscene (§16.19-20)."""
    last = str(context.scene.get(LAST_PROP, '') or '')
    if not last or not Path(last).is_file():
        raise ValueError('尚无上一次预览 Cutscene，请先执行一次 SC2 引擎预览')
    output = Path(last).resolve()
    parent = Path(directory) if directory else Path(tempfile.gettempdir()) / 'SC2M3Preview'
    folder = output.parent
    if (output.name != 'Preview.SC2Cutscene' or folder.parent != parent.resolve()
            or len(folder.name) != 32 or any(char not in '0123456789abcdef' for char in folder.name)):
        raise ValueError('只能追加到本插件生成的预览缓存，请先执行一次完整预览')
    lock = folder / '.preview-add.lock'
    try:
        handle = lock.open('x')
    except FileExistsError as error:
        raise ValueError('该预览正在追加；若上次导出被中断，请重新生成完整预览') from error
    try:
        previous = json.loads((folder / 'preview.json').read_text(encoding='utf-8'))
        if previous.get('cutscene') != str(output) or previous.get('transport') != 'command-line-cutscene':
            raise ValueError('预览清单与当前场景不匹配，请重新生成完整预览')
        return _write_preview(context, scope, str(output), active_animation, folder, previous)
    finally:
        handle.close()
        lock.unlink()


def executable(context, use_32bit=False):
    from ..core import casc
    prefs = texture_paths.preferences()
    override = getattr(prefs, 'editor_executable', '') if prefs else ''
    game_dir = getattr(prefs, 'game_dir', '') if prefs else ''
    if override:
        return cutscene.editor_path('', bpy.path.abspath(override), use_32bit)
    return cutscene.editor_path(casc.locate_game(game_dir), use_32bit=use_32bit)


def _editor_running(executable_path):
    if os.name != 'nt':
        return False
    tasklist = Path(os.environ['SystemRoot']) / 'System32' / 'tasklist.exe'
    result = subprocess.run([str(tasklist), '/FO', 'CSV', '/NH'], capture_output=True,
                            text=True, errors='replace', creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise OSError('无法检查 SC2 编辑器进程，请在当前编辑器中打开预览文件')
    names = {Path(executable_path).name.casefold(), 'sc2editor.exe', 'sc2editor_x64.exe',
             'starcraft ii editor.exe', 'starcraft ii editor_x64.exe'}
    return any(row and row[0].casefold() in names for row in csv.reader(result.stdout.splitlines()))


def launch(path, executable_path):
    """Request a file open; process creation does not acknowledge a loaded model."""
    args = cutscene.command(executable_path, path)
    if _editor_running(executable_path):
        return None
    kwargs = {'cwd': str(Path(executable_path).parent), 'shell': False}
    return subprocess.Popen(args, **kwargs)
