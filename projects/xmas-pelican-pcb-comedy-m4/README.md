# 《鹈鹕被液压机按成圣诞 PCB》· Xmas Pelican PCB Comedy (MiniMax-M4 MAX)

一部由 **100% 纯血 MiniMax-M4 (`--effort max`)** 多代理并行纯代码打造的 **30 秒皮克斯风 3D 喜剧短片**（`1920×1080 · 30 fps · 900 帧 · Blender 4.3 Cycles OptiX + AgX · 48 kHz 立体声配乐与 Foley · 零画面文字/字幕`）。

> 🎬 **720p 预览**：[`../../demos/xmas-pelican-pcb-comedy-m4-preview.mp4`](../../demos/xmas-pelican-pcb-comedy-m4-preview.mp4)  
> 🖼️ **6 关键帧 QA 拼图**：[`../../demos/xmas-pelican-pcb-comedy-m4-qa.png`](../../demos/xmas-pelican-pcb-comedy-m4-qa.png)

![6 Keyframe QA Contact Sheet](../../demos/xmas-pelican-pcb-comedy-m4-qa.png)

---

## 1. 冻结制作规格（Frozen Spec）

| 维度 | 冻结规格 |
|---|---|
| **模型与推理档位** | **MiniMax-M4 (`--effort max`)** · 全部角色、舞台、表演、运镜、审计与声画模块独立完成 |
| **时长 / 分辨率 / 帧率** | **30.00 s · 1920×1080 · 30 fps · 900 帧**（全程零画面文字/字幕） |
| **渲染与色彩** | Blender 4.3 Cycles **OptiX** + GPU OpenImageDenoise + BURLEY SSS + AgX + Fog Glow 柔晕 |
| **3D 英雄角色** | 100% 程序化细分曲面构建：蓬松层叠白羽圣诞帽鹈鹕 + 镀铬金刚架迷你单车（31 根纯 FK 骨骼，零 Driver） |
| **真实硬件 PCB** | 第 4–5 幕直接导入独立硬件仓 [`seteiro/hardware-test`](https://github.com/seteiro/hardware-test/tree/main/pcb/02-xmas-pelican-bike-light) 中的真实双层 PCB 模型 `xmas_pelican.glb`（31 个网格，131.5 × 108.1 mm，ENIG 沉金 + 深绿阻焊），6 颗真焊盘 LED（`D1–D6`）、光敏电阻 `LDR1` 与 `J1` USB-C 全部对齐 `components_manifest.json` |
| **音频与震动定稿** | **84 BPM 慵懒圣诞爵士三重奏**（Rhodes 电钢 + 拨弦大贝斯 + 柔铃）× **方案 C 震撼轰隆隆**（6.0s 天暗大片铜管滚雷 + 重工业压机轰鸣与两波 C0 整屏剧震；11.0–11.4s 暴跌 `55.3 dB` 喜剧死寂气口；11.67s 砸地 `+22.8 dB` 钢砸实木桌爆裂 + 2 帧冲击闪白与 `+5.5%` 剧震） |
| **独立审计门禁** | `tools/contact_audit.py`：**48 PASS / 0 FAIL**（零 FONT、零 Driver、零 NaN、轮胎贴地、压板/换板无缝切换、真 PCB 零漂移、6 LED 焊盘精度、USB-C 与遮光帽零穿模、6 关键帧全在 NDC 安全区） |

---

## 2. 五幕 30 秒喜剧分镜（900 帧 @ 30 fps）

1. **Act 1（f1–f180｜0.0–6.0 s）臭美进场**：蓬松白羽圣诞帽鹈鹕骑镀铬迷你单车神气蹬入暖橡木工作台中央，f90 展翅翘头炫技，落地歪头臭屁一笑，84 BPM 慵懒圣诞爵士相伴。
2. **Act 2（f181–f330｜6.0–11.0 s）危机降临**：6.03s 光线骤暗、巨型矩形黑影罩顶，大片滚雷与重工业液压轰鸣炸响、整屏两波剧震；急刹吱呀、抬头张望、拉丝钢 + 深绿警示条液压压板压入画面，鹈鹕针尖眼缩瞳发抖。
3. **Act 3（f331–f450｜11.0–15.0 s）喜剧猛砸**：0.4 秒死寂气口后，f350 重型压板垂直砸平（2 帧冲击闪白 + `+5.5%` 剧震 + 钢砸实木桌滚雷余震），f351 在压板遮挡下无缝硬切真 PCB，18 颗 0805 贴片电阻与银色焊锡珠弹飞，四周迸出金黄火花与白松香烟。
4. **Act 4（f451–f660｜15.0–22.0 s）反转揭晓**：气压泄气 `PSSSSHT`，压板平稳升起退出画面，桌面平躺真实 `xmas_pelican.glb` 双层圣诞 PCB，镜头切入 3/4 微距展示沉金反光与丝印细节。
5. **Act 5（f661–f900｜22.0–30.0 s）通电高光收尾**：色温转入温馨圣诞夜、背景彩灯 Bokeh 亮起；黑色编织 USB-C 滑入插紧尾部 `J1`（`CLICK`），哑光黑金属遮光帽扣上胸口 `LDR1`（`CLINK`），f780 `DING!` 点亮 6 颗真实焊盘 LED（`D1` 冷白大灯+体积光束、`D2` 深红尾灯、帽檐 `D3–D6` 按圣诞节拍交替闪烁）优雅收尾。

---

## 3. 目录结构

```text
projects/xmas-pelican-pcb-comedy-m4/
├── assets/
│   └── README.md                        # 硬件 PCB 模型位于 seteiro/hardware-test（拉取与环境变量说明）
├── src/
│   ├── film_spec.py                     # 单一冻结契约（坐标映射、节拍、边界）
│   ├── mod_pelican_bike.py              # 程序化 3D 鹈鹕 + 镀铬迷你单车 + 31 骨 FK 绑定
│   ├── mod_workbench_press_pcb.py       # 橡木工作台 + 液压机 + 真实 GLB + 6 LED + 特效
│   ├── acting_acts123.py                # 第 1–3 幕表演动画与砸扁硬切
│   ├── acting_acts45.py                 # 第 4–5 幕压板抬升、USB-C、遮光帽与 6 LED 闪烁
│   ├── build_film.py                    # 五幕电影运镜、灯光情绪弧线、柔晕后期与总装
│   ├── render_5070ti_optix.py           # Cycles OptiX + GPU OIDN 关键帧 / 全片渲染器
│   ├── make_soundtrack_cozy_jazz.py     # 定稿 84 BPM 慵懒圣诞爵士 + 方案 C 震天轰隆隆
│   ├── make_soundtrack.py               # 备选经典配乐版本
│   └── mux_cozy_jazz_m4.py              # C0 连续双波屏幕震动 + 冲击闪白 + AAC 封装
├── tools/
│   └── contact_audit.py                 # 50 项独立纯 CPU 物理接触与真 PCB 审计器
├── output/
│   └── audit_report.json                # 正式审计报告（48 PASS / 0 FAIL）
└── README.md
```

---

## 4. 一键复现（Quickstart）

所有命令均在 `projects/xmas-pelican-pcb-comedy-m4/` 目录内使用相对路径执行：

```bash
cd projects/xmas-pelican-pcb-comedy-m4

# 0. 获取伴生硬件仓中的真实 PCB 模型（或设置 XMAS_PELICAN_HARDWARE_DIR 指向本地 hardware-test 克隆）
curl -L -o assets/xmas_pelican.glb \
  https://raw.githubusercontent.com/seteiro/hardware-test/main/pcb/02-xmas-pelican-bike-light/build/xmas_pelican.glb
curl -L -o assets/components_manifest.json \
  https://raw.githubusercontent.com/seteiro/hardware-test/main/pcb/02-xmas-pelican-bike-light/build/components_manifest.json

# 1. 构建完整 900 帧总装工程（含真实 xmas_pelican.glb）
blender -b --factory-startup -P src/build_film.py

# 2. 纯 CPU 50 项独立物理与真 PCB 审计（目标 0 FAIL）
blender -b --factory-startup -P tools/contact_audit.py -- \
  --blend xmas_pelican_m4.blend \
  --report output/audit_report.json

# 3. 零外部音频依赖：合成 30.000s / 48kHz 84 BPM 慵懒圣诞爵士 + 方案 C 震撼轰隆隆
python3 src/make_soundtrack_cozy_jazz.py

# 4. NVIDIA GPU Cycles OptiX 先出 6 张验收关键帧（90/260/370/540/740/860）
blender -b xmas_pelican_m4.blend --factory-startup --python-exit-code 1 \
  -P src/render_5070ti_optix.py -- \
  --mode keyframes --outdir ./keyframes --samples 48 --device OPTIX

# 5. 全片 900 帧 1080p 30fps OptiX 渲染并封出无声母带
blender -b xmas_pelican_m4.blend --factory-startup --python-exit-code 1 \
  -P src/render_5070ti_optix.py -- \
  --mode full --start 1 --end 900 --outdir ./frames --samples 48 --device OPTIX \
  --mp4 ./output/xmas_pelican_m4_silent.mp4

# 6. 施加双波 C0 镜头剧震 + 2 帧冲击闪白并与音轨合成最终成品 MP4
python3 src/mux_cozy_jazz_m4.py
```
