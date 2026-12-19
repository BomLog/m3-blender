"""List and edit each spline endpoint without replacing unrelated native data."""
import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty, FloatProperty, FloatVectorProperty
from .blender import spline_authoring as spline, spline_geometry


class SC2M3_OT_spline_parameter_bind(bpy.types.Operator):
    bl_idname = 'sc2_m3.spline_parameter_bind'
    bl_label = '添加控制点动画通道'
    bl_options = {'REGISTER','UNDO'}
    index: IntProperty(name='控制点索引',min=0)
    point: StringProperty(options={'HIDDEN'})
    target_name: StringProperty(options={'HIDDEN'})
    field: EnumProperty(name='参数',items=[
        ('velocity','速度 / 控制柄距离',''),('yaw','偏航',''),('pitch','俯仰',''),
        ('velocity_base_fac','起始速度系数','本段起点控制柄倍率：1 不变，0 收起'),
        ('velocity_end_fac','末端速度系数','本段终点控制柄倍率：1 不变，0 收起')])

    def invoke(self,context,event):
        self.target_name = context.object.name
        try:
            self.point = spline.point_token(context.object,self.index)
        except ValueError as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self,width=420)

    def draw(self,context):
        self.layout.label(text=f'控制点 {self.index+1}')
        self.layout.prop(self,'field')
        self.layout.label(text='绑定后在“动画”面板修改值、添加关键帧')

    def execute(self,context):
        from .blender import parameter_animation as params
        obj = bpy.data.objects.get(self.target_name) if self.target_name else context.object
        if not spline.supported(obj):return {'CANCELLED'}
        try:
            index = spline.point_index(obj,self.point) if self.point else self.index
            params.bind_spline(obj.parent,obj,index,self.field)
        except ValueError as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_spline_simulation(bpy.types.Operator):
    bl_idname = 'sc2_m3.spline_simulation'
    bl_label = '样条噪波、端点与渐变'
    bl_options = {'REGISTER', 'UNDO'}
    noise_amplitude: FloatProperty(name='噪波振幅', min=0.)
    noise_frequency: FloatProperty(name='噪波频率', min=0.)
    noise_cohesion: FloatProperty(name='噪波速度')
    noise_edge: FloatProperty(name='噪波完整强度位置', min=0., max=1.)
    gravity: FloatProperty(name='端点重力加速度')
    local_forces: IntProperty(name='局部力场通道掩码', min=0, max=65535)
    world_forces: IntProperty(name='世界力场通道掩码', min=0, max=65535)
    scale_anim_mid: FloatProperty(name='大小中点位置', default=.5, min=0., max=1.)
    color_anim_mid: FloatProperty(name='颜色中点位置', default=.5, min=0., max=1.)
    alpha_anim_mid: FloatProperty(name='透明度中点位置', default=.5, min=0., max=1.)

    def invoke(self, context, event):
        try:
            for key,value in spline.settings(context.object).items():
                setattr(self,key,value)
        except (ValueError, KeyError) as error:
            self.report({'ERROR'}, str(error)); return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self,width=530)

    def draw(self, context):
        for field in spline.SIMULATION_FIELDS:
            self.layout.prop(self, field)
        self.layout.label(text='Art Tools：样条不使用质量、阻力、碰撞、Hold 和平滑')
        self.layout.label(text='力场为实验模拟；文档未定义可靠行为且不建议使用')

    def execute(self, context):
        try:
            spline.set_settings(context.object,{key:getattr(self,key) for key in spline.SIMULATION_FIELDS})
        except ValueError as error:
            self.report({'ERROR'},str(error)); return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_ribbon_geometry(bpy.types.Operator):
    bl_idname='sc2_m3.ribbon_geometry'
    bl_label='普通丝带预览 / 烘焙'
    bl_options={'REGISTER','UNDO'}
    operation: EnumProperty(items=[('PREVIEW','刷新普通丝带',''),('CLEAR','清除预览',''),('BAKE','烘焙普通丝带','')])
    segments: IntProperty(name='几何采样数',default=128,min=2,max=2048)
    start: IntProperty(name='起始帧',default=0)
    end: IntProperty(name='结束帧',default=60)
    step: IntProperty(name='帧步长',default=1,min=1)

    def invoke(self,context,event):
        if self.operation=='CLEAR':return self.execute(context)
        arm=context.object if context.object.type=='ARMATURE' else context.object.parent
        if self.operation=='BAKE':self.start,self.end=spline_geometry.particle_bake._clip_frames(arm)
        return context.window_manager.invoke_props_dialog(self,width=420)

    def draw(self,context):
        self.layout.prop(self,'segments')
        if self.operation=='BAKE':
            for name in ('start','end','step'):self.layout.prop(self,name)

    def execute(self,context):
        from .blender import ribbon_geometry
        obj=context.object;arm=obj if obj and obj.type=='ARMATURE' else getattr(obj,'parent',None)
        if arm is None or arm.type!='ARMATURE':return {'CANCELLED'}
        try:
            if self.operation=='CLEAR':ribbon_geometry.clear(arm)
            elif self.operation=='PREVIEW':ribbon_geometry.preview(context,arm,self.segments)
            else:ribbon_geometry.bake(context,arm,self.start,self.end,self.step,self.segments)
        except (ValueError,RuntimeError) as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_spline_geometry(bpy.types.Operator):
    bl_idname = 'sc2_m3.spline_geometry'
    bl_label = '样条几何预览 / 烘焙'
    bl_options = {'REGISTER', 'UNDO'}
    operation: EnumProperty(items=[('PREVIEW', '刷新几何预览', ''),
        ('CLEAR', '清除预览', ''), ('BAKE', '烘焙样条网格', '')])
    segments: IntProperty(name='每段采样数', default=16, min=2, max=128)
    start: IntProperty(name='起始帧', default=0)
    end: IntProperty(name='结束帧', default=60)
    step: IntProperty(name='帧步长', default=1, min=1)

    def invoke(self, context, event):
        if self.operation == 'CLEAR':
            return self.execute(context)
        if self.operation == 'BAKE':
            self.start, self.end = spline_geometry.particle_bake._clip_frames(context.object.parent)
        return context.window_manager.invoke_props_dialog(self, width=480)

    def draw(self, context):
        self.layout.prop(self, 'segments')
        if self.operation == 'BAKE':
            for field in ('start', 'end', 'step'):
                self.layout.prop(self, field)
            self.layout.label(text='逐帧烘焙几何与 RGBA；贴图层动画尚未烘焙')
        self.layout.label(text='含噪波、端点重力；力场为实验模拟')
        self.layout.label(text='面向视图的平面使用创建时的观察位置')

    def execute(self, context):
        obj = context.object
        if not spline.supported(obj):
            return {'CANCELLED'}
        try:
            if self.operation == 'CLEAR':
                spline_geometry.clear_preview(obj.parent)
            elif self.operation == 'PREVIEW':
                spline_geometry.preview(context, obj.parent, self.segments)
            else:
                objects = spline_geometry.bake(context, obj.parent, self.start, self.end, self.step, self.segments)
                self.report({'INFO'}, f'已烘焙 {len(objects)} 个样条网格（几何近似）')
        except (ValueError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_spline_control(bpy.types.Operator):
    bl_idname = 'sc2_m3.spline_control'
    bl_label = '样条丝带控制点'
    bl_options = {'REGISTER', 'UNDO'}
    operation: EnumProperty(items=[('ADD', '新增控制点', ''), ('EDIT', '编辑控制点', ''),
        ('UP', '上移', ''), ('DOWN', '下移', ''), ('REMOVE', '删除控制点', '')])
    index: IntProperty(default=0, min=0)
    bone: StringProperty(name='绑定骨骼（留空跟随丝带）')
    offset: FloatVectorProperty(name='局部偏移', size=3, subtype='TRANSLATION')
    direction: FloatVectorProperty(name='局部发射方向', size=3, default=(0., 0., 1.))
    velocity: FloatProperty(name='速度 / 控制柄距离', default=4.)
    velocity_base_fac: FloatProperty(name='起始速度系数', default=1.)
    velocity_end_fac: FloatProperty(name='末端速度系数', default=1.)
    yaw: FloatProperty(name='偏航', subtype='ANGLE')
    pitch: FloatProperty(name='俯仰', subtype='ANGLE')
    yaw_var_shape: IntProperty(name='偏航叠加波形 0–5', default=0, min=0, max=5)
    yaw_var_amplitude: FloatProperty(name='偏航叠加振幅', default=0.)
    yaw_var_frequency: FloatProperty(name='偏航叠加频率', default=0.)
    pitch_var_shape: IntProperty(name='俯仰叠加波形 0–5', default=0, min=0, max=5)
    pitch_var_amplitude: FloatProperty(name='俯仰叠加振幅', default=0.)
    pitch_var_frequency: FloatProperty(name='俯仰叠加频率', default=0.)
    velocity_var_shape: IntProperty(name='速度叠加波形 0–5', default=0, min=0, max=5)
    velocity_var_amplitude: FloatProperty(name='速度叠加振幅', default=0.)
    velocity_var_frequency: FloatProperty(name='速度叠加频率', default=0.)

    def invoke(self, context, event):
        if self.operation not in ('ADD', 'EDIT'):
            return self.execute(context)
        try:
            items = spline.controls(context.object)
            if self.operation == 'EDIT':
                spline.check_index(items, self.index)
                for field in ('bone', 'offset', 'direction', *spline.ALL_SCALARS):
                    if field in items[self.index]:
                        setattr(self, field, items[self.index][field])
        except ValueError as error:
            self.report({'ERROR'}, str(error)); return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=500)

    def draw(self, context):
        self.layout.prop_search(self, 'bone', context.object.parent.data, 'bones')
        self.layout.label(text='偏移与方向使用 M3 骨骼局部坐标')
        for field in ('offset', 'direction', *spline.SCALARS):
            self.layout.prop(self, field)
        vbox = self.layout.box(); vbox.label(text='控制点叠加波形 (SRIB Overlays)')
        for prefix in ('yaw_var_', 'pitch_var_', 'velocity_var_'):
            row = vbox.row(align=True)
            row.prop(self, prefix + 'shape', text='波形')
            row.prop(self, prefix + 'amplitude', text='振幅')
            row.prop(self, prefix + 'frequency', text='频率')
        if 'sc2_m3_ribbon' in context.object:
            self.layout.label(text='原有参数动画保留；此处修改参数默认值')

    def execute(self, context):
        obj = context.object
        if not spline.supported(obj):
            return {'CANCELLED'}
        try:
            if self.operation in ('ADD', 'EDIT'):
                values = {field: getattr(self, field) for field in ('bone', *spline.ALL_SCALARS)}
                values.update(offset=tuple(self.offset), direction=tuple(self.direction))
                if self.operation == 'ADD':
                    spline.add(obj, **values)
                else:
                    spline.update(obj, self.index, **values)
            elif self.operation == 'REMOVE':
                spline.remove(obj, self.index)
            else:
                spline.move(obj, self.index, -1 if self.operation == 'UP' else 1)
        except ValueError as error:
            self.report({'ERROR'}, str(error)); return {'CANCELLED'}
        return {'FINISHED'}


def draw(layout, context):
    obj = context.object
    if not spline.supported(obj):
        return
    box = layout.box()
    box.label(text='样条丝带控制点', icon='CURVE_BEZCURVE')
    try:
        items = spline.controls(obj)
    except ValueError as error:
        box.label(text=str(error), icon='ERROR'); return
    for index, item in enumerate(items):
        row = box.row(align=True)
        op = row.operator('sc2_m3.spline_control', text=f"{index+1}. {item['bone'] or '跟随丝带'}")
        op.operation = 'EDIT'; op.index = index
        op = row.operator('sc2_m3.spline_parameter_bind',text='',icon='KEY_HLT')
        op.index = index
        for operation, icon, allowed in (('UP', 'TRIA_UP', index > 0),
                ('DOWN', 'TRIA_DOWN', index+1 < len(items)), ('REMOVE', 'X', len(items) > 1)):
            part = row.row(align=True); part.enabled = allowed
            op = part.operator('sc2_m3.spline_control', text='', icon=icon)
            op.operation = operation; op.index = index
    box.operator('sc2_m3.spline_control', text='新增样条控制点', icon='ADD').operation = 'ADD'
    box.operator('sc2_m3.spline_simulation', text='噪波、端点与渐变设置')
    row = box.row(align=True)
    row.operator('sc2_m3.spline_geometry', text='刷新几何预览').operation = 'PREVIEW'
    row.operator('sc2_m3.spline_geometry', text='清除预览').operation = 'CLEAR'
    box.operator('sc2_m3.spline_geometry', text='烘焙样条网格').operation = 'BAKE'
    box.label(text='参数与关键帧自动刷新；重开文件后需启用预览')
    if obj.parent and obj.parent.get('sc2_m3_spline_preview_error'):
        box.label(text=obj.parent['sc2_m3_spline_preview_error'],icon='ERROR')
    box.label(text='含噪波与重力；力场按文档列为实验支持')


CLASSES = (SC2M3_OT_ribbon_geometry, SC2M3_OT_spline_control, SC2M3_OT_spline_geometry, SC2M3_OT_spline_simulation,
           SC2M3_OT_spline_parameter_bind)
