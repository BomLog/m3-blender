# 前六项补齐进度 · 更新于 2026-10-31

> 最新续补（PBR、集合、批量转换、CameraCut、炮塔、普通丝带、运动碰撞及中断恢复）见 [2026-10-31 全缺口续补记录](all-gaps-progress-2026-10-31.md)。下文保留先前验收范围。

最新续补：[普通粒子力场与静态碰撞](particle-dynamics-2026-10-31.md)：局部/跨模型世界通道、四种力、动画强度、静态地形/物体反弹摩擦和次数剔除共用于预览与烘焙。仍不代表完整引擎模拟；具体限制见续补文档。

最新续补：[同源多色彩空间 DDS](texture-colorspaces-2026-10-31.md)：sRGB、Non-Color、Linear Rec.709 按源图和色彩空间生成独立输出，覆盖图层角色变化、保存重开和失败恢复；材质层对话框可指定源图空间。其他自定义 OCIO 空间尚未支持。

最新续补：[同源贴图的混合色彩空间导出](mixed-colorspace-textures-2026-10-31.md)：同一图像可同时给颜色和法线使用，生成独立 DDS，节点图共享图像时按角色分离副本。

此前收口：[导出失败恢复](export-transaction-2026-10-30.md)。M3/M3A/拆分导出中的 DDS、资源包、模型、Commit 文件和转换后的材质引用，现在能在普通异常后一起恢复。断电/进程强杀下的自动恢复不在本轮范围内。

最新续补：[10 月 30 日原生三角碰撞预览](triangle-physics-2026-10-30.md)，以及真实资产粒子 Vector2 与材质 uint32 最高位导入修复。

后续更新：[刚体多碰撞形状编辑](physics-shapes-2026-10-29.md) 已补齐 PHSH v2/v3 的逐形状管理、凸包编辑及 Compound 预览；下表的“原生多形状编辑”仅剩旧版本支持与三角几何编辑边界。

范围按用户要求的前六组工作流：G01；G03；G05/G07；G04；G06/G08/G09；G10/G11。不是把 G01–G06 当作六项。

本轮已实现下表所列能力并通过回归，但**六组还没有全部补齐**。制作、Blender 预览、DDS 查看器对照和 SC2 游戏验收是不同的完成条件。本表更新 10 月 28 日审查中已过时的限制；未涉及的 G02/G12–G14 仍沿用原审查。

| 工作流 | 本轮可用能力 | 尚未关闭的缺口 |
|---|---|---|
| 1. 动画片段 G01 | 普通/原生新增、复制、删除；独立 Action、原生轨道、参数、事件、Track Set 和特效动作；删除清理关联；共享轨道隔离、保存重开及连续导出 | 未发现这组已定义范围内的未实现入口；更多游戏资产的兼容性仍需扩大样本 |
| 2. 材质 G03 | 当前材质/参数动画实时采样；恢复原节点；Standard 透明、Alpha、环境/遮罩、AO、Lightmap、Fresnel、UV 动画及平面/三平面坐标；Principled 常量金属度及粗糙度映射 | 复杂节点图/贴图驱动金属度自动烘焙；各映射组合完整像素验收；Hyperion 高光仍有差异 |
| 3. 原生编辑和刷新 G05/G07 | 参数、骨骼/材质绑定、独立复制/删除、关联索引重映射；粒子/丝带输入变化重建；无效编辑保留上一有效预览；PHSH v2/v3 多形状管理及独立凸包编辑 | 非加法变化的旧记录版本、旧版物理形状及三角拓扑编辑；不能将所有旧版字段视作已覆盖 |
| 4. 纹理 G04 | BC1/BC3/RGBA8/BC3N、mipmap、RGB 法线 X→Alpha/Y→Green；同源 sRGB/Non-Color/Linear Rec.709 及法线独立编码；共享图像分离；显式层选择源图空间；角色变化/保存重开；重名/缺失/用户文件保护；M3/M3A/拆分 Commit 依赖；普通异常下整批恢复 | 其他自定义 OCIO 空间；复杂材质图烘焙；大图压缩性能未校准；没有进程崩溃后的自动恢复 |
| 5. 特效 G06/G08/G09 | 随机范围、平滑/Hold、中点/Overlay 参数；红通道概率网格发射、PARC；世界/局部发射、跨步长 Squirt、全局预算、确定性重置；内置噪波；普通粒子方向/径向/阻尼/漩涡力、通道及动画强度、静态表面反弹/摩擦/次数剔除；样条寿命剔除、相机朝向、多层材质/UV/RGBA；实际表面投影、淡入/保持/淡出、Alive 重启、静态出生位置及距离衰减；光/相机显示、目标相机烘焙 | 丝带力场与碰撞、动态碰撞/子发射器/碰撞投影、力场与引擎校准、屏幕空间合成、模型/路径发射、地图环境；投影 Infinite Hold 编码和引擎坐标校准；灯光/景深仅近似 |
| 6. 物理/行为 G10/G11 | 凸包闭合拓扑/质量属性；双端关节；PHSH v2/v3 多形状编辑、Compound 预览；PHSH v3 原生三角预览；PHRB v3→v4 动态状态；Bullet/Simulate；炮塔部件轴向/权重和 PATU v1 升级；Billboard/IK/Warp/ShadowBox 创建编辑复制删除写回；Billboard 相机/世界/局部轴预览；IK 地形搜索、速度、阈值预览 | 新三角碰撞网格 BVH、三角拓扑与旧版形状编辑、Domino/Bullet 校准；炮塔权重/轴向完整瞄准模拟；Warp 变形、ShadowBox 动态阴影裁切；游戏验收 |

## 使用方式

- 片段：动画面板新增/复制/删除。修改副本不会反向修改原片段。
- 材质：启用实时预览；Layout 切到“材质预览”或渲染模式，Solid 不显示完整着色。继续编辑原节点时使用“恢复原节点”。
- 原生特效：选节点后编辑参数、复制/删除、绑定骨骼/材质。修改使粒子预览重建；烘焙需重新执行。
- 普通粒子：力场与粒子通道匹配后自动启用内置受力预览；“静态碰撞表面”设置地形和物体集合，再开启粒子相应碰撞标志。
- 纹理：导出选项开启 DDS 制作、mipmap、纹理打包；输出到 `Assets/Textures`。来源记录保护用户手动替换的文件。
- 物理：凸包先拾取源网格；关节两端均需刚体，再绑定各自参考坐标。清除“物理与关节预览”后恢复原动画。
- Billboard/IK：使用“Billboard / IK 预览”。可选择模型之外的独立地形网格，按当前片段烘焙 IK 目标；地形/参数变化后重新预览。留空地形可手动移动目标。接触点使用末端骨骼头部（文档 Bone 2 位置）。Billboard 随相机/帧更新。

## 后端与边界

可选外部参考后端通过环境变量 `SC2M3_VIEWER_PATH` 指定，CASC 动态库通过 `SC2M3_CASCLIB` 或插件偏好设置指定。网格发射、匹配的粒子力场和选定静态碰撞表面使用内置模拟器。`SC2M3_BACKEND=builtin` 强制内置后端，自动测试与默认运行均采用内置后端。

新增内置噪波不自动改变 DDS 查看器算法。两套后端的高级字段尚未全部统一，不能把“可编辑并导出”说成“默认预览全部已模拟”。噪波为确定性平滑噪声近似，并非已验证的 Blizzard 内核；Bullet 也不是游戏的 Domino。

烘焙粒子网格现已在普通模型候选网格阶段显式排除，避免尾焰卡片误写为主体区域；仍可保存 `.blend` 和渲染。

## 验证证据


最终整合验证：Blender **419 项**、核心 **84 项**、安装目录 **75 项**通过。91 个插件文件与安装包/安装目录 SHA256 一致，已备份安装到本机 Blender 5.2；重启后生效。CASC 全量使用用户确认的 `CascLib_readonly.dll`，两项真实存储测试启用并通过。

证据目录：`tests/output/particle-forces-2026-10-31/`；全量日志为 `full-blender-casc-configured.log`，此前 `full-blender.log` 保留旧 DLL 配置导致两项失败的记录。交付合集 `sc2_m3_delivery_2026-10-31.zip` 包含插件 ZIP、文档与普通模型/纹理/碰撞示例。整合包覆盖当前全部源码，不代表上文未完成项已关闭。

以下为 10 月 29 日历史验证；10 月 30 日结果见页首两份续补文档及其日志，勿将下方旧计数当作当前总数。

- [Blender 全量](../tests/output/six-items-final-blender-2026-10-29.log)：378 项通过；[核心全量](../tests/output/six-items-final-core-2026-10-29.log)：84 项通过。
- 全量之后仅增加测试，未修改插件源码：[材质保存重开/行为专项](../tests/output/live-reopen-behavior-2026-10-29.log) 9 项通过。现有 379 个 Blender 测试，不声称最终全量运行了 379 项。
- [导出边界](../tests/output/preview-boundaries-green-2026-10-29.log)、[局部网格粒子](../tests/output/particle-mesh-green-2026-10-29.log)、[IK 地形](../tests/output/ik-terrain-green-2026-10-29.log) 通过，并已包含在全量中。
- [新鲜 DDS 查看器渲染](../tests/output/six-items-2026-10-29/viewer_30.png) 使用用户项目真实 OpenGL 渲染器；[Blender 原图](../tests/output/six-items-2026-10-29/hyperion_live_30.png)。同 Hyperion、Walk、30 fps 第 30 帧、贴图和视角。舰体高光略柔；参考帧尾焰为圆形亮光，没有人为改成长尾焰。
- 三份普通模型 [Crate.blend](../tests/output/six-items-2026-10-29/Crate.blend)、[Beacon.blend](../tests/output/six-items-2026-10-29/Beacon.blend)、[Pylon.blend](../tests/output/six-items-2026-10-29/Pylon.blend) 及同名 `.m3`：各有网格/材质/动画/物理/灯光，连续导出、查看器独立解析和保存重开通过，见 [验证记录](../tests/output/six-items-2026-10-29/examples-verification.json)。这些是流程测试基本体，不是外部成品资产。
- [Hyperion 并排对照](../tests/output/six-items-2026-10-29/hyperion_comparison.png)：本轮新鲜查看器渲染与保存重开的 Blender 场景，前景并集 RGB 平均绝对误差为 5.77/255。这个指标仅描述这一帧，不代表所有材质/帧均达到同样精度。
- 已安装本机 Blender 5.2，87 个文件逐一验证 SHA256；原文件备份在 `installed-backup-before-six-items/`。[安装目录专项验证](../tests/output/six-items-2026-10-29/installed-verification.json)：37 项通过，确认所有插件模块来自安装目录。重启 Blender 后使用新版本。
- [安装包](../tests/output/six-items-2026-10-29/sc2_m3_six_items_progress.zip)、[备份安装脚本](../tests/output/six-items-2026-10-29/install_verified.py)。第一次自动审批超时未执行，按工具允许重试后安装成功。

未进行本轮 SC2 编辑器/游戏验收。新三角 BVH 和引擎专属合成/求解等仍保持开放，不以空占位或凸包替代后宣称完成。
