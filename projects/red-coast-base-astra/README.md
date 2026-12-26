# 🚀 Sci-Fi Day 01 / 30 · 《三体 · 红岸基地》（Red Coast Base · 1971）— Astra (MAX)

> **科幻 Day 30 系列 · Day 01 / 30** ｜ 下一期：[Day 02 · 《三体 · 末日之战：木星舰队与水滴》V3](../doomsday-droplet-v3-astra/) →

一部由 **Astra (`gpt-6.3-astra` / xhigh MAX)** 4 路并发纯代码打造的 **12 秒《三体》硬核历史科幻电影短片**（`1920×1080 · 24 fps · 288 帧 · Blender 4.3.2 Cycles OptiX + AgX Punchy · 48 kHz 立体声原创配乐`）。

> 🎬 **720p 预览**：[`../../demos/red-coast-base-astra-preview.mp4`](../../demos/red-coast-base-astra-preview.mp4)  
> 🖼️ **4 机位 QA 拼图**：[`../../demos/red-coast-base-astra-qa.png`](../../demos/red-coast-base-astra-qa.png)

![Red Coast Base 4-Shot QA Sheet](../../demos/red-coast-base-astra-qa.png)

---

## 1. 冻结制作规格（Frozen Spec）

| 维度 | 冻结规格 |
|---|---|
| **模型与推理档位** | **Astra (`gpt-6.3-astra` · xhigh MAX)** · 4 路并发模块开发 + 3 轮可视化闭环 QA |
| **时长 / 分辨率 / 帧率** | **12.00 s · 1920×1080 · 24 fps · 288 帧**（零外部模型、零贴图、零 HDRI、零商业采样） |
| **渲染与色彩** | Blender 4.3.2 Cycles **OptiX**（48 spp + OIDN，`AgX - Punchy` + `FOG_GLOW`） |
| **核心场景资产** | 28 米做旧压延铝板巨型抛物面雷达天线（34°→56° 仰角俯仰、144 齿方位齿圈、f172 高能微波主光束冲天点火与脉冲环）· 1971 年保密国防工程老红砖抹灰地堡（军绿墙裙、绿框多格窗、斑驳哑光标语、4 盏绿搪瓷鹅颈灯、檐下冰柱）· 苏式瞭望塔与扫射探照灯 · 解放军卡车 · 324 棵实例化覆雪青松 · 三层雪山 · 星空银河与飘雪寒雾 |
| **原声与配乐** | `src/make_audio.py` 纯 Python 合成 12.00 s / 48 kHz 立体声（雪夜寒风、液压驱动低鸣、馈源充能高频递增与 f172 太阳增益发射瞬间冲击波） |

---

## 2. 目录结构

```text
projects/red-coast-base-astra/
├── CONTRACT.md                  # 空间坐标契约（Z=0 峰顶平地、分区无重叠约束）
├── PROMPT.md                    # 创作设定与 3 轮 QA 迭代记录
├── src/
│   ├── world_spec.py            # 统一坐标系、时间线与 Blender 4.3 安全接口
│   ├── mod_antenna.py           # 28 米巨型抛物面天线、液压基座与 260 米高能微波光束
│   ├── mod_base.py              # 1971 做旧地堡、波导桥、苏式瞭望塔、哨所、军卡与时代道具
│   ├── mod_terrain.py           # 137×141 雷达峰雪坡、远山、324 棵雪松、银河与寒雾飘雪
│   ├── build_world.py           # 总装、AgX Punchy + FOG_GLOW 合成器与电影主轨道镜头
│   ├── verify_shots.py          # 5 机位自动审片 QA 渲染
│   ├── make_audio.py            # 12.00s / 48 kHz 程序化原声配乐与音效
│   ├── render_movie.py          # 正片渲染与合成入口
│   └── render_wallpapers.py     # 4K 电影级壁纸渲染（F24 雪夜启幕 / F240 发射瞬间）
├── output/
│   └── qa_report.json           # 5 机位 QA 渲染报告
└── README.md
```

---

## 3. 一键复现（Quickstart）

```bash
cd projects/red-coast-base-astra

# 1. 构建完整 288 帧 1971 红岸基地总装工程
blender -b --factory-startup -P src/build_world.py

# 2. 5 机位 QA 快速审片（建立景 / 天线特写 / 地堡细节 / f240 发射高潮 / 俯瞰全景）
blender -b red_coast_base.blend -P src/verify_shots.py

# 3. 纯 Python 合成 12.00s / 48 kHz 立体声配乐与发射音效
python3 src/make_audio.py

# 4. Cycles GPU 渲染 288 帧并合成 1080p 成片
blender -b red_coast_base.blend -P src/render_movie.py
```
