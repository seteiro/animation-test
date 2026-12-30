# 《龙族 · 四女主》纯血阴天废墟电影短片（Dragon Raja · Four Heroines）

> 世界如此辽阔，却容不下一个平凡的梦。  
> 愿有人在废墟之上，为你燃起整个白昼。
>
> （四女主高燃群像：**诺诺 / 夏弥 / 零 / 上杉绘梨衣** · 现代极简日常穿搭 × 冷银灰阴天废墟写实光影 × 巨兽尺度反差 + 单点极致冷暖能量爆发）

![Dragon Raja Four Heroines v3 Showcase](docs/showcase_four_heroines_v3.jpg)

## 成片规格 / Frozen Spec
- **成片预览**：[`demos/dragonraja-four-heroines-preview.mp4`](../../../demos/dragonraja-four-heroines-preview.mp4)（720p 预览）｜母版 `1920×1080 @ 24fps` · `38.00s` · `912` 帧 · H.264 High + 44.1 kHz 立体声 AAC
- **双引擎零浪费分工**：
  - **Midjourney v8.2**（`--ar 16:9 --hd --raw --p <profile> --v 8.2`）：可见真实浏览器自动化批量定妆并自动落盘全部原始 prompt 与 `--` 参数
  - **官方 MiniMax-H3 V2（`768P` 主力 + `2K` 峰值镜）**：承接所有刀剑爆发、废墟纵跃、巨型光翼展开与体积烈焰镜头（3D 空间物理遮挡与尘烟粒子稳健）
  - **Google AI Studio · Gemini Omni 1.2 Flash**：承接开场青铜巨龙静默对峙与终幕清晨废墟凝望特写（高帧保真锁首帧、极速出片）
- **后期管线**：[`src/assemble_v3.py`](src/assemble_v3.py)（Blender 4.3+ 三通道：VSE 阻尼冲击震动与光学白闪 → CPU Compositor 阴天冷灰低饱和校准 + 节制 `FOG_GLOW` 辉光与横向光丝 → 叠加无泛光水印字幕与立体声母带）
- **完整提示词与参数表**：[`prompts.json`](prompts.json)
- **QA 验收**：[`output/audit_v3_report.json`](output/audit_v3_report.json)（`912 / 912` 帧 · `0` 中途黑帧 · `0` 卡顿静帧窗口 · 全镜 1:1 像素复核通过）

## 8 镜四女主节奏结构 / Shot Breakdown
1. **Shot 1 (`00:00–00:05`) · 诺诺 × 青铜巨龙**（`Gemini Omni 1.2`）：深炭黑风衣白衬衫诺诺立于阴天现代天台边缘，与浓雾高楼间庞大青铜巨龙静默对峙（`世界如此辽阔，却容不下一个平凡的梦`）
2. **Shot 2 (`00:05–00:10`) · 诺诺 熔金火刃横斩**（`MiniMax-H3 768P`）：Drop 1 卡点重爆，钢刃横于眉眼下方，一道炽烈熔金火线切裂冷灰阴天画面
3. **Shot 3 (`00:10–00:14.5`) · 夏弥 废墟纵跃 90° 深渊俯冲**（`MiniMax-H3 768P`）：米白粗针织开衫夏弥双目亮起冰白雷芒，踏碎天台混凝土爆裂纵跃，切入 90° 上帝视角摩天楼深渊俯冲持冰晶长剑
4. **Shot 4 (`00:14.5–00:19.5`) · 夏弥 冰晶阔剑斩碎天台**（`MiniMax-H3 768P`）：低仰广角疾冲挥斩，冰晶阔剑劈出凛冽冰雾扇弧与漫天飞溅碎石
5. **Shot 5 (`00:19.5–00:24`) · 零 × 雪白巨狼体积龙炎**（`MiniMax-H3 768P` · `v3` 空间锁定修复版）：白发水手服零稳坐高楼边缘背景风车阵，身旁巨型雪白龙狼闭眼蓄力 → `21.12s` 猛睁黄金竖瞳 → `21.58s` 爆出带暖橙环境漫反射的体积烈焰喷流与飞溅火星
6. **Shot 6 (`00:24–00:28.5`) · 零 天台爆裂展开巨型光翼**（`MiniMax-H3 768P`）：`25.92s` 圣光震波爆裂腾空，满屏纯银白羽翼在废墟摩天楼上空猛然张开、白羽漫天飞舞
7. **Shot 7 (`00:28.5–00:33.25`) · 绘梨衣 2K 断桥熔金弧斩**（`MiniMax-H3 2K`）：米白连帽卫衣绘梨衣在断裂高架桥上疾冲拉出 `30.92s` 全片最高潮熔金等离子刀弧
8. **Shot 8 (`00:33.25–00:38`) · 绘梨衣 清晨废墟静默凝望**（`Gemini Omni 1.2`）：情绪骤静，粗毛衣绘梨衣在冷晨废墟窗边静静回眸，一缕淡暖晨光轻拂脸颊（`愿有人在废墟之上，为你燃起整个白昼。`）

## 工程迭代实录 / Engineering Notes (`v1 → v2 → v3`)
- **影调密码反演**：摒弃传统游戏 CG 饱和滤镜，锁死「现代极简日常穿搭 × 阴天冷银灰低饱和底色（`sRGB luma ~126–142, sat ~0.16–0.18`）× 单点极热/极冷能量反差」，并用 Blender CPU 合成器统一跨引擎观感。
- **反穿模空间锁定实战（`v2 → v3`）**：`v2` 中镜头 5 提示词要求巨兽「抬头咆哮」，导致前景狼嘴在 2D 画面上直接抬升穿过左上角零的头部；`v3` 改为显式空间锚定（巨兽头部锁死右下低位绝不抬起遮挡人物 + 改为体积龙炎眼眸爆燃）并切换 `MiniMax-H3 768P`，彻底实现 **0 穿模 + 真实白毛火光反照**：

![Shot 5 Anti-Clipping Fix v2 vs v3](docs/shot5_v2_vs_v3_antipenetration.jpg)

## 快速复现 / Quick Start
```bash
cd ai-video/dragon-raja/four-heroines

# 1. 合成 38.00s 立体声配乐 + 精准踩点电影音效（需自行准备合规 NCS 音乐文件）
python3 src/prep_audio_v3.py --bgm ./assets/whywelose.mp3 --out ./assets/master_v3_38s.wav

# 2. Blender 4.3+ 三通道 1080p 光学辉光与冲击震动总装配
blender -b --python src/assemble_v3.py -- \
  --clips-dir ./clips --assets-dir ./assets --out ./dragonraja_four_heroines_v3_1080p.mp4

# 3. 全 912 帧自动防黑帧 / 防卡顿 QA 审计
blender -b --python src/audit_v3.py -- \
  --video ./dragonraja_four_heroines_v3_1080p.mp4 --out-dir ./qa_v3
```

## 免版权音乐署名 / Music Credit
- `Music provided by NoCopyrightSounds: Cartoon, Jéja - Why We Lose (feat. Coleman Trapp) [NCS Release]`
