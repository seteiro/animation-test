# 🚀 Sci-Fi Day 02 / 30 · 《三体 · 末日之战：木星舰队与水滴》V3（The Doomsday Battle · 2205）— Astra (MAX)

> **科幻 Day 30 系列 · Day 02 / 30** ｜ ← 上一期：[Day 01 · 《三体 · 红岸基地》（1971）](../red-coast-base-astra/) ｜ 下一期：[Day 03 · 《沙丘 · 厄拉科斯：沙虫觉醒》V3](../dune-arrakis-v3-astra/) →

一部由 **Astra (`gpt-6.3-astra` / xhigh MAX)** 多代理工程打造的 **48 秒 2.39:1 CinemaScope《三体》太空史诗短片 V3 导演剪辑版**（`1920×804 · 24 fps · 1,152 帧 · Blender 4.3.2 Cycles OptiX 96 spp + OpenVDB · 48 kHz 立体声原声`）。

> 🎬 **720p 2.39:1 预览**：[`../../demos/doomsday-droplet-v3-astra-preview.mp4`](../../demos/doomsday-droplet-v3-astra-preview.mp4)  
> 🖼️ **全片 V3 故事板拼图**：[`../../demos/doomsday-droplet-v3-astra-qa.png`](../../demos/doomsday-droplet-v3-astra-qa.png)

![Doomsday Battle V3 Contact Sheet](../../demos/doomsday-droplet-v3-astra-qa.png)

---

## 1. 冻结制作规格（Frozen Spec）

| 维度 | 冻结规格 |
|---|---|
| **模型与推理档位** | **Astra (`gpt-6.3-astra` · xhigh MAX)** · 多代理并行制作（舰队库 / 音频 / 高潮特效 / 导演总装 / Act 6B V3 重制） |
| **时长 / 分辨率 / 帧率** | **48.00 s · 1920×804 (2.39:1 宽银幕) · 24 fps · 1,152 帧** |
| **渲染与物理** | Blender 4.3.2 Cycles **OptiX**（96 SPP + GPU OIDN，`AgX` + `FOG_GLOW`）· **30 组 OpenVDB 爆炸火云体积** |
| **舰队与水滴资产** | 8 大硬科幻舰级太阳系木星联合舰队（基于 NASA 3D Resources 开源套件 + 程序化 SpaceshipGenerator 生成）· 绝对镜面强相互作用水滴（`metallic=1.0, roughness=0.0`）· 48 道激光齐射跳弹 · 锐角折线等离子穿刺轨迹 · **50 艘破碎舰体 + 864 块灼热残骸**全屏毁灭炼狱终幕 |
| **声学母带实测** | 48.00 s / 48 kHz 立体声 AAC（`-15.0 LUFS · LRA 11.3 LU · True Peak -1.7 dBTP`）：木星轨道宏大低音 → 镜面水滴冰冷谐振 → 48 组激光跳弹 → **0.62 s 绝对真空死寂（22.38–23.00s）** → 尾部蓝白切伦科夫点火 → 舰队全灭安魂交响 |
| **终检指标** | `output/film_48s_v3_qa.json`：**`1,152 / 1,152` 帧 · `0` 解码错误 · `0` 黑帧** |

---

## 2. 六幕 48 秒史诗结构（1,152 帧 @ 24 fps）

1. **Act 1（0–8 s）木星舰阵检阅**：8 大舰级人类恒星级战舰在木星轨道列成傲慢的几何检阅方阵，冷硬装甲与聚变尾焰映照木星云带。
2. **Act 2（8–17 s）绝对镜面水滴逼近**：水滴静谧滑入前景，绝对光滑的强相互作用表面清晰映出整片太阳系舰队。
3. **Act 3（17–24 s）激光齐射与绝对死寂**：48 道主力舰激光集火齐射却在镜面上悉数弹开；随后陷入 **0.62 秒绝对死寂（f537–f551）**，f552 尾部蓝白光环瞬间点火！
4. **Act 4–5（24–38 s）锐角折线屠杀**：水滴违背惯性定律以锐角发卡折线连续穿透旗舰，留下炽热等离子尾迹伤疤与连锁热核火球。
5. **Act 6A（38–43 s）近距爆裂穿刺**：贴脸长焦特写水滴击穿主力战舰装甲，熔融创口与灼热金属碎片扑面飞溅。
6. **Act 6B（43–48 s｜V3 全屏炼狱终幕）**：120 帧全新重制终幕——50 艘断裂燃烧舰体、864 块灼热残骸与 30 组 OpenVDB 爆炸火云铺满 2.39:1 宽银幕。

---

## 3. 目录结构

```text
projects/doomsday-droplet-v3-astra/
├── CONTRACT.md                  # 空间坐标系与水滴/旗舰原始契约
├── src/
│   ├── spaceship_gen_b43.py     # Blender 4.3 适配的程序化星舰生成器
│   ├── build_fleet_library.py   # 8 大硬科幻舰级资产库构建（支持 NASA 3D Resources）
│   ├── climax_v2_fx.py          # 等离子尾迹、爆裂穿刺、残骸与火云特效模块
│   ├── CLIMAX_FX_API.md         # 高潮特效模块 API 契约
│   ├── build_film_48s_v2.py     # 48 秒 1,152 帧主工程总装
│   ├── build_act6b_v3.py        # Act 6B V3 全屏毁灭炼狱终幕重制（50 破舰 + 864 残骸 + 30 VDB）
│   ├── make_audio_48s_v2.py     # 48.00s / 48 kHz 立体声原创配乐与真空死寂/爆破音效
│   └── render_worker_v2.py      # Cycles OptiX + GPU OIDN 分段断点续渲器
├── output/
│   └── film_48s_v3_qa.json      # 1,152 帧全片解码、黑帧与响度终检报告
└── README.md
```

---

## 4. 一键复现（Quickstart）

```bash
cd projects/doomsday-droplet-v3-astra

# 1. 构建 8 舰级硬科幻舰队库（可选先从 github.com/nasa/NASA-3D-Resources 获取开源套件）
blender -b --factory-startup -P src/build_fleet_library.py

# 2. 合成 48.00s / 48 kHz 立体声原声母带（含 22.38-23.00s 绝对真空死寂）
python3 src/make_audio_48s_v2.py

# 3. 装配 48 秒主工程 + V3 Act 6B 终幕炼狱场景
blender -b --factory-startup -P src/build_film_48s_v2.py
blender -b --factory-startup -P src/build_act6b_v3.py

# 4. NVIDIA GPU Cycles OptiX 渲染 1,152 帧（1920×804 2.39:1 / 96 SPP）
blender -b doomsday_48s_v2.blend -P src/render_worker_v2.py -- --start 1 --end 1152 --samples 96
```
