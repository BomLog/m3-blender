# -*- coding: utf-8 -*-
"""Report, re-bind and replace the textures an imported model could not find.

The importer records which material slot wanted which bitmap; this module keeps that
list on the armature, finds the image nodes again and swaps in a file the user picks.
The export writes the new name back into the model, so a re-bound texture ends up in
the .m3.
"""

import json
import os

import bpy

MISSING_PROP = 'sc2_m3_missing_textures'


def _image_ready(image):
    """True when the node has an image whose file exists (Blender loads lazily)."""
    if image is None:
        return False
    if image.has_data:
        return True
    path = image.filepath
    return bool(path) and os.path.exists(bpy.path.abspath(path))


def _nodes_of(armature):
    """Yield (material, node) for every image node of the armature's meshes."""
    for obj in armature.children:
        if obj.type != 'MESH':
            continue
        for slot in obj.material_slots:
            material = slot.material
            if material is None or material.node_tree is None:
                continue
            for node in material.node_tree.nodes:
                if node.bl_idname == 'ShaderNodeTexImage':
                    yield material, node


def _material_matches(material, wanted):
    if material.name == wanted:
        return True
    # Blender appends .001 when the same material is created twice (re-import)
    return material.name.split('.')[0] == wanted.split('.')[0]


def _material_nodes():
    """Every image node of every material in the file."""
    for material in bpy.data.materials:
        if material.node_tree is None:
            continue
        for node in material.node_tree.nodes:
            if node.bl_idname == 'ShaderNodeTexImage':
                yield material, node


def _find_node(armature, material_name, slot):
    fallback = None
    for material, node in _nodes_of(armature):
        if not _material_matches(material, material_name):
            continue
        if (node.label or '').endswith(f'[{slot}]'):
            return node
        if fallback is None and node.image is None:
            fallback = node
    if fallback is not None:
        return fallback
    # materials that no mesh slot uses still carry textures (effect materials)
    for material, node in _material_nodes():
        if not _material_matches(material, material_name):
            continue
        if (node.label or '').endswith(f'[{slot}]'):
            return node
    return None


def store_missing(armature, missing_paths, material_records):
    """Remember which slot asked for which bitmap (paths are M3 relative paths)."""
    records = []
    for path in missing_paths:
        name = os.path.basename(path)
        for record in material_records:
            for slot, layer in record['layers'].items():
                if os.path.basename(layer.get('path') or '') != name:
                    continue
                records.append({'path': path, 'name': name,
                                'material': record['name'], 'slot': slot})
    if records:
        armature[MISSING_PROP] = json.dumps(records, ensure_ascii=False)


def missing(armature):
    """The records whose texture is still not loaded."""
    raw = armature.get(MISSING_PROP)
    if not raw:
        return []
    try:
        records = json.loads(str(raw))
    except ValueError:
        return []
    pending = []
    for record in records:
        node = _find_node(armature, record['material'], record['slot'])
        if node is None:
            pending.append(record)
            continue
        if not _image_ready(node.image):
            pending.append(record)
    return pending


def _create_node(armature, record, image, filepath):
    """Make the image node a missing texture never got, and wire it roughly."""
    material = None
    for candidate in bpy.data.materials:
        if _material_matches(candidate, record['material']):
            material = candidate
            break
    if material is None or material.node_tree is None:
        return None
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    node = nodes.new('ShaderNodeTexImage')
    node.image = image
    node.label = f'{os.path.basename(filepath)} [{record["slot"]}]'
    node.location = (-460.0, -320.0)

    bsdf = next((item for item in nodes
                 if item.bl_idname == 'ShaderNodeBsdfPrincipled'), None)
    slot = record['slot']
    if slot == 'norm' and bsdf is not None:
        normal_map = next((item for item in nodes
                           if item.bl_idname == 'ShaderNodeNormalMap'), None)
        if normal_map is None:
            normal_map = nodes.new('ShaderNodeNormalMap')
            normal_map.location = (-180.0, -320.0)
        links.new(node.outputs['Color'], normal_map.inputs['Color'])
        links.new(normal_map.outputs['Normal'], bsdf.inputs['Normal'])
    elif slot in ('diff', 'spec', 'decal', 'alpha1', 'alpha2') and bsdf is not None:
        links.new(node.outputs['Color'], bsdf.inputs['Base Color'])
    elif slot.startswith('emis') and bsdf is not None:
        socket = bsdf.inputs.get('Emission Color') or bsdf.inputs.get('Emission')
        if socket is not None:
            links.new(node.outputs['Color'], socket)
    return node


def _assign(armature, record, filepath):
    node = _find_node(armature, record['material'], record['slot'])
    if node is None:
        return False
    image = node.image
    if not _image_ready(image):
        try:
            image = bpy.data.images.load(filepath, check_existing=True)
        except RuntimeError:
            return False
        node.image = image
        node.label = f'{os.path.basename(filepath)} [{record["slot"]}]'
    image.filepath = filepath
    image.name = os.path.basename(filepath)
    return True


def rebind(armature, index, filepath):
    """Bind one pending record (by its position in the missing list)."""
    pending = missing(armature)
    if not 0 <= index < len(pending):
        return None
    record = pending[index]
    if not _assign(armature, record, filepath):
        # the model never got a node for this texture: create one and wire it
        try:
            image = bpy.data.images.load(filepath, check_existing=True)
        except RuntimeError:
            return None
        image.filepath = filepath
        image.name = os.path.basename(filepath)
        if _create_node(armature, record, image, filepath) is None:
            return None
    return record


def _bind_record(armature, record, filepath):
    """Bind a record, creating the node when the model never got one."""
    if _assign(armature, record, filepath):
        return True
    try:
        image = bpy.data.images.load(filepath, check_existing=True)
    except RuntimeError:
        return False
    image.filepath = filepath
    image.name = os.path.basename(filepath)
    return _create_node(armature, record, image, filepath) is not None


def rebind_folder(armature, folder):
    """Bind every pending record whose file name exists under ``folder``."""
    bound = []
    for record in missing(armature):
        target = None
        for root, _dirs, files in os.walk(folder):
            for name in files:
                if name.lower() == record['name'].lower():
                    target = os.path.join(root, name)
                    break
            if target:
                break
        if target and _bind_record(armature, record, target):
            bound.append((record['name'], target))
    return bound


def missing_report(armature):
    """A readable list of what is still missing, with material and slot."""
    lines = []
    for record in missing(armature):
        lines.append(f"{record['material']} / {record['slot']}: {record['path']}")
    return lines
