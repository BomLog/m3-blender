# 动画片段重命名及关联同步 · 2026-10-28

依据 `SC2ArtTools_中文文档.md` 第 17 节第 6 项：**Rename（动画）会提示用户重新定义当前活动动画的名称**。本轮补齐该入口，支持普通模型与导入的原生 M3。

## 使用

1. 选中模型骨架，在 **SC2 M3 → 动画片段** 选择片段。
2. 点击 **重命名动画片段**，填写新名称，例如 `Stand Work` 或 `Stand 01`。参数动画区域也有相同入口。
3. 保存 `.blend` 或导出 M3、M3A、特效拆分文件。

名称按 SC2 的英文动画标记填写；拒绝空名、控制字符、非 ASCII 名称和模型内重名。首尾空格会移除。本轮没有新增动画标记词典校验，也不会自动追加变体编号。

## 关联与保留

- 更新片段列表、模型与特效动作的片段归属、Track Set 成员配置和默认轨道导出开关、新建事件的片段归属，以及采用原片段名的 NLA track/strip 标签。
- 原生序列的名称和对应 STG 名称一起更新；Track Set 自身名称保持独立，例如 `Cover_Shield` 不会因片段改名而自动改名。
- 起止时间、移动速度、权重、混合时间、flags、动画集字节以及各轨道关键帧/事件载荷保持原有数据。参数绑定读取源文件时按当前名称恢复曲线；预览和烘焙使用相同的名称映射。
- 原始归档保持不变。记录“源名称 → 当前名称”，支持连续改名、通过临时名交换两个名称、恢复原名和重复导出；普通模型直接生成当前名称，避免二次套用映射。
- **Blender Action 数据块标签与 M3 片段名分开**。重命名入口修改片段归属，不强制修改 Action 标签，因此另一个模型有同名 Action 也不会导致导出名变成 `.001`。经过该入口改名的片段，以面板里的片段名为准；再次改名也使用该入口。
- 保留重命名动作的 Blender 数据引用，防止未挂到 NLA 的非当前片段在保存重开时被清理。
- 其他模型共用同一个 Action 时拒绝修改，先让动作独立即可；验证失败不修改片段。原生归档中没有对应 Blender Action 的片段仍占用其名称，避免生成重复序列。

## 验证与示例

目录：`tests/output/clip-rename-2026-10-28/`。

- `native_clip_rename.blend`：在上一轮原生特效示例上，将 Stand/Walk 改为 Stand Work/Walk Fast；包含关联事件和默认轨道配置。模型选择 Stand Work，而特效当前编辑动作仍为 Walk Fast，预览在第 15 帧保持 x=3。
- `ordinary_clip_rename.blend`：普通立方体与双骨骼；另一份 Action 占用 Stand Work 标签，导出片段仍准确命名为 Stand Work，UpperBody 的位置通道成员也随之迁移。
- 对应 M3/M3A/特效拆分文件、`verification.json`；原生示例重复导出的 M3 字节一致。
- `tests/test_blender_clip_rename.py` 覆盖全部原生轨道载荷、连续改名/交换/恢复、名称冲突、失败原子性、共享动作保护、事件与 Track Set 配置、保存重开、参数曲线恢复、特效关联、预览及 M3/M3A/拆分导出。
- `full-blender.log`：327 项全量回归通过，331.651 秒，包含 DDS 查看器的只读 DLL CASC 回归。全量运行后补充“归档片段没有 Blender Action 时仍占用名称”的边界检查；最终代码的 `final-focused.log` 9 项专项全部通过，21.161 秒。
- `installed-smoke.log`：安装版 72 文件哈希一致；重开普通/原生示例、通过 UI 操作器再次改名、事件/特效关联、预览坐标、重复 M3/M3A/拆分导出及插件卸载通过。

完整片段新增、删除、复制，以及动画集合的分组/禁用工作流仍有后续缺口。本轮验证名称及数据关联，不等同于游戏内动画模糊匹配的验收。

## 安装

已安装到本机 Blender 5.2 的 `scripts/addons/sc2_m3`，重启 Blender 生效。

- 安装包：`tests/output/clip-rename-2026-10-28/sc2_m3_clip_rename.zip`
- 源码/安装哈希：`package-hashes.json`、`installed-hashes.json`
- 覆盖前备份：`installed-backup-before-clip-rename/`

后台生成示例时出现 Windows 缩略图写入警告；两份 `.blend` 均已由实际安装版成功重开并导出。
