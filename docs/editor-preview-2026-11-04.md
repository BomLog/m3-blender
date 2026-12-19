# SC2 引擎预览 · 0.4.0

## 原版如何工作

本轮对照原版 SC2 Art Tools 的 Cutscene 预览导出行为与 XML 结构规范：

- `GetBestPreviewAnim`：优先选 Stand，否则第一个动画；时长按毫秒计算。
- `GenCutSceneGuid`：节点和元素使用不同的 64 位 GUID 类型位。
- `AppendToCutsceneTemplate`：沿用已有 Cutscene 环境并替换模型引用。
- `SavePreviewCutscene`：`CutsceneState` → `CCutsceneNodeActor`，Actor 下包含生命周期和动画层；路径为本地文件时 `fromArchive=0`。
- `_PreviewModel`：导出临时 M3、写 Cutscene，然后启动编辑器或调用 `SetCutsceneData`。
- `SetCutsceneData`：转交 `Star2ExporterLib.SetDataForPreviewer`；追加模式、纹理重载和已运行实例刷新依赖此原生接口。

这解释了原版为何能显示 SC2 的真实材质、粒子和物理：它调用游戏编辑器的渲染器。Blender 内部的材质/特效模拟仍是另一条预览流程，不会因本轮增加外部入口就变成 SC2 渲染器。

废弃项目 `m3_preview_ipc.py` 的共享内存名、魔数和消息编号明确标注为推测，并有强制结束全部同名编辑器进程的逻辑；本轮没有移植。其旧报告“Python 无法调用 Windows API”的结论也不准确：实际缺口是尚未验证的协议，而非 Python 本身不支持。

## 已补齐

入口：**N 侧栏 → SC2 M3 → SC2 引擎预览**，或顶部 **SC2 M3 → 导入 / 转换 / 导出**。

| 功能 | 本轮行为 |
|---|---|
| 当前 / 选中 / 全场景 | 导出已导入或转换的完整 M3 模型。选中网格、间接子对象、绑定网格会识别所属模型并去重；不是原版任意子网格 Export Selected 语义 |
| 动画 | 可使用当前片段，关闭后优先 Stand；无动画时生成 5000 ms 生命周期。动画集合过滤后再选择实际导出的片段 |
| 模板 | 保留相机、灯光、位置和动画；按 Actor 名与 Blender 骨架对象名匹配并替换模型路径。未匹配模型追加；不修改源模板 |
| 默认场景 | 新建角色启用 SC2 的“跟随地形”。“预览离地高度”以导出网格底部为基准，默认 `0` 贴地，正值悬空。该设置随 `.blend` 保存。模板中的同名角色沿用模板摆位。 |
| 本地贴图 | 自定义 DDS 和由 PNG 等图像编码的 DDS 放在预览目录的 `Base.SC2Assets/Assets/Textures/`。按 `preview.json` 的 `texture_imports` 将文件以 `Assets/Textures/...` 路径导入当前地图或模组，再重载预览。缺失本地贴图会报错。 |
| 游戏贴图 | 导入模型原有的游戏贴图保留存档相对路径，即使 Blender 已找到了对应的本地副本。`preview.json` 的 `game_texture_paths` 列出需要由当前地图依赖提供的资源。 |
| 编辑器 | Windows 上已有编辑器时，预览按钮生成文件并显示供当前窗口打开的路径。首次启动使用 `-cutscene <file>`，支持配置 32 位或 64 位程序路径。 |
| 离线 | 关闭“打开 SC2 编辑器”后只生成文件；“打开上次预览目录”可取到 Cutscene、模型、贴图和清单 |
| 追加到当前预览 | 追加更新同一份 `Preview.SC2Cutscene`，上一版保存在同目录的 `Previous.SC2Cutscene`。在已打开的编辑器执行“从磁盘重新读取场景”（菜单中也称“重设过场动画”）即可看到新增角色。重读前请另存编辑器里的手工修改。 |
| 隔离与失败恢复 | 每次预览独立缓存；不调用导出提交，不在源图片旁创建 DDS，不改变材质路径；任意模型失败时回滚整个预览包 |

默认缓存为系统临时目录下 `SC2M3Preview/<唯一编号>/`。Cutscene 通过本机绝对路径打开 M3，M3 通过存档路径引用贴图。已有预览包保留生成时的路径，更新插件后需重新生成预览。

预览按钮报告“已请求编辑器打开”，不把进程创建当成加载完成确认。

## 验证与边界

新增测试覆盖 XML、GUID、模板保留、默认动画、程序路径、多个模型、PNG/DDS、上下文、材质和归档保持、整包失败恢复及不执行提交。对当前动画选择做内存变异后，测试成功捕获 Stand 错代 Walk 的问题。

测试与示例：`tests/output/preview-2026-11-04/`。Marine 及由普通立方体转换的模型都已生成预览包并回读；前者带 Stand 动画，后者验证本地 PNG 转 DDS。

最终验证：源码 **524 项 Blender 测试、100 项核心测试通过**；实际安装目录的 **20 项预览/菜单专项测试通过**。110 个插件文件的源码、ZIP 和安装内容 SHA256 一致。`preview-dialog.png` 是从实际安装 0.4.0 的独立 Blender 窗口获取并检查的界面截图。安装包为 `dist/sc2_m3-0.4.0.zip`，完整交付记录包为 `dist/sc2_m3-0.4.0-delivery.zip`。

本次 SC2 实机尝试未完成画面验收：独立测试进程在 DirectX 创建设备时失败，日志为 `CreateDevice failed / 88760868`，证据保存在 `editor-graphics.txt`。Windows Computer Use 同时返回 `native pipe is unavailable / os error 2`，无法进一步通过窗口检查。测试进程仅按本轮记录的 PID 关闭，没有结束用户已有游戏或编辑器。此结果不能证明模型、特效已经在 SC2 中正确显示。

尚未补齐的原版部分：`SetDataForPreviewer` IPC、Preview Add/Update、纹理重载通知、自动刷新运行中 Cutscene、灯光/粒子增量刷新、附着模型/M3A 预览代理及完整选择子网格语义。需要继续核实原生接口并进行真实编辑器验收，不能用猜测消息号或共享内存布局冒充完成。Hyperion 与 DDS 查看器的同帧灯光/特效外观也尚未完成一致性验收。
