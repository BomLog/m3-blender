# 同源贴图的混合色彩空间导出 · 2026-10-31

后续已补齐 sRGB/Non-Color/Linear Rec.709 非法线层混用和路径迁移，见 [同源多色彩空间 DDS](texture-colorspaces-2026-10-31.md)。以下为上一轮历史结果。

一个图像文件现在可以在同一个 M3 材质中同时作为颜色和法线输入。导出会按材质角色分别编码；颜色贴图维持原文件主名，法线贴图使用 `_normal.dds` 后缀，例如 `shared.png` 对应 `shared.dds` 和 `shared_normal.dds`。M3 引用、`Assets/Textures` 包、Commit 和来源校验文件均使用各自的 DDS 变体。

该规则适用于显式图层路径，以及连接到不同材质节点的同一 Blender Image 数据块。共享 Image 会按颜色/法线角色拆分副本，使两个节点能分别指向不同 DDS。导出失败会恢复原节点引用和图像属性。

89 个源码文件已备份安装到本机 Blender 5.2，安装目录 56 项专项通过，并核对全部插件模块来自安装目录。产物和哈希记录位于 `tests/output/mixed-textures-2026-10-31/`。重启 Blender 后使用新版。

测试覆盖单图颜色+法线压缩格式和独立资源路径、节点共享数据块、Commit 失败回滚、成功重试和重复导出。专项 Blender 测试 55 项、全量 Blender 400 项、核心 84 项通过。测试位于 `tests/test_blender_dds_pipeline.py`；本轮日志为 `tests/output/export-transaction-2026-10-30/mixed-color-*.log`。

安全边界：若生成的 DDS 名称和另一张不同源图发生冲突，导出报错，不覆盖用户文件。本轮只按颜色/法线角色拆分；同一源图用于多个非法线图层、且这些图层指定不同色彩空间时，仍未全面覆盖，不代表任意色彩空间组合已完成。复杂节点图烘焙、跨模型统一纹理事务和大图性能仍未关闭。
