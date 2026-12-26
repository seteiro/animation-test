# 🚀 Sci-Fi Day 03 / 30 · Arrakis · Shai-Hulud Rising (Dune V3)

> **科幻 Day 30 系列 · Day 03 / 30** ｜ ← 上一期：[Day 02 · 《三体 · 末日之战：木星舰队与水滴》V3](../doomsday-droplet-v3-astra/) ｜ 下一期：*Day 04 · Coming Soon*

**《沙丘 · 厄拉科斯：沙虫觉醒》— 48 秒 2.39:1 电影级纯代码 3D 科幻短片**

> **Model & Creative Stack / 模型与创作栈**：**Astra (MAX)** 多代理协同（场景工程 + 流体沙粒物理 + 摄影飞行 + 48 秒原创配乐与 Foley）· **Blender 4.3 / 4.5 Cycles OptiX** + **NVIDIA Newton 1.9.0 (`SolverImplicitMPM` on Warp)** + **OpenVDB** + **Poly Haven CC0 2K 真实扫描沙地贴图**

- 🎬 **成片预览**：[`../../demos/dune-arrakis-v3-astra-preview.mp4`](../../demos/dune-arrakis-v3-astra-preview.mp4)
- 🖼️ **24 格全片巡检**：[`../../demos/dune-arrakis-v3-astra-qa.png`](../../demos/dune-arrakis-v3-astra-qa.png)
- 🖼️ **6 镜 1:1 英雄定妆总览**：[`previews/v3_6hero_showcase.jpg`](previews/v3_6hero_showcase.jpg)
- ✅ **防冻结运动质检报告**：[`output/motion_qa_report.json`](output/motion_qa_report.json)（`passed: true` · `1,152` 帧 · `0` 冻结窗口 · `0` 解码错误）

---

## Frozen Spec / 冻结规格

| 维度 | 规格 |
|---|---|
| **画幅与帧率** | `1920×804`（2.39:1 CinemaScope）· `24.000 fps` · `1,152` 帧 · 精确 `48.000 s` |
| **镜头结构** | 15 镜 · 14 刀硬切（`S01`–`S15`），与 48 秒原声 0 ms 帧级对齐 |
| **渲染与色彩** | Blender 4.3 / 4.5 Cycles `OPTIX` · `96 SPP`（Adaptive `0.01` / min `24`）· `OPENIMAGEDENOISE`（GPU）· `AgX - Medium High Contrast`（Exposure `-0.10`）· BT.709 |
| **物理仿真** | **NVIDIA Newton 1.9.0 `SolverImplicitMPM`**（`deck_flood_mpm` + `tooth_bite_mpm` 171,120 隐式 Drucker-Prager 沙粒）+ **225,000 槽位 360° 沙瀑** + **4 组 OpenVDB 半精度体积尘雾** + **Bullet 履带与碎板刚体** |
| **活体生物绑定** | 60 m 直径沙虫 **1,440 颗独立晶牙**（Geometry Nodes 三波蠕动，牙根锁死）+ 12 节虫环 4.5% 呼吸脉动 |
| **声音与配乐** | 纯 Python 合成 48.000 s / 48 kHz 立体声原创配乐与 Foley（`-15.0 LUFS` / `13.9 LU` LRA / `-2.1 dBTP`，42.0 s 处保留 180 ms 绝对静默切入残局） |
| **材质纹理** | 程序化工业风化金属 + **Poly Haven CC0 2K 真实扫描沙地**（`dense_sand` / `aerial_sand` + `goegap_2k.hdr`）+ 全片贴地跃移风沙薄雾 |

---

## Directory Layout / 项目目录

```text
projects/dune-arrakis-v3-astra/
├── README.md                          # 本文件
├── PROMPT.md                          # 15 镜分镜、V1→V3 演进与冻结契约
├── src/
│   ├── build_dune_assets_v2.py        # 纯代码英雄资产库（60m 采矿车 + 双扑翼机 + 60m 沙虫）
│   ├── build_dune_48s_v3.py           # 15 镜总装配、Bullet 刚体、灯光与 --verify 断言
│   ├── dune_terrain_fx_v3.py          # 真实扫描沙纹、全片风沙跃移、VDB 与点云着色器
│   ├── flight_and_cameras_v3.py       # 15 机位与双扑翼机 6DoF 气动轨迹解算器（兼容 Blender 4.5 Slotted Actions）
│   ├── living_sandworm_v3.py          # 1,440 颗晶牙三波蠕动 + 虫环呼吸脉动绑定
│   ├── sim_newton_sand_v3.py          # 6 域沙粒解算（NVIDIA Newton Implicit MPM + Warp 弹道沙瀑）
│   ├── bake_dust_vdbs_v3.py           # 4 组 OpenVDB 半精度风沙雾烘焙（兼容 OpenVDB 12）
│   ├── render_worker_dune_v3.py       # 单镜/验证包 Cycles 渲染入口
│   ├── render_worker_optix_parallel.py# 多进程并行 + 原子写入 + >=50KB 断点续渲 Worker
│   └── make_dune_audio_48s.py         # 48.000s / 48kHz 原创配乐与 Foley 合成器
├── tools/
│   └── qa_motion_v3.py                # 独立防冻结运动 QA（逐秒 MAD + 1:1 英雄帧提取）
├── previews/
│   └── v3_6hero_showcase.jpg          # 6 镜 1:1 英雄定妆总览
└── output/
    └── motion_qa_report.json          # 终版成片防冻结 QA 验收报告
```

---

## Quickstart / 复现指南

### 前置依赖
- **Blender 4.3.2 或 4.5.0**（推荐 4.5.0，支持 RTX 50 系列 Blackwell 原生 GPU OIDN）
- **Python 3.11+** + `numpy` + `opencv-python-headless` + `warp-lang` + `newton`（无 GPU 时 `sim_newton_sand_v3.py` 亦支持 `--backend numpy`）
- **FFmpeg**
- **CC0 纹理（需自行下载到 `./assets/textures/`）**：Poly Haven `dense_sand`（diff / nor_gl / rough 2K）、`aerial_sand`（diff / nor_gl / rough 2K）与 `goegap_2k.hdr`

### 分步复现（全部相对路径）

```bash
cd projects/dune-arrakis-v3-astra

# 1. 构建英雄资产库（60m 香料采矿车 + 双扑翼机 + 60m 沙虫）
blender -b --factory-startup --python-exit-code 1 -P src/build_dune_assets_v2.py -- \
  --out-blend ./assets/dune_assets_v2.blend

# 2. 合成 48.000s / 48kHz 立体声原创配乐与 Foley
python3 src/make_dune_audio_48s.py

# 3. 装配 15 镜 V3 工程并运行冻结断言复检（验证 15 机位、F865 双钩挂、S15 4.2m 缓推）
blender -b --factory-startup --python-exit-code 1 -P src/build_dune_48s_v3.py -- \
  --work-dir . \
  --assets-blend ./assets/dune_assets_v2.blend \
  --tex-dir ./assets/textures \
  --rigid-cache ./rigid_cache_v3.json \
  --out-blend ./dune_arrakis_48s_v3.blend

blender -b ./dune_arrakis_48s_v3.blend --factory-startup --python-exit-code 1 \
  -P src/build_dune_48s_v3.py -- --verify

# 4. 烘焙 6 个沙粒域（NVIDIA Newton CUDA Implicit MPM + 225k 360° 沙瀑）
for dom in macro_bounce tread_rooster deck_flood_mpm tooth_bite_mpm maw_waterfalls aftermath_sand; do
  python3 -u src/sim_newton_sand_v3.py \
    --domain "$dom" --backend auto \
    --rigid-cache ./rigid_cache_v3.json --out-dir ./sand_cache
done

# 5. 烘焙 4 组 OpenVDB 半精度风沙雾
for cache in dust_collar_v3 jet_dust_v3 throat_blowback_v3 impact_wall_v3; do
  blender -b --factory-startup --python-exit-code 1 -P src/bake_dust_vdbs_v3.py -- \
    --cache "$cache" --out-dir ./vdb_cache
done

# 6. OptiX GPU 原子并行渲染（支持多进程按镜头切分与 >=50KB 断点续渲）
blender -b ./dune_arrakis_48s_v3.blend --factory-startup --python-exit-code 1 \
  -P src/render_worker_optix_parallel.py -- \
  --work-dir . --shots "S01,S02,S03,S04,S05,S06,S07,S08,S09,S10,S11,S12,S13,S14,S15" \
  --out-dir ./frames --samples 96 --adaptive 0.01 --min-samples 24 --threads 8

# 7. 压制成片 + 强制防冻结运动 QA
ffmpeg -y -framerate 24 -i ./frames/frame_%04d.png -i ./output/dune_arrakis_48s.wav \
  -c:v libx264 -profile:v high -level:v 4.1 -crf 15 -preset slow -pix_fmt yuv420p \
  -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv \
  -c:a aac -b:a 256k -ar 48000 -ac 2 -movflags +faststart -shortest \
  ./output/dune_arrakis_48s_v3_final.mp4

python3 tools/qa_motion_v3.py ./output/dune_arrakis_48s_v3_final.mp4 \
  --master --out-dir ./output/master_qa
```

---

## Verification / 验收摘要

- **防冻结运动门禁**（`tools/qa_motion_v3.py --master`）：全部 48 秒无任何超过 `1.5 s` 的静止窗口（`freeze_windows: []`），`S15` 结尾残局（`042–047 s`）每秒 `RGB MAD` 稳定在 `0.80–0.91`，`1,152` 帧零解码错误。
- **结构与碰撞断言**（`build_dune_48s_v3.py --verify`）：15 台相机与时间线硬切标记逐帧精确对齐、`HARV_PLATE_RL_HOOK_A/B` 精确于 `F0865` 与沙虫晶牙首次钩挂、1,440 颗活体晶牙牙根锁定零脱落、`S15` 沿光轴平稳推进 `4.200 m`。
- **1:1 原图人工终审**：对成片解码的 6 张原生 `1920×804` 英雄帧（`S02 F0076`、`S06 F0432`、`S11 F0768`、`S13 F0865`、`S14 F0914`、`S15 F1080`）逐张核验通过。
