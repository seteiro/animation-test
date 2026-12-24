# 《圣诞小红章鱼的礼物工坊 · Preparing Christmas Gifts》— MiniMax-M4 多代理 3D 皮克斯动画短片

## 项目概览
- **主题灵感**：致敬 `@Ronny_MiniMax` 圣诞预告推文 *"Preparing Christmas gifts for all MiniMax subscribers. Stay tuned!"*、`@Shijie_MiniMax` 评论 *"我猜不止一个🫣"* 以及 `@Shijie_MiniMax` / `@YeYu_Yours` 2026 官方圣诞小红章鱼徽章形象。
- **创作模型**：全部 3D 建模、绑定、材质、动画、镜头、灯光、物理审计与配乐代码均由 **MiniMax-M4（最高推理档位 `effort=high` / MAX）** 多代理并行编写，零外部 3D 模型、零外部音频、零外部商业贴图。
- **成片规格**：`1920×1080` · `24 fps` · `720 帧 (30.000 s)` · Blender 4.3.2 Cycles OptiX（AgX Medium High Contrast + GPU OIDN）· 48 kHz 立体声电影配乐 + 精准 Foley。

## 多代理并行生产架构（6 路核心 M4 + 精修轮）
1. **契约冻结 (`src/film_spec.py`)**：冻结 30s 6 镜头分镜、工作台物理包络 (`BENCH_Z=0.820`)、19 根统一骨骼与可达性数学契约 (`Gift #2 0.140m + Gift #3 0.130m -> Z=1.090 + reach 0.305 = 1.395` 严丝合缝够树顶星)。
2. **角色师 (`src/mod_red_octopus.py`)**：42/42 自测全 PASS；Pop Mart 盲盒哑光软胶质感圣诞小红章鱼，还原小飞象圆耳鳍、奶油白眼眶深棕星星眼、白斜杠腮红、奶白蓬松圣诞帽（带发光暖金四角星徽章）、前侧双灵活触手臂、底部圆润短触手脚与 5 套程序化表情图集。
3. **道具师 (`src/mod_gifts_and_stage.py`)**：30/30 自测全 PASS；`For MiniMax Subscribers` 烫金立式贺卡、中空可开合弹飞 `Gift #1`、拉丝黑金 `RESET CARD (100% QUOTA)`、折射多面体 `M4` 水晶核心、`@Shijie_MiniMax` 原徽章绿金三金星雪花球（内藏迷你圣诞小红章鱼）、`Gift #2/#3`、互动桌面圣诞树与 3D 暖金 `Merry Christmas / Stay Tuned · MiniMax` 立体字。
4. **配乐师 (`src/make_soundtrack.py`)**：15/15 自测全 PASS；纯 Python 标准库合成 30.000s 立体声配乐（壁炉噼啪 + 经两套独立 ABC 乐谱逐音符核对 & Goertzel 100% 音准验收的圣诞旋律 + `f270` 盒盖弹簧 `BOING!` + `f390` 灵光一闪 `DING!` + `f568` 屏息 / `f572` +52.4dB 爆发 + *We Wish You a Merry Christmas* 终曲）。
5. **动画师 A & B (`src/acting_act1.py`, `src/acting_act2.py`)**：23/23 + 11/11 全 PASS；`f1..f355` 疯狂塞礼 + 坐盒盖被“啵”弹飞摔屁股墩 + 圣诞帽盖眼；`f356..f720` 推开帽子灵光一闪“不止一个！”→ 推叠 `Gift #2/#3` → 放顶星爆发 → `RESET CARD`/`M4` 悬浮旋转 + 星星眼招手。
6. **导演与物理审计 (`src/build_film.py`, `tools/contact_audit.py`, `src/render_film.py`)**：复用百年玩具工坊场景、6 台电影机位（Shot 6 精修 33mm 电影海报构图）、`f572` 全屋情绪灯光联动、`contact_audit.py` **68 PASS / 0 FAIL / 0 WARN**。

## 复现命令
```bash
# 1. 重建终版红章鱼工程并审计 (纯 CPU, ~45s)
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P src/build_film.py -- --hero red_octopus
/Applications/Blender.app/Contents/MacOS/Blender -b red_octopus_christmas_short.blend -P tools/contact_audit.py -- --report output/audit_report_red_octopus.json

# 2. 生成 30s 立体声配乐
python3 src/make_soundtrack.py

# 3. OptiX GPU 渲染 720 帧并合成 1080p MP4
# (Windows RTX 5070 Ti 或 Colab GPU 运行 render_colab_optix.py)
ffmpeg -y -framerate 24 -i frames/frame_%04d.png -i output/maiyatang_christmas_30s.wav \
  -c:v libx264 -preset slow -crf 19 -maxrate 16M -bufsize 32M -pix_fmt yuv420p -movflags +faststart \
  -c:a aac -b:a 192k -ar 48000 -ac 2 -shortest red-octopus-christmas-m4-圣诞小红章鱼礼物工坊.mp4
```
