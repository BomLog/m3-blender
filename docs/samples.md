# 测试样本

从本地星际争霸 II 归档提取的特效模型，以及已经导入 + 烘焙好的 `.blend`。
本地路径（不进版本库，仅本机可用）：

```
tests/data/*.m3                    原始模型
tests/data/Assets/Textures/*.dds   贴图（90 张）
tests/output/samples/*.blend       已烘焙、可直接播放
```

## 样本清单

| 样本 | 卡片组 | 帧范围 | 看点 |
| --- | --- | --- | --- |
| `PsiStorm` | 6 | 0–34 | 灵能风暴：加法白热核心 + 图集翻格 + 贴图滚动 |
| `critternuke` | 9 | 0–202 | 血液爆炸：9 组不同材质、寿命差异大 |
| `colossus_firebeam_impact` | 5 | 0–42 | 火焰冲击：短促爆发，22 帧循环 |
| `battlecruiserplasmalaunch` | 1 | 0–90 | 单组粒子 + 大尺寸卡片 |
| `laserdrillbeam` | 5 | 0–122 | 激光钻：持续光束 + 火花 |
| `soa_purifierbeam_upgrade` | 8 | 0–162 | 净化者光束：8 组材质同时存在 |

## 怎么测

1. 打开 `tests/output/samples/<名字>.blend`
2. 直接按空格播放（时间轴已对齐烘焙范围）
3. F12 渲染单帧；视口切 Rendered 可实时看效果

如果想从原始模型走一遍完整流程：

1. 打开一个空场景
2. 文件 → 导入 → SC2 M3，选 `tests/data/*.m3`
3. N 面板 → SC2 M3 → 特效应 → **烘焙为可渲染网格**
4. 相机、帧范围、渲染器、源网格隐藏全自动处理

## 已知差异与注意

- **渲染器必须是 Cycles**：加法混合只有 Cycles 会累积；EEVEE 下特效会偏暗、边缘偏硬
- 烘焙后原始特效网格里**只有纯扭曲层**（无法线以外的贴图）会被隐藏，有贴图的层会保留
- 「烘焙丝带」默认关闭——预览器 HUD 显示拖尾段为 0，丝带会让画面多出打圈亮线
- 面板参数（发光强度 / 卡片尺寸 / 粒子密度 / 压扁）按 PsiStorm 对齐过，其它模型可直接用默认值

## 批量回归

```powershell
python tests\regression_effects.py --count 80 --seed 33
```

随机抽特效模型逐个导入 + 烘焙，报告写入 `docs/regression_effects.md`。
最近一次：`import 80/80, bake 80/80, warnings 0`。
