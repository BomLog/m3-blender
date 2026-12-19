"""Editing controls for scene-authored M3 surfaces, nodes and helper volumes."""
import bpy
from bpy.props import (StringProperty, EnumProperty, IntProperty, FloatProperty,
                       FloatVectorProperty, BoolProperty)
from .blender import material_authoring, volume_authoring


def model(context):
    from .ui import _model_object
    return _model_object(context)


class SC2M3_OT_bone_remove(bpy.types.Operator):
    """删除未使用的叶骨骼，同步场景、归档与静止矩阵；保留原始归档备份"""
    bl_idname='sc2_m3.bone_remove'
    bl_label='删除未使用 M3 骨骼'
    bl_options={'REGISTER','UNDO'}
    name: StringProperty(name='骨骼')
    @classmethod
    def poll(cls,context):return model(context) is not None and context.mode in ('OBJECT','POSE')
    def invoke(self,context,event):
        bone=model(context).data.bones.active
        if bone:self.name=bone.name
        return context.window_manager.invoke_props_dialog(self,width=440)
    def draw(self,context):
        self.layout.prop_search(self,'name',model(context).data,'bones')
        self.layout.label(text='同时删除场景骨骼和源归档中的记录')
        self.layout.label(text='有子骨骼、顶点组、动画或绑定时会拒绝')
    def execute(self,context):
        from .blender import bone_remove
        try:bone_remove.remove(model(context),self.name)
        except (ValueError,RuntimeError) as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_bone_add(bpy.types.Operator):
    """向原生骨架末尾追加骨骼并同步归档，可继续蒙皮与制作动画"""
    bl_idname='sc2_m3.bone_add'
    bl_label='新增 M3 骨骼'
    bl_options={'REGISTER','UNDO'}
    name: StringProperty(name='名称',default='Accessory')
    parent: StringProperty(name='父骨骼（可空）')
    head: FloatVectorProperty(name='头部位置',size=3,subtype='TRANSLATION')
    tail: FloatVectorProperty(name='尾部位置',size=3,subtype='TRANSLATION',default=(0,0,.1))
    @classmethod
    def poll(cls,context):return model(context) is not None and context.mode in ('OBJECT','POSE')
    def invoke(self,context,event):
        from mathutils import Vector
        arm=model(context);bone=arm.data.bones.active
        if bone:
            self.parent=bone.name;self.head=bone.tail_local
            self.tail=bone.tail_local+Vector((0,0,.1))
        return context.window_manager.invoke_props_dialog(self,width=440)
    def draw(self,context):
        self.layout.prop(self,'name')
        self.layout.prop_search(self,'parent',model(context).data,'bones')
        self.layout.prop(self,'head');self.layout.prop(self,'tail')
        self.layout.label(text='位置使用骨架局部坐标；保留已有骨骼索引')
    def execute(self,context):
        from .blender import bone_structure
        try:bone_structure.add(model(context),self.name,self.parent,self.head,self.tail)
        except (ValueError,RuntimeError) as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_bone_rename(bpy.types.Operator):
    """同步更新骨骼、蒙皮、动画与 M3 名称引用，保留原生索引"""
    bl_idname='sc2_m3.bone_rename'
    bl_label='重命名 M3 骨骼'
    bl_options={'REGISTER','UNDO'}
    old: StringProperty(name='原骨骼')
    new: StringProperty(name='新名称')
    @classmethod
    def poll(cls,context):
        return model(context) is not None and context.mode in ('OBJECT','POSE')
    def invoke(self,context,event):
        arm=model(context)
        active=arm.data.bones.active
        if active:self.old=active.name;self.new=active.name
        return context.window_manager.invoke_props_dialog(self,width=420)
    def draw(self,context):
        self.layout.prop_search(self,'old',model(context).data,'bones')
        self.layout.prop(self,'new')
        self.layout.label(text='同步蒙皮、动画和绑定；保留骨骼索引与动画 ID')
        self.layout.label(text='名称使用 1–63 个 ASCII 字符')
    def execute(self,context):
        from .blender import bone_edit
        try:bone_edit.rename(model(context),self.old,self.new)
        except (ValueError,RuntimeError) as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_material_bake(bpy.types.Operator):
    bl_idname='sc2_m3.material_bake'
    bl_label='烘焙 PBR 为 M3 材质'
    bl_options={'REGISTER','UNDO'}
    mesh: StringProperty(name='目标网格')
    directory: StringProperty(name='DDS 输出目录',subtype='DIR_PATH')
    size: EnumProperty(name='贴图尺寸',items=[(str(n),str(n),'') for n in (128,256,512,1024,2048,4096)],default='1024')
    format: EnumProperty(name='DDS 格式',items=[(s,s,'') for s in ('AUTO','BC1','BC3','RGBA8')],default='AUTO')
    def invoke(self,context,event):
        if context.object and context.object.type=='MESH':self.mesh=context.object.name
        else:
            from .blender import scene_model
            arm=model(context)
            candidates=scene_model.candidate_meshes(arm) if arm else []
            if len(candidates)==1:self.mesh=candidates[0].name
        if bpy.data.filepath:self.directory=bpy.path.abspath('//Assets/Textures')
        return context.window_manager.invoke_props_dialog(self,width=480)
    def draw(self,context):
        self.layout.prop_search(self,'mesh',context.scene,'objects')
        self.layout.prop(self,'directory');self.layout.prop(self,'size');self.layout.prop(self,'format')
        self.layout.label(text='第一套 UV 须位于 0–1 且不重叠；烘焙当前帧')
        self.layout.label(text='生成独立材质并保留原节点图；法线使用 BC3N')
    def execute(self,context):
        from .blender import material_bake
        if not self.directory.strip():self.report({'ERROR'},'请选择 DDS 输出目录');return {'CANCELLED'}
        try:material_bake.bake(context,context.scene.objects.get(self.mesh),self.directory,int(self.size),self.format)
        except (ValueError,RuntimeError,OSError) as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        self.report({'INFO'},'已烘焙 PBR 为 M3 材质；可开启 M3 材质预览检查结果')
        return {'FINISHED'}


class SC2M3_OT_creep_material(bpy.types.Operator):
    bl_idname='sc2_m3.creep_material'
    bl_label='设为 SC2 Creep 材质'
    bl_description='材质在接触游戏菌毯时绘制；文档标记的遮罩当前未使用'
    bl_options={'REGISTER','UNDO'}
    mesh: StringProperty(name='目标网格')
    mask_path: StringProperty(name='保留的遮罩纹理',subtype='FILE_PATH')
    required_low: BoolProperty(name='低画质强制显示')
    mask_channel: EnumProperty(name='遮罩通道',items=[('3','R',''),('4','G',''),('5','B',''),('2','Alpha','')],default='2')
    def invoke(self,context,event):
        from .blender import scene_model
        if context.object and context.object.type=='MESH':self.mesh=context.object.name
        else:
            arm=model(context);meshes=scene_model.region_meshes(arm) if arm else []
            if meshes:self.mesh=meshes[0].name
        return context.window_manager.invoke_props_dialog(self,width=480)
    def draw(self,context):
        self.layout.prop_search(self,'mesh',context.scene,'objects')
        self.layout.prop(self,'mask_path');self.layout.prop(self,'mask_channel');self.layout.prop(self,'required_low')
        self.layout.label(text='菌毯接触效果由游戏地图决定，Blender 预览为不可见')
        self.layout.label(text='遮罩按格式保留；Art Tools 文档说明当前游戏不使用')
    def execute(self,context):
        from .blender import special_materials
        try:special_materials.create(context,model(context),context.scene.objects.get(self.mesh),
            self.mask_path,self.required_low,int(self.mask_channel))
        except (ValueError,RuntimeError,OSError) as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_special_material(bpy.types.Operator):
    bl_idname='sc2_m3.special_material'
    bl_label='新建 / 编辑 SC2 特殊材质'
    bl_description='创建或编辑 Displacement、Terrain、SplatTerrainBake、Volume、Volume Noise、Composite 材质'
    bl_options={'REGISTER','UNDO'}
    material: StringProperty(name='编辑已有材质（留空新建）')
    mesh: StringProperty(name='目标网格')
    kind: EnumProperty(name='特殊材质类型',items=[
        ('displacement','SC2 Displacement（置换/扭曲）','屏幕空间折射扭曲材质（DIS_）'),
        ('terrain','SC2 Terrain（地形融合）','使用模型下方地图地形颜色（TER_）'),
        ('splatterrainbake','SC2 SplatTerrainBake（喷溅地形烘焙）','烘焙到地形的喷溅优化材质（STBM，自动升级至 MODL v26）'),
        ('volume','SC2 Volume（体积雾）','封闭水密体积雾（VOL_）'),
        ('volumenoise','SC2 Volume Noise（体积噪波）','双层 3D 滚动噪波体积雾（VON_，自动升级至 MODL v25）'),
        ('composite','SC2 Composite（合成材质）','按 SC2 规则叠加多个子材质（CMP_/CMS_）'),
    ],default='displacement')
    assign_to_mesh: BoolProperty(name='分配给目标网格',default=True)
    # Shared / Displacement / Composite
    priority: IntProperty(name='排序优先级',default=0)
    strength_factor: FloatProperty(name='置换强度',default=1.0)
    disp_flags: IntProperty(name='标志位',default=0,min=0)
    norm_path: StringProperty(name='法线贴图',subtype='FILE_PATH')
    strength_path: StringProperty(name='强度遮罩贴图',subtype='FILE_PATH')
    strength_channel: EnumProperty(name='遮罩通道',items=[('2','Alpha',''),('3','R',''),('4','G',''),('5','B','')],default='2')
    # Terrain
    mask_constant: BoolProperty(name='使用纯色遮罩（SC2 Color）',default=False)
    mask_color: FloatVectorProperty(name='遮罩颜色 / Alpha',size=4,subtype='COLOR',default=(1,1,1,1),min=0,max=1)
    mask_path: StringProperty(name='地形遮罩贴图',subtype='FILE_PATH')
    mask_channel: EnumProperty(name='地形遮罩通道',items=[('2','Alpha',''),('3','R',''),('4','G',''),('5','B','')],default='2')
    # SplatTerrainBake
    diff_path: StringProperty(name='Diffuse 贴图（RGB+A）',subtype='FILE_PATH')
    spec_path: StringProperty(name='Specular 贴图',subtype='FILE_PATH')
    # Volume & Volume Noise
    volume_blend_mode: EnumProperty(name='混合模式',items=[('0','Blend',''),('1','Add',''),('2','Mod','')],default='0')
    volume_falloff_type: EnumProperty(name='衰减类型',items=[('0','Linear',''),('1','Exponential','')],default='0')
    density: FloatProperty(name='密度 Density',default=1.0,min=0.0)
    near_plane: FloatProperty(name='近裁剪面 NearPlane',default=0.0)
    falloff: FloatProperty(name='衰减距离 FallOff',default=1.0,min=0.0)
    alpha_threshold: IntProperty(name='Alpha Threshold',default=0,min=0,max=255)
    cast_shadows: BoolProperty(name='Volume Cast Shadows',default=True)
    draw_before_transparency: BoolProperty(name='Draw Before Transparency（透明之前绘制）',default=False)
    color_constant: BoolProperty(name='使用纯色（SC2 Color）',default=True)
    color: FloatVectorProperty(name='体积颜色',size=4,subtype='COLOR',default=(0.6,0.75,0.9,1.0),min=0,max=1)
    color_path: StringProperty(name='颜色贴图（屏幕空间）',subtype='FILE_PATH')
    noise_frequency: FloatProperty(name='噪波频率 Noise Freq',default=0.5,min=0.0)
    noise_amplitude: FloatProperty(name='噪波振幅 Amp',default=0.8,min=0.0)
    translation: FloatVectorProperty(name='Translation XYZ',size=3,default=(0.0,0.0,0.0))
    rotation: FloatVectorProperty(name='Rotation XYZ',size=3,subtype='EULER',default=(0.0,0.0,0.0))
    scale: FloatVectorProperty(name='Scale XYZ',size=3,default=(1.0,1.0,1.0))
    scroll_rate: FloatVectorProperty(name='ScrollRate XYZ',size=3,default=(0.0,0.0,0.0))

    def _load_from_material(self, mat):
        from .blender import special_materials
        k = special_materials.kind_of(mat)
        if k is None or k == 'creep':
            return
        self.kind = k
        sp = special_materials.get_spec(mat)
        if k == 'displacement':
            self.priority = int(sp['priority']); self.strength_factor = float(sp['strength_factor'])
            self.disp_flags = int(sp['flags']); self.norm_path = sp['norm_path']
            self.strength_path = sp['strength_path']; self.strength_channel = str(sp['strength_channel'])
        elif k == 'terrain':
            self.mask_constant = bool(sp['mask_constant']); self.mask_color = tuple(sp['mask_color'])
            self.mask_path = sp['mask_path']; self.mask_channel = str(sp['mask_channel'])
        elif k == 'splatterrainbake':
            self.diff_path = sp['diff_path']; self.norm_path = sp['norm_path']; self.spec_path = sp['spec_path']
        elif k == 'volume':
            self.volume_blend_mode = str(sp['blend_mode']); self.volume_falloff_type = str(sp['falloff_type'])
            self.density = float(sp['density']); self.alpha_threshold = int(sp['alpha_threshold'])
            self.cast_shadows = bool(sp['cast_shadows']); self.color_constant = bool(sp['color_constant'])
            self.color = tuple(sp['color']); self.color_path = sp['color_path']
        elif k == 'volumenoise':
            self.density = float(sp['density']); self.near_plane = float(sp['near_plane'])
            self.falloff = float(sp['falloff']); self.alpha_threshold = int(sp['alpha_threshold'])
            self.draw_before_transparency = bool(sp['draw_before_transparency'])
            self.cast_shadows = bool(sp['cast_shadows']); self.color_constant = bool(sp['color_constant'])
            self.color = tuple(sp['color']); self.color_path = sp['color_path']
            self.noise_frequency = float(sp['noise_frequency']); self.noise_amplitude = float(sp['noise_amplitude'])
            self.translation = tuple(sp['translation']); self.rotation = tuple(sp['rotation'])
            self.scale = tuple(sp['scale']); self.scroll_rate = tuple(sp['scroll_rate'])
        elif k == 'composite':
            self.priority = int(sp['priority'])

    def invoke(self,context,event):
        from .blender import scene_model
        if self.material:
            mat = bpy.data.materials.get(self.material)
            if mat is not None:
                self._load_from_material(mat)
        else:
            if context.object and context.object.type=='MESH':self.mesh=context.object.name
            else:
                arm=model(context);meshes=scene_model.region_meshes(arm) if arm else []
                if meshes:self.mesh=meshes[0].name
        return context.window_manager.invoke_props_dialog(self,width=480)

    def draw(self,context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        if not self.material:
            head = layout.box()
            head.prop(self,'kind')
            head.prop(self,'assign_to_mesh')
            if self.assign_to_mesh:
                head.prop_search(self,'mesh',context.scene,'objects')
        else:
            layout.label(text=f'编辑 {self.material} ({self.kind})', icon='SHADERFX')
        box = layout.box()
        if self.kind == 'displacement':
            for f in ('priority','strength_factor','norm_path','strength_path','strength_channel','disp_flags'):
                box.prop(self,f)
        elif self.kind == 'terrain':
            box.prop(self,'mask_constant')
            box.prop(self,'mask_color' if self.mask_constant else 'mask_path')
            box.prop(self,'mask_channel')
            layout.label(text='提示：超过 8m 的地形对象建议在导出选项中启用「细分网格」', icon='INFO')
        elif self.kind == 'splatterrainbake':
            for f in ('diff_path','norm_path','spec_path'):box.prop(self,f)
            layout.label(text='仅导出文件路径，不动画；导出时自动升级 MODL 至 v26', icon='INFO')
        elif self.kind == 'volume':
            for f in ('volume_blend_mode','volume_falloff_type','density','alpha_threshold','cast_shadows','color_constant'):
                box.prop(self,f)
            box.prop(self,'color' if self.color_constant else 'color_path')
            layout.label(text='要求网格为封闭水密体积；游戏内仅 Ultra+ 画质可用', icon='INFO')
        elif self.kind == 'volumenoise':
            for f in ('density','falloff','near_plane','alpha_threshold','draw_before_transparency','cast_shadows',
                      'color_constant'):
                box.prop(self,f)
            box.prop(self,'color' if self.color_constant else 'color_path')
            nbox = layout.box(); nbox.label(text='3D 噪波变换', icon='MOD_NOISE')
            for f in ('noise_frequency','noise_amplitude','translation','rotation','scale','scroll_rate'):
                nbox.prop(self,f)
        elif self.kind == 'composite':
            box.prop(self,'priority')
            layout.label(text='创建后请在材质面板的「合成子层」中添加/调整子材质与不透明度', icon='INFO')

    def _collect_spec(self, existing=None):
        if self.kind == 'displacement':
            return {'priority':self.priority,'strength_factor':self.strength_factor,'flags':self.disp_flags,
                    'norm_path':self.norm_path,'strength_path':self.strength_path,
                    'strength_channel':int(self.strength_channel)}
        if self.kind == 'terrain':
            return {'mask_constant':self.mask_constant,'mask_color':list(self.mask_color),
                    'mask_path':self.mask_path,'mask_channel':int(self.mask_channel)}
        if self.kind == 'splatterrainbake':
            return {'diff_path':self.diff_path,'norm_path':self.norm_path,'spec_path':self.spec_path}
        if self.kind == 'volume':
            return {'blend_mode':int(self.volume_blend_mode),'falloff_type':int(self.volume_falloff_type),
                    'density':self.density,'alpha_threshold':self.alpha_threshold,
                    'cast_shadows':self.cast_shadows,'color_constant':self.color_constant,
                    'color':list(self.color),'color_path':self.color_path}
        if self.kind == 'volumenoise':
            return {'density':self.density,'near_plane':self.near_plane,'falloff':self.falloff,
                    'alpha_threshold':self.alpha_threshold,'draw_before_transparency':self.draw_before_transparency,
                    'cast_shadows':self.cast_shadows,'color_constant':self.color_constant,
                    'color':list(self.color),'color_path':self.color_path,
                    'noise_frequency':self.noise_frequency,'noise_amplitude':self.noise_amplitude,
                    'translation':list(self.translation),'rotation':list(self.rotation),
                    'scale':list(self.scale),'scroll_rate':list(self.scroll_rate)}
        if self.kind == 'composite':
            sections = list(existing.get('sections', ())) if existing else []
            return {'priority':self.priority,'sections':sections}
        return {}

    def execute(self,context):
        from .blender import special_materials
        try:
            if self.material:
                mat = bpy.data.materials.get(self.material)
                if mat is None:
                    raise ValueError('找不到目标材质：' + self.material)
                existing = special_materials.get_spec(mat)
                special_materials.set_spec(mat, self._collect_spec(existing))
            else:
                mesh = context.scene.objects.get(self.mesh) if self.assign_to_mesh else None
                special_materials.create_special(context, model(context), mesh, self.kind,
                                                 spec=self._collect_spec(), assign=self.assign_to_mesh)
        except (ValueError,RuntimeError,OSError) as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_composite_section(bpy.types.Operator):
    bl_idname='sc2_m3.composite_section'
    bl_label='管理 Composite 合成子层'
    bl_options={'REGISTER','UNDO'}
    material: StringProperty(name='合成材质')
    operation: EnumProperty(name='操作',items=[
        ('ADD','添加子层',''),('EDIT','编辑子层',''),('TOGGLE','启用/停用',''),
        ('REMOVE','移除子层',''),('MOVE_UP','上移',''),('MOVE_DOWN','下移','')],default='ADD')
    index: IntProperty(default=0,min=0)
    sub_material: StringProperty(name='子材质')
    opacity: FloatProperty(name='不透明度 Opacity',default=1.0,min=0.0,max=1.0)
    enabled: BoolProperty(name='启用导出',default=True)

    def invoke(self,context,event):
        if self.operation not in ('ADD','EDIT'):
            return self.execute(context)
        from .blender import special_materials
        mat = bpy.data.materials.get(self.material)
        if mat is not None and self.operation == 'EDIT':
            sections = special_materials.get_spec(mat).get('sections', [])
            if 0 <= self.index < len(sections):
                item = sections[self.index]
                self.sub_material = item.get('material','')
                self.opacity = float(item.get('opacity',1.0))
                self.enabled = bool(item.get('enabled',True))
        return context.window_manager.invoke_props_dialog(self,width=420)

    def draw(self,context):
        self.layout.prop_search(self,'sub_material',bpy.data,'materials')
        self.layout.prop(self,'opacity');self.layout.prop(self,'enabled')
        self.layout.label(text='支持 Standard / Terrain / Creep / Displacement 子材质')

    def execute(self,context):
        from .blender import special_materials
        mat = bpy.data.materials.get(self.material)
        if mat is None or special_materials.kind_of(mat) != 'composite':
            self.report({'ERROR'},'请选择有效的 SC2 Composite 材质');return {'CANCELLED'}
        spec = special_materials.get_spec(mat)
        sections = list(spec.get('sections', []))
        try:
            if self.operation == 'ADD':
                if not self.sub_material or bpy.data.materials.get(self.sub_material) is None:
                    raise ValueError('请选择有效的子材质')
                sections.append({'material':self.sub_material,'enabled':bool(self.enabled),'opacity':float(self.opacity)})
            elif self.operation == 'EDIT':
                if not 0 <= self.index < len(sections):raise ValueError('子层索引无效')
                sections[self.index] = {'material':self.sub_material,'enabled':bool(self.enabled),'opacity':float(self.opacity)}
            elif self.operation == 'TOGGLE':
                if not 0 <= self.index < len(sections):raise ValueError('子层索引无效')
                sections[self.index]['enabled'] = not bool(sections[self.index].get('enabled', True))
            elif self.operation == 'REMOVE':
                if not 0 <= self.index < len(sections):raise ValueError('子层索引无效')
                sections.pop(self.index)
            elif self.operation == 'MOVE_UP':
                if 0 < self.index < len(sections):
                    sections[self.index-1], sections[self.index] = sections[self.index], sections[self.index-1]
            elif self.operation == 'MOVE_DOWN':
                if 0 <= self.index < len(sections)-1:
                    sections[self.index+1], sections[self.index] = sections[self.index], sections[self.index+1]
            spec['sections'] = sections
            special_materials.set_spec(mat, spec)
        except ValueError as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_material_preview(bpy.types.Operator):
    bl_idname='sc2_m3.material_preview'
    bl_label='同步材质实时预览'
    bl_options={'REGISTER','UNDO'}
    disable: BoolProperty(name='恢复原着色图',default=False)
    def execute(self,context):
        from .blender import material_preview
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        try:
            if self.disable:material_preview.disable(arm)
            else:material_preview.enable(arm)
        except (ValueError,RuntimeError) as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_node_preview(bpy.types.Operator):
    bl_idname='sc2_m3.node_preview'
    bl_label='同步灯光 / 相机 / 投影预览'
    bl_options={'REGISTER','UNDO'}
    disable: BoolProperty(name='关闭',default=False)
    def execute(self,context):
        from .blender import node_preview
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        arm[node_preview.ENABLED]=not self.disable
        if self.disable:node_preview.clear(arm)
        else:
            try:node_preview.register();node_preview.refresh(arm,force=True)
            except (ValueError,RuntimeError) as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


def _update_spec_preset(self, context):
    for key, _label, val in material_authoring.SPECULAR_PRESETS:
        if key == self.spec_preset and val is not None:
            self.specularity = val
            break


class SC2M3_OT_standard_settings(bpy.types.Operator):
    bl_idname='sc2_m3.standard_settings'
    bl_label='标准材质参数'
    bl_options={'REGISTER','UNDO'}
    material: StringProperty()
    page: EnumProperty(name='分组',items=[
        ('BASIC','基本与预设',''),('FLAGS','标志与渲染通道',''),('ADVANCED','高级混合与环境','')],default='BASIC')
    preset: EnumProperty(name='材质预设 Preset',items=material_authoring.STANDARD_PRESETS,default='SPECULAR')
    material_class: EnumProperty(name='材质类型 Class',items=[
        ('0','Standard / Normal (0)',''),('1','Metallic / Special (1)',''),('2','No Team Color / Mask (2)','')],default='0')
    spec_preset: EnumProperty(name='高光预设',items=[(k,l,'') for k,l,_ in material_authoring.SPECULAR_PRESETS],
                              default='CUSTOM',update=_update_spec_preset)
    spec_mode: EnumProperty(name='高光模式',items=[('0','RGB 高光 (0)',''),('1','单色高光 (1)','')],default='0')
    specularity: FloatProperty(name='高光指数',default=32,min=.01)
    hdr_spec: FloatProperty(name='高光强度',default=1,min=0)
    hdr_emis: FloatProperty(name='自发光强度',default=1,min=0)
    depth_blend_falloff: FloatProperty(name='深度软混合衰减 Depth Blend',default=0.0,min=0.0)
    parallax_height: FloatProperty(name='视差高度 Parallax Height',default=0.0)
    blend_mode_emis1: EnumProperty(name='自发光 1 混合',items=[(str(i),n,'') for i,n in
        ((0,'相乘'),(1,'二倍相乘'),(2,'相加'),(3,'混合'),(4,'队伍色相加'),(5,'队伍色混合'))],default='2')
    blend_mode_emis2: EnumProperty(name='自发光 2 混合',items=[(str(i),n,'') for i,n in
        ((0,'相乘'),(1,'二倍相乘'),(2,'相加'),(3,'混合'),(4,'队伍色相加'),(5,'队伍色混合'))],default='2')
    blend_mode_layer: EnumProperty(name='环境层混合',items=[(str(i),n,'') for i,n in
        ((0,'相乘'),(1,'二倍相乘'),(2,'相加'),(3,'混合'))],default='2')
    hdr_envi_const: FloatProperty(name='环境常量乘数',default=1.0,min=0.0)
    hdr_envi_diff: FloatProperty(name='环境漫反射乘数',default=0.0,min=0.0)
    hdr_envi_spec: FloatProperty(name='环境高光乘数',default=0.0,min=0.0)
    export_vertex_rgba: BoolProperty(name='强制导出顶点 RGBA',default=False)
    flags: IntProperty(name='材质标志位（原始值）',default=0,min=0)
    flags_high: BoolProperty(name='保留最高标志位（0x80000000）',default=False)
    priority: IntProperty(name='透明排序优先级',default=0)
    alpha_test_threshold: IntProperty(name='Alpha Test 阈值',default=0,min=0,max=255)
    use_flag_checkboxes: BoolProperty(default=False,options={'HIDDEN'})

    def invoke(self,context,event):
        mat=bpy.data.materials.get(self.material)
        if mat is None:return {'CANCELLED'}
        values=material_authoring.editable_record(mat,model(context))
        raw_flags = int(values.get('flags',0)) & 0xffffffff
        self.flags=raw_flags & 0x7fffffff
        self.flags_high=bool(raw_flags & 0x80000000)
        self.use_flag_checkboxes = True
        for prop_name, mask, inverted, _grp, _lbl in material_authoring.STANDARD_FLAG_DEFS:
            bit_set = bool(raw_flags & mask)
            setattr(self, prop_name, (not bit_set) if inverted else bit_set)
        for key in ('specularity','hdr_spec','hdr_emis','priority','alpha_test_threshold',
                    'depth_blend_falloff','parallax_height','hdr_envi_const','hdr_envi_diff','hdr_envi_spec'):
            setattr(self,key,values.get(key,getattr(self,key)))
        self.export_vertex_rgba = bool(values.get('export_vertex_rgba', False))
        self.preset = str(values.get('preset', 'SPECULAR')) if values.get('preset') in dict((k,l) for k,l,_ in material_authoring.STANDARD_PRESETS) else 'SPECULAR'
        self.material_class = str(min(2, max(0, int(values.get('material_class', 0)))))
        self.spec_mode = str(min(1, max(0, int(values.get('spec_mode', 0)))))
        self.blend_mode_emis1=str(min(5, max(0, int(values.get('blend_mode_emis1',2)))))
        self.blend_mode_emis2=str(min(5, max(0, int(values.get('blend_mode_emis2',2)))))
        self.blend_mode_layer=str(min(3, max(0, int(values.get('blend_mode_layer',2)))))
        self.spec_preset = 'CUSTOM'
        for k, _l, v in material_authoring.SPECULAR_PRESETS:
            if v is not None and abs(float(self.specularity) - v) < 1e-4:
                self.spec_preset = k
                break
        return context.window_manager.invoke_props_dialog(self,width=480)

    def draw(self,context):
        layout = self.layout
        layout.prop(self,'page',expand=True)
        if self.page == 'BASIC':
            layout.prop(self,'preset')
            layout.prop(self,'material_class')
            layout.prop(self,'priority')
            layout.prop(self,'alpha_test_threshold')
            layout.prop(self,'depth_blend_falloff')
            layout.prop(self,'spec_preset')
            layout.prop(self,'specularity')
            layout.prop(self,'spec_mode')
            layout.prop(self,'hdr_spec');layout.prop(self,'hdr_emis')
            layout.prop(self,'export_vertex_rgba')
        elif self.page == 'FLAGS':
            for grp, title in (('BASIC','基础标志'),('PASSES','渲染通道 Passes'),
                               ('MISC','杂项 Misc'),('COMPAT','低画质兼容 Compatibility')):
                box = layout.box(); box.label(text=title)
                col = box.column(align=True)
                for prop_name, _m, _inv, g, _lbl in material_authoring.STANDARD_FLAG_DEFS:
                    if g == grp:
                        col.prop(self, prop_name)
        else:
            layout.prop(self,'blend_mode_emis1')
            layout.prop(self,'blend_mode_emis2')
            layout.prop(self,'blend_mode_layer')
            layout.prop(self,'parallax_height')
            layout.prop(self,'hdr_envi_const');layout.prop(self,'hdr_envi_diff');layout.prop(self,'hdr_envi_spec')
            layout.separator()
            layout.prop(self,'flags');layout.prop(self,'flags_high')

    def execute(self,context):
        from .blender import materials
        mat=bpy.data.materials.get(self.material)
        if mat is None:return {'CANCELLED'}
        values=dict(mat.get(material_authoring.STANDARD_PROP) or {})
        for key in ('specularity','hdr_spec','hdr_emis','depth_blend_falloff','parallax_height',
                    'hdr_envi_const','hdr_envi_diff','hdr_envi_spec','export_vertex_rgba'):
            if self.properties.is_property_set(key) or key in ('specularity','hdr_spec','hdr_emis'):
                values[key]=getattr(self,key)
        for key in ('blend_mode_emis1','blend_mode_emis2','blend_mode_layer','material_class','spec_mode'):
            if self.properties.is_property_set(key) or key == 'blend_mode_emis1':
                values[key]=int(getattr(self,key))
        if self.properties.is_property_set('preset'):
            values['preset'] = self.preset
        mat[material_authoring.STANDARD_PROP]=values

        any_checkbox = any(self.properties.is_property_set(p) for p, *_ in material_authoring.STANDARD_FLAG_DEFS)
        raw_explicit = self.properties.is_property_set('flags') and not self.use_flag_checkboxes and not any_checkbox
        if raw_explicit:
            high=self.flags_high if self.properties.is_property_set('flags_high') else bool(materials.read_flags(mat)&0x80000000)
            new_flags = self.flags | (0x80000000 if high else 0)
        elif self.use_flag_checkboxes or any_checkbox:
            new_flags = materials.read_flags(mat)
            for prop_name, mask, inverted, _grp, _lbl in material_authoring.STANDARD_FLAG_DEFS:
                if not self.use_flag_checkboxes and not self.properties.is_property_set(prop_name):
                    continue
                val = bool(getattr(self, prop_name))
                bit_on = (not val) if inverted else val
                if bit_on:
                    new_flags |= mask
                else:
                    new_flags &= ~mask
        else:
            high=self.flags_high if self.properties.is_property_set('flags_high') else bool(materials.read_flags(mat)&0x80000000)
            new_flags = self.flags | (0x80000000 if high else 0)
        materials.store_flags(mat, new_flags)
        if self.properties.is_property_set('priority') or materials.PRIORITY_PROP not in mat:
            mat[materials.PRIORITY_PROP]=self.priority
        if self.properties.is_property_set('alpha_test_threshold') or materials.ALPHA_TEST_PROP not in mat:
            mat[materials.ALPHA_TEST_PROP]=self.alpha_test_threshold
        return {'FINISHED'}


for _p, _m, _inv, _g, _lbl in material_authoring.STANDARD_FLAG_DEFS:
    SC2M3_OT_standard_settings.__annotations__[_p] = BoolProperty(name=_lbl, default=_inv)


class SC2M3_OT_material_layer(bpy.types.Operator):
    bl_idname='sc2_m3.material_layer'
    bl_label='编辑 M3 材质层'
    bl_options={'REGISTER','UNDO'}
    material: StringProperty()
    page: EnumProperty(name='分组',items=[
        ('COORDS','贴图与坐标',''),('COLOR','颜色与翻页',''),
        ('FRESNEL','菲涅尔',''),('VIDEO','视频 / RTT','')],default='COORDS')
    def load_slot(self,context):
        mat=bpy.data.materials.get(self.material)
        if mat is None:return
        values=material_authoring.editable_record(mat,model(context))['layers'].get(self.slot,{})
        for key in ('path','constant','color','uv_offset','uv_tiling','rgb_multiply','rgb_add',
                    'alpha','uv_angle','uv_triplanar_offset','uv_triplanar_scale',
                    'fresnel_exponent','fresnel_min','fresnel_max_offset',
                    'fresnel_yaw','fresnel_pitch','fresnel_translation','fresnel_invert_mask',
                    'video_channel','video_frame_rate','video_frame_start','video_frame_end',
                    'disabled'):
            prop=self.bl_rna.properties[key]
            default=tuple(prop.default_array) if getattr(prop,'is_array',False) else prop.default
            setattr(self,key,values.get(key,default))
        self.channels=str(values.get('channels',0))
        uv=str(values.get('uv_source',0))
        self.uv_source=uv if int(uv) in dict(material_authoring.UV_SOURCES) else '0'
        self.fresnel_type=str(values.get('fresnel_type',0))
        flags=int(values.get('flags',0xec))
        self.wrap_u=bool(flags&0x4);self.wrap_v=bool(flags&0x8);self.invert=bool(flags&0x10)
        self.color_clamp=bool(flags&0x20);self.color_add_en=bool(flags&0x40);self.color_mult_en=bool(flags&0x80)
        self.particle_flipbook=bool(flags&0x100);self.is_video=bool(flags&0x200)
        self.fresnel_clamp_pos=bool(flags&0x4000);self.fresnel_local_transform=bool(flags&0x10000)
        self.fresnel_do_not_mirror=bool(flags&0x20000)
        self.rows=values.get('uv_flipbook_rows',0);self.columns=values.get('uv_flipbook_cols',0)
        self.frame=values.get('flipbook_frame',0)
        self.video_mode=str(int(values.get('video_mode',0)))
        self.video_sync_timing=bool(values.get('video_sync_timing',0))
        self.video_play=bool(values.get('video_play',0))
        self.video_restart=bool(values.get('video_restart',0))
        self.colorspace=values.get('colorspace','AUTO')
    slot: EnumProperty(name='图层',update=load_slot,items=[(s,n,'') for s,n in zip(material_authoring.SLOTS,
        ('漫反射','法线','高光','光泽','自发光','自发光 2','透明遮罩','透明遮罩 2',
         '贴花','环境','环境遮罩','高度','光照贴图','环境遮蔽'))])
    path: StringProperty(name='贴图',subtype='FILE_PATH')
    colorspace: EnumProperty(name='源图色彩空间',default='AUTO',items=[
        ('AUTO','自动','沿用来源记录；新颜色图默认 sRGB，法线为 Non-Color'),
        ('sRGB','sRGB','颜色贴图，在线性空间生成 mipmap'),
        ('Non-Color','Non-Color','数值贴图，不进行颜色转换'),
        ('Linear Rec.709','Linear Rec.709','线性 Rec.709 颜色')])
    constant: BoolProperty(name='使用纯色（SC2 Color）')
    color: FloatVectorProperty(name='颜色 / Alpha',size=4,subtype='COLOR',default=(1,1,1,1),min=0,max=1)
    channels: EnumProperty(name='通道',items=[(str(i),n,'') for i,n in enumerate(('RGB','RGBA','A','R','G','B'))])
    uv_source: EnumProperty(name='UV 映射',items=[(str(i),n,'') for i,n in material_authoring.UV_SOURCES])
    uv_offset: FloatVectorProperty(name='UV 偏移',size=2,default=(0,0))
    uv_tiling: FloatVectorProperty(name='UV 平铺',size=2,default=(1,1))
    uv_angle: FloatVectorProperty(name='UVW 旋转',size=3,subtype='EULER')
    uv_triplanar_offset: FloatVectorProperty(name='三平面偏移 XYZ',size=3,default=(0,0,0))
    uv_triplanar_scale: FloatVectorProperty(name='三平面缩放 XYZ',size=3,default=(1,1,1))
    wrap_u: BoolProperty(name='重复 U',default=True)
    wrap_v: BoolProperty(name='重复 V',default=True)
    invert: BoolProperty(name='反转 Invert')
    color_clamp: BoolProperty(name='钳制 Clamp (0–1)',default=True)
    color_mult_en: BoolProperty(name='启用颜色倍增',default=True)
    color_add_en: BoolProperty(name='启用颜色加算',default=True)
    rgb_multiply: FloatProperty(name='颜色倍增',default=1)
    rgb_add: FloatProperty(name='颜色加算',default=0)
    alpha: FloatProperty(name='Alpha 倍增',default=1,min=0)
    particle_flipbook: BoolProperty(name='使用粒子翻页图集')
    rows: IntProperty(name='翻页行数',min=0)
    columns: IntProperty(name='翻页列数',min=0)
    frame: IntProperty(name='翻页帧',min=0)
    fresnel_type: EnumProperty(name='菲涅尔模式',items=[(str(i),n,'') for i,n in enumerate(
        ('关闭','标准','反转','固定方向标准','固定方向反转'))])
    fresnel_exponent: FloatProperty(name='菲涅尔指数',default=4,min=0)
    fresnel_min: FloatProperty(name='菲涅尔最小值',default=0)
    fresnel_max_offset: FloatProperty(name='菲涅尔范围（Max - Min）',default=1)
    fresnel_clamp_pos: BoolProperty(name='钳制位置 Clamp Position',default=False)
    fresnel_do_not_mirror: BoolProperty(name='不镜像 Do Not Mirror',default=False)
    fresnel_local_transform: BoolProperty(name='局部空间 Local Transform',default=False)
    fresnel_yaw: FloatProperty(name='旋转 Yaw（偏航）',subtype='ANGLE',default=0.0)
    fresnel_pitch: FloatProperty(name='旋转 Pitch（俯仰）',subtype='ANGLE',default=0.0)
    fresnel_translation: FloatVectorProperty(name='菲涅尔方向偏移',size=3,default=(0,0,0))
    fresnel_invert_mask: FloatVectorProperty(name='菲涅尔轴向遮罩 Mask',size=3,default=(0,0,0))
    video_channel: IntProperty(name='RTT 通道（-1=关闭，0–6）',default=-1,min=-1,max=6)
    is_video: BoolProperty(name='OGG Theora 视频贴图',default=False)
    video_frame_rate: IntProperty(name='视频帧率',default=24,min=0,max=120)
    video_frame_start: IntProperty(name='起始帧',default=0,min=0)
    video_frame_end: IntProperty(name='结束帧（-1=到末尾）',default=-1,min=-1)
    video_mode: EnumProperty(name='循环模式',items=[('0','Loop（循环）',''),('1','Hold（定格）','')],default='0')
    video_sync_timing: BoolProperty(name='同步动画时间 Sync Timing',default=False)
    video_play: BoolProperty(name='默认播放 Play',default=False)
    video_restart: BoolProperty(name='重新开始 Restart',default=False)
    disabled: BoolProperty(name='移除此层')
    def invoke(self,context,event):
        mat=bpy.data.materials.get(self.material)
        if mat is None:return {'CANCELLED'}
        self.load_slot(context)
        return context.window_manager.invoke_props_dialog(self,width=480)
    def draw(self,context):
        layout=self.layout
        layout.use_property_split=True
        layout.use_property_decorate=False
        head=layout.box()
        head.prop(self,'slot');head.prop(self,'disabled')
        if self.disabled:return
        tabs=layout.row(align=True);tabs.use_property_split=False
        tabs.prop(self,'page',expand=True)
        box=layout.box()
        if self.page=='COORDS':
            box.prop(self,'constant')
            box.prop(self,'color' if self.constant else 'path')
            if not self.constant:
                row=box.row();row.enabled=self.slot!='norm';row.prop(self,'colorspace')
            box.prop(self,'uv_source')
            for key in ('uv_offset','uv_tiling','uv_angle'):box.prop(self,key)
            row=box.row(align=True);row.prop(self,'wrap_u');row.prop(self,'wrap_v')
            if int(self.uv_source) in (16,17,18):
                box.prop(self,'uv_triplanar_offset');box.prop(self,'uv_triplanar_scale')
        elif self.page=='COLOR':
            box.prop(self,'channels')
            row=box.row(align=True);row.prop(self,'invert');row.prop(self,'color_clamp')
            row=box.row(align=True);row.prop(self,'color_mult_en');row.prop(self,'color_add_en')
            for key in ('rgb_multiply','rgb_add','alpha'):box.prop(self,key)
            fbox=layout.box();fbox.label(text='粒子翻页图集',icon='IMAGE_DATA')
            fbox.prop(self,'particle_flipbook')
            row=fbox.row(align=True);row.prop(self,'rows');row.prop(self,'columns');row.prop(self,'frame')
        elif self.page=='FRESNEL':
            box.prop(self,'fresnel_type')
            if self.fresnel_type!='0':
                for key in ('fresnel_exponent','fresnel_min','fresnel_max_offset',
                            'fresnel_clamp_pos','fresnel_do_not_mirror','fresnel_local_transform',
                            'fresnel_yaw','fresnel_pitch','fresnel_translation','fresnel_invert_mask'):
                    box.prop(self,key)
        else:
            box.prop(self,'video_channel')
            vbox=layout.box();vbox.label(text='视频贴图 (OGG Theora)',icon='FILE_MOVIE')
            vbox.prop(self,'is_video')
            if self.is_video:
                for key in ('video_frame_rate','video_frame_start','video_frame_end',
                            'video_mode','video_sync_timing','video_play','video_restart'):
                    vbox.prop(self,key)
    def execute(self,context):
        mat=bpy.data.materials.get(self.material)
        if mat is None:return {'CANCELLED'}
        if not self.disabled and not self.constant and not self.path and self.video_channel < 0:
            self.report({'ERROR'},'请选择贴图，或启用纯色 / RTT 通道');return {'CANCELLED'}
        spec={key:getattr(self,key) for key in ('path','constant','disabled','rgb_multiply','rgb_add','alpha',
              'fresnel_exponent','fresnel_min','fresnel_max_offset','fresnel_yaw','fresnel_pitch',
              'video_channel','video_frame_rate','video_frame_start','video_frame_end')}
        for key in ('color','uv_offset','uv_tiling','uv_angle','uv_triplanar_offset','uv_triplanar_scale',
                    'fresnel_translation','fresnel_invert_mask'):
            spec[key]=tuple(getattr(self,key))
        managed_mask = (0x4|0x8|0x10|0x20|0x40|0x80|0x100|0x200|0x400|0x4000|0x10000|0x20000)
        new_bits = (
            (0x4 if self.wrap_u else 0)
            | (0x8 if self.wrap_v else 0)
            | (0x10 if self.invert else 0)
            | (0x20 if self.color_clamp else 0)
            | (0x40 if self.color_add_en else 0)
            | (0x80 if self.color_mult_en else 0)
            | (0x100 if self.particle_flipbook else 0)
            | (0x200 if self.is_video else 0)
            | (0x4000 if self.fresnel_clamp_pos else 0)
            | (0x10000 if self.fresnel_local_transform else 0)
            | (0x20000 if self.fresnel_do_not_mirror else 0)
        )
        previous=material_authoring.editable_record(mat,model(context))['layers'].get(self.slot,{})
        spec.update(channels=int(self.channels),uv_source=int(self.uv_source),
                    flags=(int(previous.get('flags',0xec)) & ~managed_mask) | new_bits,
                    uv_flipbook_rows=self.rows,uv_flipbook_cols=self.columns,flipbook_frame=self.frame,
                    fresnel_type=int(self.fresnel_type),
                    video_mode=int(self.video_mode),video_sync_timing=int(self.video_sync_timing),
                    video_play=int(self.video_play),video_restart=int(self.video_restart))
        if self.colorspace!='AUTO':spec['colorspace']=self.colorspace
        mat['sc2_m3_layer_'+self.slot]=spec
        if self.path and not self.constant and not self.disabled:
            from pathlib import Path
            source=Path(bpy.path.abspath(self.path))
            if source.is_file():
                if mat.node_tree is None:mat.use_nodes=True
                from .blender import materials
                node=materials._find_image_node(mat,self.slot) or mat.node_tree.nodes.new('ShaderNodeTexImage')
                image=bpy.data.images.load(str(source),check_existing=True)
                space='Non-Color' if self.slot=='norm' else self.colorspace
                if space!='AUTO' and image.colorspace_settings.name!=space:
                    image=bpy.data.images.load(str(source),check_existing=False)
                    image.colorspace_settings.name=space
                node.image=image
                node.label='['+self.slot+']'
        return {'FINISHED'}


class SC2M3_OT_volume_add(bpy.types.Operator):
    bl_idname='sc2_m3.volume_add'
    bl_label='新建命中 / 附着体积'
    bl_options={'REGISTER','UNDO'}
    kind: EnumProperty(name='用途',items=[(k,n,'') for k,n in
        (('tight','框选 HitTestTight'),('fuzzy','点选 HitTestFuzzy'),('target','受击 Vol_Target'),('shield','护盾 Vol_Shield'))])
    bone: StringProperty(name='骨骼')
    shape: EnumProperty(name='形状',items=[('0','盒体',''),('1','球体',''),('2','胶囊',''),('3','圆柱','')])
    size: FloatVectorProperty(name='尺寸 / 半径、高度',size=3,default=(1,1,1),min=.001)
    def invoke(self,context,event):
        arm=model(context)
        if not arm:return {'CANCELLED'}
        self.bone=arm.data.bones.active.name if arm.data.bones.active else arm.data.bones[0].name
        return context.window_manager.invoke_props_dialog(self)
    def execute(self,context):
        arm=model(context)
        if not arm:return {'CANCELLED'}
        try:obj=volume_authoring.add(context,arm,self.kind,self.bone,int(self.shape),tuple(self.size))
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);context.view_layer.objects.active=obj
        return {'FINISHED'}


class SC2M3_OT_volume_update(bpy.types.Operator):
    bl_idname='sc2_m3.volume_update'
    bl_label='刷新体积外形'
    bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        obj=context.object
        if not obj or volume_authoring.KIND not in obj:return {'CANCELLED'}
        volume_authoring.update_display(obj)
        return {'FINISHED'}


def draw_volume(layout,context):
    layout.operator('sc2_m3.volume_add',icon='CUBE')
    obj=context.object
    if obj and volume_authoring.KIND in obj:
        shape_idx=int(obj.get(volume_authoring.SHAPE,0))
        if shape_idx==4:
            layout.label(text='导入网格体积：保留原始几何，可直接变换物体',icon='INFO')
            return
        shape_names={0:'盒体',1:'球体',2:'胶囊',3:'圆柱'}
        col=layout.column(align=True)
        col.label(text=f'当前形状：{shape_names.get(shape_idx, shape_idx)}（0盒 1球 2胶囊 3柱）')
        col.prop(obj,'["'+volume_authoring.SIZE+'"]',text='体积尺寸')
        col.prop(obj,'["'+volume_authoring.SHAPE+'"]',text='形状编号')
        col.operator('sc2_m3.volume_update',icon='FILE_REFRESH')


def _bit_summary(value, defs):
    names = [label.split('（')[0] for mask, label in defs if int(value) & mask]
    return ', '.join(names) if names else '无'


def _enum_label(value, defs):
    val = int(value)
    for code, label in defs:
        if code == val:
            return label
    return f'未知 ({val})'


class SC2M3_OT_node_settings(bpy.types.Operator):
    bl_idname='sc2_m3.node_settings'
    bl_label='编辑 M3 节点参数'
    bl_options={'REGISTER','UNDO'}
    bone: StringProperty(name='绑定骨骼')
    ik_bone_base_name: StringProperty(name='IK 起点骨骼（按名选择）')
    ik_bone_target_name: StringProperty(name='IK 末端骨骼（按名选择）')
    joint_bone1_name: StringProperty(name='关节骨骼 1（按名选择）')
    joint_bone2_name: StringProperty(name='关节骨骼 2（按名选择）')
    page: EnumProperty(name='参数组',items=[(k,n,'') for k,n in (
        ('MAIN','基本'),('EMIT','发射与寿命'),('LOOK','外观与翻页'),
        ('MOTION','运动与力场'),('COLLISION','碰撞与拖尾'),('OVERLAY','叠加'))])
    def invoke(self,context,event):
        from .blender import nodes,node_parameters,native_nodes,parameter_animation
        obj=context.object
        if not obj:return {'CANCELLED'}
        kind=parameter_animation.node_kind(obj) or obj.get(nodes.NODE_PROP)
        if kind not in node_parameters.PARAMETERS:return {'CANCELLED'}
        self.bone=obj.get(nodes.BONE_PROP,'')
        if not self.bone:self.bone=obj.parent_bone
        values=native_nodes.values(obj)
        for key,(_label,default) in node_parameters.PARAMETERS[kind].items():
            setattr(self,kind+'_'+key,values.get(key,default))
        bone_names=[b.name for b in obj.parent.data.bones] if obj.parent and obj.parent.type=='ARMATURE' else []
        if kind=='ik':
            b0=int(values.get('bone_base',0));b1=int(values.get('bone_target',0))
            self.ik_bone_base_name=obj.get('sc2_m3_ik_bone_base') or (bone_names[b0] if 0<=b0<len(bone_names) else '')
            self.ik_bone_target_name=obj.get('sc2_m3_ik_bone_target') or (bone_names[b1] if 0<=b1<len(bone_names) else '')
        elif kind=='joint':
            import json
            jb=json.loads(obj['sc2_m3_joint_bones']) if 'sc2_m3_joint_bones' in obj else None
            b1=int(values.get('bone1',0));b2=int(values.get('bone2',0))
            self.joint_bone1_name=jb[0] if jb and len(jb)>=2 else (bone_names[b1] if 0<=b1<len(bone_names) else '')
            self.joint_bone2_name=jb[1] if jb and len(jb)>=2 else (bone_names[b2] if 0<=b2<len(bone_names) else '')
        return context.window_manager.invoke_props_dialog(self,width=500)
    def draw(self,context):
        from .blender import nodes,node_parameters,parameter_animation
        obj=context.object;kind=parameter_animation.node_kind(obj) or obj.get(nodes.NODE_PROP)
        self.layout.prop_search(self,'bone',obj.parent.data,'bones')
        if kind in ('particle','ribbon','projection','spline_ribbon'):
            for index,mat in enumerate(materials_for_model(obj.parent)):
                self.layout.label(text=f'{index}: {mat.name}',icon='MATERIAL')
        if kind=='ik':
            box=self.layout.box();box.label(text='IK 骨骼链按名选择（留空则使用下方索引）')
            box.prop_search(self,'ik_bone_base_name',obj.parent.data,'bones')
            box.prop_search(self,'ik_bone_target_name',obj.parent.data,'bones')
        elif kind=='joint':
            box=self.layout.box();box.label(text='关节双端骨骼按名选择（留空则使用下方索引）')
            box.prop_search(self,'joint_bone1_name',obj.parent.data,'bones')
            box.prop_search(self,'joint_bone2_name',obj.parent.data,'bones')
        elif kind=='physics':
            box=self.layout.box()
            box.label(text='物理材质：'+_enum_label(self.physics_physical_material,node_parameters.PHYSICS_MATERIALS))
            box.label(text='当前标志：'+_bit_summary(self.physics_flags,node_parameters.PHRB_FLAGS))
            box.label(text='全局力场：'+_bit_summary(self.physics_world_forces,node_parameters.WORLD_FORCE_CHANNELS))
        elif kind=='projection':
            box=self.layout.box()
            box.label(text='投射层：'+_enum_label(self.projection_layer,node_parameters.PROJECTOR_LAYERS))
            att=float(self.projection_attenuation_distance)
            att_txt=f'{(1.0-1.0/att)*100.0:.1f}%' if att>1.0 else '关闭'
            box.label(text=f'距离衰减：{att_txt}　静态：{"是" if int(self.projection_flags)&1 else "否"}')
        elif kind=='force':
            box=self.layout.box()
            box.label(text='标志：'+_bit_summary(self.force_flags,node_parameters.FOR_FLAGS))
            ch=int(self.force_channels)
            box.label(text=f'局部通道 0x{ch&0xffff:04x}　全局：'+_bit_summary(ch>>16,node_parameters.WORLD_FORCE_CHANNELS))
        elif kind=='light':
            box=self.layout.box()
            box.label(text='标志：'+_bit_summary(self.light_flags,node_parameters.LITE_FLAGS))
        elif kind=='billboard':
            box=self.layout.box()
            box.label(text='公告板模式：'+_enum_label(self.billboard_billboard_type,node_parameters.BILLBOARD_TYPES))
        if kind in ('particle','ribbon','spline_ribbon'):
            self.layout.prop(self,'page',expand=True)
            if kind=='particle' and self.page=='MAIN':
                self.layout.label(text='已启用标志：'+_bit_summary(self.particle_flags,node_parameters.PAR_FLAGS))
        for key in node_parameters.PARAMETERS[kind]:
            if kind=='physics' and 'sc2_m3_collision_shapes' in obj and key in ('shape','size'):continue
            if kind not in ('particle','ribbon','spline_ribbon') or node_parameters.group(key)==self.page:
                self.layout.prop(self,kind+'_'+key)
    def execute(self,context):
        from .blender import nodes,node_parameters,native_nodes,parameter_animation
        obj=context.object
        if not obj:return {'CANCELLED'}
        kind=parameter_animation.node_kind(obj) or obj.get(nodes.NODE_PROP)
        if kind not in node_parameters.PARAMETERS:return {'CANCELLED'}
        if self.bone not in obj.parent.data.bones:
            self.report({'ERROR'},'请选择有效的绑定骨骼');return {'CANCELLED'}
        values=native_nodes.values(obj)
        for key in node_parameters.PARAMETERS[kind]:
            if kind=='physics' and 'sc2_m3_collision_shapes' in obj and key in ('shape','size'):continue
            if not self.properties.is_property_set(kind+'_'+key):continue
            value=getattr(self,kind+'_'+key)
            values[key]=tuple(value) if hasattr(value,'__len__') else value
        bone_names=[b.name for b in obj.parent.data.bones]
        if kind=='ik':
            if self.properties.is_property_set('ik_bone_base_name') and self.ik_bone_base_name in bone_names:
                values['bone_base']=bone_names.index(self.ik_bone_base_name)
                obj['sc2_m3_ik_bone_base']=self.ik_bone_base_name
            if self.properties.is_property_set('ik_bone_target_name') and self.ik_bone_target_name in bone_names:
                values['bone_target']=bone_names.index(self.ik_bone_target_name)
                obj['sc2_m3_ik_bone_target']=self.ik_bone_target_name
        elif kind=='joint':
            if self.properties.is_property_set('joint_bone1_name') and self.joint_bone1_name in bone_names:
                values['bone1']=bone_names.index(self.joint_bone1_name)
            if self.properties.is_property_set('joint_bone2_name') and self.joint_bone2_name in bone_names:
                values['bone2']=bone_names.index(self.joint_bone2_name)
        if kind=='physics' and values['shape'] not in (0,1,2,3,4) and not (
                values['shape']==5 and native_nodes.identity(obj) and native_nodes.values(obj)['shape']==5):
            self.report({'ERROR'},'请选择基本形状或凸包')
            return {'CANCELLED'}
        native_nodes.set_values(obj,values,self.bone)
        return {'FINISHED'}


class SC2M3_OT_node_manage(bpy.types.Operator):
    bl_idname='sc2_m3.node_manage'
    bl_label='复制 / 删除 M3 节点'
    bl_options={'REGISTER','UNDO'}
    operation: EnumProperty(name='操作',items=[('COPY','复制为独立节点',''),('REMOVE','删除节点记录','')])
    def invoke(self,context,event):return context.window_manager.invoke_props_dialog(self)
    def execute(self,context):
        from .blender import native_nodes
        obj=context.object
        try:
            if self.operation=='COPY':
                clone=native_nodes.duplicate(obj);context.view_layer.objects.active=clone;clone.select_set(True)
            else:native_nodes.remove(obj)
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_physics_mesh(bpy.types.Operator):
    bl_idname='sc2_m3.physics_mesh'
    bl_label='碰撞网格'
    bl_options={'REGISTER','UNDO'}
    operation: EnumProperty(name='操作',items=[('PICK','拾取网格','保存独立的碰撞网格副本'),
        ('ADD','追加网格',''),('EDIT','编辑内部网格',''),('SAVE','保存网格编辑','')])
    source: StringProperty(name='源网格')
    max_vertices: IntProperty(name='凸包顶点上限',default=255,min=4,max=255)
    planar_angle: FloatProperty(name='合并平面夹角',subtype='ANGLE',default=.001,min=0,max=.5)
    def invoke(self,context,event):
        if self.operation in ('EDIT','SAVE'):return self.execute(context)
        return context.window_manager.invoke_props_dialog(self)
    def draw(self,context):
        self.layout.prop_search(self,'source',bpy.data,'objects')
        self.layout.prop(self,'max_vertices');self.layout.prop(self,'planar_angle')
    def execute(self,context):
        from .blender import physics_authoring as physics
        obj=context.object
        try:
            if self.operation=='EDIT':
                mesh=physics.edit_mesh(obj);bpy.ops.object.select_all(action='DESELECT')
                context.view_layer.objects.active=mesh;mesh.select_set(True)
            elif self.operation=='SAVE':
                target=bpy.data.objects.get(obj.get('sc2_m3_collision_edit',''))
                if target is None:raise ValueError('找不到碰撞网格的原节点')
                snapshot=obj.get('sc2_m3_collision_shape_snapshot')
                if snapshot is not None and snapshot!=target.get('sc2_m3_collision_shapes'):
                    raise ValueError('碰撞形状列表已修改，请重新打开网格编辑，避免写回错误形状')
                physics.pick_mesh(target,obj,index=obj.get('sc2_m3_collision_shape_index'));bpy.data.objects.remove(obj,do_unlink=True)
                context.view_layer.objects.active=target;target.select_set(True)
            else:
                physics.pick_mesh(obj,bpy.data.objects.get(self.source),self.operation=='ADD')
                obj['sc2_m3_convex_max']=self.max_vertices;obj['sc2_m3_convex_angle']=self.planar_angle
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_physics_shape(bpy.types.Operator):
    bl_idname='sc2_m3.physics_shape'
    bl_label='碰撞形状'
    bl_options={'REGISTER','UNDO'}
    operation: EnumProperty(items=[('SELECT','选择',''),('ADD','新增',''),('EDIT','编辑',''),('COPY','复制',''),('REMOVE','删除','')])
    index: IntProperty(default=0,min=0)
    kind: EnumProperty(name='形状',items=[(str(i),name,'') for i,name in enumerate(('盒体','球体','胶囊','圆柱','凸包','原生三角网格'))])
    size: FloatVectorProperty(name='半尺寸 / 半径、高度',size=3,default=(1,1,1),min=0)
    location: FloatVectorProperty(name='骨骼空间位置',subtype='TRANSLATION',size=3)
    rotation: FloatVectorProperty(name='骨骼空间旋转',subtype='EULER',size=3)
    scale: FloatVectorProperty(name='缩放',size=3,default=(1,1,1),min=.0001)
    def invoke(self,context,event):
        from .blender import physics_shapes as shapes
        from mathutils import Matrix
        if self.operation not in ('ADD','EDIT'):return self.execute(context)
        try:
            if self.operation=='EDIT':
                record=shapes.records(context.object)[self.index]
                self.kind=str(record['shape']);self.size=record['size']
                loc,rot,scale=Matrix(record['matrix']).decompose()
                self.location=loc;self.rotation=rot.to_euler();self.scale=scale
        except (ValueError,IndexError) as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self,width=430)
    def draw(self,context):
        for key in ('kind','size','location','rotation','scale'):self.layout.prop(self,key)
        if self.kind=='4':self.layout.label(text='新增凸包后请拾取碰撞网格')
        if self.kind=='5':self.layout.label(text='仅保留、复制或变换已有原生网格，不重新制造 BVH')
    def execute(self,context):
        from .blender import physics_shapes as shapes
        from mathutils import Matrix,Euler,Vector
        obj=context.object
        try:
            matrix=Matrix.LocRotScale(Vector(self.location),Euler(self.rotation).to_quaternion(),Vector(self.scale))
            if self.operation=='ADD':shapes.add(obj,int(self.kind),self.size,matrix)
            elif self.operation=='EDIT':shapes.edit(obj,self.index,kind=int(self.kind),size=self.size,matrix=matrix)
            elif self.operation=='COPY':shapes.duplicate(obj,self.index)
            elif self.operation=='REMOVE':shapes.remove(obj,self.index)
            else:
                items=shapes.records(obj)
                if not 0<=self.index<len(items):raise ValueError('碰撞形状索引无效')
                shapes.save(obj,items,self.index)
        except (ValueError,IndexError) as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


def draw_physics_shapes(layout,obj):
    from .blender import physics_shapes as shapes
    box=layout.box();box.label(text='刚体碰撞形状')
    try:items=shapes.records(obj)
    except (ValueError,RuntimeError) as error:
        box.label(text=str(error),icon='ERROR');return
    names=('盒体','球体','胶囊','圆柱','凸包','三角网格')
    active=int(obj.get(shapes.ACTIVE,0))
    for i,item in enumerate(items):
        row=box.row(align=True)
        op=row.operator('sc2_m3.physics_shape',text=f'{i+1}: {names[item["shape"]]}',depress=i==active)
        op.operation='SELECT';op.index=i
        for operation,icon in (('EDIT','PREFERENCES'),('COPY','DUPLICATE'),('REMOVE','X')):
            op=row.operator('sc2_m3.physics_shape',text='',icon=icon);op.operation=operation;op.index=i
    box.operator('sc2_m3.physics_shape',text='新增形状',icon='ADD').operation='ADD'


class SC2M3_OT_joint_frames(bpy.types.Operator):
    bl_idname='sc2_m3.joint_frames'
    bl_label='绑定关节双端坐标系'
    bl_options={'REGISTER','UNDO'}
    bone1: StringProperty(name='刚体骨骼 1')
    bone2: StringProperty(name='刚体骨骼 2')
    frame1: StringProperty(name='坐标系 1（留空使用关节物体）')
    frame2: StringProperty(name='坐标系 2（留空使用关节物体）')
    def invoke(self,context,event):return context.window_manager.invoke_props_dialog(self,width=450)
    def draw(self,context):
        for key in ('bone1','bone2'):self.layout.prop_search(self,key,context.object.parent.data,'bones')
        for key in ('frame1','frame2'):self.layout.prop_search(self,key,bpy.data,'objects')
    def execute(self,context):
        from .blender.physics_authoring import bind_joint
        try:
            frames=[]
            for name in (self.frame1,self.frame2):
                obj=bpy.data.objects.get(name)
                if name and obj is None:raise ValueError('参考坐标系物体不存在：'+name)
                frames.append(obj.matrix_world.copy() if obj else None)
            bind_joint(context.object,self.bone1,self.bone2,*frames)
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_joint_align(bpy.types.Operator):
    """Art Tools §18 Physics Joint 7 项参考系对齐与旋转工具"""
    bl_idname='sc2_m3.joint_align'
    bl_label='对齐物理关节坐标系'
    bl_options={'REGISTER','UNDO'}
    action: EnumProperty(name='操作',items=[
        ('RESET_AXIS','重置轴向为默认',''),
        ('ALIGN_POS_BONE1','位置对齐骨骼 1',''),
        ('ALIGN_POS_BONE2','位置对齐骨骼 2',''),
        ('ALIGN_ROT_BONE1','旋转对齐骨骼 1',''),
        ('ALIGN_ROT_BONE2','旋转对齐骨骼 2',''),
        ('ROTATE_FWD_90','绕前向轴旋转 90°',''),
        ('ROTATE_UP_90','绕上向轴旋转 90°',''),
    ],default='RESET_AXIS')
    def execute(self,context):
        from .blender.physics_authoring import align_joint
        try:
            b1,b2=align_joint(context.object,self.action)
        except ValueError as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        self.report({'INFO'},f'关节坐标系已更新（{b1} ↔ {b2}）')
        return {'FINISHED'}


def _update_turret_id_preset(self, context):
    if self.id_preset != 'CUSTOM':
        self.behavior = self.id_preset


def _update_turret_preset(self, context):
    from .blender import behaviour_rig
    preset = behaviour_rig.TURRET_PRESETS.get(self.preset)
    if preset:
        for k, v in preset.items():
            setattr(self, k, v)


class SC2M3_OT_turret_part(bpy.types.Operator):
    bl_idname='sc2_m3.turret_part'
    bl_label='炮塔部件与轴向'
    bl_options={'REGISTER','UNDO'}
    id_preset: EnumProperty(name='标准行为 ID',items=[
        ('CUSTOM','自定义',''),
        ('Turret_Behavior','Turret_Behavior（通用炮塔）',''),
        ('EyeLeft','EyeLeft',''),('EyeRight','EyeRight',''),
        ('EyeHead','EyeHead',''),('Chest','Chest',''),
        ('Turret_Left','Turret_Left',''),('Turret_Right','Turret_Right',''),
    ],default='CUSTOM',update=_update_turret_id_preset)
    behavior: StringProperty(name='行为名称',default='Turret_Behavior')
    bone: StringProperty(name='部件骨骼')
    operation: EnumProperty(name='操作',items=[('SET','添加 / 修改部件',''),('REMOVE_PART','移除部件',''),('REMOVE','删除行为',''),('RENAME','重命名行为','')])
    new_name: StringProperty(name='新名称')
    preset: EnumProperty(name='角度/权重预设',items=[
        ('CUSTOM','Custom（自定义）',''),
        ('SquintyEyes','SquintyEyes',''),('DefaultEyes','DefaultEyes',''),
        ('Default','Default',''),('Stiff','Stiff',''),('Med','Med',''),('Loose','Loose',''),
    ],default='CUSTOM',update=_update_turret_preset)
    axis_mode: EnumProperty(name='轴向对齐工具',items=[
        ('KEEP','保持当前轴向（或使用参考物体）',''),
        ('ALIGN_LOCAL','Align To Local（对齐骨骼局部）',''),
        ('ALIGN_WORLD','Align To World（对齐世界坐标）',''),
        ('POINT_AT','Point at a Node（指向参考物体）',''),
        ('FLIP_FORWARD','Flip Forward（翻转前向轴）',''),
        ('FLIP_UP','Flip Up（翻转上向轴）',''),
    ],default='KEEP')
    axis_object: StringProperty(name='轴向/指向参考物体（留空保留）')
    main: BoolProperty(name='主炮塔骨骼')
    group_id: IntProperty(name='炮塔组号',default=1,min=0,max=255)
    yaw_enabled: BoolProperty(name='启用偏航旋转 (Use Yaw)',default=True)
    pitch_enabled: BoolProperty(name='启用俯仰旋转 (Use Pitch)',default=True)
    yaw_weight: FloatProperty(name='偏航权重',default=1,min=0,max=1)
    pitch_weight: FloatProperty(name='俯仰权重',default=1,min=0,max=1)
    yaw_limited: BoolProperty(name='限制偏航')
    pitch_limited: BoolProperty(name='限制俯仰')
    yaw_min: FloatProperty(name='偏航下限',subtype='ANGLE',default=-3.14159)
    yaw_max: FloatProperty(name='偏航上限',subtype='ANGLE',default=3.14159)
    pitch_min: FloatProperty(name='俯仰下限',subtype='ANGLE',default=-1.5708)
    pitch_max: FloatProperty(name='俯仰上限',subtype='ANGLE',default=1.5708)
    def invoke(self,context,event):
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        if not self.bone:self.bone=arm.data.bones.active.name if arm.data.bones.active else arm.data.bones[0].name
        from .blender import behaviour_rig
        spec=behaviour_rig.configured(arm).get(self.behavior,{})
        values=spec.get('parts',{}).get(self.bone,spec)
        self.main=bool(values.get('main',not spec.get('bones') or spec['bones'][0]==self.bone))
        self.group_id=int(values.get('group_id',1))
        self.yaw_enabled = bool(values.get('yaw_enabled', True))
        self.pitch_enabled = bool(values.get('pitch_enabled', True))
        for key in ('yaw_weight','pitch_weight','yaw_min','yaw_max','pitch_min','pitch_max','yaw_limited','pitch_limited'):
            if key in values:setattr(self,key,values[key])
        return context.window_manager.invoke_props_dialog(self,width=460)
    def draw(self,context):
        self.layout.prop(self,'id_preset')
        self.layout.prop(self,'behavior');self.layout.prop(self,'operation')
        if self.operation=='RENAME':self.layout.prop(self,'new_name');return
        if self.operation=='REMOVE':return
        self.layout.prop_search(self,'bone',model(context).data,'bones')
        if self.operation=='REMOVE_PART':return
        self.layout.prop(self,'preset')
        self.layout.prop(self,'axis_mode')
        if self.axis_mode in ('KEEP','POINT_AT'):
            self.layout.prop_search(self,'axis_object',bpy.data,'objects')
        self.layout.prop(self,'group_id');self.layout.prop(self,'main')
        for axis in ('yaw','pitch'):
            self.layout.prop(self,axis+'_enabled')
            if getattr(self,axis+'_enabled'):
                self.layout.prop(self,axis+'_weight');self.layout.prop(self,axis+'_limited')
                if getattr(self,axis+'_limited'):
                    self.layout.prop(self,axis+'_min');self.layout.prop(self,axis+'_max')
    def execute(self,context):
        from .blender import behaviour_rig
        arm=model(context)
        try:
            if self.operation=='REMOVE':behaviour_rig.remove_behavior(arm,self.behavior)
            elif self.operation=='RENAME':behaviour_rig.rename_behavior(arm,self.behavior,self.new_name)
            else:
                values={k:getattr(self,k) for k in ('main','group_id','yaw_enabled','pitch_enabled',
                        'yaw_weight','pitch_weight','yaw_min','yaw_max','pitch_min','pitch_max','yaw_limited','pitch_limited')}
                existing = behaviour_rig.configured(arm).get(self.behavior,{}).get('parts',{}).get(self.bone,{})
                if self.axis_mode != 'KEEP':
                    target = bpy.data.objects.get(self.axis_object) if self.axis_object else None
                    values['forward'] = behaviour_rig.orient_part_matrix(
                        arm, self.bone, self.axis_mode, target_obj=target,
                        current_forward=existing.get('forward'))
                elif self.axis_object:
                    obj=bpy.data.objects.get(self.axis_object)
                    if obj is None or self.bone not in arm.data.bones:raise ValueError('轴向参考物体或骨骼不存在')
                    from .blender.convert import rot_fix_matrix_transpose
                    frame=(arm.matrix_world@arm.pose.bones[self.bone].matrix@rot_fix_matrix_transpose).inverted()@obj.matrix_world
                    values['forward']=[v for row in frame.to_quaternion().to_matrix().to_4x4().transposed() for v in row]
                behaviour_rig.set_part(arm,self.behavior,self.bone,values,self.operation=='REMOVE_PART')
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_turret_preview(bpy.types.Operator):
    bl_idname='sc2_m3.turret_preview'
    bl_label='炮塔权重与轴向预览'
    bl_options={'REGISTER','UNDO'}
    behavior: StringProperty(name='行为名称',default='Turret_Behavior')
    target: StringProperty(name='瞄准目标')
    disable: BoolProperty(name='清除预览',default=False)
    def invoke(self,context,event):
        if self.disable:return self.execute(context)
        return context.window_manager.invoke_props_dialog(self,width=420)
    def draw(self,context):
        self.layout.prop(self,'behavior');self.layout.prop_search(self,'target',context.scene,'objects')
        self.layout.label(text='按当前动画姿态计算；权重为 0 时不绕该轴转动')
    def execute(self,context):
        from .blender import turret_preview
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        try:
            if self.disable:turret_preview.clear(arm)
            else:turret_preview.build(context,arm,self.behavior,context.scene.objects.get(self.target))
        except (ValueError,RuntimeError) as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_camera_target(bpy.types.Operator):
    bl_idname='sc2_m3.camera_target'
    bl_label='相机目标与动画烘焙'
    bl_options={'REGISTER','UNDO'}
    target: StringProperty(name='目标物体')
    bake: BoolProperty(name='烘焙到当前片段',default=False)
    start: IntProperty(name='开始帧')
    end: IntProperty(name='结束帧')
    def invoke(self,context,event):
        self.start=context.scene.frame_start;self.end=context.scene.frame_end
        from .blender.camera_target import CONSTRAINT
        constraint=context.object.constraints.get(CONSTRAINT)
        if constraint and constraint.target:self.target=constraint.target.name
        return context.window_manager.invoke_props_dialog(self)
    def draw(self,context):
        self.layout.prop_search(self,'target',bpy.data,'objects');self.layout.prop(self,'bake')
        if self.bake:self.layout.prop(self,'start');self.layout.prop(self,'end')
    def execute(self,context):
        from .blender import camera_target,animations
        camera=context.object;arm=model(context)
        try:
            camera_target.bind(camera,bpy.data.objects.get(self.target))
            if self.bake:
                action=arm.animation_data.action if arm.animation_data else None
                if action is None:raise ValueError('请选择模型动画片段')
                camera_target.bake(context,camera,action.get(animations.CLIP_PROP,action.name),self.start,self.end)
        except (ValueError,RuntimeError) as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_particle_copy(bpy.types.Operator):
    bl_idname='sc2_m3.particle_copy'
    bl_label='添加粒子复制系统'
    bl_options={'REGISTER','UNDO'}
    bone: StringProperty(name='副本骨骼')
    def invoke(self,context,event):
        self.bone=context.object.parent_bone
        return context.window_manager.invoke_props_dialog(self)
    def draw(self,context):self.layout.prop_search(self,'bone',context.object.parent.data,'bones')
    def execute(self,context):
        from .blender import particle_authoring
        try:obj=particle_authoring.add_copy(context,context.object,self.bone)
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        for selected in context.selected_objects:selected.select_set(False)
        obj.select_set(True);context.view_layer.objects.active=obj
        return {'FINISHED'}


class SC2M3_OT_particle_mesh(bpy.types.Operator):
    bl_idname='sc2_m3.particle_mesh'
    bl_label='网格发射源'
    bl_options={'REGISTER','UNDO'}
    source: StringProperty(name='模型网格')
    append: BoolProperty(name='追加到现有发射区域')
    def invoke(self,context,event):return context.window_manager.invoke_props_dialog(self)
    def draw(self,context):
        self.layout.prop_search(self,'source',bpy.data,'objects');self.layout.prop(self,'append')
        self.layout.label(text='顶点色红通道决定发射概率；全黑区域不发射')
    def execute(self,context):
        from .blender import particle_authoring
        try:particle_authoring.bind_mesh(context.object,bpy.data.objects.get(self.source),self.append)
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_particle_spline(bpy.types.Operator):
    """Art Tools §19 Spline Emitter: 绑定曲线作为粒子样条发射源"""
    bl_idname='sc2_m3.particle_spline'
    bl_label='样条发射源 (Spline)'
    bl_options={'REGISTER','UNDO'}
    curve: StringProperty(name='曲线物体 (Curve)')
    def invoke(self,context,event):
        from .blender import particle_authoring
        self.curve=str(context.object.get(particle_authoring.SPLINE,''))
        return context.window_manager.invoke_props_dialog(self,width=420)
    def draw(self,context):
        self.layout.prop_search(self,'curve',bpy.data,'objects')
        self.layout.label(text='绑定后自动设为 Spline 发射（emit_shape=6），导出采样点至 SVC3')
    def execute(self,context):
        from .blender import particle_authoring
        try:particle_authoring.bind_spline(context.object,bpy.data.objects.get(self.curve))
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_particle_models(bpy.types.Operator):
    """Art Tools §19 Model Particles: 配置发射的外部 M3 模型路径列表 (SCHR)"""
    bl_idname='sc2_m3.particle_models'
    bl_label='模型粒子路径 (Model Particles)'
    bl_options={'REGISTER','UNDO'}
    paths: StringProperty(name='模型路径（分号分隔）',default='')
    swap_yz: BoolProperty(name='交换模型 Y/Z 轴 (Swap YZ)',default=False)
    def invoke(self,context,event):
        import json
        from .blender import particle_authoring,native_nodes
        raw=context.object.get(particle_authoring.MODELS,'[]')
        try:items=json.loads(raw)
        except Exception:items=[]
        self.paths=';'.join(items)
        flags=int(native_nodes.values(context.object).get('flags',0))
        self.swap_yz=bool(flags&particle_authoring.FLAG_SWAP_YZ_MODELS)
        return context.window_manager.invoke_props_dialog(self,width=480)
    def draw(self,context):
        self.layout.prop(self,'paths')
        self.layout.prop(self,'swap_yz')
        self.layout.label(text='示例：Assets/Effects/Debris01.m3;Assets/Effects/Debris02.m3（留空则关闭）')
    def execute(self,context):
        from .blender import particle_authoring
        parts=[p.strip() for p in self.paths.replace('\n',';').split(';') if p.strip()]
        try:cleaned=particle_authoring.set_models(context.object,parts,swap_yz=self.swap_yz)
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        self.report({'INFO'},f'已设置 {len(cleaned)} 个模型粒子路径')
        return {'FINISHED'}


class SC2M3_OT_particle_auto_max(bpy.types.Operator):
    """Art Tools §19 Auto Max Particles: 根据速率、寿命与喷发数自动估算最大粒子数"""
    bl_idname='sc2_m3.particle_auto_max'
    bl_label='自动估算最大粒子数 (Auto Max)'
    bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        from .blender import particle_authoring
        try:estimate=particle_authoring.auto_max_particles(context.object)
        except ValueError as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        self.report({'INFO'},f'最大粒子数已更新为 {estimate}')
        return {'FINISHED'}


class SC2M3_OT_physics_preview(bpy.types.Operator):
    bl_idname='sc2_m3.physics_preview'
    bl_label='物理与关节预览'
    bl_options={'REGISTER','UNDO'}
    disable: BoolProperty(name='清除预览',default=False)
    def execute(self,context):
        from .blender import physics_preview
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        try:
            if self.disable:physics_preview.clear(arm)
            else:physics_preview.build(context,arm)
        except (ValueError,RuntimeError) as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


class SC2M3_OT_behavior_preview(bpy.types.Operator):
    bl_idname='sc2_m3.behavior_preview'
    bl_label='Billboard / IK 预览'
    bl_options={'REGISTER','UNDO'}
    disable: BoolProperty(name='清除预览',default=False)
    terrain: StringProperty(name='IK 地形（留空可手动移动目标）')
    def invoke(self,context,event):
        if self.disable:return self.execute(context)
        return context.window_manager.invoke_props_dialog(self,width=460)
    def draw(self,context):
        self.layout.prop_search(self,'terrain',bpy.data,'objects')
        self.layout.label(text='地形模式按当前片段烘焙，修改地形或参数后重新预览')
    def execute(self,context):
        from .blender import behavior_preview
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        try:
            if self.disable:behavior_preview.clear(arm)
            else:
                terrain=bpy.data.objects.get(self.terrain) if self.terrain else None
                if self.terrain and terrain is None:raise ValueError('IK 地形不存在：'+self.terrain)
                behavior_preview.build(context,arm,terrain=terrain)
        except (ValueError,RuntimeError) as error:self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


def materials_for_model(arm):
    from .blender.scene_model import candidate_meshes,_materials_of
    return _materials_of(candidate_meshes(arm))


class SC2M3_OT_effect_transform(bpy.types.Operator):
    bl_idname='sc2_m3.effect_transform'
    bl_label='特效独立变换'
    bl_options={'REGISTER','UNDO'}
    operation: EnumProperty(items=[('ENABLE','启用独立变换',''),
        ('BIND','关联物体动作到片段',''),('DEFAULT','记录默认变换','')])
    clip: StringProperty(name='模型片段')

    def invoke(self,context,event):
        from .blender import animations
        arm=model(context)
        if self.operation!='BIND':return self.execute(context)
        if arm and arm.animation_data and arm.animation_data.action:
            action=arm.animation_data.action
            self.clip=action.get(animations.CLIP_PROP,action.name)
        return context.window_manager.invoke_props_dialog(self,width=450)

    def draw(self,context):
        from .blender import animations
        self.layout.prop(self,'clip')
        arm=model(context)
        if arm:
            for action,_slot in animations.model_actions(arm):
                self.layout.label(text=action.get(animations.CLIP_PROP,action.name))

    def execute(self,context):
        from .blender import effect_transforms
        obj=context.object
        if obj is None:return {'CANCELLED'}
        try:
            if self.operation=='BIND':effect_transforms.bind_action(obj,model(context),self.clip)
            else:
                effect_transforms.enable(obj)
                if self.operation=='DEFAULT':effect_transforms.capture_default(obj)
        except ValueError as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        return {'FINISHED'}


def draw_effect_transform(layout,context):
    from .blender import effect_transforms,nodes
    obj=context.object
    if not effect_transforms.supported(obj):return
    if not obj.get(effect_transforms.ENABLED):
        op=layout.operator('sc2_m3.effect_transform',text='启用特效独立变换',icon='EMPTY_AXIS')
        op.operation='ENABLE'
        return
    box=layout.box()
    box.prop(obj,'["'+effect_transforms.ENABLED+'"]',text='导出物体独立变换')
    box.label(text='移动/旋转/缩放此物体；动画先关联模型片段')
    if nodes.NODE_PROP not in obj:
        box.label(text='原骨骼动画保留，物体偏移单独导出')
    action=obj.animation_data.action if obj.animation_data else None
    box.label(text='物体当前片段：'+(action.get('sc2_m3_clip','未关联') if action else '静态'))
    row=box.row(align=True)
    row.operator('sc2_m3.effect_transform',text='关联物体动作到片段').operation='BIND'
    row.operator('sc2_m3.effect_transform',text='记录默认变换').operation='DEFAULT'


class SC2M3_OT_particle_collision_targets(bpy.types.Operator):
    bl_idname='sc2_m3.particle_collision_targets'
    bl_label='粒子静态碰撞表面'
    bl_options={'REGISTER','UNDO'}
    terrain: StringProperty(name='地形网格')
    objects: StringProperty(name='碰撞体集合')
    def invoke(self,context,event):
        from .blender import particle_collisions as collision
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        self.terrain=arm.get(collision.TERRAIN,'');self.objects=arm.get(collision.OBJECTS,'')
        return context.window_manager.invoke_props_dialog(self,width=440)
    def draw(self,context):
        self.layout.prop_search(self,'terrain',context.scene,'objects')
        self.layout.prop_search(self,'objects',bpy.data,'collections')
        self.layout.label(text='预览与烘焙使用当前静态表面；粒子需开启碰撞标志')
    def execute(self,context):
        from .blender import particle_collisions as collision
        arm=model(context)
        if arm is None:return {'CANCELLED'}
        ground=context.scene.objects.get(self.terrain)
        if self.terrain and (ground is None or ground.type!='MESH'):
            self.report({'ERROR'},'请选择场景中的地形网格');return {'CANCELLED'}
        if self.objects and bpy.data.collections.get(self.objects) is None:
            self.report({'ERROR'},'碰撞体集合不存在');return {'CANCELLED'}
        arm[collision.TERRAIN]=self.terrain;arm[collision.OBJECTS]=self.objects
        return {'FINISHED'}


class SC2M3_OT_batch_convert(bpy.types.Operator):
    bl_idname='sc2_m3.batch_convert'
    bl_label='按模型组批量转换 M3'
    bl_options={'REGISTER'}
    directory: StringProperty(name='输出目录',subtype='DIR_PATH')
    pivot: BoolProperty(name='将各组轴心移至原点',default=True)
    export_animation: BoolProperty(name='导出骨架动画',default=True)

    def invoke(self,context,event):
        context.window_manager.fileselect_add(self);return {'RUNNING_MODAL'}

    def execute(self,context):
        from .blender import batch_conversion
        try:
            paths=batch_conversion.convert(context,context.selected_objects,self.directory,self.pivot,self.export_animation)
        except Exception as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        self.report({'INFO'},f'已批量导出 {len(paths)} 个模型');return {'FINISHED'}


class SC2M3_OT_recover_export(bpy.types.Operator):
    bl_idname='sc2_m3.recover_export'
    bl_label='恢复中断的导出'
    filepath: StringProperty(name='恢复日志',subtype='FILE_PATH')
    filter_glob: StringProperty(default='.sc2_transaction_*.json',options={'HIDDEN'})
    extra_root: StringProperty(name='额外输出根目录',subtype='DIR_PATH',description='输出/Mod 目录位于日志目录以外时填写；仅恢复这些目录内的文件')

    def invoke(self,context,event):
        context.window_manager.fileselect_add(self);return {'RUNNING_MODAL'}

    def execute(self,context):
        from .blender.export_transaction import recover
        try:count=recover(bpy.path.abspath(self.filepath),[bpy.path.abspath(self.extra_root)] if self.extra_root else [])
        except (ValueError,OSError,KeyError,TypeError) as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        self.report({'INFO'},f'已处理 {count} 个输出文件；源场景请使用最后保存的版本');return {'FINISHED'}


from .blender.node_parameters import PARAMETERS
for _kind,_fields in PARAMETERS.items():
    for _key,(_label,_default) in _fields.items():
        if isinstance(_default,tuple):
            _property=FloatVectorProperty(name=_label,size=len(_default),default=_default,
                subtype='COLOR' if (len(_default)==4 or (len(_default)==3 and 'color' in _key)) else 'NONE')
        elif isinstance(_default,int):
            _property=IntProperty(name=_label,default=_default,min=min(0,_default))
        else:
            _property=FloatProperty(name=_label,default=_default)
        SC2M3_OT_node_settings.__annotations__[_kind+'_'+_key]=_property

CLASSES=(SC2M3_OT_bone_remove,SC2M3_OT_bone_add,SC2M3_OT_bone_rename,SC2M3_OT_creep_material,SC2M3_OT_special_material,SC2M3_OT_composite_section,SC2M3_OT_material_bake,SC2M3_OT_material_preview,SC2M3_OT_standard_settings,SC2M3_OT_material_layer,SC2M3_OT_volume_add,
         SC2M3_OT_recover_export,SC2M3_OT_batch_convert,SC2M3_OT_particle_collision_targets,
         SC2M3_OT_particle_copy,SC2M3_OT_camera_target,SC2M3_OT_turret_preview,
         SC2M3_OT_volume_update,SC2M3_OT_node_settings,SC2M3_OT_effect_transform,SC2M3_OT_node_manage,
         SC2M3_OT_physics_shape,SC2M3_OT_physics_mesh,SC2M3_OT_joint_frames,SC2M3_OT_joint_align,SC2M3_OT_node_preview,SC2M3_OT_turret_part,SC2M3_OT_particle_mesh,SC2M3_OT_particle_spline,SC2M3_OT_particle_models,SC2M3_OT_particle_auto_max,SC2M3_OT_physics_preview,SC2M3_OT_behavior_preview)
