# 样条预览模拟与自动刷新 · 2026-10-28

本轮先补齐速度系数的预览和烘焙，验证通过后继续完成下一项：样条编辑数据变化时自动刷新预览。

## 速度系数

每条样条段的起始/末端系数，分别乘到该段两端的贝塞尔控制柄上。1 保持长度，0 收起控制柄，负值反向；锚点位置保持不变。每帧从当前片段读取系数动画，预览和烘焙共用同一采样路径。

新建控制点的两个系数默认改为 1，包括没有打开控制点编辑器、直接导出的节点。旧 `.blend` 中明确保存的 0 和原生 M3 数据保持原值：若旧制作示例想保留原来的弯曲形状，请把两个系数设为 1，或使用本轮新示例；0 现在会实际收起对应柄。

依据及准确性范围：

- `SC2ArtTools_中文文档.md` 第 21 节：Speed 是贝塞尔控制点距离；文档没有给出这两个系数的独立计算公式。
- 本机 `tests/.tmp/compare/M3_Import/M3 Import M3DataStruct.ms` 的 `M3SD_SubRibbon` 将两个字段读为 `rfaSpeedMult/rfaSubSpeedMult`；`M3SD_ScSubRib.copyData` 用末端基础速度乘 `rfaSubSpeedMult` 还原 Speed。
- 本机原生 SpineCrawler、PsiStorm、colossus_firebeam、laserdrillbeam 和 soa_purifierbeam_upgrade 的样条系数均接近 1，与中性乘数一致。
- SC2 标准丝带着色器（`ribbon.fx`）使用四个控制点的三次贝塞尔公式。

末端乘法有导入器实现依据；起点对称应用和多点串联属于本插件的格式解释。尚未在 SC2 编辑器中逐参数对照，不能把数学一致性测试称为游戏视觉一致性验证。

## 下一项：自动刷新

启动样条预览后，每 0.35 秒检查制作输入变化。修改控制点位置、方向、速度、系数，增删/重排控制点，修改噪波/重力等设置，以及参数关键帧、曲柄和插值后，都会自动重建预览。停在同一帧也生效。

只比较制作数据和参数曲线，不把播放时不断变化的求值结果当成修改。普通播放沿用缓存，不反复导出。导出采样期间抑制预览回调重入。生成网格保持与 M3 源模型隔离。

无效修改保留最后有效的预览并在控制点面板显示错误；修正后自动恢复。删除最后一个样条节点会清除对应预览。清除预览、加载文件和卸载插件时清理缓存/定时器。重开文件后需要再次启用预览。

此次自动刷新针对样条制作数据和参数关键帧；不包括普通粒子模拟器的自动重建，也不包括材质贴图、曲线 modifier 或结构级骨架编辑的全部失效判断，这些改动仍需手动刷新。

## 验证

产物目录：`tests/output/spline-preview-2026-10-28/`。

- `factors-red.log` / `factors-green.log`：先确认系数无效与默认值错误，再修复；48 项相关测试通过。
- `refresh-red.log` / `refresh-green.log`：自动刷新专项及关联回归，25 项通过。
- `full-blender.log`：最终全量 **306 项通过**，270.013 秒。CASC 使用 DDS 查看器的已验证只读 DLL。
- `package-smoke.log`：隔离解压安装包，验证保存重开后系数动画、烘焙顶点逐帧一致、渲染、M3/M3A/拆分导出及定时器清理。
- `timer-verification.json`：隐藏的独立 Blender 窗口中运行真实 UI 事件循环，无手动调用刷新函数。修改偏移后的最大顶点位移约 1.00075，修改关键帧后约 1.61556；均自动生效，最后定时器已移除。
- `spline_preview.blend`：两个控制点的四条系数动画，Stand/Bend 两片段，附 Stand 的 0–30 帧烘焙网格；配套 `.m3`、`.m3a`、`_split.m3` 和 `verification.json`。
- `frame_00.png` / `frame_15.png` / `frame_30.png`：已检查的完整构图渲染；安装包重开渲染保存在 `installed_frame_00.png` / `installed_frame_30.png`（文件名前缀沿用验证脚本，实际使用隔离解压包，不代表已安装）。

## 安装状态

后续 [Track Set 骨骼通道版本](trackset-components-2026-10-28.md) 已成功安装并包含本轮全部变更；该目录的 `previous-preview-smoke.log` 验证实际安装版重开本轮示例。下文保留本轮当时的审批故障记录。

本轮自动写入 Blender 插件目录未执行：自动审批接口返回 404，提示当前组不支持 `codex-auto-review` 模型。这是审查服务故障，不是安全性拒绝。此前安装的控制点参数动画版本仍在本机。

`sc2_m3_spline_preview.zip` 包含 71 个源文件，哈希见 `package-hashes.json`，已按解压包完成验证。双击同目录 `install.cmd` 可安装；脚本先备份被覆盖的文件到 `installed-backup-before-spline-preview/`，再逐文件验证哈希。安装后重启 Blender。`installed_smoke.py` 可用于安装后的再次验证。
