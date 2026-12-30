<h1 align="center">animation-test 🎬🐙🐳</h1>

<p align="center">
  <strong>Open-Source AI Animation &amp; Video Studio — Two Parallel Creative Tracks</strong><br>
  双轨并行开源 AI 动画与影像工作室：Track A「LLM + Blender / WebGL 纯代码 3D 动画」｜ Track B「AI 视频模型影视工作流」
</p>

<p align="center">
  Two parallel tracks inside <code>main</code> — pure-code 3D animation benchmarks alongside AI video cinema workflows, organized by creative themes (Sci-Fi Day 30, Dragon Raja, etc.).<br>
  一个持续生长的双轨开源作品库：在 <code>main</code> 内将「LLM + Blender 纯代码动画」与「视频生成模型工作流」平行并列，各自按主题系列独立沉淀。
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="#-track-a--llm--blender--webgl纯代码-3d-动画线"><img src="https://img.shields.io/badge/Track_A-LLM_%2B_Blender_3D-orange.svg" alt="Track A: LLM + Blender"></a>
  <a href="#-track-b--ai-video-cinema视频模型影视工作流线"><img src="https://img.shields.io/badge/Track_B-AI_Video_Cinema-e11d48.svg" alt="Track B: AI Video Cinema"></a>
  <a href="#-sci-fi-day-30-series--科幻-day-30-系列"><img src="https://img.shields.io/badge/Theme-Sci--Fi_Day_30_(05%2F30)-0ea5e9.svg" alt="Sci-Fi Day 30"></a>
  <a href="#-dragon-raja-series--龙族主题"><img src="https://img.shields.io/badge/Theme-Dragon_Raja_龙族-dc2626.svg" alt="Dragon Raja"></a>
</p>

---

# 🎬 Track B · AI Video Cinema（视频模型影视工作流线）

> 与 Track A（LLM + Blender 纯代码 3D 动画）完全平行，专注 **Midjourney v8.2 + Kling 3.0 Omni / MiniMax H3 / Gemini Omni 1.2 + Blender 两段式光学辉光/冲击后期 + 程序化音效 + 自动防卡死 QA** 的端到端 AI 视频影视管线。  
> 通用脚本见 [`ai-video/pipeline/`](ai-video/pipeline/)，Agent 技能见 [`skills/ai-video-workflow/`](skills/ai-video-workflow/)。

## 🐉 Dragon Raja Series / 龙族主题

| Project / 项目 | Film / 短片 | Model &amp; Workflow Stack / 模型与工作流 | Frozen Spec / 冻结规格 | Verification / 验收 | Preview / 预览 |
|---|---|---|---|---|---|
| **[dragon-raja/four-heroines](ai-video/dragon-raja/four-heroines/)** | **《龙族 · 四女主》纯血阴天废墟电影短片 v3**<br>*Dragon Raja · Four Heroines* | **Midjourney v8.2（参数自动落盘）+ 官方 MiniMax-H3 V2（768P 主力 + 2K 峰值）+ Gemini Omni 1.2 Flash 双引擎零浪费分工 + Blender 4.3 三通道冷灰校准/光学辉光后期** | **38 s · 1920×1080 · 24 fps**<br>诺诺 / 夏弥 / 零 / 绘梨衣四女主群像 · 现代日常穿搭 × 阴天废墟低饱和影调 · 夏弥碎石纵跃 90° 摩天楼深渊 · 零 × 雪白巨狼 0 穿模体积龙炎眼眸 · 天台满屏银白巨翼爆开 · 绘梨衣 2K 断桥熔金弧斩 | `audit_v3.py`（`912` 帧 · `0` 黑帧 · `0` 卡顿窗口）+ 镜头 5 空间锁定 0 穿模 1:1 复核 | [🎬 MP4](demos/dragonraja-four-heroines-preview.mp4) · [🖼️ QA](demos/dragonraja-four-heroines-qa.jpg) · [📂 Prompts &amp; Pipeline](ai-video/dragon-raja/four-heroines/) |
| **[dragon-raja/uesugi-erii](ai-video/dragon-raja/uesugi-erii/)** | **《龙族 · 上杉绘梨衣》个人向概念短片**<br>*Uesugi Erii · Starlight Wedding* | **Midjourney v8.2（可见浏览器防风控自动化）+ Kling 3.0 Omni（首尾帧变天 / 单镜静→爆）+ Blender 4.3 两段式光学辉光/震动后期** | **40 s · 1920×1080 · 24 fps**<br>单镜晴空→血红末日黑龙变天 · `8.25s` 斩云重爆 · 90° 极高空流金莲花 · 冰蓝晶刃撕开 30m 流金星河 · 星辰幻影路明非消散婚礼 · CPU `FOG_GLOW` + 横向宽银幕光丝 + 程序化 Sub-Boom/剑鸣音效 | `qa_audit.py`（`960` 帧 · `0` 黑帧 · `0` 卡顿 · `0.000s` 音画漂移）+ 关键帧 1:1 像素复核 | [🎬 MP4](demos/uesugi-erii-dragonraja-preview.mp4) · [🖼️ QA](demos/uesugi-erii-dragonraja-qa.jpg) · [📂 Prompts &amp; Pipeline](ai-video/dragon-raja/uesugi-erii/) |

![Dragon Raja Four Heroines — Pure Overcast Cinema v3 Showcase](demos/dragonraja-four-heroines-qa.jpg)

![Uesugi Erii — Dragon Raja AI Video Cinema Showcase](demos/uesugi-erii-dragonraja-qa.jpg)

---

# 🧩 Track A · LLM + Blender / WebGL（纯代码 3D 动画线）

## ⚡ The Kimi Flash Challenge (`#KimiFlash`) Special / Kimi 参赛特供

> **Special WebGL2 Contest Entry for [`@KimiProduct` The Kimi Flash Challenge (`#KimiFlash`)](https://x.com/KimiProduct/status/2135345140579590287)** — built with **Kimi K3.2 Flash**, 100% pure code, zero external 3D models, zero external textures, zero audio files, zero build step.  
> **为 Kimi K3.2 Flash 官方挑战赛（`#KimiFlash`）特别制作的纯代码实时 3D 参赛特供作品**，支持浏览器一键交互试玩。

| Project / 项目 | Experience / 作品 | Model &amp; Creative Stack / 模型与创作栈 | Frozen Spec / 冻结规格 | Verification / 验收 | Play &amp; Preview / 试玩与预览 |
|---|---|---|---|---|---|
| **[giverny-clair-de-lune-kimi](projects/giverny-clair-de-lune-kimi/)** | **《吉维尼 · 月光》**<br>*Giverny · Clair de Lune* | **Kimi K3.2 Flash** · 100% 纯代码 Three.js r170 + GLSL + Web Audio API（零外部模型/贴图/音频/构建步骤） | **实时 4× MSAA WebGL2 · 26 s 1080p 30fps 成片**<br>1280×1280 HalfFloat 真实平面镜面反射（Lengyel 斜裁）· 晨雾/正午/黄昏/月夜四时光影 · 368 串全 3D 立体紫藤 + 1,350 根立体垂柳枝 + 8,150 株草叶 + 75 只月夜萤火虫 · 实时合成德彪西《月光》毡音钢琴 | Playwright WebGL2 全景/特写 0 报错（`samples=4`, `glError=0`）+ 26 s 1080p 成片 0 黑帧/0 静帧/1:1 像素复核 | [🌐 Live Demo](https://seteiro.github.io/animation-test/projects/giverny-clair-de-lune-kimi/) · [🎬 MP4](demos/giverny-clair-de-lune-kimi-preview.mp4) · [🖼️ QA](demos/giverny-clair-de-lune-kimi-qa.png) |

![Giverny Clair de Lune — Kimi K3.2 Flash 4-Mood QA](demos/giverny-clair-de-lune-kimi-qa.png)

---

## 🚀 Sci-Fi Day 30 Series / 科幻 Day 30 系列

**30-Day Pure-Code Sci-Fi Cinema Challenge · 30 天纯代码硬核科幻短片计划（当前进度：`Day 05 / 30`）**  
每天（每期）用纯代码 + Blender Cycles / Unreal Engine 5.8.4 Path Tracer 打造一部经典科幻名场面短片，持续更新至 Day 30。

| Day | Project / 项目 | Film / 短片 | Model &amp; Creative Stack / 模型与创作栈 | Frozen Spec / 冻结规格 | Verification / 验收 | Preview / 预览 |
|---|---|---|---|---|---|---|
| **Day 01** | **[red-coast-base-astra](projects/red-coast-base-astra/)** | **《三体 · 红岸基地》（1971）**<br>*Red Coast Base · 1971* | **Astra (MAX)** · 4 路并发纯代码建模 + 3 轮可视化闭环 QA | **12 s · 1920×1080 · 24 fps**<br>Blender 4.3 Cycles OptiX (48 SPP) · 28m 巨型抛物面天线 34°→56° 俯仰 + f172 太阳增益高能微波冲天点火 · 1971 做旧红砖地堡 · 324 棵覆雪青松 · 48 kHz 原声 | 5 机位 QA 审片（`qa_report.json`）+ 3 轮视觉做旧迭代 + 4K 壁纸复核 | [🎬 MP4](demos/red-coast-base-astra-preview.mp4) · [🖼️ QA](demos/red-coast-base-astra-qa.png) |
| **Day 02** | **[doomsday-droplet-v3-astra](projects/doomsday-droplet-v3-astra/)** | **《三体 · 末日之战：木星舰队与水滴》V3**<br>*The Doomsday Battle · 2205* | **Astra (MAX)** · 多代理工程 + NASA 3D Resources + OpenVDB + SpaceshipGenerator | **48 s · 1920×804 (2.39:1) · 24 fps**<br>Blender 4.3 Cycles OptiX (96 SPP) · 8 舰级木星联合舰队 · 绝对镜面水滴 · 48 激光跳弹 + 0.62s 真空死寂 · 50 艘破碎舰体 + 864 残骸 + 30 组 OpenVDB 爆炸火云 · `-15.0 LUFS` 原声 | `film_48s_v3_qa.json`（`1,152` 帧 · `0` 解码错误 · `0` 黑帧 · `-1.7 dBTP`）+ 全片 24 格故事板终审 | [🎬 MP4](demos/doomsday-droplet-v3-astra-preview.mp4) · [🖼️ QA](demos/doomsday-droplet-v3-astra-qa.png) |
| **Day 03** | **[dune-arrakis-v3-astra](projects/dune-arrakis-v3-astra/)** | **《沙丘 · 厄拉科斯：沙虫觉醒》V3**<br>*Arrakis · Shai-Hulud Rising* | **Astra (MAX)** · 多代理工程 + NVIDIA Newton 1.9 Implicit MPM + OpenVDB + Poly Haven CC0 2K 真实扫描沙地 | **48 s · 1920×804 (2.39:1) · 24 fps**<br>Blender 4.3/4.5 Cycles OptiX (96 SPP) · 15 镜 14 刀 · 1,440 活体蠕动晶牙 · 225k 360° 沙瀑 · 4 组 VDB · 48 kHz 原创配乐与 Foley | `--verify` 几何/碰撞断言 + `qa_motion_v3.py --master`（`1,152` 帧 · `0` 冻结窗口）+ 6 镜 1:1 原图终审 | [🎬 MP4](demos/dune-arrakis-v3-astra-preview.mp4) · [🖼️ QA](demos/dune-arrakis-v3-astra-qa.png) |
| **Day 04** | **[voight-kampff-v4-m4](projects/voight-kampff-v4-m4/)** | **《银翼杀手 · Voight-Kampff 雨夜审讯室》V4**<br>*Blade Runner · Do Androids Dream of Electric Sheep?* | **Antigravity × MiniMax-M4 (MAX)** · NVIDIA `NVlabs/nanolize` 写实套件 + Poly Haven CC0 2K 扫描 + OpenVDB 烟雾 + 程序化 RGB CRT | **24 s · 1920×804 (2.39:1) · 24 fps**<br>Blender 4.3 Cycles OptiX (96 SPP) · 18 m² 密闭审讯室 · 104,651 物理雨滴窗 · 呼吸皮腔/52mm 指针表/VFD/CRT 瞳孔屏 · 菱形银箔折纸独角兽与电子羊 · 48 kHz 黑色电影原声 | `patch_vk_v4_m4.py` 21/21 几何接地断言 + 4 镜 `128 SPP` 1:1 剧照门禁 + `qa_motion_vk.py`（`576` 帧 · `0` 黑帧 · `0` 冻结） | [🎬 MP4](demos/voight-kampff-v4-m4-preview.mp4) · [🖼️ QA](demos/voight-kampff-v4-m4-qa.png) |
| **Day 05** | **[darkforest-205-v3-astra-neon](projects/darkforest-205-v3-astra-neon/)** | **《三体Ⅱ·黑暗森林》危机纪元 205 年 · 地下树城 V3**<br>*Crisis Era 205 · Subterranean Tree City (True-4K)* | **Astra × Gemini Neon** · Blender 4.3/4.5 Cycles + **Unreal Engine 5.8.4 原生 Path Tracer** 混合管线 + Poly Haven CC0 4K 实拍扫描 PBR & 14.3 万面真阔叶乔木 + Midjourney v8.2 视觉圣经靶心 | **27 s · 真 4K `3840×1608` (2.39:1) · 24 fps**<br>16 套高精有机巨构与硬科幻载具（花萼/水滴玻璃穹顶 · 5.8m 双涵道飞车 · 22m 暖窗空巴 · 110m 多翼枢纽）· 5 镜递进（室内苏醒 → 悬臂廊桥 → 花萼与空中花园 → 700m 全城高空史诗俯瞰 → 仰望万米人造天穹）· 零柔焦/零色散刀锋锐利 + `-15.0 LUFS` 48 kHz 原创配乐 | 全 5 镜真 4K 1:1 静帧门禁 + 4K vs 1080p 锐度验证 + `compose_v3_4k_27s.py` 二次解码审计（`648` 帧 · `0` 黑帧 · `0` 冻结 · `0.000s` 音画对齐） | [🎬 MP4](demos/darkforest-205-v3-astra-neon-preview.mp4) · [🖼️ QA](demos/darkforest-205-v3-astra-neon-qa.jpg) |
| **Day 06–30** | *Coming Soon* | *科幻 Day 30 持续更新中...* | — | — | — | — |

![Day 05 — Crisis Era 205 Subterranean Tree City True-4K Showcase](demos/darkforest-205-v3-astra-neon-qa.jpg)

---

## 📊 Special Shorts &amp; Creative Benchmarks / 特别篇与创意短片

**Parallel Model Showcase Table · 并行作品总览**
每个 `projects/<project-slug>/` 都是完整、独立、可复现的短片项目；模型与工具链是作品署名，不是排行榜名次。新增任意题材、任意模型的短片，都沿用同一套目录与发布契约。

| Project / 项目 | Film / 短片 | Model &amp; Creative Stack / 模型与创作栈 | Frozen Spec / 冻结规格 | Verification / 验收 | Preview / 预览 |
|---|---|---|---|---|---|
| **[red-octopus-christmas-m4](projects/red-octopus-christmas-m4/)** | **《圣诞小红章鱼的礼物工坊》**<br>*Preparing Christmas Gifts* | **MiniMax-M4 (MAX)** · 多代理并行纯代码制作 | **30 s · 1920×1080 · 24 fps**<br>Blender 4.3 Cycles OptiX · 48 kHz 立体声 | **68 PASS / 0 FAIL / 0 WARN**<br>物理接触 + 6 机位构图审计 | [🎬 MP4](demos/red-octopus-christmas-m4-preview.mp4) · [🖼️ QA](demos/red-octopus-christmas-m4-qa.png) |
| **[stepfun-christmas-v2-step5](projects/stepfun-christmas-v2-step5/)** | **《抢救金勾大作战 · Christmas is Saved!》v2.4** | **Step-5 (MAX) × DeepSeek-V4.1-Flash (MAX) + StepAudio-2.5-TTS**<br>Step-5 实现 · DeepSeek 独立审计 · StepAudio 英文配音 | **30 s · 1920×1080 · 24 fps**<br>Cycles OptiX · 约 63k 顶点 · 450 束松针高定树 · 一体化流线大肥鱼骑乘 · 电影暖光泛晕 · 英文配音 + 双语字幕 | DeepSeek 独立边界审计<br>发布门禁：`summary.fail == 0` + 720 帧完整性 + 人工 QA | [🎬 MP4](demos/stepfun-christmas-v2-step5-preview.mp4) · [🖼️ QA](demos/stepfun-christmas-v2-step5-qa.png) |
| **[xmas-pelican-pcb-comedy-m4](projects/xmas-pelican-pcb-comedy-m4/)** | **《鹈鹕被液压机按成圣诞 PCB》**<br>*Xmas Pelican PCB Comedy* | **MiniMax-M4 (MAX)** · 多代理并行纯代码 + 真实双层 PCB `xmas_pelican.glb` 硬切 + 84 BPM 慵懒圣诞爵士与方案 C 震天轰隆隆 | **30 s · 1920×1080 · 30 fps**<br>Blender 4.3 Cycles OptiX (48 SPP) · 蓬松白羽圣诞帽鹈鹕 & 镀铬单车 · 液压压板砸扁硬切真 PCB · 6 颗真焊盘 LED 点亮 · 双波 C0 整屏剧震 · 零文字叠加 | **48 PASS / 0 FAIL**<br>50 项物理接触 + 真 PCB/LED 对齐审计 + 6 关键帧原图终审 + MP4 四频段响度验证 | [🎬 MP4](demos/xmas-pelican-pcb-comedy-m4-preview.mp4) · [🖼️ QA](demos/xmas-pelican-pcb-comedy-m4-qa.png) |
| **[clocktower-heart-m4](projects/clocktower-heart-m4/)** | **《钟楼小机器人换心》**<br>*The Clocktower Robot's Heart* | **MiniMax-M4 (MAX)** · 多代理并行纯代码（三渲二赛璐璐 + 气刷柔光 + 30s 程序化配乐）· Antigravity 总控编排 + Nano Banana 概念参考图 | **30 s · 1920×1080 · 24 fps**<br>Blender 4.3 Cycles OptiX (48 SPP) · 9 齿轮精确渐开线啮合 · 底部铰链炉门胸舱 + 实体掏心/推心（最大间隙 `0.74 cm`）· 眼灯断电闪烁与虚弱演技 · 177 座都市多米诺熄灯/重燃 · 零文字叠加 | **55 PASS / 0 FAIL / 0 WARN**<br>独立 55 项机械/接触/视线审计 + 720 帧 0 黑帧/0 静帧对 + 奇偶平滑比 `1.00–1.04×` | [🎬 MP4](demos/clocktower-heart-m4-preview.mp4) · [🖼️ QA](demos/clocktower-heart-m4-qa.png) |
| **[stepkey-65-stepcode](projects/stepkey-65-stepcode/)** | **《STEP-KEY 65》v3.1**<br>*Pure-Code Industrial Design Macro Film* | **Step Code Desktop (Step-5 MAX, 13 并行子智能体)** · 100% 纯代码 Blender + 4K 沉金 PCB + 3D SMD 元器件 + 程序化 Thocky 机械键盘 ASMR + 静态发布会页 | **24 s · 1920×1080 · 24 fps (`1.33×` 超采样)**<br>Blender 4.3/4.5 Cycles OptiX (128 SPP · `2560×1440 → Lanczos 1080p` · `BLACKMAN_HARRIS 1.85` · `RGB_ALBEDO_NORMAL ACCURATE`) · 67 颗透明机械轴 + 双质感微磨砂/抛光烟熏键帽 + 拉丝香槟金定位板 + 菱形滚花双黄铜旋钮 + 四层阶梯金回车键 + 零文字叠加 | **21 PASS / 0 FAIL (接触审计) + 46/46 发布门禁**<br>时域边缘稳定审计 PASS + 576 帧 0 黑帧/0 静帧对 + 精确 `24.00s` 音画对齐 | [🎬 MP4](demos/stepkey-65-stepcode-preview.mp4) · [🖼️ QA](demos/stepkey-65-stepcode-qa.png) · [🌐 Launch Site](projects/stepkey-65-stepcode/site/index.html) |

> 所有项目平级并列：涵盖「科幻 Day 30 系列」（Day 01 红岸基地 · Day 02 木星舰队末日之战 · Day 03 沙丘厄拉科斯）与温馨圣诞喜剧、真实硬件 PCB 硬切短片及高动态救援配音。它们共享复现、审计和发布标准，不共享创作源码，也不互相覆盖。

---

## ✨ What Makes This a Studio / 仓库亮点

- **100% pure-code assets / 纯代码资产**：角色、道具、场景、材质、绑定、动画、机位、配乐与 Foley 均由项目源码生成，零外部 3D 模型与商业音频采样。
- **Parallel project isolation / 项目彻底平级**：每个短片拥有自己的冻结契约、源码、审计报告与输出；公共能力才进入共享层。
- **Independent audit / 独立审计**：实现与边界测试分离，先审计、后渲染；旧报告不能替代当前工程的重新验收。
- **Reproducible by design / 可复现**：公开文档只使用相对路径、通用命令与明确的环境变量约定。
- **Reusable craft kit / 可复用工具**：Blender 动画 Skill、共享演播室套件与脱敏扫描器共同服务后续项目。

### Benchmark dimensions / 评测维度

本仓库的 “benchmark” 指**可复现的动画工艺基准**，不是模型横评榜：代码资产完整性、冻结契约、几何与动作、接触与穿模、构图与运镜、灯光与合成、声音与配音、独立 QA 与发布卫生。每个项目按同一维度提交证据，不自动生成模型总分。

---

## 🗂️ Parallel Layout / 并行目录契约

```text
animation-test/
├── ai-video/
│   ├── dragon-raja/
│   │   ├── four-heroines/                  # 《龙族 · 四女主》纯血阴天废墟电影短片 v3 (MJ v8.2 + MiniMax-H3 + Gemini Omni 1.2)
│   │   └── uesugi-erii/                    # 《龙族 · 上杉绘梨衣》个人向概念短片 (MJ v8.2 + Kling 3.0 Omni)
│   └── pipeline/                           # Track B 共享管线（mj_gen / video_gen / blender_post / sfx_master / qa_audit）
├── demos/                                  # 全库统一预览入口
│   ├── clocktower-heart-m4-preview.mp4
│   ├── clocktower-heart-m4-qa.png
│   ├── darkforest-205-v3-astra-neon-preview.mp4
│   ├── darkforest-205-v3-astra-neon-qa.jpg
│   ├── doomsday-droplet-v3-astra-preview.mp4
│   ├── doomsday-droplet-v3-astra-qa.png
│   ├── dragonraja-four-heroines-preview.mp4
│   ├── dragonraja-four-heroines-qa.jpg
│   ├── dune-arrakis-v3-astra-preview.mp4
│   ├── dune-arrakis-v3-astra-qa.png
│   ├── giverny-clair-de-lune-kimi-preview.mp4
│   ├── giverny-clair-de-lune-kimi-qa.png
│   ├── red-coast-base-astra-preview.mp4
│   ├── red-coast-base-astra-qa.png
│   ├── red-octopus-christmas-m4-preview.mp4
│   ├── red-octopus-christmas-m4-qa.png
│   ├── stepfun-christmas-v2-step5-preview.mp4
│   ├── stepfun-christmas-v2-step5-qa.png
│   ├── stepkey-65-stepcode-preview.mp4
│   ├── stepkey-65-stepcode-qa.png
│   ├── voight-kampff-v4-m4-preview.mp4
│   ├── voight-kampff-v4-m4-qa.png
│   ├── xmas-pelican-pcb-comedy-m4-preview.mp4
│   └── xmas-pelican-pcb-comedy-m4-qa.png
├── projects/
│   ├── clocktower-heart-m4/                # MiniMax-M4 (MAX) 三渲二治愈系《钟楼小机器人换心》30s 短片
│   ├── darkforest-205-v3-astra-neon/       # Astra × Gemini Neon Day 05《三体Ⅱ·黑暗森林》地下树城 V3 27s 真 4K (Blender + UE 5.8.4 Path Tracer)
│   ├── doomsday-droplet-v3-astra/          # Astra (MAX) 三体·末日之战木星舰队 V3 48s 宽银幕短片
│   ├── dune-arrakis-v3-astra/              # Astra (MAX) 科幻大场面 + Newton MPM 独立短片项目
│   ├── giverny-clair-de-lune-kimi/         # Kimi K3.2 Flash (#KimiFlash) 参赛特供 · 纯代码写实 3D《吉维尼·月光》WebGL2 实时交互场景
│   ├── red-coast-base-astra/               # Astra (MAX) 三体·红岸基地 1971 雪夜发射短片
│   ├── red-octopus-christmas-m4/            # MiniMax-M4 (MAX) 独立短片项目
│   ├── stepfun-christmas-v2-step5/          # Step-5 × DeepSeek + StepAudio 独立短片项目
│   ├── stepkey-65-stepcode/                 # Step Code Desktop (13 子智能体并行) 工业设计微距《STEP-KEY 65》v3.1 超采样短片 + 发布会页
│   ├── voight-kampff-v4-m4/                # Antigravity × MiniMax-M4 (MAX) 银翼杀手审讯室 V4
│   └── xmas-pelican-pcb-comedy-m4/          # MiniMax-M4 (MAX) 真实 PCB 硬切喜剧独立短片项目
├── shared/
│   └── blender_studio_kit/                 # 可复用 Blender 工业工具与公共契约
├── skills/
│   ├── blender-anime-npr-workflow/         # 三渲二动漫赛璐璐、描边与动态夸张可复用 Skill
│   └── blender-code-animation/             # 多代理纯代码动画 Skill
├── tools/
│   └── repo_sanitize_check.py              # 零依赖全仓脱敏扫描器
├── LICENSE
└── README.md
```

**边界规则 / Boundaries**：项目专属代码留在 `projects/<slug>/`；只有跨项目复用的工具才进入 `shared/blender_studio_kit/`；`skills/` 与公共套件不承载任何单部作品状态。目录树是并行仓库的公开契约，新增项目不得改写其他项目的文件来让自己通过。

---

## 🚀 Quickstart / 一键复现

### Prerequisites / 前置条件

- **Blender 4.3+**（Cycles；NVIDIA GPU 使用 OptiX）
- **Python 3**（MiniMax 配乐与脱敏扫描器仅用标准库）
- **FFmpeg**（视频合成；TTS 与字幕工具另有可选依赖）
- 所有命令均在仓库内使用**纯相对路径**；先进入对应项目目录，再执行该作品的入口。

### 1 · MiniMax-M4 (MAX) —《圣诞小红章鱼的礼物工坊》

```bash
git clone https://github.com/seteiro/animation-test.git
cd animation-test/projects/red-octopus-christmas-m4

# 重建完整 30 秒工程
blender -b --factory-startup -P src/build_film.py -- --hero red_octopus

# 独立物理接触与 6 机位取景审计：目标 0 FAIL
blender -b red_octopus_christmas_short.blend -P tools/contact_audit.py -- \
  --report output/audit_report_red_octopus.json

# 纯 Python 标准库合成 30.000s / 48kHz 立体声配乐
python3 src/make_soundtrack.py

# CPU 快速故事板验收
blender -b red_octopus_christmas_short.blend -P src/render_film.py -- \
  --mode preview-cpu --out-prefix red_octopus

# NVIDIA GPU：渲染 720 帧 1080p OptiX
blender -b red_octopus_christmas_short.blend -P output/render_colab_optix.py -- \
  --start 1 --end 720 --outdir ./frames
```

### 2 · Step-5 (MAX) × DeepSeek-V4.1-Flash (MAX) + StepAudio-2.5-TTS —《抢救金勾大作战》v2.4

```bash
cd animation-test/projects/stepfun-christmas-v2-step5

# 冻结契约 → 双主角/高定舞台 → 两幕动画 → 7 机位总装配
blender -b --factory-startup -P src/build_film.py

# 零外部音频依赖：30.000s / 48kHz / 16-bit PCM 立体声原创配乐 + Foley
python3 src/make_soundtrack.py

# DeepSeek 独立边界审计：fail 必须为 0
blender -b --factory-startup -P tools/contact_audit.py -- \
  --blend stepfun_christmas_v2_short.blend \
  --report output/audit_report.json

# CPU 故事板快速验收
python3 src/render_film.py --mode preview-cpu

# 可选联网步骤：英文配音 + 双语字幕；密钥只放环境变量，永不写入仓库
export STEPFUN_API_KEY="replace-with-your-key"
python3 tools/build_v24_tts_and_subs.py

# NVIDIA GPU：720 帧 1080p OptiX
blender -b stepfun_christmas_v2_short.blend -P src/render_film.py -- \
  --backend optix --start 1 --end 720 --samples 64 --outdir ./frames

# 帧完整性 → 音视频合成 → QA 拼图
python3 tools/distributed_render_mux.py check \
  --frames-dir frames --start 1 --end 720 --min-bytes 50000
python3 tools/distributed_render_mux.py mux \
  --frames-dir frames \
  --audio output/stepfun_christmas_v24_tts_30s.wav \
  --out output/stepfun_christmas_v2_1080p.mp4 --fps 24
python3 tools/distributed_render_mux.py qa-sheet \
  --frames-dir frames --out output/final_1080p_qa_sheet.png
```

未配置 `STEPFUN_API_KEY` 或跳过可选 TTS 时，把 `mux` 的 `--audio` 改为 `output/stepfun_christmas_v2_30s.wav`，即可用纯 Python 合成的 48 kHz 原声配乐完整复现。TTS 公开入口必须只从环境变量读取凭据；尚未完成移植的制作快照不要直接发布。

### Sci-Fi Day 03 / 30 · Astra (MAX) —《沙丘 · 厄拉科斯：沙虫觉醒》V3

```bash
cd animation-test/projects/dune-arrakis-v3-astra

# 1. 构建英雄资产库 + 合成 48.000s / 48kHz 原创配乐与 Foley
blender -b --factory-startup --python-exit-code 1 -P src/build_dune_assets_v2.py -- \
  --out-blend ./assets/dune_assets_v2.blend
python3 src/make_dune_audio_48s.py

# 2. 装配 15 镜 V3 工程并运行几何/碰撞复检（需先在 ./assets/textures 放置 Poly Haven CC0 沙地贴图）
blender -b --factory-startup --python-exit-code 1 -P src/build_dune_48s_v3.py -- \
  --work-dir . --assets-blend ./assets/dune_assets_v2.blend \
  --tex-dir ./assets/textures --rigid-cache ./rigid_cache_v3.json \
  --out-blend ./dune_arrakis_48s_v3.blend
blender -b ./dune_arrakis_48s_v3.blend --factory-startup --python-exit-code 1 \
  -P src/build_dune_48s_v3.py -- --verify

# 3. 烘焙 6 域沙粒（NVIDIA Newton CUDA Implicit MPM）+ 4 组 OpenVDB 风沙雾
for dom in macro_bounce tread_rooster deck_flood_mpm tooth_bite_mpm maw_waterfalls aftermath_sand; do
  python3 -u src/sim_newton_sand_v3.py --domain "$dom" --backend auto \
    --rigid-cache ./rigid_cache_v3.json --out-dir ./sand_cache
done
for cache in dust_collar_v3 jet_dust_v3 throat_blowback_v3 impact_wall_v3; do
  blender -b --factory-startup --python-exit-code 1 -P src/bake_dust_vdbs_v3.py -- \
    --cache "$cache" --out-dir ./vdb_cache
done

# 4. OptiX GPU 渲染 1,152 帧（2.39:1 / 96 SPP Adaptive）+ 防冻结 QA
blender -b ./dune_arrakis_48s_v3.blend --factory-startup --python-exit-code 1 \
  -P src/render_worker_optix_parallel.py -- \
  --work-dir . --shots "S01,S02,S03,S04,S05,S06,S07,S08,S09,S10,S11,S12,S13,S14,S15" \
  --out-dir ./frames --samples 96 --adaptive 0.01 --min-samples 24 --threads 8

python3 tools/qa_motion_v3.py ./output/dune_arrakis_48s_v3_final.mp4 \
  --master --out-dir ./output/master_qa
```

### 4 · MiniMax-M4 (MAX) —《鹈鹕被液压机按成圣诞 PCB》

```bash
cd animation-test/projects/xmas-pelican-pcb-comedy-m4

# 0. 获取伴生硬件仓（seteiro/hardware-test）中的真实 PCB 模型（或设置 XMAS_PELICAN_HARDWARE_DIR）
export XMAS_PELICAN_HARDWARE_DIR=/path/to/hardware-test/pcb/02-xmas-pelican-bike-light/build

# 1. 构建 900 帧工程（真实导入 xmas_pelican.glb）并跑 50 项纯 CPU 审计（0 FAIL）
blender -b --factory-startup -P src/build_film.py
blender -b --factory-startup -P tools/contact_audit.py -- \
  --blend xmas_pelican_m4.blend --report output/audit_report.json

# 2. 合成 30.000s / 48kHz 84 BPM 慵懒圣诞爵士 + 方案 C 震撼轰隆隆音轨
python3 src/make_soundtrack_cozy_jazz.py

# 3. NVIDIA GPU OptiX 渲染 6 关键帧与 900 帧全片，最后施加双波震动合音
blender -b xmas_pelican_m4.blend --factory-startup --python-exit-code 1 \
  -P src/render_5070ti_optix.py -- --mode keyframes --outdir ./keyframes --samples 48 --device OPTIX
blender -b xmas_pelican_m4.blend --factory-startup --python-exit-code 1 \
  -P src/render_5070ti_optix.py -- --mode full --start 1 --end 900 --outdir ./frames --samples 48 --device OPTIX \
  --mp4 ./output/xmas_pelican_m4_silent.mp4
python3 src/mux_cozy_jazz_m4.py
```

### 5 · MiniMax-M4 (MAX) —《钟楼小机器人换心》

```bash
cd animation-test/projects/clocktower-heart-m4

# 1. 构建并打包 720 帧三渲二工程（同时出 6 张 CPU 快速 QA 关键帧）
blender -b --factory-startup --python-exit-code 1 -P src/build_film.py -- --tag qa

# 2. 55 项独立纯 CPU 硬审计（目标: 55 PASS / 0 FAIL / 0 WARN）
blender -b clocktower_heart.blend --python-exit-code 1 \
  -P tools/contact_audit.py -- --report output/audit_report.json

# 3. 合成 30.000s / 48kHz 原创配乐与坍塌音效（自带 6 路四频段审计）
python3 src/make_soundtrack.py

# 4. NVIDIA GPU (OptiX / CUDA) 全片 720 帧断点续渲 + VSE 压制无声母带
blender -b clocktower_heart.blend --threads 4 \
  -P tools/render_gpu_optix.py -- \
  --mode full --start 1 --end 720 --out-dir ./frames --samples 48 --device auto \
  --encode-mp4 ./output/clocktower_heart_silent.mp4

# 5. 音视频合流
ffmpeg -y -i output/clocktower_heart_silent.mp4 -i output/clocktower_heart_30s.wav \
  -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 320k -ar 48000 -ac 2 \
  -movflags +faststart clocktower_heart_30s.mp4
```

### Sci-Fi Day 01 / 30 · Astra (MAX) —《三体 · 红岸基地》（1971）

```bash
cd animation-test/projects/red-coast-base-astra

blender -b --factory-startup -P src/build_world.py
blender -b red_coast_base.blend -P src/verify_shots.py
python3 src/make_audio.py
blender -b red_coast_base.blend -P src/render_movie.py
```

### Sci-Fi Day 02 / 30 · Astra (MAX) —《三体 · 末日之战：木星舰队与水滴》V3

```bash
cd animation-test/projects/doomsday-droplet-v3-astra

blender -b --factory-startup -P src/build_fleet_library.py
python3 src/make_audio_48s_v2.py
blender -b --factory-startup -P src/build_film_48s_v2.py
blender -b --factory-startup -P src/build_act6b_v3.py
blender -b doomsday_48s_v2.blend -P src/render_worker_v2.py -- --start 1 --end 1152 --samples 96
```

---

## ➕ How to Add a New Project / 新增动画项目规范

新增项目可以是任意题材、任意模型、任意制作方法，但必须作为一个**平级短片项目**接入，而不是覆盖现有作品。

1. **建立隔离目录**：创建 `projects/<project-slug>/`，只在本目录内存放 `README.md`、架构文档、`src/`、`tools/`、`output/` 等项目状态。
2. **冻结可复现契约**：记录时长、帧率、分辨率、引擎、色彩管理、资产来源、模型与版本、复现命令和审计门禁；权威参数放入单一冻结来源。
3. **保留实现与审计分离**：实现者不自行宣布通过；独立审计报告必须包含结构化 `pass / fail / warn / total`，`fail == 0` 才可正式渲染。
4. **发布统一预览**：将成片预览与 QA 拼图放到 `demos/<project-slug>-preview.mp4` 与 `demos/<project-slug>-qa.png`，项目内文档使用相对路径链接。
5. **更新作品目录**：在根 README 的 **Projects / 作品目录** 表新增一行，写清项目、短片、模型栈、冻结规格、验收与预览；新增模型自然成为新列/新项目，不改变旧项目地位。
6. **复用而非复制公共状态**：跨项目工具进入 `shared/blender_studio_kit/`，项目专属模块留在本项目；`skills/` 只保存可复用方法，不保存某部作品的运行状态。
7. **通过发布卫生门禁**：运行脱敏扫描、帧完整性检查与完整 MP4 人工复核；文档不得包含本机目录、节点地址、私钥、令牌或密码字面量。

```text
projects/<project-slug>/
├── README.md                 # 项目简介、模型署名、复现与验收
├── PROMPT.md                 # 架构、故事板、冻结契约与制作记录
├── src/
│   ├── film_spec.py          # 单一权威契约
│   └── ...                   # 建模、动画、声音、渲染入口
├── tools/                    # 独立审计、合成与 QA
└── output/                   # 审计报告、成片与故事板
```

---

## 🧠 Reusable Blender Skill / 可复用动画 Skill

将 [`skills/blender-code-animation/`](skills/blender-code-animation/) 与 [`skills/blender-anime-npr-workflow/`](skills/blender-anime-npr-workflow/) 复制到 Agent Skills 目录（如 `~/.agents/skills/`、`~/.claude/skills/` 或 `~/.gemini/config/skills/`），即可复用 **契约冻结 → 角色/道具/配乐并行 → 三渲二赛璐璐与气刷柔光 → 目视门禁 → 分幕动画 → 独立审计 → OptiX 渲染** 的完整工作流。跨项目公共工具约定位于 `shared/blender_studio_kit/`。

---

## 🛡️ Sanitization / 脱敏发布门禁

```bash
python3 tools/repo_sanitize_check.py
```

扫描器零外部依赖，遍历仓库文本文件，检测本机绝对路径、IPv4、SSH 连接信息、私钥头、API 令牌与密码字面量。命中时只打印**相对文件名、行号与类别**并隐藏命中值；全部 clean 返回 `0`，任一命中或读取失败返回 `1`。提交前必须处理所有命中，不得用忽略规则掩盖新项目中的泄露。

---

## 📄 License

[MIT](LICENSE) · 本仓库中的粉丝向短片为非官方二创概念作品；产品名、额度、模型署名与彩蛋均为剧情化致敬，不代表官方合作、功能承诺或真实额度。
