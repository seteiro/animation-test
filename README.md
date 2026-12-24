# animation-test 🎬🐙🎄

> **《圣诞小红章鱼的礼物工坊》— 100% Pure-Code 30s Pixar-Style 3D Christmas Short (Blender 4.3 Cycles OptiX) + Reusable Multi-Agent Animation Skill**  
> 致敬 `@Ronny_MiniMax` 圣诞礼物预告与 `@Shijie_MiniMax` / `@YeYu_Yours` 2026 MiniMax 圣诞小红章鱼徽章。全部 3D 建模、绑定、材质、动画、6 机位运镜、物理接触审计与 30 秒立体声配乐均由 **MiniMax-M4（最高推理档位 MAX）** 多代理并行纯代码完成，零外部 3D 模型、零外部音频。

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Blender 4.3+](https://img.shields.io/badge/Blender-4.3%2B%20Cycles%20OptiX-orange.svg)](https://www.blender.org/)
[![Contact Audit](https://img.shields.io/badge/Contact%20Audit-68%20PASS%20%2F%200%20FAIL-brightgreen.svg)](projects/red-octopus-christmas-m4/output/audit_report_red_octopus.json)

---

## 🌟 成片预览 / Final 1080p Render Preview

![Final 1080p OptiX 8-Frame QA Sheet](demos/red-octopus-christmas-m4-qa.png)

- **🎬 精简预览视频 (720p MP4 · 6.1 MB)**：[`demos/red-octopus-christmas-m4-preview.mp4`](demos/red-octopus-christmas-m4-preview.mp4)
- **📂 完整源码与说明**：[`projects/red-octopus-christmas-m4/`](projects/red-octopus-christmas-m4/)
- **🧠 可复用多代理动画 Skill**：[`skills/blender-code-animation/SKILL.md`](skills/blender-code-animation/SKILL.md)

---

## ✨ 项目亮点 / Highlights

1. **Pop Mart 盲盒手办级 3D「圣诞小红章鱼」** (`src/mod_red_octopus.py`)
   - 纯 Blender Python 雕塑 + 19 根全 FK 骨骼 + 5 套程序化打包表情图集（原版奶油白眼眶星星眼 / 鼓腮 `> <` / 摔倒晕眼 `@ @` / 灵光一闪帽檐暖金四角星发光 / 璀璨金星大笑）；
   - 42/42 几何、可达性与防断节自测全 PASS；支持 `--hero red_octopus|maiyatang` 无损热切换主角。
2. **社区梗全满的高定圣诞舞台** (`src/mod_gifts_and_stage.py`)
   - `For MiniMax Subscribers` 烫金立式贺卡、中空可开合弹飞的 `Gift #1`、拉丝黑金 `RESET CARD (100% QUOTA)`、折射多面体 `M4` 水晶核心、`@Shijie_MiniMax` 原徽章绿金三金星雪花球（球内藏迷你小红章鱼）、`Gift #2 / #3` 叠放礼盒、互动桌面圣诞树与 3D 暖金 `Merry Christmas / Stay Tuned · MiniMax` 立体字。
3. **纯 Python 标准库 30 秒电影配乐 + Foley** (`src/make_soundtrack.py`)
   - 零外部音频文件，经独立乐谱核对 + Goertzel 100% 音准验收，逐帧对齐壁炉噼啪、盒盖弹簧 `BOING!`、灵光一闪 `DING!`、`f568` 屏息与 `f572` +52.4 dB 爆发的 *We Wish You a Merry Christmas* 终曲。
4. **全自动物理防穿模与构图审计** (`tools/contact_audit.py`)
   - 720 帧全网格扫描 + 6 机位 NDC 防裁切检测：**`68 PASS / 0 FAIL / 0 WARN`**。

---

## 🚀 快速复现 / Quickstart (Blender 4.3+)

```bash
git clone https://github.com/seteiro/animation-test.git
cd animation-test/projects/red-octopus-christmas-m4

# 1. 纯 CPU 重建完整 30 秒动画工程 (~45s)
blender -b --factory-startup -P src/build_film.py -- --hero red_octopus

# 2. 运行 68 项物理接触与 6 机位取景审计 (目标: 0 FAIL)
blender -b red_octopus_christmas_short.blend -P tools/contact_audit.py

# 3. 纯 Python 标准库合成 30.000s 48kHz 立体声电影配乐
python3 src/make_soundtrack.py

# 4. 纯 CPU 渲染 8 帧故事板快速验收
blender -b red_octopus_christmas_short.blend -P src/render_film.py -- --mode preview-cpu --out-prefix red_octopus

# 5. NVIDIA GPU (本地 RTX / Google Colab) 渲染全片 720 帧 1080p OptiX
blender -b red_octopus_christmas_short.blend -P output/render_colab_optix.py -- --start 1 --end 720 --outdir ./frames
```

---

## 🧠 安装多代理 Blender 3D 动画 Skill

把 [`skills/blender-code-animation/`](skills/blender-code-animation/) 复制到你的 Agent Skills 目录（如 `~/.agents/skills/`、`~/.claude/skills/` 或 `~/.gemini/config/skills/`），即可让多代理自动复刻这套 **契约冻结 → 角色/道具/配乐并行 → 目视门禁 → Act1/Act2 并行 → 0 FAIL 审计 → OptiX GPU 渲染** 完整流水线。

---

## 📄 License

[MIT](LICENSE)
