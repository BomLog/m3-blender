# SC2 Art Tools 与插件当前对照

当前依据：SC2 Art Tools 官方帮助文档 (§1–§54)、[0.4.0 引擎预览](editor-preview-2026-11-04.md)、[0.3.1 菜单](menu-audit-2026-11-01.md)、[0.3.0 Creep 材质](special-material-creep-2026-10-31.md)、[能力与剩余缺口](all-gaps-progress-2026-10-31.md)、[工作流](workflow.md)。下方折叠区保留早期对照，不能用于判断当前功能。

| 工作流 | 已实现并有测试覆盖的范围 | 仍需实机验收或受外部/协议限制的边界 |
|---|---|---|
| 普通模型转换 | 网格、四套 UV、顶点色/切线、多材质、四影响蒙皮、骨架动作、按组批量转换、Move Objects To Zero、Default Stand 与失败回滚 | 任意修改器/约束/NLA 混合直接转换 |
| 骨骼与附加点 | 普通/原生新增、改名、预制链条、删除无引用叶骨骼，保守导出精简与索引/IREF 同步；完整 §28 SC2 附加点目录、命中/附着体积（盒/球/胶囊/圆柱）及自动编号冲突检查 | 带权重/动画/子骨骼的删除替代与重排、未解码结构、完整 Med/High 精简 |
| 动画（Anim Props / §46–§50） | 片段新增（含标准名预设、自动变体编号、Non-Looping、Start On Creation、§50 默认优先级）/复制/删除/改名、Goto Time Zero、时间排序与步进、动画集合一键操作（反选/时间排序/时间轴同步/范围采用）、名称检查、§49 模糊匹配测试器、骨骼/参数轨道集 | SC2 游戏内多轨道层叠播放与全部标记调用实机验收 |
| 标准材质与贴图（§36, §44–§45） | Standard 14 层、材质/高光预设、25 项完整 Flags、`depth_blend_falloff`、`blend_mode_emis2`/`blend_mode_layer`、`hdr_envi_*`、`parallax_height`、`export_vertex_rgba`、Triplanar、RTT 通道同步、完整 Fresnel 与 AVI 视频参数；实时预览、Principled 烘焙、BC1/BC3/BC3N/mipmap、Cache DDS、Use Mopaq 开关与依赖打包 | 复杂自定义着色器闭包/自定义 OCIO 工作色域、游戏内 DirectX 着色器精确对比 |
| 特殊材质（§37, §39–§43） | 全部 7 种特殊材质完整导入/保留/创建/编辑/预览/导出：Creep (`CREP`)、Displacement (`DIS_`)、Terrain (`TER_`)、Splat Terrain Bake (`STBM`, 自动升级 `MODL` v26)、Volume (`VOL_`)、Volume Noise (`VON_`, 自动升级 `MODL` v25)、Composite (`CMP_`+`CMS_` 含子材质递归依赖与校验)，以及材质级参数动画绑定（`parallax_height` / `strength_factor` / `density` / `scroll_rate` / `alpha_factor` 等） | 地图实时菌毯/地形采样、屏幕空间折射与 SC2 Ultra 3D 体积噪波仅在游戏引擎生效，Blender 侧提供近似预览 |
| 特效（§19–§25） | 原生节点编辑/复制/删除、独立变换；`PAR_` 升级 v24（屏幕空间 UV、样条发射 `SVC3`、模型粒子 `SCHR`、Auto Max Particles、Kill Sphere、`Simulate Init` 预泵、仅物体碰撞与 `emit_type=2` 修复）；普通丝带与样条丝带噪波及全部叠加波形、`SRIB` 控制点叠加、10 层 Splat `PROJ` 投影器与边界读回、力场世界通道、粒子/丝带/样条预览和烘焙 | 碰撞派生子系统与贴花、动态变形网格碰撞、地图全局风场与 SC2 引擎视觉校准 |
| 相机、灯光与事件（§26–§35） | Omni / Spot / Directional 灯光直建与预览、自由相机与目标相机直建/烘焙、ShadowBox 线框盒；全部 13 种 §33 事件类型、多关键帧 `sdev` 轨道编辑与 `< / + Key / - Key / > / Change Type` 导航、CameraCut 前 1 ms 补键 | 光照/景深/投影与游戏精确对齐、碰撞触发与 Infinite Hold 校准 |
| 行为与物理（§18, §22–§23, §32–§35） | 炮塔/LookAt 行为列表、标准 ID 与 6 套角度权重预设、5 项轴向对齐/翻转工具、偏航/俯仰开关、视口选中关联骨骼与多目标预览；刚体 22 种物理材质与标志提示、复合多形状与凸包生成、`PHYJ` 形状碰撞与断裂阈值 + 7 项参考系对齐工具、Billboard/IK 节点按名选骨与预览 | 新建任意三角碰撞网格 BVH (`DMMN`/`MT16`/`MT32` 算法未公开，原生网格完整保留)、旧版 PHSH v1 凸包生成、完整游戏物理验收 |
| 输出、悬崖与恢复（§16, §53） | `Complete` / `Model Only` / `Anim (.m3a)` / `MultiAnim`（逐片段 `.m3a`）、拆分导出灯光/粒子、空间分块细分（`Subdivide Meshes` XY/XYZ）与同材质区域合并（`Separate Meshes=False`）、悬崖/变体/`_xtra*` 命名校验与过滤、独立 `Commit`（强制制作 DDS + Mopaq + 关缓存并自动恢复原设置）、Live Update 与进程中断事务恢复 | SC2 实机与战役 Mod 交互验收 |
| SC2 引擎预览 | 隔离生成完整模型、动画、DDS/Cutscene、模板复用、`Preview Add`（向最近一次预览 Cutscene 追加模型）与命令行打开编辑器 | 原版 3ds Max `Star2ExporterLib.SetDataForPreviewer` IPC 内存共享热更新协议未公开；需本地安装 SC2 编辑器实机验证画面 |

以上各行仅代表已实现并经自动化测试覆盖的范围；Blender 端测试和二进制回读不能替代 StarCraft II 游戏引擎实机验收。

<details>
<summary>早期对照表（历史基线，含已被后续实现取代的缺口）</summary>

# 原版 SC2ArtTools 与本插件功能对比（历史）

- 原版：3ds Max 插件（Blizzard SC2 Art Tools 官方界面与帮助文档行为基准）
- 本插件：Blender 5.2 插件 `addons/sc2_m3`
- 图例：✅ 已实现　🟡 部分／有替代　❌ 未实现
- **导出预览（Preview / Cutscene Editor）按要求不列入对比**

## 一、导出（Export Floater）

| 原版功能 | 说明 | 本插件 | 备注 |
|---|---|---|---|
| Export / Export Selected | 整体或选中导出 | ✅ | 导出 `.m3`，几何重建 |
| Source = Objects / Scene | 多模型导出模式 | ✅ | 「导出多模型变体」`<基础名>_NN` |
| Anim Quality: Low/Med/High/Ultra/Uncompressed | 动画压缩质量 | ✅ | **导出选项**：按容差抽帧（Marine 521KB→371KB） |
| Bone Reduction: None/Normal/High | 骨骼精简 | 🟡 | 导出时写入未引用骨骼数量提示，不自动删除 |
| Separate Meshes / Subdivide / Chunk Size | 网格分块与细分 | ❌ | 按 region 原样 |
| Move Objects To Zero | 导出时把物体归零 | 🟡 | 用骨架原点作 pivot，无开关 |
| Match Anim Groups by object names | 按对象名匹配动画组 | ❌ | 未实现 |
| Make DDS / Cache DDS / Mopaq paths | 贴图转 DDS、路径风格 | ❌ | 直接用原贴图路径 |
| **Split Lights / Split Particles** | 把灯光/粒子拆成独立 m3 | 🟡 | **可导出**只含灯光或只含粒子的 m3；热更新未做 |
| LiveUpdate Floater | 改一处自动重导 | ✅ | **实时更新**：改动后 2 秒自动重导 |
| Set BuildPath / Commit | 提交到构建目录 | ✅ | **导出选项**里可设提交目录，导出后自动复制 |
| 32bit preview | 32 位预览进程 | ❌ | 不适用（Blender 原生） |
| `.m3a` 动画文件 | 只导动画 | ✅ | 「导出动画 (.m3a)」 |
| 贴图改名/换图写回 | | ✅ | 材质属性也可写回 |

## 二、动画（Anim Props / Track Sets）

| 原版功能 | 本插件 | 备注 |
|---|---|---|
| 动画列表：新建/删除/重命名 | 🟡 | 可改名字/起止/权重/flags；**新建片段**未做 |
| Start / Length | ✅ | 面板可改起止（ms） |
| Goto Time Zero | ✅ | 用 Blender 时间轴（帧 0） |
| Rarity % | ✅ | 对应 `SEQS.frequency` |
| MoveSpeed | ✅ | `SEQS.movement_speed` |
| Non-Looping | ✅ | `flags` bit0 |
| Default Priority（按名字） | ✅ | 文档 §50 正则表 + 显示 |
| Start On Model Creation | ❌ | 对应 `flags` 某位，未暴露 |
| Anim Sets（动画分组） | ❌ | 未实现 |
| SubAnim Tracks：Add/Remove/Rename/Priority | ✅ | 轨道集面板 + 优先级 |
| Track Sets Editor（骨骼级轨道勾选） | 🟡 | 只能看轨道数与名字，不能逐条勾选 position/rotation/scale |
| 在 Blender 改动作并导出 | ✅ | 采样回写轨道 |
| IK_Leg_Behavior（碰撞/精度） | ❌ | 未实现 |
| Turret_Behavior（yaw/pitch 限制、对齐、翻转） | 🟡 | 可搭 TRACK_TO 瞄准；限制角度范围未做 |

## 三、材质

| 原版功能 | 本插件 | 备注 |
|---|---|---|
| SC2 材质六槽映射 | ✅ | diff/norm/emis/alpha/gloss/spec |
| 混合模式 / 双面 / alpha test / 优先级 | ✅ | 面板可改并写回 |
| Standard ↔ SC2 材质互转 | ❌ | 未实现 |
| Fill material editor / Autoname submaps | ❌ | Max 专用操作 |
| 复制贴图路径 | ❌ | 未实现 |
| Flipbook Gen（生成图集） | ❌ | 未实现 |
| Cubemap Gen | ❌ | 未实现 |

## 四、骨骼 / 附加点 / 事件

| 原版功能 | 本插件 | 备注 |
|---|---|---|
| 导入骨骼与蒙皮 | ✅ | 顶点组 + Armature |
| Create SC2 Attach Point | ✅ | 面板新增 + 预设（Ref_/Vol_） |
| Add Base Attach Points（一套标准点） | ✅ | 「全套附加点」 |
| Rename Attach Points | ✅ | 改空物体名即可 |
| Create SC2 Event | ✅ | **可新建**：写入片段的 sdev 轨道（名字/payload/骨骼/时间） |
| Rename selected Events | ✅ | 导出时改名（可链式：先改名再按新名删除） |
| Combine Duplicate Events | ✅ | 同一轨道内按（名字, 骨骼）去重 |
| SoundEvents from text file | ✅ | **批量导入**：从文本创建事件（名字 + 可选时间） |
| 预制骨骼（人形链条） | ✅ | 本插件新增，原版无此功能 |

## 五、特效与物理

| 原版功能 | 本插件 | 备注 |
|---|---|---|
| Create SC2 Particle / Ribbon / Spline Ribbon | ✅ | 粒子、丝带、**样条丝带**（RIB_ + SRIB）都可新建 |
| Create SC2 Force / Projector | ✅ | **可新建**（写回 FOR_ / PROJ） |
| Create SC2 OmniLight / FreeCamera / TargetCamera | 🟡 | **可新建灯光与相机**（写回 LITE / CAM_），相机类型只有一种 |
| Convert to SC2Cameras | ❌ | 未实现 |
| SC2Physics Box/Sphere/Capsule/Cylinder/ConvexHull | ✅ | **可新建**（PHRB + PHSH） |
| 关节：Spherical / Revolute / Cone / Weld | ✅ | **可新建**（PHYJ） |
| 布娃娃 | ❌ | 只表示数据 |
| 粒子实时预览 | ✅ | 视口叠层，用原渲染器数学 |
| 粒子烘焙成网格 | ✅ | 形态键 + 材质 |
| 转为可编辑（特效变网格） | ✅ | 本插件新增 |

## 六、工具

| 原版功能 | 本插件 | 备注 |
|---|---|---|
| Properties Lister（属性总览） | 🟡 | 面板显示行为/轨道/顶点摘要，无完整列表 |
| Display Settings（显示开关） | 🟡 | 骨骼集合显示、附加点显示 |
| Expand/Collapse SC2 Helpers | 🟡 | 隐藏/显示 gizmo |
| Log Floater | ❌ | 用 Blender 信息栏 |
| Help / About | ❌ | 无 |

## 结论：最大缺口（不含导出预览）

| 优先级 | 缺口 | 影响 |
|---|---|---|
| 1 | 导出选项：骨骼精简 / 网格分块 / DDS 生成 | 动画压缩与提交目录已做 |
| 2 | Anim Sets / Start On Creation | 模型里没有样可参考，需要真实样本 |
| 3 | **布娃娃物理模拟** | 形状与关节已可新建，但没有物理解算 |
| 4 | **导出选项**（动画压缩、骨骼精简、分块、DDS、Commit） | 产物与游戏管线的一致性 |
| 5 | **Anim Sets + Start On Creation + 事件新建** | 动画分组与事件驱动不完整 |
| 6 | **Track Sets Editor 的逐轨道勾选** | 只能改名/优先级，不能关掉 position/rotation/scale |

## 本插件比原版多出来的能力

- 骨骼/附加点**预制件**
- 粒子**烘焙成网格**、特效**转为可编辑**
- `.m3a` 导出、**多模型变体**导出
- 材质属性**双向编辑**
- 动作**回写**（改关键帧导出）
- 头部/炮塔**约束搭装**（LookAt / 瞄准）

</details>
