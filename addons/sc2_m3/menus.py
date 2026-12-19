"""Art Tools task groups in the 3D View menu; each action retains Blender context."""
import bpy
from .blender import archive

GROUPS=(('export','导入 / 转换 / 导出'),('commit','提交'),('animations','动画'),
        ('materials','材质 / 贴图'),('physics','物理'),('behaviors','行为'),
        ('particles','粒子 / 丝带'),('cameras','相机 / 灯光'),('helpers','骨骼 / 辅助对象'),
        ('utilities','工具 / 恢复'),('display','显示'))
NODE_GROUPS={
    'particles':(('particle','粒子'),('ribbon','普通丝带'),('spline_ribbon','样条丝带'),('force','力场'),('projection','投影器')),
    'physics':(('physics','刚体（形状在节点参数中设置）'),('joint','关节')),
    'behaviors':(('billboard','公告板 Billboard'),('ik','IK 腿部行为'),('warp','顶点扭曲 Warp'),('shadow_box','阴影盒 ShadowBox')),
}


def model(context):
    from .ui import _model_object
    return _model_object(context)


def ready(context):
    arm=model(context)
    return arm is not None and archive.has_source(arm) and context.mode in ('OBJECT','POSE')


def command(layout,identifier,text,enabled=True,**properties):
    row=layout.row();row.enabled=bool(enabled);row.operator_context='INVOKE_DEFAULT'
    op=row.operator(identifier,text=text)
    for name,value in properties.items():setattr(op,name,value)
    return op


def panel(layout,name,text,enabled=True):
    return command(layout,'sc2_m3.open_panel',text,enabled,name=name)


def draw_create(layout,context,category,compact=False):
    items=NODE_GROUPS[category]
    if compact and len(items)==2:
        row=layout.row(align=True);row.enabled=ready(context);row.operator_context='INVOKE_DEFAULT'
        for kind,label in items:
            row.operator('sc2_m3.add_node',text='新建 '+label.split('（')[0],icon='ADD').kind=kind
        return
    if compact and len(items)==4:
        col=layout.column(align=True);col.enabled=ready(context);col.operator_context='INVOKE_DEFAULT'
        for pair in (items[:2],items[2:]):
            row=col.row(align=True)
            for kind,label in pair:
                row.operator('sc2_m3.add_node',text=label.split(' ')[0],icon='ADD').kind=kind
        return
    for kind,label in items:
        command(layout,'sc2_m3.add_node','新建 '+label,ready(context),kind=kind)


def draw_category(layout,context,category):
    arm=model(context);valid=ready(context);object_mode=context.mode in ('OBJECT','POSE')
    if category=='export':
        layout.label(text='导入与转换',icon='IMPORT')
        command(layout,'sc2_m3.import','导入 M3…',context.mode=='OBJECT')
        command(layout,'sc2_m3.convert_to_m3','转换选中模型为 M3…',context.mode=='OBJECT' and bool(context.selected_objects))
        command(layout,'sc2_m3.batch_convert','按选中模型组批量转换…',context.mode=='OBJECT' and bool(context.selected_objects))
        layout.separator()
        layout.label(text='导出与校验',icon='EXPORT')
        command(layout,'sc2_m3.export','导出当前模型…',valid)
        command(layout,'sc2_m3.export_model_only','仅导出模型（无动画）…',valid)
        command(layout,'sc2_m3.export_m3a','导出动画 M3A…',valid)
        command(layout,'sc2_m3.export_multianim','多文件导出动画 (MultiAnim)…',valid)
        command(layout,'sc2_m3.export_variants','导出多个模型 / 悬崖组…',valid)
        command(layout,'sc2_m3.check_object_names','检查 Objects / 悬崖命名…',object_mode)
        for kind,label in (('lights','灯光'),('particles','粒子 / 丝带')):
            command(layout,'sc2_m3.export_split','拆分导出 '+label+'…',valid,kind=kind)
        layout.separator()
        command(layout,'sc2_m3.export_options','导出 / DDS / 提交设置…')
        command(layout,'sc2_m3.live_update','自动重新导出（Live Update）',valid)
        layout.separator()
        layout.label(text='SC2 引擎预览',icon='PLAY')
        command(layout,'sc2_m3.editor_preview','SC2 引擎预览当前完整模型…',valid,scope='CURRENT')
        from .blender import editor_preview
        try:has_preview_selection=bool(editor_preview.models(context,'SELECTED'))
        except ValueError:has_preview_selection=False
        command(layout,'sc2_m3.editor_preview','SC2 引擎预览选中的完整模型…',object_mode and has_preview_selection,scope='SELECTED')
        has_last=editor_preview.has_last_preview(context)
        command(layout,'sc2_m3.editor_preview_add','追加预览当前模型 (Preview Add)',valid and has_last,scope='CURRENT')
        panel(layout,'SC2M3_PT_editor_preview','打开引擎预览面板…')
    elif category=='commit':
        has_commit=bool(context.scene.get('sc2_m3_commit_path','').strip())
        command(layout,'sc2_m3.export_options','设置提交目录与依赖…')
        layout.label(text='Commit 强制制作 DDS + Mopaq 路径 + 关闭缓存')
        command(layout,'sc2_m3.commit','直接提交当前模型 (Commit)',valid and has_commit,scope='CURRENT')
        command(layout,'sc2_m3.commit','直接提交选中模型 (Commit Selected)',object_mode and has_commit,scope='SELECTED')
        command(layout,'sc2_m3.export','导出当前模型并按设置提交…',valid and has_commit)
        command(layout,'sc2_m3.recover_export','恢复中断的导出 / 提交…')
    elif category=='animations':
        panel(layout,'SC2M3_PT_animation','动画属性（Anim Props）…',valid)
        command(layout,'sc2_m3.parameter_clip','新建片段…',valid)
        action=arm.animation_data.action if arm and arm.animation_data else None
        for operation,label in (('COPY','复制片段…'),('REMOVE','删除片段定义…')):
            command(layout,'sc2_m3.clip_manage',label,valid and action is not None,operation=operation)
        command(layout,'sc2_m3.clip_rename','重命名片段…',valid and action is not None)
        command(layout,'sc2_m3.animation_set','动画集合…',valid)
        command(layout,'sc2_m3.trackset_members','轨道集成员…',valid)
        command(layout,'sc2_m3.animation_name_check','检查动画名称',valid)
    elif category=='materials':
        from .ui import _panel_meshes
        has_mesh=bool(_panel_meshes(context))
        panel(layout,'SC2M3_PT_materials','材质参数与图层…',has_mesh)
        command(layout,'sc2_m3.material_bake','烘焙 PBR 为 M3 材质…',has_mesh and object_mode)
        command(layout,'sc2_m3.creep_material','设置 SC2 Creep 材质…',valid)
        command(layout,'sc2_m3.special_material','设置 SC2 特殊材质（Displacement/Terrain/Volume/Composite 等）…',valid)
        command(layout,'sc2_m3.material_preview','同步材质预览',valid)
        command(layout,'sc2_m3.viewer_materials','DDS 查看器风格预览',valid)
        panel(layout,'SC2M3_PT_textures','贴图搜索 / 重绑定 / CASC…',valid)
    elif category in NODE_GROUPS:
        draw_create(layout,context,category);layout.separator()
        target={'particles':'SC2M3_PT_effects','physics':'SC2M3_PT_physics','behaviors':'SC2M3_PT_behaviors'}[category]
        panel(layout,target,'编辑与 Blender 预览…',valid)
    elif category=='cameras':
        command(layout,'sc2_m3.add_camera','新建自由相机…',valid,create_target=False)
        command(layout,'sc2_m3.add_camera','新建目标相机 (Target Camera)…',valid,create_target=True)
        command(layout,'sc2_m3.camera_target','为选中相机设置目标…',valid and bool(context.object and context.object.type=='CAMERA'))
        layout.separator()
        command(layout,'sc2_m3.add_light','新建全向光 (Omni)…',valid,shape='OMNI')
        command(layout,'sc2_m3.add_light','新建聚光灯 (Spot)…',valid,shape='SPOT')
        command(layout,'sc2_m3.add_light','新建方向光 (Directional)…',valid,shape='DIRECTIONAL')
        panel(layout,'SC2M3_PT_cameras','相机 / 灯光 / 投影预览…',valid)
    elif category=='helpers':
        panel(layout,'SC2M3_PT_rig','骨骼与附加点…',arm is not None and object_mode)
        panel(layout,'SC2M3_PT_helpers','命中体积 / 事件…',valid)
        command(layout,'sc2_m3.add_event','新建事件…',valid)
        command(layout,'sc2_m3.attachment_add','新建附加点…',valid)
        command(layout,'sc2_m3.attachment_add_at_cursor','在 3D 游标处新建附加点…',valid)
        command(layout,'sc2_m3.volume_add','新建命中 / 附着体积…',valid)
    elif category=='utilities':
        command(layout,'sc2_m3.recover_export','恢复中断的导出…')
        command(layout,'sc2_m3.show_import_log','查看导入日志…',arm is not None)
        panel(layout,'SC2M3_PT_overview','模型信息…',arm is not None)
        panel(layout,'SC2M3_PT_tools','维护与删除…')
    elif category=='display':
        if getattr(context, 'scene', None) is not None and hasattr(context.scene, 'sc2_m3_show_attachment_overlay'):
            layout.prop(context.scene, 'sc2_m3_show_attachment_overlay', text='选中附加点名称与位置标注')
        if arm:
            for field,label in (('attachments','附加点'),('effects','特效辅助对象'),('hittests','命中体积'),
                                ('volumes','附着体积'),('lights','灯光'),('cameras','相机')):
                layout.prop(arm,'sc2_m3_show_'+field,text=label)
        else:layout.label(text='选中模型后可调整辅助对象显示')


class SC2M3_MT_root(bpy.types.Menu):
    bl_label='SC2 M3'
    def draw(self,context):
        for key,label in GROUPS:self.layout.menu('SC2M3_MT_'+key,text=label)
        self.layout.separator();self.layout.operator('sc2_m3.menu_help',text='功能位置与限制…',icon='HELP')


class CategoryMenu:
    def draw(self,context):draw_category(self.layout,context,self.category)


class SC2M3_MT_export(CategoryMenu,bpy.types.Menu):
    bl_label='导入 / 转换 / 导出';category='export'
class SC2M3_MT_commit(CategoryMenu,bpy.types.Menu):
    bl_label='提交';category='commit'
class SC2M3_MT_animations(CategoryMenu,bpy.types.Menu):
    bl_label='动画';category='animations'
class SC2M3_MT_materials(CategoryMenu,bpy.types.Menu):
    bl_label='材质 / 贴图';category='materials'
class SC2M3_MT_physics(CategoryMenu,bpy.types.Menu):
    bl_label='物理';category='physics'
class SC2M3_MT_behaviors(CategoryMenu,bpy.types.Menu):
    bl_label='行为';category='behaviors'
class SC2M3_MT_particles(CategoryMenu,bpy.types.Menu):
    bl_label='粒子 / 丝带';category='particles'
class SC2M3_MT_cameras(CategoryMenu,bpy.types.Menu):
    bl_label='相机 / 灯光';category='cameras'
class SC2M3_MT_helpers(CategoryMenu,bpy.types.Menu):
    bl_label='骨骼 / 辅助对象';category='helpers'
class SC2M3_MT_utilities(CategoryMenu,bpy.types.Menu):
    bl_label='工具 / 恢复';category='utilities'
class SC2M3_MT_display(CategoryMenu,bpy.types.Menu):
    bl_label='显示';category='display'


class SC2M3_OT_menu_help(bpy.types.Operator):
    bl_idname='sc2_m3.menu_help';bl_label='SC2 M3 功能导航'
    def invoke(self,context,event):return context.window_manager.invoke_props_dialog(self,width=540)
    def draw(self,context):
        for line in ('N 侧栏按 5 个工作区组织：模型 / 材质 / 动画 / 节点 / 输出。',
                     '选中任意 SC2 节点（粒子/刚体/关节/灯光/相机/事件）时，顶部自动弹出检视器。',
                     '顶部 SC2 M3 菜单保留原版 Art Tools 11 项工作流分组，随时直达各面板。',
                     '提交通过导出设置中的目录自动完成；Live Update 可在改动后自动重导。',
                     'SC2 引擎预览位于「输出」页，生成 Cutscene 并打开编辑器（暂不支持 IPC 热更新）。',
                     '导入日志、恢复中断导出、删除模型位于「输出 → 工具 / 恢复」。'):
            self.layout.label(text=line)
    def execute(self,context):return {'FINISHED'}


CLASSES=(SC2M3_OT_menu_help,SC2M3_MT_export,SC2M3_MT_commit,SC2M3_MT_animations,SC2M3_MT_materials,
         SC2M3_MT_physics,SC2M3_MT_behaviors,SC2M3_MT_particles,SC2M3_MT_cameras,
         SC2M3_MT_helpers,SC2M3_MT_utilities,SC2M3_MT_display,SC2M3_MT_root)


def draw_header(self,context):self.layout.menu('SC2M3_MT_root')


def register():
    for cls in CLASSES:bpy.utils.register_class(cls)
    bpy.types.VIEW3D_MT_editor_menus.append(draw_header)


def unregister():
    bpy.types.VIEW3D_MT_editor_menus.remove(draw_header)
    for cls in reversed(CLASSES):bpy.utils.unregister_class(cls)
