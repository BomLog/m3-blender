# -*- coding: utf-8 -*-
"""Operators and panels for the SC2 M3 add-on."""

import os

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty,
                       FloatVectorProperty, IntProperty, StringProperty)
from bpy_extras.io_utils import ExportHelper, ImportHelper

BLEND_LABELS = {0: 'Opaque', 1: 'Alpha', 2: 'Add', 3: 'AddAlpha',
                4: 'Mod', 5: 'Mod2x', 6: 'Premul', 7: 'BlendAdd'}

from . import ADDON_PACKAGE, addon_preferences
from .core import priority as core_priority

from .blender import live_update as live_module
from .blender import (anim_props, animations, archive, attachments, effects,
                      importer, materials as materials_module, track_sets,
                      particle_bake, particle_preview, references)


def _update_attachment_visibility(self, context):
    attachments.update_visibility(self, context)


def _update_attachment_overlay(self, context):
    from .blender import attachment_preview
    attachment_preview.tag_redraw_view3d(context)


def _update_attachment_bone_color(self, context):
    attachments.apply_attachment_bone_color(
        self, tuple(getattr(self, attachments.ATTACHMENT_BONE_COLOR_PROP,
                            attachments.DEFAULT_ATTACHMENT_BONE_COLOR)),
        custom=True,
    )


def _update_effect_visibility(self, context):
    effects.set_visible(self, bool(getattr(self, 'sc2_m3_show_effects', True)))


def _make_reference_toggle(category):
    def update(self, context):
        visible = bool(getattr(self, f'sc2_m3_show_{category}', True))
        references.set_visible(self, category, visible)
    return update


def _model_object(context):
    """The M3 armature to show controls for.

    Clicking the model in the viewport selects the mesh child, not the armature,
    so the panel has to look one level up as well.
    """
    obj = context.active_object
    if obj is None:
        return None
    if obj.type == 'ARMATURE':
        return obj
    # mesh regions and attachment empties are both parented to the armature;
    # clicking either in the viewport should keep the panel populated
    parent = obj.parent
    while parent is not None:
        if parent.type=='ARMATURE':return parent
        parent=parent.parent
    if obj.type=='MESH':
        from .blender.scene_model import mesh_armature
        return mesh_armature(obj)
    return None


def _clip_names(armature):
    return animations.clip_names(armature)


def _clip_items(self, context):
    names = _clip_names(self)
    if not names:
        return [('', '（没有动画）', '')]
    return [(name, name, '') for name in names]


def _update_clip(self, context):
    selected = getattr(self, 'sc2_m3_clip', '')
    if not selected:
        return
    animations.assign_clip(self, selected)
    # keep the list highlight in sync when the dropdown is used
    names = animations.clip_names(self)
    if selected in names and hasattr(self, 'sc2_m3_clip_index'):
        self.sc2_m3_clip_index = names.index(selected)


def _update_clip_index(self, context):
    items = getattr(self, 'sc2_m3_clip_items', None)
    if not items:
        return
    index = getattr(self, 'sc2_m3_clip_index', 0)
    if 0 <= index < len(items):
        name = items[index].clip_name
        if name and name != getattr(self, 'sc2_m3_clip', None):
            animations.assign_clip(self, name)
            setattr(self, 'sc2_m3_clip', name)


def _switch_to_material_preview(context):
    """Show textures right after import instead of leaving the viewport grey."""
    screen = getattr(context, 'screen', None)
    if screen is None:
        return
    for area in screen.areas:
        if area.type != 'VIEW_3D':
            continue
        for space in area.spaces:
            if space.type != 'VIEW_3D':
                continue
            # solid mode then shows the base colour texture instead of grey
            if space.shading.color_type in {'MATERIAL', 'SINGLE'}:
                space.shading.color_type = 'TEXTURE'
            if space.shading.type in {'SOLID', 'WIREFRAME'}:
                space.shading.type = 'MATERIAL'
            # otherwise the imported M3 lights would not light the model
            space.shading.use_scene_lights = True


class SC2M3_OT_import(bpy.types.Operator, ImportHelper):
    """导入 StarCraft II 模型（.m3 / .m3a）"""

    bl_idname = 'sc2_m3.import'
    bl_label = '导入 M3 模型'
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = '.m3'
    filter_glob: StringProperty(default='*.m3;*.m3a', options={'HIDDEN'})

    import_meshes: BoolProperty(name='网格', default=True,
                                description='导入网格、UV、法线、顶点色与蒙皮权重')
    import_rig: BoolProperty(name='骨骼', default=True,
                             description='导入骨骼层级与绑定姿态')
    import_effects: BoolProperty(name='特效', default=True,
                                 description='导入粒子、丝带、力场、投影的 gizmo')
    import_collision: BoolProperty(name='命中/附着体积', default=True,
                                   description='导入命中体积与附着体积网格')
    import_events: BoolProperty(name='事件与行为', default=True,
                                description='导入事件占位物体与行为摘要')
    offset: bpy.props.FloatVectorProperty(name='位置偏移', size=3, default=(0, 0, 0))
    scale: bpy.props.FloatProperty(name='缩放', default=1.0, min=0.001, max=100.0)
    smooth_angle: bpy.props.FloatProperty(
        name='按角度平滑', default=0.0, min=0.0, max=3.15,
        description='大于 0 时按这个角度（弧度）平滑网格，0 表示保持拆分法线')
    frame_rate: bpy.props.FloatProperty(
        name='动画帧率', default=30.0, min=1.0, max=240.0,
        description='毫秒换算成帧时使用的帧率，原版模型一般是 30')
    min_key_gap: bpy.props.IntProperty(
        name='帧缩放修正',
        default=0, min=0, max=1000,
        description='丢弃间隔小于这个毫秒数的关键帧（0 表示不丢）；帧率改动后动画'
                    '忽快忽慢时用')
    sequence_spacing: bpy.props.IntProperty(
        name='序列间帧数',
        default=0, min=0, max=500,
        description='大于 0 时把片段在 NLA 里依次排开，中间留这么多帧')
    bone_display: bpy.props.EnumProperty(
        name='骨骼类型',
        items=(('OCTAHEDRAL', '标准骨骼', 'Blender 默认的八面体'),
               ('STICK', '无实体', '细线，和原版「无实体」接近'),
               ('BOX', '长方体', '用长方体作为自定义骨骼形状'),
               ('PYRAMID', '四棱锥', '用四棱锥作为自定义骨骼形状'),
               ('DUMMY', '辅助体', '用八面体辅助体作为骨骼形状')),
        default='OCTAHEDRAL')

    def draw(self, context):
        layout = self.layout
        layout.prop(self, 'import_meshes')
        layout.prop(self, 'import_rig')
        layout.prop(self, 'import_effects')
        layout.prop(self, 'import_collision')
        layout.prop(self, 'import_events')
        layout.prop(self, 'offset')
        layout.prop(self, 'scale')
        layout.prop(self, 'smooth_angle')
        layout.label(text='动画')
        layout.prop(self, 'frame_rate')
        layout.prop(self, 'min_key_gap')
        layout.prop(self, 'sequence_spacing')
        layout.prop(self, 'bone_display')

    _options = {}
    _stages = None
    _snapshot = None
    _timer = None
    _result = None

    def _collect_options(self):
        prefs = addon_preferences()
        push_nla = True if prefs is None else prefs.push_nla
        return {
            'import_meshes': self.import_meshes,
            'import_rig': self.import_rig,
            'push_nla': push_nla,
            'import_effects': self.import_effects,
            'import_collision': self.import_collision,
            'import_events': self.import_events,
            'offset': self.offset,
            'scale': self.scale,
            'smooth_angle': self.smooth_angle,
            'frame_rate': self.frame_rate,
            'min_key_gap': self.min_key_gap,
            'bone_display': self.bone_display,
            'sequence_spacing': self.sequence_spacing,
        }

    def _snapshot_data(self):
        return importer.snapshot_data()

    def _discard_partial(self):
        """Remove whatever the cancelled import already created."""
        if self._snapshot:
            importer.discard_created(self._snapshot)
            self._snapshot = None

    def _advance(self):
        """Run one stage; returns the result once the generator is done."""
        while True:
            try:
                stage = next(self._stages)
            except StopIteration as stop:
                return stop.value
            if stage:
                self._stage = stage
                return _PENDING

    def _finish(self, context, result):
        obj = result.armature
        message = (f'已导入 {obj.name}：{len(obj.data.bones)} 根骨骼、'
                   f'{result.mesh_count} 个网格')
        if result.attachments:
            message += f'、{len(result.attachments)} 个附加点'
        if result.animations:
            message += f'、{len(result.animations)} 个动画'
        stats = result.materials
        if stats is not None:
            message += f'、{len(stats.materials)} 个材质'
            if stats.missing_textures:
                message += f'（{len(stats.missing_textures)} 张贴图未找到）'
                self.report({'WARNING'},
                            '未找到贴图：' + '、'.join(stats.missing_textures[:5]) +
                            ('…' if len(stats.missing_textures) > 5 else ''))
        self.report({'INFO'}, message)

        prefs = addon_preferences(context)
        if prefs is None or prefs.preview_on_import:
            _switch_to_material_preview(context)
        return {'FINISHED'}

    def execute(self, context):
        options = self._collect_options()
        self._stage = ''
        if bpy.app.background or context.window is None:
            try:
                result = importer.import_m3(context, self.filepath, **options)
            except Exception as error:  # noqa: BLE001
                self.report({'ERROR'}, f'导入失败：{error}')
                return {'CANCELLED'}
            return self._finish(context, result)

        # interactive: one stage per timer tick, ESC cancels and rolls back
        self._snapshot = self._snapshot_data()
        self._stages = importer.import_m3_steps(context, self.filepath, **options)
        self._result = None
        self._timer = context.window_manager.event_timer_add(0.01,
                                                             window=context.window)
        context.window_manager.modal_handler_add(self)
        from .blender import progress
        progress.begin(f'导入 {os.path.basename(self.filepath)}')
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        from .blender import progress
        if event.type == 'ESC':
            self._cancel(context)
            return {'CANCELLED'}
        if event.type != 'TIMER':
            return {'PASS_THROUGH'}
        try:
            result = self._advance()
        except Exception as error:  # noqa: BLE001
            self._cancel(context)
            self.report({'ERROR'}, f'导入失败：{error}')
            return {'CANCELLED'}
        if result is _PENDING:
            progress.step(0.1, self._stage)
            return {'RUNNING_MODAL'}
        self._stop_timer(context)
        progress.end('')
        return self._finish(context, result)

    def _stop_timer(self, context):
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None

    def _cancel(self, context):
        self._stop_timer(context)
        self._discard_partial()
        self._snapshot = None
        self._stages = None
        from .blender import progress
        progress.end('')
        self.report({'WARNING'}, '导入已取消，已清理本次创建的数据')


class _Pending:
    pass


_PENDING = _Pending()


class SC2M3_OT_export(bpy.types.Operator, ExportHelper):
    """导出 StarCraft II 模型（.m3）"""

    bl_idname = 'sc2_m3.export'
    bl_label = '导出 M3 模型'
    bl_options = {'REGISTER'}

    filename_ext = '.m3'
    filter_glob: StringProperty(default='*.m3', options={'HIDDEN'})

    def execute(self, context):
        from .blender import exporter

        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '请先选中一个 M3 骨架（或其网格）')
            return {'CANCELLED'}

        try:
            exporter.export_m3(context, armature, self.filepath)
        except Exception as error:  # noqa: BLE001
            self.report({'ERROR'}, f'导出失败：{error}')
            return {'CANCELLED'}

        self.report({'INFO'}, f'已导出 {self.filepath}')
        return {'FINISHED'}


class SC2M3_OT_select_attachments(bpy.types.Operator):
    """选中当前骨架的所有附加点"""

    bl_idname = 'sc2_m3.select_attachments'
    bl_label = '选中附加点'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _model_object(context) is not None

    def execute(self, context):
        selected = attachments.select_attachments(_model_object(context))
        if not selected:
            self.report({'WARNING'}, '这个骨架没有附加点')
            return {'CANCELLED'}
        self.report({'INFO'}, f'已选中 {len(selected)} 个附加点')
        return {'FINISHED'}


class SC2M3TexturePath(bpy.types.PropertyGroup):
    path: StringProperty(name='目录', subtype='DIR_PATH', default='')
    enabled: BoolProperty(name='启用', default=True)


class SC2M3ClipItem(bpy.types.PropertyGroup):
    clip_name: StringProperty(name='片段名')


class SC2M3_UL_clips(bpy.types.UIList):
    """Clickable list of the model's M3 clips."""

    def filter_items(self,context,data,propname):
        from .blender import animation_sets as sets
        order={name:i for i,name in enumerate(sets.ordered(data,bool(data.get(sets.SORT,False))))}
        return [],[order.get(item.clip_name,i) for i,item in enumerate(getattr(data,propname))]

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname,
                  index=0, flt_flag=0):
        armature = data
        row = layout.row(align=True)
        from .blender import animation_sets as sets
        if sets.active(armature)!=sets.DEFAULT:
            op=row.operator('sc2_m3.animation_set',text='',icon='CHECKBOX_HLT' if sets.enabled(armature,item.clip_name) else 'CHECKBOX_DEHLT')
            op.operation='TOGGLE';op.clip=item.clip_name
        current = getattr(armature, 'sc2_m3_clip', None)
        playing = item.clip_name == current
        row.label(text=item.clip_name, icon='PLAY' if playing else 'ACTION')
        action = animations.action_for_clip(armature, item.clip_name)
        if action is not None:
            row.label(text=f'{int(action.frame_range[1])} 帧')


class SC2M3_OT_clip_select(bpy.types.Operator):
    """切换到选中的动画片段"""

    bl_idname = 'sc2_m3.clip_select'
    bl_label = '切换动画片段'
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty()

    def execute(self, context):
        armature = _model_object(context)
        if armature is None:
            return {'CANCELLED'}
        if not animations.assign_clip(armature, self.name):
            self.report({'WARNING'}, f'找不到片段 {self.name}')
            return {'CANCELLED'}
        setattr(armature, 'sc2_m3_clip', self.name)
        self.report({'INFO'}, f'已切换到 {self.name}')
        return {'FINISHED'}


class SC2M3_OT_clip_step(bpy.types.Operator):
    """上一个 / 下一个动画片段"""

    bl_idname = 'sc2_m3.clip_step'
    bl_label = '切换片段'
    bl_options = {'REGISTER', 'UNDO'}

    direction: bpy.props.IntProperty(default=1)

    def execute(self, context):
        from .blender import animation_sets as sets
        armature = _model_object(context)
        if armature is None:
            return {'CANCELLED'}
        names = (sets.ordered(armature, True)
                 if armature.get(sets.SORT, False) else _clip_names(armature))
        if not names:
            return {'CANCELLED'}
        current = getattr(armature, 'sc2_m3_clip', names[0])
        index = (names.index(current) + self.direction) % len(names) \
            if current in names else 0
        return bpy.ops.sc2_m3.clip_select(name=names[index])


def vertex_data_summary(armature):
    """What the imported meshes actually carry, for the panel."""
    meshes = [child for child in armature.children
              if child.type == 'MESH' and 'sc2_m3_region' in child]
    if not meshes:
        return None

    mesh = meshes[0].data
    return {
        'uv_layers': [layer.name for layer in mesh.uv_layers],
        'custom_normals': bool(mesh.has_custom_normals),
        'tangents': 'sc2_m3_tangent' in mesh.attributes,
        'bitangent_sign': 'sc2_m3_bitangent_sign' in mesh.attributes,
        'colors': [attribute.name for attribute in mesh.color_attributes],
    }


def _model_meshes(obj):
    '''Mesh children of the armature, converted or not.'''
    meshes = [child for child in obj.children
              if child.type == 'MESH' and 'sc2_m3_region' in child]
    if meshes:
        return meshes
    return [child for child in obj.children if child.type == 'MESH'
            and not child.get('sc2_m3_node') and not child.get('sc2_m3_behavior')
            and not child.get('sc2_m3_volume_kind')]


def _panel_meshes(context):
    """Meshes the panels should describe: the rig's, or just the selected one."""
    armature = _model_object(context)
    if armature is not None:
        return _model_meshes(armature)
    selected = context.active_object
    if selected is not None and selected.type == 'MESH':
        return [selected]
    return []


def _materials_of(meshes):
    seen = set()
    unique = []
    for mesh in meshes:
        for slot in mesh.material_slots:
            material = slot.material
            if material is None or material.name in seen:
                continue
            seen.add(material.name)
            unique.append(material)
    return unique


UI_TABS = (
    ('MODEL', '模型', '模型概况、骨骼、附加点与命中体积'),
    ('MATERIAL', '材质', '材质参数、特殊材质与贴图管理'),
    ('ANIMATION', '动画', '动画片段、Anim Props、轨道集与参数动画'),
    ('NODES', '节点', '粒子/丝带、物理、行为、灯光与相机'),
    ('EXPORT', '输出', '导出、提交、SC2 引擎预览与维护工具'),
)

PANEL_TABS = {
    'SC2M3_PT_overview': 'MODEL',
    'SC2M3_PT_rig': 'MODEL',
    'SC2M3_PT_helpers': 'MODEL',
    'SC2M3_PT_materials': 'MATERIAL',
    'SC2M3_PT_textures': 'MATERIAL',
    'SC2M3_PT_animation': 'ANIMATION',
    'SC2M3_PT_effects': 'NODES',
    'SC2M3_PT_physics': 'NODES',
    'SC2M3_PT_behaviors': 'NODES',
    'SC2M3_PT_cameras': 'NODES',
    'SC2M3_PT_nodes_panel': 'NODES',
    'SC2M3_PT_export': 'EXPORT',
    'SC2M3_PT_editor_preview': 'EXPORT',
    'SC2M3_PT_tools': 'EXPORT',
}

NODE_KIND_INFO = {
    'particle': ('粒子发射器', 'PARTICLES'),
    'ribbon': ('丝带', 'CURVE_DATA'),
    'force': ('力场', 'FORCE_WIND'),
    'projection': ('投影器', 'MOD_UVPROJECT'),
    'light': ('灯光', 'LIGHT'),
    'camera': ('相机', 'CAMERA_DATA'),
    'physics': ('物理刚体', 'RIGID_BODY'),
    'joint': ('物理关节', 'RIGID_BODY_CONSTRAINT'),
    'billboard': ('公告板 Billboard', 'ORIENTATION_VIEW'),
    'ik': ('IK 腿部行为', 'CON_KINEMATIC'),
    'warp': ('顶点扭曲 Warp', 'MOD_WARP'),
    'shadow_box': ('阴影盒 ShadowBox', 'SHADING_BBOX'),
    'event': ('动画事件', 'EVENT_A'),
    'collision_edit': ('碰撞网格编辑', 'MESH_DATA'),
    'volume': ('命中 / 附着体积', 'CUBE'),
}


def _tab_visible(context, tab):
    """Filter panels by workspace tab only inside the 3D View N-panel sidebar."""
    region = getattr(context, 'region', None)
    if region is None or region.type != 'UI':
        return True
    scene = getattr(context, 'scene', None)
    if scene is None:
        return True
    return getattr(scene, 'sc2_m3_ui_tab', 'MODEL') == tab


def _selected_node_info(context):
    obj = getattr(context, 'object', None)
    if obj is None:
        return None
    from .blender.parameter_animation import node_kind
    kind = node_kind(obj) or obj.get('sc2_m3_node')
    if kind:
        label, icon = NODE_KIND_INFO.get(kind, (str(kind), 'EMPTY_DATA'))
        return kind, label, icon
    if obj.get('sc2_m3_collision_edit'):
        return 'collision_edit', '碰撞网格编辑', 'MESH_DATA'
    if obj.get('sc2_m3_volume_kind'):
        return 'volume', '命中 / 附着体积', 'CUBE'
    return None


def _format_size(num_bytes):
    size = float(num_bytes or 0)
    if size >= 1024 * 1024:
        return f'{size / (1024 * 1024):.2f} MB'
    if size >= 1024:
        return f'{size / 1024:.1f} KB'
    return f'{int(size)} B'


def _draw_texture_search_paths(layout, prefs, show_options=True):
    paths = layout.box()
    header = paths.row(align=True)
    header.label(text='贴图搜索路径', icon='FILE_FOLDER')
    header.operator('sc2_m3.texture_path_add', text='添加', icon='ADD')
    entries = list(prefs.texture_paths[:8]) if prefs else []
    if entries:
        col = paths.column(align=True)
        for index, entry in enumerate(entries):
            row = col.row(align=True)
            row.prop(entry, 'enabled', text='')
            row.label(text=os.path.basename(entry.path.rstrip('/\\')) or entry.path)
            up = row.operator('sc2_m3.texture_path_move', text='', icon='TRIA_UP')
            up.index = index; up.direction = -1
            down = row.operator('sc2_m3.texture_path_move', text='', icon='TRIA_DOWN')
            down.index = index; down.direction = 1
            remove = row.operator('sc2_m3.texture_path_remove', text='', icon='X')
            remove.index = index
        if prefs and len(prefs.texture_paths) > 8:
            paths.label(text=f'…还有 {len(prefs.texture_paths) - 8} 条路径（偏好设置中管理）')
    else:
        paths.label(text='未设额外目录（自动搜索模型目录）', icon='INFO')
    if show_options and prefs is not None:
        paths.prop(prefs, 'search_subfolders')
        paths.prop(prefs, 'copy_textures_to', text='复制到')


def _material_badge(material, special_materials):
    skind = special_materials.kind_of(material)
    if skind == 'creep':
        return 'Creep'
    if skind is not None:
        return skind.capitalize()
    mode = int(material.get(materials_module.BLEND_MODE_PROP, 0) or 0)
    return BLEND_LABELS.get(mode, str(mode))


def _draw_material_card(layout, material, special_materials):
    card = layout.box()
    header = card.row(align=True)
    header.prop(material, 'name', text='', icon='MATERIAL')
    skind = special_materials.kind_of(material)
    if skind == 'creep':
        card.label(text='SC2 Creep：接触游戏菌毯时可见', icon='INFO')
        col = card.column(align=True)
        col.prop(material, f'["{special_materials.LOW}"]', text='低画质强制显示')
        col.prop(material, f'["{special_materials.MASK}"]', text='遮罩路径（游戏未使用）')
        col.prop(material, f'["{special_materials.CHANNEL}"]', text='M3 通道 (2=A, 3=R, 4=G, 5=B)')
        return
    if skind is not None:
        row = card.row(align=True)
        row.label(text=special_materials.KIND_LABELS.get(skind, skind), icon='SHADERFX')
        edit_op = row.operator('sc2_m3.special_material', text='参数…', icon='PREFERENCES')
        edit_op.material = material.name
        edit_op.kind = skind
        if skind == 'composite':
            sections = special_materials.get_spec(material).get('sections', [])
            if sections:
                scol = card.column(align=True)
                for idx, item in enumerate(sections):
                    srow = scol.row(align=True)
                    tog = srow.operator('sc2_m3.composite_section', text='',
                                        icon='CHECKBOX_HLT' if item.get('enabled', True) else 'CHECKBOX_DEHLT')
                    tog.material = material.name; tog.operation = 'TOGGLE'; tog.index = idx
                    srow.label(text=f"{idx + 1}. {item.get('material', '?')} ({item.get('opacity', 1.0):.2f})")
                    ed = srow.operator('sc2_m3.composite_section', text='', icon='PREFERENCES')
                    ed.material = material.name; ed.operation = 'EDIT'; ed.index = idx
                    rm = srow.operator('sc2_m3.composite_section', text='', icon='X')
                    rm.material = material.name; rm.operation = 'REMOVE'; rm.index = idx
            add_sec = card.operator('sc2_m3.composite_section', text='添加合成子层…', icon='ADD')
            add_sec.material = material.name; add_sec.operation = 'ADD'
        return

    row = card.row(align=True)
    row.operator('sc2_m3.standard_settings', text='标准参数…', icon='PREFERENCES').material = material.name
    row.operator('sc2_m3.material_layer', text='编辑图层…', icon='TEXTURE').material = material.name

    mode = int(material.get(materials_module.BLEND_MODE_PROP, 0) or 0)
    crow = card.row(align=True)
    crow.context_pointer_set('sc2_m3_material', material)
    crow.operator_menu_enum('sc2_m3.material_blend', 'mode',
                            text=f'混合: {BLEND_LABELS.get(mode, mode)}')
    if materials_module.ALPHA_TEST_PROP in material:
        crow.prop(material, f'["{materials_module.ALPHA_TEST_PROP}"]', text='Alpha')
    else:
        crow.label(text='Alpha: 0')

    flags = int(material.get(materials_module.FLAGS_PROP, 0) or 0)
    frow = card.row(align=True)
    _draw_material_flag(frow, '双面', materials_module.FLAG_TWO_SIDED, flags, material)
    _draw_material_flag(frow, '无光照', materials_module.FLAG_UNSHADED, flags, material)
    _draw_material_flag(frow, '不投影', materials_module.FLAG_NO_SHADOWS, flags, material)


def _draw_attachment_bone_color(layout, obj):
    if obj is None or obj.type != 'ARMATURE':
        return
    if not hasattr(obj, attachments.ATTACHMENT_BONE_COLOR_PROP):
        return
    if not attachments.attachment_bones(obj):
        return
    row = layout.row(align=True)
    row.label(text='附加点骨骼颜色', icon='COLOR')
    row.prop(obj, attachments.ATTACHMENT_BONE_COLOR_PROP, text='')
    row.operator_menu_enum('sc2_m3.attachment_bone_color_preset', 'preset',
                           text='', icon='PRESET')
    if obj.get(attachments.ATTACHMENT_BONE_COLOR_CUSTOM_PROP, False):
        reset = row.operator('sc2_m3.attachment_bone_color_preset', text='', icon='LOOP_BACK')
        reset.preset = 'DEFAULT'


def _draw_overview(layout, context, obj):
    if obj is None:
        layout.label(text="选中骨架后显示模型概况", icon="INFO")
        return
    meshes = _model_meshes(obj)
    box = layout.box()
    header = box.row(align=True)
    skin_bones = int(obj.get('sc2_m3_skin_bones', 0) or 0)
    summary = f'骨骼 {len(obj.data.bones)}'
    if skin_bones:
        summary += f'（蒙皮 {skin_bones}）'
    summary += f' · 网格 {len(meshes)}'
    header.label(text=summary, icon='ARMATURE_DATA')
    from .blender import import_log
    if import_log.name_of(obj):
        header.operator('sc2_m3.show_import_log', text='', icon='TEXT')

    unused = int(obj.get('sc2_m3_unused_bones', 0) or 0)
    if unused:
        box.label(text=f'未使用骨骼 {unused} 根（可在输出页开启精简）', icon='INFO')

    row = box.row(align=True)
    row.prop(obj, 'show_in_front', text='透视显示', toggle=True, icon='XRAY')
    row.prop(obj.data, 'display_type', text='')

    collections = obj.data.collections
    visible_cols = [collections.get(name) for name in attachments.BONE_COLLECTION_ORDER
                    if collections.get(name) is not None]
    if visible_cols:
        col_box = box.column(align=True)
        for i in range(0, len(visible_cols), 2):
            crow = col_box.row(align=True)
            for collection in visible_cols[i:i + 2]:
                crow.prop(collection, 'is_visible',
                          text=f'{collection.name} ({len(collection.bones)})', toggle=True)

    _draw_attachment_bone_color(box, obj)

    data = vertex_data_summary(obj)
    if data is not None:
        vbox = layout.box()
        vbox.label(text='网格顶点属性', icon='MESH_DATA')
        col = vbox.column(align=True)
        for key_label, val in (
            ('UV 层', '、'.join(data['uv_layers']) or '无'),
            ('法线', '自定义拆分法线' if data['custom_normals'] else '自动'),
            ('切线', '已导入' if data['tangents'] else '无'),
            ('顶点色', '、'.join(data['colors']) or '无'),
        ):
            split = col.split(factor=0.34, align=True)
            split.label(text=key_label)
            split.label(text=val)

    att_count = len(attachments.attachment_objects(obj))
    fx_count = sum(len(effects.objects_of(obj, cat)) for cat in effects.EFFECT_CATEGORIES)
    ref_items = [
        ('附加点', att_count, 'sc2_m3_show_attachments'),
        ('特效', fx_count, 'sc2_m3_show_effects'),
    ] + [
        (label, len(references.objects_of(obj, key)), prop)
        for key, label, prop in (
            ('hittests', '命中体积', 'sc2_m3_show_hittests'),
            ('volumes', '附着体积', 'sc2_m3_show_volumes'),
            ('lights', '灯光', 'sc2_m3_show_lights'),
            ('cameras', '相机', 'sc2_m3_show_cameras'),
        )
    ]
    present = [(label, count, prop) for label, count, prop in ref_items if count > 0]
    if present:
        sbox = layout.box()
        sbox.label(text='辅助对象可见性', icon='HIDE_OFF')
        col = sbox.column(align=True)
        for i in range(0, len(present), 2):
            srow = col.row(align=True)
            for label, count, prop in present[i:i + 2]:
                srow.prop(obj, prop, text=f'{label} ({count})', toggle=True)


def _draw_source(layout, obj):
    info = archive.info(obj)
    if info is None:
        box = layout.box()
        box.label(text='未记录 M3 原始归档（请先转换为 M3）', icon='ERROR')
        return
    name = info['path'].rsplit('\\', 1)[-1].rsplit('/', 1)[-1]
    row = layout.row(align=True)
    row.label(text=f'归档：{name}（{_format_size(info["size"])}）', icon='FILE')


def _draw_animation(layout, context, obj):
    if obj is None:
        layout.label(text="选中骨架后显示动画片段", icon="INFO")
        return
    clips = _clip_names(obj)
    box = layout.box()
    header = box.row(align=True)
    header.label(text=f'动画片段 ({len(clips)})', icon='ACTION')
    create = header.row(align=True)
    create.enabled = archive.has_source(obj) and context.mode in ('OBJECT', 'POSE')
    create.operator('sc2_m3.parameter_clip', text='新建…', icon='ADD')

    from .blender import animation_sets as sets
    srow = box.row(align=True)
    srow.label(text='集合：' + sets.active(obj), icon='GROUP')
    srow.operator('sc2_m3.animation_set', text='管理…', icon='PREFERENCES')
    srow.operator('sc2_m3.goto_time_zero', text='帧 0', icon='REW')
    frow = box.row(align=True)
    invert = frow.row(align=True); invert.enabled = sets.active(obj) != sets.DEFAULT
    invert.operator('sc2_m3.animation_set', text='反选').operation = 'INVERT'
    frow.operator('sc2_m3.animation_set', text='时间排序',
                  depress=bool(obj.get(sets.SORT, False))).operation = 'SORT'
    frow.operator('sc2_m3.animation_set', text='同步时间轴',
                  depress=bool(obj.get(sets.TIMELINE, False))).operation = 'TIMELINE'

    if not clips:
        box.label(text='这个模型没有动画', icon='INFO')
        return

    lrow = box.row()
    lrow.template_list('SC2M3_UL_clips', '', obj, 'sc2_m3_clip_items',
                       obj, 'sc2_m3_clip_index', rows=5)
    col = lrow.column(align=True)
    col.operator('sc2_m3.clip_step', text='', icon='TRIA_UP').direction = -1
    col.operator('sc2_m3.clip_step', text='', icon='TRIA_DOWN').direction = 1
    action = obj.animation_data.action if obj.animation_data else None
    if action is not None:
        col.separator()
        col.operator('sc2_m3.clip_rename', text='', icon='GREASEPENCIL')
        col.operator('sc2_m3.clip_manage', text='', icon='DUPLICATE')

    if action is None:
        return

    trow = box.row(align=True)
    trow.operator('sc2_m3.animation_name_check', text='名称检查', icon='CHECKMARK')
    trow.operator('sc2_m3.fuzzy_match_test', text='模糊匹配 (§49)', icon='VIEWZOOM')
    from .animation_authoring_ui import draw_name_check
    draw_name_check(box, action.get(animations.CLIP_PROP, action.name))

    _draw_anim_props(layout, context, obj, action)


def _draw_anim_props(parent, context, obj, action):
    """Anim Props + track sets of the selected clip."""
    props = parent.box()
    start = action.get(animations.CLIP_START_PROP, 0) or 0
    end = action.get(animations.CLIP_END_PROP, 0) or 0
    header = props.row(align=True)
    header.label(text=f'{action.get(animations.CLIP_PROP, action.name)} ({start}–{end} ms)',
                 icon='PROPERTIES')
    header.operator('sc2_m3.animation_set', text='用时间轴范围').operation = 'RANGE'

    row = props.row(align=True)
    row.prop(action, f'["{animations.CLIP_START_PROP}"]', text='起(ms)')
    row.prop(action, f'["{animations.CLIP_END_PROP}"]', text='止(ms)')
    row = props.row(align=True)
    row.prop(action, f'["{animations.FREQUENCY_PROP}"]', text='权重')
    row.prop(action, f'["{animations.BLEND_PROP}"]', text='混合(ms)')
    props.prop(action, f'["{animations.SPEED_PROP}"]', text='移动速度')

    flags_value = int(action.get(animations.FLAGS_PROP, 0) or 0)
    frow = props.row(align=True)
    for bit, label in ((1, '非循环'), (2, '创建即启'), (8, '预览全局')):
        toggle = frow.operator('sc2_m3.clip_flag', text=label,
                               depress=bool(flags_value & bit))
        toggle.bit = bit

    scene = getattr(context, 'scene', None)
    has_advanced = animations.FLAGS_PROP in action or anim_props.SETS_PROP in action
    if has_advanced and scene is not None and hasattr(scene, 'sc2_m3_ui_show_advanced_anim'):
        adv_open = bool(scene.sc2_m3_ui_show_advanced_anim)
        props.prop(scene, 'sc2_m3_ui_show_advanced_anim', text='高级原始数据 (flags / 集合字节)',
                   icon='DISCLOSURE_TRI_DOWN' if adv_open else 'DISCLOSURE_TRI_RIGHT',
                   emboss=False)
        if adv_open:
            acol = props.column(align=True)
            if animations.FLAGS_PROP in action:
                acol.prop(action, f'["{animations.FLAGS_PROP}"]', text='原始 flags')
            if anim_props.SETS_PROP in action:
                acol.prop(action, f'["{anim_props.SETS_PROP}"]', text='原生集合字节')

    for problem in anim_props.validate(anim_props.collect([a for a, _ in animations.model_actions(obj)]))[:2]:
        props.label(text=problem, icon='ERROR')

    sets = track_sets.sets_for_clip(obj, action.get(animations.CLIP_PROP, ''))
    if not sets:
        return
    tracksets = parent.box()
    clip_default, clip_pattern = core_priority.explain(
        action.get(animations.CLIP_PROP, ''))
    tracksets.label(text=f'片段轨道集 ({len(sets)}) · 默认优先级 {clip_default} ({clip_pattern})',
                    icon='NLA')
    for entry in sets:
        _draw_trackset_row(tracksets, obj, entry)


def _draw_trackset_row(layout, obj, entry):
    title = track_sets.edited_name(obj, entry)
    concurrent = track_sets.edited_concurrent(obj, entry)
    row = layout.row(align=True)
    rename = row.operator('sc2_m3.trackset_rename', text=title, icon='FONT_DATA')
    rename.index = entry['index']
    rename.name = title
    bones = sum(1 for track in entry['tracks'] if track['kind'] == 'bone')
    others = len(entry['tracks']) - bones
    label = f'{bones}骨' + (f'+{others}' if others else '')
    row.label(text=label)
    toggle = row.operator('sc2_m3.trackset_concurrent',
                          text='并行' if concurrent else '单层',
                          depress=concurrent)
    toggle.index = entry['index']
    level = track_sets.edited_priority(obj, entry)
    priority_button = row.operator('sc2_m3.trackset_priority',
                                   text=f'P{level}')
    priority_button.index = entry['index']
    priority_button.value = level
    members = row.operator('sc2_m3.trackset_members', text='', icon='PROPERTIES')
    members.clip = entry['clip']; members.name = title


def _draw_materials(layout, context, obj):
    has_source = obj is not None and archive.has_source(obj)
    tools = layout.box()
    prow = tools.row(align=True); prow.enabled = has_source
    prow.operator('sc2_m3.viewer_materials', text='查看器外观', icon='SHADING_RENDERED')
    prow.operator('sc2_m3.material_preview', text='实时预览', icon='MATERIAL')
    if obj and obj.get('sc2_m3_material_preview'):
        prow.operator('sc2_m3.material_preview', text='', icon='LOOP_BACK').disable = True

    arow = tools.row(align=True)
    arow.operator('sc2_m3.material_bake', text='烘焙 PBR', icon='RENDER_STILL')
    srow = arow.row(align=True); srow.enabled = has_source
    srow.operator('sc2_m3.creep_material', text='Creep')
    srow.operator('sc2_m3.special_material', text='特殊材质')

    if obj and obj.get('sc2_m3_material_preview_error'):
        layout.label(text=obj['sc2_m3_material_preview_error'], icon='ERROR')

    unique = _materials_of(_panel_meshes(context))
    if not unique:
        layout.label(text='这个模型没有材质', icon='INFO')
        return

    from .blender import special_materials
    scene = getattr(context, 'scene', None)
    show_all = len(unique) <= 2 or bool(getattr(scene, 'sc2_m3_material_show_all', False))

    if len(unique) > 2:
        sel_box = layout.box()
        sh = sel_box.row(align=True)
        sh.label(text=f'材质列表 ({len(unique)})', icon='MATERIAL')
        if scene is not None and hasattr(scene, 'sc2_m3_material_show_all'):
            sh.prop(scene, 'sc2_m3_material_show_all', text='展开全部', toggle=True)
        active_name = getattr(scene, 'sc2_m3_active_material', '') if scene else ''
        active_mat = next((m for m in unique if m.name == active_name), None)
        if active_mat is None:
            active_obj_mat = getattr(getattr(context, 'active_object', None), 'active_material', None)
            active_mat = active_obj_mat if active_obj_mat in unique else unique[0]

        if not show_all:
            col = sel_box.column(align=True)
            for mat in unique:
                row = col.row(align=True)
                badge = _material_badge(mat, special_materials)
                op = row.operator('sc2_m3.ui_select_material',
                                  text=f'{mat.name}  [{badge}]',
                                  icon='MATERIAL' if mat == active_mat else 'NONE',
                                  depress=(mat == active_mat))
                op.material = mat.name
            _draw_material_card(layout, active_mat, special_materials)
            return

    for material in unique:
        _draw_material_card(layout, material, special_materials)


def _draw_material_flag(row, label, flag, flags, material):
    toggle = row.operator('sc2_m3.material_flag', text=label,
                          depress=bool(flags & flag))
    toggle.flag = flag
    toggle.material = material.name


def _draw_rig(layout, context, obj):
    if obj is None:
        layout.label(text="选中骨架后编辑骨骼与附加点", icon="INFO")
        return
    bbox = layout.box()
    bbox.label(text='骨骼编辑', icon='BONE_DATA')
    row = bbox.row(align=True)
    row.operator('sc2_m3.bone_add', text='新增…', icon='ADD')
    row.operator('sc2_m3.bone_rename', text='改名…', icon='GREASEPENCIL')
    row.operator('sc2_m3.bone_remove', text='删除…', icon='REMOVE')

    points = attachments.attachment_objects(obj)
    box = layout.box()
    header = box.row(align=True)
    header.label(text=f'附加点 ({len(points)})', icon='EMPTY_ARROWS')
    scene = getattr(context, 'scene', None)
    if points:
        header.prop(obj, 'sc2_m3_show_attachments', text='', icon='HIDE_OFF', toggle=True)
        if scene is not None and hasattr(scene, 'sc2_m3_show_attachment_overlay'):
            header.prop(scene, 'sc2_m3_show_attachment_overlay', text='',
                        icon='FONT_DATA', toggle=True)
        header.operator('sc2_m3.select_attachments', text='全选', icon='RESTRICT_SELECT_OFF')
    _draw_attachment_bone_color(box, obj)

    page_size = 6
    show_all = bool(getattr(scene, 'sc2_m3_attach_show_all', False)) if scene else False
    if points:
        from .blender import attachment_preview
        selected_samples = attachment_preview.selected_attachments(context)
        selected_ids = {id(item.obj) for item in selected_samples}
        active_sample = selected_samples[-1] if selected_samples else None

        total_pages = max(1, (len(points) + page_size - 1) // page_size)
        page = min(max(0, int(getattr(scene, 'sc2_m3_attach_page', 0) if scene else 0)),
                   total_pages - 1)
        shown = points if show_all else points[page * page_size:(page + 1) * page_size]
        col = box.column(align=True)
        for point in shown:
            row = col.row(align=True)
            is_active = (context.active_object == point) or (
                active_sample is not None and active_sample.obj == point and active_sample.is_active)
            is_selected = is_active or (id(point) in selected_ids)
            sel = row.operator('sc2_m3.ui_select_object', text='',
                               icon='RADIOBUT_ON' if is_active else 'RESTRICT_SELECT_OFF',
                               depress=is_selected)
            sel.object_name = point.name
            row.prop(point, 'name', text='')
            row.label(text=point.parent_bone or point.get('sc2_m3_bone', ''))
            if context.active_object == point:
                row.operator('sc2_m3.attachment_remove', text='', icon='X')
        if len(points) > page_size:
            prow = box.row(align=True)
            if not show_all:
                prev_op = prow.operator('sc2_m3.ui_attach_page', text='', icon='TRIA_LEFT')
                prev_op.delta = -1; prev_op.total = total_pages
                prow.label(text=f'第 {page + 1} / {total_pages} 页')
                next_op = prow.operator('sc2_m3.ui_attach_page', text='', icon='TRIA_RIGHT')
                next_op.delta = 1; next_op.total = total_pages
            if scene is not None and hasattr(scene, 'sc2_m3_attach_show_all'):
                prow.prop(scene, 'sc2_m3_attach_show_all', text='全部', toggle=True)
        if active_sample is not None:
            info = box.box()
            irow = info.row(align=True)
            irow.label(text=f'已选：{active_sample.name}', icon='EMPTY_ARROWS')
            if len(selected_samples) > 1:
                irow.label(text=f'共 {len(selected_samples)} 个')
            focus = irow.operator('sc2_m3.ui_focus_object', text='', icon='VIEWZOOM')
            focus.object_name = active_sample.name
            pos_text = attachment_preview.format_position(active_sample.position)
            info.label(text=f'位置：{pos_text}', icon='ORIENTATION_GLOBAL')
            if attachment_preview.has_local_offset(active_sample):
                local_text = attachment_preview.format_position(active_sample.local_position)
                info.label(text=f'本地：{local_text}', icon='ORIENTATION_LOCAL')
            if active_sample.bone_missing:
                wrow = info.row(align=True)
                wrow.alert = True
                missing_name = f'（{active_sample.bone_name} 不存在）' if active_sample.bone_name else '（未绑定）'
                wrow.label(text=f'骨骼{missing_name}', icon='ERROR')
            elif active_sample.bone_name:
                info.label(text=f'骨骼：{active_sample.bone_name}', icon='BONE_DATA')
            if active_sample.is_drifted:
                drow = info.row(align=True)
                drow.alert = True
                drow.label(text=f'偏离骨骼 {active_sample.drift_distance:.3f}m（导出会回原骨）', icon='ERROR')
                frow = info.row(align=True)
                frow.operator('sc2_m3.attachment_snap_to_bone', text='吸附回骨骼', icon='SNAP_ON')
                frow.operator('sc2_m3.attachment_bake_bone', text='此处建骨重绑', icon='BONE_DATA')
    else:
        box.label(text='暂无附加点', icon='INFO')

    acol = box.column(align=True)
    arow = acol.row(align=True)
    arow.operator('sc2_m3.attachment_add', text='新增…', icon='ADD')
    arow.operator('sc2_m3.attachment_add_at_cursor', text='游标处新建…', icon='CURSOR')
    rrow = acol.row(align=True)
    rrow.operator_context = 'INVOKE_DEFAULT'
    rrow.operator('sc2_m3.attachment_rebind', text='更改绑定骨骼…', icon='LINKED')

    presets = layout.box()
    presets.label(text='预制模板', icon='PRESET')
    col = presets.column(align=True)
    row = col.row(align=True)
    row.operator_menu_enum('sc2_m3.add_preset_bone', 'preset', text='添加预制骨骼')
    row.operator('sc2_m3.add_humanoid_rig', text='补齐人形骨架', icon='ARMATURE_DATA')
    row = col.row(align=True)
    row.operator_menu_enum('sc2_m3.add_attachment_preset', 'preset', text='添加预制附加点')
    row.operator('sc2_m3.add_all_attachments', text='全套附加点', icon='EMPTY_ARROWS')


def _draw_nodes(layout, context, obj):
    if obj is None:
        layout.label(text="选中骨架后新建节点", icon="INFO")
        return
    from . import authoring_ui
    from .blender.node_parameters import PARAMETERS
    info = _selected_node_info(context)
    if info is None:
        layout.label(text='选中灯光、相机、特效、物理或事件节点后编辑', icon='INFO')
        layout.menu('SC2M3_MT_root', text='按类型新建…', icon='ADD')
        return
    kind, kind_label, kind_icon = info
    active_obj = context.object

    head = layout.box()
    hrow = head.row(align=True)
    hrow.label(text=f'{kind_label}：{active_obj.name}', icon=kind_icon)
    bone_name = getattr(active_obj, 'parent_bone', '') or active_obj.get('sc2_m3_bone', '')
    if bone_name:
        head.label(text=f'绑定骨骼：{bone_name}', icon='BONE_DATA')

    if kind in PARAMETERS:
        row = head.row(align=True)
        row.operator('sc2_m3.node_settings', text='编辑参数…', icon='PREFERENCES')
        row.operator('sc2_m3.node_manage', text='复制 / 删除…', icon='DUPLICATE')

    if kind == 'volume':
        authoring_ui.draw_volume(layout, context)
    if kind == 'physics':
        authoring_ui.draw_physics_shapes(layout, active_obj)
        row = layout.row(align=True)
        for operation, title in (('PICK', '拾取碰撞网格'), ('ADD', '追加'), ('EDIT', '编辑')):
            row.operator('sc2_m3.physics_mesh', text=title).operation = operation
    if kind == 'joint':
        layout.operator('sc2_m3.joint_frames', icon='LINKED')
        jbox = layout.box(); jbox.label(text='关节坐标系对齐 (§18)', icon='ORIENTATION_LOCAL')
        jbox.operator('sc2_m3.joint_align', text='重置轴向为默认').action = 'RESET_AXIS'
        col = jbox.column(align=True)
        jrow = col.row(align=True)
        jrow.operator('sc2_m3.joint_align', text='位置→骨1').action = 'ALIGN_POS_BONE1'
        jrow.operator('sc2_m3.joint_align', text='位置→骨2').action = 'ALIGN_POS_BONE2'
        jrow = col.row(align=True)
        jrow.operator('sc2_m3.joint_align', text='旋转→骨1').action = 'ALIGN_ROT_BONE1'
        jrow.operator('sc2_m3.joint_align', text='旋转→骨2').action = 'ALIGN_ROT_BONE2'
        jrow = col.row(align=True)
        jrow.operator('sc2_m3.joint_align', text='前向 +90°').action = 'ROTATE_FWD_90'
        jrow.operator('sc2_m3.joint_align', text='上向 +90°').action = 'ROTATE_UP_90'
    if kind == 'particle':
        col = layout.column(align=True)
        row = col.row(align=True)
        row.operator('sc2_m3.particle_mesh', text='网格发射源')
        row.operator('sc2_m3.particle_spline', text='样条发射源')
        row = col.row(align=True)
        row.operator('sc2_m3.particle_models', text='模型粒子')
        row.operator('sc2_m3.particle_auto_max', text='自动最大数')
        col.operator('sc2_m3.particle_copy', text='添加粒子复制系统')
    if kind == 'ribbon':
        layout.operator('sc2_m3.spline_simulation', text='丝带噪波与力场设置…', icon='MOD_NOISE')
    if kind == 'event':
        from .blender import event_edit
        ebox = layout.box()
        times = event_edit.times_of(active_obj)
        ebox.label(text=f"事件：{active_obj.get(event_edit.NAME_PROP, '')}（{len(times)} 帧）", icon='EVENT_A')
        erow = ebox.row(align=True)
        erow.operator('sc2_m3.event_keys', text='<').action = 'PREV'
        erow.operator('sc2_m3.event_keys', text='+ Key').action = 'ADD'
        erow.operator('sc2_m3.event_keys', text='- Key').action = 'REMOVE'
        erow.operator('sc2_m3.event_keys', text='>').action = 'NEXT'
        ebox.operator('sc2_m3.event_keys', text='更改事件类型…').action = 'CHANGE_TYPE'
    if kind == 'camera':
        layout.operator('sc2_m3.camera_target', icon='TRACKER')
    if active_obj.get('sc2_m3_collision_edit'):
        layout.operator('sc2_m3.physics_mesh', text='保存碰撞网格编辑', icon='CHECKMARK').operation = 'SAVE'
    authoring_ui.draw_effect_transform(layout, context)
    from . import spline_authoring_ui
    spline_authoring_ui.draw(layout, context)


def _draw_effects(layout, context, obj):
    if obj is None:
        layout.label(text="选中骨架后显示特效", icon="INFO")
        return
    counts = {category: len(effects.objects_of(obj, category))
              for category in effects.EFFECT_CATEGORIES}
    from .blender import nodes
    layout.menu('SC2M3_MT_particles', text='新建粒子 / 丝带 / 力场 / 投影…', icon='ADD')
    for category, kind in (('particles', 'particle'), ('ribbons', 'ribbon'),
                           ('projections', 'projection'), ('forces', 'force')):
        counts[category] += len(nodes.nodes(obj, kind))

    box = layout.box()
    header = box.row(align=True)
    header.label(text='特效概况', icon='PARTICLES')
    header.prop(obj, 'sc2_m3_show_effects', text='显示', icon='HIDE_OFF', toggle=True)
    if not any(counts.values()):
        box.label(text='暂无特效节点，可通过上方菜单新建', icon='INFO')
        return
    box.label(text=f'粒子 {counts["particles"]} · 丝带 {counts["ribbons"]} · '
                   f'投影 {counts["projections"]} · 力场 {counts["forces"]}')
    material_names = [name for name in
                      str(obj.get(effects.EFFECT_MATERIALS_PROP, '')).split('\n')
                      if name]
    if material_names:
        shown = '、'.join(material_names[:2])
        more = f' 等 {len(material_names)} 种' if len(material_names) > 2 else ''
        box.label(text=f'材质：{shown}{more}', icon='MATERIAL')

    pbox = layout.box()
    pbox.label(text='视口预览', icon='PLAY')
    status = particle_preview.status()
    prow = pbox.row(align=True)
    prow.operator('sc2_m3.particle_preview',
                  text='停止粒子预览' if status['running'] else '播放粒子预览',
                  icon='PAUSE' if status['running'] else 'PLAY',
                  depress=status['running'])
    if status['running']:
        prow.label(text=f'{status["count"]} 粒子')
    if status['error']:
        pbox.label(text=status['error'], icon='ERROR')
    if counts['ribbons']:
        rrow = pbox.row(align=True)
        rrow.operator('sc2_m3.ribbon_geometry', text='丝带预览', icon='PLAY').operation = 'PREVIEW'
        rrow.operator('sc2_m3.ribbon_geometry', text='', icon='X').operation = 'CLEAR'
        rrow.operator('sc2_m3.ribbon_geometry', text='烘焙丝带', icon='MESH_DATA').operation = 'BAKE'

    bbox = layout.box()
    bbox.label(text='碰撞与渲染烘焙', icon='MESH_DATA')
    bbox.operator('sc2_m3.particle_collision_targets', text='碰撞表面设置…', icon='MOD_PHYSICS')
    baked = particle_bake.baked_objects(obj)
    row = bbox.row(align=True)
    row.operator('sc2_m3.bake_particles', text='烘焙为网格', icon='MESH_DATA')
    row.operator('sc2_m3.make_editable', text='转为可编辑', icon='MESH_ICOSPHERE')
    if baked:
        rrow = bbox.row(align=True)
        rrow.label(text=f'已烘焙 {len(baked)} 个网格', icon='CHECKMARK')
        rrow.operator('sc2_m3.repair_particle_materials', text='修复透明', icon='MATERIAL')


def _draw_export(layout, context, obj, show_source=True):
    if obj is None:
        layout.label(text="选中骨架后导出", icon="INFO")
        return
    if show_source:
        _draw_source(layout, obj)
    if not archive.has_source(obj):
        box = layout.box()
        box.label(text='需先转换为 M3，再导出模型或动画', icon='INFO')
        box.operator('sc2_m3.convert_to_m3', text='转换为 M3…', icon='EXPORT')
        return

    box = layout.box()
    from . import bl_info
    ver = '.'.join(str(x) for x in bl_info.get('version', (0, 4, 0)))
    box.label(text=f'导出 (v{ver})', icon='EXPORT')
    primary = box.row()
    primary.scale_y = 1.2
    primary.operator('sc2_m3.export', text='导出完整 M3 (.m3)…', icon='EXPORT')

    col = box.column(align=True)
    row = col.row(align=True)
    row.operator('sc2_m3.export_model_only', text='仅模型 (.m3)', icon='MESH_DATA')
    row.operator('sc2_m3.export_m3a', text='仅动画 (.m3a)', icon='ACTION')
    row = col.row(align=True)
    row.operator('sc2_m3.export_multianim', text='多文件动画…', icon='NLA')
    row.operator('sc2_m3.export_variants', text='多模型 / 悬崖…', icon='OUTLINER_OB_GROUP_INSTANCE')
    row = col.row(align=True)
    row.operator_menu_enum('sc2_m3.export_split', 'kind', text='拆分灯光/粒子')
    row.operator('sc2_m3.check_object_names', text='命名检查', icon='VIEWZOOM')

    cbox = layout.box()
    commit_path = str(context.scene.get('sc2_m3_commit_path', '')).strip()
    ch = cbox.row(align=True)
    ch.label(text='提交 (Commit)', icon='CHECKMARK')
    if not commit_path:
        ch.operator('sc2_m3.export_options', text='设置目录…', icon='FILE_FOLDER')
    else:
        cbox.label(text=commit_path, icon='FILE_FOLDER')
    crow = cbox.row(align=True)
    crow.enabled = bool(commit_path)
    crow.operator('sc2_m3.commit', text='提交当前', icon='CHECKMARK').scope = 'CURRENT'
    crow.operator('sc2_m3.commit', text='提交选中', icon='CHECKMARK').scope = 'SELECTED'

    options = layout.box()
    oh = options.row(align=True)
    mode = str(context.scene.get('sc2_m3_output_mode', 'COMPLETE'))
    oh.label(text=f'模式：{mode}', icon='TOOL_SETTINGS')
    oh.operator('sc2_m3.export_options', text='设置…', icon='PREFERENCES')

    enabled = bool(context.scene.get('sc2_m3_bone_reduction', False))
    status = live_module.status()
    trow = options.row(align=True)
    trow.operator('sc2_m3.toggle_reduction', text='精简骨骼',
                  icon='CHECKBOX_HLT' if enabled else 'CHECKBOX_DEHLT',
                  depress=enabled)
    trow.operator('sc2_m3.live_update',
                  text=f'停止更新 ({status["exports"]})' if status['enabled'] else '实时更新',
                  icon='PAUSE' if status['enabled'] else 'PLAY',
                  depress=status['enabled'])
    if status['error']:
        options.label(text=status['error'], icon='ERROR')


def _draw_model(layout, context, obj, show_source=True):
    """Kept for the object properties panel: a compact summary."""
    if obj is None or obj.type != 'ARMATURE':
        layout.label(text='选中一个 M3 骨架后显示模型信息', icon='INFO')
        layout.operator('sc2_m3.import', text='导入 M3 模型…', icon='IMPORT')
        return
    _draw_overview(layout, context, obj)
    _draw_export(layout, context, obj, show_source=show_source)


class SC2M3_OT_particle_preview(bpy.types.Operator):
    """播放/停止 M3 粒子的实时模拟"""

    bl_idname = 'sc2_m3.particle_preview'
    bl_label = '粒子实时预览'
    bl_options = {'REGISTER'}

    speed: bpy.props.FloatProperty(name='速度', default=1.0, min=0.1, max=3.0)

    @classmethod
    def poll(cls, context):
        return _model_object(context) is not None

    def execute(self, context):
        armature = _model_object(context)
        if particle_preview.is_running():
            particle_preview.stop()
            self.report({'INFO'}, '已停止粒子预览')
            return {'FINISHED'}

        count = particle_preview.start(context, armature,
                                       importer.bone_order(armature), self.speed)
        if not count:
            self.report({'WARNING'}, '这个模型没有可模拟的粒子系统')
            return {'CANCELLED'}

        self.report({'INFO'}, f'粒子预览已启动，{len(particle_preview.STATE["simulator"].emitters)} 个发射器')
        return {'FINISHED'}


def _selected_armature(context):
    """The armature to work with, also when a mesh is selected."""
    obj = context.active_object
    armature = _model_armature(obj)
    if armature is not None:
        return armature
    for selected in context.selected_objects:
        armature = _model_armature(selected)
        if armature is not None:
            return armature
    return None


def _model_armature(obj):
    """The armature a selection belongs to, or None."""
    if obj is None:
        return None
    if obj.type == 'ARMATURE':
        return obj
    if obj.type == 'MESH':
        from .blender.scene_model import mesh_armature
        return mesh_armature(obj)
    parent = obj.parent
    while parent is not None:
        if parent.type == 'ARMATURE':
            return parent
        parent = parent.parent
    return None


class SC2M3_OT_delete_model(bpy.types.Operator):
    """删除整个模型：骨架、子网格、特效 gizmo、烘焙结果与相关集合"""

    bl_idname = 'sc2_m3.delete_model'
    bl_label = '删除整个模型'
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        armature = _model_armature(context.active_object)
        if armature is None:
            for obj in context.selected_objects:
                armature = _model_armature(obj)
                if armature is not None:
                    break
        if armature is None:
            self.report({'ERROR'}, '请先选中这个模型的骨架或它的网格')
            return {'CANCELLED'}

        name = armature.name
        doomed = set()

        def collect(obj):
            doomed.add(obj)
            for child in obj.children:
                collect(child)

        collect(armature)
        try:
            from .blender import particle_bake
            doomed.update(particle_bake.baked_objects(armature))
        except (ImportError, AttributeError):
            pass

        # every import collection is named "<armature>_<kind>"
        collections = [collection for collection in bpy.data.collections
                       if collection.name == name
                       or collection.name.startswith(name + '_')]
        for collection in collections:
            doomed.update(collection.all_objects)

        # hidden objects cannot be selected, so remove them by datablock
        for obj in list(doomed):
            try:
                obj.hide_viewport = False
                obj.hide_set(False)
                obj.hide_select = False
            except (AttributeError, RuntimeError):
                pass
            bpy.data.objects.remove(obj, do_unlink=True)

        for collection in collections:
            if collection.name in bpy.data.collections:
                bpy.data.collections.remove(collection)

        # the bake parks a shared camera; drop it with the model it framed
        camera = bpy.data.objects.get('SC2M3_EffectCamera')
        if camera is not None:
            bpy.data.objects.remove(camera, do_unlink=True)

        # imported clips keep themselves alive with a fake user
        for action in list(bpy.data.actions):
            if 'sc2_m3_clip_start_ms' in action:
                action.use_fake_user = False
                bpy.data.actions.remove(action)

        try:
            bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True,
                                           do_recursive=True)
        except (AttributeError, RuntimeError):
            pass

        self.report({'INFO'}, f'已删除 {name}：{len(doomed)} 个对象、{len(collections)} 个集合')
        return {'FINISHED'}


class SC2M3_OT_add_preset_bone(bpy.types.Operator):
    """用预制骨骼给模型加一根骨骼（会自动补上缺失的父级）"""

    bl_idname = 'sc2_m3.add_preset_bone'
    bl_label = '添加预制骨骼'
    bl_options = {'REGISTER', 'UNDO'}

    preset: EnumProperty(name='骨骼', items=(
        ('BoneSpine01', '脊椎 01', ''), ('BoneSpine02', '脊椎 02', ''),
        ('BoneChest', '胸腔', ''), ('BoneHead', '头', ''),
        ('BoneArmL', '左上臂', ''), ('BoneArmR', '右上臂', ''),
        ('BoneForearmL', '左前臂', ''), ('BoneForearmR', '右前臂', ''),
        ('BoneLegL', '左腿', ''), ('BoneLegR', '右腿', ''),
        ('BoneFootL', '左脚', ''), ('BoneFootR', '右脚', ''),
        ('Root', 'Root', ''), ('Main', 'Main', ''),
    ), default='BoneSpine01')

    def execute(self, context):
        from .blender import authoring
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        try:
            added = authoring.add_preset_bone(context, armature, self.preset)
        except (ValueError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        if not added:
            self.report({'INFO'}, f'{self.preset} 已存在')
            return {'CANCELLED'}
        self.report({'INFO'}, '已添加：' + '、'.join(added))
        return {'FINISHED'}


class SC2M3_OT_add_attachment_preset(bpy.types.Operator):
    """按标准命名添加一个附加点"""

    bl_idname = 'sc2_m3.add_attachment_preset'
    bl_label = '添加预制附加点'
    bl_options = {'REGISTER', 'UNDO'}

    preset: EnumProperty(name='附加点', items=(
        ('Ref_Origin', 'Ref_Origin（原点）', ''),
        ('Ref_Center', 'Ref_Center（中心）', ''),
        ('Ref_Head', 'Ref_Head（头部）', ''),
        ('Ref_Overhead', 'Ref_Overhead（头顶）', ''),
        ('Ref_Chest', 'Ref_Chest（胸部）', ''),
        ('Ref_Waist', 'Ref_Waist（腰部）', ''),
        ('Ref_Weapon', 'Ref_Weapon（主武器）', ''),
        ('Ref_Weapon 01', 'Ref_Weapon 01（副武器）', ''),
        ('Ref_Weapon Left', 'Ref_Weapon Left（左武器）', ''),
        ('Ref_Weapon Right', 'Ref_Weapon Right（右武器）', ''),
        ('Ref_Hardpoint', 'Ref_Hardpoint（挂载点）', ''),
        ('Ref_Hardpoint 01', 'Ref_Hardpoint 01', ''),
        ('Ref_Hardpoint 02', 'Ref_Hardpoint 02', ''),
        ('Ref_TurretY', 'Ref_TurretY（炮塔偏航）', ''),
        ('Ref_TurretZ', 'Ref_TurretZ（炮塔俯仰）', ''),
        ('Ref_Hit', 'Ref_Hit（受击）', ''),
        ('Ref_Target', 'Ref_Target（目标）', ''),
        ('Ref_Damage', 'Ref_Damage（损伤烟火）', ''),
        ('Ref_Engine', 'Ref_Engine（引擎）', ''),
        ('Ref_Exhaust', 'Ref_Exhaust（尾焰）', ''),
        ('Ref_Shield', 'Ref_Shield（护盾）', ''),
        ('Ref_StatusBar', 'Ref_StatusBar（血条）', ''),
        ('Ref_FootLeft', 'Ref_FootLeft（左脚）', ''),
        ('Ref_FootRight', 'Ref_FootRight（右脚）', ''),
        ('Ref_HandLeft', 'Ref_HandLeft（左手）', ''),
        ('Ref_HandRight', 'Ref_HandRight（右手）', ''),
        ('Ref_Portrait', 'Ref_Portrait（头像）', ''),
        ('Vol_Target', 'Vol_Target（受击体积）', ''),
        ('Vol_Shield', 'Vol_Shield（护盾体积）', ''),
    ), default='Ref_Origin')

    def execute(self, context):
        from .blender import authoring
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        obj = authoring.add_preset_attachment(context, armature, self.preset)
        if obj is None:
            self.report({'ERROR'},
                        f'{self.preset} 需要的骨骼不在骨架里，先加骨骼')
            return {'CANCELLED'}
        self.report({'INFO'}, f'已添加 {obj.name} -> {obj.parent_bone}')
        from .blender import attachment_preview
        attachment_preview.tag_redraw_view3d(context)
        return {'FINISHED'}


class SC2M3_OT_add_humanoid_rig(bpy.types.Operator):
    """一键补齐人形骨架（Main/Root/脊椎/头/四肢）"""

    bl_idname = 'sc2_m3.add_humanoid_rig'
    bl_label = '补齐人形骨架'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .blender import authoring
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        try:
            added = authoring.add_humanoid_rig(context, armature)
        except (ValueError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, f'已添加 {len(added)} 根骨骼')
        return {'FINISHED'}


class SC2M3_OT_add_all_attachments(bpy.types.Operator):
    """按预设一次性添加所有能挂上的附加点"""

    bl_idname = 'sc2_m3.add_all_attachments'
    bl_label = '添加全套附加点'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .blender import authoring
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        created = authoring.add_full_attachment_set(context, armature)
        from .blender import attachment_preview
        attachment_preview.tag_redraw_view3d(context)
        self.report({'INFO'}, f'已添加 {len(created)} 个附加点')
        return {'FINISHED'}


class SC2M3_OT_add_node(bpy.types.Operator):
    """新建一个 M3 节点（灯光/相机/力场/投影/粒子/丝带）"""

    bl_idname = 'sc2_m3.add_node'
    bl_label = '新建节点'
    bl_options = {'REGISTER', 'UNDO'}

    kind: bpy.props.EnumProperty(name='类型', items=(
        ('light', '灯光', '写入 LITE'),
        ('camera', '相机', '写入 CAM_'),
        ('force', '力场', '写入 FOR_'),
        ('projection', '投影器', '写入 PROJ'),
        ('particle', '粒子', '写入 PAR_'),
        ('ribbon', '丝带', '写入 RIB_'),
        ('physics', '物理刚体', '写入 PHRB + PHSH'),
        ('joint', '物理关节', '写入 PHYJ'),
        ('spline_ribbon', '样条丝带', '写入 RIB_ + SRIB'),
        ('warp','顶点扭曲','半径与强度'),('billboard','公告板行为','骨骼面向相机'),
        ('ik','IK 腿部行为','至少三根骨骼的关节链'),('shadow_box','阴影盒','限制阴影区域'),
    ), default='force')
    bone: bpy.props.StringProperty(name='骨骼', default='')

    def invoke(self, context, event):
        if not self.bone:
            armature = _model_object(context)
            if armature is not None and armature.data.bones:
                self.bone = armature.data.bones[0].name
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        from .blender import nodes
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        obj = nodes.add(context, armature, self.kind, self.bone)
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active=obj
        self.report({'INFO'}, f'已新建 {obj.name}（导出写入 '
                              f'{nodes.SECTION_FIELD[self.kind]}）')
        return {'FINISHED'}


class SC2M3_OT_add_light(bpy.types.Operator):
    """新建 SC2 灯光节点（导出时写入 LITE）"""

    bl_idname = 'sc2_m3.add_light'
    bl_label = '新建灯光'
    bl_options = {'REGISTER', 'UNDO'}

    bone: bpy.props.StringProperty(name='骨骼', default='')
    shape: EnumProperty(name='类型', items=(
        ('OMNI', '全向光 (Omni)', '点光源'),
        ('SPOT', '聚光灯 (Spot)', '聚光灯'),
        ('DIRECTIONAL', '方向光 (Directional)', '平行方向光'),
    ), default='OMNI')
    intensity: bpy.props.FloatProperty(name='强度', default=2.0, min=0.0, max=100.0)

    def invoke(self, context, event):
        if not self.bone:
            armature = _model_object(context)
            if armature is not None and armature.data.bones:
                self.bone = armature.data.bones[0].name
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        from .blender import nodes
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        count = len(nodes.nodes(armature, 'light')) + 1
        prefix = {'OMNI': 'Omni', 'SPOT': 'Spot', 'DIRECTIONAL': 'Dir'}.get(self.shape, 'LightNew')
        obj = nodes.add_light(context, armature, self.bone,
                              shape=self.shape,
                              intensity=self.intensity,
                              name=f'{prefix}{count:02d}')
        self.report({'INFO'}, f'已新建灯光 {obj.name}（{self.shape}，导出写入 LITE）')
        return {'FINISHED'}


class SC2M3_OT_add_camera(bpy.types.Operator):
    """新建 SC2 相机节点（导出时写入 CAM_）"""

    bl_idname = 'sc2_m3.add_camera'
    bl_label = '新建相机'
    bl_options = {'REGISTER', 'UNDO'}

    bone: bpy.props.StringProperty(name='骨骼', default='')
    fov: bpy.props.FloatProperty(name='视角', default=45.0, min=1.0, max=170.0)
    create_target: BoolProperty(name='创建目标相机 (Target Camera)', default=False)

    def invoke(self, context, event):
        if not self.bone:
            armature = _model_object(context)
            if armature is not None and armature.data.bones:
                self.bone = armature.data.bones[0].name
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        from .blender import nodes
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        count = len(nodes.nodes(armature, 'camera')) + 1
        if self.create_target:
            obj, target = nodes.add_target_camera(
                context, armature, self.bone, fov=self.fov,
                name=f'CameraTarget{count:02d}')
            self.report({'INFO'}, f'已新建目标相机 {obj.name} → {target.name}（导出写入 CAM_）')
        else:
            obj = nodes.add_camera(context, armature, self.bone, fov=self.fov,
                                   name=f'CameraNew{count:02d}')
            self.report({'INFO'}, f'已新建相机 {obj.name}（导出写入 CAM_）')
        return {'FINISHED'}


class SC2M3_OT_setup_turret(bpy.types.Operator):
    """搭建炮塔瞄准：炮塔骨骼看向 AimTarget 空物体"""

    bl_idname = 'sc2_m3.setup_turret'
    bl_label = '搭建炮塔瞄准'
    bl_options = {'REGISTER', 'UNDO'}

    yaw_bone: bpy.props.StringProperty(name='水平骨骼', default='')
    pitch_bone: bpy.props.StringProperty(name='俯仰骨骼', default='')
    behavior_name: bpy.props.StringProperty(name='游戏行为名',default='Turret_Behavior')
    yaw_limited: bpy.props.BoolProperty(name='限制偏航')
    pitch_limited: bpy.props.BoolProperty(name='限制俯仰')
    yaw_min: bpy.props.FloatProperty(name='偏航下限',subtype='ANGLE',default=-3.14159265)
    yaw_max: bpy.props.FloatProperty(name='偏航上限',subtype='ANGLE',default=3.14159265)
    pitch_min: bpy.props.FloatProperty(name='俯仰下限',subtype='ANGLE',default=-1.57079633)
    pitch_max: bpy.props.FloatProperty(name='俯仰上限',subtype='ANGLE',default=1.57079633)

    def invoke(self, context, event):
        from .blender import behaviour_rig
        armature = _model_object(context)
        if armature is not None and not self.yaw_bone:
            yaw, pitch = behaviour_rig.turret_bones(armature)
            self.yaw_bone = yaw
            self.pitch_bone = pitch
        return context.window_manager.invoke_props_dialog(self, width=420)

    def execute(self, context):
        from .blender import behaviour_rig
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        if not self.yaw_bone:
            self.report({'ERROR'}, '需要指定一根水平骨骼')
            return {'CANCELLED'}
        target = behaviour_rig.setup_turret(
            context, armature, self.yaw_bone, self.pitch_bone,behavior_name=self.behavior_name)
        if target is None:
            self.report({'ERROR'}, f'骨骼 {self.yaw_bone} 不存在')
            return {'CANCELLED'}
        behaviour_rig.configure(armature,self.behavior_name,
            [self.yaw_bone]+([self.pitch_bone] if self.pitch_bone else []),
            **{key:getattr(self,key) for key in ('yaw_limited','pitch_limited','yaw_min','yaw_max','pitch_min','pitch_max')})
        self.report({'INFO'},
                    f'炮塔瞄准就绪：{self.yaw_bone}'
                    f'{" + " + self.pitch_bone if self.pitch_bone else ""}'
                    f' → {target.name}')
        return {'FINISHED'}


class SC2M3_OT_setup_lookat(bpy.types.Operator):
    """搭建 LookAt：指定骨骼看向 LookTarget 空物体"""

    bl_idname = 'sc2_m3.setup_lookat'
    bl_label = '搭建 LookAt'
    bl_options = {'REGISTER', 'UNDO'}

    bone: bpy.props.StringProperty(name='骨骼', default='')
    behavior_name: bpy.props.StringProperty(name='游戏行为名（如 Head / Chest）',default='Head')

    def invoke(self, context, event):
        if not self.bone:
            armature = _model_object(context)
            if armature is not None:
                head = next((bone.name for bone in armature.data.bones
                             if 'head' in bone.name.lower()), '')
                self.bone = head or (armature.data.bones[0].name
                                     if armature.data.bones else '')
        return context.window_manager.invoke_props_dialog(self, width=420)

    def execute(self, context):
        from .blender import behaviour_rig
        armature = _model_object(context)
        if armature is None or not self.bone:
            self.report({'ERROR'}, '先选中骨架并指定骨骼')
            return {'CANCELLED'}
        target = behaviour_rig.setup_lookat(context, armature, self.bone,behavior_name=self.behavior_name)
        if target is None:
            self.report({'ERROR'}, f'骨骼 {self.bone} 不存在')
            return {'CANCELLED'}
        self.report({'INFO'}, f'LookAt 就绪：{self.bone} → {target.name}')
        return {'FINISHED'}


class SC2M3_OT_clip_flag(bpy.types.Operator):
    """切换片段的一个 SEQS.flags 位"""

    bl_idname = 'sc2_m3.clip_flag'
    bl_label = '片段标志'
    bl_options = {'REGISTER', 'UNDO'}

    bit: IntProperty(name='标志位', default=0)

    def execute(self, context):
        armature = _model_object(context)
        action = armature.animation_data.action if armature and armature.animation_data else None
        if action is None:
            self.report({'ERROR'}, '先给骨架选一个动画片段')
            return {'CANCELLED'}
        flags = int(action.get(animations.FLAGS_PROP, 0) or 0)
        new_flags = flags ^ self.bit
        action[animations.FLAGS_PROP] = new_flags
        self.report({'INFO'},
                    f"flags 0x{self.bit:x} -> "
                    f"{'开' if (new_flags & self.bit) else '关'}")
        return {'FINISHED'}


class SC2M3_OT_trackset_priority(bpy.types.Operator):
    """设置轨道集优先级（文档 §50）：数值大的覆盖小的"""

    bl_idname = 'sc2_m3.trackset_priority'
    bl_label = '轨道集优先级'
    bl_options = {'REGISTER', 'UNDO'}

    index: IntProperty(name='轨道集', default=-1)
    value: IntProperty(name='优先级', default=0, min=0, max=65535)
    use_default: BoolProperty(name='按名字默认', default=False)

    def execute(self, context):
        from .core import priority as core_priority
        from .blender import track_sets
        armature = _model_object(context)
        if armature is None or self.index < 0:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        if self.use_default:
            for entry in track_sets.track_sets(armature):
                if entry['index'] == self.index:
                    self.value = core_priority.default_priority(entry['clip'])
                    break
        track_sets.set_priority(armature, self.index, self.value)
        self.report({'INFO'}, f'轨道集 {self.index} 优先级 = {self.value}')
        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)


class SC2M3_OT_trackset_rename(bpy.types.Operator):
    """重命名轨道集（拆分身体动画的层）"""

    bl_idname = 'sc2_m3.trackset_rename'
    bl_label = '重命名轨道集'
    bl_options = {'REGISTER', 'UNDO'}

    index: IntProperty(name='轨道集', default=-1)
    name: bpy.props.StringProperty(name='名字', default='')

    def execute(self, context):
        from .blender import track_sets
        armature = _model_object(context)
        if armature is None or self.index < 0:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        if not self.name:
            self.report({'ERROR'}, '名字不能为空')
            return {'CANCELLED'}
        track_sets.rename(armature, self.index, self.name)
        self.report({'INFO'}, f'轨道集 {self.index} -> {self.name}')
        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)


class SC2M3_OT_trackset_concurrent(bpy.types.Operator):
    """切换轨道集是否与其它动画层同时播放"""

    bl_idname = 'sc2_m3.trackset_concurrent'
    bl_label = '并行播放'
    bl_options = {'REGISTER', 'UNDO'}

    index: IntProperty(name='轨道集', default=-1)

    def execute(self, context):
        from .blender import track_sets
        armature = _model_object(context)
        if armature is None or self.index < 0:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        for entry in track_sets.track_sets(armature):
            if entry['index'] != self.index:
                continue
            value = not track_sets.edited_concurrent(armature, entry)
            track_sets.set_concurrent(armature, self.index, value)
            self.report({'INFO'},
                        f"{entry['name']} 并行 = {'是' if value else '否'}")
            return {'FINISHED'}
        self.report({'ERROR'}, '找不到该轨道集')
        return {'CANCELLED'}


class SC2M3_OT_events_from_file(bpy.types.Operator, ImportHelper):
    """从文本文件批量创建事件（原版 Create SoundEvents from text file）"""

    bl_idname = 'sc2_m3.events_from_file'
    bl_label = '从文本创建事件'
    filename_ext = '.txt'
    filter_glob: bpy.props.StringProperty(default='*.txt;*.csv',
                                          options={'HIDDEN'})

    def execute(self, context):
        from .blender import event_edit
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        action = armature.animation_data.action if armature.animation_data else None
        clip = action.get(animations.CLIP_PROP, '') if action else ''
        if not clip:
            self.report({'ERROR'}, '先给骨架选一个动画片段')
            return {'CANCELLED'}
        try:
            with open(self.filepath, 'r', encoding='utf-8-sig') as handle:
                lines = [line.strip() for line in handle]
        except OSError as error:
            self.report({'ERROR'}, f'读不了文件：{error}')
            return {'CANCELLED'}

        bone = context.active_bone.name if context.active_bone else ''
        created = 0
        time = 0
        for line in lines:
            if not line or line.startswith('#'):
                continue
            parts = [part.strip() for part in line.replace(',', ' ').split()]
            name = parts[0]
            if len(parts) > 1:
                try:
                    time = int(float(parts[1]))
                except ValueError:
                    pass
            event_edit.add(context, armature, clip, name, bone, '', time)
            created += 1
            time += 100
        self.report({'INFO'}, f'已创建 {created} 个事件（片段 {clip}）')
        return {'FINISHED'}


class SC2M3_OT_event_rename(bpy.types.Operator):
    """重命名事件（原版 Rename selected Events）"""

    bl_idname = 'sc2_m3.event_rename'
    bl_label = '重命名事件'
    bl_options = {'REGISTER', 'UNDO'}

    old: bpy.props.StringProperty(name='原名', default='')
    new: bpy.props.StringProperty(name='新名', default='')

    def execute(self, context):
        from .blender import event_edit
        armature = _model_object(context)
        if armature is None or not self.old or not self.new:
            self.report({'ERROR'}, '需要原名称和新名称')
            return {'CANCELLED'}
        event_edit.queue_rename(armature, self.old, self.new)
        self.report({'INFO'}, f'导出时把 {self.old} 改名为 {self.new}')
        return {'FINISHED'}

    def invoke(self, context, event):
        if not self.old:
            selected = context.active_object
            if selected is not None and selected.get('sc2_m3_event_name'):
                self.old = selected['sc2_m3_event_name']
        return context.window_manager.invoke_props_dialog(self)


class SC2M3_OT_event_delete(bpy.types.Operator):
    """删除事件（原版 Remove selected Events）"""

    bl_idname = 'sc2_m3.event_delete'
    bl_label = '删除事件'
    bl_options = {'REGISTER', 'UNDO'}

    name: bpy.props.StringProperty(name='事件名', default='')

    def execute(self, context):
        from .blender import event_edit
        armature = _model_object(context)
        if armature is None or not self.name:
            self.report({'ERROR'}, '需要事件名')
            return {'CANCELLED'}
        event_edit.queue_delete(armature, self.name)
        self.report({'INFO'}, f'导出时删除事件 {self.name}')
        return {'FINISHED'}

    def invoke(self, context, event):
        if not self.name:
            selected = context.active_object
            if selected is not None and selected.get('sc2_m3_event_name'):
                self.name = selected['sc2_m3_event_name']
        return context.window_manager.invoke_props_dialog(self)


class SC2M3_OT_event_combine(bpy.types.Operator):
    """合并重复事件（原版 Combine Duplicate Events）"""

    bl_idname = 'sc2_m3.event_combine'
    bl_label = '合并重复事件'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .blender import event_edit
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        current = bool(armature.get(event_edit.COMBINE_PROP, False))
        event_edit.set_combine(armature, not current)
        self.report({'INFO'},
                    f'合并重复事件：{"开" if not current else "关"}')
        return {'FINISHED'}


def _event_type_items():
    from .blender import event_edit
    return [('CUSTOM', '自定义名称', '')] + [(k, lbl, '') for k, lbl in event_edit.EVENT_TYPES]


def _update_add_event_type(self, context):
    if self.event_type != 'CUSTOM':
        self.name = self.event_type


class SC2M3_OT_add_event(bpy.types.Operator):
    """新建事件：写到当前片段的 sdev 轨道上（支持全部 13 种 Art Tools §33 事件类型）"""

    bl_idname = 'sc2_m3.add_event'
    bl_label = '新建事件'
    bl_options = {'REGISTER', 'UNDO'}

    event_type: EnumProperty(name='事件类型', items=lambda self, ctx: _event_type_items(),
                             default=0, update=_update_add_event_type)
    name: bpy.props.StringProperty(name='事件名', default='Evt_New')
    payload: bpy.props.StringProperty(name='payload', default='')
    time_ms: bpy.props.IntProperty(name='时间(ms)', default=0, min=0)

    def execute(self, context):
        from .blender import event_edit
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        action = armature.animation_data.action if armature.animation_data else None
        clip = action.get(animations.CLIP_PROP, '') if action else ''
        if not clip:
            self.report({'ERROR'}, '先给骨架选一个动画片段')
            return {'CANCELLED'}
        bone = context.active_bone.name if context.active_bone else ''
        chosen = self.name if self.event_type == 'CUSTOM' else (self.name or self.event_type)
        obj = event_edit.add(context, armature, clip, chosen, bone,
                             self.payload, self.time_ms)
        self.report({'INFO'}, f'已新建事件 {obj.name}（片段 {clip}）')
        return {'FINISHED'}

    def invoke(self, context, event):
        fps = context.scene.render.fps / max(0.001, context.scene.render.fps_base)
        self.time_ms = max(0, int(round(context.scene.frame_current * 1000.0 / fps)))
        return context.window_manager.invoke_props_dialog(self, width=420)


class SC2M3_OT_event_keys(bpy.types.Operator):
    """Art Tools §33 事件关键帧控制（< / + Key / - Key / > / Change Type）"""

    bl_idname = 'sc2_m3.event_keys'
    bl_label = '事件关键帧控制'
    bl_options = {'REGISTER', 'UNDO'}

    action: EnumProperty(name='操作', items=(
        ('PREV', '上一关键帧 (<)', ''),
        ('ADD', '当前帧添加关键帧 (Key)', ''),
        ('REMOVE', '删除当前帧关键帧', ''),
        ('NEXT', '下一关键帧 (>)', ''),
        ('CHANGE_TYPE', '更改事件类型', ''),
    ), default='ADD')
    event_type: EnumProperty(name='事件类型', items=lambda self, ctx: _event_type_items(), default=0)
    custom_name: StringProperty(name='自定义名称', default='')

    def invoke(self, context, event):
        if self.action == 'CHANGE_TYPE':
            obj = context.object
            if obj:
                self.custom_name = str(obj.get('sc2_m3_event_name', ''))
            return context.window_manager.invoke_props_dialog(self, width=400)
        return self.execute(context)

    def execute(self, context):
        from .blender import event_edit
        obj = context.object
        fps = context.scene.render.fps / max(0.001, context.scene.render.fps_base)
        cur_ms = max(0, int(round(context.scene.frame_current * 1000.0 / fps)))
        try:
            if self.action == 'ADD':
                times = event_edit.add_key(obj, cur_ms)
                self.report({'INFO'}, f'已添加事件关键帧 {cur_ms} ms（共 {len(times)} 帧）')
            elif self.action == 'REMOVE':
                times = event_edit.remove_key(obj, cur_ms)
                self.report({'INFO'}, f'已删除事件关键帧（剩余 {len(times)} 帧）')
            elif self.action in ('PREV', 'NEXT'):
                target_ms = event_edit.step_key(obj, cur_ms, -1 if self.action == 'PREV' else 1)
                if target_ms is None:
                    self.report({'WARNING'}, '事件无关键帧')
                    return {'CANCELLED'}
                context.scene.frame_set(int(round(target_ms * fps / 1000.0)))
                self.report({'INFO'}, f'已跳转到事件帧 {target_ms} ms')
            elif self.action == 'CHANGE_TYPE':
                name = event_edit.change_type(obj, self.event_type, self.custom_name)
                self.report({'INFO'}, f'事件类型已更改为 {name}')
        except ValueError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_convert_to_m3(bpy.types.Operator, ExportHelper):
    """把当前场景里的普通模型转换成 M3（不需要先导入 .m3）"""

    bl_idname = 'sc2_m3.convert_to_m3'
    bl_label = '转换为 M3'
    bl_options = {'REGISTER', 'UNDO'}
    filename_ext = '.m3'
    filter_glob: bpy.props.StringProperty(default='*.m3', options={'HIDDEN'})

    export_animation: BoolProperty(
        name='导出动画', default=True,
        description='把骨架上的动作导出成 M3 片段；外部工程的动作可能跟骨架'
                    '对不上，关掉可以只转静态模型')
    move_to_zero: BoolProperty(
        name='轴心移至原点（Move Objects To Zero）', default=False,
        description='为无骨架网格创建骨架时，将轴心锚定在网格位置以使导出几何居中')

    def invoke(self, context, event):
        from .blender import export_settings
        scene = getattr(context, 'scene', None)
        if scene is not None:
            self.move_to_zero = export_settings.move_to_zero(scene)
        return ExportHelper.invoke(self, context, event)

    def draw(self, context):
        self.layout.prop(self, 'export_animation')
        self.layout.prop(self, 'move_to_zero')
        self.layout.label(text='关掉导出动画后只写几何/材质/附加点，不含动画')

    def execute(self, context):
        from .blender import exporter, scene_model, conversion
        armature = _selected_armature(context)
        targets = (scene_model.region_meshes(armature) or
                   scene_model.candidate_meshes(armature, context.selected_objects)
                   if armature is not None else scene_model.visible_meshes(context))
        rollback = None
        try:
            path = conversion.validate(context, armature, targets, self.filepath,
                                       self.export_animation)
            for mesh in targets:
                if not mesh.data.uv_layers:
                    self.report({'WARNING'}, f'{mesh.name}: 没有 UV 层，UV0 将写为零')
            rollback = conversion.SceneRollback(context)
            if armature is None:
                armature = scene_model.ensure_armature(
                    context, targets, name=context.active_object.name
                    if context.active_object else 'Model',
                    move_to_zero=self.move_to_zero)
            meshes, bones, materials = scene_model.prepare_archive(
                armature, path, selected=targets,
                export_animation=self.export_animation)
            exporter.export_m3(context, armature, path)
        except Exception as error:  # noqa: BLE001 - report the exporter message
            if rollback is not None:
                rollback.restore()
            self.report({'ERROR'}, f'转换失败：{error}')
            return {'CANCELLED'}
        self.report({'INFO'},
                    f'已转换为 M3：{meshes} 网格、{bones} 骨骼、'
                    f'{materials} 材质 → {self.filepath}')
        return {'FINISHED'}


class SC2M3_OT_texture_rebind(bpy.types.Operator):
    """为缺失的贴图重新指定一个文件"""

    bl_idname = 'sc2_m3.texture_rebind'
    bl_label = '重新绑定贴图'
    bl_options = {'REGISTER', 'UNDO'}

    index: IntProperty(name='序号', default=0)
    filepath: StringProperty(name='文件', subtype='FILE_PATH')
    filter_glob: StringProperty(default='*.dds;*.png;*.tga;*.jpg;*.jpeg',
                                options={'HIDDEN'})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        from .blender import texture_fix
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中骨架')
            return {'CANCELLED'}
        if not self.filepath:
            self.report({'ERROR'}, '没有选择文件')
            return {'CANCELLED'}
        record = texture_fix.rebind(armature, self.index, self.filepath)
        if record is None:
            self.report({'ERROR'}, '绑定失败（节点可能已经删掉）')
            return {'CANCELLED'}
        self.report({'INFO'},
                    f"{record['material']} / {record['slot']} → "
                    f'{self.filepath.rsplit(os.sep, 1)[-1]}')
        return {'FINISHED'}


class SC2M3_OT_texture_rebind_folder(bpy.types.Operator):
    """在一个目录里按文件名补齐所有缺失贴图"""

    bl_idname = 'sc2_m3.texture_rebind_folder'
    bl_label = '按目录补齐贴图'
    bl_options = {'REGISTER', 'UNDO'}

    directory: StringProperty(name='目录', subtype='DIR_PATH')

    def invoke(self, context, event):
        from .blender import archive
        armature = _model_object(context)
        if armature is not None and not self.directory:
            info = archive.info(armature)
            if info is not None:
                folder = os.path.dirname(info['path'])
                if os.path.isdir(os.path.join(folder, 'Assets')):
                    self.directory = folder
        return context.window_manager.invoke_props_dialog(self, width=460)

    def execute(self, context):
        from .blender import texture_fix
        armature = _model_object(context)
        if armature is None or not self.directory:
            self.report({'ERROR'}, '需要骨架和目录')
            return {'CANCELLED'}
        bound = texture_fix.rebind_folder(armature, self.directory)
        if not bound:
            self.report({'WARNING'}, '这个目录里没有匹配的文件名')
            return {'CANCELLED'}
        self.report({'INFO'}, f'补齐了 {len(bound)} 张贴图')
        return {'FINISHED'}


class SC2M3_OT_texture_path_add(bpy.types.Operator):
    """添加一个贴图搜索目录"""

    bl_idname = 'sc2_m3.texture_path_add'
    bl_label = '添加搜索目录'
    bl_options = {'REGISTER', 'UNDO'}

    directory: StringProperty(name='目录', subtype='DIR_PATH')

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        from .blender import texture_paths
        if not self.directory:
            self.report({'ERROR'}, '没有选择目录')
            return {'CANCELLED'}
        entry = texture_paths.add_path(self.directory)
        if entry is None:
            self.report({'ERROR'}, '添加失败')
            return {'CANCELLED'}
        self.report({'INFO'}, f'已添加搜索目录 {self.directory}')
        return {'FINISHED'}


class SC2M3_OT_texture_path_remove(bpy.types.Operator):
    """从搜索路径里删掉一条"""

    bl_idname = 'sc2_m3.texture_path_remove'
    bl_label = '删除搜索目录'
    bl_options = {'REGISTER', 'UNDO'}

    index: IntProperty(default=0)

    def execute(self, context):
        from .blender import texture_paths
        if not texture_paths.remove_path(self.index):
            return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_texture_path_move(bpy.types.Operator):
    """调整搜索顺序（越靠上越先搜）"""

    bl_idname = 'sc2_m3.texture_path_move'
    bl_label = '移动搜索目录'
    bl_options = {'REGISTER', 'UNDO'}

    index: IntProperty(default=0)
    direction: IntProperty(default=1)

    def execute(self, context):
        from .blender import texture_paths
        if not texture_paths.move_path(self.index, self.direction):
            return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_texture_search(bpy.types.Operator):
    """按搜索路径查找所有缺失贴图，并绑定到材质"""

    bl_idname = 'sc2_m3.texture_search'
    bl_label = '搜索并应用贴图'
    bl_options = {'REGISTER', 'UNDO'}

    copy_to: StringProperty(name='复制到', subtype='DIR_PATH')

    def invoke(self, context, event):
        from .blender import texture_paths
        prefs = texture_paths.preferences()
        if prefs is not None and not self.copy_to:
            self.copy_to = prefs.copy_textures_to
        return context.window_manager.invoke_props_dialog(self, width=520)

    def draw(self, context):
        layout = self.layout
        layout.label(text='查找顺序：模型目录 → 模型目录/Textures → '
                          '模型目录/Assets/Textures → 搜索路径列表')
        layout.prop(self, 'copy_to')

    def execute(self, context):
        from .blender import texture_paths
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中骨架')
            return {'CANCELLED'}
        found, missing = texture_paths.apply(armature, copy_to=self.copy_to)
        if not found:
            self.report({'WARNING'},
                        f'没有找到缺失的贴图（仍缺 {len(missing)} 张）')
            return {'CANCELLED'}
        self.report({'INFO'},
                    f'找到并绑定 {len(found)} 张，仍缺 {len(missing)} 张')
        return {'FINISHED'}


class SC2M3_OT_show_import_log(bpy.types.Operator):
    """打开上次导入的详细报告"""

    bl_idname = 'sc2_m3.show_import_log'
    bl_label = '导入日志'

    def execute(self, context):
        from .blender import import_log
        armature = _model_object(context)
        name = import_log.name_of(armature) if armature else ''
        if not name:
            self.report({'INFO'}, '还没有导入日志')
            return {'CANCELLED'}
        text = bpy.data.texts.get(name)
        if text is None:
            self.report({'ERROR'}, '日志文本已被删除')
            return {'CANCELLED'}
        for area in context.screen.areas if context.screen else []:
            if area.type == 'TEXT_EDITOR':
                area.spaces.active.text = text
                self.report({'INFO'}, f'已在文本编辑器打开 {name}')
                return {'FINISHED'}
        self.report({'INFO'}, f'日志在文本编辑器里的 {name}（共 {len(text.lines)} 行）')
        return {'FINISHED'}


class SC2M3_OT_extract_textures(bpy.types.Operator):
    """从游戏 CASC 里提取缺失的贴图，并绑定到材质上"""

    bl_idname = 'sc2_m3.extract_textures'
    bl_label = '从游戏提取贴图'
    bl_options = {'REGISTER', 'UNDO'}

    directory: StringProperty(name='保存到', subtype='DIR_PATH')

    def invoke(self, context, event):
        from .blender import archive
        armature = _model_object(context)
        if armature is not None and not self.directory:
            info = archive.info(armature)
            if info is not None:
                self.directory = os.path.join(os.path.dirname(info['path']),
                                              'Assets', 'Textures')
        return context.window_manager.invoke_props_dialog(self, width=520)

    def execute(self, context):
        from .blender import progress, texture_fix
        from .core import casc

        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中骨架')
            return {'CANCELLED'}
        pending = texture_fix.missing(armature)
        if not pending:
            self.report({'INFO'}, '没有缺失的贴图')
            return {'FINISHED'}

        settings = addon_preferences(context)
        try:
            dll = casc.locate_dll(settings.casc_dll if settings else '')
            game = casc.locate_game(settings.game_dir if settings else '')
        except casc.CascError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

        target_dir = self.directory or os.path.join(
            os.path.dirname(archive.info(armature)['path']), 'Assets', 'Textures')
        os.makedirs(target_dir, exist_ok=True)

        extracted = 0
        progress.begin('提取贴图')
        try:
            with casc.CascStorage(game, dll) as storage:
                for index, record in enumerate(pending):
                    progress.step(index / max(1, len(pending)),
                                  f"提取 {record['name']}")
                    target = os.path.join(target_dir, record['name'])
                    if os.path.exists(target) or storage.extract_to(
                            record['name'], target):
                        extracted += 1
        except casc.CascError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        finally:
            progress.end('')

        bound = texture_fix.rebind_folder(armature, target_dir)
        self.report({'INFO'},
                    f'提取 {extracted} 张，绑定 {len(bound)} 张到材质')
        return {'FINISHED'}


class SC2M3_OT_texture_report(bpy.types.Operator):
    """列出仍然缺失的贴图（材质 / 槽位 / 路径）"""

    bl_idname = 'sc2_m3.texture_report'
    bl_label = '缺失贴图明细'

    def execute(self, context):
        from .blender import texture_fix
        armature = _model_object(context)
        if armature is None:
            return {'CANCELLED'}
        lines = texture_fix.missing_report(armature)
        if not lines:
            self.report({'INFO'}, '没有缺失的贴图')
            return {'FINISHED'}
        for line in lines[:12]:
            print('缺失贴图:', line)
        self.report({'WARNING'}, f'仍有 {len(lines)} 张缺失，明细已打印到控制台')
        return {'FINISHED'}


class SC2M3_OT_toggle_reduction(bpy.types.Operator):
    """开关导出时的骨骼精简"""

    bl_idname = 'sc2_m3.toggle_reduction'
    bl_label = '精简骨骼'
    bl_options = {'REGISTER'}

    def execute(self, context):
        from .blender import export_settings
        scene = context.scene
        current = bool(scene.get(export_settings.REDUCE_PROP, False))
        scene[export_settings.REDUCE_PROP] = not current
        self.report({'INFO'}, f"骨骼精简：{'开' if not current else '关'}")
        return {'FINISHED'}


class SC2M3_OT_export_options(bpy.types.Operator):
    """导出选项：输出模式、细分网格、动画压缩、DDS 缓存与提交目录（文档 §16）"""

    bl_idname = 'sc2_m3.export_options'
    bl_label = '导出选项'
    bl_options = {'REGISTER'}

    output_mode: EnumProperty(name='输出模式 Output', items=(
        ('COMPLETE', 'Complete (.m3)', '同时导出模型与动画'),
        ('MODEL', 'Model Only (.m3)', '仅导出模型，剥离动画'),
        ('ANIM', 'Anim (.m3a)', '仅导出动画到单个 .m3a'),
        ('MULTIANIM', 'MultiAnim (多 .m3a)', '为每个启用片段分别导出 .m3a'),
    ), default='COMPLETE')
    quality: EnumProperty(name='动画质量', items=(
        ('0.0', 'Uncompressed', '保留所有关键帧'),
        ('0.001', 'Ultra', '误差 0.001'),
        ('0.005', 'High', '误差 0.005'),
        ('0.02', 'Med', '误差 0.02'),
        ('0.05', 'Low', '误差 0.05'),
    ), default='0.0')
    subdivide_meshes: BoolProperty(name='细分网格 Subdivide Meshes', default=False,
                                   description='按区块尺寸切分网格区域，适用于超过 8m 的 Terrain 对象')
    chunk_size: bpy.props.FloatProperty(name='区块尺寸 Chunk Size (m)', default=8.0, min=0.5, max=256.0,
                                        description='8.0 m = 800 Max 单位 = SC2 地形区块尺寸')
    subdivide_height: BoolProperty(name='沿 Z 轴细分 Subdivide Height', default=False)
    separate_meshes: BoolProperty(name='保持分离网格 Separate Meshes', default=True,
                                  description='关闭时合并同材质区域以减少批次')
    move_to_zero: BoolProperty(name='导出时轴心归零 Move Objects To Zero', default=False)
    default_stand: BoolProperty(name='无动画时默认导出 Stand 片段', default=False,
                                description='转换普通场景模型且未定义动画时，按当前时间轴生成 Stand')
    commit_folder: bpy.props.StringProperty(name='提交目录', subtype='DIR_PATH',
                                            default='')
    make_dds: BoolProperty(name='制作 DDS（非 DDS 源图）',default=False)
    cache_dds: BoolProperty(name='缓存 DDS（Cache DDS Files）',default=False,
                            description='源图和压缩参数未变化时跳过重复压缩')
    use_mopaq_textures: BoolProperty(name='使用 Mopaq 贴图路径（Assets/Textures）',default=True,
                                     description='关闭时在导出 M3 中保留本地文件路径')
    dds_format: EnumProperty(name='颜色压缩',items=(('AUTO','自动 BC1 / BC3','按透明通道选择'),
        ('BC1','BC1','RGB / 单比特透明'),('BC3','BC3','完整 Alpha'),('RGBA8','RGBA8','不压缩')),default='AUTO')
    dds_mips: BoolProperty(name='生成 mipmap',default=True)
    package_textures: BoolProperty(name='打包贴图依赖',description='将 DDS 依赖放入导出目录的 Assets/Textures；检查缺失与重名',default=False)

    def invoke(self, context, event):
        from .blender import export_settings, dds_write
        scene = context.scene
        self.output_mode = export_settings.output_mode(scene)
        current = scene.get(export_settings.TOLERANCE_PROP)
        if current is not None:
            self.quality = str(current)
        sub_on, csize, sub_z = export_settings.subdivide_settings(scene)
        self.subdivide_meshes = sub_on
        self.chunk_size = csize
        self.subdivide_height = sub_z
        self.separate_meshes = export_settings.separate_meshes(scene)
        self.move_to_zero = export_settings.move_to_zero(scene)
        self.default_stand = export_settings.default_stand(scene)
        self.commit_folder = export_settings.commit_path(scene)
        self.make_dds=dds_write.enabled(scene)
        self.cache_dds=bool(scene.get(dds_write.CACHE_DDS_PROP,False))
        self.use_mopaq_textures=bool(scene.get(dds_write.USE_MOPAQ_PROP,True))
        self.dds_format=scene.get(dds_write.FORMAT_PROP,'AUTO')
        self.dds_mips=scene.get(dds_write.MIPS_PROP,True)
        self.package_textures=scene.get(dds_write.PACKAGE_PROP,False)
        return context.window_manager.invoke_props_dialog(self, width=480)

    def draw(self, context):
        from . import bl_info
        ver = '.'.join(str(x) for x in bl_info.get('version', (0, 4, 0)))
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.label(text=f'SC2 M3 Exporter v{ver}（MODL v23–v26）', icon='INFO')
        obox = layout.box(); obox.label(text='输出与动画', icon='EXPORT')
        obox.prop(self, 'output_mode')
        obox.prop(self, 'quality')
        box = layout.box(); box.label(text='网格与场景', icon='MESH_DATA')
        box.prop(self, 'subdivide_meshes')
        if self.subdivide_meshes:
            box.prop(self, 'chunk_size')
            box.prop(self, 'subdivide_height')
        box.prop(self, 'separate_meshes')
        box.prop(self, 'move_to_zero')
        box.prop(self, 'default_stand')
        box2 = layout.box(); box2.label(text='DDS 与提交', icon='TEXTURE')
        box2.prop(self, 'commit_folder')
        box2.prop(self, 'make_dds')
        dcol = box2.column(align=True); dcol.enabled = self.make_dds
        dcol.prop(self, 'cache_dds')
        dcol.prop(self, 'dds_format')
        dcol.prop(self, 'dds_mips')
        box2.prop(self, 'use_mopaq_textures')
        box2.prop(self, 'package_textures')

    def execute(self, context):
        from .blender import export_settings, dds_write
        scene = context.scene
        scene[export_settings.OUTPUT_MODE_PROP] = self.output_mode
        scene[export_settings.TOLERANCE_PROP] = float(self.quality)
        scene[export_settings.SUBDIVIDE_PROP] = bool(self.subdivide_meshes)
        scene[export_settings.CHUNK_SIZE_PROP] = float(self.chunk_size)
        scene[export_settings.SUBDIVIDE_HEIGHT_PROP] = bool(self.subdivide_height)
        scene[export_settings.SEPARATE_MESHES_PROP] = bool(self.separate_meshes)
        scene[export_settings.MOVE_TO_ZERO_PROP] = bool(self.move_to_zero)
        scene[export_settings.DEFAULT_STAND_PROP] = bool(self.default_stand)
        scene[export_settings.COMMIT_PROP] = self.commit_folder
        for prop,value in ((dds_write.MAKE_DDS_PROP,self.make_dds),
                           (dds_write.CACHE_DDS_PROP,self.cache_dds),
                           (dds_write.USE_MOPAQ_PROP,self.use_mopaq_textures),
                           (dds_write.FORMAT_PROP,self.dds_format),
                           (dds_write.MIPS_PROP,self.dds_mips),
                           (dds_write.PACKAGE_PROP,self.package_textures)):
            scene[prop]=value
        self.report({'INFO'},
                    f'模式 {self.output_mode}，动画质量 {self.quality}，提交目录 '
                    f'{self.commit_folder or "（未设置）"}')
        return {'FINISHED'}


class SC2M3_OT_export_model_only(bpy.types.Operator, ExportHelper):
    """仅导出模型数据（不含动画），对应 Art Tools Output = Model"""

    bl_idname = 'sc2_m3.export_model_only'
    bl_label = '仅导出模型 (.m3)'
    bl_options = {'REGISTER'}
    filename_ext = '.m3'
    filter_glob: StringProperty(default='*.m3', options={'HIDDEN'})

    def execute(self, context):
        from .blender import exporter
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '请先选中一个 M3 骨架（或其网格）')
            return {'CANCELLED'}
        try:
            exporter.export_model_only(context, armature, self.filepath)
        except Exception as error:
            self.report({'ERROR'}, f'仅模型导出失败：{error}')
            return {'CANCELLED'}
        self.report({'INFO'}, f'已导出无动画模型：{self.filepath}')
        return {'FINISHED'}


class SC2M3_OT_export_multianim(bpy.types.Operator):
    """将每个启用片段分别导出为 <基础名>_<片段名>.m3a（Art Tools MultiAnim）"""

    bl_idname = 'sc2_m3.export_multianim'
    bl_label = '多文件导出动画 (MultiAnim)'
    bl_options = {'REGISTER'}
    directory: StringProperty(name='输出目录', subtype='DIR_PATH', default='')
    base: StringProperty(name='基础名称', default='')

    def invoke(self, context, event):
        arm = _model_object(context)
        if arm and not self.base:
            self.base = arm.name
        return context.window_manager.invoke_props_dialog(self, width=440)

    def execute(self, context):
        from .blender import m3a_export
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '请先选中一个 M3 骨架')
            return {'CANCELLED'}
        if not self.directory.strip():
            self.report({'ERROR'}, '请选择输出目录')
            return {'CANCELLED'}
        try:
            paths = m3a_export.export_multi_m3a(context, armature, self.directory, self.base or armature.name)
        except Exception as error:
            self.report({'ERROR'}, f'MultiAnim 导出失败：{error}')
            return {'CANCELLED'}
        self.report({'INFO'}, f'已分别导出 {len(paths)} 个 .m3a 动画文件')
        return {'FINISHED'}


class SC2M3_OT_commit(bpy.types.Operator):
    """独立提交到提交目录：强制开启制作 DDS + Mopaq 路径 + 关闭 DDS 缓存（文档 §16.3-4）"""

    bl_idname = 'sc2_m3.commit'
    bl_label = '提交模型 (Commit)'
    bl_options = {'REGISTER'}
    scope: EnumProperty(name='提交范围', items=(
        ('CURRENT', '当前模型 (Commit)', ''),
        ('SELECTED', '选中模型 (Commit Selected)', ''),
    ), default='CURRENT')
    validate_naming: BoolProperty(name='按 Objects 规则校验悬崖/变体命名', default=False)

    def execute(self, context):
        from .blender import export_settings
        try:
            paths = export_settings.commit_models(context, scope=self.scope,
                                                  validate_naming=self.validate_naming)
        except Exception as error:
            self.report({'ERROR'}, f'提交失败：{error}')
            return {'CANCELLED'}
        self.report({'INFO'}, f'已提交 {len(paths)} 个文件至提交目录')
        return {'FINISHED'}


class SC2M3_OT_check_object_names(bpy.types.Operator):
    """按 Art Tools §16.5 & §53 规则检查场景中多个模型/悬崖块命名"""

    bl_idname = 'sc2_m3.check_object_names'
    bl_label = '检查 Objects / 悬崖命名'
    base: StringProperty(name='场景基础名称（留空自动识别）', default='')

    def invoke(self, context, event):
        if not self.base and bpy.data.filepath:
            self.base = os.path.splitext(bpy.path.basename(bpy.data.filepath))[0]
        return context.window_manager.invoke_props_dialog(self, width=420)

    def execute(self, context):
        from .core import object_naming
        from .blender import variants
        arms = variants.m3_armatures(context)
        names = [a.name for a in arms] or [o.name for o in context.selected_objects]
        if not names:
            self.report({'WARNING'}, '场景中没有可检查的模型或选中对象')
            return {'CANCELLED'}
        results = object_naming.audit(names, self.base)
        valid_count = 0
        for name, info in results:
            if info['valid']:
                valid_count += 1
                if info['warning']:
                    self.report({'WARNING'}, f"{name}: {info['warning']}")
            else:
                self.report({'WARNING'}, f"{name}: {info['detail']}")
        self.report({'INFO'}, f'命名检查完成：{valid_count}/{len(results)} 符合 Objects/悬崖提交规范')
        return {'FINISHED'}


class SC2M3_OT_live_update(bpy.types.Operator):
    """实时更新：改动后自动重新导出（文档 §16 LiveUpdate）"""

    bl_idname = 'sc2_m3.live_update'
    bl_label = '实时更新'
    bl_options = {'REGISTER'}

    def execute(self, context):
        from .blender import live_update
        if live_update.is_running():
            live_update.stop()
            self.report({'INFO'}, '已停止实时更新')
            return {'FINISHED'}
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        path = live_update.start(armature)
        self.report({'INFO'}, f'实时更新已开启 → {path}')
        return {'FINISHED'}


class SC2M3_OT_export_split(bpy.types.Operator, ExportHelper):
    """只导出灯光或只导出粒子（文档 §16 的 Split Lights / Split Particles）"""

    bl_idname = 'sc2_m3.export_split'
    bl_label = '拆分导出'
    filename_ext = '.m3'

    kind: bpy.props.EnumProperty(name='类型', items=(
        ('lights', '灯光', '只含灯光与相机'),
        ('particles', '粒子', '只含粒子/丝带/力场'),
    ), default='lights')

    def invoke(self, context, event):
        armature = _model_object(context)
        if armature is not None:
            self.filepath = armature.name + ('_lights' if self.kind == 'lights'
                                             else '_particles') + '.m3'
        return ExportHelper.invoke(self, context, event)

    def execute(self, context):
        from .blender import split_export
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        try:
            data, stripped = split_export.export_split(
                context, armature, self.kind, self.filepath)
        except (ValueError, OSError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'},
                    f'已导出 {self.filepath}（{len(data)} 字节，'
                    f'清除 {len(stripped)} 段）')
        return {'FINISHED'}


class SC2M3_OT_export_variants(bpy.types.Operator):
    """把场景里的多个模型导出成 <基础名>_00.m3、_01.m3…（文档 §12）"""

    bl_idname = 'sc2_m3.export_variants'
    bl_label = '导出多模型变体'
    bl_options = {'REGISTER'}

    directory: bpy.props.StringProperty(
        name='输出目录', subtype='DIR_PATH', default='')
    base: bpy.props.StringProperty(name='基础名称', default='')
    validate_naming: BoolProperty(
        name='按 Objects / 悬崖命名校验并沿用原名', default=False,
        description='勾选后仅导出符合 <base>_00 / <base>_ACAC_00 / <base>_xtra* 规范的模型')

    def invoke(self, context, event):
        if not self.base:
            name = bpy.path.basename(bpy.data.filepath) or 'Model'
            self.base = os.path.splitext(name)[0]
        return context.window_manager.invoke_props_dialog(self, width=440)

    def execute(self, context):
        from .blender import variants
        if not self.directory:
            self.report({'ERROR'}, '请选择输出目录')
            return {'CANCELLED'}
        try:
            written = variants.export_variants(context, self.directory, self.base,
                                               validate_naming=self.validate_naming)
        except (ValueError, OSError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        names = '、'.join(os.path.basename(path) for path, _size in written[:4])
        self.report({'INFO'}, f'已导出 {len(written)} 个模型：{names}')
        return {'FINISHED'}


class SC2M3_OT_export_m3a(bpy.types.Operator, ExportHelper):
    """导出只含动画的 .m3a（加载到原模型上即可播放）"""

    bl_idname = 'sc2_m3.export_m3a'
    bl_label = '导出动画 .m3a'
    filename_ext = '.m3a'
    filter_glob: bpy.props.StringProperty(default='*.m3a', options={'HIDDEN'})

    def execute(self, context):
        from .blender import m3a_export
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        try:
            data, stripped = m3a_export.export_m3a(context, armature,
                                                   self.filepath)
        except (ValueError, OSError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'},
                    f'已导出 {self.filepath}（{len(data)} 字节，'
                    f'清除 {len(stripped)} 段几何/特效数据）')
        return {'FINISHED'}


def _target_material(context,name=''):
    if name:return bpy.data.materials.get(name)
    return (getattr(context,'sc2_m3_material',None) or getattr(context,'material',None) or
            getattr(context.active_object,'active_material',None))


class SC2M3_OT_material_blend(bpy.types.Operator):
    """设置材质的混合模式（写回 MAT_.blend_mode）"""

    bl_idname = 'sc2_m3.material_blend'
    bl_label = '混合模式'
    bl_options = {'REGISTER', 'UNDO'}
    material: StringProperty(name='目标材质')

    mode: EnumProperty(name='混合模式', items=(
        ('0', 'Opaque', '不透明'),
        ('1', 'Alpha Blend', '普通透明'),
        ('2', 'Additive', '加法混合'),
        ('3', 'Add Alpha', '加法 + alpha'),
        ('4', 'Modulate', '相乘'),
        ('5', 'Modulate 2x', '相乘 x2'),
        ('6', 'Premultiplied', '预乘 alpha'),
        ('7', 'Blend Add', '混合 + 加法'),
    ), default='0')

    def execute(self, context):
        from .blender import materials as materials_module
        material = _target_material(context,self.material)
        if material is None:
            self.report({'ERROR'}, '先选中一个带材质的对象')
            return {'CANCELLED'}
        material[materials_module.BLEND_MODE_PROP] = int(self.mode)
        self.report({'INFO'}, f'{material.name} 混合模式 -> {self.mode}')
        return {'FINISHED'}


class SC2M3_OT_material_flag(bpy.types.Operator):
    """翻转材质的一个 MAT_.flags 位（双面/无光照/不投影）"""

    bl_idname = 'sc2_m3.material_flag'
    bl_label = '材质标志'
    bl_options = {'REGISTER', 'UNDO'}

    flag: IntProperty(name='标志位', default=0)
    material: StringProperty(name='目标材质')

    def execute(self, context):
        from .blender import materials as materials_module
        material = _target_material(context,self.material)
        if material is None:
            self.report({'ERROR'}, '先选中一个材质')
            return {'CANCELLED'}
        flags = int(material.get(materials_module.FLAGS_PROP, 0) or 0)
        materials_module.store_flags(material,flags ^ self.flag)
        state = '开' if (flags ^ self.flag) & self.flag else '关'
        self.report({'INFO'}, f'{material.name} 标志 0x{self.flag:x} -> {state}')
        return {'FINISHED'}


class SC2M3_OT_attachment_add(bpy.types.Operator):
    """在当前骨骼上新增一个附加点"""

    bl_idname = 'sc2_m3.attachment_add'
    bl_label = '新增附加点'
    bl_options = {'REGISTER', 'UNDO'}

    name: bpy.props.StringProperty(name='名字', default='')

    def execute(self, context):
        from .blender import attachment_edit
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        bone_name = context.active_bone.name if context.active_bone else \
            (armature.data.bones[0].name if armature.data.bones else '')
        if not bone_name:
            self.report({'ERROR'}, '骨架没有骨骼')
            return {'CANCELLED'}
        obj = attachment_edit.add(context, armature, bone_name,
                                  self.name or None)
        if obj is None:
            self.report({'ERROR'}, f'骨骼 {bone_name} 不存在')
            return {'CANCELLED'}
        from .blender import attachment_preview
        attachment_preview.tag_redraw_view3d(context)
        self.report({'INFO'}, f'已在 {bone_name} 上新增附加点 {obj.name}')
        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)


def _active_attachment(context):
    """The currently active/selected attachment object, or None."""
    from .blender import attachment_preview
    obj = getattr(context, 'active_object', None)
    if attachment_preview.is_attachment(obj):
        return obj
    samples = attachment_preview.selected_attachments(context)
    return samples[-1].obj if samples else None


_CURSOR_ATTACHMENT_PRESETS = (
    ('CUSTOM', '自定义名称', ''),
    ('Ref_Weapon', 'Ref_Weapon（主武器）', ''),
    ('Ref_Weapon 01', 'Ref_Weapon 01（副武器）', ''),
    ('Ref_Weapon Left', 'Ref_Weapon Left（左武器）', ''),
    ('Ref_Weapon Right', 'Ref_Weapon Right（右武器）', ''),
    ('Ref_Origin', 'Ref_Origin（原点）', ''),
    ('Ref_Center', 'Ref_Center（中心）', ''),
    ('Ref_Head', 'Ref_Head（头部）', ''),
    ('Ref_Overhead', 'Ref_Overhead（头顶）', ''),
    ('Ref_Chest', 'Ref_Chest（胸部）', ''),
    ('Ref_Waist', 'Ref_Waist（腰部）', ''),
    ('Ref_Hardpoint', 'Ref_Hardpoint（挂载点）', ''),
    ('Ref_Hardpoint 01', 'Ref_Hardpoint 01', ''),
    ('Ref_Hardpoint 02', 'Ref_Hardpoint 02', ''),
    ('Ref_Target', 'Ref_Target（目标）', ''),
    ('Ref_Hit', 'Ref_Hit（受击）', ''),
    ('Ref_Damage', 'Ref_Damage（损伤烟火）', ''),
    ('Ref_Engine', 'Ref_Engine（引擎）', ''),
    ('Ref_Exhaust', 'Ref_Exhaust（尾焰）', ''),
    ('Ref_Shield', 'Ref_Shield（护盾）', ''),
    ('Ref_StatusBar', 'Ref_StatusBar（血条）', ''),
    ('Ref_HandLeft', 'Ref_HandLeft（左手）', ''),
    ('Ref_HandRight', 'Ref_HandRight（右手）', ''),
    ('Ref_FootLeft', 'Ref_FootLeft（左脚）', ''),
    ('Ref_FootRight', 'Ref_FootRight（右脚）', ''),
    ('Ref_Portrait', 'Ref_Portrait（头像）', ''),
)


def _update_cursor_attachment_preset(self, context):
    if self.preset == 'CUSTOM':
        return
    self.name = self.preset
    armature = _model_object(context)
    if armature is None:
        return
    from .blender import authoring
    wanted = authoring.ATTACHMENT_CATALOG.get(self.preset)
    resolved = authoring.resolve_bone(armature, wanted) if wanted else None
    if resolved and resolved in armature.data.bones:
        self.parent_bone = resolved


class SC2M3_OT_attachment_add_at_cursor(bpy.types.Operator):
    """在 3D 游标位置自动新建辅助骨骼并挂载附加点（支持当前动画姿态换算）"""

    bl_idname = 'sc2_m3.attachment_add_at_cursor'
    bl_label = '在 3D 游标处新建附加点'
    bl_options = {'REGISTER', 'UNDO'}

    preset: EnumProperty(name='标准预设', items=_CURSOR_ATTACHMENT_PRESETS,
                         default='CUSTOM', update=_update_cursor_attachment_preset)
    name: StringProperty(name='附加点名称', default='Ref_Weapon')
    parent_bone: StringProperty(name='父骨骼（可留空）', default='')
    bone_name: StringProperty(name='新骨骼名（留空自动）', default='')

    def invoke(self, context, event):
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架或附加点')
            return {'CANCELLED'}
        if not self.parent_bone or self.parent_bone not in armature.data.bones:
            active_att = _active_attachment(context)
            if active_att is not None and active_att.parent_bone in armature.data.bones:
                self.parent_bone = active_att.parent_bone
            elif context.active_bone and context.active_bone.name in armature.data.bones:
                self.parent_bone = context.active_bone.name
            elif armature.data.bones.active:
                self.parent_bone = armature.data.bones.active.name
            elif armature.data.bones:
                self.parent_bone = armature.data.bones[0].name
        return context.window_manager.invoke_props_dialog(self, width=440)

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        armature = _model_object(context)
        cursor = context.scene.cursor.location
        layout.label(text=f'3D 游标位置：({cursor.x:.3f}, {cursor.y:.3f}, {cursor.z:.3f})', icon='CURSOR')
        layout.prop(self, 'preset')
        layout.prop(self, 'name')
        if armature is not None and armature.data:
            layout.prop_search(self, 'parent_bone', armature.data, 'bones', text='父骨骼（可留空）')
        else:
            layout.prop(self, 'parent_bone')
        layout.prop(self, 'bone_name')
        layout.label(text='自动在游标处新建辅助骨骼并绑定附加点，导出后位置精确一致', icon='INFO')

    def execute(self, context):
        from .blender import attachment_edit, attachment_preview
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        if context.mode not in ('OBJECT', 'POSE'):
            self.report({'ERROR'}, '请先退出编辑模式再在游标处新建附加点')
            return {'CANCELLED'}
        try:
            obj, created_bone = attachment_edit.add_at_world(
                context,
                armature,
                context.scene.cursor.location,
                name=self.name or None,
                parent_bone_name=self.parent_bone.strip(),
                bone_name=self.bone_name.strip(),
            )
        except (ValueError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

        if context.mode != 'OBJECT':
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
            except RuntimeError:
                pass
        for o in context.selected_objects:
            o.select_set(False)
        attachments.ensure_visible(obj, view_layer=context.view_layer)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        attachment_preview.tag_redraw_view3d(context)
        self.report({'INFO'}, f'已在游标处新建附加点 {obj.name}（辅助骨 {created_bone}）')
        return {'FINISHED'}


class SC2M3_OT_attachment_rebind(bpy.types.Operator):
    """更改附加点所绑定的目标骨骼"""

    bl_idname = 'sc2_m3.attachment_rebind'
    bl_label = '更改绑定骨骼'
    bl_options = {'REGISTER', 'UNDO'}

    bone: StringProperty(name='目标骨骼', default='')

    def invoke(self, context, event):
        armature = _model_object(context)
        obj = _active_attachment(context)
        if armature is None or obj is None:
            self.report({'ERROR'}, '先选中一个附加点')
            return {'CANCELLED'}
        current = obj.parent_bone or str(obj.get('sc2_m3_bone', '') or '')
        if current in armature.data.bones:
            self.bone = current
        elif context.active_bone and context.active_bone.name in armature.data.bones:
            self.bone = context.active_bone.name
        elif armature.data.bones:
            self.bone = armature.data.bones[0].name
        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        armature = _model_object(context)
        obj = _active_attachment(context)
        if obj is not None:
            layout.label(text=f'附加点：{obj.name}', icon='EMPTY_ARROWS')
        if armature is not None and armature.data:
            layout.prop_search(self, 'bone', armature.data, 'bones', text='目标骨骼')
        else:
            layout.prop(self, 'bone')

    def execute(self, context):
        from .blender import attachment_edit, attachment_preview
        armature = _model_object(context)
        obj = _active_attachment(context)
        if armature is None or obj is None:
            self.report({'ERROR'}, '先选中一个附加点')
            return {'CANCELLED'}
        target_bone = self.bone.strip() or (context.active_bone.name if context.active_bone else '')
        if not target_bone:
            self.report({'ERROR'}, '请选择要绑定的目标骨骼')
            return {'CANCELLED'}
        if not attachment_edit.rebind(obj, armature, target_bone):
            self.report({'ERROR'}, f'骨骼不存在：{target_bone}')
            return {'CANCELLED'}
        context.view_layer.update()
        attachment_preview.tag_redraw_view3d(context)
        self.report({'INFO'}, f'{obj.name} -> {target_bone}')
        return {'FINISHED'}


_ATTACHMENT_BONE_COLOR_PRESETS = {
    'GREEN': (0.15, 0.92, 0.32),
    'GOLD': (1.00, 0.78, 0.14),
    'CYAN': (0.14, 0.86, 1.00),
    'MAGENTA': (1.00, 0.24, 0.78),
    'RED': (1.00, 0.28, 0.22),
}


class SC2M3_OT_attachment_bone_color_preset(bpy.types.Operator):
    """快速切换附加点骨骼颜色预设，或恢复默认主题色"""

    bl_idname = 'sc2_m3.attachment_bone_color_preset'
    bl_label = '附加点骨骼颜色预设'
    bl_options = {'REGISTER', 'UNDO'}

    preset: EnumProperty(name='颜色预设', items=(
        ('DEFAULT', '默认主题色 (THEME03)', '恢复 Blender 主题色组 03'),
        ('GREEN', '荧光绿', '高对比度荧光绿'),
        ('GOLD', '亮金黄', '高对比度亮金黄'),
        ('CYAN', '亮青蓝', '高对比度亮青蓝'),
        ('MAGENTA', '亮品红', '高对比度亮品红'),
        ('RED', '警示红', '高对比度警示红'),
    ), default='GREEN')

    def execute(self, context):
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        if self.preset == 'DEFAULT':
            setattr(armature, attachments.ATTACHMENT_BONE_COLOR_PROP,
                    attachments.DEFAULT_ATTACHMENT_BONE_COLOR)
            count = attachments.apply_attachment_bone_color(armature, custom=False)
            self.report({'INFO'}, f'已将 {count} 根附加点骨骼恢复为默认主题色')
            return {'FINISHED'}
        rgb = _ATTACHMENT_BONE_COLOR_PRESETS.get(self.preset, attachments.DEFAULT_ATTACHMENT_BONE_COLOR)
        setattr(armature, attachments.ATTACHMENT_BONE_COLOR_PROP, rgb)
        count = attachments.apply_attachment_bone_color(armature, rgb=rgb, custom=True)
        self.report({'INFO'}, f'已更新 {count} 根附加点骨骼颜色')
        return {'FINISHED'}


class SC2M3_OT_attachment_snap_to_bone(bpy.types.Operator):
    """把偏离的附加点空物体吸附回所绑定骨骼的原点"""

    bl_idname = 'sc2_m3.attachment_snap_to_bone'
    bl_label = '吸附回骨骼原点'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .blender import attachment_edit, attachment_preview
        armature = _model_object(context)
        obj = _active_attachment(context)
        if armature is None or obj is None:
            self.report({'ERROR'}, '先选中一个附加点')
            return {'CANCELLED'}
        if not attachment_edit.snap_to_bone(obj, armature):
            self.report({'ERROR'}, '该附加点未绑定有效骨骼，请先更改绑定骨骼')
            return {'CANCELLED'}
        context.view_layer.update()
        attachment_preview.tag_redraw_view3d(context)
        self.report({'INFO'}, f'{obj.name} 已吸附回骨骼 {obj.parent_bone} 原点')
        return {'FINISHED'}


class SC2M3_OT_attachment_bake_bone(bpy.types.Operator):
    """按当前附加点位置新建辅助骨骼并重绑，使移动后的位置可正确导出"""

    bl_idname = 'sc2_m3.attachment_bake_bone'
    bl_label = '按当前位置建骨重绑'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .blender import attachment_edit, attachment_preview
        armature = _model_object(context)
        obj = _active_attachment(context)
        if armature is None or obj is None:
            self.report({'ERROR'}, '先选中一个附加点')
            return {'CANCELLED'}
        if context.mode not in ('OBJECT', 'POSE'):
            self.report({'ERROR'}, '请先退出编辑模式再建骨重绑')
            return {'CANCELLED'}
        try:
            bone_name = attachment_edit.bake_offset_to_bone(context, obj, armature)
        except (ValueError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        attachments.ensure_visible(obj, view_layer=context.view_layer)
        attachment_preview.tag_redraw_view3d(context)
        self.report({'INFO'}, f'已按当前位置新建辅助骨 {bone_name} 并绑定 {obj.name}')
        return {'FINISHED'}


class SC2M3_OT_attachment_remove(bpy.types.Operator):
    """删除当前附加点"""

    bl_idname = 'sc2_m3.attachment_remove'
    bl_label = '删除附加点'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .blender import attachment_edit
        obj = context.active_object
        if obj is None:
            self.report({'ERROR'}, '先选中一个附加点')
            return {'CANCELLED'}
        name = obj.name
        attachment_edit.remove(obj)
        from .blender import attachment_preview
        attachment_preview.tag_redraw_view3d(context)
        self.report({'INFO'}, f'已删除附加点 {name}')
        return {'FINISHED'}


class SC2M3_OT_make_editable(bpy.types.Operator):
    """把导入的特效变成可编辑的网格：烘焙粒子与丝带，隐藏 gizmo"""

    bl_idname = 'sc2_m3.make_editable'
    bl_label = '转为可编辑模型+特效'
    bl_options = {'REGISTER', 'UNDO'}

    duration: bpy.props.FloatProperty(
        name='时长（秒）', default=3.0, min=0.2, max=60.0)
    step: bpy.props.IntProperty(name='步长', default=1, min=1, max=10)

    def execute(self, context):
        armature = _model_object(context)
        if armature is None:
            self.report({'ERROR'}, '先选中模型骨架')
            return {'CANCELLED'}
        try:
            from .blender import editable
        except ImportError:
            self.report({'ERROR'}, 'editable 模块缺失')
            return {'CANCELLED'}

        objects = editable.convert(context, armature, duration=self.duration,
                                   step=self.step)
        if not objects:
            state = editable.state(armature)
            self.report({'INFO'},
                        '这个模型没有粒子特效，本身已经是可编辑数据：'
                        + editable.summary(state))
            return {'CANCELLED'}
        cards, ribbons, vertices = editable.describe(objects)
        self.report({'INFO'},
                    f'已转为可编辑：粒子网格 {cards} 个、丝带 {ribbons} 个、'
                    f'共 {vertices} 顶点；gizmo 已隐藏')
        return {'FINISHED'}


class SC2M3_OT_bake_particles(bpy.types.Operator):
    """把粒子模拟烘焙成可渲染的网格（逐帧形变关键帧）"""

    bl_idname = 'sc2_m3.bake_particles'
    bl_label = '烘焙粒子为网格'
    bl_options = {'REGISTER', 'UNDO'}

    step: bpy.props.IntProperty(name='帧间隔', default=1, min=1, max=10,
                                description='每隔几帧存一个姿态；1 = 逐帧，动画才平滑')
    brightness: bpy.props.FloatProperty(name='发光强度', default=1.0, min=0.1,
                                        max=120.0,
                                        description='加法材质的亮度倍率')
    size_scale: bpy.props.FloatProperty(name='卡片尺寸', default=1.0, min=0.1,
                                        max=4.0,
                                        description='粒子卡片尺寸倍率')
    density: bpy.props.FloatProperty(name='粒子密度', default=1.0, min=0.1,
                                     max=6.0,
                                     description='发射速率倍率，越大越浓密')
    flatten: bpy.props.FloatProperty(name='压扁', default=1.0, min=0.1, max=1.0,
                                     description='垂直方向压缩，1.0 为原始高度')
    duration: bpy.props.FloatProperty(name='时长(秒)', default=3.0, min=0.2, max=30.0,
                                      description='烘焙多少秒，粒子会持续模拟（预览器也是如此）')
    spread: bpy.props.FloatProperty(name='散布', default=1.0, min=0.05, max=2.0,
                                    description='发射区域缩放，越小越集中')
    use_reference: bpy.props.BoolProperty(
        name='用渲染器模拟器', default=True,
        description='用查看器的粒子模拟器烘焙，粒子数与运动与预览器一致')
    bake_ribbons: bpy.props.BoolProperty(
        name='烘焙丝带', default=False,
        description='普通拖尾与样条几何近似；样条自定义帧范围请用控制点面板的“烘焙样条网格”')

    @classmethod
    def poll(cls, context):
        return _model_object(context) is not None

    def execute(self, context):
        armature = _model_object(context)
        objects = particle_bake.bake_armature(context, armature, step=self.step,
                                              brightness=self.brightness,
                                              size_scale=self.size_scale,
                                              density=self.density,
                                              flatten=self.flatten,
                                              duration=self.duration,
                                              spread=self.spread,
                                              bake_ribbons=self.bake_ribbons,
                                              use_reference=self.use_reference)
        if not objects:
            self.report({'WARNING'}, '这个模型没有可烘焙的粒子')
            return {'CANCELLED'}

        particle_bake.show_material_preview(context)
        self.report({'INFO'}, f'已烘焙 {len(objects)} 个可渲染网格')
        return {'FINISHED'}


class SC2M3_OT_repair_particle_materials(bpy.types.Operator):
    bl_idname = 'sc2_m3.repair_particle_materials'
    bl_label = '修复烘焙特效透明'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _model_object(context) is not None

    def execute(self, context):
        from .blender import reference_bake
        changed = set()
        for obj in particle_bake.baked_objects(_model_object(context)):
            for mat in obj.data.materials:
                if (mat and mat.node_tree is not None and 'ParticleColours' in mat.node_tree.nodes
                        and mat not in changed):
                    reference_bake.enable_material_preview(mat)
                    changed.add(mat)
        if not changed:
            self.report({'WARNING'}, '未找到新版烘焙材质，请重新烘焙特效')
            return {'CANCELLED'}
        particle_bake.show_material_preview(context)
        self.report({'INFO'}, f'已修复 {len(changed)} 个特效材质的预览透明')
        return {'FINISHED'}


class SC2M3_OT_viewer_materials(bpy.types.Operator):
    bl_idname = 'sc2_m3.viewer_materials'
    bl_label = '还原 DDS 查看器外观'
    bl_description = '按 DDS 查看器的贴图通道、队伍色、法线与高光规则显示标准材质'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _model_object(context) is not None

    def execute(self, context):
        from .blender import viewer_materials
        try:
            count = viewer_materials.apply(_model_object(context))
        except ValueError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        context.scene.view_settings.view_transform = 'Raw'
        context.scene.view_settings.exposure = 0
        context.scene.view_settings.gamma = 1
        particle_bake.show_material_preview(context)
        self.report({'INFO'}, f'已还原 {count} 个材质，使用 DDS 查看器灯光和色彩显示')
        return {'FINISHED'}


class SC2M3_OT_ui_tab(bpy.types.Operator):
    """切换 SC2 M3 侧栏工作区标签"""

    bl_idname = 'sc2_m3.ui_tab'
    bl_label = '切换工作区'
    tab: EnumProperty(items=UI_TABS, default='MODEL')

    def execute(self, context):
        if getattr(context, 'scene', None) is not None and hasattr(context.scene, 'sc2_m3_ui_tab'):
            context.scene.sc2_m3_ui_tab = self.tab
        return {'FINISHED'}


class SC2M3_OT_open_panel(bpy.types.Operator):
    """切换到对应工作区并打开面板"""

    bl_idname = 'sc2_m3.open_panel'
    bl_label = '打开 SC2 M3 面板'
    name: StringProperty(name='面板 ID')

    def execute(self, context):
        if bpy.types.Panel.bl_rna_get_subclass_py(self.name) is None:
            self.report({'ERROR'}, f'未找到面板：{self.name}')
            return {'CANCELLED'}
        tab = PANEL_TABS.get(self.name)
        if tab and getattr(context, 'scene', None) is not None and hasattr(context.scene, 'sc2_m3_ui_tab'):
            context.scene.sc2_m3_ui_tab = tab
        if getattr(context, 'area', None) is not None:
            context.area.tag_redraw()
        if not bpy.app.background and getattr(context, 'window', None) is not None:
            try:
                bpy.ops.wm.call_panel('INVOKE_DEFAULT', name=self.name, keep_open=True)
            except RuntimeError:
                pass
        return {'FINISHED'}


class SC2M3_OT_ui_select_material(bpy.types.Operator):
    """在材质面板中切换聚焦编辑的材质"""

    bl_idname = 'sc2_m3.ui_select_material'
    bl_label = '选择材质'
    material: StringProperty(name='材质名')

    def execute(self, context):
        if getattr(context, 'scene', None) is not None and hasattr(context.scene, 'sc2_m3_active_material'):
            context.scene.sc2_m3_active_material = self.material
        active = getattr(context, 'active_object', None)
        if active is not None and active.type == 'MESH':
            for idx, slot in enumerate(active.material_slots):
                if slot.material and slot.material.name == self.material:
                    active.active_material_index = idx
                    break
        return {'FINISHED'}


class SC2M3_OT_ui_select_object(bpy.types.Operator):
    """在 3D 视图中选中指定物体"""

    bl_idname = 'sc2_m3.ui_select_object'
    bl_label = '选中物体'
    bl_options = {'REGISTER', 'UNDO'}
    object_name: StringProperty(name='物体名')

    def execute(self, context):
        target = bpy.data.objects.get(self.object_name)
        if target is None:
            self.report({'WARNING'}, f'找不到物体：{self.object_name}')
            return {'CANCELLED'}
        if attachments.ATTACHMENT_INDEX_PROP in target:
            attachments.ensure_visible(target, view_layer=context.view_layer)
        if target.name not in context.view_layer.objects:
            self.report({'WARNING'}, f'找不到物体：{self.object_name}')
            return {'CANCELLED'}
        if context.mode != 'OBJECT':
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
            except RuntimeError:
                pass
        for o in context.selected_objects:
            o.select_set(False)
        if attachments.ATTACHMENT_INDEX_PROP not in target:
            target.hide_viewport = False
            target.hide_set(False)
        target.select_set(True)
        context.view_layer.objects.active = target
        from .blender import attachment_preview
        attachment_preview.tag_redraw_view3d(context)
        return {'FINISHED'}


class SC2M3_OT_ui_focus_object(bpy.types.Operator):
    """将 3D 视口中心定位到指定附加点"""

    bl_idname = 'sc2_m3.ui_focus_object'
    bl_label = '定位到视口中心'
    bl_description = '把 3D 视口视角中心对准该附加点所在位置'
    object_name: StringProperty(name='物体名', default='')

    def execute(self, context):
        from .blender import attachment_preview
        target = bpy.data.objects.get(self.object_name) if self.object_name else context.active_object
        if target is None:
            self.report({'WARNING'}, '没有可定位的目标对象')
            return {'CANCELLED'}
        if attachments.ATTACHMENT_INDEX_PROP in target:
            attachments.ensure_visible(target, view_layer=context.view_layer)
        depsgraph = None
        try:
            depsgraph = context.evaluated_depsgraph_get()
        except (AttributeError, RuntimeError):
            depsgraph = None
        pos = attachment_preview._evaluated_matrix(target, depsgraph).translation
        areas = []
        active_area = getattr(context, 'area', None)
        if active_area is not None and active_area.type == 'VIEW_3D':
            areas.append(active_area)
        else:
            wm = getattr(context, 'window_manager', None)
            if wm is not None:
                for window in wm.windows:
                    screen = getattr(window, 'screen', None)
                    if screen is None:
                        continue
                    areas.extend(a for a in screen.areas if a.type == 'VIEW_3D')
        for area in areas:
            for space in area.spaces:
                if space.type == 'VIEW_3D' and getattr(space, 'region_3d', None) is not None:
                    rv3d = space.region_3d
                    if rv3d.view_perspective == 'CAMERA':
                        rv3d.view_perspective = 'PERSP'
                    rv3d.view_location = pos.copy()
            area.tag_redraw()
        return {'FINISHED'}


class SC2M3_OT_ui_attach_page(bpy.types.Operator):
    """翻页浏览附加点列表"""

    bl_idname = 'sc2_m3.ui_attach_page'
    bl_label = '附加点翻页'
    delta: IntProperty(default=1)
    total: IntProperty(default=1, min=1)

    def execute(self, context):
        scene = getattr(context, 'scene', None)
        if scene is not None and hasattr(scene, 'sc2_m3_attach_page'):
            cur = int(scene.sc2_m3_attach_page)
            scene.sc2_m3_attach_page = max(0, min(self.total - 1, cur + self.delta))
        return {'FINISHED'}


class SC2M3_PT_model(bpy.types.Panel):
    """Properties editor → Object: a compact summary plus the export buttons."""

    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'object'
    bl_label = 'SC2 M3 模型'

    @classmethod
    def poll(cls, context):
        return _model_object(context) is not None

    def draw(self, context):
        _draw_model(self.layout, context, _model_object(context))


class SC2M3_PT_sidebar(bpy.types.Panel):
    """Parent panel of the 3D viewport sidebar."""

    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'SC2 M3'
    bl_label = 'SC2 M3'

    def draw(self, context):
        from .blender import archive, texture_fix
        layout = self.layout
        obj = _model_object(context)
        if obj is None:
            selected = context.active_object
            card = layout.box()
            hrow = card.row(align=True)
            if selected is not None and selected.type == 'MESH':
                hrow.label(text=f'{selected.name}（未转换）', icon='MESH_DATA')
            else:
                hrow.label(text='未选中 M3 模型', icon='INFO')
            hrow.menu('SC2M3_MT_root', text='', icon='COLLAPSEMENU')

            primary = card.row(align=True)
            primary.scale_y = 1.15
            primary.operator('sc2_m3.import', text='导入 M3…', icon='IMPORT')
            conv = primary.row(align=True)
            conv.enabled = bool(context.selected_objects) and context.mode == 'OBJECT'
            conv.operator('sc2_m3.convert_to_m3', text='转换为 M3', icon='EXPORT')

            brow = card.row(align=True)
            brow.enabled = bool(context.selected_objects) and context.mode == 'OBJECT'
            brow.operator('sc2_m3.batch_convert', text='按模型组批量转换…', icon='OUTLINER_OB_GROUP_INSTANCE')
            if selected is not None and selected.type == 'MESH':
                card.label(text='转换时自动建骨蒙皮；下方可提前设材质', icon='INFO')
            return

        has_source = archive.has_source(obj)
        meshes = _model_meshes(obj)
        clips = _clip_names(obj)
        mats = _materials_of(meshes)

        card = layout.box()
        hrow = card.row(align=True)
        hrow.label(text=obj.name, icon='ARMATURE_DATA')
        hrow.menu('SC2M3_MT_root', text='菜单', icon='COLLAPSEMENU')
        card.label(text=f'{len(obj.data.bones)} 骨 · {len(meshes)} 网格 · {len(clips)} 动画 · {len(mats)} 材质')

        if not has_source:
            arow = card.row(align=True)
            arow.alert = True
            arow.operator('sc2_m3.convert_to_m3', text='尚未含 M3 归档 — 点击转换', icon='EXPORT')
        else:
            pending = texture_fix.missing(obj)
            if pending:
                wrow = card.row(align=True)
                wrow.alert = True
                wrow.label(text=f'缺失 {len(pending)} 张贴图', icon='ERROR')
                jump = wrow.operator('sc2_m3.ui_tab', text='去补齐', icon='TEXTURE')
                jump.tab = 'MATERIAL'

            live = live_module.status()
            if live['enabled']:
                lrow = card.row(align=True)
                lrow.label(text=f'实时更新中 ({live["exports"]})', icon='FILE_REFRESH')
                lrow.operator('sc2_m3.live_update', text='停止', icon='PAUSE')

            pstat = particle_preview.status()
            if pstat['running']:
                prow = card.row(align=True)
                prow.label(text=f'粒子预览 ({pstat["count"]})', icon='PARTICLES')
                prow.operator('sc2_m3.particle_preview', text='停止', icon='PAUSE')

        qrow = layout.row(align=True)
        qrow.operator('sc2_m3.import', text='导入', icon='IMPORT')
        erow = qrow.row(align=True); erow.enabled = has_source and context.mode in ('OBJECT', 'POSE')
        erow.operator('sc2_m3.export', text='导出', icon='EXPORT')
        prow = qrow.row(align=True); prow.enabled = has_source and context.mode in ('OBJECT', 'POSE')
        prow.operator_context = 'INVOKE_DEFAULT'
        prow.operator('sc2_m3.editor_preview', text='预览', icon='PLAY').scope = 'CURRENT'

        drow = layout.row(align=True)
        drow.prop(obj, 'show_in_front', text='透视', toggle=True)
        drow.prop(obj, 'sc2_m3_show_attachments', text='附加点', toggle=True)
        drow.prop(obj, 'sc2_m3_show_effects', text='特效', toggle=True)
        drow.menu('SC2M3_MT_display', text='', icon='HIDE_OFF')

        if getattr(context, 'scene', None) is not None and hasattr(context.scene, 'sc2_m3_ui_tab'):
            trow = layout.row(align=True)
            trow.scale_y = 1.1
            trow.prop(context.scene, 'sc2_m3_ui_tab', expand=True)


class SC2M3_PT_nodes_panel(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'SC2 M3'
    bl_parent_id = 'SC2M3_PT_sidebar'
    bl_label = '当前选中节点'
    bl_order = 1

    @classmethod
    def poll(cls, context):
        from .menus import ready
        if not ready(context):
            return False
        region = getattr(context, 'region', None)
        if region is None or region.type != 'UI':
            return True
        return _selected_node_info(context) is not None

    def draw(self, context):
        _draw_nodes(self.layout, context, _model_object(context))


class SC2M3_PT_overview(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'SC2 M3'
    bl_parent_id = 'SC2M3_PT_sidebar'
    bl_label = '模型概况'
    bl_order = 10

    @classmethod
    def poll(cls, context):
        return _model_object(context) is not None and _tab_visible(context, 'MODEL')

    def draw(self, context):
        _draw_overview(self.layout, context, _model_object(context))


class SC2M3_PT_animation(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'SC2 M3'
    bl_parent_id = 'SC2M3_PT_sidebar'
    bl_label = '动画属性（Anim Props）'
    bl_order = 10

    @classmethod
    def poll(cls, context):
        return _model_object(context) is not None and _tab_visible(context, 'ANIMATION')

    def draw(self, context):
        arm = _model_object(context)
        _draw_animation(self.layout, context, arm)
        from . import animation_authoring_ui, menus
        if menus.ready(context):
            animation_authoring_ui.draw(self.layout, context, arm)


class SC2M3_PT_materials(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'SC2 M3'
    bl_parent_id = 'SC2M3_PT_sidebar'
    bl_label = '材质'
    bl_order = 10

    @classmethod
    def poll(cls, context):
        if not _panel_meshes(context):
            return False
        if _model_object(context) is None:
            return True
        return _tab_visible(context, 'MATERIAL')

    def draw(self, context):
        _draw_materials(self.layout, context, _model_object(context))


class SC2M3_PT_rig(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'SC2 M3'
    bl_parent_id = 'SC2M3_PT_sidebar'
    bl_label = '骨骼与附加点'
    bl_order = 20
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return _model_object(context) is not None and _tab_visible(context, 'MODEL')

    def draw(self, context):
        _draw_rig(self.layout, context, _model_object(context))


class SC2M3_PT_effects(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'SC2 M3'
    bl_parent_id = 'SC2M3_PT_sidebar'
    bl_label = '粒子 / 丝带'
    bl_order = 10

    @classmethod
    def poll(cls, context):
        from .menus import ready
        return ready(context) and _tab_visible(context, 'NODES')

    def draw(self, context):
        _draw_effects(self.layout, context, _model_object(context))


class SC2M3_PT_textures(bpy.types.Panel):
    """Missing / re-bindable textures of the selected model."""

    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'SC2 M3'
    bl_parent_id = 'SC2M3_PT_sidebar'
    bl_label = '贴图'
    bl_order = 20

    @classmethod
    def poll(cls, context):
        from .menus import ready
        return ready(context) and _tab_visible(context, 'MATERIAL')

    def draw(self, context):
        from .blender import texture_fix
        layout = self.layout
        armature = _model_object(context)
        pending = texture_fix.missing(armature) if armature else []
        prefs = addon_preferences(context)

        if not pending:
            box = layout.box()
            box.label(text='贴图齐全', icon='CHECKMARK')
            row = box.row(align=True)
            row.operator('sc2_m3.texture_search', text='搜索并应用', icon='VIEWZOOM')
            row.operator('sc2_m3.texture_rebind_folder', text='指定目录补齐', icon='FILEBROWSER')
            _draw_texture_search_paths(layout, prefs, show_options=False)
            return

        box = layout.box()
        head = box.row(align=True)
        head.alert = True
        head.label(text=f'缺失贴图 ({len(pending)})', icon='ERROR')
        col = box.column(align=True)
        for index, record in enumerate(pending[:6]):
            row = col.row(align=True)
            row.label(text=f"{record['material']} · {record['slot']}")
            row.label(text=record['name'])
            rebind = row.operator('sc2_m3.texture_rebind', text='', icon='FILEBROWSER')
            rebind.index = index
        if len(pending) > 6:
            box.label(text=f'…还有 {len(pending) - 6} 张（点「打印明细」查看全部）')
        row = box.row(align=True)
        row.operator('sc2_m3.texture_rebind_folder', text='按目录补齐', icon='FILEBROWSER')
        row.operator('sc2_m3.texture_search', text='搜索应用', icon='VIEWZOOM')
        row = box.row(align=True)
        row.operator('sc2_m3.extract_textures', text='从游戏提取', icon='IMPORT')
        row.operator('sc2_m3.texture_report', text='打印明细', icon='CONSOLE')

        _draw_texture_search_paths(layout, prefs, show_options=True)


class SC2M3_PT_export(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'SC2 M3'
    bl_parent_id = 'SC2M3_PT_sidebar'
    bl_label = '导出 / 提交'
    bl_order = 10

    @classmethod
    def poll(cls, context):
        return _model_object(context) is not None and _tab_visible(context, 'EXPORT')

    def draw(self, context):
        _draw_export(self.layout, context, _model_object(context))


class SC2M3Preferences(bpy.types.AddonPreferences):
    """插件偏好设置。"""

    bl_idname = ADDON_PACKAGE

    texture_roots: StringProperty(
        name='贴图搜索目录（旧）',
        description='模型自带贴图找不到时，到这里按 M3 内的相对路径查找。多个目录用分号隔开',
        subtype='DIR_PATH',
        default='',
    )

    texture_paths: CollectionProperty(type=SC2M3TexturePath)

    show_legacy_paths: BoolProperty(
        name='显示旧版分号路径（兼容）',
        default=False,
    )

    search_subfolders: BoolProperty(
        name='搜索子文件夹',
        description='在搜索路径里按文件名递归查找',
        default=True,
    )

    copy_textures_to: StringProperty(
        name='复制找到的贴图到',
        description='找到的贴图复制到该目录下的 Assets/Textures，并把材质指向副本',
        subtype='DIR_PATH',
        default='',
    )

    preview_on_import: BoolProperty(
        name='导入后切到材质预览',
        description='导入完成后把 3D 视图切到材质预览，否则实体模式看不到贴图',
        default=True,
    )

    casc_dll: StringProperty(
        name='CascLib DLL',
        description='读取游戏 CASC 需要的 CascLib.dll（M3_Import 自带的 '
                    'CascLib_M3.dll 也可以）；留空则自动查找',
        subtype='FILE_PATH',
        default='',
    )

    game_dir: StringProperty(
        name='星际 2 目录',
        description='包含 .build.info 的安装目录，用于从游戏里提取缺失贴图',
        subtype='DIR_PATH',
        default='',
    )

    editor_executable: StringProperty(
        name='SC2 编辑器程序', subtype='FILE_PATH', default='',
        description='留空时从星际 2 安装目录自动查找；用于 SC2 Cutscene 引擎预览',
    )

    push_nla: BoolProperty(
        name='把动画同时放入 NLA',
        description='每个 M3 片段在 NLA 编辑器里生成一条静音轨道，'
                    '方便像普通 Blender 动画那样查看和切换',
        default=True,
    )

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False

        tbox = layout.box()
        th = tbox.row(align=True)
        th.label(text='贴图搜索与缓存', icon='TEXTURE')
        th.operator('sc2_m3.texture_path_add', text='添加目录', icon='ADD')
        if self.texture_paths:
            col = tbox.column(align=True)
            for index, entry in enumerate(self.texture_paths):
                row = col.row(align=True)
                row.prop(entry, 'enabled', text='')
                row.prop(entry, 'path', text='')
                up = row.operator('sc2_m3.texture_path_move', text='', icon='TRIA_UP')
                up.index = index; up.direction = -1
                down = row.operator('sc2_m3.texture_path_move', text='', icon='TRIA_DOWN')
                down.index = index; down.direction = 1
                remove = row.operator('sc2_m3.texture_path_remove', text='', icon='X')
                remove.index = index
        else:
            tbox.label(text='暂无自定义路径；导入时默认在模型目录及上级查找', icon='INFO')
        tbox.prop(self, 'search_subfolders')
        tbox.prop(self, 'copy_textures_to')
        show_legacy = self.show_legacy_paths or bool(self.texture_roots.strip())
        tbox.prop(self, 'show_legacy_paths',
                  icon='DISCLOSURE_TRI_DOWN' if show_legacy else 'DISCLOSURE_TRI_RIGHT',
                  emboss=False)
        if show_legacy:
            tbox.prop(self, 'texture_roots')

        vbox = layout.box()
        vbox.label(text='导入与视图默认', icon='VIEW3D')
        vbox.prop(self, 'preview_on_import')
        vbox.prop(self, 'push_nla')

        gbox = layout.box()
        gbox.label(text='星际 2 游戏与编辑器集成', icon='PREFERENCES')
        gbox.prop(self, 'game_dir')
        gbox.prop(self, 'editor_executable')
        gbox.prop(self, 'casc_dll')
        gbox.label(text='留空时自动探测；无 CascLib.dll 可使用 M3_Import 的 CascLib_M3.dll', icon='INFO')


def menu_import(self, context):
    self.layout.operator(SC2M3_OT_import.bl_idname, text='星际争霸 2 模型 (.m3)')


def menu_export(self, context):
    self.layout.operator(SC2M3_OT_export.bl_idname, text='星际争霸 2 模型 (.m3)')


classes = (
    SC2M3TexturePath,
    SC2M3ClipItem,
    SC2M3_UL_clips,
    SC2M3_OT_import,
    SC2M3_OT_export,
    SC2M3_OT_select_attachments,
    SC2M3_OT_clip_select,
    SC2M3_OT_clip_step,
    SC2M3_OT_particle_preview,
    SC2M3_OT_delete_model,
    SC2M3_OT_add_preset_bone,
    SC2M3_OT_add_attachment_preset,
    SC2M3_OT_add_humanoid_rig,
    SC2M3_OT_add_all_attachments,
    SC2M3_OT_add_node,
    SC2M3_OT_add_light,
    SC2M3_OT_add_camera,
    SC2M3_OT_setup_turret,
    SC2M3_OT_setup_lookat,
    SC2M3_OT_clip_flag,
    SC2M3_OT_trackset_priority,
    SC2M3_OT_trackset_rename,
    SC2M3_OT_trackset_concurrent,
    SC2M3_OT_events_from_file,
    SC2M3_OT_event_rename,
    SC2M3_OT_event_delete,
    SC2M3_OT_event_combine,
    SC2M3_OT_add_event,
    SC2M3_OT_event_keys,
    SC2M3_OT_convert_to_m3,
    SC2M3_OT_texture_rebind,
    SC2M3_OT_texture_rebind_folder,
    SC2M3_OT_texture_path_add,
    SC2M3_OT_texture_path_remove,
    SC2M3_OT_texture_path_move,
    SC2M3_OT_texture_search,
    SC2M3_OT_show_import_log,
    SC2M3_OT_extract_textures,
    SC2M3_OT_texture_report,
    SC2M3_OT_toggle_reduction,
    SC2M3_OT_export_options,
    SC2M3_OT_export_model_only,
    SC2M3_OT_export_multianim,
    SC2M3_OT_commit,
    SC2M3_OT_check_object_names,
    SC2M3_OT_live_update,
    SC2M3_OT_export_split,
    SC2M3_OT_export_variants,
    SC2M3_OT_export_m3a,
    SC2M3_OT_material_blend,
    SC2M3_OT_material_flag,
    SC2M3_OT_attachment_add,
    SC2M3_OT_attachment_add_at_cursor,
    SC2M3_OT_attachment_rebind,
    SC2M3_OT_attachment_bone_color_preset,
    SC2M3_OT_attachment_snap_to_bone,
    SC2M3_OT_attachment_bake_bone,
    SC2M3_OT_attachment_remove,
    SC2M3_OT_make_editable,
    SC2M3_OT_bake_particles,
    SC2M3_OT_repair_particle_materials,
    SC2M3_OT_viewer_materials,
    SC2M3_OT_ui_tab,
    SC2M3_OT_open_panel,
    SC2M3_OT_ui_select_material,
    SC2M3_OT_ui_select_object,
    SC2M3_OT_ui_focus_object,
    SC2M3_OT_ui_attach_page,
    SC2M3_PT_model,
    SC2M3_PT_sidebar,
    SC2M3_PT_nodes_panel,
    SC2M3_PT_overview,
    SC2M3_PT_animation,
    SC2M3_PT_materials,
    SC2M3_PT_rig,
    SC2M3_PT_effects,
    SC2M3_PT_textures,
    SC2M3_PT_export,
    SC2M3Preferences,
)


def register_props():
    bpy.types.Scene.sc2_m3_preview_clearance = FloatProperty(
        name='预览离地高度', default=0.0,
        description='新预览模型的网格底部距 SC2 地形的高度，正值悬空，负值嵌入地面',
    )
    bpy.types.Scene.sc2_m3_ui_tab = EnumProperty(
        name='工作区',
        description='切换 SC2 M3 侧栏工作区',
        items=UI_TABS,
        default='MODEL',
    )
    bpy.types.Scene.sc2_m3_active_material = StringProperty(
        name='当前材质',
        default='',
    )
    bpy.types.Scene.sc2_m3_material_show_all = BoolProperty(
        name='展开全部材质',
        default=False,
    )
    bpy.types.Scene.sc2_m3_ui_show_advanced_anim = BoolProperty(
        name='高级原始数据',
        default=False,
    )
    bpy.types.Scene.sc2_m3_attach_page = IntProperty(
        name='附加点页码',
        default=0,
        min=0,
    )
    bpy.types.Scene.sc2_m3_attach_show_all = BoolProperty(
        name='显示全部附加点',
        default=False,
    )
    bpy.types.Scene.sc2_m3_show_attachment_overlay = BoolProperty(
        name='模型上显示选中附加点名称与位置',
        description='选中附加点时在 3D 视口模型上高亮显示附加点名称、坐标位置与局部轴向',
        default=True,
        update=_update_attachment_overlay,
    )
    bpy.types.Object.sc2_m3_show_attachments = BoolProperty(
        name='显示附加点',
        description='在视口里显示这个模型的附加点',
        default=True,
        update=_update_attachment_visibility,
    )
    bpy.types.Object.sc2_m3_attachment_bone_color = FloatVectorProperty(
        name='附加点骨骼颜色',
        description='选取模型上附加点骨骼的显示颜色（物体模式与姿态模式同步生效）',
        subtype='COLOR_GAMMA',
        size=3,
        min=0.0,
        max=1.0,
        default=attachments.DEFAULT_ATTACHMENT_BONE_COLOR,
        update=_update_attachment_bone_color,
    )
    bpy.types.Object.sc2_m3_clip = EnumProperty(
        name='动画片段',
        description='切换这个模型的 M3 动画片段',
        items=_clip_items,
        update=_update_clip,
    )
    bpy.types.Object.sc2_m3_clip_items = CollectionProperty(type=SC2M3ClipItem)
    bpy.types.Object.sc2_m3_clip_index = IntProperty(
        name='当前片段',
        default=0,
        update=_update_clip_index,
    )
    bpy.types.Object.sc2_m3_show_effects = BoolProperty(
        name='显示特效',
        default=True,
        update=_update_effect_visibility,
    )
    for category, label in (('hittests', '显示命中体积'), ('volumes', '显示附加体积'),
                            ('lights', '显示灯光'), ('cameras', '显示相机')):
        setattr(bpy.types.Object, f'sc2_m3_show_{category}', BoolProperty(
            name=label,
            default=True,
            update=_make_reference_toggle(category),
        ))


def unregister_props():
    for prop in ('sc2_m3_preview_clearance', 'sc2_m3_ui_tab', 'sc2_m3_active_material', 'sc2_m3_material_show_all',
                 'sc2_m3_ui_show_advanced_anim', 'sc2_m3_attach_page', 'sc2_m3_attach_show_all',
                 'sc2_m3_show_attachment_overlay'):
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)
    for prop in ('sc2_m3_show_attachments', 'sc2_m3_attachment_bone_color', 'sc2_m3_clip',
                 'sc2_m3_clip_items', 'sc2_m3_clip_index', 'sc2_m3_show_hittests',
                 'sc2_m3_show_volumes', 'sc2_m3_show_lights', 'sc2_m3_show_cameras',
                 'sc2_m3_show_effects'):
        if hasattr(bpy.types.Object, prop):
            delattr(bpy.types.Object, prop)


def register():
    from . import authoring_ui, animation_authoring_ui, spline_authoring_ui
    for cls in authoring_ui.CLASSES + animation_authoring_ui.CLASSES + spline_authoring_ui.CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Object.sc2_m3_parameter_targets=bpy.props.CollectionProperty(type=animation_authoring_ui.SC2M3_ParameterTarget)
    # classes must exist before the Object properties that reference them
    for cls in classes:
        bpy.utils.register_class(cls)
    register_props()
    from . import menus,workflow_ui,editor_preview_ui
    for cls in workflow_ui.CLASSES:bpy.utils.register_class(cls)
    for cls in editor_preview_ui.CLASSES:bpy.utils.register_class(cls)
    menus.register()
    from .blender import material_preview
    material_preview.register()
    from .blender import node_preview
    node_preview.register()
    from .blender import behavior_preview
    behavior_preview.register()
    from .blender import turret_preview
    turret_preview.register()
    from .blender import attachment_preview
    attachment_preview.register()
    bpy.types.TOPBAR_MT_file_import.append(menu_import)
    bpy.types.TOPBAR_MT_file_export.append(menu_export)


def unregister():
    from . import menus,workflow_ui,editor_preview_ui
    menus.unregister()
    for cls in reversed(editor_preview_ui.CLASSES):bpy.utils.unregister_class(cls)
    for cls in reversed(workflow_ui.CLASSES):bpy.utils.unregister_class(cls)
    from .blender import material_preview
    material_preview.unregister()
    from .blender import node_preview
    node_preview.unregister()
    from .blender import behavior_preview
    behavior_preview.unregister()
    from .blender import turret_preview
    turret_preview.unregister()
    from .blender import attachment_preview
    attachment_preview.unregister()
    from . import authoring_ui, animation_authoring_ui, spline_authoring_ui
    spline_authoring_ui.spline_geometry.unregister()
    from .blender import ribbon_geometry
    ribbon_geometry.unregister()
    del bpy.types.Object.sc2_m3_parameter_targets
    for cls in reversed(authoring_ui.CLASSES + animation_authoring_ui.CLASSES + spline_authoring_ui.CLASSES):
        bpy.utils.unregister_class(cls)
    particle_preview.stop()
    live_module.stop()
    bpy.types.TOPBAR_MT_file_import.remove(menu_import)
    bpy.types.TOPBAR_MT_file_export.remove(menu_export)
    unregister_props()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
