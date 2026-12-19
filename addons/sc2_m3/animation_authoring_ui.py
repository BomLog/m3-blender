"""Track-set membership and parameter keyframe authoring controls."""
import bpy
from bpy.props import StringProperty, BoolProperty, IntProperty, EnumProperty, CollectionProperty, PointerProperty
from .blender import animations, track_sets, parameter_animation as params
from .authoring_ui import model
_ENUM_CACHE={}


def draw_name_check(layout,name):
    from .core import animation_names
    for issue in animation_names.check(name):
        layout.label(text=issue.message,icon='ERROR' if issue.code in ('syntax','forbidden') else 'INFO')


class SC2M3_OT_animation_name_check(bpy.types.Operator):
    bl_idname='sc2_m3.animation_name_check'
    bl_label='检查动画名称'
    bl_description='按 Art Tools 文档检查本模型片段名称；只报告，不改名或删除动画'
    def execute(self,context):
        from .core import animation_names
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        findings=animation_names.audit(animations.clip_names(arm))
        for name,issues in findings.items():
            for issue in issues:self.report({'WARNING'},name+'：'+issue.message)
        self.report({'INFO'},f'名称检查完成：{len(findings)} 个片段有提示（依据 Art Tools 文档）')
        return {'FINISHED'}


class SC2M3_ParameterSelection(bpy.types.PropertyGroup):
    label: StringProperty()
    selected: BoolProperty()


class SC2M3_ParameterTarget(bpy.types.PropertyGroup):
    object: PointerProperty(type=bpy.types.Object)
    material: PointerProperty(type=bpy.types.Material)


class SC2M3_BoneChannelSelection(bpy.types.PropertyGroup):
    location: BoolProperty(name='位置')
    rotation: BoolProperty(name='旋转')
    scale: BoolProperty(name='缩放')


class SC2M3_UL_bone_channels(bpy.types.UIList):
    def draw_item(self,context,layout,data,item,icon,active_data,active_propname,index):
        row=layout.row(align=True)
        row.label(text=item.name,icon='BONE_DATA')
        for field in track_sets.COMPONENTS:row.prop(item,field)


class SC2M3_OT_trackset_members(bpy.types.Operator):
    bl_idname='sc2_m3.trackset_members'
    bl_label='编辑轨道集成员'
    bl_options={'REGISTER','UNDO'}
    clip: StringProperty(name='动画片段')
    name: StringProperty(name='轨道集名称',default='UpperBody')
    bones: StringProperty(name='骨骼（逗号分隔）')
    anim_ids: StringProperty(name='其他通道 ID（逗号分隔）')
    concurrent: BoolProperty(name='并行播放',default=True)
    priority: IntProperty(name='优先级',default=1,min=0,max=65535)
    remove: BoolProperty(name='移除该轨道集（轨道归入其余组）')
    channels: CollectionProperty(type=SC2M3_ParameterSelection)
    bone_channels: CollectionProperty(type=SC2M3_BoneChannelSelection)
    bone_index: IntProperty(options={'HIDDEN'})
    export_default: BoolProperty(name='导出未分配的默认轨道',default=True)
    def invoke(self,context,event):
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        action=arm.animation_data.action if arm.animation_data else None
        if not self.clip and action:self.clip=action.get(animations.CLIP_PROP,action.name)
        self.load_members(arm)
        return context.window_manager.invoke_props_dialog(self,width=650)

    def load_members(self,arm):
        rule=track_sets.membership(arm,self.clip,self.name)
        self.channels.clear()
        for prop,spec in params.bindings(arm).items():
            item=self.channels.add();item.name=prop;item.label=params.label(arm,spec)
            item.selected=prop in (rule or {}).get('parameters',())
        import json
        self.export_default=json.loads(arm.get(track_sets.DEFAULT_PROP,'{}')).get(self.clip,True)
        selected={}
        if rule and not rule.get('removed'):
            selected={bone:set(fields) for bone,fields in rule.get('bone_channels',{}).items()}
            selected.update({bone:set(track_sets.COMPONENTS) for bone in rule['bones']})
            self.anim_ids=', '.join(map(str,rule['anim_ids']))
            self.concurrent=rule['concurrent'];self.priority=rule['priority']
        else:
            selected={bone:set(track_sets.COMPONENTS) for bone in
                      ([n.strip() for n in self.bones.split(',') if n.strip()] or
                       [b.name for b in arm.data.bones if b.select])}
        self.bones=''
        self.bone_channels.clear()
        for bone in arm.data.bones:
            item=self.bone_channels.add();item.name=bone.name
            for field in track_sets.COMPONENTS:setattr(item,field,field in selected.get(bone.name,()))

    def draw(self,context):
        for key in ('clip','name','concurrent','priority','remove','export_default'):
            self.layout.prop(self,key)
        self.layout.label(text='骨骼通道（列表可搜索；没有关键帧的通道不会生成轨道）')
        self.layout.template_list('SC2M3_UL_bone_channels','',self,'bone_channels',self,'bone_index',rows=8)
        self.layout.prop(self,'anim_ids')
        for item in self.channels:self.layout.prop(item,'selected',text=item.label)
    def execute(self,context):
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        try:
            if self.remove:track_sets.remove(arm,self.clip,self.name)
            else:track_sets.configure(arm,self.clip,self.name,
                bones=[n.strip() for n in self.bones.split(',') if n.strip()],
                anim_ids=[int(n.strip(),0) for n in self.anim_ids.split(',') if n.strip()],
                concurrent=self.concurrent,priority=self.priority,
                parameters=[item.name for item in self.channels if item.selected],
                bone_channels={item.name:[field for field in track_sets.COMPONENTS if getattr(item,field)]
                               for item in self.bone_channels})
            track_sets.set_export_default(arm,self.clip,self.export_default)
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


def parameter_fields(self,context):
    from .core.schema import structures
    from .blender import nodes, special_materials
    if self.target=='MATERIAL':
        entry=structures['LAYR'].get_version(26).instance()
    elif self.target=='MATERIAL_PROP':
        mat=bpy.data.materials.get(self.material)
        kind=special_materials.kind_of(mat) if mat else None
        if kind=='composite':
            entry=structures['CMS_'].get_version(0).instance()
        else:
            tag,ver=params.MATERIAL_STRUCT_MAP.get(kind,('MAT_',20))
            entry=structures[tag].get_version(ver).instance()
    else:
        kind=params.node_kind(context.object) if context.object else None
        if kind is None:return [('','先选择特效、灯光或相机节点','')]
        entry=structures[params.NODE_TAGS[kind]].get_version(nodes.SECTION_VERSION[kind]).instance()
    labels={'emit_rate':'发射率','emit_speed':'发射速度','lifespan':'寿命','size':'大小',
        'color_init':'开始颜色','color_mid':'中间颜色','color_end':'结束颜色',
        'color_value':'图层颜色','color_brightness':'图层 Alpha',
        'color_multiply':'颜色倍增','color_add':'颜色加算','uv_offset':'UV 偏移',
        'uv_tiling':'UV 平铺','uv_angle':'UV 旋转','uv_flipbook_frame':'翻页帧',
        'parallax_height':'视差高度','strength_factor':'置换强度','alpha_factor':'合成子层不透明度',
        'density':'体积密度','near_plane':'近裁剪面','falloff':'衰减距离',
        'scroll_rate':'噪波滚动速度','translation':'噪波偏移','scale':'噪波缩放','rotation':'噪波旋转',
        'intensity':'灯光强度','color':'颜色','field_of_view':'视场角'}
    key=(entry.desc.history.name,entry.desc.version)
    if key in _ENUM_CACHE:return _ENUM_CACHE[key]
    items=[(field,labels.get(field,field),field) for field in entry.desc.fields
            if getattr(getattr(entry,field),'desc',None) and
            getattr(entry,field).desc.history.name in params.KINDS]
    _ENUM_CACHE[key]=items or [('','该材质没有可动画属性','')]
    return _ENUM_CACHE[key]


class SC2M3_OT_parameter_bind(bpy.types.Operator):
    bl_idname='sc2_m3.parameter_bind'
    bl_label='添加材质 / 特效动画通道'
    bl_options={'REGISTER','UNDO'}
    target: EnumProperty(name='目标',items=[
        ('NODE','选中节点',''),('MATERIAL','材质图层',''),('MATERIAL_PROP','材质自身属性（含特殊材质）','')])
    material: StringProperty(name='材质')
    slot: EnumProperty(name='图层',items=[(s,s,'') for s in params.material_authoring.SLOTS])
    section_index: IntProperty(name='合成子层序号（仅 Composite）',default=0,min=0)
    field: EnumProperty(name='动画参数',items=parameter_fields)
    def invoke(self,context,event):
        if context.object and context.object.active_material:self.material=context.object.active_material.name
        return context.window_manager.invoke_props_dialog(self,width=450)
    def draw(self,context):
        self.layout.prop(self,'target')
        if self.target in ('MATERIAL','MATERIAL_PROP'):
            self.layout.prop_search(self,'material',bpy.data,'materials')
            if self.target=='MATERIAL':
                self.layout.prop(self,'slot')
            else:
                from .blender import special_materials
                mat=bpy.data.materials.get(self.material)
                if mat and special_materials.kind_of(mat)=='composite':
                    self.layout.prop(self,'section_index')
        self.layout.prop(self,'field')
    def execute(self,context):
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        try:
            if self.target=='NODE':params.bind_node(arm,context.object,self.field)
            elif self.target=='MATERIAL_PROP':
                material=bpy.data.materials.get(self.material)
                if material is None:raise ValueError('请选择材质')
                params.bind_material_property(arm,material,self.field,section_index=self.section_index)
            else:
                material=bpy.data.materials.get(self.material)
                if material is None:raise ValueError('请选择材质')
                params.bind_material(arm,material,self.slot,self.field)
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_parameter_key(bpy.types.Operator):
    bl_idname='sc2_m3.parameter_key'
    bl_label='参数关键帧'
    bl_options={'REGISTER','UNDO'}
    property: StringProperty()
    remove: BoolProperty(default=False)
    def execute(self,context):
        arm=model(context)
        if arm is None or self.property not in params.bindings(arm):return {'CANCELLED'}
        if self.remove:
            params.unbind(arm,self.property)
        else:
            if not arm.animation_data or not arm.animation_data.action:
                self.report({'ERROR'},'先选择或新建动画片段');return {'CANCELLED'}
            arm.keyframe_insert(data_path=f'["{self.property}"]',frame=context.scene.frame_current)
        return {'FINISHED'}


class SC2M3_OT_animation_set(bpy.types.Operator):
    bl_idname='sc2_m3.animation_set'
    bl_label='动画集合与时间轴'
    bl_options={'REGISTER','UNDO'}
    operation: EnumProperty(name='操作',items=[(a,b,'') for a,b in (
        ('CREATE','新建集合'),('SELECT','选择集合'),('REMOVE','删除当前集合'),('INVERT','反选导出片段'),
        ('TOGGLE','切换片段导出'),('RANGE','采用时间轴范围'),('TIMELINE','切换时间轴同步'),('SORT','切换时间排序'))])
    name: StringProperty(name='新集合名称')
    clip: StringProperty()
    def set_items(self,context):
        from .blender import animation_sets as sets
        arm=model(context)
        return [(name,name,'') for name in [sets.DEFAULT]+list(sets.groups(arm) if arm else {})]
    selected: EnumProperty(name='集合',items=set_items)
    def invoke(self,context,event):
        if self.operation in ('CREATE','SELECT'):
            return context.window_manager.invoke_props_dialog(self,width=400)
        return self.execute(context)
    def draw(self,context):
        self.layout.prop(self,'operation')
        if self.operation=='CREATE':self.layout.prop(self,'name')
        elif self.operation=='SELECT':self.layout.prop(self,'selected')
    def execute(self,context):
        from .blender import animation_sets as sets
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        try:
            if self.operation=='CREATE':sets.create(arm,self.name)
            elif self.operation=='SELECT':sets.select(arm,self.selected)
            elif self.operation=='REMOVE':sets.remove(arm,sets.active(arm))
            elif self.operation=='INVERT':sets.invert(arm)
            elif self.operation=='TOGGLE':sets.toggle(arm,self.clip)
            elif self.operation=='RANGE':sets.adopt_range(context.scene,arm)
            elif self.operation=='TIMELINE':
                arm[sets.TIMELINE]=not arm.get(sets.TIMELINE,False)
                if arm.animation_data and arm.animation_data.action:sets.update_timeline(context.scene,arm,arm.animation_data.action)
            elif self.operation=='SORT':arm[sets.SORT]=not arm.get(sets.SORT,False)
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_clip_rename(bpy.types.Operator):
    bl_idname='sc2_m3.clip_rename'
    bl_label='重命名动画片段'
    bl_description='同步更新轨道集、特效动作和事件的片段归属'
    bl_options={'REGISTER','UNDO'}
    clip: StringProperty(name='原片段名')
    name: StringProperty(name='新片段名')

    def invoke(self,context,event):
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        action=arm.animation_data.action if arm.animation_data else None
        if not self.clip and action:self.clip=action.get(animations.CLIP_PROP,action.name)
        self.name=self.clip
        return context.window_manager.invoke_props_dialog(self,width=420)

    def draw(self,context):
        self.layout.prop(self,'clip');self.layout.prop(self,'name')
        draw_name_check(self.layout,self.name)

    def execute(self,context):
        from .blender import clip_edit
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        try:clip_edit.rename(arm,self.clip,self.name)
        except ValueError as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        self.report({'INFO'},'片段已重命名，关联已同步')
        return {'FINISHED'}


class SC2M3_OT_clip_manage(bpy.types.Operator):
    bl_idname='sc2_m3.clip_manage'
    bl_label='管理动画片段'
    bl_options={'REGISTER','UNDO'}
    operation: EnumProperty(name='操作',items=[('COPY','复制片段',''),('REMOVE','删除片段定义','')])
    clip: StringProperty(name='片段')
    name: StringProperty(name='副本名称',default='Stand 01')
    def invoke(self,context,event):
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        action=arm.animation_data.action if arm.animation_data else None
        if action:self.clip=action.get(animations.CLIP_PROP,action.name)
        return context.window_manager.invoke_props_dialog(self,width=440)
    def draw(self,context):
        self.layout.prop(self,'operation');self.layout.prop(self,'clip')
        if self.operation=='COPY':
            self.layout.prop(self,'name');draw_name_check(self.layout,self.name)
        else:self.layout.label(text='移除片段与关联事件；保留 Blender Action 数据')
    def execute(self,context):
        from .blender import clip_lifecycle
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        try:
            if self.operation=='COPY':clip_lifecycle.duplicate(arm,self.clip,self.name)
            else:clip_lifecycle.remove(arm,self.clip)
        except ValueError as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


STANDARD_CLIP_PRESETS = (
    ('CUSTOM', '自定义名称', ''),
    ('Stand', 'Stand（待机）', ''),
    ('Walk', 'Walk（移动）', ''),
    ('Attack', 'Attack（攻击）', ''),
    ('Death', 'Death（死亡）', ''),
    ('Birth', 'Birth（出生/建造）', ''),
    ('Fidget', 'Fidget（待机小动作）', ''),
    ('Spell', 'Spell（施法）', ''),
    ('Morph', 'Morph（变形）', ''),
    ('Work', 'Work（工作/采集）', ''),
    ('GLStand', 'GLStand（全局待机循环）', ''),
    ('GLBirth', 'GLBirth（全局出生循环）', ''),
    ('GLDeath', 'GLDeath（全局死亡循环）', ''),
)


def _next_variant_name(arm, base):
    existing = set(animations.clip_names(arm)) if arm else set()
    if base not in existing:
        return base
    for n in range(1, 100):
        cand = f'{base} {n:02d}'
        if cand not in existing:
            return cand
    return base


def _update_clip_preset(self, context):
    if self.preset != 'CUSTOM':
        arm = model(context)
        self.name = _next_variant_name(arm, self.preset)
        if self.preset.startswith('GL'):
            self.global_loop = True


class SC2M3_OT_parameter_clip(bpy.types.Operator):
    bl_idname='sc2_m3.parameter_clip'
    bl_label='新建动画片段'
    bl_options={'REGISTER','UNDO'}
    preset: EnumProperty(name='标准动画名',items=STANDARD_CLIP_PRESETS,default='CUSTOM',update=_update_clip_preset)
    name: StringProperty(name='片段名',default='Stand')
    start: IntProperty(name='起始帧',default=0,min=0)
    end: IntProperty(name='结束帧',default=30,min=1)
    non_looping: BoolProperty(name='非循环（Non-Looping）',default=False)
    global_loop: BoolProperty(name='始终全局 / 模型创建时启动（Start On Creation）',default=False)
    def invoke(self,context,event):return context.window_manager.invoke_props_dialog(self,width=440)
    def draw(self,context):
        from .core import priority as core_priority
        self.layout.prop(self,'preset')
        for field in ('name','start','end','non_looping','global_loop'):self.layout.prop(self,field)
        val, pat = core_priority.explain(self.name)
        self.layout.label(text=f'默认优先级：{val}（匹配规则 {pat}）',icon='INFO')
        draw_name_check(self.layout,self.name)
    def execute(self,context):
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        if self.end<=self.start or not self.name:
            self.report({'ERROR'},'片段需要名称和有效帧范围');return {'CANCELLED'}
        from .blender import clip_lifecycle
        rate=context.scene.render.fps/context.scene.render.fps_base
        try:action=clip_lifecycle.create(arm,self.name,round(self.start/rate*1000),round(self.end/rate*1000))
        except ValueError as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        flags = (1 if self.non_looping else 0) | (2 if self.global_loop else 0)
        action[animations.FLAGS_PROP]=flags
        return {'FINISHED'}


class SC2M3_OT_goto_time_zero(bpy.types.Operator):
    """跳转到第 0 帧绑定姿态（Art Tools §17.1 Goto Time Zero）"""
    bl_idname='sc2_m3.goto_time_zero'
    bl_label='回到第 0 帧 (Goto Time Zero)'
    bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        scene = context.scene
        if scene.frame_start > 0:
            scene.frame_start = 0
        scene.frame_set(0)
        self.report({'INFO'},'已跳转到第 0 帧（绑定/基准帧）')
        return {'FINISHED'}


class SC2M3_OT_fuzzy_match_test(bpy.types.Operator):
    """按 SC2 Art Tools §49 模糊匹配规则测试当前模型的动画查询"""
    bl_idname='sc2_m3.fuzzy_match_test'
    bl_label='测试动画模糊匹配 (§49)'
    query: StringProperty(name='游戏请求动画名',default='Stand Cover Ready')
    def invoke(self,context,event):
        return context.window_manager.invoke_props_dialog(self,width=460)
    def draw(self,context):
        from .core import fuzzy_match
        arm = model(context)
        self.layout.prop(self,'query')
        if arm is not None:
            res = fuzzy_match.match(self.query, animations.clip_names(arm))
            if res['winners']:
                self.layout.label(text='最佳匹配：' + ' / '.join(res['winners']), icon='CHECKMARK')
                for item in res['ranked'][:5]:
                    extra = f"（多余标记：{', '.join(item['extra'])}）" if item['extra'] else ''
                    self.layout.label(text=f"  {item['name']} — 匹配 {len(item['matched'])}{extra}")
            else:
                self.layout.label(text='无匹配（首个必需标记在模型片段中不存在）', icon='ERROR')
    def execute(self,context):
        from .core import fuzzy_match
        arm = model(context)
        if arm is None:return {'CANCELLED'}
        res = fuzzy_match.match(self.query, animations.clip_names(arm))
        if res['winners']:
            self.report({'INFO'}, f"查询 {self.query!r} -> 最佳匹配：{' / '.join(res['winners'])}")
        else:
            self.report({'WARNING'}, f"查询 {self.query!r} -> 无匹配动画")
        return {'FINISHED'}


class SC2M3_OT_select_behavior_bones(bpy.types.Operator):
    """在视口中选中指定行为或轨道集关联的全部骨骼（Art Tools §18.10）"""
    bl_idname='sc2_m3.select_behavior_bones'
    bl_label='在视口选中关联骨骼'
    bl_options={'REGISTER','UNDO'}
    behavior: StringProperty(name='炮塔行为名',default='')
    def execute(self,context):
        from .blender import behaviour_rig
        arm = model(context)
        if arm is None:return {'CANCELLED'}
        names = []
        if self.behavior:
            spec = behaviour_rig.configured(arm).get(self.behavior, {})
            names = list(spec.get('bones', ()))
        else:
            for spec in behaviour_rig.configured(arm).values():
                names.extend(spec.get('bones', ()))
        names = [n for n in dict.fromkeys(names) if n in arm.data.bones]
        if not names:
            self.report({'WARNING'},'没有可选择的关联骨骼')
            return {'CANCELLED'}
        if arm.pose:
            for pb in arm.pose.bones:
                if hasattr(pb, 'select'):
                    pb.select = (pb.name in names)
        for b in arm.data.bones:
            if hasattr(b, 'select'):
                b.select = (b.name in names)
        if names:
            arm.data.bones.active = arm.data.bones[names[0]]
        self.report({'INFO'},f'已选中 {len(names)} 根关联骨骼')
        return {'FINISHED'}


def draw(layout,context,arm):
    if arm is None:return
    pbox=layout.box()
    header=pbox.row(align=True)
    header.label(text='参数动画',icon='KEYFRAME_HLT')
    header.operator('sc2_m3.parameter_bind',text='绑定…',icon='ADD')
    bindings=[(prop,spec) for prop,spec in params.bindings(arm).items() if prop in arm]
    if bindings:
        col=pbox.column(align=True)
        for prop,spec in bindings:
            row=col.row(align=True)
            row.prop(arm,f'["{prop}"]',text=params.label(arm,spec))
            op=row.operator('sc2_m3.parameter_key',text='',icon='KEY_HLT');op.property=prop
            op=row.operator('sc2_m3.parameter_key',text='',icon='X');op.property=prop;op.remove=True
    else:
        pbox.label(text='尚未绑定材质/特效参数通道',icon='INFO')

    tbox=layout.box()
    theader=tbox.row(align=True)
    theader.label(text='自定义轨道集',icon='NLA')
    theader.operator('sc2_m3.trackset_members',text='编辑…',icon='ADD')
    configured=track_sets.configured(arm)
    if configured:
        col=tbox.column(align=True)
        for clip,rules in configured.items():
            for name,rule in rules.items():
                row=col.row(align=True)
                op=row.operator('sc2_m3.trackset_members',text=f'{clip} / {name}')
                op.clip=clip;op.name=name
                count=len(set(rule.get('bones',())) | set(rule.get('bone_channels',{})))
                row.label(text='移除' if rule.get('removed') else f"{count} 骨 / {len(rule['anim_ids'])} 通道")


CLASSES=(SC2M3_ParameterSelection,SC2M3_ParameterTarget,SC2M3_BoneChannelSelection,SC2M3_UL_bone_channels,
         SC2M3_OT_trackset_members,SC2M3_OT_parameter_bind,
         SC2M3_OT_parameter_key,SC2M3_OT_parameter_clip,SC2M3_OT_goto_time_zero,SC2M3_OT_fuzzy_match_test,
         SC2M3_OT_select_behavior_bones,SC2M3_OT_clip_rename,SC2M3_OT_clip_manage,SC2M3_OT_animation_set,
         SC2M3_OT_animation_name_check)
