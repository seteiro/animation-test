---
name: blender-code-animation
description: v2.0 multi-project, multi-model procedural 3D animation studio for Blender 4.3/4.5+ (Cycles + AgX + pure Python geometry/audio). Use for 10-60s code-driven animated shorts, parallel project/model development, frozen contracts, 0-FAIL contact audits, bilingual subtitles, and atomic GPU rendering.
---

# Multi-Project, Multi-Model Code-Driven Blender 3D Animation Studio v2.0

本 Skill 面向可持续扩展的 **Multi-Project 3D Animation Repository**：同一仓库中并行维护多个独立短片项目，也支持 MiniMax-M4、Step-5 MAX、DeepSeek、Claude、Codex 等模型在同一套契约下对比开发。每个项目独占 `projects/<project-slug>/`，共享经验证的 `shared/blender_studio_kit/`，并在根 `demos/` 统一沉淀轻量预览与 QA 图。

所有制作均由代码驱动，默认不下载外部 `.fbx`、`.glb`、`.wav` 或贴图；几何、材质、动画、音效、字幕与审计尽可能使用 Python 标准库、Blender 内置接口和 Pillow 生成。本文所有路径均为仓库相对路径。

## 1. 仓库架构与所有权契约

```text
animation-test/
├── skills/blender-code-animation/SKILL.md
├── shared/blender_studio_kit/
│   ├── __init__.py
│   ├── contact_kit.py
│   ├── cinema_fx.py
│   └── render_runner.py
├── projects/
│   └── <project-slug>/
│       ├── film_spec.py
│       ├── build_film.py
│       ├── contact_audit.py
│       ├── mod_*.py
│       ├── acting_*.py
│       ├── make_soundtrack.py
│       └── renders/                # 重帧与缓存，保持项目内
└── demos/
    ├── <project-slug>-preview.mp4   # 720p 轻量成片
    └── <project-slug>-qa.png        # 1080p 8 格 QA 总览
```

### 1.1 多项目并行硬规则

1. **一部短片一个 slug**：每个项目完整落在 `projects/<project-slug>/`，不得把分镜、角色、音轨或渲染帧散落到其他项目目录。
2. **共享库只放通用能力**：`shared/blender_studio_kit/` 不得包含任何影片专属坐标、角色名、对白、颜色常量或项目分支。新增 API 必须能在至少两个项目中复用，并通过全项目回归。
3. **根 demos 只放轻量交付物**：统一沉淀 720p 预览 MP4 与 1080p 8 格 QA 图；原始 PNG 序列、`.blend`、缓存、音频 WAV 与日志留在对应项目的忽略目录中。
4. **一文件一写者**：并行 Agent 不得同时修改同一文件。角色、道具、音频、表演、导演脚本分目录或分文件所有权；冲突时先合并契约，再并行实现。
5. **冻结契约先于动画**：每个项目在 Wave 0 生成 `film_spec.py`，记录世界坐标、接触面高度、道具尺寸、可达包络、骨骼列表、表情属性、镜头与关键节拍、帧率、时长、配色和输出规格。契约冻结后，任何变更都要显式升版并重跑相关审计。
6. **模型对比保持同标尺**：对比实验使用相同 `film_spec.py` 内容哈希、帧范围、采样数、分辨率、QA 帧与验收清单；仅在项目 slug 或元数据中区分模型，不偷偷降低某一方的几何或审计标准。
7. **禁止越权修改公共根文件**：除非协调者明确分配，Worker 不修改根 README、其他项目或共享库之外的文件，也不执行 `git commit`、`git push` 或 `git amend`。

### 1.2 五波生产流与零冲突门禁

| 波次 | 并行工作 | 冻结产物 | 强制门禁 |
| --- | --- | --- | --- |
| Wave 0 | 规格、坐标、骨骼、镜头、音频节拍 | `film_spec.py` + 契约哈希 | 坐标/尺寸/骨骼/帧范围无歧义 |
| Wave 1 | 角色、舞台道具、音频三路并行 | `mod_*.py`、程序化贴图、48kHz 音轨 | **Gate 1：先看转身图、表情图、道具图，再写表演** |
| Wave 2 | Act 1、Act 2、导演/审计三路并行 | `acting_*.py`、`build_film.py`、`contact_audit.py` | **Gate 2：接触/取景审计 0 FAIL + 8 帧故事板看图** |
| Wave 3 | Cycles OptiX 分段渲染、压缩、回传 | 原子 PNG 序列、MP4 | **Gate 3：最终成片与 QA 图复核** |
| Wave 4 | 多项目/多模型横评 | 根 `demos/` 交付物 | 同标尺对比、敏感信息扫描、handoff |

Wave 1 的角色 Worker 交付绑骨角色、程序化面部表情图集、转身图与 5 表情 CPU 验收图；道具 Worker 交付可交互道具、打包贴图、3D 标题与多面板 QA 图；音频 Worker 交付纯 Python 48kHz 立体声配乐、关键节拍 Foley 与音高验证。Wave 2 的 Act 1 与 Act 2 必须在边界帧保持位置、旋转、骨骼姿态、道具状态与材质节点值连续。

## 2. 必须保留的工程铁律

1. **Reach Envelope First, Animation Second**：写动画前先解可达方程，例如 `box_stack_top_z + hero_reach_z >= target_star_z`。道具尺寸与角色臂长不允许靠视觉猜测。
2. **根物体驱动世界位移，姿态骨驱动局部表演**：世界位置与朝向 yaw 放在 rig 对象上，Pose Bone 只做局部动作；避免短肢角色使用会翻转的 `STRETCH_TO`，改用干净 FK 与受控弹性。
3. **所有子骨骼统一 `inherit_scale='AVERAGE'`**：使用 `enable_average_inherit_scale()` 强制设置，禁止缩放沿骨链意外放大或反转。
4. **Shader Value 节点代替 Python Driver**：表情、眨眼、发光强度直接关键帧化 `Value` 节点，避免 `--factory-startup` 与 autoexec 策略阻断驱动。
5. **打包全部程序化贴图**：使用 Blender 图像数据或 Pillow 生成后加载并 `pack()`，确保远程渲染不出现粉色缺图。
6. **先角色与道具，后重型环境**：在导入大型环境集合前完成角色、道具与 Act 动画装配；迭代 IK/落地检查时临时关闭 Subsurf viewport，并在 `finally:` 中恢复。
7. **AgX 色彩纪律**：高光 Emission 通常控制在 `3.5–4.5`，避免 AgX 下过曝成白色；哑光 vinyl 与 SSS 肤色略微加深，防止洗白。
8. **全网格自动接触审计**：扫描角色集合中的每个 MESH，而不是硬编码几个名字；覆盖采样帧、所有 `KEY_BEATS`、手-目标距离、Act 边界Delta、相机房间边界与 NDC 安全框，目标始终是 **0 FAIL**。
9. **原子写帧与断点续渲**：每帧先写 `.tmp_frame_XXXX.png`，校验完整后 `os.replace()` 为正式文件；仅跳过完整 PNG， ETA 与失败帧必须可追踪。
10. **远程只回传压近无损 MP4**：原始重帧留在渲染端，使用 H.264 高码率与 AAC 48kHz 封装后回传，再对 MP4 做最终看图验收。

## 3. 六大实战血泪红线

### 3.1 红线一：多模型并行仓库不是“单项目换皮”

- 仓库必须可扩展为多个未来动画项目；`projects/<project-slug>/` 是独立短片边界，`shared/blender_studio_kit/` 是稳定公共底座，`demos/` 是统一轻量展示层。
- 每个模型的作品必须独立成项目，不得覆盖另一个模型的 `projects/` 文件；共享库升级要列出兼容性影响并回归所有项目。
- 同题对比时，模型差异只能来自实现，不得来自不同的几何预算、帧数、采样数、音频长度或 QA 标准。
- 每个项目都要能独立重建、独立审计、独立渲染；公共 API 不得反向依赖项目脚本。

### 3.2 红线二：禁止“几何体偷懒”美学

**圣诞树禁止光秃圆锥 + 白圈。** 必须使用分层多枝羽片、垂坠灯链、彩球挂扣与可见顶点预算：

- 至少 7 层枝盘，每层至少 12 个独立羽片；每个羽片至少 8 个顶点，树干与枝羽片合计可见顶点数不低于 2,500。
- 至少 3 条垂坠灯链，灯链要有重力弧度和独立光源节奏；彩球至少 24 个，每个彩球必须有挂点、挂扣或细线连接。
- 树顶星、灯链与枝层必须参与接触审计；禁止悬浮装饰没有物理逻辑。

**有机尾巴、鱼鳍、触手禁止多椭圆硬拼。** 必须使用 C1 连续放样：

- 中心线与半径曲线至少 24 段采样，横截面至少 12 边，段间使用连续切线与连续半径导数，接缝处不得出现硬折或球状鼓包。
- 身体腹部与尾巴/鱼鳍共享同一套腹色渐变材质，UV 或生成坐标沿体轴连续，禁止拼接处颜色突变。
- 验收时检查侧视剪影、弯曲极值和材质接缝；数值 PASS 不能替代看图。

**贴片五官禁止漏根号。** 在椭球或曲面投影五官、徽章、贴花时，必须使用正确曲面方程并沿法线外推；例如椭球表面应包含 `sqrt(max(0, 1 - dx² - dy²))` 项。任何“直接把 XY 贴到脸上”的做法都可能让眼睛、鼻子或嘴巴埋入皮肤。必须调用 `verify_decal_outside_surface()` 检查每个采样顶点的有符号偏移。

### 3.3 红线三：自然表演与防木桩法则

- 全子骨骼强制 `inherit_scale='AVERAGE'`；躯干果冻弹性限制为 `Body.scale.y ∈ [0.86, 1.12]`，不得无限拉伸或压扁。
- 骑乘、飞行、游泳必须有 **俯仰 + 压弯侧倾 + 2 帧惯性延迟 + 波浪推进**。根节点先转向，躯干延迟 2 帧跟随；尾/鳍/触手按相位错峰推进，形成波浪而非刚体摆动。
- 禁止把飞行或骑乘的 X/Y 倾角锁死为 `0°`；需在加速、转弯、悬停、落地时出现不同俯仰与 bank。
- 次级运动必须存在：眨眼、耳朵/触手跟随、衣物或灯链延迟、落地后的衰减回弹、持握时的轻微呼吸偏移。
- 道具交接后必须遵守剧情物理状态：例如星星嵌进树顶后留在树顶，手要释放，禁止下一帧又穿回胸口；状态机与接触审计同时检查“持有者、父级、世界坐标、可见性”。
- Act 边界不只比较根位置，还要比较骨骼姿态、道具状态、材质节点值和相机取景，任何跳变都记为 FAIL。

### 3.4 红线四：严苛“看图找茬”自检协议

**不要只信数值断言 PASS 就放水。** 自动审计只能证明几何与取景下限，最终必须逐张读图。每个项目生成 1080p 8 格 QA 图，覆盖开场、关键动作、接触/交接、表情特写、飞行/骑乘、道具状态、字幕段与结尾；必要时追加局部放大 crop。

读图必须逐项确认：

1. **双眼与五官清晰度**：没有埋入皮肤、被帽子遮挡、眨眼穿模、贴花 z-fighting 或表情过淡。
2. **道具与身体交界**：手是否穿模、道具是否悬浮、星星/帽子/挂扣是否穿入树或身体。
3. **悬浮 UI 与字幕**：不挡脸、不压关键道具、不超出安全框，中英字幕时间轴一致。
4. **配饰与帽尖**：不戳进场景物体，不穿透树枝、灯链、门框或地面。
5. **剪影与材质**：没有多椭圆硬拼、硬折、接缝色差、过曝白色或异常粉贴图。
6. **运动可读性**：关键节拍在单帧与连续播放中都清楚，没有木桩感、突然滑步或道具状态跳变。

若无法实际读取渲染图，必须标记“看图门禁未完成”，不得宣称视觉验收通过。

### 3.5 红线五：音频与双语字幕标准

- 支持纯 Python 48kHz 立体声原声合成：使用标准库生成配乐、环境底噪、Foley 与转场，按 `KEY_BEATS` 对齐；避免下载音频素材。峰值建议不超过 -1 dBFS，并用 Goertzel 或频谱检查验证关键音高。
- 可选接入语音合成（如 `StepAudio-2.5-TTS`）生成对白/旁白；凭据只由运行环境的密钥管理注入，绝不写入仓库、脚本、提示词或日志。
- 语音出现时，背景乐做平滑闪避：相对未闪避增益降低 **5.5 dB**，起音约 80–120 ms，释放约 300–500 ms；使用语音 RMS 包络平滑控制，禁止硬切造成抽吸感。
- 使用 Pillow 生成 **1920×1080 RGBA 透明双语字幕叠片**：中英双语同时间轴，统一安全边距、描边/阴影与字体回退；先检查字幕不挡脸，再叠到画面或合成器。
- 最终音轨保持 48kHz；MP4 使用 AAC 192 kbps 左右，并检查字幕、对白、音乐三者的峰值与时长一致性。

### 3.6 红线六：GPU 渲染与 Blender 4.5+ 规范

- RTX 50 系列 Blackwell GPU 必须使用 **Blender 4.5+**，以获得原生 CUDA 12.8 `sm_120` 与 GPU OIDN；Blender 4.3 可能降级到 CPU 降噪或直接失败，不得把这种回退当作 OptiX 验收通过。
- 渲染前检查 Blender 版本、Cycles 设备类型与 OIDN 后端；`--optix` 找不到设备应快速失败，而不是静默转 CPU。
- 单卡多路并行时，把连续帧范围切成互不重叠的区间，每个进程使用相同 `.blend`、采样数与输出目录，但只写自己的帧；利用原子 `.tmp_` 写帧避免半张 PNG 被误判为完成。
- 并行度受显存限制；16 GB 显卡应从较少进程开始，超显存时优先降并行数或采样数，不牺牲接触审计与 QA。
- 开启 `use_persistent_data=True`、GPU OIDN、BURLEY SSS 统一与固定线程数；每帧输出处理进度、平均耗时与 ETA。
- 远程回传使用压近无损 H.264：`libx264`、CRF 16–19、`yuv420p`、`+faststart`，音频 AAC 48kHz；回传后必须再看 MP4，而不是只看本地 PNG。

## 4. 公共工具库标准 API

从仓库根运行项目脚本时，可使用：

```python
from shared.blender_studio_kit import (
    evaluated_world_bvh,
    bvh_overlap_count,
    surface_clearance_shift,
    verify_decal_outside_surface,
    enable_average_inherit_scale,
    setup_pixar_compositor,
    apply_handheld_breathing,
    apply_damped_impact_shake,
)
```

### 4.1 `contact_kit.py`

- `evaluated_world_bvh(objs)`：对评估后 MESH 构建世界空间 BVH，自动包含修改器；非 MESH 忽略。
- `bvh_overlap_count(objs_a, objs_b)`：返回两组几何的相交三角形对数，用于快速接触信号。
- `surface_clearance_shift(obj, blockers, clearance=..., direction=...)`：沿指定世界方向移除穿插并达到最小表面距离；方向必须指向远离阻挡物的一侧。
- `verify_decal_outside_surface(decal_obj, surface_objs, ...)`：用最近表面法线计算贴花顶点的有符号偏移，专门捕捉五官埋入皮肤。
- `enable_average_inherit_scale(rig, bone_names=None)`：强制 Pose Bone 的 `inherit_scale='AVERAGE'`；缺骨名直接报错。

### 4.2 `cinema_fx.py`

- `setup_pixar_compositor(scene, glow_threshold=1.35, glow_mix=-0.72, vignette_factor=0.10)`：幂等安装 Fog Glow 与柔和暗角，兼容 Blender 4.3/4.5。
- `apply_handheld_breathing(camera, ...)`：确定性的轻微呼吸手持镜头，保留已有相机动画作为基底。
- `apply_damped_impact_shake(camera, impact_frame, ...)`：指数衰减、多频率冲击抖动，用于落地、撞击或重物落下。

### 4.3 `render_runner.py`

在 Blender 内运行通用 CLI：

```sh
blender --background --factory-startup \
  --python shared/blender_studio_kit/render_runner.py -- \
  --blend projects/<project-slug>/film.blend \
  --start 1 --end 240 \
  --outdir projects/<project-slug>/renders \
  --samples 40 --threads 8 --optix
```

内置行为：BURLEY SSS 统一、GPU OIDN、`use_persistent_data=True`、完整 PNG 校验、`.tmp_` 原子替换、断点续渲、失败帧记录与 ETA。单卡并行时为每个进程分配不重叠的 `--start/--end` 区间。

## 5. 角色热替换契约

替换主角时不重写 Act 1/Act 2：保持骨骼名、骨骼局部轴、`REACH_POSE`、`HAT_SLIDE` 与导出 helper API 完全一致；在 `build_film.py` 导入表演脚本前完成模块映射。新角色必须重新跑接触审计与 8 格看图门禁，不能沿用旧角色的视觉 PASS。

## 6. Definition of Done

- [ ] `film_spec.py` 已冻结，世界坐标、骨骼、镜头、帧范围与关键节拍无歧义。
- [ ] 角色、道具、音频、表演、导演脚本文件所有权清晰，无跨项目写入。
- [ ] 接触、交接、取景与 NDC 审计达到 **0 FAIL**。
- [ ] 1080p 8 格 QA 图已实际读图，五官、穿模、悬浮 UI、帽尖/配饰逐项通过。
- [ ] 48kHz 音频、-5.5 dB 平滑闪避与 1080p 透明双语字幕已验证。
- [ ] 720p 预览与 1080p QA 图已沉淀到根 `demos/`，重帧留在项目内。
- [ ] GPU 渲染使用正确 Blender/OptiX/OIDN 组合，原子帧可续渲，MP4 已复核。
- [ ] 所有新增/修改文件通过敏感信息扫描，无真实用户名、本机绝对路径、IP、主机名或凭据。
- [ ] Handoff 列出文件、关键改动、验证命令与剩余风险；**未执行** `git commit` / `git push` / `git amend`。
