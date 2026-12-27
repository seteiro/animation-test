---
name: blender-anime-npr-workflow
description: Shared Blender 3D-to-2D anime cel-shading (二渲三 / 三渲二), dynamic motion exaggeration (on-twos stepped timing, velocity smear frames, multi-echoes, 3D speed lines, B&W impact frames), and Tripo Studio MCP hero-asset integration runbook for the 主测试素材 workspace. Synthesized from stylized-npr, MoStyle/SMEAR, MochiToon, and Tripo-Studio-MCP.
---

# Blender Anime NPR & Dynamic Motion Workflow（二渲三 / 三渲二工业手册）

本 Skill 吸收并融合了 4 个高质量开源工作流的核心精髓，且**零外部 UI 插件依赖**，可直接随 `.blend` 或脚本运行于本机 Blender 4.3/4.5、RTX 5070 Ti、OpenI A100/V100S（CUDA）与 Colab：
- **`SaifMHAlrefay/stylized-npr`**：拍二抽帧（`on_twos`）、防漏线 Inverted Hull 描边、色相偏移冷暖赛璐璐与《纵横宇宙》风格规范；
- **`MoStyle/SMEAR`**（SIGGRAPH）：速度驱动的拉伸涂抹帧（Elongated In-Betweens）、多重残影分身（Multiple In-Betweens）与动态速度线；
- **`kanaworksai-hue/mochitoon`**：**保留原贴图（完美兼容 Tripo 彩模！）**的彩色色相阴影、屏幕空间漫画排线/网点与 `Standard` 色彩管理防发灰原则；
- **`Tripo-Developer/Tripo-Studio-MCP`**：网页端 `tripo-studio` 四视图建模、自动绑骨、Blender FBX 嵌入贴图导出与 Meshopt GLB 兼容排障。

配套可直接导入的零依赖工具库见：[scripts/anime_npr_kit.py](./scripts/anime_npr_kit.py)。

---

## 1. 风格法则先冻结（Style Rules Before Modeling）

开工前必须在项目 `film_spec.py` 冻结以下 5 条风格硬规则：
1. **色彩管理**：明快日漫/热血喜剧二渲三使用 **`Standard`**（`look = 'None'`），避免高反差电影 `AgX` 把高饱和橘色、蓝天压脏；仅在深沉暗黑番剧才考虑 `AgX`。
2. **赛璐璐色阶**：严格 **2–3 阶硬边阶梯（`CONSTANT` 或极窄 `0.02` 过渡）**；阴影绝不只是压暗亮度，必须做**冷暖色相偏移**（例如暖橘毛色 → 珊瑚紫红暗部；冷灰/蓝车漆 → 深靛紫暗部）。
3. **双引擎兼容策略**：
   - **EEVEE Next（本机 / 有显示驱动 GPU）**：启用 `Shader to RGB` 模式（支持真实阴影投射 + `MochiToon` 风格屏幕空间排线 + 亮侧/暗侧双轮廓光）；
   - **Cycles 无头云渲染（OpenI A100/V100S CUDA / 5070 Ti OptiX）**：`anime_npr_kit.apply_toon_shader(..., engine="cycles")` 自动用 `Normal · KeyLightDir` 点积硬边阶梯 + `Layer Weight` 锐利 Rim Light 模拟纯正赛璐璐，16–24 spp + OIDN 即极其干净锐利，100% 兼容无头 Linux CUDA！
4. **轮廓描边**：角色与英雄载具采用 **`Inverted Hull`（Solidify `offset=1.0`, `use_flip_normals=True`, `use_rim=False`, `use_backface_culling=True`, `use_backface_culling_shadow=True`）**，线宽按物体包围盒自适应（`max(dims) * frac`，通常 `frac = 0.008..0.015`），且墨线用深紫褐/深靛蓝而非死纯黑，远景背景减细防糊黑。
5. **面部阴影干净度**：动漫角色头部可叠加 `DATA_TRANSFER` 从光滑椭球传递法线，杜绝三角面杂乱花脸阴影。

---

## 2. 「超强动态感」四件套（拒绝木偶 3D！）

1. **混合帧率（拍二角色 + 拍一镜头）**：
   - 常规表演、对峙、甩爪用 `anime_npr_kit.apply_on_twos(char_objs, step=2, offset=1)` 跑 **12fps 拍二**，自带日漫原画脆爽顿挫；
   - **摄影机永远保持 24fps 拍一（`CAMERA` 自动跳过）**；极高速冲刺、挥爪连打、急刹爆点通过 `frame_ranges` 局部恢复拍一！
2. **速度涂抹与多重残影（借鉴 `MoStyle/SMEAR`）**：
   - 冲刺起步、挥爪暴打、单爪怼停重卡前：先做 3–4 帧反向压扁蓄力（Anticipation），再调用 `create_smear_echoes()` 生成 2–3 层半透明赛璐璐残影分身或速度拉伸形变，叠加白色弧形挥爪残影网格（Smear Arcs）。
3. **镜头绑定的 3D 锥形漫画速度线**：
   - 调用 `create_comic_speed_lines(camera, ...)` 在相机前方生成围绕画面边缘（中心留白！）的高速闪烁尖刺线条，只在疾驰与压境爆发段通过 `CONSTANT` 关键帧激活。
4. **黑白钢笔冲击帧（Impact Frames，2–3 帧核爆笑点/燃点！）**：
   - 在最震撼的撞击瞬间（如老吴单爪硬接大运那 2–3 帧），切换高对比纯黑白钢笔风格化合成/遮罩层（`create_impact_frame_compositor` 纯关键帧驱动，**零 Python Driver**），视觉冲击力直接拉满！

---

## 3. Tripo Studio MCP → Blender 二渲三流水线

- **通道规则**：网页端 Studio 积分必须通过已配好 `tripo-studio` MCP（`https://msapi.tripo3d.ai/mcp`）的 **`--agent claude`（MiniMax-M4 MAX）** 或 **`--agent codex`** 单路调度（严禁并行重复调用烧积分）。
- **推荐生模与导出参数**：
  1. 先用 `image-generator`（Nano Banana）生成**纯白无阴影背景、标准自然站姿、四肢分开不粘连**的定型概念图（或调 `tripo_generate_multiview_images` → `tripo_multiview_to_model` 保证四面一致）；
  2. 角色调 `tripo_rig_model` 自动绑骨（可按需配 `tripo_list_motion_presets` → `tripo_retarget_model`）；
  3. **Blender 最佳导出格式**：优先请求 `format: "fbx"`, `fbx_preset: "blender"`, `texture_packaging: "embedded"`；若导出 GLB 遇 Blender 报错 `EXT_meshopt_compression`，保留原文件并用 `gltf-transform copy` 或 `gltf-transform dequantize` 解码后再导入；
  4. 下载缓存至 `<project>/assets/tripo/`，导入 Blender 后立即调用 `anime_npr_kit.normalize_and_toonify_tripo()`：
     - 统一米制缩放 + 朝向 + 脚底严格归 `Z = 0`；
     - **保留 Tripo 原本绘制的 `Base Color` 贴图**，自动接入赛璐璐彩色阴影着色器 + 自适应 Inverted Hull 描边；
     - 为角色叠加独立可动画表情部件（缩瞳眼球/眼皮/小虎牙嘴/飞机耳/炸毛尾），彻底消灭手办僵硬感！
