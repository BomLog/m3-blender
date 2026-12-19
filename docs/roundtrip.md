# 导入导出往返验证

`tests/roundtrip_all.py` 把 `tests/data` 里的每个模型导入、导出、再导入，比较骨骼、
蒙皮网格、材质、动画片段、附加点数量，并检查全部顶点的双向最近点距离和三角面坐标多重集合（保留 4 位小数）。不再仅抽查前 500 个顶点。三角面检查不比较绕序；完整 UV、权重、动画与游戏兼容性需要专门用例。

```
blender --background --python tests/roundtrip_all.py
```

## 0.2.0 收口验证（2026-10-31）

从实际安装目录运行当前脚本：17 个本地样本全部通过，包含下方历史表中的 16 个及 `Marine_live.m3`。最大几何误差约 `1.64e-7` 米，三角面坐标多重集合和骨骼/网格/材质/片段/附加点数量一致。证据：`tests/output/closeout-2026-10-31/roundtrip.log` 与 `roundtrip-verification.json`。此检查不替代贴图外观与 SC2 引擎验收。

## 历史结果（16 个本地样本）

| 模型 | 骨骼 | 网格 | 材质 | 片段 | 附加点 | 几何偏差 |
| --- | --- | --- | --- | --- | --- | --- |
| Battlecruiser | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| Marine | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| MissileTurret | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| PsiStorm | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| SiegeTank | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| SpineCrawler | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| Thor | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| Zealot | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| battlecruiserplasmalaunch | 保持 | 0 网格 | 保持 | 保持 | 保持 | 0.0000 m |
| colossus_firebeam | 保持 | 0 网格 | 保持 | 保持 | 保持 | 0.0000 m |
| colossus_firebeam_impact | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| critternuke | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| laserdrillbeam | 保持 | 0 网格 | 保持 | 保持 | 保持 | 0.0000 m |
| nova_snipe_launch | 保持 | 0 网格 | 保持 | 保持 | 保持 | 0.0000 m |
| soa_purifierbeam_upgrade | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |
| warpgatewarpcast | 保持 | 保持 | 保持 | 保持 | 保持 | 0.0000 m |

**总计 16 个模型，问题 0 个。**

## 两项说明

**顶点数量允许变化。** 导出器按 UV/法线接缝重建顶点缓冲，接缝处的顶点会被拆分或
合并，所以顶点数可能变化 ±几十。判据是**位置**：重新导入后每个顶点都能在原模型里
找到同位置的点（实测最大偏差 0.0000 m）。

**纯特效模型没有几何。** `battlecruiserplasmalaunch`、`colossus_firebeam`、
`laserdrillbeam`、`nova_snipe_launch` 只有粒子/骨骼，没有分区数据；导出时跳过几何
重建，只写材质、动画与特效，不再报"没有分区记录"。

## 动画保真

`tests/test_blender_animation_fidelity.py` 另有两项检查：

- Marine 的 `HitTestFuzzy02` 缩放轨道导出前后一致（`0.3924, 1.3181, 1.8493`）
- `Walk` 第 12 帧 `BoneFootL` 的世界位置误差 < 1 cm
