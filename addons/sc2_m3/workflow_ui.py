"""Focused Art Tools workspaces; context-specific node edits stay together."""
import bpy
from . import menus,authoring_ui


def preview_pair(layout,operator,label,enabled=True):
    row=layout.row(align=True);row.enabled=enabled
    row.operator(operator,text=label,icon='PLAY')
    row.operator(operator,text='',icon='X').disable=True


def draw_physics(layout,context):
    menus.draw_create(layout,context,'physics',compact=True)
    preview_pair(layout,'sc2_m3.physics_preview','构建 / 烘焙物理预览')
    box=layout.box()
    box.label(text='选中刚体或关节即可在顶部「当前节点」编辑形状与绑定',icon='INFO')


def draw_behaviors(layout,context):
    arm=menus.model(context)
    if arm is not None:
        summary=arm.get('sc2_m3_behaviors') or ''
        if summary:
            info=layout.box()
            info.label(text='模型行为摘要',icon='CONSTRAINT')
            info.label(text=summary)
    box=layout.box()
    box.label(text='新建行为节点',icon='ADD')
    menus.draw_create(box,context,'behaviors',compact=True)
    tbox=layout.box()
    tbox.label(text='炮塔与 LookAt',icon='CONSTRAINT_BONE')
    tbox.operator('sc2_m3.turret_part',text='编辑炮塔行为与部件…',icon='PREFERENCES')
    if arm is not None:
        from .blender import behaviour_rig
        configured = behaviour_rig.configured(arm)
        if configured:
            col = tbox.column(align=True)
            for bname, spec in configured.items():
                row = col.row(align=True)
                op = row.operator('sc2_m3.turret_part', text=f"{bname} ({len(spec.get('bones',()))} 骨)")
                op.behavior = bname
                sel = row.operator('sc2_m3.select_behavior_bones', text='', icon='RESTRICT_SELECT_OFF')
                sel.behavior = bname
    row=tbox.row(align=True)
    row.operator('sc2_m3.setup_turret',text='搭建瞄准…')
    row.operator('sc2_m3.setup_lookat',text='搭建 LookAt…')
    preview_pair(tbox,'sc2_m3.turret_preview','炮塔目标预览')
    preview_pair(layout,'sc2_m3.behavior_preview','Billboard / IK 预览')


def draw_cameras(layout,context):
    cbox=layout.box()
    cbox.label(text='相机',icon='CAMERA_DATA')
    row=cbox.row(align=True)
    row.operator('sc2_m3.add_camera',text='自由相机…',icon='ADD').create_target=False
    row.operator('sc2_m3.add_camera',text='目标相机…',icon='ADD').create_target=True
    lbox=layout.box()
    lbox.label(text='灯光',icon='LIGHT')
    row=lbox.row(align=True)
    row.operator('sc2_m3.add_light',text='全向光…').shape='OMNI'
    row.operator('sc2_m3.add_light',text='聚光灯…').shape='SPOT'
    row.operator('sc2_m3.add_light',text='方向光…').shape='DIRECTIONAL'
    arm=menus.model(context)
    preview_pair(layout,'sc2_m3.node_preview','同步灯光 / 相机 / 投影预览')
    if arm and arm.get('sc2_m3_node_preview_error'):
        layout.label(text=arm['sc2_m3_node_preview_error'],icon='ERROR')


def draw_helpers(layout,context):
    vbox=layout.box();vbox.label(text='命中 / 附着体积',icon='CUBE')
    authoring_ui.draw_volume(vbox,context)
    box=layout.box();box.label(text='动画事件 (sdev)',icon='EVENT_A')
    row=box.row(align=True)
    row.operator('sc2_m3.add_event',text='新增…',icon='ADD')
    row.operator('sc2_m3.events_from_file',text='文本导入…',icon='IMPORT')
    if context.object and context.object.get('sc2_m3_node')=='event':
        krow=box.row(align=True)
        krow.operator('sc2_m3.event_keys',text='<').action='PREV'
        krow.operator('sc2_m3.event_keys',text='+ Key').action='ADD'
        krow.operator('sc2_m3.event_keys',text='- Key').action='REMOVE'
        krow.operator('sc2_m3.event_keys',text='>').action='NEXT'
        box.operator('sc2_m3.event_keys',text='更改事件类型…').action='CHANGE_TYPE'
    row=box.row(align=True)
    row.operator('sc2_m3.event_rename',text='改名…')
    row.operator('sc2_m3.event_delete',text='删除…')
    row.operator('sc2_m3.event_combine',text='合并重复')


class ModelPanel:
    bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='SC2 M3'
    bl_parent_id='SC2M3_PT_sidebar';bl_options={'DEFAULT_CLOSED'}
    ui_tab='NODES'
    @classmethod
    def poll(cls,context):
        from . import ui
        return menus.ready(context) and ui._tab_visible(context,cls.ui_tab)


class SC2M3_PT_physics(ModelPanel,bpy.types.Panel):
    bl_label='物理';bl_order=20;ui_tab='NODES'
    def draw(self,context):draw_physics(self.layout,context)
class SC2M3_PT_behaviors(ModelPanel,bpy.types.Panel):
    bl_label='行为（Behavior Editor）';bl_order=30;ui_tab='NODES'
    def draw(self,context):draw_behaviors(self.layout,context)
class SC2M3_PT_cameras(ModelPanel,bpy.types.Panel):
    bl_label='相机 / 灯光';bl_order=40;ui_tab='NODES'
    def draw(self,context):draw_cameras(self.layout,context)
class SC2M3_PT_helpers(ModelPanel,bpy.types.Panel):
    bl_label='命中体积 / 事件';bl_order=30;ui_tab='MODEL'
    def draw(self,context):draw_helpers(self.layout,context)
class SC2M3_PT_tools(ModelPanel,bpy.types.Panel):
    bl_label='工具 / 恢复';bl_order=30;ui_tab='EXPORT'
    @classmethod
    def poll(cls,context):
        from . import ui
        if menus.model(context) is None:return True
        return ui._tab_visible(context,'EXPORT')
    def draw(self,context):
        col=self.layout.column(align=True)
        col.operator('sc2_m3.recover_export',text='恢复中断的导出 / 提交…',icon='RECOVER_LAST')
        row=col.row(align=True)
        row.operator('sc2_m3.show_import_log',text='导入日志',icon='TEXT')
        row.operator('sc2_m3.menu_help',text='功能导航',icon='HELP')
        arm=menus.model(context)
        if arm:
            box=self.layout.box()
            box.alert=True
            box.label(text='危险操作',icon='ERROR')
            box.operator('sc2_m3.delete_model',text='删除整个模型…',icon='TRASH')


CLASSES=(SC2M3_PT_physics,SC2M3_PT_behaviors,SC2M3_PT_cameras,SC2M3_PT_helpers,SC2M3_PT_tools)
