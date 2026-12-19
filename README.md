# SC2 M3 for Blender

星际争霸 2 模型（`.m3` / `.m3a`）的 Blender 导入、转换、编辑与导出插件。当前 **0.5.0**，目标环境 **Blender 5.2+**（已验证 5.2.3 LTS / 5.3.0 / 5.3.1；同时提供现代 Blender Extension 清单 `blender_manifest.toml` 与传统 `bl_info` 兼容）。
参照 Blizzard 的 **SC2 Art Tools** 工作流设计：功能对照见
[`docs/tools_comparison.md`](docs/tools_comparison.md)，操作流程见
[`docs/workflow.md`](docs/workflow.md)，架构与贡献指南见
[`docs/development.md`](docs/development.md)，使用规则与贡献规范见
[`CONTRIBUTING.md`](CONTRIBUTING.md)，第三方致谢与免责声明见
[`NOTICE`](NOTICE)。

3D 视图顶部 **SC2 M3** 菜单按原版工作流分组；N 侧栏按任务拆分，具体菜单映射和修复见[菜单审查与优化](docs/menu-audit-2026-11-01.md)。

新增 **SC2 引擎预览**：独立导出当前/选中/全场景模型、动画、DDS 及 Cutscene，支持模板并请求 SC2 编辑器打开。[使用方式、源脚本分析和实机验收限制](docs/editor-preview-2026-11-04.md)。原版 IPC 追加/热更新尚未完成。

最新交付、修复及验证见 [0.2.0 骨架收口记录](docs/closeout-2026-10-31.md)、[0.3.0 SC2 Creep 材质制作](docs/special-material-creep-2026-10-31.md) 和 [全缺口续补记录](docs/all-gaps-progress-2026-10-31.md)。此版本仍不是完整 Art Tools 替代品。

## 能做什么

**导入**：骨架 + 蒙皮网格 + 材质 + 动画 + 附加点 + 特效 + 行为数据。

**导出**：几何重建，材质/动画/附加点/节点/行为全部写回；另有 `.m3a`（只导动画）、
多模型变体、拆分导出（只导灯光或粒子）。

**编辑**
- 特殊材质：SC2 Creep 创建、原生编辑、未使用遮罩/通道与低画质字段；地图菌毯效果仍需游戏验收
- 材质：名字、贴图、混合模式、双面/无光照/不投影、alpha test、优先级
- 动画：片段列表、Anim Props（起止/权重/移速/循环）、轨道集（拆分身体）与优先级、
  在 Blender 改关键帧后写回；按 Art Tools 文档检查名称标记
- 附加点：增删改名、改绑骨骼、预制点位（Ref_/Vol_）
- 骨骼：预制人形链条；同步改名、原生末尾追加、显式删除未使用叶骨骼，保留其余索引引用与动画
- 节点：新建灯光、相机、力场、投影、粒子、丝带、物理刚体（4 种基本形状）、关节及常用静态参数编辑
- 事件：新建事件写入片段的 sdev 轨道
- 特效：实时预览、烘焙成网格、转为可编辑
- 行为：炮塔瞄准、LookAt（预览约束及游戏 TRGD/PATU 写出，游戏表现待验收）

**工具**：实时更新（改动自动重导）、导出选项（动画压缩/提交目录）、多模型变体、
拆分导出、删除整个模型。

## 验证

```bash
python tests/run.py                                                     # 核心单元测试（无 Blender）
blender --background --factory-startup --python tests/run_blender.py    # Blender 全量集成测试
blender --background --factory-startup --python tests/roundtrip_all.py  # 本地全样本导入导出往返
python tools/build_addon.py                                             # 构建并校验发行包 ZIP
```

0.5.0 全量验证（Blender 5.3.1）：128 项核心测试、570 项 Blender 集成测试全部通过（0 弃用警告）；使用发行包 `dist/sc2_m3-0.5.0.zip` 隔离安装完成 17 个本地 `.m3` 样本往返（0 问题，几何偏差 `0.0000 m`）及 5 项普通模型转 M3 全流程验证（Duck/Avocado/CesiumMan glTF 转换、PBR 烘焙+多材质+蒙皮动画+附加点+DDS 导出重导、批量模型组转换）。历史版本的菜单审查、Creep 制作与实机验证边界见 [docs/release_notes.md](docs/release_notes.md)。

## 安装

推荐方式：先生成（或从 Release 下载）标准发行包 `dist/sc2_m3-0.5.0.zip`，然后在 Blender **编辑 > 偏好设置 > 获取扩展（或插件） > 右上角菜单 > 从磁盘安装…** 中选择该 ZIP 安装并启用。

```bash
python tools/build_addon.py              # 生成并校验 dist/sc2_m3-0.5.0.zip
python tools/install_addon.py            # 复制安装到本机最新 Blender 插件目录（支持 Windows / macOS / Linux）
python tools/install_addon.py --link     # 软链接 / 目录联接开发安装，改代码重载即生效
python tools/install_addon.py --list     # 查看本机检测到的 Blender 版本与安装状态
```

装好后在 Blender 里 **编辑 > 偏好设置 > 插件**，搜索 “SC2 M3” 并勾选。

## 使用

- **导入**：文件 > 导入 > 星际争霸 2 模型 (.m3)
- **导出**：选中骨架，文件 > 导出 > 星际争霸 2 模型 (.m3)，或属性面板 > 对象 > SC2 M3 模型

导入后的结构：

| M3 | Blender |
| --- | --- |
| 模型根 | 一个骨架对象 |
| 骨骼 | 骨架内的骨骼，层级与 M3 一致 |
| 分区（REGN） | 一个 Mesh 对象（`sc2_m3_region` 属性记录分区号） |
| 批次（BAT_） | 该 Mesh 的材质槽 |
| 蒙皮 | 顶点组 |
| UV | `uv0`、`uv1` … 图层 |
| 法线 | 自定义拆分法线（custom_normal） |
| 切线 | sc2_m3_tangent 角属性（M3 原始切线） |
| 法线手性 | sc2_m3_bitangent_sign 角属性（±1） |
| 顶点色 | 颜色属性 `Col` |
| 材质 | Blender 材质 + Image Texture（DDS 由 Blender 原生解码） |
| 原始文件 | 骨架自定义属性 `sc2_m3_source`（压缩归档） |

导出时对原生导入模型采用归档-补丁策略：重建几何 section 并仅对用户修改过的材质、动画、附加点、节点、事件、体积与行为做增量补丁写回，未触碰的原生 section 保持逐字节不变。

## 动画

导入时为每个 `SEQS`（动画片段）建一个 Action，命名就是游戏里的名字：`Stand`、`Walk`、
`Attack`、`Stand 01`…。导入后自动把 `Stand`（找不到则退到任意 stand 类片段）挂到骨架，
帧率固定 30，场景帧范围设为最长片段。

**骨骼顺序是个坑。** Blender 的 `armature.data.bones` 按层级重新排序，和 M3 里的骨骼下标
不是一回事（Marine 38 根里 25 根位置不同）。插件在导入时把 M3 骨骼顺序记在骨架的
`sc2_m3_bone_order` 属性里，动画、蒙皮权重、导出全部按这个顺序索引。

M3 的骨骼轨道是相对绑定姿态的局部变换，而 Blender 的 rest 骨骼由逆绑定矩阵构造并旋转过，
所以 Action 不能直接写 `location/rotation_quaternion`，而是按

```
matrix_basis = rel⁻¹ · rot_fix⁻¹ · M · rot_fix        (子骨骼)
matrix_basis = R⁻¹ · M · rot_fix                     (根骨骼)
```

逐帧烘焙位置、四元数、缩放。没有轨道的骨骼也会写入其 M3 默认姿态，否则切换 Action 时
会残留上一个动作的姿态。

正确性已对照独立参考实现的 `PoseEvaluator` 交叉校验：
Stand 首帧与 Walk 的 0/200/400/600 ms 上，骨骼世界矩阵**逐元素 0 误差**。

## 材质

导入时按下列对应关系搭节点：

| M3 贴图槽 | Blender |
| --- | --- |
| `diff` | Base Color（sRGB） |
| `norm` | Normal Map 节点（Non-Color） |
| `emis1` / `emis2` | Emission Color + Emission Strength |
| `alpha1` / `alpha2` | Alpha |
| `gloss` | 取反后接 Roughness |
| `spec` | Specular IOR Level |

材质标记也会带过来：`two_sided` → 关闭背面剔除；`blend_mode` 与 `alpha_test_threshold`
→ 材质渲染方式（Opaque / Dithered / Blended）；`unshaded` → 关掉高光。

**漫反射贴图的 alpha 不当作透明度。** SC2 里它是队伍色遮罩，游戏会把该层 alpha 置 1；
真正的透明来自 `alpha1` 图层。

贴图查找顺序：模型同目录的同名文件 → 模型目录起向上四级按 M3 内的相对路径查找
→ 插件偏好设置里的「贴图搜索目录」。找不到的贴图会在导入时以警告列出。

导出时只会写回**改动过**的东西：Material 名字变了就更新 `MAT_.name`，贴图换成别的
文件就更新 `LAYR.color_bitmap` 为 `Assets/Textures/<新文件名>`。没动过的材质字符串
保持逐字节不变。

## 附加点与骨骼显示

`ATT_` 在 M3 里只是「名字 + 骨骼下标」，没有自己的变换——游戏直接用那根骨骼的变换。
所以导入后每个附加点是一个**空物体（箭头）**，以骨骼父子关系挂在对应骨骼上，停在骨骼原点：

- 跟随动画一起动（因为挂在骨骼上）
- 打开 `show_name`，视口里直接显示 `Ref_Weapon`、`Ref_Head` 这类名字
- 打开 `show_in_front`，被装甲挡住也能看见
- 统一收进 `<骨架名>_refs` 集合，方便整体隐藏

两个入口都能打开控制面板：

- 3D 视图里按 **N** → 侧边栏标签 **SC2 M3**（推荐，最顺手）
- 属性编辑器 → **对象** 标签 → 滚到最底部 → **SC2 M3 模型**

面板里可以：

- 面板里有 **动画片段列表**：24 行可点，选中即切换，上下箭头逐个翻
- 看附加点数量、一键显示/隐藏、一键全选
- 切换骨骼透视显示和显示类型（八面体/棍状/包围盒…）

### 为什么有那么多骨骼

M3 里**没有独立的辅助物体类型**：附加点、灯光、命中体积、粒子发射器、相机全都靠
**骨骼下标**定位。所以模型的 BONE 段里一定有只当锚点用、不参与蒙皮的骨骼。

Marine 38 根骨骼的实际构成：

| 用途 | 数量 | 例子 |
| --- | --- | --- |
| 蒙皮骨骼（顶点权重引用） | 20 | BoneSpine01、BoneArmR |
| 辅助骨骼（纯锚点） | 9 | Main、Root、Star2Omni05（灯光挂点）、HitTestFuzzy |
| 附加点骨骼 | 9 | Ref_Weapon、Ref_Head、Vol_Target |

导入时按这个划分放进 **Blender 骨骼集合**：蒙皮骨骼 / 附加点骨骼 / 辅助骨骼，
在数据属性 → 骨骼集合里可以单独隐藏，面板上也有开关。

骨骼按角色着色，一眼分清结构：

| 颜色 | 含义 |
| --- | --- |
| `THEME03` | 带附加点的骨骼 |
| `THEME04` | `real` 但不是 `skinned` 的辅助骨骼 |
| `THEME01` | 参与蒙皮的骨骼 |

（Blender 后台模式没有 OpenGL 上下文，截不了视口图；[docs/preview_attachments.png](docs/preview_attachments.png)
是用相同位置数据画的轴示意。）

## 场景对象：命中体积 / 附加体积 / 灯光 / 相机

除了网格和骨架，模型里的辅助对象也一起导入，放在 `<骨架名>_refs` 下的子集合里，
面板可以按类开关显示：

| 数据 | 导入为 | 颜色 |
| --- | --- | --- |
| `hittests` + `hittest_tight` | 线框网格（球/胶囊/盒/柱，或文件里的显式网格） | 红=紧密，橙=松散 |
| `attachment_volumes`（ATVL） | 线框网格 | 青 |
| `lights`（LITE） | Blender 灯光（点光/聚光/太阳），带颜色与距离 | — |
| `cameras`（CAM_） | Blender 相机，带视角与裁剪距离 | — |

体积的原始形状只有 `shape` + `size0/1/2` 三个数，导入时按
球=半径、胶囊=半径+柱高、盒=半长、柱=半径+高的约定生成网格；
文件里带显式顶点（`shape = MESH`）时直接用顶点和面。

位置按骨骼姿态计算：体积的矩阵是**骨骼局部空间**的，所以落在
`pose_bone.matrix @ rot_fix⁻¹ @ M`。实测与文件数据误差 0.0，且跟随动画。

## 特效：粒子 / 丝带 / 投影 / 力场

M3 的特效记录只有参数，没有网格，所以导入成**占位图元**，放在 `<骨架名>_refs` 的
子集合里，跟随骨骼、面板可一键隐藏：

| 数据 | 占位形状 | 大小依据 | 颜色 |
| --- | --- | --- | --- |
| `PAR_` 粒子 | 沿骨骼方向的锥体 | 粒子 `size` | 品红 |
| `RIB_` 丝带 | 沿骨骼方向的薄片 | `speed × lifespan` | 青 |
| `PROJ` 投影 | 薄盒 | `length` | 绿 |
| `FOR_` 力场 | 小球 | 固定 | 橙 |

M3 里粒子/丝带**没有名字字段**（`PAR_` 的第一个字段就是骨骼下标），所以按文件顺序命名
`Particle00`、`Ribbon00`…

面板上的「特效」区块显示四类数量并可整体隐藏。

### 粒子实时预览

面板上「播放粒子预览」会在视口里跑**真正的粒子模拟**（不是占位图元）：

- 按 `emit_rate` 出生，速度来自 `emit_speed` / `emit_angle_x,y`，受 `gravity` 和 `drag` 影响
- 寿命用 `lifespan`，颜色从 `color_init` 插值到 `color_end`，尺寸同步缩小
- 发射器挂在骨骼上，**跟随当前动画姿态**（切动作、播帧都会带动粒子源）
- 最多 2000 个粒子，30 fps 更新；再点一次停止

实现分两层：`core/particle_sim.py` 是纯 Python 模拟器（可单测），
`blender/particle_preview.py` 负责取骨骼矩阵、定时推进和 GPU 绘制（相机朝向的面片，
自定义 GLSL + `GPUShaderCreateInfo`，不依赖版本相关的内置着色器名）。

### 特效材质

预览用的是粒子在 M3 里**指定的那个材质**：

| 取自 `MAT_` / `LAYR` | 用途 |
| --- | --- |
| `layer_diff` / `layer_emis*` / `layer_decal` 的贴图 | 粒子贴图，UV 铺满每个 quad |
| `blend_mode` | 混合方式：Opaque→不混合 / Alpha→Alpha / Add→加法 / Mod→乘法 |
| 第二层 + 层标志 | **多层叠加**：底色之上再叠一层（加法或乘法） |
| `uv_offset` / `uv_tiling` / `uv_flipbook_*` | **UV 变换与序列帧动画**（20 帧/秒翻格） |
| `flags.vertex_color` | **顶点色相乘**（粒子的颜色轨道就是它的顶点色） |

例：PsiStorm 的 `trail ringsMod2x222` 是 `diff` + `emis1` 两层（闪电主体 + 紫色辉光），
Marine 的材质是 `diff` + `decal`（装甲 + 血迹贴花）。

贴图按 `Assets/Textures/...` 相对路径从模型目录和偏好里的贴图根目录解析；
找不到就退回纯色/白图，不报错。面板会列出这个模型用到的特效材质名。

### 烘焙为可渲染网格

视口预览是 GPU 叠加绘制，**不参与渲染**。面板上的「烘焙为可渲染网格」把模拟结果
变成真正的几何体：

- 每个特效材质一个网格，沿用该材质的贴图与混合模式
- 每个粒子占两个三角形；每帧的顶点写进一个**形态键**，形态键用常量插值的关键帧驱动，
  所以每帧只显示一个确定的姿态
- 粒子在整个生命周期里占同一个槽位，不会跳格
- 颜色取粒子出生时的颜色，淡出用**缩小**表达（形态键没法动画顶点色）

烘焙对象带 `sc2_m3_baked_particles` 属性、不带 `sc2_m3_region`，所以**不会被当成模型网格**，
导出 M3 时也会自动忽略。生成后可以在 EEVEE/Cycles 直接渲染，也能参与渲染队列。

实测 PsiStorm：4 个网格（按材质分组）、每网格 10 帧形态键，渲染出紫蓝色闪电。

#### 加法混合的处理

SC2 的特效贴图**没有 alpha**（实测 `LightningBlue4x2.dds` 等三张全是 alpha=1），
游戏靠**加法混合**让黑色区域"消失"。所以烘焙时为 Add/AlphaAdd 材质生成
`发光 + 透明` 的混合材质，用贴图**亮度**驱动透明度：

```
亮度 (RGB→BW) ─┐
                ├─ MAX → 混合系数 → 透明 ←→ 发光
贴图 alpha ─────┘
```

如果直接用 alpha 混合，卡片就是一块块黑底方块（这正是第一版的问题）。

#### 和游戏一致的粒子数学

独立 DDS 查看器参考实现不是逐步积分，而是**解析求值**——
每个粒子只存出生点、初速度、出生时间、寿命和三点尺寸/颜色斜坡，任意时刻的状态直接算：

```
k        = max(drag, 0.01) / mass
terminal = accel / k
offset   = (v0 - terminal) * (1 - e^(-k·t)) / k + terminal·t
```

这样拖时间轴和播放的结果完全一致，也不会有积分误差。本插件已改成同一套公式，
并补齐了三点插值：

- **尺寸**：M3 的 `size` 是 `(起始, 中间, 终点)`，按 `size_anim_mid` / `size_hold` 插值，取一半作为半边长
- **颜色**：`color_init` / `color_mid` / `color_end` 三条 RGBA，按 `color_anim_mid` 插值
- **拖尾型**（`particle_type` 1 / 10）：卡片沿速度方向拉长，长度 = 速度 × `instance_tail`

#### 跟随动画

粒子的属性是**动画引用**（`header.id` + 默认值），会跟随当前片段采样：

- `emit_rate` / `lifespan` / `size` / `color_init|mid|end` / `emit_speed` 按时间取值
- 没被当前片段跟踪的属性自动退回默认值（和游戏一致）

实测 PsiStorm：`Stand` 片段不带粒子轨道（全部走默认），`Birth 01` 有 6 个、
`Death` 有 5 个；Battlecruiser 的 `Walk` 有 8 个。

#### 朝向类型

按 `particle_type` 决定卡片朝向：

| type | 朝向 |
| --- | --- |
| 1 / 10 | 沿速度拉长（拖尾），长度 = 速度 × `instance_tail` |
| 2 / 8 | 面向速度方向 |
| 3 | 面向发射器的 X 轴 |
| 7 | 用发射器的 X/Y 轴作卡片基（世界对齐） |
| 其它 | 面向视点（带扰动） |

#### UV 动画

材质的 `uv_offset` / `uv_flipbook_frame` 也是动画引用：

- **视口预览**：每帧按片段采样，UV 会滚动/翻页
- **烘焙**：每张卡片按**自己的出生时刻**取样，所以同一组里不同卡片落在不同格子上；
  网格的 UV 是静态属性，无法逐帧变化（预览里才有真正的 UV 动画）

#### 真实尺寸

视口预览把卡片缩到 30%（否则糊屏），烘焙用 **M3 原始尺寸**（PsiStorm 里是 1.5–4 米），
所以烘焙结果是真实比例，和游戏里的大小一致。

卡片朝向取烘焙时的视点（场景相机或当前视图），并给每张卡片加轻微朝向扰动和 UV 随机镜像，
避免所有卡片共面形成"一堵墙"、或复用同一张闪电图案。

已知取舍：

- 只取**前两层**颜色层（M3 最多可有 5 层以上，特效一般用不到）
- UV 只做 offset/tiling/翻页，**连续滚动的 UV 动画轨道没采样**
- 尺寸按可读性缩放到 30%（M3 里的 quad 有 4–8 米，原尺寸会糊满屏幕）
#### 还原预览器观感的四个要素

对照 `docs/reference_viewer.png`（独立参考查看器渲染图）逐项量化调过：

| 要素 | 处理 |
| --- | --- |
| **加法混合** | 特效材质是 `Add Shader(发光, 透明)`；Cycles 才能累积成白热核心，烘焙会自动切 Cycles |
| **alpha 通道掩码** | `LAYR.color_channels`：0=R / 1=G / 2=B / 3=A。`Material #1222` 取的是 **B 通道**，用亮度会导致不透明黑盘 |
| **无光照材质** | `unshaded` 材质输出「发光贴图 × `hdr_emis`」+ alpha 遮罩，不是受光的 Principled |
| **屏幕扭曲材质** | 只有法线/强度层、没有颜色层的材质（`Standard_13ww`）渲成完全透明，否则会挡住整个效果 |

烘焙参数默认值是对着参考截图扫出来的：

```
帧间隔   2
发光强度 2.4
卡片尺寸 2.65
粒子密度 10.5
压扁     0.6
```

> 注意：`粒子密度` 之前被动画轨道采样覆盖而失效（实际只绘了 65 张卡片，所以看起来
> 是一张张贴纸）。现在密度通过 `Emitter.rate_scale` 生效，同样的参数会绘出 **704 张卡片**，
> 重叠后自然形成密集光团。

量化结果：白热像素占比 **9.6%**（参考 9.7%），平均亮度 **0.549**（参考 0.598）。

#### 动画兼容层

模型的动画数据五花八门，所有兼容规则集中在 `core/anim_compat.py`：

| 情况 | 处理 |
| --- | --- |
| 当前片段没有某条轨道 | 自动回退到拥有该轨道的片段（`TendrilStreak5C` 只在 `Stand 01` 里有） |
| `interpolation = 0` 的 UV 轨道 | 按线性滚动（两帧 `0 → -1` 是匀速，不是阶梯） |
| `uv_offset` 完全没轨道 | 按 0.45/秒 匀速滚动 |
| 图集 `uv_flipbook_frame` 没轨道 | 按 12 格/秒 翻格 |
| `emit_rate` 为 0 且无轨道 | 按容量补速率（`emit_max / lifespan`）——这类特效的发射速率由游戏事件驱动，模型里是 0 |
| 片段过短 | 自动重复，且场景帧范围对齐烘焙范围 |

#### 贴图滚动（UV 动画）

SC2 的贴图动画存在 `LAYR.uv_offset` 的动画引用里，轨道往往在别的片段中
（`TendrilStreak5C` 只在 `Stand 01` / `GLstand` / `Birth 01` 里有轨道，`Stand` 里没有）。

处理方式：

1. 模型材质统一建立 `TexCoord → Mapping` 链（`SC2M3_MAPPING`），所有图像节点共用
2. 导入时给有 `uv_offset` 轨道的材质按关键帧写入 Mapping 的 Location
3. 当前片段没有这条轨道时，**回退到第一个拥有它的片段**
4. `interpolation == 0` 的 UV 轨道强制按**线性**插值——两帧 `0 → -1` 是匀速滚动，
   按阶梯处理会完全静止

实测：`Material #1222` 的贴图在 60 帧内从 0 滚到 -1.0，与轨道里的 2033 ms 一致。

#### 图集逐格翻转（flipbook）

`LightningBlue4x2` 这类图集原来给每张卡片**固定一格**，永远不变。现在：

1. 卡片 UV 用完整的 0..1 方块，不再逐槽偏移
2. Mapping 的 Scale 设为 `(1/列数, 1/行数)`
3. 按每秒 12 格推进 Mapping 的 Location（`CONSTANT` 插值，整格跳）

实测 4×2 图集：`(0,0) → (0.25,0) → (0.5,0) → (0.75,0) → (0,0.5)`，即真正在翻格。
代价是所有卡片同步翻格（原来每张各占一格但静止不动）。

#### 卡片边缘不再硬切

加法材质在 EEVEE 里没有混合模式，会渲成硬边灰片。所以卡片材质改用
**贴图亮度驱动的透明度**：黑色部分透明、亮的闪电部分不透明，两个引擎下边缘都是软的。

> 代价：Cycles 下不再是严格的加法累积，白热核心靠提高发光强度补回来（默认 65）。
> 想要严格加法：把 `_material` 里的 `Mix Shader` 换回 `Add Shader` 并切到 Cycles。

#### 图集贴图要切格子

`LightningBlue4x2.dds` 是一张 **4×2 的闪电图集**（8 个闪电拼在一起）。整张图铺到一张卡片上，
看到的就是 8 个小闪电排成网格——这正是"一张张贴图"的来源。

M3 里这类材质的 `uv_flipbook_rows/cols` 是 0（靠 UV 动画在游戏里切换格子），所以插件按
文件名里的 `RxC` 识别图集（`LightningBlue4x2` → 4 列 2 行），每张卡片只采样**其中一格**：

- 预览：每颗粒子分到不同格子，随时间推进
- 烘焙：每张卡片固定一格（按槽位分配），不会闪烁

#### 形态键的"左侧外推"陷阱

每个姿态的形态键在它第一个关键帧**之前**会被 Blender 常量外推成 1.0。
如果只在"自己那一帧"打 1、下一帧打 0，那么第 0 帧**所有姿态同时为 1**，
网格就变成了所有帧的平均——看起来就是贴图从远处飞进来、糊在一起。

修法：每个形态键额外在**第一帧**打一个 0。现在每帧只有一个姿态激活（有回归测试守护）。

#### 淡入淡出与帧率

- 粒子的 `color_*` 里 **alpha 是一条 0 → 峰值 → 0 的斜坡**（PsiStorm 是 0 / 0.59 / 0）。
  Blender 的顶点色无法被形态键驱动，所以烘焙时用 **alpha 缩放卡片尺寸**：
  alpha 小 → 卡片小到看不见，alpha 大 → 卡片完整，视觉上就是淡入淡出
- 形态键按 **场景帧率** 排布（`scene.render.fps / fps_base`），不再固定 30 fps；
  24 fps 的场景不会再把 30 fps 的关键帧挤在一起

#### 粒子从面上发射

M3 的粒子不是从骨骼原点点状喷出的，而是从 `emit_shape` 描述的区域里出生：

| `emit_shape` | 形状 | 参数 |
| --- | --- | --- |
| 1 | 矩形 | `emit_shape_size.xy` |
| 2 | 球 | `emit_shape_radius`（`_cutout` 挖空） |
| 3 | 盒 | `emit_shape_size`（cutout 挖空） |
| 4 | 圆盘 + 高度 | `emit_shape_radius` + `emit_shape_size.z` |
| 5 | 圆盘 | `emit_shape_radius` |

实测 PsiStorm 第一个粒子 `emit_shape = 4`、半径 **5.5 米**、高度 4.5 米——
所以它在 11 米直径的圆盘里出生，而不是挤在一个点上。

#### 丝带也烘焙成几何体

`RIB_` 丝带同样烘焙成可渲染网格：

- 每个丝带一个网格，沿骨骼前进方向从头部向后铺开（`speed / 30` 为每段长度）
- 段数取 `divisions`（上限 24），每段一个四边形
- 颜色沿尾巴从 `color_base` 渐变到 `color_end`（头部新、末端旧）
- 逐帧形变关键帧，跟随骨骼运动

实测 PsiStorm：11 条丝带 + 4 组粒子 = 15 个可渲染网格。

#### 烘焙网格的逐帧 UV 动画

翻转页/滚动 UV 在烘焙结果里也能动：材质里加了 `Mapping` 节点，逐帧给它打**常量插值**
的关键帧（翻页）或线性关键帧（滚动）。

（注：Geometry Nodes 在 Blender 5.2 里不能写 `FLOAT2` 属性，所以改走材质关键帧这条路。）

已知取舍：

- 只模拟 `PAR_`；投影/力场仍是占位图元
- 粒子卡片按**烘焙时**的视点朝向生成（带扰动）；换机位仍能看到一定厚度，但不会完全正对
- 每帧一个形态键，帧多粒子多时文件会变大；面板的「帧间隔」可以抽样

## 当前边界与已知限制（0.5.0）

详细逐项对照表见 [`docs/tools_comparison.md`](docs/tools_comparison.md) 与 [`docs/conversion.md`](docs/conversion.md)：

- **骨骼结构编辑边界**：支持预制链条、同步改名、末尾追加骨骼以及显式删除**无引用叶骨骼**；禁止直接在 Blender 编辑模式绕过同步算子手工增删改名原生 M3 骨骼（带权重/子骨的中间骨骼删除替代与任意重排尚未支持）。
- **普通模型转换前置约束**：未应用的非骨架修改器、形态键、驱动器、骨骼约束及非静音 NLA 混合轨道需在转换前先应用或烘焙为独立 Action。
- **物理与引擎预览协议边界**：原生 `PHSH` v3 三角碰撞网格可完整保留与预览，但新建任意三角碰撞网格的专有 BVH（`DMMN`/`MT16`/`MT32`）算法未公开（新建刚体请使用基本几何形状或凸包生成）；SC2 引擎预览通过命令行加载隔离导出的 `.SC2Cutscene`，原版 3ds Max 未公开的 `SetDataForPreviewer` 共享内存 IPC 热更新尚未支持。
- **渲染器差异**：地图实时菌毯交互、屏幕空间折射、Ultra 3D 体积噪波及队伍色染色等游戏 DirectX 引擎专属效果在 Blender 视口/Cycles 中仅提供近似预览，最终发布前请在 SC2 编辑器中实机验收。
- **二进制范围与接缝拆点**：顶点数在导入导出往返后可能因 UV/法线/切线接缝去重拆点而微调，但三角面拓扑与空间坐标完全一致；仅覆盖 `core/structures.xml` 已定义的 section 与 MD33/MD34 容器。

## 目录

```
addons/sc2_m3/
  blender_manifest.toml  Blender 4.2+/5.x Extension 规范清单
  core/                  M3 二进制内核，零 bpy 依赖，可用标准 Python 独立运行
    structures.xml       M3 结构定义（派生自 m3addon / m3studio，GPL-2.0-or-later）
    schema.py            结构描述、版本、字段读写
    vertexfmt.py         按 vertex_flags 合成顶点布局
    document.py          整份文件的读写、索引与引用一致性维护
    casc.py              本地 StarCraft II CASC 存档动态调用封装（不捆绑 DLL）
  blender/               Blender 场景桥接、增量写回与可逆预览层（76 模块）
    importer.py          M3 文档 -> 骨架/网格/材质/动画/节点/特效
    exporter.py          Blender -> 增量补丁/几何重建 -> 事务写盘
    conversion.py        普通 Blender 模型与批量组转换为 M3
  ui.py / *_ui.py        操作符、N 侧栏工作区面板与 3D 视图顶部 SC2 M3 总菜单
tools/
  build_addon.py         一键构建并校验 dist/sc2_m3-<version>.zip 发行包
  install_addon.py       跨平台（Windows / macOS / Linux）安装或软链接到 Blender
  inspect_m3.py          命令行查看 .m3 / .m3a 结构（无需 Blender）
  extract_sample.py      从本机游戏 CASC 提取测试样本到 tests/data/（不入库）
tests/                   纯 Python 内核单测与 Blender 集成测试套件
LICENSE                  GNU General Public License v2.0 许可证全文
NOTICE                   第三方致谢、商标权利与免责声明
CONTRIBUTING.md          插件使用规则、Issue 规范与代码贡献指南
```

## 测试

```bash
python -W default tests/run.py                                           # 纯 Python 内核测试
"<Blender>/blender" --background --factory-startup --python tests/run_blender.py
```

若通过环境变量 `SC2M3_VIEWER_PATH` 指定了可选的独立解析器目录，内核测试会自动执行交叉校验；未配置时自动跳过该项。

本地测试样本放于 `tests/data/`（已列入 `.gitignore`，**严禁提交入库**）。拥有合法本地游戏客户端与 `CascLib` 动态库的开发者可按需本地提取样本：

```bash
python tools/extract_sample.py Marine.m3 Zealot.m3 --textures --casc-dll "<path-to-CascLib.dll>"
```

---

## 开源协议、声明与使用规则

### 1. 开源协议（`GPL-2.0-or-later`）与原创资产权利
- **插件源码协议**：本项目基于 **GNU General Public License v2.0 or later（`GPL-2.0-or-later`）** 开源发布，完整许可证文本见 [`LICENSE`](LICENSE)。底层 `core/structures.xml` 与部分二进制解析结构派生自同样遵循 `GPL-2.0-or-later` 的 [m3addon](https://github.com/SC2Mapster/m3addon) 与 [m3studio](https://github.com/Solstice245/m3studio)，完整原作者与社区研究致谢名单保留于 `core/structures.xml` 及 [`NOTICE`](NOTICE)。
- **二次分发要求**：您可以自由使用、研究、修改和再分发本插件，但任何包含本插件代码（或其修改版）的发行包必须继续以 `GPL-2.0-or-later`（或兼容的 GPLv3+）开放完整源代码，并完整保留 `LICENSE`、`NOTICE` 及原作者署名，**禁止闭源打包或加密售卖插件代码**。
- **创作者模型资产归属**：用户使用本插件创作、转换或导出的**原创** `.blend`、`.m3`、`.m3a`、`.dds` 等 3D 美术资产属于工具输出数据，**不受本插件 GPL 协议传染**，其著作权归创作者本人所有。

### 2. 非官方声明与商标/版权说明
- **非官方项目**：本项目为开源社区独立开发的互操作性工具，**与暴雪娱乐（Blizzard Entertainment, Inc.）无任何隶属、合作、授权、赞助或背书关系**。
- **商标与原生资产归属**：`StarCraft`、`StarCraft II`、`Blizzard` 等均为 Blizzard Entertainment, Inc. 的商标或注册商标。《星际争霸 II》及相关商业游戏客户端内的原生模型、贴图、着色器、文档与音频著作权均归原权利人所有；**本开源协议不授予提取、商用或公开再分发任何商业游戏专有资产的权利**。
- **无担保与备份提示**：本软件按“原样（AS IS）”提供，不附带任何明示或暗示担保（详见 [`NOTICE`](NOTICE)）。在对重要 `.blend` 工程或 `.SC2Map` / `.SC2Mod` 目录执行覆盖导出或 `Commit` 前，请务必做好数据备份。

### 3. 使用规则与社区互动红线
使用本插件或向本仓库提交 Issue / Pull Request 前，请仔细阅读并遵守 [`CONTRIBUTING.md`](CONTRIBUTING.md)：
1. **严禁传播盗版或专有游戏资产**：不得利用本工具批量解包并公开再分发或商业售卖受版权保护的游戏原生资产；**严禁在 GitHub Issue、Discussion 或 PR 中上传从商业游戏客户端提取的 `.m3`、`.m3a`、`.dds`、`.dll` 等专有二进制附件**（反馈原版模型兼容性问题时，请仅提供 CASC 内部路径文本与报错日志，或构造基础几何体最小复现工程）。
2. **遵守游戏服务条款**：使用本插件制作自定义地图或 Mod 时，须遵守暴雪《最终用户许可协议》（EULA）与《自定义游戏可接受使用政策》（Custom Game AUP），严禁用于制作破坏多人联机公平性的作弊/违规文件。
3. **代码贡献纪律**：提交 PR 须保持 `core/` 层零 `bpy` 依赖、不硬编码任何私人本机路径或密钥，并通过核心单测、Blender 集成测试及 `python tools/build_addon.py` 打包校验。
