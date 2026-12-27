# AI Anime Cinema Pipeline

**Midjourney v8.2（可见真实浏览器防风控自动化） → Kling 3.0 Omni（首尾帧变天 / 单镜静→爆动态） → Blender 4.3+ 两段式光学辉光（Fog Glow + 宽银幕光丝 + 冲击震动 + 过曝白闪） → 程序化重低音/剑鸣音效合成 → 自动防卡死/防黑帧 QA 质检**

一套面向 Agent 与创作者的端到端 3D 风格化动漫概念短片制作管线（本仓库以《龙族》上杉绘梨衣个人向概念短片为完整实战范例）。

![Showcase](docs/showcase_erii_v10.jpg)

---

## 核心特性 / Highlights

1. **低风控可见浏览器 Midjourney 自动化（[`scripts/mj_gen.py`](scripts/mj_gen.py)）**
   - 直接复用可见持久化浏览器登录态（无头禁用、零 Cookie 抓取、零私接口逆向）；
   - **Prompt 逐字符原样透传校验**（`input.value === prompt` 核对通过才提交，绝不篡改 `--ar` / `--hd` / `--raw` / `--p` / `--iw` / `--v` 参数）；
   - **严格单并发文件锁 + 15–30s 持久化随机冷却 + 4s 低频 DOM 轮询（零刷新页面）** + 断点续跑（`checkpoint.json`）；
   - 遇到人机验证 / 登录失效 / 额度异常立即暂停并提示人工介入，绝不死循环重试。
2. **多通道统一 AI 生视频 CLI（[`scripts/video_gen.py`](scripts/video_gen.py)）**
   - 统一支持 **Kling 3.0 Omni**（原生 `--first-frame` + `--last-frame` 首尾帧单镜大变天，如「晴空黑龙 → 血红末日咆哮」）、**MiniMax H3**、**Gemini Omni 1.2 Flash**（支持 `--previous-id` 多轮原地改片）、**Seedance**；
   - 内置轮询阶段 TLS/网络瞬断自动重试容错；
   - 凭据仅从环境变量或本地 `chmod 600` 配置文件读取，代码中零硬编码密钥。
3. **两段式 Blender 光学辉光与冲击后期管线（[`scripts/blender_post_pipeline.py`](scripts/blender_post_pipeline.py)）**
   - **Pass 1（VSE 动感剪辑）**：阻尼镜头震动（Camera Shake）+ 爆发瞬间推镜抽打（Zoom Punch）+ 100% 过曝白炽闪光；
   - **Pass 2a（CPU 合成器光学级联）**：强制 `compositor_device = 'CPU'` 规避无头黑帧，叠加电影 S 曲线（Lift/Gamma/Gain）、**光学 `FOG_GLOW` 辉光** 与 **横向变形宽银幕光丝 `STREAKS`**；
   - **Pass 2b（锐利层叠与合流）**：在辉光之后再叠加未受光晕污染的水印、极简宋体字幕与立体声母带。
4. **零依赖程序化电影音效合成（[`scripts/sfx_master.py`](scripts/sfx_master.py)）**
   - 纯 Python 标准库在指定爆点毫秒级叠入 Sub-Boom 重低音冲击、推气风声 Riser、金属拔刀剑鸣、星尘消散风铃与软拐点限幅器。
5. **自动防卡死/防黑帧 + 高光指标质检（[`scripts/qa_audit.py`](scripts/qa_audit.py)）**
   - 校验音画帧数零漂移、0 中途黑帧、0 静帧卡顿窗口，并统计平均亮度、画内反差、高光占比与帧间动态幅度。

---

## 管线架构 / Pipeline Overview

```mermaid
flowchart LR
    A["1. Midjourney v8.2<br/>mj_gen.py (可见浏览器+单并发冷却)"] --> B["2. 1:1 选图与锁脸/首尾帧对齐"]
    B --> C["3. Kling 3.0 Omni / MiniMax H3<br/>video_gen.py (单镜静→爆 / 首尾帧变天)"]
    C --> D["4. 程序化重低音与剑鸣音效<br/>sfx_master.py"]
    D --> E["5. Blender 两段式辉光+震动后期<br/>blender_post_pipeline.py"]
    E --> F["6. 自动防卡死与高光 QA<br/>qa_audit.py"]
```

---

## 快速上手 / Quick Start

### 环境要求
- Python 3.9+（仅需 `Pillow`、`numpy`）
- Blender 4.3+（用于 VSE 剪辑与 CPU 合成器光学辉光渲染）
- 如需使用 `mj_gen.py` 自动驱动可见浏览器：安装 [Orca](https://orca.so) 并在其内置浏览器中手动登录 `https://www.midjourney.com/imagine`

### 1. Midjourney 3K 静帧生成（可见浏览器防风控模式）
```bash
# 仅自检浏览器登录态（不消耗额度）
python3 scripts/mj_gen.py --health

# 单条原样透传生成（自动下载 4 张高清原图）
python3 scripts/mj_gen.py \
  --prompt "cinematic Japanese semi-realistic 3D CG film still ... --ar 16:9 --hd --raw --v 8.2" \
  --out-dir ./stills/shot01 --prefix shot01

# 批量生成（内置 15-30s 随机冷却 + checkpoint.json 断点续跑）
python3 scripts/mj_gen.py --batch-file batch.json --out-dir ./stills --max-batch 8
```

### 2. AI 视频生成（首帧 / 首尾帧单镜变天）
```bash
export KODO_API_KEY="your_api_key_here"       # 或设置 AISTUDIO_API_KEY / OPENROUTER_API_KEY

# 单镜首尾帧变天示例（晴空黑龙 -> 血红末日咆哮）
python3 scripts/video_gen.py \
  --provider kodo --model kling-3.0-omni --seconds 5 --aspect-ratio 16:9 --resolution 1080p \
  --first-frame ./stills/day_dragon.jpg \
  --last-frame  ./stills/blood_dragon.jpg \
  --prompt "Breathtaking continuous single-shot apocalyptic sky transformation..." \
  --out ./clips/shot01_skyshift.mp4
```

### 3. 叠加重低音与剑鸣音效
```bash
python3 scripts/sfx_master.py \
  --in ./audio/bgm_stereo_44k.wav \
  --out ./audio/master_sfx.wav \
  --events ./examples/sfx_events.json
```

### 4. Blender 两段式光学辉光 + 震动后期出片
```bash
blender -b --python scripts/blender_post_pipeline.py -- --config timeline.json
```

### 5. 自动防卡死 / 防黑帧 / 亮度反差质检
```bash
blender -b --python scripts/qa_audit.py -- \
  --video ./output/final_1080p.mp4 \
  --out-dir ./qa_proofs \
  --proof-frames 100,198,516,876
```

---

## 目录结构 / Repository Structure

- `scripts/mj_gen.py` — Midjourney 可见浏览器防风控自动化 CLI
- `scripts/video_gen.py` — 多通道 AI 生视频统一 CLI（Kling 3.0 Omni / MiniMax H3 / Gemini Omni 1.2）
- `scripts/sfx_master.py` — 程序化电影级 Sub-Boom / 剑鸣 / 星尘风铃音效合成器
- `scripts/blender_post_pipeline.py` — Blender 4.3+ 两段式 VSE + CPU Compositor 光学辉光后期脚本
- `scripts/qa_audit.py` — 自动防黑帧、防卡顿、音画同步与高光指标质检脚本
- `examples/erii_dragonraja_prompts.json` — 《龙族》上杉绘梨衣概念短片完整分镜提示词与音效事件示例
- `skill/SKILL.md` — 可直接放入 `.agents/skills/` 供 AI Coding Agent 调用的 Skill 规范文档

---

## 致谢 / Inspiration & Credits

- 资深龙族粉丝用爱发电，为上杉绘梨衣补上一场没来得及办完的婚礼。
- 视觉与分镜节奏灵感来自 B 站 UP 主 **@小王不AI干正事** 的作品以及视频中关于《龙族》的弹幕。
- 示例成片免版权音乐：`Lost Sky - Dreams pt. II (feat. Sara Skinner) [NCS Release]`（NoCopyrightSounds）。

## License

MIT License — see [LICENSE](LICENSE).
