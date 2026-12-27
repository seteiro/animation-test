# 《钟楼小机器人换心》· The Clocktower Robot's Heart (MiniMax-M4 MAX)

> **“它掏出自己最后一点心跳，换了一整座城市的灯火通明。”**

一部由 **多路 MiniMax-M4 (`--effort max`) 并行纯代码编写全部 Blender 3D 场景、角色、动画、运镜、后期与程序化配乐** 打造的 **30 秒三渲二治愈系动漫短片**（`1920×1080 · 24 fps · 720 帧 · Blender 4.3 Cycles OptiX · 赛璐璐 + 气刷柔光 · 48 kHz 立体声原创配乐与 Foley · 零画面文字/字幕`）。

> 🎬 **1080p 预览**：[`../../demos/clocktower-heart-m4-preview.mp4`](../../demos/clocktower-heart-m4-preview.mp4)  
> 🖼️ **6 关键帧 QA 拼图**：[`../../demos/clocktower-heart-m4-qa.png`](../../demos/clocktower-heart-m4-qa.png)

![6 Keyframe QA Contact Sheet](../../demos/clocktower-heart-m4-qa.png)

---

## 1. 冻结制作规格与创作署名（Frozen Spec & Credits）

| 维度 | 冻结规格 |
|---|---|
| **核心代码与视听资产** | **MiniMax-M4 (`--effort max`)** · 100% 独立编写全部角色建模/绑定、钟楼与 9 齿轮啮合、177 座雨夜都市与星空、720 帧四幕表演动画、电影运镜/气刷合成、30s 程序化配乐及 55 项独立审计器 |
| **总控编排与概念参考** | Antigravity 协调契约冻结与 5 轮可视化 QA 闭环；前期 4 格视觉参考图 [`refs/concept_4panel.jpg`](refs/concept_4panel.jpg) 由 Nano Banana 生成（仅作构图/配色对标，未作为贴图或素材入片） |
| **时长 / 分辨率 / 帧率** | **30.00 s · 1920×1080 · 24 fps · 720 帧**（全程零画面文字/字幕；罗马数字钟面为纯 3D 网格，0 FONT 对象） |
| **风格与渲染管线** | 三渲二赛璐璐（**"Cel for form, airbrush for light"**）· 依赖本仓复用套件 [`skills/blender-anime-npr-workflow/`](../../skills/blender-anime-npr-workflow/) · Blender 4.3 Cycles **OptiX**（48 SPP + OIDN + `Standard` 视图变换 + CPU 合成器 `FOG_GLOW` 气刷柔光 + 逐帧颗粒 + `shutter=0.25, position='START'` 轻量电影运动模糊） |
| **机械与角色工程** | 9 颗渐开线齿轮精确啮合（单侧齿隙 `1.0–2.9 mm`，整周零穿模）· 1.12 m 铜绿复古小机器人（30 根纯 FK 骨骼 + 解析 IK + 底部铰链向下翻开 `135°` 蒸汽朋克炉门式胸舱 + 10 齿发光金色心脏齿轮） |
| **纯程序化配乐与音效** | `src/make_soundtrack.py`（纯 Python + NumPy + SciPy 合成，零外部采样）：`48 kHz / 16-bit / stereo / 30.000 s`，`f196` 崩齿爆点比第 1 幕响 `+15.1 dB`，`f308..319` 寂静气口暴跌 `25.3 dB`，峰值 `-2.00 dBFS` 零削波 |
| **独立审计与成片质检** | `tools/contact_audit.py`：**55 PASS / 0 FAIL / 0 WARN**（零 Driver / 零 FONT / 零 NaN / 全片贴地 `Z=0` / 心脏锁轴误差 `0.0001 mm` / 6 镜 NDC 与视线零穿墙）；最终 MP4 实测 **`720/720` 帧 · `0` 黑帧 · `0` 静帧对**，全四幕奇偶帧平滑比 `1.000×–1.042×` |

---

## 2. 四幕 30 秒故事板（720 帧 @ 24 fps）

1. **Act 1 · 雨夜日常（`f1–f168`｜`0.0–7.0 s`）**：暴雨哥特钟楼内，9 颗巨大青铜齿轮精密啮合运转，暖黄防风提灯照亮木栈道，铜绿小机器人在巨型罗马玻璃钟面与窗外城市暖灯前温柔维护齿轮。
2. **Act 2 · 崩齿熄城（`f169–f336`｜`7.0–14.0 s`）**：中央暗铁 10 齿核心小齿轮在 `f180` 剧烈颤动、`f196` 轰然崩碎（14 块铁碎齿抛物线飞溅 + 48 道蓝白/琥珀动漫火花 + 2 帧冲击微闪），小机器人惊愕后仰圆眼圆睁；齿轮全线卡死、提灯熄灭、窗外 4 大城区 177 座欧式楼房如多米诺骨牌次第熄灯，`f308–319` 陷入 0.45 秒窒息死寂。
3. **Act 3 · 开胸献心（`f337–f528`｜`14.0–22.0 s`）**：`f/1.4` 浅景深温柔近景中，小机器人轻扳顶部门扣将底部铰链圆形铜胸舱门向下翻开 `135°`，双手探入胸腔实体扣紧发光金色心脏齿轮并一点点拉出（全程最大手-心间隙仅 `0.74 cm`，零悬空自飘）；心脏离体瞬间双眼断电剧烈闪烁变暗、眼睑沉重半垂、双肩垮塌低头佝偻，用尽残力双手自然下托捧起心脏。
4. **Act 4 · 满城重燃与安眠（`f529–f720`｜`22.0–30.0 s`）**：小机器人吃力上前将金色心脏齿轮一路实推上空心钢轴直至 `f556` 咔哒咬合；齿轮群与钟面指针重获新生，暖金气刷光束与菱形光尘冲天而起，暴风雨云散去露出明月繁星，窗外 177 座城楼万家灯火次第重燃；小机器人踉跄驼背拖步走向右侧铁栏杆与青铜巨轮前，疲惫后仰 `24°` 滑瘫斜靠、双腿舒展、侧头缓缓合上眼睑，双眼熄灭安详睡去。

---

## 3. 多轮可视化 QA 精修记录（v1 → v5.1）

- **v1 → v2（TELL #1/#2/#3）**：透视反算 177 座城市三层阶梯高度，让万家灯火带完整越过齿轮遮挡横贯 Act 4 钟面；重构 Act 2 机位为左火花右惊愕正脸双主体特写；Act 4 `f576` 左让 `0.34 m` 令金色心脏 100% 无遮挡。
- **v2 → v3（根治卡顿）**：逐帧审计定位“机器人 12 fps 拍二 vs 24 fps 连续推镜”导致 Act 3 出现 `8.20×` 奇偶跳帧，全片改为 24 fps 拍一 + 逐帧颗粒 + `START` 轻量运动模糊，平滑比全面拉平至 `1.01×`。
- **v3 → v4（解剖学与结尾构图）**：经 6,000 组参数搜索定位左侧竖直门板与左前臂的结构性几何冲突，将胸舱门改造为底部铰链向下翻开 `135°` 炉门式结构，彻底根除肘部上翘“鸡翅膀”；重新选址 `act4_rest_pos = (1.72, 1.08, 0.0)` 背靠右侧铁栏杆与 `Gear_Giant_3`，确保从头顶到靴底 100% 完整入画。
- **v4 → v5.1（物理接触与情绪表演）**：消灭 `f418..424` 与 `f545..555` 两段心脏悬空自飘，改为双手先入腔实体扣抓拉出、装心实推至 `f555` 咬合脱手；重做取心瞬间眼灯断电闪烁、半垂眼睑、垮肩佝偻与驼背蹒跚走姿，赋予作品真实的情感重量。

---

## 4. 目录结构

```text
projects/clocktower-heart-m4/
├── refs/
│   └── concept_4panel.jpg          # 前期 4 格构图/配色参考图（Nano Banana，未入片）
├── src/
│   ├── film_spec.py                # 单一冻结契约（720 帧时间轴、9 齿轮精确啮合坐标）
│   ├── mod_clock_robot.py          # 1.12m 铜绿小机器人 + 30 骨 FK/IK + 底部铰链炉门胸舱
│   ├── mod_clocktower_gears.py     # 哥特钟楼内景 + 纯网格罗马玻璃钟面 + 9 齿轮 + 提灯/油壶
│   ├── mod_city_rain_sky.py        # 177 座三层阶梯欧式都市 + 4 城区熄灯/重燃 + 细雨星空
│   ├── acting_and_fx.py            # 720 帧齿轮啮合、崩齿火花、实体掏心/推心与虚弱演技
│   ├── build_film.py               # 4 幕电影运镜、气刷柔光合成器、总装打包与 QA 拼图
│   └── make_soundtrack.py          # 纯 Python + NumPy/SciPy 30.000s/48kHz 原创配乐与音效
├── tools/
│   ├── contact_audit.py            # 55 项独立纯 CPU 物理接触/啮合/视线审计器（0 FAIL）
│   └── render_gpu_optix.py         # 断点续渲原子写入 Cycles OptiX/CUDA 渲染 + VSE 压制器
├── output/
│   └── audit_report.json           # 正式审计报告（55 PASS / 0 FAIL / 0 WARN）
└── README.md
```

---

## 5. 一键复现（Quickstart）

所有命令均在 `projects/clocktower-heart-m4/` 目录内使用相对路径执行（自动引用仓库内 `../../skills/blender-anime-npr-workflow/scripts/anime_npr_kit.py`）：

```bash
cd projects/clocktower-heart-m4

# 1. 总装并打包 720 帧工程（同时出 6 张 CPU 快速 QA 关键帧）
blender -b --factory-startup --python-exit-code 1 \
  -P src/build_film.py -- --tag qa

# 2. 运行 55 项独立纯 CPU 硬审计（目标: 55 PASS / 0 FAIL / 0 WARN）
blender -b clocktower_heart.blend --python-exit-code 1 \
  -P tools/contact_audit.py -- --report output/audit_report.json

# 3. 合成 30.000s / 48kHz 立体声原创配乐与坍塌音效（自带 6 路四频段审计）
python3 src/make_soundtrack.py

# 4. NVIDIA GPU (OptiX / CUDA) 先出 6 张 1080p Lookdev 样片复核
blender -b clocktower_heart.blend --threads 4 \
  -P tools/render_gpu_optix.py -- \
  --mode keyframes --out-dir ./frames --samples 48 --res-scale 100 --device auto

# 5. 全片 720 帧 1080p 24fps 断点续渲 + VSE 近无损 H.264 封出无声母带
blender -b clocktower_heart.blend --threads 4 \
  -P tools/render_gpu_optix.py -- \
  --mode full --start 1 --end 720 --out-dir ./frames \
  --samples 48 --res-scale 100 --device auto \
  --encode-mp4 ./output/clocktower_heart_silent.mp4

# 6. 音视频合流（零代损直通视频 + AAC 320k + faststart）
ffmpeg -y -i output/clocktower_heart_silent.mp4 -i output/clocktower_heart_30s.wav \
  -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 320k -ar 48000 -ac 2 \
  -movflags +faststart clocktower_heart_30s.mp4
```
