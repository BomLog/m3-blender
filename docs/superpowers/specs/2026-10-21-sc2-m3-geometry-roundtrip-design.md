# SC2 M3 Blender 插件设计 —— v1 几何往返

日期：2026-10-21
目标环境：Blender 5.2.2 LTS / Python 3.13.13 / Windows x64
状态：已实现（M1–M5 + 材质导入导出），实现偏差见 §12、§13

## 1. 为什么做这件事

星际争霸 2 的官方美术工具只支持 3ds Max 2011（非官方版本最高到 Max 2016），因为 Max 每版都破坏插件 ABI，且没有源码。现在要在 Blender 5.2 上直接开工：

- 把游戏里的 `.m3` 模型打开成 Blender 骨架 + 网格，用 Blender 的建模、UV、权重工具改；
- 改完写回 `.m3`，游戏能正常加载。

之前的旧版实验插件虽做过一些探索，但在 Blender 5.2 上已经跑不起来（见 §2.2）。本次不是修补旧版，而是**基于已验证的 M3 二进制内核（派生自 m3addon / m3studio），在 Blender 5.2+ 侧重新设计**。

## 2. 现状与约束

### 2.1 本地环境事实（已实测）

| 项 | 事实 |
| --- | --- |
| Blender | 5.2+ LTS，Python 3.13+ |
| 插件目录 | `%APPDATA%\Blender Foundation\Blender\5.2\scripts\addons`，同时兼容 Extension 清单与 legacy 加载 |
| Action API | **已移除 `Action.fcurves`**，必须走 `action.layers` → `ActionKeyframeStrip.channelbag(slot).fcurves` |
| DDS 支持 | `bpy.data.images.load("*.dds")` 原生可读（已实测 64×48 DXT1） |
| 引擎 | `BLENDER_EEVEE`（5.x） |
| 游戏数据 | 本机 StarCraft II 安装目录（含 `.build.info`），可用 CASC 本地读取测试样本 |

### 2.2 旧插件在 5.2 的实测结论

- 能注册 193 个类，`bpy.ops.m3.import` 可调用；
- 导入在 `Importer.create_bones → adjust_pose_bones → set_default_value` 抛
  `AttributeError: 'Action' object has no attribute 'fcurves'`；
- 80 根骨骼建完即中断，网格未进入场景。

即：**解析器可用，Blender 动画层报废**。这与"移植内核 + 重写 Blender 层"的选择一致。

### 2.3 参考源分工

| 来源 | 用途 | 可信度 |
| --- | --- | --- |
| `m3studio/structures.xml`（135 KB） | M3 各 section 的字段与版本定义 | 唯一实用的写入基础，但**不含 VERT** |
| `m3studio/io_m3.py` | 结构描述、动态顶点布局、run/索引读写 | 已验证读写 |
| `m3studio/io_m3_import.py` / `io_m3_export.py` | 坐标/矩阵/UV/骨骼换算经验 | 逻辑可参考，Blender API 层需重写 |
| `dds_viewer/m3_model.py` | 独立的**只读**解析器，做交叉校验 | 高，纯标准库 |
| `dds_viewer/docs/*.md` | 材质、粒子语义考据 | 高，作语义校对 |
| `SC2ArtTools_中文文档.md`（54 章） | 功能清单与工作流规范 | 高，后续版本的功能来源 |
| `SC2ArtTools_Export.ms`（133 KB） | 导出行为的权威实现 | 高，遇歧义时对照 |

### 2.4 本轮已经实测通过的事实

设计不建立在假设上，以下都跑过：

| 验证项 | 结果 |
| --- | --- |
| 内核读写往返 | `arcadebattlecruiser.m3`（717 个索引项）load → save → 重载，section 数一致，文件 577024 → 576962 字节 |
| 独立解析器交叉校验 | 重写后的文件交给 `dds_viewer/m3_model.py` 解析，得到 10809 顶点 / 8738 三角形 / 80 骨骼 / 3 分区 / 3 批次 / 7 动画 / 8 贴图，与原始文件完全一致 |
| 顶点布局共识 | `io_m3.get_vertex_description` 与 `m3_model.py` 的顶点元素顺序、偏移、归一化方式完全一致（pos12 + weights4 + lookup4 + normal4 + [color4] + uv4×n + tangent4）。**不存在需要仲裁的冲突** |
| 原始字节归档 | 577 KB 的 M3 经 zlib+base64 变成 229524 字符存进自定义属性，`.blend` 保存重开后解压得到逐字节相同的原始数据（首 4 字节 `43DM`） |
| 真实资源可取 | 从 `D:\StarCraft II` 经 CASC 取出 `Marine.m3`（1678 顶点 / 1072 三角形 / 38 骨骼 / 24 动画）与 `Zealot.m3`（2647 / 2871 / 43 / 20） |

### 2.5 约束

- **只支持 Blender 5.2.2**。不为 4.2 写兼容分支。
- **许可证 GPL-2.0**。`structures.xml` 与派生代码来自 GPL-2.0 的 m3addon/m3studio，必须整体 GPL-2.0，并在文件头保留原作者致谢。
- **不重新实现 M3 写入器**。100+ section、多版本、引用系统，从零写不可控；必须建在 `structures.xml` 的反射式序列化上。
- **不破坏非几何数据**。首版不编辑材质/动画/特效，但导入导出一趟必须让它们原样存活。

## 3. 目标与非目标

### 3.1 v1 目标（本次交付）

1. 导入 `.m3`：骨架、骨骼层级、蒙皮网格、UV、法线、顶点色、材质（名称 + 贴图路径 + 视口颜色）、动画（作为 Blender Action 可播放、可查看）。
2. 用 Blender 原生工具编辑几何：移动顶点、增删面、改 UV、改权重、增删骨骼。
3. 导出 `.m3`：几何按 Blender 现状重建，其余 section 逐字节保留。
4. 往返可验证：导出文件能被 `dds_viewer` 的独立解析器解析，计数与预期一致。
5. 中文界面。

### 3.2 明确不做（v1）

- 材质编辑 UI（9 类材质、14 贴图层、混合模式）——**已提前实现常用部分，见 §13**。
- 动画编辑（动画组、事件轨、优先级、Token 校验）——导入可播放，导出保留原数据。
- 粒子 / 丝带 / 投影器 / 物理 / 布娃娃 / 力场 / 顶点扭曲 / 阴影盒的**编辑**。
- 游戏内预览、Commit 到 SC2Mod、DDS 转换、批量导出。
- 从零把普通 Blender 模型做成 M3（v1 只支持"导入过的模型"，见 §6.4）。

### 3.3 反目标

- 把整棵 M3 数据树映射成 Blender 自定义属性面板（旧插件的做法，193 个类、11 个子面板）。这让界面臃肿、导入变慢、且一旦某个 API 变更就全线崩溃。
- 为了"看起来成功"而静默降级：解析失败必须报错并指出 section，不允许产出半成品 `.m3`。

## 4. 架构

```
E:\Code\m3-blender\
├── addons\
│   └── sc2_m3\
│       ├── __init__.py            注册、菜单、偏好设置、GPL 头
│       ├── core\
│       │   ├── structures.xml     vendored（GPL-2.0，保留致谢）
│       │   ├── schema.py          XML → M3StructureDescription/History，实例读写
│       │   ├── vertexfmt.py       vertex_flags ↔ 顶点布局（动态生成）
│       │   ├── document.py        M3Document：load/save、run 分配、16 字节对齐
│       │   └── errors.py          M3Error 及定位信息
│       ├── blender\
│       │   ├── importer.py        M3Document → Armature/Mesh/Material/Action
│       │   ├── exporter.py        Blender 场景 → M3Document → bytes
│       │   ├── archive.py         原始 M3 字节的存取（压缩 + hash）
│       │   ├── geometry.py        顶点/索引/分区/批次的重建
│       │   └── materials.py       只读材质导入与回写占位
│       └── ui.py                  面板、操作符、导入导出选项
├── tests\
│   ├── run.py                     headless Blender 测试入口
│   ├── test_core_roundtrip.py     内核读写字节级往返
│   ├── test_crossvalidate.py      与 dds_viewer 解析器交叉校验
│   ├── test_import_geometry.py    导入计数与几何
│   └── test_export_roundtrip.py   导入→导出→再导入
├── tools\
│   ├── inspect_m3.py              查看 section 清单
│   └── install_addon.py           安装/重载到 5.2
└── docs\
```

### 4.1 内核层职责

- `schema.py`：解析 `structures.xml`，得到每个结构的版本、字段、大小；提供
  `instance(buffer)` 与 `instances_to_bytearray(list)`。
- `vertexfmt.py`：按 `MODL.vertex_flags` 动态合成顶点结构（旧内核的
  `get_vertex_description`）。flag 位定义从 `m3_model.py` 与旧内核对照确认。
- `document.py`：
  - `load(path)`：读 `MD34`/`MD33` 头、索引表，按引用解析出 run；
  - `save(path)`：重新分配 run 偏移、写索引表、按 16 字节对齐填充 `0xAA`；
  - `section(name)` / `sections()` 访问；
  - **不依赖 bpy**，可单独用系统 Python 跑测试。

### 4.2 Blender 层职责

- `importer.py`：只做"文档 → Blender 数据"。骨骼、网格、材质、Action。
- `exporter.py`：只做"Blender 数据 → 文档"。几何重建 + 原数据合并。
- `archive.py`：把原始 `.m3` 字节 `zlib` 压缩后写进骨架对象的自定义属性
  `sc2_m3_source`（含 `path`、`sha1`、`section_inventory`）。这样 `.blend`
  保存/重开后仍能完整回写。
- `geometry.py`：顶点分裂、索引重建、REG N/BAT_/IREF 生成。
- `ui.py`：一个面板 + 两个操作符，不做 11 个子面板。

## 5. 数据模型

### 5.1 Blender 侧

| M3 概念 | Blender 载体 |
| --- | --- |
| 模型根 | 一个 Armature 对象，名字取 `MODL.name` |
| 骨骼 | Armature.bones，父子关系按 `BONE.parent`，矩阵按 bind pose |
| 网格 | Mesh 对象，父级为 Armature，`Armature` 修改器 |
| 蒙皮 | 顶点组（组名 = 骨骼名），权重来自顶点 skin |
| UV | UV 层 `UVMap`、`UVMap.001`…（对应 uv0…uv4） |
| 法线 | 自定义拆分法线（custom split normals） |
| 顶点色 | Color Attribute（`BYTE_COLOR`） |
| 材质 | Blender Material，名字 = `MAT_.name`；`diffuse_color` 取漫反射图层；节点里放 Image Texture 指向 DDS |
| 动画 | Action，每个 M3 动画片段一个 Action，帧率固定 30 |
| 原始文件 | Armature 自定义属性 `sc2_m3_source`（压缩字节） |

### 5.2 为什么保留原始字节

首版不改材质/动画/特效，但导出必须让它们存活。若把 100+ section 全部解析成
Python 对象再反向写回，任何未覆盖的字段都会丢。保留原始字节后：

```
导出 = 原始字节 → 解析 → 替换几何相关 section → 写盘
```

这样未触碰的 section 语义 100% 保真，代价是 `.blend` 文件变大（Battlecruiser
577 KB → 压缩后约 200 KB，可接受）。

### 5.3 骨骼变更的边界

原始动画轨引用骨骼索引。如果用户在 Blender 里增删骨骼：

- 追加骨骼到末尾 → 安全，动画不受影响；
- 删除或重排骨骼 → 动画轨索引失效。v1 的策略是**导出时检测索引变化，
  丢弃失效轨道并在界面明确警告**，不静默产出错乱动画。

## 6. 关键流程

### 6.1 导入

1. `document.load(path)` 得到 `M3Document`。
2. 建骨架：`BONE` → EditBone，位置/旋转/缩放按 bind pose，父级按 `parent`。
3. 建网格：按 `BAT_` 分组，每个批次一个材质槽；顶点按 `VERT` 布局读取，
   索引按 `U16_`/`U32_` 读取，`REGN.vertex_start/vertex_count` 决定范围。
4. 顶点分裂：按 (位置, 法线, UV, 骨骼权重) 元组去重后建 Blender 顶点。
5. 法线：写入 custom split normals；切线若存在写进自定义属性。
6. 蒙皮：每根骨骼建顶点组，权重来自顶点 skin 字段。
7. 材质：建 Blender 材质 + Image Texture（DDS 由 Blender 原生解码）。
8. 动画：每个 `SEQS` 片段建 Action，关键帧来自骨骼的 SDxx 轨道。
9. 保存 `sc2_m3_source`。

### 6.2 导出

1. 从骨架读 `sc2_m3_source`，解压得到原始字节，`document.load` 重新解析。
2. 收集网格：三角化、按材质分批次、按 `BAT_` 顺序对齐。
3. 重建顶点缓冲：按 `MODL.vertex_flags` 的分量顺序打包，位置/法线/UV/骨骼索引/权重。
4. 重建 `REGN`（顶点范围、索引范围、骨骼查找范围、UV 范围）、
   `BAT_`（分区 + 材质引用）、`IREF`（每分区骨骼查找表）、`DIV_`、`MSEC`。
5. 更新 `BONE` 的 bind 矩阵与 `MODL` 的顶点数、索引数、包围盒。
6. 其余 section 原样保留；写盘。

### 6.3 几何映射细则

| 项 | 处理 |
| --- | --- |
| 坐标系 | M3 与 Blender 同为 Z-up。骨骼用行向量矩阵约定，转换沿用旧内核已验证的 `to_bl_matrix` / 反变换，并用坐标往返数值测试锁定 |
| 矩阵 | M3 平移在矩阵末行（行向量），Blender 列向量；转换时转置 |
| UV | 每分区有 `uv_range`（multiply/offset），导入时按 `REGN` 解码，导出时写回 multiply=1、offset=0 并预烘焙 |
| 绕序 | 以"导入后法线朝外"为准，导出时用三角形法线与顶点法线同向校验；失配则整体翻转索引 |
| 顶点分裂 | 导出按 (位置, 法线, uv0..n, 骨骼索引, 权重) 去重，允许顶点数与导入时不同 |
| 批次与分区 | v1 简化为"一个材质 = 一个批次 = 一个分区"，顶点范围连续 |
| 对象划分 | 一个 `DIV_` 对应一个 Mesh 对象，批次作为该对象的材质槽（不拆成多个对象，避免编辑时同步麻烦） |
| 单位与朝向 | M3 单位 1:1 映射到 Blender 单位（米），不做缩放；导入保持原始朝向，不额外旋转 |

### 6.4 无原始字节的情形

用户新建一个普通 Blender 模型并想导出成 M3：v1 不承诺可用。导出时若骨架没有
`sc2_m3_source`，走"从零构建"路径，只写几何 + 骨骼 + 材质占位，并在界面标明
**实验性**。真正的零起点导出（材质类型、动画、附着点）留到 v2。

## 7. 错误处理

- 解析失败：抛 `M3Error`，携带 section 名、偏移、期望长度/实际长度。
- 未知 section：记 warning 并在导出时原样保留其原始字节，不丢弃。
- 导出前校验：无网格、无骨架、三角形退化、权重和为零 → 明确报错。
- 所有操作符返回 `{'CANCELLED'}` 并 `report({'ERROR'}, ...)`，不吞异常。

## 8. 验证

### 8.1 交叉校验

用 `dds_viewer/m3_model.py`（独立实现）解析同一文件，比较：

- 顶点数、三角形数、骨骼数、分区数、批次数；
- 每个分区的顶点范围与索引范围；
- 每根骨骼的名字与父子关系。

两者一致才算"读对了"。

### 8.2 往返测试

1. 未修改往返：导入 → 立即导出 → 重新解析。要求几何逐项一致，
   非几何 section 名/count/version 完全一致。
2. 修改往返：移动若干顶点、删一个面、加一段权重 → 导出 → 重新解析，
   计数符合预期。
3. 真实模型：至少覆盖 `arcadebattlecruiser.m3`（10809 顶点 / 8738 三角形 /
   80 骨骼 / 3 分区 / 3 批次）与一个 Marine。

### 8.3 测试运行方式

`tests/run.py` 用 `blender --background --factory-startup --python` 跑，
每个用例在临时目录生成 `.m3`，不污染用户配置。

## 9. 里程碑

| 阶段 | 产出 | 验收 |
| --- | --- | --- |
| M1 | `core/` 只读 + `tools/inspect_m3.py` | 与 dds_viewer 交叉校验全部一致 |
| M2 | `core/` 写入 + 字节级往返 | 未修改往返通过 |
| M3 | `blender/importer.py` + `archive.py` | 真实模型进 Blender，计数正确 |
| M4 | `blender/exporter.py` + 几何重建 | 导入→导出→再导入 通过 |
| M5 | `ui.py` + 中文界面 + 安装脚本 | 图形界面里点得通 |
| M6 | 文档 + 测试收尾 | `tests/run.py` 全绿 |

## 10. 留给实现者的判断

- 顶点 flag 的位定义若 `structures.xml` 与 `m3_model.py` 冲突，以 `m3_model.py`
  为准（它有真实模型验证），但要在注释里记录冲突。
- `ARG`/`MSEC` 这类语义不明的小 section，能原样保留就原样保留，不强行解析。
- 索引表 run 的分配策略（每个引用一个 run 还是能合并就合并）不影响正确性，
  优先选"每个引用一个 run"的简单实现，文件稍大但不会错。
- 若发现某个真实模型往返后游戏内异常，优先怀疑：坐标系、绕序、UV 范围、
  骨骼索引这四项，而不是格式本身。

## 11. 我替你定的默认值（可推翻）

- 插件包名 `sc2_m3`，界面名「SC2 M3」，中文界面。
- 许可证 GPL-2.0（由 `structures.xml` 决定）。
- 仓库即本目录 `E:\Code\m3-blender`，初始化 git。
- 测试样本放在 `tests/data/`，不提交暴雪原始资源，运行时从 `D:\StarCraft II` 取。

## 12. 实现与设计的偏差（实现时发现的事实）

1. **不需要写 `matrix_basis`。** 设计 §6.1 说按 M3 默认姿态摆骨骼；实测发现只要静止姿态等于绑定姿态，
   网格就与原始顶点完全一致（差值 1.2e-07），而 M3 的 `BONE.location/rotation/scale` 默认值属于
   "默认姿态"，与绑定姿态并不相同。v1 因此不写姿态，留到导入动画时再处理。
2. **面索引是分区内局部的。** REGN v3+ 的索引相对分区起点，不是全局索引；写全局索引会让
   独立解析器把整块三角形丢掉（已由 1072 → 960 的回归发现）。
3. **引用计数必须重算。** 改了几何 section 长度后，`model.vertices` 等引用的 `entries` 仍是旧值，
   下次加载会把 section 截断。`to_bytes()` 现在统一按实际 section 长度同步所有引用。
4. **顶点数会略增。** 导出按 (位置, 法线, UV, 权重, 切线) 去重，比原件多几个顶点
   （Marine 1678 → 1686）；三角形数、位置集合与原件完全一致。


## 13. 材质（在 v1 之后追加）

### 13.1 读取

`core/materials.py` 不依赖 bpy：按 `MATM`（type + index）找到 `MAT_`，再按
`material_type_to_layers` 读出每个 `LAYR` 的贴图路径或常量色、翻转/叠加标志。
`MAT_` 的 `flags` 位给出 `two_sided`、`unshaded`、`vertex_color`。

### 13.2 映射到 Blender

| M3 | Blender |
| --- | --- |
| `diff` | Base Color（sRGB） |
| `norm` | Normal Map（Non-Color） |
| `emis1/2` | Emission Color + `hdr_emis` 强度 |
| `alpha1/2` | Alpha |
| `gloss` | 取反接 Roughness |
| `spec` | Specular IOR Level |
| `two_sided` | 反向设置背面剔除 |
| `blend_mode` / `alpha_test_threshold` | `surface_render_method` + `alpha_threshold` |

`diff` 的 alpha **不接** Blender Alpha：SC2 里它是队伍色遮罩，游戏会把该层 alpha 置 1
（见 `dds_viewer/docs/M3材质与渲染.md` §5.3）。

### 13.3 贴图查找

模型同目录同名文件 → 模型目录向上四级按 M3 相对路径 → 插件偏好设置的搜索目录。
`.dds` 由 Blender 原生解码，不需要外部转换工具。

### 13.4 写回

导出时只写差异：`Material.name` 变了更新 `MAT_.name`；贴图节点换成别的文件则把
`LAYR.color_bitmap` 改成 `Assets/Textures/<新文件名>`。字符串变长时
`M3Document.set_string` 会追加新的 CHAR section 并改引用，不需要重排既有 section。

### 13.5 踩过的坑

- **RNA 包装对象的身份比较会骗人。** `link.from_node is not bsdf` 在 Blender 里不可靠，
  我原本用它清理重复的 Surface 连接，结果把自己刚建的那条也删了，材质输出悬空，
  模型渲染成纯黑。改为只在 `output.inputs['Surface']` 未连接时才连接。
- **背景模式渲染要先强制解码贴图。** `image.has_data` 为假时直接渲染可能出黑图，
  预览脚本里先访问一次 `image.pixels[0]`。
- **Marine 的漫反射贴图本身很暗**（平均 RGB 0.12，是 blood 变体），渲染偏暗是贴图如此，
  不是映射错误；Zealot（平均 0.48/0.37/0.22）渲染出来是正常金色。

## 14. 动画（在材质之后追加）

### 14.1 数据结构

`SEQS`（一个动画片段）→ `STG_`（该片段的 STC 列表）→ `STC_`（一层动画）。
STC 用两个平行数组把轨道绑到属性：`anim_ids[i]` 是动画 ID，`anim_refs[i]` 是
`(轨道种类 << 16) | 该种类 section 里的下标`。轨道块本身是
`{frames: int32 ms, flags, fend, keys: 值数组}`。动画 ID 就是 `BONE.location/rotation/scale`
头里那个 id。

### 14.2 骨骼顺序

Blender 的 `armature.data.bones` 按层级重排，与 M3 骨骼下标不一致（Marine 38 根里 25 根不同）。
导入时把 M3 顺序写进骨架自定义属性 `sc2_m3_bone_order`，动画、权重、导出统一按它索引。
**这是本轮最严重的一个 bug 来源**：按 `data.bones` 下标映射会让蒙皮权重整片错位，
而只比较顶点位置的测试完全发现不了。

### 14.3 空间变换

M3 轨道值是相对绑定姿态的局部变换；Blender 的 rest 骨骼由
`R = B⁻¹IREF 反解后 @ rot_fix` 构造。要让变形满足
`P · R⁻¹ = W · IREF`，需 `P = W @ rot_fix`，于是

```
basis_root    = R⁻¹ · M · rot_fix
basis_child   = rel⁻¹ · rot_fix⁻¹ · M · rot_fix      rel = R_parent⁻¹ · R
```

`W = W_parent · M`，与 `dds_viewer` 的 `PoseEvaluator` 一致（行向量 `local · parent`）。
烘焙时逐骨骼取三通道的并集时间点，缺失通道用 M3 默认值补齐；没有轨道的骨骼也写一帧默认姿态。

### 14.4 验证方式

以 `dds_viewer/m3_render.py` 的 `PoseEvaluator` 为准绳（它是不依赖本项目的独立实现）：
Stand 首帧、Walk 的 0/200/400/600 ms，把它的骨骼世界矩阵与 Blender 的 `pose_bone.matrix`
逐个元素比对，**全部 0 误差**。这比"看起来对"强得多——它同时锁住了四元数约定、
父级链、rot_fix 位置和单位。

### 14.5 尚未做

Action 的编辑结果还不会写回 `.m3`；导出时动画 section 取自归档的原始字节。
要写回需要重建 SEQS/STC_ 的 `frames`/`keys` section 并重算引用，属于下一阶段。

## 15. 附加点与骨骼显示（在动画之后追加）

### 15.1 附加点没有自己的变换

`ATT_` v1 只有 `unknown(-1)`、`name`、`bone` 三个字段，共 20 字节。也就是说附加点
就是「绑在骨骼上的一个名字」，位置和朝向都由那根骨骼决定。导入时因此不需要任何坐标转换，
只需要把空物体挂到对应骨骼上。

### 15.2 挂点位置

Blender 的骨骼父子关系把子物体放在**骨骼末端（tail）**，而游戏用的是骨骼原点（head）。
所以空物体设 `location = (0, -bone.length, 0)` 把它挪回 head，测试里逐点校验
`empty.matrix_world.translation == pose_bone.head`（误差 < 1e-4，动画中同样成立）。

### 15.3 骨骼显示

- `armature.show_in_front = True`：被网格挡住也能看到骨架
- `display_type = 'OCTAHEDRAL'`
- 按角色着色：带附加点 `THEME03`、`real` 非蒙皮 `THEME04`、蒙皮 `THEME01`

### 15.4 已知限制

- 后台模式没有 OpenGL 上下文，`render.opengl` 无法截图，视口效果只能人工确认
- 附加体积（`ATVL`）尚未可视化，只导入了 `ATT_`

## 16. 场景对象（命中体积 / 附加体积 / 灯光 / 相机）

### 16.1 数据

- `hittest_tight`（MODL 内联 SSGS）+ `hittests`（SSGS 数组）：`shape`、`bone`、`matrix`、
  可选 `vertices`/`face_data`、`size0/1/2`
- `attachment_volumes`（ATVL）：多两个骨骼引用 `bone0/1/2`
- `lights`（LITE）：`shape` 0=平行 1=点 2=聚光，`color`、`intensity`、`attenuation_near/far`、
  `hotspot`/`falloff`
- `cameras`（CAM_）：`bone`、`name`、`field_of_view`、`near_clip`、`far_clip`

### 16.2 体积形状约定

文件里多数体积没有显式网格，只有 `shape` + 三个尺寸。约定：

| shape | 含义 |
| --- | --- |
| 0 CUBE | size0/1/2 为半长 |
| 1 SPHERE | size0 为半径 |
| 2 CAPSULE | size0 半径、size1 圆柱段高度 |
| 3 CYLINDER | size0 半径、size1 高度 |
| 4 MESH | 用 `vertices` + `face_data` |

### 16.3 放置

体积矩阵在骨骼局部空间，Blender 中落点是 `pose_bone.matrix @ rot_fix⁻¹ @ M`
（推导见 §14.3；骨骼父子额外带 `-length` 偏移回到骨骼原点）。实测与文件计算误差 0.0，
并且跟随动画。

### 16.4 注意

- 体积网格也是 MESH，统计"模型网格"时必须按 `sc2_m3_region` 过滤，否则会多数
- M3 灯光的 `intensity.default` 常见为 0（强度走动画），调试灯光要兜底成可见亮度

## 17. 粒子实时预览

### 17.1 分层

- `core/particle_sim.py`：纯 Python（无 bpy/mathutils），矩阵用嵌套 tuple，
  可在普通解释器里跑单测
- `blender/particle_preview.py`：取当前姿态骨骼矩阵 → 推进模拟 → GPU 绘制

### 17.2 模拟规则

| 参数 | 作用 |
| --- | --- |
| `emit_rate` | 每秒出生数（字段缺失才用 8/s 兜底；0 表示不发射） |
| `emit_speed` ± `emit_speed_random` | 初速度 |
| `emit_angle_x/y` | 骨空间发射方向（默认 +Y，即骨骼方向） |
| `gravity` / `drag` | 每步速度增量与阻尼 |
| `lifespan` ± `lifespan_random` | 寿命，到期销毁 |
| `size` / `color_init` → `color_end` | 随寿命插值 |
| `world_space` | 世界空间发射（不跟骨骼） |

单步 dt 上限 0.1 s（切场景回来不会炸），粒子预算 2000。

### 17.3 绘制

用自定义 GLSL + 每帧 CPU 生成的相机朝向四边形（**不用 `gl_PointSize`**，
避免依赖 `GL_PROGRAM_POINT_SIZE`），MVP 矩阵显式作为 uniform 传入：

    shader.uniform_float('mvp', projection @ modelview)

绘制回调里任何异常都写进 `STATE['error']` 并显示在面板上，绝不抛给 Blender。

### 17.4 尺寸

M3 的 `size` 是世界空间的 quad 边长（PsiStorm 有 4–8 米的），原样画会糊满屏幕，
预览按 30% 缩放并封顶 0.6 m。

## 18. 特效材质

### 18.1 数据来源

`MAT_.blend_mode` 的取值顺序取自 Art Tools 的枚举：
`OPAQUE, ALPHAB, ADD, ALPHAA, MOD, MOD2, UNK6, UNK7`。

贴图取 `layer_diff`，没有则依次 `emis1, emis2, decal, color, terrain, creep`。

### 18.2 映射到 GPU

| M3 | `gpu.state.blend_set` |
| --- | --- |
| OPAQUE | `NONE` |
| ALPHAB | `ALPHA` |
| ADD / ALPHAA | `ADDITIVE` |
| MOD / MOD2 | `MULTIPLY` |

注意 Blender 的枚举值是 `ADDITIVE` 而不是 `ADD`——写错会在绘制回调里抛
`ValueError`，被面板捕获显示（这个坑已经踩过并修掉）。

### 18.3 绘制

着色器多了 `uv` 属性和 `sampler(0, 'FLOAT_2D', 'image')`；粒子按
`(贴图路径, 混合模式)` 分组，每组一次 draw call，绑定各自的 `GPUTexture`。
没有贴图的发射器绑定一张 1×1 白图，保证着色器只有一条代码路径。


## 20. 烘焙为可渲染网格

### 20.1 为什么

视口预览走 `SpaceView3D.draw_handler` + GPU 着色器，只在屏幕上叠加，**渲染器看不到**。
要让效果出现在 EEVEE/Cycles 和渲染队列里，必须变成真实几何体。

### 20.2 做法

1. 用与预览同一个 `Simulator`，按帧推进（`scene.frame_set` → 取骨骼矩阵 → `advance`）
2. 每个特效材质一组，组内给每个粒子分配**稳定槽位**（活着期间不变，死后回收）
3. 建网格：`槽位数 × 2` 个三角形；UV 取该材质层的 `_layer_uvs`
4. 每帧建一个形态键写入顶点位置；形态键的 `value` 用**常量插值**的关键帧驱动，
   在第 n 帧为 1、n+1 帧为 0，于是每帧只显示一个姿态
5. 颜色写进静态顶点色（取出生颜色），淡出用卡片缩小表达

### 20.3 与导出/统计的隔离

烘焙对象挂 `sc2_m3_baked_particles`，**不带** `sc2_m3_region`：

- `model_meshes` / 面板网格数 / 导出器都按 `sc2_m3_region` 过滤，看不到它们
- 实测「烘焙 4 个网格后导出 M3」：导出成功，几何/骨骼/分区/动画数量不变

### 20.4 限制

- 卡片朝向取**烘焙时**场景相机；换机位会看到卡片侧面
- 形态键不能动画顶点色，颜色固定为出生色
- 帧间隔可调（默认 2 帧一个姿态），越大文件越小、动作越跳


## 21. 烘焙材质的两个坑

### 21.1 贴图没有 alpha

实测 SC2 特效贴图（`LightningBlue4x2.dds`、`TendrilStreak5C.dds`、`LightningZap4_R1.dds`）
**alpha 全是 1.0**，游戏用加法混合让黑色消失。烘焙材质必须用
`MAX(亮度, alpha)` 当透明度去混合 `透明` 与 `发光`，否则每张卡片都是一块黑底方块。

### 21.2 共面与重复

- 所有卡片朝向同一点 → 从别的角度看是一堵墙：给每张卡片加确定性扰动（`CARD_JITTER`）
- 所有卡片用同一 UV → 图案复用明显：按槽位随机镜像 UV

（曾尝试用 UV 做边缘淡出，节点链在 EEVEE Next 里始终算出 0，会让材质完全消失，
已移除；需要的话应该用贴图本身留黑边。）


## 22. 与参考预览器对齐

### 22.1 参考的求值方式

`dds_viewer/m3_particles.py` + `m3_shaders.PARTICLE_VERTEX_SHADER`：粒子只存生成记录，
状态在着色器里**解析求值**：

```glsl
float k = max(u_drag, 0.01) * i_right.w;     // i_right.w 是 1/mass
vec3 terminal = u_accel / k;
vec3 offset = (v0 - terminal) * (1 - exp(-k*t)) / k + terminal * t;
```

尺寸与颜色都是**三点插值**（`size` 是 VEC3 的 start/mid/end，颜色是 init/mid/end），
`interp()` 支持线性/平滑/贝塞尔/保持等模式。

### 22.2 本插件的对齐结果

- `core/particle_sim.py` 改成同样的解析式，`Particle` 的状态全部是 `time` 的函数
- `interp3()` 复刻 `interp()` 的线性分支（mode 0）
- 尺寸取 `interp(...) * 0.5`（半边长），颜色逐通道插值，alpha 用 `alpha_anim_mid`
- 拖尾类型（1/10）在烘焙时沿速度拉长，长度 = `|v| * instance_tail`
- `read_particles` 补齐 `particle_type`、`instance_tail`、`color_mid`、`mass`、
  `*_anim_mid`、`*_hold`

实测 PsiStorm（稳定 2 秒后）：总粒子 119，逐发射器存活数与 `emit_rate × lifespan`
相符；Particle00 半边长 0.75（M3 `size` 1.5 的一半），Particle04 为 2.0（4.0 的一半）。


## 23. 粒子跟随动画、朝向与 UV

### 23.1 引用求值

`core/anim_sampling.py`：动画引用结构带 `header.id`（动画 id）和 `default`。
用 `clip.tracks[id].sample(ms)` 取值，缺失时退回 `default`——与参考实现
`anim_value(ref, clip, frame)` 的语义相同。

`Emitter` 保存 `refs`（原始引用），在**出生时**采样 lifespan/size/color/speed，
`emit_rate` 每步采样。clip 时间用 `start_ms + (t*1000) % duration` 循环映射。

### 23.2 朝向

`particle_bake._card_basis` 按 `particle_type` 分支：1/10 拖尾沿速度、
2/8 面向速度、3 面向发射器 X 轴、7 用发射器 X/Y 基，其余面向视点。
用例覆盖了 2/3/7 与拖尾长度。

### 23.3 UV

`animated_layer_values()` 采样 `uv_offset_ref` / `uv_flipbook_ref`：

- 预览：每帧调用，真动画
- 烘焙：按卡片出生时刻取样（静态 UV 无法逐帧变），因此同组卡片会分布在不同格子上

要有逐帧 UV 动画的烘焙结果，需要 Geometry Nodes 在运行时改写 UV 属性——尚未做。


## 24. 丝带烘焙与逐帧 UV

### 24.1 丝带（RIB_）

每个丝带一个网格：以骨骼头部为起点，沿骨骼 Y 轴（前进方向）按
`speed / 30` 每段向后铺 `divisions` 段（上限 24），每段一个四边形，
颜色沿尾巴从 `color_base` 渐变到 `color_end`。逐帧写入形态键。

注意：只用「头部历史」在骨骼静止时不会产生长度，所以用前进方向程序化铺开，
骨骼运动时整条丝带跟着移动/转向。

### 24.2 逐帧 UV

Geometry Nodes 的 `Store Named Attribute` 在 5.2 里**没有 FLOAT2** 选项
（枚举只有 FLOAT/INT/BOOLEAN/FLOAT_VECTOR/FLOAT_COLOR/QUATERNION/FLOAT4X4），
写不了 UV 属性。改用材质方案：

- 材质里插入 `纹理坐标 → 映射 → 图像纹理`
- 逐帧给 `Mapping.location` 打关键帧；翻页用 `CONSTANT` 插值，滚动用 `LINEAR`
- 翻页时 `Mapping.scale = (1/cols, 1/rows)`

局限：材质是按组共享的，所以同组卡片 UV 同步变化（没有逐颗粒相位）。


## 25. 与参考预览器对齐（第二轮）

### 25.1 出生区域

`PAR_.emit_shape` + `emit_shape_size` / `emit_shape_radius`（含 cutout）决定出生点：
参考实现的 `_area_position` 实现了 1..5 五种形状。本插件按同样公式移植，
所以粒子从一个面/体里出生而不是骨骼原点。PsiStorm 首粒子是半径 5.5 m 的圆盘。

### 25.2 发射方向

参考的 `_emission_direction`：角度用**度**、spread 用弧度，`p` 在 π 附近采样：

```python
p = uniform(pi - spread_x, pi + spread_x)
q = uniform(-spread_y, spread_y)
d = p - angle_y
return (cos(q) * sin(d), cos(q) * sin(ax) * cos(d) + sin(q) * cos(ax),
        sin(q) * sin(ax) - cos(q) * cos(ax) * cos(d))
```

### 25.3 淡入淡出

alpha 斜坡无法写进静态顶点色，烘焙时用 **alpha × 尺寸** 表达：

```python
size = max(particle.size_raw(now) * alpha, MIN_SIZE)
if alpha < 0.01: 跳过该帧的这张卡片
```

### 25.4 帧率

形态键与关键帧按场景帧率排布（`scene.render.fps / fps_base`），
模拟步长同步改成 `1 / fps`，24 fps 场景不再被 30 fps 关键帧挤压。


## 26. 第三轮对齐：形态键外推与图集

### 26.1 形态键左侧外推（关键 bug）

`keyframe_insert` 只在 f 打 1、f+1 打 0 时，Blender 会把第一个关键帧之前的区间
常量外推为 1。于是第 0 帧所有姿态都为 1，网格是所有帧顶点的**平均**，
表现为"卡片从远处飞进来、糊成一团"。修法：每个 block 在第一帧补一个 0 关键帧。
回归测试 `test_only_one_pose_is_active_per_frame`。

### 26.2 图集贴图

`LightningBlue4x2.dds` 实测是 512×256 的 4×2 闪电图集。LAYR 的
`uv_flipbook_rows/cols` 为 0，游戏靠 UV 动画切格。插件按文件名 `RxC` 识别
（`atlas_grid`），每张卡片采样一格：预览随时间推进，烘焙按槽位固定。


## 27. 与预览器的最终对齐

### 27.1 材质语义（关键）

| 规则 | 依据 |
| --- | --- |
| `blend_mode` 2/3 → `Add Shader(Emissive, Transparent)` | 游戏是加法累积 |
| `color_channels` 0..3 → R/G/B/A 作为 alpha | `Material #1222` 是 B 通道 |
| `unshaded` → 发光贴图 × `hdr_emis`，alpha 遮罩 | 无光照材质不接受光照 |
| 无颜色层（只有 norm/strength）→ 全透明 | 屏幕空间扭曲，不绘制表面 |
| `hdr_emis` 3..7 | 艺术家的亮度倍率 |

### 27.2 参数与量化

扫描密度/尺寸/亮度，用白热像素占比对齐参考截图：

```
(2.5,1.2,6) 2.5%   (4,1.5,10) 3.2%   (6,2,14) 4.7%
(9,2.5,20)  7.8%   (10.5,2.65,23) 9.3% → 薄片压到 0.18 后 9.7%
```

最终默认：密度 10.5 / 卡片 2.65 / 亮度 23 / 压扁 0.6，
白热 9.7%（参考 9.7%），平均亮度 0.628（参考 0.598）。

### 27.3 仍存在的差异

- 参考是贴地扁平盘，本插件保留了一定垂直结构（压扁 0.6 已收敛一部分）
- 参考的薄片（冲击波/光子漩涡）不可见，本插件保留 18% 覆盖度的淡影


## 28. 卡片边缘柔化（最终）

### 28.1 问题

加法材质（`Add Shader`）在 EEVEE Next 里没有混合模式，视口里每个精灵都是**硬边灰片**，
看起来"贴图很突兀"。

### 28.2 方案对比

| 方案 | 结果 |
| --- | --- |
| `Add Shader` | Cycles 正确累积，EEVEE 硬边灰片 |
| 4×4 网格 + 顶点 alpha 渐隐 | 顶点数×2.7，闪电细节被抹平成光斑 |
| **亮度驱动透明度**（采用） | 两个引擎边缘都软；Cycles 不再严格累加，用更高发光强度补偿 |

最终：`Mix(Transparent, Emission, fac = luminance × 0.9)`，发光强度默认 65。
Cycles 实测白热 9.3%（参考 9.7%），平均亮度 0.607（参考 0.598）。


## 29. 密度参数失效（关键 bug）

`density` 原本通过修改 `record['emit_rate']` 生效，但 `Emitter.step` 里只要存在
`emit_rate` 动画引用就会用 `_sample()` 取值，而采样结果是**引用里的默认值**，
于是密度被静默覆盖：实测只绘出 65 张卡片（22/20/11/12），画面自然是一张张贴纸。

修法：给 `Emitter` 加 `rate_scale`，`step` 里 `rate * self.rate_scale`，
烘焙时 `emitter.rate_scale = density`。同样的参数现在绘出 **704 张卡片**（240/246/107/111）。

另外修掉材质按名字缓存导致的亮度失效：材质名带上亮度值。

最终：白热 9.6%（参考 9.7%），平均亮度 0.549（参考 0.598）。


## 30. 贴图 UV 动画（补齐）

### 30.1 缺失原因

1. `_animate_material_uv` 写了但**从未被调用**（死代码）
2. 模型材质没有 `Mapping` 节点，UV 无处可动
3. `TrackKeys.sample` 把 `interpolation == 0` 当作阶梯插值，而 UV 滚动轨正是 0
   （两帧 `0 → -1`），于是采样恒为 0
4. 滚动轨道不在被播放的片段里（`Stand` 没有，`Stand 01` 才有）

### 30.2 修法

| 问题 | 修法 |
| --- | --- |
| 死代码 | `_build_mesh` 里对非图集图层调用 `_animate_material_uv` |
| 模型材质无 Mapping | `ensure_uv_chain()` 统一 `TexCoord → Mapping`，存 `sc2_m3_mapping` |
| 轨道回退 | `_uv_source_clip()` / `animate_material_uv()` 找第一个含轨道的片段 |
| 插值语义 | `sample(..., force_linear=True)` 只对 UV 动画生效，不影响骨骼/粒子 |

### 30.3 验证

```
Material #1222 的 Mapping.Location
frame  0: (0.0, 0.0)
frame 30: (-0.615, 0.0)
frame 60: (-1.0, 0.0)
```

烘焙卡片的 `FX_Standard_142222` / `FX_trail ringsMod2x222` 各有 102 个 UV 关键帧。


## 31. 图集翻转动画（flipbook）

原来的做法是每张卡片静态占一个格子（`cell_offset=slot`），画面看似"有变化"其实一动不动。
预览器里闪电形状会变，靠的是图集逐格切换。

| 项 | 改前 | 改后 |
| --- | --- | --- |
| 卡片 UV | 每槽一个格子 | 统一 0..1，格子交给 Mapping |
| Mapping Scale | 1 | `(1/列, 1/行)` |
| Mapping Location | 无动画 | 每帧推进，`CONSTANT` 插值 |
| 推进速率 | — | 12 格/秒（无轨道时的兜底） |

验证：`FX_trail rings`（LightningBlue4x2，4×2）

```
frame 0  : (0.00, 0.00)
frame 4  : (0.25, 0.00)
frame 6  : (0.50, 0.00)
frame 8  : (0.75, 0.00)
frame 10 : (0.00, 0.50)
```

注意：`uv_flipbook_frame` 没有轨道时也要推进，否则永远停在第 0 格
（这正是一开始 "贴图没有动画" 的直接原因之一）。
