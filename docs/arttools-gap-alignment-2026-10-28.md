# Art Tools 功能缺口对齐 · 2026-10-28

> 本文保留审查时的历史基线。前六组的当前实现、验证与剩余缺口见 [2026-10-29 进度表](six-items-progress-2026-10-29.md)；下文已修复能力不再算作当前缺失。

本表取代旧报告的“当前待办”，历史故障与验证日志仍保留。依据 SC2 Art Tools 官方帮助文档、当前工作区实现、已有回归日志及本轮定向探针。范围包括普通模型制作，以及导入原生 M3 后继续编辑。

**基础制作和多次导出链路已补齐不少，但还不是完整 Art Tools 替代品。当前最影响使用的剩余项是片段管理、材质实时反馈、原生特效编辑闭环和纹理交付。**

“写出字段”“Blender 中有预览”“游戏中表现正确”分别记录，不能互相替代。文档明确标注“未使用”的控件不计作必须模拟的缺口，也不按按钮数量计算完成率。

## 本轮核实结果

- 工作区与已安装 Blender 5.2 插件的 **72 个源码文件哈希一致**。
- 当前源码有 **328 个 Blender 测试方法**。沿用上一轮证据：327 项全量通过，最后新增边界及相关功能的 9 项专项通过；不能表述为“328 项最终全量已运行”。
- 本轮在独立后台 Blender 临时场景复现：原生粒子对象调用通用静态参数编辑返回 `CANCELLED`；原生模型新建片段入口明确拒绝；删除原生粒子显示对象后再次导出，粒子记录仍为 1。
- 证据：[probe.py](../tests/output/arttools-gap-alignment-2026-10-28/probe.py)、[verification.json](../tests/output/arttools-gap-alignment-2026-10-28/verification.json)、[probe.log](../tests/output/arttools-gap-alignment-2026-10-28/probe.log)。本轮只更新文档和生成审查产物，没有修改插件实现或用户工程，也没有重复全量测试或进行 SC2 游戏验收。

## 已完成：从缺口清单移除

| 能力 | 当前已验证范围 | 历史审查对应 |
|---|---|---|
| 连续导出和失败保护 | 新建节点/事件重复导出、修改/删除、失败不覆盖旧文件 | A01 |
| 从零灯光 | 有效 LITE v7，可导出 | A02 |
| M3/M3A/特效拆分统一构建 | 使用当前场景的动画和节点修改 | A03 |
| 普通模型后续结构更新 | 转换后新增骨骼/Action 随后续导出重建 | A04 的普通模型部分 |
| 标准材质常用编辑 | 14 图层、常量 RGBA、通道、UV/翻页/Fresnel、HDR/高光等导出入口 | A05 的基础制作部分 |
| 网格属性 | 最多 4 套 UV、顶点 RGBA、切线和手性、权重归一化 | A06 |
| 命中/附着体积 | Tight/Fuzzy、Target/Shield，基本形状、尺寸、变换及导出 | A07 的制作部分 |
| 参数动画与 Track Set | 材质/特效参数 F-Curve，逐骨骼位置/旋转/缩放成员，优先级/并行/默认轨道 | A08 及旧动画待办的一部分 |
| 样条多控制点 | 增删/排序/骨骼绑定、控制点参数动画、速度系数、几何预览和烘焙 | 旧单控制点限制 |
| 样条动态与刷新 | 噪波、端点重力、实验力场、逐帧 RGBA；编辑后自动刷新 | 旧“尚未模拟/颜色固定首帧”已过时 |
| 特效独立变换 | 新建与原生六类节点、辅助骨骼、按片段物体动作、预览/导出 | A08 的定位部分 |
| 片段改名 | 普通/原生模型，Track Set、事件和特效动作同步；连续改名/交换/重开 | Anim Props Rename |
| 基本物理与炮塔记录 | 四种碰撞基本形状尺寸/变换；刚体参数；TRGD/PATU 行为导出 | A09/A10 仅部分关闭 |

依据见 [修复记录](arttools-authoring-fixes-2026-10-27.md)、[样条预览](spline-preview-2026-10-28.md)、[骨骼通道](trackset-components-2026-10-28.md)、[原生特效变换](native-effect-transforms-2026-10-28.md)、[片段改名](clip-rename-2026-10-28.md)。

## 仍需补齐的功能

P1/P2/P3 是建议实施优先级，并非新发现故障的严重等级。下列是按工作流分组的待办，不代表只有这些独立控件未实现。

| 编号 / 优先级 | 文档章节与功能 | 当前已有 | 仍缺什么 |
|---|---|---|---|
| G01 · P1 | §17 片段完整管理 | 普通模型新 Action/参数片段；两类模型改名 | 原生新增片段；安全复制片段及全部骨骼/参数/特效动作/事件；删除片段定义并清理关联。删除 Blender Action 不等于删除归档片段。普通模型也缺统一的复制/删除入口 |
| G02 · P2 | §17 动画集合与时间轴工具 | 起止/速度/权重/循环、原始 `anim_sets` 字节编辑 | 命名集合增删、按集合启用/禁用片段、反选、时间排序、采用当前时间轴范围。字节字段编辑不是 Animation Set Picker 工作流 |
| G03 · P1 | §3、36、44、45 材质实时反馈 | Standard 14 层写出；部分 DDS 外观着色 | 材质编辑/参数动画同步 Layout 材质预览与渲染；透明、Alpha、环境层/遮罩、AO、Lightmap、UV 动画/翻页等完整着色。DDS 外观模式目前限定不透明 Standard 和少量图层，且从归档读取；普通 PBR 的粗糙度/金属度没有完整自动转换规则 |
| G04 · P1 | §16、44 纹理生产链 | 未压缩 RGBA8 DDS 写出 | RGB 法线转 SC2 打包法线、BC1/BC3/BC3N、mipmap、槽位/色彩空间规则、纹理依赖收集与重名/缺失检查。显式材质路径与节点图像应统一纳入打包；目前改成 Assets/Textures 路径并不自动复制贴图 |
| G05 · P1 | §19–27、32 原生节点编辑闭环 | 原生独立变换、动画字段绑定、样条专用编辑 | 原生粒子/普通丝带/投影/力场等统一静态参数编辑；安全复制、删除、重新绑定材质/骨骼及索引重映射。通用节点参数对话框当前仅接新建节点；参数动画通道可改的字段不能代替完整静态编辑 |
| G06 · P2 | §19、20、51、52 粒子/普通丝带完整制作 | 发射区域、速率、寿命、基本大小/RGBA；部分模拟/烘焙与动画字段 | 文档逐项映射与专用控件：随机/方向、网格发射与红通道概率、粒子类型/复制系统、平滑与 Hold、独立中点、翻页、碰撞/物理、屏幕空间、属性 Overlay 等。部分字段已有读取/模拟或通用参数动画，缺的是完整制作与验证闭环，不应全部重新实现 |
| G07 · P1 | §7、16 交互预览 | 新建特效预览读取当前构建文档；切片段重建 | 普通粒子/普通丝带参数修改后的自动失效与重建；当前普通粒子 `_tick` 主要按片段名变化重建。样条已自动刷新，不能混称所有特效都已支持 |
| G08 · P2 | §21 样条剩余模拟/显示 | 控制点、系数动画、噪波/重力/实验力场、RGBA、自动刷新 | 寿命剔除、摄像机移动时平面朝向更新、完整多层材质/UV 动画、地图重力/风/游戏速度环境；噪声内核、端点重置、力场单位与引擎对照。力场按文档保持实验性质；Mass/Drag 等文档未使用项不补成虚构模拟 |
| G09 · P2 | §22–27 投影/光/相机 | 创建记录、常用参数、独立变换、可绑定动画字段 | 投影完整体积/寿命/淡入淡出 UI 与实际投射预览；相机目标/景深工作流；灯光衰减/锥角与 SC2 表现校准。通用动画字段存在不等于对应 Blender 光/相机已经同步显示 |
| G10 · P2 | §8、13、18、33 物理与布娃娃 | 盒/球/胶囊/圆柱，刚体常用参数，关节类型/限制 | 有效凸包/网格几何、完整关节两端坐标系、骨骼/刚体选择与校验、物理材质/过滤/状态切换、Simulate 事件联动及布娃娃验收。新凸包当前被明确拒绝，关节两端矩阵当前写单位矩阵 |
| G11 · P2 | §14、15、18、34、35 行为制作 | 炮塔/LookAt 写 TRGD/PATU 和 Blender 瞄准约束 | 炮塔轴向操控器、逐部件权重/完整管理；Billboard、IK、Warp、ShadowBox 的创建/编辑/删除/写回与模拟。后四类主要是导入占位显示，不能标为完整制作支持；IK 按文档用途可后排 |
| G12 · P2 | §6、12、16 交付与编辑器联动 | 已归档骨架多模型导出；本地 LiveUpdate；单文件 Commit | 普通对象组按名称/轴心批量转换、模型和纹理依赖提交到 Mod、Cutscene Editor Preview/Preview Add/刷新。本地自动重导出不等于编辑器 LiveUpdate |
| G13 · P3 | §37–43、53 特殊材质与地形 | 已有数据读取/保留 | Composite、Creep、Displacement、Terrain、SplatTerrainBake、Volume、Volume Noise 完整制作；悬崖命名/网格接缝/三平面材质验证。可按实际资产需要拆分优先级，例如冲击波所需 Displacement 可提前 |
| G14 · P2 | §28、31、46–50 资产校验与编辑边界 | 挂点增删/重绑；事件增删/载荷；优先级字段与部分规则 | 挂点自由偏移的明确制作方式；CameraCut 触发的额外 1 ms 关键帧；命名标记校验/建议、模糊匹配预览；原生骨架结构编辑的完整引用重映射。原生骨骼增删/改名目前明确拒绝，普通模型可重建。压缩误差和骨骼精简的复杂引用仍需专项审查 |

## 代码依据与注意事项

以下链接指向实际入口；结论来自读过调用链后的范围判断，不是只搜到字段名就认定实现。

| 待办 | 代码依据 |
|---|---|
| G01–G02 | [animation_authoring_ui.py](../addons/sc2_m3/animation_authoring_ui.py) 的 `SC2M3_OT_parameter_clip` 拒绝原生；[clip_edit.py](../addons/sc2_m3/blender/clip_edit.py) 只实现重命名；[anim_props.py](../addons/sc2_m3/blender/anim_props.py) 的集合是原始字节列表 |
| G03 | [material_authoring.py](../addons/sc2_m3/blender/material_authoring.py) 的 collect/apply；[authoring_ui.py](../addons/sc2_m3/authoring_ui.py) 将编辑保存为导出属性；[viewer_materials.py](../addons/sc2_m3/blender/viewer_materials.py) 的 build 限定层/混合，apply 读取归档 |
| G04 | [dds_write.py](../addons/sc2_m3/blender/dds_write.py) 的 `_header` 写零 mipmap 和未压缩格式；`convert_materials` 主要遍历图像节点 |
| G05–G06 | [node_parameters.py](../addons/sc2_m3/blender/node_parameters.py) 的静态 UI 字段子集；[authoring_ui.py](../addons/sc2_m3/authoring_ui.py) 的 node_settings 要求 `sc2_m3_node`；[nodes.py](../addons/sc2_m3/blender/nodes.py) 的 apply 保留归档记录并追加新建节点。动态字段另见 [parameter_animation.py](../addons/sc2_m3/blender/parameter_animation.py) |
| G07–G08 | [particle_preview.py](../addons/sc2_m3/blender/particle_preview.py) 的 `_tick`；[spline_geometry.py](../addons/sc2_m3/blender/spline_geometry.py) 的固定 viewer 参数、简化 geometry_material 和刷新签名；[动态模拟约定](spline-dynamics-2026-10-28.md) |
| G09–G11 | [nodes.py](../addons/sc2_m3/blender/nodes.py) 的 `_append_physics/_append_joint`；[behaviour_rig.py](../addons/sc2_m3/blender/behaviour_rig.py) 的 apply；[behaviors.py](../addons/sc2_m3/blender/behaviors.py) 主要 build 占位对象；[exporter.py](../addons/sc2_m3/blender/exporter.py) 当前写回流程 |
| G12–G14 | [variants.py](../addons/sc2_m3/blender/variants.py)、[live_update.py](../addons/sc2_m3/blender/live_update.py)、[export_settings.py](../addons/sc2_m3/blender/export_settings.py)；全仓未见 CameraCut 的专用采样处理或完整动画集合/特殊材质制作入口 |

G06 中的字段应实施前再逐项对照 schema、读取器、预览后端和 UI，避免已有低层能力重复开发。事件的毫秒时间、阶梯动画的毫秒跳变已存在，但不等于已实现文档 §31 的 CameraCut 导出策略。

## 单独保留：验收缺口

以下不能靠增加面板或自家解析器重读直接关闭：

1. **DDS 查看器外观对齐**：使用用户指定的同一个模型、同片段/帧、贴图、队伍色、视角和光照，分别核对网格高光/光泽、透明层及尾焰。已有参考解析器和模拟适配不等于所有显示路径完全相同。
2. **SC2 编辑器/游戏验收**：选择/受击/护盾体积、全局循环叠加、拆分身体优先级、炮塔瞄准、物理与事件、透明排序及依赖加载。尚无本轮真实游戏验收证据。
3. **格式与边界覆盖**：更多原生模型/外部普通模型、共享动画集合与未知轨道、压缩/精简、材质版本差异。已存在 328 个测试方法不能推断文档全功能覆盖。

## 建议接续顺序

1. **下一项：复制动画片段（G01）**。接着补“删除片段定义”和“原生新增片段”；复制必须连同参数曲线、Track Set、特效物体动作及事件，保留未知原生轨道，并覆盖保存重开、两次导出、M3A/拆分及共享集合隔离。
2. **材质实时反馈与原生特效编辑（G03、G05、G07）**。这是解决“改了和看到的不一致”“原生特效不好继续编辑”的主线；以同一 DDS 查看器模型作固定对照。
3. **纹理规范与依赖打包（G04）**，把普通模型在游戏中能正确加载的制作链闭合。
4. **粒子/丝带、投影/光/相机及样条余项（G06、G08、G09）**，分字段验证，不把未知引擎算法包装成已还原。
5. **物理/行为、集合工具与编辑器交付（G02、G10–G12、G14）**；特殊材质/地形按资产需要推进（G13）。游戏验收从前几步就穿插进行。

每项关闭条件：创建 → 修改 → 保存重开 → 连续导出 → 重导入/独立解析 → 对需要视觉或运行时行为的项目做参考查看器/SC2 验收。完成实现与完成游戏验收分别勾选。
