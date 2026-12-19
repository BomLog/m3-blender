"""Editable static parameters shared by node creation and its properties dialog."""

# Keys are the actual M3 fields, except the existing camera/material aliases.
PARAMETERS = {
    'particle_copy':{'emit_rate':('每秒发射数',10.),'emit_count':('喷发数量',0)},
    'light': {'shape':('类型 0方向 / 1点 / 2聚光',1), 'color':('颜色',(1.,.9,.7)),
              'intensity':('强度',2.), 'attenuation_near':('近衰减',0.),
              'attenuation_far':('远衰减',10.),'hotspot':('热点角',0.5),'falloff':('衰减角',1.)},
    'camera': {'fov':('视场角',45.),'near':('近裁剪',.1),'far':('远裁剪',1000.)},
    'force': {'force_type':('类型 0方向 / 1径向 / 2阻尼 / 3涡旋',1),
              'shape':('形状 0球 / 1柱 / 2盒 / 3半球 / 4锥顶',0),
              'channels':('通道掩码：低16位局部 / 高16位世界',512),
              'flags':('标志：1衰减 / 2高度渐变 / 4无限范围',0),
              'strength':('强度',0.),'width':('宽',1.),'height':('高',1.),'length':('长',1.)},
    'projection': {'material':('M3 材质索引',0),'projection_type':('投影类型',0),
                   'fov':('视场角',45.),'aspect':('宽高比',1.),'near':('近裁剪',.1),'far':('远裁剪',10.)},
    'particle': {'material':('M3 材质索引',0),'emit_shape':('发射形状',0),
                 'emit_max':('最大粒子数',100),'emit_rate':('每秒发射数',0.),
                 'emit_shape_size':('发射区域尺寸',(1.,1.,1.)),
                 'emit_shape_radius':('发射区域半径',1.),
                 'emit_speed':('速度',1.),'lifespan':('寿命',1.),
                 'size':('开始 / 中间 / 结束大小',(1.,1.,1.)),
                 'color_init':('开始颜色',(1.,1.,1.,1.)),
                 'color_mid':('中间颜色',(1.,1.,1.,1.)),
                 'color_end':('结束颜色',(1.,1.,1.,0.))},
    'ribbon': {'material':('M3 材质索引',0),'ribbon_type':('丝带类型',0),
               'lifespan':('寿命',1.),'length':('长度',1.),'scale':('宽度变化',(1.,1.,1.)),
               'color_base':('根部颜色',(1.,1.,1.,1.)),
               'color_mid':('中间颜色',(1.,1.,1.,1.)),
               'color_tip':('末端颜色',(1.,1.,1.,0.))},
    'physics': {'shape':('形状 0盒 / 1球 / 2胶囊 / 3圆柱 / 4凸包',0),
                'physical_material':('物理材质编号',0),'priority':('模拟优先级',0),
                'size':('半尺寸 / 半径、高度',(1.,1.,1.)), 'simulation_type':('状态 0静态 / 1活动',1),
                'unknown8de065e8':('活动动态状态（0关键帧 / 1物理）',0),
                'mass':('质量',100.),'friction':('摩擦',.7),'bounce':('弹性',.1),
                'damping_linear':('线性阻尼',.001),'damping_angular':('角阻尼',.001),
                'gravity_factor':('重力系数',1.),'flags':('标志 1碰撞 / 4堆叠 / 64继承状态 / 256忽略Simulate / 512自定义材质',9),
                'local_forces':('局部力场掩码',0),'world_forces':('全局力场掩码',0)},
    'joint': {'joint_type':('类型 0球 / 1铰链 / 2锥 / 3固定',0),'bone1':('骨骼 1 索引',0),
              'bone2':('骨骼 2 索引',0),'limit_bool':('启用限制 0/1',0),
              'limit_min':('最小角度（弧度）',-1.),'limit_max':('最大角度（弧度）',1.),
              'limit_angle':('限制角（弧度）',0.),'friction_bool':('启用摩擦 0/1',0),
              'friction':('摩擦',.2),'damping_ratio':('阻尼比',.7),'angular_frequency':('角频率',5.),
              'shape_collision_value':('启用形状碰撞 (Use Shape Collision)',0),
              'break_threshold':('断裂阈值 (Break Threshold)',1.)},
}
PARAMETERS['spline_ribbon'] = dict(PARAMETERS['ribbon'],velocity=('控制点速度',4.))
PARAMETERS['spline_ribbon'].update(scale_anim_mid=('大小中点位置',.5),
    color_anim_mid=('颜色中点位置',.5),alpha_anim_mid=('透明度中点位置',.5))

# Documented controls whose static values were previously reachable only through
# animation references. Unknown and explicitly unused Art Tools fields stay out.
PARAMETERS['camera'].update(use_vertical_fov=('使用垂直视角',1),focal_depth=('焦点距离',10.),
    falloff_start=('景深近过渡',1.),falloff_end=('景深远过渡',20.),depth_of_field=('景深强度',0.),clip2=('阴影裁剪',100.))
PARAMETERS['light'].update(flags=('1阴影 / 2高光 / 4AO / 8不透明 / 16透明',10),
    spec_color=('高光颜色',(1.,1.,1.)),spec_intensity=('高光强度',1.),lod_cut=('光照 LOD',0),shadow_lod_cut=('阴影 LOD',0))
PARAMETERS['projection'].update(offset=('体积偏移',(0.,0.,0.)),pitch=('俯仰',0.),yaw=('偏航',0.),roll=('旋转',0.),
    box_offset_z_bottom=('盒体底部',-1.),box_offset_z_top=('盒体顶部',1.),
    box_offset_x_left=('盒体左侧',-1.),box_offset_x_right=('盒体右侧',1.),
    box_offset_y_front=('盒体前侧',-1.),box_offset_y_back=('盒体后侧',1.),
    falloff=('边缘衰减',0.),alpha_init=('开始透明度',0.),alpha_mid=('保持透明度',1.),alpha_end=('结束透明度',0.),
    lifetime_attack=('淡入秒数',0.),lifetime_attack_to=('淡入随机上限',0.),
    lifetime_hold=('保持秒数',1.),lifetime_hold_to=('保持随机上限',1.),
    lifetime_decay=('淡出秒数',1.),lifetime_decay_to=('淡出随机上限',1.),
    attenuation_distance=('距离衰减',0.),active=('启用',1),layer=('投影层',0),lod_reduce=('降级阈值',0),lod_cut=('裁剪阈值',0),flags=('投影标志',0))
PARAMETERS['particle'].update(emit_type=('初速度 0固定 / 1径向 / 2Z轴 / 3随机 / 4网格法线',0),
    particle_type=('实例形状 0公告板 / 1拖尾 / 2方向 / 3世界 / 4单轴 / 5地面 / 6地面方向 / 7发射器 / 8碰撞法线 / 9固定',0),
    emit_speed_randomize=('启用速度范围',0),emit_speed_random=('速度上限',1.),
    emit_angle_x=('发射偏航',0.),emit_angle_y=('发射俯仰',0.),emit_spread_x=('水平散布',0.),emit_spread_y=('垂直散布',0.),
    lifespan_randomize=('启用寿命范围',0),lifespan_random=('寿命上限',1.),
    emit_shape_size_cutout=('内部区域尺寸',(0.,0.,0.)),emit_shape_radius_cutout=('内部半径',0.),
    emit_count=('喷发数量',0),distance_limit=('消隐距离',0.),
    size_anim_mid=('大小中点',.5),color_anim_mid=('颜色中点',.5),alpha_anim_mid=('透明度中点',.5),rotation_anim_mid=('旋转中点',.5),
    size_hold=('大小 Hold',0.),color_hold=('颜色 Hold',0.),alpha_hold=('透明度 Hold',0.),rotation_hold=('旋转 Hold',0.),
    size_smoothing=('大小插值 0线性 / 1平滑 / 2贝塞尔 / 3线性Hold / 4贝塞尔Hold',0),
    color_smoothing=('颜色插值',0),rotation_smoothing=('旋转插值',0),
    size_randomize=('随机大小',0),size2=('随机大小上限',(1.,1.,1.)),
    rotation=('开始 / 中间 / 结束旋转',(0.,0.,0.)),rotation_randomize=('随机旋转',0),rotation2=('随机旋转上限',(0.,0.,0.)),
    color_randomize=('随机颜色',0),alpha_randomize=('随机透明度',0),
    color2_init=('随机开始 RGBA',(1.,1.,1.,1.)),color2_mid=('随机中间 RGBA',(1.,1.,1.,1.)),color2_end=('随机结束 RGBA',(1.,1.,1.,0.)),
    mass=('质量',.001),mass_randomize=('随机质量',0),mass2=('质量上限',1.),mass_size_factor=('质量随大小变化',0.),
    gravity=('重力',0.),drag=('阻力',0.),world_space=('世界空间发射',0),local_forces=('局部力场掩码',0),world_forces=('世界力场掩码',0),
    noise_amplitude=('噪波振幅',0.),noise_frequency=('噪波频率',0.),noise_cohesion=('噪波聚合',0.),noise_edge=('噪波边缘',0.),
    parent_velocity=('继承速度比例',0.),instance_tail=('拖尾长度比例',1.),instance_direction=('实例方向',(0.,0.,1.)),
    flags=('粒子标志位',0),uv_flipbook_cols=('翻页列数',1),uv_flipbook_rows=('翻页行数',1),
    uv_flipbook_start_init_index=('开始段首格',0),uv_flipbook_start_stop_index=('开始段末格',0),
    uv_flipbook_end_init_index=('结束段首格',0),uv_flipbook_end_stop_index=('结束段末格',0),
    uv_flipbook_start_lifespan_factor=('翻页分段位置',.5),bounce=('回弹',0.),friction=('摩擦',0.),
    collide_system=('碰撞生成粒子索引（-1关闭）',-1),collide_emit_min=('碰撞最少生成数',0),collide_emit_max=('碰撞最多生成数',0),
    collide_emit_chance=('碰撞生成概率',0.),collide_emit_energy=('碰撞能量',0.),collide_events_cull=('碰撞事件上限',0),
    collide_splat=('碰撞投影索引（-1关闭）',-1),collide_splat_chance=('碰撞投影概率',0.),
    trail_system=('拖尾粒子索引（-1关闭）',-1),trail_chance=('拖尾生成概率',0.),trail_rate=('拖尾生成速率',0.),
    wind_multiplier=('风力倍率',0.),lod_reduce=('降级阈值',2),lod_cut=('裁剪阈值',0),
    instance_distance=('固定模式距离 (Instance Distance)',1.),
    rotation_flags=('旋转/杂项标志 1UV2随机 / 2相对中末 / 4消隐球 / 8仅XY / 16继承缩放 / 128随机轴',0),
    phase_shift=('叠加相位偏移',0.),
    world_forces_mass_mult=('全局力场质量倍率',1.),
    uv_ss_threshold=('屏幕空间阈值 (SS Threshold)',0.),
    uv_ss_offset=('屏幕空间 UV 偏移',(0.,0.)),
    uv_ss_angle=('屏幕空间 UV 旋转',(0.,0.,0.)),
    uv_ss_tiling=('屏幕空间 UV 平铺',(1.,1.)),
    spline_bounds_min=('样条发射下限 (0–1)',0.),
    spline_bounds_max=('样条发射上限 (0–1)',1.))
for prefix,title in (('pitch','俯仰'),('yaw','偏航'),('speed','速度'),('size','大小'),('alpha','透明度'),
                     ('color','颜色'),('rotation','旋转'),('spread_x','水平散布'),('spread_y','垂直散布')):
    for suffix,label,value in (('shape','波形 0关闭 / 1正弦 / 2余弦 / 3锯齿 / 4方波 / 5噪声',0),('amplitude','振幅',0.),('frequency','频率',0.)):
        PARAMETERS['particle'][prefix+'_var_'+suffix]=(title+'叠加 '+label,value)
for kind in ('ribbon','spline_ribbon'):
    PARAMETERS[kind].update(speed=('速度',1.),speed2=('速度范围上限',1.),lifespan2=('寿命范围上限',1.),
        additional_flags=('范围/空间标志 1速度 / 2寿命 / 4质量 / 8世界',0),yaw=('偏航',0.),pitch=('俯仰',0.),
        scale_anim_mid=('大小中点',.5),color_anim_mid=('颜色中点',.5),alpha_anim_mid=('透明度中点',.5),twist_anim_mid=('扭转中点',.5),
        scale_anim_mid_time=('大小 Hold',0.),color_anim_mid_time=('颜色 Hold',0.),alpha_anim_mid_time=('透明度 Hold',0.),twist_anim_mid_time=('扭转 Hold',0.),
        scale_smoothing=('大小插值',0),color_smoothing=('颜色插值',0),twist=('开始 / 中间 / 结束扭转',(0.,0.,0.)),
        cull_method=('消隐方式 0寿命 / 1长度',1),divisions=('分段密度',10.),sides=('截面边数',6),star_ratio=('星形内径比例',.5),
        gravity=('重力',0.),drag=('阻力',0.),mass=('质量',1.),mass2=('质量范围上限',1.),mass_size_factor=('质量随大小变化',0.),
        local_forces=('局部力场掩码',0),world_forces=('全局力场掩码',0),world_forces_mass_mult=('力场质量倍率',1.),
        noise_amplitude=('噪波振幅',0.),noise_frequency=('噪波频率',0.),noise_cohesion=('噪波聚合/速度',0.),noise_edge=('噪波边缘',0.),
        flags=('丝带标志位',0),active=('启用',1),friction=('摩擦',0.),bounce=('回弹',0.),
        parent_velocity=('继承速度比例',0.),phase_shift=('叠加相位',0.),lod_reduce=('降级阈值',2),lod_cut=('裁剪阈值',0))
    for prefix,title in (('yaw','偏航'),('pitch','俯仰'),('length','长度'),('scale','宽度'),('alpha','透明度')):
        for suffix,label,value in (('shape','波形 0关闭 / 1正弦 / 2余弦 / 3锯齿 / 4方波 / 5噪声',0),('amplitude','振幅',0.),('frequency','频率',0.)):
            PARAMETERS[kind][prefix+'_var_'+suffix]=(title+'叠加 '+label,value)

PARAMETERS['warp']={'radius':('扭曲半径',1.),'strength':('扭曲强度',1.)}
PARAMETERS['shadow_box']={'length':('阴影区域长度',10.),'width':('阴影区域宽度',10.),'height':('阴影区域高度',10.)}
PARAMETERS['billboard']={'billboard_type':('0世界X / 1世界Y / 2世界Z / 3局部X / 4局部Y / 5局部Z / 6完整',6),
    'camera_look_at':('朝向相机位置（关闭则平行视平面）',1)}
PARAMETERS['ik']={'bone_base':('IK 起点骨骼索引',0),'bone_target':('IK 末端骨骼索引',2),
    'search_up':('向上搜索',1.),'search_down':('向下搜索',1.),'search_speed':('搜索速度',1.),'goal_threshold':('目标容差',.01)}

#: Verified PHRB.physical_material enum (22 SC2 physical materials)
PHYSICS_MATERIALS = (
    (0, 'Metal Heavy（重金属）'), (1, 'Metal Light（轻金属）'), (2, 'Metal Protoss（星灵金属）'),
    (3, 'Rock（岩石）'), (4, 'Flesh（血肉）'), (5, 'Bone（骨骼）'), (6, 'LightArmor（轻甲）'),
    (7, 'Sand（沙地）'), (8, 'Dirt（泥土）'), (9, 'Water（水）'), (10, 'Lava（熔岩）'),
    (11, 'Creep（菌毯）'), (12, 'Plastic（塑料）'), (13, 'Rubber（橡胶）'), (14, 'Wood（木头）'),
    (15, 'Snow（雪）'), (16, 'Ice（冰）'), (17, 'Paper（纸）'), (18, 'Cloth Heavy（厚布）'),
    (19, 'Cloth Light（轻布）'), (20, 'Hair（毛发）'), (21, 'EnergyShield（能量护盾）'),
)

#: Verified PROJ.layer enum (10 SC2 Splat layers)
PROJECTOR_LAYERS = (
    (0, 'Material UI'), (1, 'Power'), (2, 'AOE'), (3, 'Building'),
    (4, 'Layer 3'), (6, 'Layer 2'), (7, 'Layer 1'),
    (8, 'Layer 0 (Under Creep)'), (11, 'Underground 1'), (12, 'Underground 0'),
)

#: Verified World Force channel bits (bits 0..7 in world_forces, bits 16..23 in FOR_.channels)
WORLD_FORCE_CHANNELS = (
    (0x1, 'Wind（风）'), (0x2, 'Explosion（爆炸）'), (0x4, 'Energy（能量）'),
    (0x8, 'Blood（血液）'), (0x10, 'Magnetic（磁力）'), (0x20, 'Grass（草）'),
    (0x40, 'Brush（灌木）'), (0x80, 'Trees（树木）'),
)

#: Verified PHRB.flags bitmask definitions
PHRB_FLAGS = (
    (0x1, 'Collidable（可碰撞）'), (0x2, 'Walkable（可行走）'), (0x4, 'Stackable（可堆叠）'),
    (0x8, 'Simulate On Collision（碰撞时模拟）'), (0x10, 'Ignore Local Bodies（忽略局部刚体）'),
    (0x20, 'LOD Always On / Priority'), (0x40, 'Inherit State（继承状态）'),
    (0x100, 'Ignore Evt State（忽略事件状态）'), (0x200, 'Use Custom Props（自定义材质参数）'),
)

#: Verified PAR_.flags key bits for UI hints
PAR_FLAGS = (
    (0x1, 'Sort Distance'), (0x2, 'Collide Terrain'), (0x4, 'Collide Objects'),
    (0x8, 'Collide Emit'), (0x10, 'Shape Cutout'), (0x40, 'Inherit Parent Vel'),
    (0x8000, 'Lit Parts'), (0x10000, 'Random Flipbook Start'),
    (0x400000, 'Model Particles'), (0x800000, 'Swap YZ Model'),
    (0x4000000, 'Pre-pump (Simulate Init)'), (0x10000000, 'Force CPU'),
    (0x20000000, 'Screen Space'), (0x40000000, 'Screen Space Mapped'),
)

#: Verified FOR_.flags bits
FOR_FLAGS = (
    (0x1, 'Falloff（距离衰减）'), (0x2, 'Height Gradient（高度渐变）'),
    (0x4, 'Unbounded（无限范围）'),
)

#: Verified LITE.flags bits
LITE_FLAGS = (
    (0x1, 'Shadows（阴影）'), (0x2, 'Spec（高光）'), (0x4, 'AO'),
    (0x8, 'Light Opaque（照亮不透明）'), (0x10, 'Light Transparent（照亮透明）'),
    (0x20, 'Team Color（队伍色）'),
)

#: Verified BBSC.billboard_type enum
BILLBOARD_TYPES = (
    (0, 'World X'), (1, 'World Y'), (2, 'World Z'),
    (3, 'Local X'), (4, 'Local Y'), (5, 'Local Z'), (6, 'Full Billboard'),
)


def defaults(kind):
    return {key:value for key,(_label,value) in PARAMETERS.get(kind,{}).items()}


def group(key):
    if '_var_' in key or key=='phase_shift':return 'OVERLAY'
    if key.startswith(('collide_','trail_')) or key in ('bounce','friction'):return 'COLLISION'
    if key.startswith(('color','alpha','size','scale','twist','rotation','uv_','instance_')):return 'LOOK'
    if key.startswith(('emit_','lifespan','spline_bounds_','distance_limit')):return 'EMIT'
    if key.startswith(('mass','noise_','speed')) or key in ('gravity','drag','world_space','local_forces','world_forces','world_forces_mass_mult','parent_velocity','wind_multiplier'):return 'MOTION'
    return 'MAIN'
