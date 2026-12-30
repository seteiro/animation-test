---
name: ai-video-workflow
description: End-to-end AI video generation workflow for 3D-stylized anime/cinematic multi-shot shorts with native audio. Integrates Nano Banana (image-generator) reference stills + MiniMax-H3 (via OpenKodo) + Gemini Omni 1.2 Flash (via Google AI Studio Interactions API) + Kling 3.0 Omni & Seedance 2.6/2.0.
---

# AI 视频多镜头原生音画工作流（`ai-video-workflow`）

本工作流面向**电影级 3D 动漫 / 写实风格多镜头短片**，双主力引擎（**MiniMax-H3** + **Gemini Omni 1.2 Flash**）均已端到端实测跑通，采用「**参考图锁画风与角色（Stage 1） → 多镜头原生音画视频直出 / 多轮对话精修（Stage 2） → 抽卡验收与可选音画精修（Stage 3）**」三段式管线。

---

## 1. 实测可用后端与双主力矩阵（2026-12-27 实测全绿）

| 模型 / 家族 | 推荐渠道 | API Model ID | 实测出片 & 规格 | 核心强项 | 当前状态 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Gemini Omni 1.2 Flash（双主力 A）** | **Google AI Studio** (`AISTUDIO_API_KEY` / `~/.config/aistudio_api_key`) | `gemini-omni-1.2-flash` | **12–33 秒极速出片！** 实测 `1280×720 @ 24fps` + `48kHz` 原生音频，支持首帧锁画与 `--previous-id` 多轮改片 | **极速迭代 + 静默/大气开场与情感特写高保真锁脸** | **✅ 已端到端实测跑通** |
| **MiniMax-H3 V2（双主力 B）** | **官方 MiniMax V2 (`--provider minimax`, `MINIMAX_API_KEY`)** | `MiniMax-H3` | 约 `130s` 出片，原生 `768P (1344×768)` / `2K (2560×1440)` @ `24fps` + `32kHz` 立体声，支持 `first_frame` / `last_frame` | **刀剑动作、废墟纵跃、巨型光翼与体积火焰 + 稳健 3D 空间防穿模** | **✅ 已端到端实测跑通** |
| **Midjourney v8.2（定妆生图）** | 可见真实浏览器自动化 (`mj_gen.py`) | `--ar 16:9 --hd --raw --v 8.2` | 逐字原样透传、15–30s 随机冷却防风控、自动落盘 `<prefix>_meta.json` + 追加台账 | **电影级 3D 动漫写实光影首帧 + 参数全量可追溯** | **✅ 已端到端实测跑通** |
| **Kling 3.0 Omni / 3.0** | OpenKodo (`kodo`) | `kling-3.0-omni` / `kling-3.0` | `720p/1080p`、`5–15s` + 原生音效 | 强动作编排与角色锁 | **✅ 同 OpenKodo 通道可用** |
| **Seedance 2.6 / Hailuo-3 2K** | OpenRouter | `bytedance/seedance-2.6` / `minimax/hailuo-3` | `2K`（Hailuo-3）/ 最长 `30s`（Seedance 2.6） | 超长镜 / 2K 备用 | **✅ 路由校验通过** |
| **Nano Banana 3（参考图生成）** | 内置 `image-generator` 或 Google AI Studio | `gemini-nano-banana-3` | 高精 16:9 3D 渲染风定妆参考图 | 先锁角色五官、3D 次表面散射皮肤与冷暖双色布光 | **✅ 已验证可用** |

> **安全铁律**：严禁在代码、SKILL、日志或聊天中硬编码或打印任何 API Key。`video_gen.py` 运行时自动读取 `~/.config/aistudio_api_key`（`chmod 600`）与 `~/.config/magpie/providers.json`。

---

## 2. 双主力协同打法（为什么同时配 Gemini Omni + MiniMax H3 特别强？）

1. **快速打样 & 多轮改片 → 用 `Gemini Omni 1.2 Flash`（`--provider aistudio`）**
   - 只要 **12～18 秒**就出一条 720p 带 48kHz 音频的样片，抽卡试分镜节奏几乎零等待；
   - 如果镜头大体满意但某个细节不对（比如“把苹果上的绿叶去掉”“镜头推近一点”“把右边的炉火调更暖”），直接传 `--previous-id <上次的interaction_id>` **原地微调或续写**，不用推翻重来！
2. **高质感定稿 & 强物理细节 → 用 `MiniMax-H3`（`--provider kodo`）**
   - 流体水珠、3D PBR 质感、立体声环境音表现极稳，且走 OpenKodo 订阅钱包成本友好；
   - 适合在分镜和参考图定型后，跑最终成片或作为同题 A/B 抽卡对照。

---

## 3. 标准 3 步出片命令（直接调用 `video_gen.py`）

### Step 1：先出“3D 定调参考图”
优先用内置 `image-generator`（Nano Banana）生成 1～2 张带**3D PBR + 皮肤次表面散射 + 冷暖双色光**的 16:9 参考图（切忌直接喂扁平 2D 立绘）。

### Step 2：调用统一 CLI 生成视频

```bash
# 通道 A：Gemini Omni 1.2 Flash（Google AI Studio Interactions API，极速出片 + 支持多轮改片）
/usr/bin/python3 scripts/video_gen.py \
  --provider aistudio \
  --model gemini-omni-1.2-flash \
  --seconds 10 \
  --resolution 720p \
  --aspect-ratio 16:9 \
  --ref-image /path/to/ref_char.png \
  --prompt "3镜头分镜提示词..." \
  --out /private/tmp/out_omni.mp4

# 通道 A 进阶：基于上一次 interaction id 多轮对话修改/续写（不用重头生成！）
/usr/bin/python3 scripts/video_gen.py \
  --provider aistudio \
  --previous-id v1_xxxx \
  --prompt "保持画面和人物不变，去掉苹果顶部的绿叶，让咬苹果的咔嚓声更清脆" \
  --out /private/tmp/out_omni_v2.mp4

# 通道 B：MiniMax-H3（OpenKodo，默认带 32kHz 立体声原生音频）
/usr/bin/python3 scripts/video_gen.py \
  --provider kodo \
  --model MiniMax-H3 \
  --seconds 10 \
  --resolution 768p \
  --aspect-ratio 16:9 \
  --ref-image /path/to/ref_char.png \
  --prompt "镜头1(0-2s)... @Image1 ... 镜头2(2-5s)... 镜头3(5-10s)..." \
  --out /private/tmp/out_h3.mp4
```

### Step 3：逐帧质检与声音精修
1. 出片后用 `read_file` 直接看视频，重点检查：遮挡重现是否凭空多出物体（如树叶/手指）、跨镜头切镜脸部与服饰是否漂移、动作瞬态（咬合/脚步）是否与音频对齐。
2. 单条 10 秒视频建议控制在 **2～3 个镜头**（局部悬念 → 侧面中景 → 特写微表情），避免硬塞 5 个以上镜头。
3. 追求发平台爆款观感时，可在提示词里只保留纯拟音和环境音，后期再叠加踩点 BGM。
