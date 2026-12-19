# 普通 glTF 模型转 M3 实测

日期：2026-10-25。环境：本机 Blender 5.2.3，使用已安装并更新的 `sc2_m3` 插件。

## 本机配置

已保存 Blender 5.2 偏好设置并用新的 Blender 进程验证持久化：

- CascLib：本地配置的只读 `CascLib.dll`
- 游戏目录：本地 StarCraft II 安装目录
- 实际成功搜索及读取 `Glow_Red1.dds`，大小 11,064 字节。
- 原插件和 `userpref.blend` 备份位于 `tests/output/ordinary-conversion-2026-10-25/backup/`。

## 样本和结果

下载自 [Khronos glTF-Sample-Assets](https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models)，各模型 README 来源/许可说明已保存到测试输出目录。

| 模型 | 三角面 | 骨骼 / 动画片段 | 几何最大双向距离 | UV 最大距离 | 结果 |
|---|---:|---:|---:|---:|---|
| Duck | 4,212 | 1 / 0 | 0 | 0.000344 | 通过 |
| Avocado | 682 | 1 / 0 | 0 | 0.000335 | 通过 |
| CesiumMan | 4,672 | 19 / 1 | 0 | 0.000342 | 通过 |

三个模型重新导入后均无丢失或新增三角面（按坐标保留 4 位小数比较），UV 误差处于 M3 定点量化范围。CesiumMan 骨骼权重最大绝对误差为 0.001961；在片段起点、中点和终点比较所有骨骼姿态矩阵，最大分量误差约 0.001081。仅测这些采样点，不代表全连续动画绝对无损。

测试步骤：glTF 导入 → 保存嵌入贴图为 PNG → 选择目标网格/骨架 → 转换 M3 → 清空场景重新导入 → 几何、UV、权重及姿态对比 → 保存前后工程并渲染检查。

CesiumMan 的 glTF 父节点包含坐标系变换。转换前将骨架脱离该父节点、保持世界变换，再应用骨架对象的旋转和缩放；NLA 片段设置为静音、保留活动 Action。该准备步骤包含在测试脚本中。当前导出使用骨架局部空间，未应用的场景父节点朝向不会自动写入 M3。

## 本次发现与修复

CesiumMan 的动作从 Blender 第 1.25 帧开始，原采样函数取整到第 1 帧，使起始姿态误差约 0.02068。现保留 SEQS 精确毫秒边界，内部仍按帧采样；误差降低到约 0.00108。新增小数片段边界回归测试，更新已安装插件后完整 Blender 集成套件 171 项全部通过，无跳过。

## 产物

目录：`tests/output/ordinary-conversion-2026-10-25/`（本地输出，不纳入 Git）。

- 每个模型子目录：`模型名.m3`、`source.blend`、`roundtrip.blend`、`Assets/Textures/`、前后 PNG。
- [前后对照图](../tests/output/ordinary-conversion-2026-10-25/comparison.png)：上排源模型，下排 M3 重导。
- `results.json`：精确数值；`test_samples.py`：复现脚本；`test.log`：模型测试日志。
- `regression.log`：171 项完整集成测试结果。

渲染使用 Workbench 贴图显示，确认形体、UV 和漫反射贴图外观，不验证完整 PBR 材质转换。Avocado 原始 normal/metallic-roughness 纹理虽保存为文件，并未由普通模型转换自动映射为 M3 材质层。未做 SC2 编辑器或游戏载入验收。
