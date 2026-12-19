# SC2 M3 for Blender 开发文档

> 适用版本：**0.5.0**　目标运行环境：**Blender 5.2+**（实测 5.2.3 LTS / 5.3.0 / 5.3.1）　协议：**GPL-2.0-or-later**

本文面向 `m3-blender` 的维护者与贡献者，说明仓库的分层架构、M3 二进制内核、导入/导出流水线、Blender 5.2+ 兼容约定、扩展开发指南以及测试与发行流程。用户侧工作流与 Art Tools 功能对照见 [`workflow.md`](workflow.md)、[`conversion.md`](conversion.md) 与 [`tools_comparison.md`](tools_comparison.md)。

---

## 1. 开发环境与日常工具

### 1.1 运行环境

- **Blender**：5.2.0 及以上（使用 Blender 4.4+/5.x 的 slotted actions API，不再兼容已移除的 `Action.fcurves`）。
- **Python**：核心层（`addons/sc2_m3/core/`）仅依赖 Python 标准库（`struct`、`xml.etree.ElementTree`、`zlib` 等），无需安装第三方包；Blender 层可使用 Blender 内置的 `bpy`、`bmesh`、`mathutils`、`gpu`、`numpy`。
- **可选外部依赖**：
  - **CASC 贴图提取**：本机 StarCraft II 安装目录 + `CascLib` DLL（开发/测试可通过环境变量 `SC2M3_CASCLIB` 或插件偏好设置指定）。
  - **本地 `.m3` 样本**：放于 `tests/data/`（已列入 `.gitignore`，不入库）。

### 1.2 本地热开发安装

使用目录联接（Windows Junction）将源码直接映射到 Blender 插件目录，修改源码后重载插件或重启 Blender 即生效：

```bat
python tools\install_addon.py --list      :: 查看本机检测到的 Blender 版本与安装状态
python tools\install_addon.py --link      :: 以目录联接方式安装到最新检测到的 Blender 版本
python tools\install_addon.py --version 5.3 --link
python tools\install_addon.py             :: 普通复制安装（模拟正式安装，自动忽略 __pycache__）
```

### 1.3 常用开发辅助脚本（`tools/`）

| 脚本 | 用途 |
|---|---|
| `tools/_bootstrap.py` | 不依赖 Blender 将 `addons/sc2_m3/core` 加载为独立模块 `m3core`，供 CLI 工具与纯 Python 单测使用 |
| `tools/inspect_m3.py` | 命令行查看 `.m3` / `.m3a` 的 section 表、版本、骨骼/材质/动画摘要（无需启动 Blender） |
| `tools/extract_sample.py` | 使用内置 `core/casc.py` 从本机 StarCraft II CASC 提取测试样本到 `tests/data/`（支持 `--textures`） |
| `tools/install_addon.py` | 跨平台（Windows / macOS / Linux）复制或软链接安装插件到本地 Blender 用户目录 |
| `tools/build_addon.py` | 一键构建并校验标准发行包 `dist/sc2_m3-<version>.zip`（含 AST、清单版本一致性与哈希校验） |

---

## 2. 架构总览与目录布局

### 2.1 三层分层架构

插件源码位于 `addons/sc2_m3/`（共 112 个文件），严格划分为三层：

```mermaid
flowchart TD
    UI["顶层 UI 与交互层 (8 个文件) — __init__.py / ui.py / *_ui.py / menus.py"]
    BL["Blender 数据桥接与业务层 (76 个文件) — addons/sc2_m3/blender/"]
    CORE["M3 二进制与纯 Python 内核层 (28 个文件) — addons/sc2_m3/core/ (零 bpy 依赖)"]

    UI --> BL
    BL --> CORE
```

**强制依赖边界**：
1. **`core/` 禁止导入任何 Blender 模块**（`bpy`、`bmesh`、`mathutils`、`gpu`、`bpy_extras`）。任何纯算法、二进制结构读写、DDS 编码、粒子/丝带模拟、命名/模糊匹配规则都应放在 `core/`，以便用普通 Python 秒级单测。
2. **`blender/` 负责所有 Blender 场景状态读写、坐标换算、写回补丁和可逆预览**，不直接定义 UI 面板布局（除非提供数据枚举或预览回调）。
3. **顶层 UI 模块（`ui.py`、`*_ui.py`、`menus.py`）仅做算子封装、上下文校验（`poll`）、参数对话框与面板渲染**，业务逻辑尽量下沉到 `blender/`。

### 2.2 模块领域索引

#### 1) 内核层：`addons/sc2_m3/core/`（28 文件）

| 子领域 | 模块 | 职责 |
|---|---|---|
| **二进制与 Schema** | `structures.xml`, `schema.py`, `document.py`, `errors.py`, `vertexfmt.py`, `model_builder.py` | M3/MD33/MD34 结构定义、动态字段读写、文档索引/引用表、`vertex_flags` 顶点布局合成、从零构建空白 M3 文档 |
| **模型数据读取** | `materials.py`, `attachments.py`, `references.py`, `effects.py`, `behaviors.py` | 解析材质图与 7 种特殊材质、附加点、灯光/相机/命中与附着体积、粒子/丝带/投影/力场、炮塔/物理/IK/事件/Billboard |
| **动画与命名** | `animations.py`, `anim_compat.py`, `anim_sampling.py`, `animation_edit.py`, `animation_names.py`, `priority.py`, `fuzzy_match.py`, `object_naming.py` | `SEQS`/`STG_`/`STC_`/`STS_` 读取与采样、兼容回退规则、引用安全的动画集合编辑、Art Tools §47–§50 命名与优先级/模糊匹配、§16.5/§53 悬崖与变体命名校验 |
| **骨架拓扑** | `bone_structure.py` | 保守的未使用骨骼删除及 M3 全局骨骼索引重映射 |
| **特效模拟** | `particle_sim.py`, `ribbon_sim.py`, `particle_curves.py`, `effect_noise.py` | 解析式 CPU 粒子模拟器、丝带出生历史模拟、§51/§52 生命周期插值与确定性噪波 |
| **贴图与外部集成** | `dds.py`, `casc.py`, `cutscene.py` | 确定性 BC1/BC3/BC3N DDS 编码与线性/法线感知 mip 滤波、StarCraft II CASC 读取、Cutscene XML 生成 |

#### 2) Blender 桥接层：`addons/sc2_m3/blender/`（76 文件）

| 子领域 | 关键模块 |
|---|---|
| **基础与归档** | `archive.py`, `convert.py`, `progress.py`, `import_log.py`, `export_transaction.py`, `preview_inputs.py` |
| **导入导出主干** | `importer.py`, `exporter.py`, `export_settings.py`, `m3a_export.py`, `split_export.py`, `variants.py`, `live_update.py` |
| **普通模型转换** | `conversion.py`, `scene_model.py`, `batch_conversion.py` |
| **骨架与附加点** | `attachments.py`, `attachment_edit.py`, `authoring.py`, `bone_edit.py`, `bone_structure.py`, `bone_remove.py`, `volume_authoring.py` |
| **动画与轨道集** | `animations.py`, `anim_export.py`, `anim_props.py`, `animation_sets.py`, `clip_edit.py`, `clip_lifecycle.py`, `track_sets.py`, `parameter_animation.py`, `camera_cut.py`, `camera_target.py` |
| **材质与贴图/DDS** | `materials.py`, `material_authoring.py`, `material_bake.py`, `material_mapping.py`, `material_preview.py`, `special_materials.py`, `viewer_materials.py`, `osl_material.py`, `dds_write.py`, `texture_fix.py`, `texture_paths.py` |
| **节点、特效、物理与行为** | `references.py`, `effects.py`, `nodes.py`, `native_nodes.py`, `node_parameters.py`, `effect_transforms.py`, `event_edit.py`, `particle_authoring.py`, `particle_collisions.py`, `particle_forces.py`, `spline_authoring.py`, `spline_dynamics.py`, `physics_authoring.py`, `physics_shapes.py`, `behaviors.py`, `behavior_authoring.py`, `behaviour_rig.py`, `collision_motion.py` |
| **视口预览、烘焙与引擎预览** | `particle_preview.py`, `particle_bake.py`, `reference_sim.py`, `reference_shader.py`, `reference_bake.py`, `ribbon_geometry.py`, `spline_geometry.py`, `node_preview.py`, `physics_preview.py`, `behavior_preview.py`, `turret_preview.py`, `editable.py`, `editor_preview.py` |

#### 3) 顶层入口与 UI 层：`addons/sc2_m3/`（8 文件）

| 模块 | 内容规模与职责 |
|---|---|
| `__init__.py` | `bl_info` 元数据（当前版本 `(0, 5, 0)`，目标 Blender `(5, 2, 0)`），委托 `ui.register()` / `ui.unregister()` |
| `ui.py` | 主入口模块：核心导入/导出/材质/贴图/动画/骨骼/特效算子（53 个 Operator）、N 侧栏与对象属性面板（10 个 Panel）、`SC2M3Preferences` 偏好设置，以及全插件统一注册编排 |
| `authoring_ui.py` | 特殊材质、标准材质属性、节点/体积/物理/行为编辑算子（33 个 Operator） |
| `animation_authoring_ui.py` | 轨道集骨骼通道勾选、参数关键帧与动画集合编辑（11 个 Operator、1 个 UIList、3 个 PropertyGroup） |
| `spline_authoring_ui.py` | 样条丝带 `SRIB` 控制点编辑与几何预览控制（5 个 Operator） |
| `editor_preview_ui.py` | SC2 Cutscene 引擎预览面板与算子（3 个 Operator、1 个 Panel） |
| `workflow_ui.py` | 按 Art Tools 工作区拆分的上下文聚焦面板（5 个 Panel） |
| `menus.py` | 3D 视图顶部 **SC2 M3** 总菜单（12 个 Menu，按 Art Tools 工作流分组） |

---

## 3. M3 二进制内核设计（`core/`）

### 3.1 Schema 驱动（`structures.xml` + `schema.py`）

M3 文件由一系列带标签（4 字节 FourCC，如 `MODL`、`BONE`、`REGN`、`MAT_`、`SEQS`、`PAR_`）和版本号的结构体数组组成。

- `structures.xml` 声明了每个结构的历史版本、字节大小、字段偏移、类型、默认值和位标志（`<bits>`）。
- `schema.py` 在导入时解析 XML，生成全局 `structures` 字典：
  - `M3StructureHistory`：同一 FourCC 下不同版本的集合（通过 `get_version(ver)` 获取具体版本描述）。
  - `M3StructureDescription`：某一具体版本的字段布局、`size`、序列化/反序列化方法及 `instance()` 工厂。
  - `M3StructureData`：单个结构实例，支持按字段名属性读写，以及 `bit_get(field, bit_name)` / `bit_set(field, bit_name, value)`、`copy()`。

### 3.2 文档模型（`document.py`）

`M3Document` 继承自 `list`，每个元素是一个 `M3Section`（对应 M3 索引表中的一条记录）：

- **索引访问**：若结构字段 `ref` 是 `Reference`（含 `entries` 与 `index`），用 `doc[ref]` 即可直接取到对应的 `M3Section`；`doc.model` 指向根 `MODL` 实例。
- **引用一致性铁律**：对 `doc` 做增删 section、修改 `section.content` 长度或新增 `Reference` 后，序列化前**必须**调用：
  ```python
  doc.resolve()
  doc.sync_reference_counts()
  ```
  `resolve()` 重建 section 索引映射与指向关系，`sync_reference_counts()` 同步每个 `Reference.entries` 与实际 `len(section)`。
- **对齐与填充**：序列化时每个 section 末尾以 `0xAA`（`SECTION_PADDING`）填充至 16 字节对齐，确保与游戏引擎及第三方解析器兼容。
- **字符串编码**：`M3Section.content_from_string()` 将 `< 256` 的字符按单字节写入 `CHAR`，非 ASCII 字符自动编码为 UTF-8 字节并追加 `\x00`，避免字节越界导致整份文件序列化失败。
- **孤立段清理**：`doc.prune_unreferenced()` 从根对象出发做引用图可达性遍历，回收未引用的 section（用于 `strip_animations`、骨骼精简、节点删除等）。

### 3.3 顶点格式合成（`vertexfmt.py`）

M3 的顶点缓冲是按 `model.vertex_flags` 位掩码动态拼接的紧凑结构体。`vertexfmt.vertex_description(flags)` 会按固定字段顺序合成对应的 `M3StructureDescription`：

- `pos`（`float32 × 3`）→ `weight0..3`（`uint8`）→ `lookup0..3`（`uint8`）→ `normal`（`uint8 × 3`）+ `sign`（`uint8`）→ 可选 `col`（BGRA `uint8 × 4`，受 `FLAG_COLOR` 控制）→ `uv0..uv3`（各 `int16 × 2`，受 `UV_BITS` 控制）→ 可选 `tan`（`uint8 × 3` + `unused` `uint8`，受 `FLAG_TANGENT` 控制）。
- 导出时 `exporter._pack_vertex()` 严格按 `desc.fields` 顺序打包，并在打包后校验 `len(out) == desc.size`。

---

## 4. 核心数据流与设计契约

### 4.1 归档-补丁（Archive-and-Patch）模式

SC2 的 `.m3` 文件包含大量复杂或部分未解码字段。为了保证导入编辑后再导出不会丢失原生信息，插件采用**归档-补丁**模式：

1. **原生导入模型**：`importer.py` 在导入时通过 `archive.store(arm_obj, raw_bytes, filepath)` 将原始 `.m3` 字节经 `zlib(level=9)` 压缩 + `base64` 编码存入骨架的自定义属性 `sc2_m3_source`（附带 `sc2_m3_path`、`sc2_m3_sha1`、`sc2_m3_version`）。随 `.blend` 一起持久化。
2. **场景新建/普通模型转换**：`scene_model.prepare_archive()` 用 `core.model_builder.build()` 生成初始骨架文档并归档，同时打上 `armature['sc2_m3_from_scene'] = True`。
3. **导出时差异**：
   - 若 `arm_obj.get('sc2_m3_from_scene')` 为真：每次导出由 `scene_model.document_from_scene()` 按当前场景重新构造基础文档，再经 `M3Document.load_bytes(doc.to_bytes())` 解析引用后进入统一补丁流水线。
   - 若为原生导入模型：直接 `M3Document.load_bytes(archive.load(arm_obj))`，检查 `bone_order(arm_obj)` 与当前骨架一致后，仅针对用户修改过的几何、材质、动画、节点、事件、附加点、行为等做增量补丁，**未触碰字段保持逐字节不变**。

### 4.2 坐标系、矩阵、UV、法线与切线约定（`blender/convert.py`）

| 数据 | M3 约定 | Blender 约定 | 转换函数 / 规则 |
|---|---|---|---|
| **4×4 矩阵** | 行向量（平移在最后一行） | 列向量（平移在最后一列） | `to_bl_matrix()` / `to_m3_matrix()`（转置） |
| **骨骼局部轴向** | M3 骨骼朝向轴 | Blender 骨骼 Y 轴沿骨方向 | 常量旋转 `rot_fix_matrix`：`(x, y, z) -> (y, -x, z)` |
| **骨骼动画矩阵** | 相对绑定姿态的 M3 局部变换 `M` | `pose_bone.matrix_basis` | 子骨：`rel⁻¹ · rot_fix⁻¹ · M · rot_fix`；根骨：`R⁻¹ · M · rot_fix` |
| **UV** | `int16`，乘以 `uv_multiply / 32768.0 + uv_offset`，原点在左上 | `float [0, 1]`，原点在左下（V 翻转） | `to_bl_uv()` / `to_m3_uv()` |
| **法线 / 切线** | `uint8` 范围 `0..254`（游戏编辑器不输出 `255`） | `[-1.0, 1.0]` | `unpack_u8n` (`v / 127.5 - 1`)；`pack_u8n` (`clamp(round((v+1)*127.5), 0, 254)`) |
| **切线手性** | 伴随 V 翻转，存储在 `sign` 字节（`0` / `255`） | `loop.bitangent_sign`（`±1`） | 导出：`handedness = -loop.bitangent_sign * (-1 if det(basis) < 0 else 1)` |
| **顶点色** | `BGRA` 字节序（`col.b, g, r, a`） | `RGBA` 浮点 | `_pack_vertex()` 中按 `(B, G, R, A)` 写入 |

### 4.3 骨骼顺序铁律

Blender 的 `armature.data.bones` 按父子层级排序，**与 M3 的 `BONE` 下标顺序不一致**。因此：

- 导入或新建时必须将 M3 骨骼顺序写入 `armature['sc2_m3_bone_order']`（名称列表）。
- 所有涉及骨骼下标的逻辑（蒙皮权重、动画导出、附加点、节点、事件、行为）必须通过 `importer.bone_order(arm_obj)` 映射。
- 禁止用户直接用 Blender 原生方式增删改名骨骼后裸导（`exporter._bone_indices()` 与 `_build_document()` 会显式拦截报错）；必须走以下同步模块：
  - 改名：`blender/bone_edit.py`（同步蒙皮顶点组、动画 RNA 路径、节点、事件、关节、轨道集、炮塔绑定，失败全回滚）。
  - 末尾追加：`blender/bone_structure.py`（保持已有骨骼索引和稀疏轨道不变，避免通道 ID 冲突）。
  - 删除未使用叶骨骼：`blender/bone_remove.py`（验证无权重/无用户关键帧/无子骨/无外部引用后，同步更新场景、归档、`IREF` 与索引）。

### 4.4 导入流水线（`blender/importer.py`）

`importer.py` 提供两套入口：
- `import_m3(context, filepath, **options)`：一次性跑完，供脚本与测试调用。
- `import_m3_steps(context, filepath, **options)`：生成器接口，供 UI 模态操作符逐阶段推进进度条并响应 ESC 取消。取消时通过 `snapshot_data()` + `discard_created(snapshot)` 清理本次导入产生的全部对象、网格、材质、Action 与日志文本块。

主要阶段顺序：读字节并 `M3Document.load_bytes()` → `archive.store()` → `create_armature()`（含骨骼集合与角色着色）→ 材质创建与贴图解析（支持本地目录与 CASC 回退）→ `create_meshes()`（每 `REGN` 一个 Mesh，带 `sc2_m3_region`、拆分法线、切线与手性属性）→ 附加点与辅助集合 `<骨架名>_refs` → 命中/附着体积、灯光、相机、特效占位图元、行为占位 → 动画导入与 UV 滚动关键帧 → 写入导入日志（`import_log.py`）。

### 4.5 导出流水线与事务（`blender/exporter.py` + `export_transaction.py`）

```mermaid
flowchart TD
    A["export_m3(context, arm_obj, filepath)"] --> B["with ExportTransaction() as tx"]
    B --> C["prepare_document(context, arm_obj, tx)"]
    C --> C1["build_document(): 静音预览约束 -> _build_document()"]
    C1 --> C2{"开启 Make DDS 且有转换?"}
    C2 -- 是 --> C3["dds_write.convert_materials() -> 重新 build_document()"]
    C2 -- 否 --> D
    C3 --> D{"output_mode == MODEL?"}
    D -- 是 --> D1["strip_animations(doc)"]
    D -- 否 --> E
    D1 --> E["finish_document(context, arm_obj, doc, filepath, tx)"]
    E --> E1["animation_sets.apply() 按激活集合过滤片段"]
    E1 --> E2["(可选) 先预序列化校验 -> dds_write.package() 打包 DDS"]
    E2 --> E3["write_document() 原子写入 .m3"]
    E3 --> E4["export_settings.commit() 同步提交目录"]
```

`_build_document()` 内部补丁顺序经过严格编排（新写回通道必须遵守此依赖顺序）：

1. **文档初始化**：场景新建走 `scene_model.document_from_scene()`；原生模型加载归档 → `clip_edit.apply_source_names()` → 校验骨架结构未被非同步修改。
2. **几何重建（`_rebuild_geometry`）**：逐 `REGN` 采集顶点/法线/UV/顶点色/切线/权重 → 可选同材质区域合并（`Separate Meshes=False`）或空间分块细分（`Subdivide Meshes`）→ 生成顶点缓冲、三角面索引、`bone_lookup` 与包围盒。
3. **材质写回**：`materials.apply_edits()` → `material_authoring.apply()`（含 7 种特殊材质与 `MODL` 版本自动升级，如 `VON_` → v25、`STBM` → v26）。
4. **动画属性与集合**：`anim_props.apply()` → `anim_props.apply_anim_sets()`。
5. **节点与物理/粒子**：`nodes.apply()` → `native_nodes.apply()` → `physics_shapes.apply()` → `particle_authoring.apply()`（均写入共享 `node_entries` 映射表）。
6. **事件**：`event_edit.apply()` → `resolve/sync` → `event_edit.apply_edits()` → `resolve/sync`。
7. **附加点**：`attachment_edit.apply()`。
8. **动画与参数轨道**：`anim_export.apply()` → `resolve/sync` → `effect_transforms.apply()`（为独立变换的特效生成辅助骨骼与轨道）→ `resolve/sync` → `spline_authoring.apply()` → `parameter_animation.apply()`（返回 `parameter_ids`）→ `track_sets.apply()` → `resolve/sync` → `track_sets.apply_membership(..., parameter_ids)` → `animation_edit.sync_sts()`。
9. **体积、行为与裁剪校验**：`volume_authoring.apply()` → `behaviour_rig.apply()` → `native_nodes.prune()` → `resolve/sync` → `behavior_authoring.validate()` → `sync_sts()`。
10. **仅交付文档优化**：`export_settings.reduce_bones()`（仅压缩导出文档，绝不修改场景或归档）→ `export_settings.thin_tracks()`（关键帧容差抽稀）→ 最终 `doc.resolve()` + `doc.sync_reference_counts()`。

#### 原子写盘与崩溃事务（`export_transaction.py`）

- `atomic(path, data)`：在目标同目录创建 `.sc2_write_*` 临时文件 → `flush()` + `os.fsync()` → `os.replace()` 原子替换。
- `ExportTransaction`：
  - 每次 `write()` 首次触达已有目标文件时，先同目录复制 `.sc2_backup_*` 并 `fsync`，同时写入持久化恢复日志 `.sc2_transaction_<uuid>.json`（记录原文件与新写入内容的 SHA256）。
  - 支持通过 `transaction.undo.append(fn)` 注册 Blender 场景状态回滚闭包（如还原材质贴图路径）。
  - 任意阶段抛出异常时，按逆序恢复文件、执行场景 `undo`、清理新建空目录；成功时先将日志 checkpoint 标记为 `committed` 再删除备份，避免清理期间崩盘导致半回滚。
  - 若进程被强杀，重启后可调用 `export_transaction.recover()` 根据日志与哈希安全回滚（若中断后用户手动改过目标文件，哈希不匹配会自动保护用户修改）。

### 4.6 普通模型转换与批量转换（`conversion.py` / `scene_model.py` / `batch_conversion.py`）

普通模型转 M3 的完整执行链：
1. `conversion.validate()` 预检：拒绝未应用的非骨架修改器、形态键、驱动器、骨骼约束、激活状态的 NLA 混合轨道（静音轨道允许作为多片段来源）。
2. `conversion.SceneRollback` 捕获场景快照：失败时恢复父子关系、自定义属性、隐藏状态，并删除本次新建的临时骨架和拆分出来的多材质网格。
3. `scene_model.ensure_armature()`（无骨架时自动建单根 `Main` 骨并蒙皮；支持 `Move Objects To Zero`）→ `scene_model.split_by_material()`（多材质网格按材质槽拆分，原对象隐藏并标记 `sc2_m3_split_source=True`）→ `scene_model.prepare_archive()` → 调用标准 `exporter.export_m3()`。
4. `batch_conversion.convert()`：为选中的每个顶层组创建隔离临时场景副本逐个转换，并纳入同一个 `ExportTransaction`，保证整批全成功或全回滚、源场景零污染。

---

## 5. Blender 5.2+ 关键适配与场景契约

### 5.1 Slotted Actions 规范（无 `Action.fcurves`）

Blender 4.4+/5.x 移除了旧的 `action.fcurves`，曲线存放在通道袋（channelbag）中：

```python
# 典型结构（实际读写请复用 blender/animations.py 与 blender/scene_model.py 的封装）
layer = action.layers[0]
strip = layer.strips[0]
channelbag = strip.channelbag(slot)   # 或 ensure=True
fcurves = channelbag.fcurves
```

开发动画相关功能时务必遵守以下规则：
- **通过 `animations.model_actions(armature)` 解析归属动作**：它会从骨架的片段索引、活动动作和 NLA 轨道解析 `(action, slot)`，排除 `sc2_m3_excluded_actions`，并在多 slot 无法歧义消除时显式抛错，避免误抓场景中其他模型的孤立动作。
- **通过 `animations.bone_path(name, prop)` 构造 RNA 路径**：内部调用 `bpy.utils.escape_identifier(name)`，确保骨骼名含双引号 `"` 或反斜线 `\` 时不破坏 F-Curve 路径。
- **保护未修改的原生曲线**：导入时对每条骨骼曲线计算 `animations.curve_signatures(action, slot)` 哈希与静止骨架签名 `rest_signature(armature)`。导出时若曲线未修改且骨架静止姿态未变，直接保留原 M3 关键帧，避免反复重采样引入数值漂移；但凡曲线带有 F-Curve Modifier，绝不归类为“未修改”。
- **避免 6.0 废弃警告**：Blender 5.3 起修改 `material.use_nodes = True` 会触发 `DeprecationWarning`（新建材质已默认启用节点或将移除该开关），新增材质代码可先检查 `if not mat.use_nodes:` 再设置或兼容判断。

### 5.2 核心自定义属性（`sc2_m3_*`）契约

插件通过自定义属性在 `.blend` 中持久化 M3 元数据（全库共 200+ 细粒度键，下表列出最关键的骨干契约）：

| 挂载对象 | 关键属性 | 用途 |
|---|---|---|
| **Armature（模型根）** | `sc2_m3_source`, `sc2_m3_path`, `sc2_m3_sha1`, `sc2_m3_version` | 压缩后的原始 `.m3` 字节归档与校验信息（`archive.py`） |
| **Armature** | `sc2_m3_bone_order` | M3 骨骼顺序列表（所有索引映射的唯一真源） |
| **Armature** | `sc2_m3_from_scene`, `sc2_m3_export_animation` | 标记该模型由普通 Blender 场景转换而来及默认是否导出动画 |
| **Armature** | `sc2_m3_clips`, `sc2_m3_actions`, `sc2_m3_action_ids`, `sc2_m3_action_slots`, `sc2_m3_excluded_actions`, `sc2_m3_frame_rate`, `sc2_m3_imported_rest_signature` | 片段与 Action/Slot 绑定索引、帧率与静止姿态签名 |
| **Mesh（模型分区）** | `sc2_m3_region` | 对应的 `REGN` 分区下标；导出几何时仅处理带此属性的网格 |
| **Mesh（辅助/预览过滤）** | `sc2_m3_baked_particles`, `sc2_m3_spline_geometry`, `sc2_m3_collision_edit`, `sc2_m3_projected_preview`, `sc2_m3_physics_preview`, `sc2_m3_behavior_preview`, `sc2_m3_hittest`, `sc2_m3_volume_kind`, `sc2_m3_node`, `sc2_m3_behavior` | **导出隔离标记**：`scene_model.candidate_meshes()` 会显式跳过携带这些属性的网格，防止预览/辅助几何混入模型主体 |
| **Material** | `sc2_m3_material`, `sc2_m3_flags`, `sc2_m3_standard`, `sc2_m3_layer_*`, `sc2_m3_material_preview_base`, `sc2_m3_viewer_appearance` | M3 材质索引、标准/特殊材质参数、图层配置及预览基线 |
| **Action** | `sc2_m3_clip`, `sc2_m3_clip_start_ms`, `sc2_m3_clip_end_ms`, `sc2_m3_clip_speed`, `sc2_m3_clip_frequency`, `sc2_m3_clip_flags`, `sc2_m3_clip_blend_ms`, `sc2_m3_action_id`, `sc2_m3_imported_curve_signatures` | 片段名称、精确毫秒起止边界、Anim Props 及曲线未改动指纹 |
| **Empty / 节点** | `sc2_m3_attachment`, `sc2_m3_node`, `sc2_m3_node_bone`, `sc2_m3_native_values`, `sc2_m3_event_name`, `sc2_m3_event_bone` | 附加点索引、各类特效/灯光/相机/物理/事件节点定义与原生载荷覆写 |
| **Scene** | `sc2_m3_ui_tab`, `sc2_m3_preview_clearance`, `sc2_m3_commit_path`, `sc2_m3_bone_reduction` 等 | 工作区状态、SC2 预览离地高度及全局导出设置 |

> **新增任何预览网格或辅助对象时，务必在 `scene_model.candidate_meshes()` 中登记过滤标记，并补充导出隔离测试！**

### 5.3 UI 注册与注销顺序（`ui.py`）

`ui.register()` 有严格的依赖顺序，修改时不可打乱：

1. 先注册 `authoring_ui.CLASSES + animation_authoring_ui.CLASSES + spline_authoring_ui.CLASSES`（包含 `PropertyGroup`）。
2. 挂载依赖上述类的 RNA 属性（如 `bpy.types.Object.sc2_m3_parameter_targets`）。
3. 注册 `ui.classes`（包含 `SC2M3ClipItem`、`SC2M3Preferences` 及核心算子/面板）。
4. 调用 `register_props()` 在 `Scene` 和 `Object` 上挂载 RNA 属性。
5. 注册 `workflow_ui.CLASSES`、`editor_preview_ui.CLASSES` 与 `menus.register()`。
6. 注册预览模块的运行时 handler：`material_preview`、`node_preview`、`behavior_preview`、`turret_preview`。
7. 挂接顶栏 `TOPBAR_MT_file_import` / `TOPBAR_MT_file_export`。

`ui.unregister()` 严格按逆序清理，并额外停止 `spline_geometry`、`ribbon_geometry`、`particle_preview` 的定时器与 GPU draw handler，确保禁用/重载插件零泄漏（由 `tests/test_blender_registration.py` 守护）。

---

## 6. 预览、烘焙与 SC2 引擎预览子系统

### 6.1 视口近似预览与渲染烘焙

- **双引擎粒子模拟**：`core/particle_sim.py` 为默认内置解析模拟器（环境变量 `SC2M3_BACKEND=builtin`）；`blender/reference_sim.py` 与 `reference_shader.py` 可对接独立 DDS 查看器数学做对比校准。
- **GPU 视口叠层**：`particle_preview.py` 使用自定义 GLSL + `GPUShaderCreateInfo` 绘制相机朝向/速度朝向粒子卡片，不污染场景对象。
- **可逆预览原则**：`material_preview.py`、`physics_preview.py`、`behavior_preview.py`、`turret_preview.py` 生成的临时约束、代理体或着色器节点都带特定前缀/标记；`exporter.build_document()` 导出前自动静音 `SC2 Physics Preview` / `SC2 Behavior Preview` 约束，导出后恢复，绝不把预览约束烘焙进用户动画。
- **烘焙网格**：`particle_bake.py`、`ribbon_geometry.py`、`spline_geometry.py` 将逐帧形变写入形态键并在首帧补 `0`（避免 Blender 形态键左侧常量外推造成首帧所有姿态叠加）。

### 6.2 SC2 引擎 Cutscene 预览（`editor_preview.py` + `core/cutscene.py`）

- 每次预览在系统临时目录 `SC2M3Preview/<唯一编号>/` 隔离导出模型、动画、DDS 和 `Preview.SC2Cutscene`（以及 `preview.json` 清单）。
- **严格隔离**：绝不修改源材质路径、绝不执行导出 Commit、不在源图旁写 DDS、任一模型失败整包回滚。
- **贴图语义**：自定义/烘焙贴图输出到 `Base.SC2Assets/Assets/Textures/` 并在 `preview.json` 的 `texture_imports` 列出；原游戏贴图保留存档相对路径并记入 `game_texture_paths`。
- **追加模式**：`Preview Add` 会更新同一份 `Preview.SC2Cutscene` 并将上一版备份为 `Previous.SC2Cutscene`。
- **已知边界**：3ds Max 原版 `Star2ExporterLib.SetDataForPreviewer` 共享内存 IPC 协议尚未公开，禁止移植无依据的猜测协议或强杀用户已有编辑器进程。

---

## 7. 扩展开发指南（How-to）

### 7.1 新增或升级 M3 结构字段

1. 在 `addons/sc2_m3/core/structures.xml` 中定位对应 `<structure>`，核对 `<version number="..." size="..."/>` 与 `<field>` 的 `since-version` / `till-version` 及字节总大小。
2. 若涉及向上升级 `MODL` 或子节点版本（例如 `VON_` 升级 `MODL` v25、`STBM` 升级 `MODL` v26、`PAR_` 升级 v24），在对应 `core/` 或 `blender/` 写回模块中显式转换并保留旧字段值。
3. 在 `tests/` 新增纯 Python 往返测试，用 `M3Document.load_bytes(doc.to_bytes())` 验证字节大小、对齐和字段回读一致。

### 7.2 新增一个导出写回通道

1. 在 `addons/sc2_m3/blender/` 新建或更新对应业务模块，提供纯函数式写回入口 `apply(doc, arm_obj, ...)`。
2. 确认其在 `exporter._build_document()` 中的正确执行位置（例如需要骨骼索引必须在 `reduce_bones()` 之前；需要参与 Track Set 必须返回动画 ID 并在 `track_sets.apply_membership()` 与 `sync_sts()` 之前）。
3. 任何新增或删除 `M3Section` 的操作后，确保调用 `doc.resolve()` 和 `doc.sync_reference_counts()`。
4. 若写回涉及磁盘文件写入或场景引用变更，必须接入 `ExportTransaction`（`tx.write()` / `tx.undo.append()`），保证异常时完全回滚。
5. 编写 Blender 集成测试覆盖：正常写回重导、保存重开 `.blend` 后再导出、边界值校验、以及注入异常后的回滚验证。

### 7.3 新增 UI 算子与面板

1. 根据功能归属放入 `authoring_ui.py`、`animation_authoring_ui.py`、`spline_authoring_ui.py`、`editor_preview_ui.py` 或 `ui.py`，并在模块的 `CLASSES` 元组中注册。
2. 在 `poll(cls, context)` 中按真实先决条件禁用不适用的按钮（例如需要已归档骨架、需要选中网格、需要活动片段等），不要把未实现的功能暴露为可点击入口。
3. 若需要在 3D 视图顶部 **SC2 M3** 菜单暴露入口，同步添加到 `menus.py`，并跑 `tests/test_blender_menu_workflow.py` 校验所有菜单项指向的算子与属性均已注册有效。

### 7.4 开发红线

- **绝不吞掉导出异常**：禁止在导出流水线用宽泛 `try/except: pass` 掩盖错误。
- **绝不破坏未编辑原生数据**：编辑某一项属性（如重命名一个材质或改一个事件）时，不得重写或清空无关 section。
- **绝不把测试脚本或本地游戏资产纳入插件包**：`addons/sc2_m3/` 内仅保留 `.py` 与 `core/structures.xml`。

---

## 8. 测试、调试与发行流程

### 8.1 测试体系概览

仓库测试全部基于标准库 `unittest`，分为三层：

| 层级 | 入口 | 模块 / 用例规模（0.5.0） | 说明 |
|---|---|---:|---|
| **核心单元测试** | `tests/run.py` | 17 模块 / 120 项 | 纯 Python，不依赖 Blender，约 1–2 秒完成 |
| **Blender 集成测试** | `tests/run_blender.py` | 93 模块 / 546 项 | 覆盖导入/导出、普通模型转换、批量转换、PBR 烘焙、DDS、7 种特殊材质、特效/物理/行为/动画/UI/预览，强制 `SC2M3_BACKEND=builtin` |
| **样本往返测试** | `tests/roundtrip_all.py` | 17 个本地 `.m3` 样本 | 全样本导入 → 导出 → 重导，校验骨骼/网格/材质/片段/附加点数量、三角面零增减与几何最大偏差 |

### 8.2 运行测试命令

```bat
:: 1. 核心全量测试 / 单模块测试
python tests\run.py
python tests\run.py test_art_tools_parity test_write

:: 2. Blender 全量集成测试
"<Blender>\blender.exe" --background --factory-startup --python tests\run_blender.py

:: 3. 运行单个 Blender 测试模块（开发调试推荐）
"<Blender>\blender.exe" --background --factory-startup --python-expr "import sys, unittest; sys.path[:0]=['tests','addons','tools']; res=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromName('test_blender_from_scratch')); sys.exit(0 if res.wasSuccessful() else 1)"

:: 4. 全样本往返测试（需先在 tests\data\ 放置 .m3 样本）
"<Blender>\blender.exe" --background --factory-startup --python tests\roundtrip_all.py
```

### 8.3 编写新测试的规范

- **核心测试**（命名 `tests/test_<topic>.py`，**不要**以 `test_blender_` 开头）：通过 `tools/_bootstrap.py` 的 `load_core()` 加载 `addons/sc2_m3/core`，禁止导入 `bpy`。
- **Blender 测试**（命名 `tests/test_blender_<topic>.py`）：
  - 在 `setUp()` 调用 `blender_support.setup()`（注册一次插件并重置空场景）。
  - 使用 `tempfile.TemporaryDirectory()` 或 `blender_support.tmp_path()` 存放临时输出，避免不同测试相互污染。
  - 获取模型网格使用 `blender_support.model_meshes(arm)` / `region_objects(arm)`（自动过滤命中体积等辅助网格）。
  - 涉及导入导出几何对比时，用 `blender_support.triangle_positions(obj)` 比对三角面而非原始顶点数（导出会在 UV/法线接缝处拆点）。

### 8.4 发行包打包规范

标准发行包位于 `dist/sc2_m3-<version>.zip`（直接供 Blender **编辑 > 偏好设置 > 插件 > 从磁盘安装…** 使用）：

1. **同步版本与文档**：更新 `addons/sc2_m3/__init__.py` 的 `bl_info['version']`，同步 `README.md` 与 `docs/release_notes.md`。
2. **打包要求**：
   - 使用 `ZIP_DEFLATED` 压缩，采用 POSIX 正斜杠路径，单顶层目录 `sc2_m3/`。
   - 仅打包 `addons/sc2_m3/` 下的源码与资源（`.py`、`core/structures.xml`），严格排除 `__pycache__`、`*.pyc`、`*.pyo`、`.DS_Store`、`Thumbs.db` 等缓存文件。
3. **发布前校验清单**：
   - `ZipFile.testzip()` CRC 完整性校验通过，单根目录 `sc2_m3/` 且无缓存文件。
   - 包内全部 `.py` 文件 AST 语法解析通过，且 `bl_info['version']` 匹配目标版本。
   - 压缩包内全部文件与 `addons/sc2_m3/` 源码逐文件 SHA256 一致，记录整包 SHA256。
   - 在临时目录设置 `BLENDER_USER_SCRIPTS` 隔离环境，用 `bpy.ops.preferences.addon_install()` + `addon_enable(module='sc2_m3')` 验证真实 ZIP 安装、注册与注销。
   - 运行核心测试、Blender 全量测试、本地样本往返与普通模型转换 M3 端到端验证。
