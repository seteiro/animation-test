# ============================================================================
#  film_spec.py — 《麦芽糖的圣诞礼物工坊 · Preparing Christmas Gifts》冻结契约
#  主题致敬 @Ronny_MiniMax: "Preparing Christmas gifts for all MiniMax subscribers. Stay tuned!"
#  主角: MiniMax 官方桌宠「麦芽糖」(octopus-girl-v2) 3D Pop Mart / 粘土人高定手办版
#  单位: 米, Z向上, Blender 4.3, 24 fps, 720 帧 (30.000 s)
# ============================================================================
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLENDER_BIN = "/Applications/Blender.app/Contents/MacOS/Blender"
WORKSHOP_SRC = os.path.join(PROJECT_ROOT, "src", "workshop_env")
REF_FRONT = os.path.join(PROJECT_ROOT, "refs", "maiyatang_front.png")
REF_SHEET = os.path.join(PROJECT_ROOT, "refs", "maiyatang_sheet.png")

FPS = 24
TOTAL_FRAMES = 720
DURATION = 30.0

# 复用百年玩具工坊的胡桃木工作台平面
BENCH_Z = 0.820
BENCH_X_MIN, BENCH_X_MAX = -1.20, 0.90
BENCH_Y_MIN, BENCH_Y_MAX = -0.02, 0.92

# ----------------------------------------------------------------------------
# 1. 冻结主角「麦芽糖」空间尺寸与骨骼契约 (Pop Mart / Nendoroid 2.2 头身比例)
# ----------------------------------------------------------------------------
MAIYATANG_SPEC = {
    "height_head": 0.275,     # 鞋底(0.000) -> 头顶发冠(0.275), 双丸子顶约 0.295, 圣诞帽顶约 0.345
    "head_radius": 0.062,     # 圆润可爱大头半径 (~0.124m 宽)
    "shoulder_z": 0.128,      # 肩关节离鞋底高度
    "arm_len": 0.095,         # 单臂长 (肩->指尖)
    "reach_z": 0.305,         # 踮脚上举指尖最高离鞋底高度 (与 Gift#2+#3 叠加后 1.090+0.305=1.395 严格吻合星心!)
    "start_pos": (-0.24, 0.44, BENCH_Z),  # 开场站在 Gift #1 左侧
}

MAIYATANG_BONES = [
    "Root",            # 鞋底中心局部锚点 (世界平移与朝向统一打在 Rig Object 的 location / rotation_euler.z!)
    "Pelvis",          # 身体重心 (挤压拉伸核心)
    "Torso",           # 上身 (粉白圣诞镶边小外套 + 红围巾)
    "Head",            # 头部 (大琉璃眼 + 吸盘双丸子 + MiniMax 波形发卡)
    "SantaHat",        # 独立小圣诞帽骨骼 (可歪戴、f296 滑落遮眼、f372 推回!)
    "HairCurl_L",      # 左侧大卷章鱼触手发辫 (弹性跟随)
    "HairCurl_R",      # 右侧大卷章鱼触手发辫
    "HairBack_L",      # 后左章鱼触手发辫
    "HairBack_R",      # 后右章鱼触手发辫
    "Arm_L_Upper", "Arm_L_Lower", "Hand_L",
    "Arm_R_Upper", "Arm_R_Lower", "Hand_R",
    "Leg_L", "Foot_L",
    "Leg_R", "Foot_R",
]

# 表情自定义属性 (挂载在 Maiyatang_Rig 对象 obj["expr_*"] 上, Blender 4.3 简单表达式驱动, 无需 autoexec)
# expr_mode:
#   0 = cute_normal (水灵大眼 + 甜美微笑)
#   1 = puffed_effort (使劲鼓腮帮子 + 眯紧眼 > <)
#   2 = dizzy_oof (摔倒晕乎乎/委屈眼 + O 型小嘴)
#   3 = idea_spark (灵光一闪亮眼 + 波形发卡高光)
#   4 = star_happy (璀璨星星大眼 + 开心大笑)
# eye_blink: 0.0 (睁开) .. 1.0 (闭眼)
# clip_glow: 0.2 (常态微亮) .. 2.5 (灵光一闪 / 结尾爆发高亮!)

# ----------------------------------------------------------------------------
# 2. 冻结桌面圣诞礼物打包舞台与彩蛋道具坐标 (严格数学防穿模 + 可达包络标定)
# ----------------------------------------------------------------------------
GREETING_CARD = {
    "name": "Prop_GreetingCard",
    "size": (0.20, 0.014, 0.12),
    "pos": (-0.56, 0.16, BENCH_Z),   # 前景左前立式烫金贺卡, 朝向镜头可读 "For MiniMax Subscribers"
    "yaw_deg": 18.0,
}

# 主礼盒 Gift #1 (绯红金丝带, 分离盒身与盒盖, 可开合/鼓胀/弹簧弹飞麦芽糖!)
GIFT_1 = {
    "base_name": "Prop_Gift1_Base",
    "lid_name": "Prop_Gift1_Lid",
    "size": (0.22, 0.22, 0.15),      # 盒身 0.125 + 盒盖 0.035 (含重叠), 闭合总高 0.150
    "pos": (0.00, 0.44, BENCH_Z),    # 舞台正中央
    "lid_closed_z": BENCH_Z + 0.125, # 盒盖闭合底沿基准 Z
}

# 3 件往 Gift #1 里塞的社区彩蛋宝物 (初始整齐排在工作台右前/左前待打包)
RESET_CARD = {
    "name": "Prop_ResetCard",
    "size": (0.115, 0.072, 0.006),   # 奢华拉丝鎏金 "MINIMAX · RESET CARD · 100% QUOTA"
    "start_pos": (-0.28, 0.22, BENCH_Z + 0.003),
    "inside_pos": (0.00, 0.44, BENCH_Z + 0.085),
    "finale_pos": (0.00, 0.44, BENCH_Z + 0.340),  # 结尾飘浮在 Gift #1 上空缓慢旋转发光!
}

M4_CORE = {
    "name": "Prop_M4Core",
    "diameter": 0.082,               # 发光多面体水晶核心 + 浮动 M4 金环
    "start_pos": (-0.10, 0.20, BENCH_Z + 0.041),
    "inside_pos": (-0.03, 0.46, BENCH_Z + 0.105),
    "finale_pos": (-0.14, 0.34, BENCH_Z + 0.260),
}

MINI_GLOBE = {
    "name": "Prop_MiniSnowGlobe",
    "diameter": 0.074,               # 迷你水晶雪花球
    "start_pos": (0.12, 0.20, BENCH_Z + 0.037),
    "inside_pos": (0.04, 0.42, BENCH_Z + 0.112),
    "finale_pos": (0.15, 0.24, BENCH_Z + 0.037),
}

# "不止一个!" 的另外两个圣诞礼盒 (在 Act 2 被麦芽糖推来叠在圣诞树左旁构成攀登台阶!)
GIFT_2 = {
    "name": "Prop_Gift2_Emerald",
    "size": (0.19, 0.19, 0.14),      # 祖母绿金丝带, 挂牌 "Gift #2"
    "start_pos": (-0.86, 0.56, BENCH_Z),
    "target_pos": (0.28, 0.48, BENCH_Z),          # 推到圣诞树左侧, 顶面 Z=0.960
}

GIFT_3 = {
    "name": "Prop_Gift3_StarBlue",
    "size": (0.16, 0.16, 0.13),      # 星空蓝银丝带, 挂牌 "Gift #3"
    "start_pos": (-0.72, 0.76, BENCH_Z),
    "target_pos": (0.28, 0.48, BENCH_Z + 0.140),  # 叠在 Gift #2 上, 顶面 Z=1.090!
}

# 桌面互动圣诞树 (右侧, 顶星可独立拿取并安放点亮!)
DESK_TREE = {
    "pos": (0.58, 0.50, BENCH_Z),
    "height": 0.560,
    "base_r": 0.195,
    "star_name": "Prop_TreeStar",
    "star_start_pos": (0.34, 0.24, BENCH_Z + 0.032),   # 顶星开场先放在桌面待安放!
    "star_mount_pos": (0.58, 0.50, BENCH_Z + 0.575),   # 安放后世界坐标 Z=1.395 (1.090+0.305=1.395 严丝合缝!)
    "star_touch_point": (0.525, 0.50, BENCH_Z + 0.575),# 麦芽糖伸手放星的目标接触点
}

# 结尾 3D 暖金立体祝福字 (高悬于结霜拱窗前黄金构图区, 不挡树顶也不挡人)
TITLE_MAIN_POS = (0.10, 1.48, 1.76)  # "Merry Christmas"
TITLE_SUB_POS  = (0.10, 1.48, 1.60)  # "Stay Tuned · MiniMax"

# ----------------------------------------------------------------------------
# 3. 30 秒 6 镜头精确分镜与 KEY_BEATS 时间轴 (24fps, f1..f720)
# ----------------------------------------------------------------------------
SHOTS = [
    {"id": "Shot1_WorkshopIntro", "start": 1,   "end": 110, "desc": "0.0-4.6s 开场横移: 扫过烫金卡 For MiniMax Subscribers 到麦芽糖在 Gift #1 旁微笑眨眼"},
    {"id": "Shot2_StuffOverload", "start": 111, "end": 225, "desc": "4.6-9.4s 疯狂塞礼: 依次塞入金色 RESET CARD、发光 M4 水晶核、小雪球，盒盖鼓得盖不上"},
    {"id": "Shot3_LidBounce",     "start": 226, "end": 355, "desc": "9.4-14.8s 喜剧爆点: 鼓腮跳坐盒盖想压扁 -> 啵!被弹飞翻跟头摔屁股墩，圣诞帽盖住眼睛"},
    {"id": "Shot4_MoreThanOne",   "start": 356, "end": 475, "desc": "14.8-19.8s 灵光一闪: 推开帽子发卡叮地亮起(不止一个!) -> 噔噔噔推来 Gift #2 绿礼盒"},
    {"id": "Shot5_StackAndStar",  "start": 476, "end": 588, "desc": "19.8-24.5s 叠盒点星: 叠上 Gift #3 蓝礼盒、抱顶星爬顶踮脚放星 -> f572 叮!全屋金光爆发"},
    {"id": "Shot6_MerryFinale",   "start": 589, "end": 720, "desc": "24.5-30.0s 贺岁拉远: RESET CARD/M4 悬浮旋转发光，3D Merry Christmas / Stay Tuned 浮现，麦芽糖星星眼招手"},
]

KEY_BEATS = {
    "intro_blink": 42,
    "intro_wave_smile": 76,
    "stuff_reset_card": 132,
    "stuff_m4_core": 166,
    "stuff_globe": 196,
    "lid_bulge_teeter": 214,
    "puff_cheeks": 236,
    "jump_onto_lid": 258,
    "lid_spring_boing": 270,   # 盒盖啵地弹飞!
    "butt_land_oof": 290,      # 软萌屁股墩!
    "hat_flop_eyes": 296,      # 圣诞帽滑落盖眼!
    "push_hat_up": 372,        # 推开帽子!
    "idea_ding": 390,          # 灵光一闪 + 波形发卡亮起!
    "hop_up_ready": 404,
    "push_gift2_start": 416,
    "push_gift2_done": 470,
    "stack_gift3_start": 480,
    "stack_gift3_done": 518,
    "climb_with_star_done": 550,
    "star_touch_freeze": 568,  # 23.67s 指尖放星微顿 0.17s!
    "star_ignite_burst": 572,  # 23.83s 叮!! 全屋彩灯 + 三大礼盒 + 星尘爆发!
    "finale_card_float": 602,
    "title_form_start": 610,
    "title_fully_lit": 655,
    "finale_wave_cheer": 642,
}
