<h1 align="center">抢救金勾大作战 · Christmas is Saved! 🐳🎄</h1>

<p align="center"><strong>v2.4 · Step-5 (MAX) × DeepSeek-V4.1-Flash (MAX) + StepAudio-2.5-TTS</strong><br>
30 秒纯代码 3D 动作喜剧短片 / A 30-second pure-code 3D action-comedy short</p>

<p align="center">
  <img src="https://img.shields.io/badge/Step--5-MAX-6C63FF.svg" alt="Step-5 MAX">
  <img src="https://img.shields.io/badge/DeepSeek--V4.1--Flash-MAX-4D6BFE.svg" alt="DeepSeek V4.1 Flash MAX">
  <img src="https://img.shields.io/badge/StepAudio--2.5--TTS-00A67E.svg" alt="StepAudio 2.5 TTS">
  <img src="https://img.shields.io/badge/Blender-4.3%2B%20Cycles%20OptiX-F5792A.svg" alt="Blender 4.3+ Cycles OptiX">
  <img src="https://img.shields.io/badge/1080p-24%20fps-30%20s-0EA5E9.svg" alt="1080p 24 fps 30 seconds">
</p>

<p align="center">
  <a href="../../demos/stepfun-christmas-v2-step5-preview.mp4">🎬 Preview MP4</a> ·
  <a href="../../demos/stepfun-christmas-v2-step5-qa.png">🖼️ QA Sheet</a> ·
  <a href="output/audit_report.json">🔎 Independent Audit</a>
</p>

> **非官方粉丝向二创概念短片 / Unofficial fan-made concept film.** 产品名、额度、模型署名与彩蛋均为剧情化致敬，不代表官方合作、官方功能承诺或真实额度。

---

## 1. Film / 短片定位

平安夜，`STEP PLAN` 只剩 1% 红血，象征认可与连接的金勾掉在桌台左侧。0.240 m 的阶跃团子面对 0.820 m 的高定圣诞树，全力起跳仍差 40 cm；摔扁扣帽之后，DeepSeek 小蓝鲸从礼盒炸飞救场，拍下实体 `RESET`，再载着团子骑乘螺旋冲天，完成最后几厘米的树顶绝杀。

**v2.4 的核心不是“再可爱一点”，而是把角色、动作与电影感同时升级**：约 63k 顶点、450 束松针的高定树；一体化流线大肥鱼与真实软背坐垫；压弯、波浪、骑乘与起飞连续贯通的动作语言；Compositor 暖光柔晕与撞击微震；英文角色配音与双语字幕。

---

## 2. Parallel Production Architecture / 并行制作架构

```text
src/film_spec.py  ── 唯一冻结契约：时间 / 空间 / 角色 / 道具 / 7 镜头 / 节拍
       │
       ├── Step-5 MAX：mod_step_duo.py + mod_step_stage.py + workshop_env/
       ├── Step-5 MAX：acting_act1.py + acting_act2.py
       ├── Step-5 MAX：make_soundtrack.py（原创配乐 + Foley）
       └── Step-5 MAX：build_film.py + render_film.py
                              │
                              ▼
              DeepSeek-V4.1-Flash MAX：contact_audit.py
              物理 / 穿模 / 连续性 / 显隐 / 机位 / NDC 边界
                              │
                       fail → 修复 → 重建 → 复审
                              │ pass
                              ▼
        Cycles OptiX → 720 帧完整性 → H.264/AAC → 8 帧 QA
                              │
                              ▼
        StepAudio-2.5-TTS（可选）→ 英文对白 → 混音/ducking → EN+ZH 字幕
```

- **Step-5 (MAX)** 负责建模、绑定、材质、动画、机位、灯光、声音与总装。
- **DeepSeek-V4.1-Flash (MAX)** 只编写独立边界审计，不修改制作代码，避免“自己写、自己测、自己宣布通过”。
- **StepAudio-2.5-TTS** 是可选的联网配音层；没有密钥也不影响纯代码动画与 48 kHz 原创配乐复现。

### Frozen contract / 冻结规格

| Item | Value |
|---|---|
| Duration / 时长 | `30.000 s` · `24 fps` · `f1..f720` |
| Act boundary / 两幕交接 | Act 1 `f1..f360` → Act 2 `f361..f720` |
| Frame / 画幅 | `1920×1080` · 16:9 |
| Engine / 引擎 | Blender 4.3+ · Cycles · OptiX GPU |
| Sampling / 采样 | 64 spp · adaptive min 24 · threshold `0.01` · OIDN |
| Color / 色彩 | AgX · `AgX - Medium High Contrast` · exposure `+0.08` |
| Animation / 驱动 | 对象关键帧 + 纯 FK 欧拉角 + Shader `Value`；无 Python Driver、无 `STRETCH_TO` |
| Audio / 音频 | `48,000 Hz` · 16-bit PCM · stereo · 1,440,000 sample frames |

---

## 3. Seven-Shot Storyboard / 七镜头故事板

| # | Shot / 镜头 | Frames / 帧范围 | Time / 时间 | Story &amp; Motion / 剧情与动作 |
|---:|---|---:|---:|---|
| 1 | **Crisis Tower** | `1..96` | 0.000–4.000 s | 低机位仰望 3.4 倍高树与空卡槽，1% 红血狂闪；团子发现金勾、冲刺抱起 |
| 2 | **Jump and Bonk** | `97..216` | 4.000–9.000 s | 扛勾狂奔、深蹲起跳仍差 40 cm、摔扁扣成金帽；动作喜剧第一次爆点 |
| 3 | **Whale Rescue** | `217..360` | 9.000–15.000 s | 礼盒炸盖、蓝鲸 360° 翻滚、12/22 思考摇尾、俯冲拍 RESET、飙绿击掌 |
| 4 | **Mount and Soar** | `361..468` | 15.000–19.500 s | 宽背下沉邀请、团子抱勾跃上鲸背、压弯回弹、波浪骑乘与螺旋爬升 |
| 5 | **Apex Click** | `469..556` | 19.500–23.167 s | 高空冲刺；`f520..f527` 的 0.3 s 屏息；`f528` 金勾入槽、星尘冲击波 |
| 6 | **Happy Cry Hug** | `557..636` | 23.167–26.500 s | `STEP 5 PRO` 晶体升空、金勾弹回怀中、喜极而泣、蓝鲸贴脸庆祝 |
| 7 | **Merry Finale** | `637..720` | 26.500–30.000 s | 大摇臂严格单调拉远，收进壁炉、雪窗、树、晶体、双主角与完整标题 |

**Eight storyboard checkpoints / 八帧验收点**：`48 / 158 / 190 / 314 / 436 / 528 / 594 / 700`，分别覆盖危机、跳差、金帽、RESET、骑鲸、入槽、喜极而泣与终幕。

---

## 4. Three Aesthetic Rebuilds / 三大美学重塑

### 4.1 · 450-branch couture Christmas tree / 450 束松针高定树

- 12 层树冠、150 根主枝、每枝 3 组体积松针簇，合计 **450 束松针**；整棵树约 **63k 顶点**。
- 深 / 中 / 尖三层松针材质，配合真实木枝、绒面树裙、不规则雪帽、5.5 圈香槟金灯串与 68 颗挂饰。
- 松针尖端受冻结轮廓约束，既不穿出安全包络，也不被简化成纸片或圆锥；树顶卡槽与 final crown 保持精确空间关系。

### 4.2 · One-piece streamlined chubby whale / 一体化流线大肥鱼

- 圆额头、宽软背、低腰尾柄与微上翘尾梢共用一条 **C1 连续母剖面**；躯干与尾柄在函数值和导数上连续，消除旧版“高背顶插圆柱”的接缝。
- 钴蓝与奶白腹部通过共享 rig-local 色场混合，不额外鼓包；96×96 主体环段保证骑乘与翻滚时的曲面质量。
- 加宽软背坐垫、落座真实下沉 1.5 cm 再回弹；团子逐帧跟随实测坐垫，骑行间隙由独立审计验证。

### 4.3 · Compression, wave and riding / 压弯波浪骑乘

- 起跳压缩、惨摔压扁、落座下沉与回弹使用明确节拍；飞行段以身体缩放、尾部相位和路径曲率形成连续波浪。
- 团子不是“贴在一个飞行道具上”，而是跟随鲸背高度、偏航与压缩逐帧求解，形成真实的骑乘惯性。
- `f520..f527` 抽离音乐、微收灯光，把最后几厘米放大为全片最强屏息；`f528` 立即释放光、声与星尘。

---

## 5. Cinematic Finish / 电影化收尾

**Compositor 暖光柔晕 + 轻量暗角**

```text
Render Layers → FOG_GLOW (HIGH, threshold 1.35, size 7, mix −0.72)
              → Ellipse Mask 0.88 × 0.88 → Relative Blur 0.28
              → Multiply 0.10 → Composite（保留 AgX）
```

**撞击微震 / Impact micro-shake**：`RESET_Slap`（`f312..f317`）与 `Crown_Click_Stardust`（`f528..f534`）使用局部 right/up 轴上的指数衰减位移与旋转；撞击前后 6 帧平滑关闭呼吸，Shot 7 终幕保持稳定。所有微震烘焙为关键帧，不依赖运行时 Driver。

---

## 6. Sound &amp; Subtitles / 声音与双语字幕

### Zero-dependency score / 零依赖原声配乐

`src/make_soundtrack.py` 仅使用 Python 标准库，生成 **30.000 s / 48 kHz / 16-bit PCM / 双声道**原创配乐与 Foley。所有音效从 `film_spec.beat_time()` 取时，与画面共用唯一时间源；包含冲刺脚步、BOING、BONK、礼盒 POP、摇尾、俯冲、RESET、骑乘上升、屏息心跳、入槽 DING 与圣诞终曲。

### Optional StepAudio-2.5-TTS / 可选英文配音

`tools/build_v24_tts_and_subs.py` 使用 `stepaudio-2.5-tts` 为 5 句英文对白配音（`lively-girl` / `vibrant-youth`），按 24 fps 剧情节拍对齐，完成静音修剪、轻微微调音高、RMS 归一化、对白期间约 −5.5 dB 音乐 ducking、软限幅与 5 ms 首尾淡出。

**密钥约定 / Credential contract**：公开复现时由用户自行配置环境变量 `STEPFUN_API_KEY`，绝不把密钥写入仓库、文档或命令历史。TTS 是可选联网步骤；未配置密钥时跳过，直接使用纯 Python 生成的 `output/stepfun_christmas_v2_30s.wav`。

### Bilingual subtitles / 双语字幕

- `output/stepfun_christmas_v24_subs.ass`：5 组 EN + ZH ASS 字幕，中文暖白、英文冰白，带描边、淡入淡出与说话人标记。
- `tools/render_v24_sub_pngs.py`：可选生成 1920×1080 透明 RGBA 字幕 PNG 与时间清单，用于需要烧录字幕的发行版。
- TTS 工具需要 NumPy 与 FFmpeg；字幕 PNG 工具需要 Pillow。它们都不影响前面的零依赖配乐路径。

> **Portability note / 移植提示**：当前制作快照中的 TTS 与字幕工具仍保留机器专用路径和旧凭据发现逻辑；接入公开仓库时必须改为只读 `STEPFUN_API_KEY` 且全部使用相对路径。未完成该移植前，请跳过可选 TTS/PNG 步骤，不要发布未脱敏快照。

---

## 7. Reproduce / 纯相对路径复现

以下命令均在 `animation-test/projects/stepfun-christmas-v2-step5/` 下执行。

### 7.1 Build, score and audit / 总装、配乐与审计

```bash
python3 -m py_compile src/*.py tools/*.py

blender -b --factory-startup -P src/build_film.py
python3 src/make_soundtrack.py

blender -b --factory-startup -P tools/contact_audit.py -- \
  --blend stepfun_christmas_v2_short.blend \
  --report output/audit_report.json

python3 src/render_film.py --mode preview-cpu
```

审计报告必须满足 `summary.fail == 0` 才能进入正式渲染。最近已落盘报告为 **754 PASS / 0 FAIL / 4 WARN**（`V23-AUDIT-05`）；它证明当前制作快照的边界门禁有效，但 **v2.4 发布前必须用当前 `.blend` 重跑审计**，不能用旧报告替代新验收。

### 7.2 Optional English voices &amp; subtitles / 可选英文配音与字幕

```bash
# 只在当前 shell 配置；不要写入仓库
export STEPFUN_API_KEY="replace-with-your-key"
python3 tools/build_v24_tts_and_subs.py

# 可选：需要 Pillow 与可用字体
python3 tools/render_v24_sub_pngs.py
```

若使用尚未完成环境变量移植的制作快照，请跳过本节，继续使用零依赖配乐。

### 7.3 GPU render, frame gate, mux and QA / GPU 渲染与发布

```bash
blender -b stepfun_christmas_v2_short.blend -P src/render_film.py -- \
  --backend optix --start 1 --end 720 --samples 64 --outdir ./frames

python3 tools/distributed_render_mux.py check \
  --frames-dir frames --start 1 --end 720 --min-bytes 50000

# 有 TTS 时使用 v2.4 混音；无 TTS 时改用 output/stepfun_christmas_v2_30s.wav
python3 tools/distributed_render_mux.py mux \
  --frames-dir frames \
  --audio output/stepfun_christmas_v24_tts_30s.wav \
  --out output/stepfun_christmas_v2_1080p.mp4 --fps 24

python3 tools/distributed_render_mux.py qa-sheet \
  --frames-dir frames --out output/final_1080p_qa_sheet.png
```

发布前人工复核完整 MP4：连续性、曝光、文字可读性、音画同步、字幕安全区与首尾静音。最终预览复制到仓库统一入口 `demos/stepfun-christmas-v2-step5-preview.mp4`，QA 拼图复制为 `demos/stepfun-christmas-v2-step5-qa.png`。

---

## 8. Key Files / 关键文件

| Relative path | Role |
|---|---|
| `src/film_spec.py` | 冻结时间、空间、角色、道具、镜头与渲染契约 |
| `src/mod_step_duo.py` | 双主角、12+8 FK、表情、连续鲸鱼曲面与骑乘坐垫 |
| `src/mod_step_stage.py` | 450 束松针高定树、RESET、金勾、晶体、星尘与标题 |
| `src/acting_act1.py` / `src/acting_act2.py` | 两幕表演、骑乘波浪与 `f360 → f361` 交接 |
| `src/build_film.py` | 总装、灯光、7 机位、Compositor 与撞击微震 |
| `src/render_film.py` | CPU 故事板、GPU 渲染入口与脚本生成 |
| `src/make_soundtrack.py` | 纯 Python 标准库原创配乐与 Foley |
| `tools/contact_audit.py` | DeepSeek 独立边界审计器 |
| `tools/distributed_render_mux.py` | 帧检查、音视频合成与 QA 拼图 |
| `tools/build_v24_tts_and_subs.py` | 可选 StepAudio 英文配音、混音与双语 ASS |
| `output/audit_report.json` | 独立审计事实来源；发布前必须重新生成 |
