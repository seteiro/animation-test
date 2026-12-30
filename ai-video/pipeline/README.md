# AI Video Cinema Pipeline (`ai-video/pipeline/`)

**Midjourney v8.2（可见真实浏览器防风控自动化 + 参数自动落盘） → 官方 MiniMax-H3 V2（768P/2K） / Gemini Omni 1.2 Flash / Kling 3.0 Omni → Blender 4.3+ 三通道光学辉光（阴天冷灰校准 + Fog Glow + 宽银幕光丝 + 冲击震动 + 光学白闪） → 程序化重低音/剑鸣/龙炎/光翼音效 → 自动防卡死 QA**

## 脚本清单 / Scripts

| 文件 | 作用 |
|---|---|
| [`mj_gen.py`](mj_gen.py) | 可见真实浏览器 Midjourney 自动化（逐字原样透传校验、单并发文件锁、15–30s 持久化随机冷却、4s 低频 DOM 轮询、断点续跑、自动保存 `<prefix>_meta.json` + 追加台账 `mj_asset_registry.jsonl`） |
| [`video_gen.py`](video_gen.py) | 多通道 AI 生视频统一 CLI（官方 MiniMax V2 `MiniMax-H3` `768P/2K`、Google AI Studio `gemini-omni-1.2-flash`、Kling 3.0 Omni、Seedance），支持 `first_frame` / `last_frame` / `reference_image` 与环境变量凭据读取 |
| [`sfx_master.py`](sfx_master.py) | 零依赖程序化电影音效合成器（Sub-Boom 重低音、推气 Riser、金属剑鸣、星尘风铃 + 软拐点限幅） |
| [`blender_post_pipeline.py`](blender_post_pipeline.py) | Blender 4.3+ 两段式/三通道后期管线：VSE 阻尼震动/白闪 → CPU Compositor `FOG_GLOW` 辉光 + 横向宽银幕光丝 + 电影色调校准 → 叠加锐利未泛光水印字幕与立体声音轨 |
| [`qa_audit.py`](qa_audit.py) | 自动音画帧漂移、0 黑帧、0 静帧卡顿检测 + 亮度/反差/高光占比统计与 1:1 帧导出 |

## 快速上手 / Quick Start

```bash
# 1. Midjourney 可见浏览器自检与批量生图（自动落盘 prompt 与全部 -- 参数）
python3 ai-video/pipeline/mj_gen.py --health
python3 ai-video/pipeline/mj_gen.py --batch-file batch.json --out-dir ./stills

# 2A. 官方 MiniMax-H3 V2（768P 主力 / 2K 峰值镜，强 3D 空间物理与体积火焰/刀剑）
export MINIMAX_API_KEY="your_minimax_api_key"
python3 ai-video/pipeline/video_gen.py \
  --provider minimax --model MiniMax-H3 --resolution 768P --seconds 5 --audio \
  --first-frame ./stills/shot05.jpg --prompt "..." --out ./clips/shot05.mp4

# 2B. Google AI Studio · Gemini Omni 1.2 Flash（极速锁首帧大气开场/静默特写）
export AISTUDIO_API_KEY="your_aistudio_api_key"
python3 ai-video/pipeline/video_gen.py \
  --provider aistudio --model gemini-omni-1.2-flash --seconds 5 \
  --first-frame ./stills/shot01.jpg --prompt "..." --out ./clips/shot01.mp4

# 3. 叠加重低音与电影音效
python3 ai-video/pipeline/sfx_master.py --in bgm.wav --out master_sfx.wav --events sfx_events.json

# 4. Blender 光学辉光 + 冲击震动出片
blender -b --python ai-video/pipeline/blender_post_pipeline.py -- --config timeline.json

# 5. 自动防卡死 / 高光 QA 验收
blender -b --python ai-video/pipeline/qa_audit.py -- --video final_1080p.mp4 --out-dir qa_proofs
```
