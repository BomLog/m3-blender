"""Preflight and rollback for converting ordinary scene objects."""

import copy
import os
import tempfile

import bpy

from . import scene_model


def validate(context, armature, meshes, filepath, export_animation):
    if context.mode != 'OBJECT':
        raise ValueError('请先切换到物体模式')
    if not filepath or not filepath.strip():
        raise ValueError('请选择输出 .m3 文件路径')
    path = os.path.abspath(bpy.path.abspath(filepath))
    if os.path.isdir(path) or not path.lower().endswith('.m3'):
        raise ValueError('输出路径必须是 .m3 文件')
    if not meshes:
        raise ValueError('先选中要转换的网格或骨架')
    if armature is not None and not armature.data.bones:
        raise ValueError('骨架里没有骨骼')
    for mesh in meshes:
        owners = {mod.object for mod in mesh.modifiers
                  if mod.type == 'ARMATURE' and mod.object is not None}
        owner = scene_model.mesh_armature(mesh)
        if (owner is not None and owner != armature) or any(
                item != armature for item in owners):
            raise ValueError(f'{mesh.name}: 网格属于其他骨架')
        modifiers = [mod.name for mod in mesh.modifiers
                     if mod.type != 'ARMATURE' and (mod.show_viewport or mod.show_render)]
        if modifiers:
            raise ValueError(f'{mesh.name}: 请先应用非骨架修改器：{", ".join(modifiers)}')
        if mesh.data.shape_keys is not None:
            raise ValueError(f'{mesh.name}: 请先烘焙形态键为网格')
    if export_animation and armature is not None:
        from . import behaviour_rig
        managed_bones={name for spec in (armature.get(behaviour_rig.BEHAVIORS_PROP) or {}).values()
                       for name in spec.get('bones',())}
        if any(any(not (bone.name in managed_bones and c.name in ('SC2 Aim','SC2 Aim Limit'))
                       for c in bone.constraints) for bone in armature.pose.bones) or armature.constraints:
            raise ValueError('请先将骨架约束烘焙为动作并移除约束')
        data = armature.animation_data
        if data and data.drivers:
            raise ValueError('请先将骨架驱动器烘焙为动作并移除驱动器')
        if data and data.use_nla and any(not track.mute and any(
                not strip.mute for strip in track.strips) for track in data.nla_tracks):
            raise ValueError('请先烘焙 NLA 混合；独立片段请存放在静音 NLA 轨道')
    # Probe directory write access without truncating an existing target.
    with tempfile.NamedTemporaryFile(dir=os.path.dirname(path), prefix='.sc2_m3_'):
        pass
    return path


def _properties(block):
    return {key: copy.deepcopy(value.to_dict() if hasattr(value, 'to_dict')
                              else value.to_list() if hasattr(value, 'to_list')
                              else value) for key, value in block.items()}


class SceneRollback:
    """Restore conversion edits without relying on the interactive undo stack."""

    def __init__(self, context):
        self.context = context
        self.active = context.view_layer.objects.active
        self.selected = list(context.selected_objects)
        self.blocks = {name: set(getattr(bpy.data, name)) for name in
                       ('objects', 'meshes', 'armatures')}
        self.props = [(block, _properties(block)) for collection in
                      (bpy.data.objects, bpy.data.materials, bpy.data.actions)
                      for block in collection]
        self.objects = [(obj, obj.parent, obj.matrix_parent_inverse.copy(),
                         obj.matrix_basis.copy(), obj.hide_get(), obj.hide_viewport,
                         set(obj.vertex_groups) if obj.type == 'MESH' else set(),
                         set(obj.modifiers)) for obj in bpy.data.objects]

    def restore(self):
        for obj, parent, inverse, basis, hidden, viewport, groups, modifiers in self.objects:
            obj.parent = parent
            obj.matrix_parent_inverse = inverse
            obj.matrix_basis = basis
            obj.hide_viewport = viewport
            obj.hide_set(hidden)
            for mod in list(obj.modifiers):
                if mod not in modifiers:
                    obj.modifiers.remove(mod)
            if obj.type == 'MESH':
                for group in list(obj.vertex_groups):
                    if group not in groups:
                        obj.vertex_groups.remove(group)
        for block, props in self.props:
            for key in list(block.keys()):
                if key not in props:
                    del block[key]
            for key, value in props.items():
                block[key] = value
        for name, previous in self.blocks.items():
            collection = getattr(bpy.data, name)
            for block in set(collection) - previous:
                collection.remove(block, do_unlink=True)
        self.context.view_layer.update()
        for obj in self.context.view_layer.objects:
            if obj is not None:
                obj.select_set(obj in self.selected)
        self.context.view_layer.objects.active = self.active
