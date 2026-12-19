"""SC2 engine preview, distinct from Blender's approximate viewport preview."""
from pathlib import Path
import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from . import addon_preferences
from .blender import editor_preview


def _report_bundle(operator, result, message):
    imports = result['texture_imports']
    if imports:
        message += f'。请将预览目录 Base.SC2Assets 下的 {len(imports)} 张自定义 DDS 按原目录导入当前地图或模组后重载预览。'
    operator.report({'WARNING'} if imports else {'INFO'}, message)


class SC2M3_OT_editor_preview(bpy.types.Operator):
    bl_idname = 'sc2_m3.editor_preview'
    bl_label = 'SC2 编辑器预览'
    bl_description = '导出独立临时模型及 Cutscene，在 SC2 引擎中查看材质、动画和特效'

    scope: EnumProperty(name='预览范围', items=(
        ('CURRENT', '当前完整模型', '包括当前模型的全部网格、动画和特效'),
        ('SELECTED', '选中的完整模型', '选中网格或辅助对象也会导出其所属的完整 M3 模型'),
        ('SCENE', '场景中的全部 M3 模型', '仅包含已导入或转换的模型')))
    template: StringProperty(name='Cutscene 模板（可选）', subtype='FILE_PATH',
                             description='保留模板灯光、相机和动画；按同名 Actor 替换模型，未匹配的模型追加到场景')
    active_animation: BoolProperty(name='使用当前动画', default=True,
                                  description='关闭时按原版优先 Stand，再取第一个动画；模板已有动画保持不变')
    open_editor: BoolProperty(name='打开 SC2 编辑器', default=True,
                             description='关闭时只生成预览文件；也可稍后在编辑器中打开')
    use_32bit: BoolProperty(name='使用 32 位编辑器', default=False,
                           description='自动查找 Support/SC2Editor.exe；明确指定程序路径时以指定路径为准')

    @classmethod
    def poll(cls, context):
        return context.mode in ('OBJECT', 'POSE')

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=530)

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        box = layout.box()
        box.label(text='预览内容', icon='SCENE_DATA')
        for prop in ('scope', 'active_animation', 'template'):
            box.prop(self, prop)
        box.prop(context.scene, 'sc2_m3_preview_clearance')
        ebox = layout.box()
        ebox.label(text='SC2 编辑器', icon='PLAY')
        ebox.prop(self, 'open_editor')
        row = ebox.row(); row.enabled = self.open_editor
        row.prop(self, 'use_32bit')
        info = layout.column(align=True)
        info.label(text='独立临时缓存，不触发导出提交；多模型可用模板布局。', icon='INFO')
        info.label(text='已打开的预览需在编辑器中重新加载生成的 Cutscene。')

    def execute(self, context):
        try:
            executable = editor_preview.executable(context, self.use_32bit) if self.open_editor else None
            result = editor_preview.prepare(context, self.scope, self.template, self.active_animation)
        except Exception as error:
            self.report({'ERROR'}, str(error)); return {'CANCELLED'}
        if executable:
            try:
                if editor_preview.launch(result['cutscene'], executable) is None:
                    _report_bundle(self, result, '请在已打开的 SC2 编辑器中载入 ' + result['cutscene'])
                    return {'FINISHED'}
            except OSError as error:
                self.report({'WARNING'}, '预览文件已生成，编辑器启动失败：' + str(error))
                return {'FINISHED'}
        message = ('已请求 SC2 编辑器打开；' if executable else '已生成预览文件；')
        message += str(len(result['assets'])) + ' 个模型：' + result['cutscene']
        _report_bundle(self, result, message)
        return {'FINISHED'}


class SC2M3_OT_editor_preview_add(bpy.types.Operator):
    bl_idname = 'sc2_m3.editor_preview_add'
    bl_label = 'SC2 编辑器追加预览（Preview Add）'
    bl_description = '把当前或选中的模型追加到上一次生成的 Preview.SC2Cutscene（基于文件模板，非 IPC 热更新）'
    scope: EnumProperty(name='范围', items=(
        ('CURRENT', '当前完整模型', ''), ('SELECTED', '选中的完整模型', '')), default='CURRENT')
    active_animation: BoolProperty(name='使用当前动画', default=True)
    open_editor: BoolProperty(name='打开 SC2 编辑器', default=True)
    use_32bit: BoolProperty(name='使用 32 位编辑器', default=False)

    @classmethod
    def poll(cls, context):
        return context.mode in ('OBJECT', 'POSE') and editor_preview.has_last_preview(context)

    def execute(self, context):
        try:
            executable = editor_preview.executable(context, self.use_32bit) if self.open_editor else None
            result = editor_preview.prepare_add(context, self.scope, self.active_animation)
        except Exception as error:
            self.report({'ERROR'}, str(error)); return {'CANCELLED'}
        if executable:
            try:
                if editor_preview.launch(result['cutscene'], executable) is None:
                    _report_bundle(self, result, '已更新上次预览，请在 SC2 编辑器中执行“从磁盘重新读取场景”：' + result['cutscene'])
                    return {'FINISHED'}
            except OSError as error:
                self.report({'WARNING'}, '追加预览文件已生成，编辑器启动失败：' + str(error))
                return {'FINISHED'}
        _report_bundle(self, result, f'预览已更新，共 {len(result["assets"])} 个模型：{result["cutscene"]}')
        return {'FINISHED'}


class SC2M3_OT_preview_folder(bpy.types.Operator):
    bl_idname = 'sc2_m3.preview_folder'
    bl_label = '打开上次预览目录'
    @classmethod
    def poll(cls, context):
        return editor_preview.has_last_preview(context)
    def execute(self, context):
        return bpy.ops.wm.path_open(filepath=str(Path(context.scene[editor_preview.LAST_PROP]).parent))


class SC2M3_PT_editor_preview(bpy.types.Panel):
    bl_label = 'SC2 引擎预览'
    bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'SC2 M3'
    bl_parent_id = 'SC2M3_PT_sidebar'; bl_order = 20

    @classmethod
    def poll(cls, context):
        from . import ui
        return ui._model_object(context) is not None and ui._tab_visible(context, 'EXPORT')

    def draw(self, context):
        layout = self.layout

        def scope_enabled(scope):
            if context.mode not in ('OBJECT', 'POSE'):
                return False
            try:
                editor_preview.models(context, scope)
                return True
            except ValueError:
                return False

        layout.prop(context.scene, 'sc2_m3_preview_clearance')
        primary = layout.row()
        primary.scale_y = 1.15
        primary.enabled = scope_enabled('CURRENT')
        primary.operator_context = 'INVOKE_DEFAULT'
        primary.operator('sc2_m3.editor_preview', text='预览当前完整模型…', icon='PLAY').scope = 'CURRENT'

        row = layout.row(align=True)
        for scope, text in (('SELECTED', '预览选中…'), ('SCENE', '预览全场景…')):
            sub = row.row(align=True); sub.enabled = scope_enabled(scope); sub.operator_context = 'INVOKE_DEFAULT'
            sub.operator('sc2_m3.editor_preview', text=text).scope = scope

        has_last = editor_preview.has_last_preview(context)
        add_box = layout.box()
        add_box.label(text='追加到上次预览 (Preview Add)', icon='ADD')
        arow = add_box.row(align=True)
        for scope, text in (('CURRENT', '追加当前'), ('SELECTED', '追加选中')):
            sub = arow.row(align=True); sub.enabled = has_last and scope_enabled(scope)
            sub.operator_context = 'INVOKE_DEFAULT'
            sub.operator('sc2_m3.editor_preview_add', text=text).scope = scope
        add_box.operator('sc2_m3.preview_folder', icon='FILE_FOLDER')

        prefs = addon_preferences(context)
        if prefs is not None:
            pbox = layout.box()
            pbox.use_property_split = True
            pbox.use_property_decorate = False
            pbox.prop(prefs, 'editor_executable', text='编辑器路径')
        layout.label(text='刷新请在编辑器重开生成的 Cutscene', icon='INFO')


CLASSES = (SC2M3_OT_editor_preview, SC2M3_OT_editor_preview_add, SC2M3_OT_preview_folder, SC2M3_PT_editor_preview)
