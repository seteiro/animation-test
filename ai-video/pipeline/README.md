# AI Video Cinema Pipeline (`ai-video/pipeline/`)

**Midjourney v8.2（可见真实浏览器防风控自动化） → Kling 3.0 Omni（首尾帧变天 / 单镜静→爆） → Blender 4.3+ 两段式光学辉光（Fog Glow + 宽银幕光丝 + 冲击震动 + 过曝白闪） → 程序化重低音/剑鸣音效 → 自动防卡死 QA**

## 脚本清单 / Scripts

| 文件 | 作用 |
|---|---|
| [`mj_gen.py`](mj_gen.py) | 可见真实浏览器 Midjourney 自动化（逐字原样透传校验、单并发文件锁、15–30s 持久化随机冷却、4s 低频 DOM 轮询、断点续跑、异常自动暂停） |
| [`video_gen.py`](video_gen.py) | 多通道 AI 生视频统一 CLI（Kling 3.0 Omni 首尾帧变天、MiniMax H3、Gemini Omni 1.2 Flash 多轮改片、Seedance），内置轮询 TLS 瞬断重试与环境变量凭据读取 |
| [`sfx_master.py`](sfx_master.py) | 零依赖程序化电影音效合成器（Sub-Boom 重低音、推气 Riser、金属剑鸣、星尘风铃 + 软拐点限幅） |
| [`blender_post_pipeline.py`](blender_post_pipeline.py) | Blender 4.3+ 两段式后期管线：VSE 阻尼震动/白闪 → CPU Compositor `FOG_GLOW` 辉光 + 横向宽银幕光丝 + 电影 S 曲线 → 叠加锐利未泛光水印字幕与立体声音轨 |
| [`qa_audit.py`](qa_audit.py) | 自动音画帧漂移、0 黑帧、0 静帧卡顿检测 + 亮度/反差/高光占比统计与 1:1 帧导出 |

## 快速上手 / Quick Start

```bash
# 1. Midjourney 可见浏览器自检与批量生图
python3 ai-video/pipeline/mj_gen.py --health
python3 ai-video/pipeline/mj_gen.py --batch-file batch.json --out-dir ./stills

# 2. Kling 3.0 Omni 首尾帧单镜变天
export KODO_API_KEY="your_api_key"
python3 ai-video/pipeline/video_gen.py \
  --provider kodo --model kling-3.0-omni --seconds 5 --aspect-ratio 16:9 --resolution 1080p \
  --first-frame ./stills/day.jpg --last-frame ./stills/blood_eclipse.jpg \
  --prompt "..." --out ./clips/shot01.mp4

# 3. 叠加重低音与剑鸣音效
python3 ai-video/pipeline/sfx_master.py --in bgm.wav --out master_sfx.wav --events sfx_events.json

# 4. Blender 两段式光学辉光 + 冲击震动出片
blender -b --python ai-video/pipeline/blender_post_pipeline.py -- --config timeline.json

# 5. 自动防卡死 / 高光 QA 验收
blender -b --python ai-video/pipeline/qa_audit.py -- --video final_1080p.mp4 --out-dir qa_proofs
```
