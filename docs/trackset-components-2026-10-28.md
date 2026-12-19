# Track Set 骨骼通道可视编辑 · 2026-10-28

对应 `SC2ArtTools_中文文档.md` 拆分身体教程“创建轨道集”第 5 步：Root 仅保留 position/rotation，其他骨骼仅保留 rotation。此前需要手填动画 ID，本轮提供逐骨骼位置、旋转、缩放勾选。

## 使用

1. 选择模型，在 **SC2 M3 → 动画 → 新建 / 编辑轨道集成员** 打开对话框，或点击既有轨道集的成员按钮。
2. 输入片段与轨道集名。在可搜索、滚动的骨骼列表里逐行勾选“位置 / 旋转 / 缩放”。新建组会预选当前已选骨骼的三个通道；既有组按原成员读回。
3. 设置并行、优先级、默认轨道开关；材质/特效参数仍可在同一窗口勾选。其他通道 ID 入口保留，用于未提供专门编辑器的原生通道。
4. 导出 M3、M3A 或拆分文件。保存 `.blend` 后重开保留选择；重新导入 M3 可再次打开组继续编辑。

一个骨骼可以把位置放进 Move、旋转放进 Turn、缩放放进 Stretch。单个通道仍只能属于同片段内的一个轨道集，重复分配会明确报错且不覆盖已有目标文件。一个位置或缩放通道是三分量向量，旋转是四元数；不是分别选择 X/Y/Z。

## 数据行为

- 新配置按骨骼名与 `location/rotation/scale` 保存，导出时解析当前动画 ID。旧版 `bones` 整骨骼配置继续兼容，打开编辑器会展开为三个勾选。
- 选择没有轨道的通道不会生成占位关键帧；未分配轨道按原默认轨道开关处理。空组可以保存。
- 原生组先按各轨道读回精确分量，保留非骨骼和未知通道 ID、并行标志及优先级；仅打开再确认不会将部分通道扩为整骨骼。
- 原生组经过旧界面改名后，其成员按钮使用修改后的名称。
- 分配只移动轨道归属，保留样本及其他片段；STS 成员索引同步更新。未提供结构级骨骼改名重映射，失效骨骼会报错。
- 本轮不增加 Blender 内多轨道集混合播放器；SC2 游戏内优先级/分层播放仍需验收。

## 示例与验证

目录：`tests/output/trackset-components-2026-10-28/`。

- `trackset_components.blend`：普通立方体、两骨骼、Stand/Walk 两片段。LowerBody 只含 Lower 的位置/旋转；UpperTurn 只含 Upper 的旋转；Stretch 含两骨骼缩放，Upper 位置留在默认组。
- 同名 `.m3`、`.m3a`、`_split.m3`：三种导出均验证上述成员；`verification.json` 为实际导出分组，重复导出字节一致。
- `tests/test_blender_trackset_components.py`：7 项新回归，包含不同组拆同骨骼、旋转 UI 操作器、原生 Marine 载荷保留、保存重开/M3A/重导继续编辑、无效输入/冲突原子性、旧版配置和默认组关闭。
- `green.log`：25 项新旧 Track Set 和参数动画回归通过。
- `full-blender.log`：最终全量 **313 项通过**，275.095 秒；含指定 DDS 查看器只读 DLL 的 CASC 测试。
- `ui-verification.json`：真实 Blender UI 事件循环打开对话框并绘制列表；Upper 仅旋转勾选、Lower 全不选，加载与绘制一致且无异常。
- `installed-smoke.log`：实际安装版校验 71 文件哈希、重开示例、UI 操作修改组、片段隔离、M3/M3A/拆分、重复导出及注册/卸载。
- `previous-preview-smoke.log`：实际安装版同时验证上一轮系数动画、保存的烘焙顶点、渲染、导出和定时器清理。

## 安装

已安装至本机 Blender 5.2 `scripts/addons/sc2_m3`，71 个源文件哈希一致；重启 Blender 生效。包含上一轮尚未自动安装的速度系数模拟与样条自动刷新，审批服务此次恢复正常。

安装包 `sc2_m3_trackset_components.zip`，哈希清单 `installed-hashes.json`，覆盖前备份 `installed-backup-before-trackset-components/`。同目录 `install.cmd` 可重新安装。后台保存的 Windows 缩略图警告不影响 `.blend`，安装版已成功重开验证。
