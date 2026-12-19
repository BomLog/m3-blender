# 使用规则与贡献指南 (Usage Rules & Contributing Guide)

感谢关注与使用 **SC2 M3 for Blender**！为保障开源社区长期健康运作、防范知识产权与合规风险，所有使用者与代码贡献者请遵守以下使用规则与开发约定。

---

## 一、插件使用规则（面向所有用户与 Mod 创作者）

### 1. 允许与鼓励的用途
- 在 Blender 5.2+ 中创建原创 3D 角色、建筑、特效、物理与动画，并导出为 `.m3` / `.m3a` 用于《星际争霸 II》自定义地图与 Mod 创作。
- 学习与研究 M3 三进制文件结构、骨骼蒙皮、粒子/丝带模拟及 Blender 5.x Slotted Actions 插件开发技术。
- 在遵守 `GPL-2.0-or-later` 协议的前提下自由修改本插件源码、提交修复补丁或发布开源分支。

### 2. 严格禁止的行为（合规红线）
1. **禁止非法分发受版权保护的游戏原生资产**
   - 本插件的本地 CASC 提取与模型导入功能**仅供拥有合法游戏客户端的用户在本地学习、排错与制作合法自定义地图参考**。
   - **严禁**将从《星际争霸 II》《风暴英雄》或其他第三方商业游戏中解包提取的专有模型、贴图、音频或加密脚本打包进公开商业项目、付费售卖，或违反原权利人许可协议进行跨平台盗用与再分发。
2. **禁止用于破坏游戏公平性或违规用途**
   - 不得利用本插件制作用于多人天梯/联机对战作弊（如透视修改、碰撞/视野篡改外挂）的违规文件，不得违反暴雪《最终用户许可协议》（EULA）与《自定义游戏可接受使用政策》（Custom Game AUP）。
3. **禁止闭源捆绑或抹除署名**
   - 本插件采用 `GPL-2.0-or-later` 开源协议。**严禁**将本插件代码（或其修改版）打包为闭源/加密付费插件售卖，或移除 `LICENSE`、`NOTICE` 及 `core/structures.xml` 中的原作者致谢声明。

---

## 二、仓库互动与 Issue 提交规则

在 GitHub 提交 Issue（错误报告或功能建议）时，请遵守以下规范：

1. **禁止在 Issue / Discussion 附件中上传商业游戏专有二进制文件**
   - **请勿直接上传**从商业游戏客户端提取的 `.m3`、`.m3a`、`.dds`、`.SC2Mod` 等受版权保护的原版资产附件。
   - 如问题仅在特定原版模型上复现，请在 Issue 中**仅提供该资产在 CASC 中的路径名称**（例如 `Assets\Units\Terran\Marine\Marine.m3`）及 `python tools/inspect_m3.py <file.m3> --sections` 的纯文本结构摘要；或使用 Blender 基本几何体（立方体/球体/纯色 PNG）构造最小可复现 `.blend` 示例后上传。
2. **附上完整环境与复现步骤**
   - Blender 具体版本号（如 `Blender 5.2.3 LTS` 或 `Blender 5.3.1`）与操作系统（Windows / macOS / Linux）。
   - 插件版本（如 `0.5.0`）及安装方式（ZIP 磁盘安装 / `install_addon.py`）。
   - 完整的 Python 报错堆栈（可在 Blender 顶部菜单 `Window > Toggle System Console` 或导入日志弹窗中复制）以及明确的操作复现步骤。

---

## 三、代码贡献规范（Pull Request 规则）

欢迎提交 Bug 修复、跨平台改进、文档完善与新特性 PR！提交代码前请确认满足以下工程纪律（架构细节见 [`docs/development.md`](docs/development.md)）：

1. **严禁提交专有资产与本机隐私信息**
   - PR 中**绝对不能包含**任何暴雪或第三方商业游戏的 `.m3`、`.m3a`、`.dds`、`.dll`、加密/解密脚本副本、`.blend1` 备份文件，以及任何硬编码的本机绝对路径（如 `C:\Users\...`、`E:\Code\...`）或 API 密钥。
2. **遵守三层架构边界**
   - `addons/sc2_m3/core/` 为纯 Python M3 二进制内核层，**严禁导入** `bpy`、`bmesh`、`mathutils`、`gpu` 等任何 Blender 模块，确保可在标准 Python 下独立运行与单测。
   - `addons/sc2_m3/blender/` 负责 Blender 场景转换、增量补丁写回与可逆预览；所有磁盘文件写入须接入 `ExportTransaction` 保证异常原子回滚。
   - 原生导入模型导出须遵守“归档-补丁（Archive-and-Patch）”契约，不得无故覆盖或清空用户未编辑的原生 section。
3. **兼容 Blender 5.2+ 现代 API 与生命周期清理**
   - 动画读写必须使用 Blender 4.4+/5.x 的 Slotted Actions（`channelbag.fcurves`），不得调用已移除的 `Action.fcurves`。
   - 避免触发 Blender 6.0 弃用警告（例如仅在 `mat.node_tree is None` 时设置 `mat.use_nodes = True`）。
   - 任何新增的 `bpy.app.timers`、`bpy.app.handlers` 或 `SpaceView3D.draw_handler_add` 必须在 `ui.unregister()` 中完整注销，并妥善防护 `ReferenceError`（已移除的 `StructRNA` 对象）与受限上下文。
4. **运行自动化测试与打包校验**
   提交 PR 前请在本地执行并通过以下检查：
   ```bash
   # 1. 纯 Python 内核单元测试
   python -W default tests/run.py

   # 2. Blender 后台全量集成测试
   blender --background --factory-startup --python tests/run_blender.py

   # 3. 发行包构建与完整性校验
   python tools/build_addon.py
   ```
5. **贡献者许可约定**
   向本仓库提交 Pull Request 即表示您确认所提交的代码为您本人原创（或拥有合法兼容的开源授权），并同意按本仓库的 **`GPL-2.0-or-later`** 协议公开发布。
