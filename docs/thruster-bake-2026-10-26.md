# 同模型 dds_viewer 尾焰对齐（2026-10-26）

按用户指定，以 `dds_viewer` 打开同一份 `docs/hyperion/hyperion.m3` 的效果为准。现在已修正 reference 预览和烘焙的主要显示差异，并生成同相机、同动画、同帧的实际渲染对照。此前仅根据四个 Flame3 发射器关闭就判断缺少尾焰，并不足以解释差异；查看器中饱满的尾部光焰主要来自 Glow_Haze 粒子的叠加。

## 可复现的根因和修复

- 烘焙原来用纹理亮度遮罩混合透明和发光表面，重叠粒子无法像查看器的 `ONE, ONE` 加法混合那样积累亮度。reference 加法材质现在使用透明表面与发光表面相加，沿用原材质发光倍率；ADD 与 ALPHAA 区分是否乘粒子透明度。
- 查看器直接采样 RGBA8_UNorm，旧烘焙读取 sRGB 后又提高亮度，色彩与光斑边缘不同。reference 贴图现在独立加载为 Non-Color，不影响船体共享贴图；对照场景使用 Raw 显示变换。
- 旧烘焙会按透明度缩小卡片，并加入随机倾斜和翻转。对本模型使用的 type-0 粒子，现直接使用查看器的半尺寸、骨骼缩放、旋转插值和相机轴，不再用尺寸代替透明度。
- 修正预览世界到相机矩阵的行列混用；更新相机变换后再取轴，烘焙结束保留原相机。
- 修正颜色曲线的重复 Bezier 修正；RGB 与 alpha 分别使用各自的中点和保持区间；速度考虑阻力和发射器世界变换。
- 烘焙颜色按粒子槽位、采样帧写入已打包的浮点数据贴图，解决颜色固定在首次采样、槽位复用时颜色错误的问题，不依赖运行中的帧回调。
- UI 的亮度、尺寸、密度、散布默认倍率统一为 1。reference 后端目前仍使用查看器原始发射参数，密度与散布调节仅作用于 builtin 后端。
- 保留前一轮修复：使用所选动画、切换动画重建预览、稳定粒子标识、正确步进/reset、不默认压扁或移到地面、取消无轨道 UV 滚动、避免 UV 重复变换、间隔采样形态键保持到下一帧。

## 对照方法

直接调用独立 DDS 查看器参考实现的 `m3_render.py` 和 `m3_shaders.py`，在 OpenGL 3.3 离屏上下文渲染参考图，未改动查看器源码。两边使用同一模型、Walk、30 fps、同相机与 960×720 输出，检查第 15、30、45 帧。

为了不混入船体材质和场景照明差异，定量比较时隐藏船体，只比较粒子；黑色背景，Blender 使用 Raw。亮区定义为任一 RGB 通道大于 30/255，误差只计算两图亮区的并集。

| 帧 | 亮区 IoU | 亮区 RGB 平均绝对误差（0–255） |
| --- | ---: | ---: |
| 15 | 0.9695 | 6.77 |
| 30 | 0.9675 | 7.32 |
| 45 | 0.9645 | 6.74 |

此数字不是整幅模型的“还原准确率”。OpenGL 与 Cycles 的采样、抗锯齿、纹理过滤仍有差异；船体材质和照明尚未对齐。

另启动独立 Blender 验证进程，用 GPUOffScreen 实际编译并渲染实时预览着色器，输出 `blender_preview_30_particles.png`，结果通过。

## 交付文件

输出目录：`tests/output/battlecruiser-thrusters/`。

- `hyperion_thrusters.blend`：Walk、0–60 帧、30 fps，贴图和颜色动画数据已打包；重新打开验证动态几何和数据贴图保存成功。
- `particle_comparison.png`：左侧 dds_viewer，右侧 Blender 烘焙，三帧并列对照。
- `viewer_*_particles.png`、`blender_*_particles.png`：用于比较的原图；`thrusters_*.png` 为带船体场景图。
- `render_viewer.py`、`render_fix.py`、`gpu_verify.py`、`verify_scene.py`、`compare_images.py`：重现脚本。
- `image_comparison.json`、`scene_verification.json`、`gpu_verify_result.txt`、`full_fidelity.log`：验证记录。
- 回归测试覆盖独立 alpha 中点、带阻力的世界速度、旋转和骨骼缩放、预览相机轴、烘焙后保持相机、逐帧颜色保存重开，以及上一轮的烘焙问题。
- 最终 Blender 完整测试：184 项通过，无跳过；`git diff --check` 通过。

修复同步到本机 Blender 5.2 的 `sc2_m3` 插件，文件为 `reference_sim.py`、`reference_bake.py`、`particle_preview.py`、`particle_bake.py`、`ui.py`。已经运行的 Blender 需要保存工作并重启，才能加载新代码。旧文件备份在本输出目录。

## 适用范围

本次视觉对照验证的是当前模型的 type-0 加法粒子。其他粒子类型、多图层材质、翻页动画不在本次逐像素对照结论内。烘焙是形态键驱动的卡片网格，朝向按烘焙时相机固定；改变相机方向后应重新烘焙。需要可自由旋转查看时使用实时预览。匹配查看器亮度时使用测试文件已设置的 Raw 显示变换；其他色彩管理设置会改变最终观感。

## 资源身份核对

当前 `hyperion.m3` 内部源文件为 `ArcadeBattlecruiser.max`，其 80 根骨骼默认位置与本机 CASC 的 ArcadeBattlecruiser 一致，整文件和顶点数据哈希不同。官方另外两份 Hyperion 的粒子配置不同，但本次遵照用户要求始终以当前同一文件作对照。

当前文件的 Flame3 发射器 8、9、22、23 在所有七段动画中均无持续发射或瞬时发射轨道，默认值为 0。没有修改源 M3 或强行启用这些发射器；查看器实际展示的光焰已直接通过渲染进行核对。

## Layout 黑底方片修复

用户反馈 Layout 中仍有黑色方片后，补测实际视口而非仅 Cycles 或独立粒子 GPU shader：

- `SOLID + TEXTURE` 重现与截图一致的黑底方片。该模式只显示贴图，不执行透明/发光材质。Layout 是工作区名称，不能据此判断着色模式。
- 旧 reference 材质在 EEVEE/材质预览中也不能正确表达加法。新增 EEVEE 专用输出：覆盖率为 `clamp(max(rgb),0,1) × 0.001`，发光除以覆盖率补偿，黑色 texel 覆盖率严格为零；Cycles 保留原加法输出。EEVEE 为近似加法，仍有每层最多 0.1% 的背景吸收。
- 新烘焙及“修复烘焙特效透明”操作会切换现有 3D 视口到 MATERIAL；不会切换工作区。已有新版烘焙材质可直接修复，无需重做几何动画。
- 新文件：`hyperion_viewer_fixed.blend`，默认材质预览；实际视口验证图 `material_preview_15/30/45.png`（灰底）和 `material_studio_30.png`（工作室照明）。`solid_texture_30.png` 为黑片重现图。
- `test_blender_particle_transparency.py` 实际在 EEVEE 和 Cycles 渲染：断言黑色卡片边缘保持背景颜色，两层粒子中心从背景 0.2 叠加到 0.6，修复重复调用不增加节点。
- 完整测试 185 项通过；随后验证修复操作本身执行成功，`git diff --check` 通过。已同步本机插件并校验文件哈希。

## 舰体贴图与光泽修复

用户反馈舰体缺少光泽、贴图与 DDS 查看器不一致后，对照本机 `dds_viewer/m3_shaders.py` 和 `m3_render.py`，增加材质面板的“还原 DDS 查看器外观”。选中导入模型后执行，切换到材质预览和 Raw 色彩显示。原材质节点作为带 `[before DDS]` 后缀的数据块保留，可手动重新指定；操作支持撤销。

当前 Hyperion 舰体的差异来源及修复：

- Diffuse 的 Alpha 是队伍色遮罩，恢复查看器默认红色 `(0.706, 0.078, 0.118)`。
- SC2 法线 X 存在 Alpha、Y 存在 Green；重建 Z，不再直接读取 RGB 法线。
- 高光使用 `Battlecruiser_Emissive.dds` 的 Alpha，按模型指数 80、强度 1.5 计算 Blinn 高光。
- Decal 使用第二套 UV；贴图作为 Non-Color、CHANNEL_PACKED 数据读取，配合 Raw 显示复现查看器的 UNorm 采样。
- 使用查看器默认的相机相对三盏灯；修正 Blender shader CAMERA 与 OpenGL 相机 Z 方向的差异。转动视角时高光随之变化，不依赖场景灯光。

交付 `tests/output/battlecruiser-thrusters/hyperion_viewer_materials.blend`，帧 30、贴图已打包。`material_comparison.png` 包含同角度 DDS 查看器、EEVEE、实际 Layout MATERIAL 视口。对 DDS 和 EEVEE 的整船及尾焰区域（任一图 RGB 最大值 > 20）比较，166266 个像素的平均绝对通道差为 6.33/255。该数值是此角度此帧的误差，不代表完全一致或其他模型的准确率；轮廓抗锯齿、切线重建及粒子透明仍有差别。

此模式是静态、不透明标准材质的查看器外观，采用默认红队和默认灯光。并非所有 M3 材质的完整实现：材质动画、Fresnel、复杂 UV 变换和其他特殊图层不在本次验证范围内；透明标准材质保持原样，翻页与不支持的图层会报错。Raw 是场景设置，也会影响同一场景的其他对象。普通导入仍保留基于场景灯光的 Principled 材质。

验证：188 项 Blender 测试通过、5 项核心材质测试通过，无跳过；新增像素测试覆盖队伍色遮罩和 Alpha 高光/DXN 法线，模型隔离测试覆盖材质名保留和重复调用。实际 MATERIAL 视口已渲染核对。更新本机插件的 `core/materials.py`、`blender/viewer_materials.py` 和 `ui.py`，逐文件 SHA256 一致，旧文件备份在输出目录 `addon-material-backup-20261026-223221`。已打开的 Blender 需保存并重启加载新代码。
