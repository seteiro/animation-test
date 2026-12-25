# ============================================================================
#  film_spec.py — 《抢救金勾大作战 · Christmas is Saved!》v2 冻结契约 (FROZEN)
#  StepFun × DeepSeek Christmas 30s Pixar Action-Comedy Short (Blender 4.3+)
#  单位: 米, Z向上, 24 fps, 总长 30.000s (帧 1..720)
#  注意: 本文件为冻结契约，Wave 1 / Wave 2 所有 Worker 只读导入，严禁修改！
# ============================================================================
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
WORKSHOP_ENV_DIR = os.path.join(SRC_DIR, "workshop_env")
REFS_DIR = os.path.join(PROJECT_ROOT, "refs")
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "output")

BLENDER_BIN = "/Applications/Blender.app/Contents/MacOS/Blender"
FFMPEG_BIN = "ffmpeg"

FPS = 24
FRAME_START = 1
FRAME_END = 720  # 精确 30.000 秒
ACT1_END = 360   # Act 1: 帧 1..360 (15.0s)
ACT2_START = 361 # Act 2: 帧 361..720 (15.0s)

# ----------------------------------------------------------------------------
# 1. 共享工坊坐标契约（与 workshop_env/world_spec.py 完全一致）
#    相机在 -Y 侧望向 +Y；角色面向相机时朝向 -Y (rig.rotation_euler.z = 0.0)
#    角色自身左手侧 = +X（画面右侧），自身右手侧 = -X（画面左侧）
# ----------------------------------------------------------------------------
BENCH_Z = 0.820
BENCH_BOUNDS = {
    "x_min": -1.225, "x_max": 0.925,
    "y_min": -0.030, "y_max": 0.930,
    "cx": -0.150, "cy": 0.450,
    "top_z": BENCH_Z,
}
ROOM_SAFE_BOUNDS = {
    "x_min": -2.95, "x_max": 2.95,
    "y_min": -2.55, "y_max": 2.95,
    "z_min": 0.25,  "z_max": 3.05,
}

# ----------------------------------------------------------------------------
# 2. 双主角几何与骨骼契约（100% 复用已精修验证的 src/mod_step_duo.py）
# ----------------------------------------------------------------------------
STEP_BLOB = {
    "collection": "Hero_Step_Duo",
    "rig_name": "StepBlob_Rig",
    "height": 0.240,       # 脚底 z=0.000, 圆顶头顶严格 z=0.240
    "width": 0.205,
    "depth": 0.185,
    "shoulder_x": 0.096,
    "shoulder_z": 0.130,
    "arm_length": 0.095,
    "foot_sole_z": 0.000,
    "color_hex": "#14C8B2",
    "logo_squares": [(0, 0), (1, 0), (1, 1), (1, 2), (2, 2)],
    "start_pos": (-0.420, 0.360, BENCH_Z),
    "start_yaw": 0.35,  # 开场面向右侧高大圣诞树
    # 喜剧高度差核算:
    #   团子全力深蹲起跳，脚离地 +0.16m，手举最高仅达 Z = 1.240m (高于桌面 0.42m)
    #   而主角圣诞树高 0.820m，树顶空金勾卡槽位于 Z = 1.640m — 仍高出 0.40m (近 2 个团子!)
    "max_jump_reach_z": 1.240,
    "expressions": {
        0: "sad",          # 委屈垂眼 / 摔扁扣金帽时的委屈脸
        1: "surprised",    # 惊慌瞪眼 / 惊讶
        2: "happy_cry",    # @FrankYouChill 标志性 ^_^ 弯眼 + 开心大笑 + 晶莹小泪滴
        3: "excited",      # 拼命冲刺 / 激动欢呼
        4: "cozy_nuzzle",  # 贴贴幸福闭眼 ^_^ + 温柔 w 嘴
    },
    "bones": [
        "Root", "Body", "Head",
        "Arm_L", "Hand_L", "Arm_R", "Hand_R",
        "Foot_L", "Foot_R",
        "Tear_L", "Sparkle_L", "Sparkle_R",
    ],
    "hug_badge_local": (-0.045, -0.118, 0.096),  # 偏左偏下环抱，完整露笑嘴+5格Logo
}

DS_WHALE = {
    "collection": "Hero_Step_Duo",
    "rig_name": "DSWhale_Rig",
    "length": 0.195,
    "width": 0.130,
    "body_height": 0.118,   # 肚皮最低点 z=0.000, 背顶约 z=0.118
    "total_height": 0.168,  # 含俏皮歪戴圣诞帽
    "belly_bottom_z": 0.000,
    "color_hex": "#3B5BFF",
    "belly_hex": "#F5F7FC",
    "hat_hex": "#C81E2B",
    "inside_box_pos": (-0.460, 0.500, BENCH_Z + 0.018),
    "hover_pos": (-0.120, 0.380, 1.080),
    # 骑鲸精确贴合偏移: 团子脚底踩在鲸鱼后背顶 z ≈ whale_z + 0.110 (含安全间隙零穿模)
    "rider_offset_local": (0.000, 0.015, 0.110),
    "expressions": {
        0: "cheerful",
        1: "thinking",     # 12/22 思考摇尾巴模式
        2: "happy_nuzzle",
    },
    "bones": [
        "Root", "Body",
        "Fin_L", "Fin_R",
        "TailBase", "TailFluke",
        "HatBase", "HatTip",
    ],
}

# ----------------------------------------------------------------------------
# 3. v2 动作喜剧舞台与高定互动道具契约 (Collection: "Hero_Step_Stage")
# ----------------------------------------------------------------------------
PROPS = {
    "collection": "Hero_Step_Stage",
    "hero_tree": {
        "name": "Prop_HeroTree",          # 0.820m 高耸主角圣诞树（团子身高的 3.4 倍！）
        "socket_name": "Prop_TreeSocket", # 树顶暗金色空八瓣金勾卡槽（一眼看出丢了金勾！）
        "crown_name": "Prop_TreeCrown",   # f528 金勾按入后常驻点燃的璀璨树顶金星徽章
        "height": 0.820,
        "base_r": 0.220,
        "pos": (0.500, 0.560, BENCH_Z),
        "socket_pos": (0.500, 0.560, BENCH_Z + 0.820),  # Z = 1.640m!
    },
    "nameplate": {
        "name": "Prop_Nameplate",
        "size": (0.210, 0.045, 0.068),
        "pos": (-0.540, 0.200, BENCH_Z),
        "rot_z": 0.28,
        "text": "@StepFun_ai",
    },
    "token_meter": {
        "name": "Prop_TokenMeter",
        "button_base_name": "Prop_ResetButtonBase",
        "button_cap_name": "Prop_ResetButtonCap",  # 实体可按压红色大按钮（小蓝鲸神龙摆尾拍爆！）
        "size": (0.240, 0.068, 0.048),
        "pos": (-0.020, 0.180, BENCH_Z),
        "rot_z": 0.02,
        "button_world_pos": (-0.115, 0.180, BENCH_Z + 0.046),  # 按钮帽顶面中心世界坐标
        "button_press_dz": -0.016,
        "label": "STEP PLAN",
    },
    "gift_box": {
        "name": "Prop_GiftBox",
        "lid_name": "Prop_GiftLid",
        "bow_name": "Prop_GiftBow",
        "size": (0.220, 0.220, 0.150),
        "body_h": 0.135,
        "pos": (-0.460, 0.500, BENCH_Z),
        "lid_closed_pos": (-0.460, 0.500, BENCH_Z + 0.135),
        "lid_open_pos": (-0.675, 0.620, BENCH_Z + 0.018),
        "lid_open_rot": (0.16, -0.32, 0.42),
        "plaque_text": "FOR STEPFUN USERS",
    },
    "gold_check": {
        "name": "Prop_GoldCheck",
        "diameter": 0.135,
        "thickness": 0.024,
        "lobes": 8,
        # 开场掉落躺在桌台左侧，等团子跑去扛起！
        "fallen_pos": (-0.230, 0.290, BENCH_Z + 0.014),
        "fallen_rot": (1.42, 0.08, -0.35),
        # 摔扁扣金帽时的喜剧位置（盖在压扁的团子头顶）
        "bonk_head_pos": (0.210, 0.440, BENCH_Z + 0.205),
        # 树顶卡槽精准按入位
        "socket_click_pos": (0.500, 0.525, BENCH_Z + 0.820),
        # 终幕被团子抱在怀里喜极而泣的黄金位置（对应团子在 (-0.16, 0.42, BENCH_Z), yaw=0.05）
        "finale_hug_pos": (-0.200, 0.305, BENCH_Z + 0.098),
    },
    "reset_ribbon": {
        "name": "Prop_ResetRibbon",
        "size": (0.310, 0.018, 0.082),
        "pos": (-0.020, 0.250, 1.070),
        "text": "RESET 100%",
    },
    "step5_cube": {
        "name": "Prop_Step5Cube",
        "edge": 0.140,
        "start_pos": (-0.460, 0.500, BENCH_Z + 0.072),
        "finale_pos": (0.120, 0.560, 1.240),
        "text": "STEP 5 PRO",
        "stardust_count": 96,
    },
    "title_group": {
        "name": "Title_Group",
        "main_text": "Merry Christmas",
        "sub_text": "Christmas is Saved  ·  Step 5 Pro × DeepSeek",
        "pos": (0.020, 0.900, 1.840),  # 高于 0.82m 主角树顶，零遮挡！
    },
}

# ----------------------------------------------------------------------------
# 4. 7 镜头电影级分镜表与 24 个动作喜剧关键节拍 (KEY_BEATS)
# ----------------------------------------------------------------------------
SHOTS = [
    {"id": 1, "name": "Shot1_CrisisTower",  "cam": "Cam_Shot1", "start": 1,   "end": 96,  "desc": "低机位仰拍3.4倍高耸圣诞树顶空卡槽与1%红血条，团子惊慌冲刺抱起地上大金勾"},
    {"id": 2, "name": "Shot2_JumpAndBonk",  "cam": "Cam_Shot2", "start": 97,  "end": 216, "desc": "跟拍团子吃力扛勾狂奔→深蹲压扁全力起跳仍差40cm→摔扁青团被大金勾扣脑袋当金帽"},
    {"id": 3, "name": "Shot3_WhaleRescue",  "cam": "Cam_Shot3", "start": 217, "end": 360, "desc": "红金礼盒炸盖！小蓝鲸360°翻滚空降→12/22思考摇尾→俯冲神龙摆尾拍爆RESET→飙绿击掌"},
    {"id": 4, "name": "Shot4_MountAndSoar", "cam": "Cam_Shot4", "start": 361, "end": 468, "desc": "小蓝鲸低伏邀请→团子抱金勾助跑跃上鲸背→涡轮摇尾螺旋爬升起飞（贴身跟拍！）"},
    {"id": 5, "name": "Shot5_ApexClick",    "cam": "Cam_Shot5", "start": 469, "end": 556, "desc": "高空树顶冲刺→f520..f527 0.3s慢动作屏息静音→f528咔哒按进树顶卡槽→星尘冲击波炸裂"},
    {"id": 6, "name": "Shot6_HappyCryHug",  "cam": "Cam_Shot6", "start": 557, "end": 636, "desc": "STEP 5 PRO光阶梯晶体破盒升空；金勾弹回团子怀里→@FrankYouChill喜极而泣+小蓝鲸贴贴"},
    {"id": 7, "name": "Shot7_MerryFinale",  "cam": "Cam_Shot7", "start": 637, "end": 720, "desc": "大摇臂严格单调拉远：3D Merry Christmas / Christmas is Saved展开，小蓝鲸绕晶体欢飞定格"},
]

KEY_BEATS = {
    "f001_crisis_open":    1,    # 断电危机：1%红警狂闪，树顶空槽特写→下摇见小团子
    "f036_spot_badge":     36,   # 团子惊慌发现掉落的金勾，开始迈腿冲刺
    "f072_heave_badge":    72,   # 团子吃力弯腰双手抱起沉重金勾
    "f108_waddle_sprint":  108,  # 摇摇晃晃扛着大金勾小碎步狂奔冲向0.82m高树
    "f142_deep_squash":    142,  # 树下蓄力压扁成汤圆（Body.scale 强烈压缩）
    "f158_jump_apex":      158,  # 全力起跳最高点 Z=1.24m（距树顶 1.64m 还差 40cm！）
    "f176_crash_pancake":  176,  # 咚！摔回桌面压扁成青团，满天冒金星
    "f186_gold_bonk":      186,  # 哐当！大金勾扣在扁团子头顶像个金锅盖，委屈鼓脸
    "f222_box_shake":      222,  # 左侧红金礼盒剧烈狂抖发光
    "f232_box_explode":    232,  # 砰！礼盒盖炸飞，DeepSeek小蓝鲸如火箭蹿出！
    "f252_barrel_roll":    252,  # 小蓝鲸空中360°翻滚急刹悬停在扁团子面前
    "f272_whale_think":    272,  # 12/22名梗：小蓝鲸高速狂摇分叉大尾巴（思考破局！）
    "f296_dive_swoop":     296,  # 小蓝鲸战斗机式贴桌俯冲冲向红色RESET大按钮
    "f312_reset_slap":     312,  # 啪！神龙摆尾一巴掌拍下Prop_ResetButtonCap！
    "f316_green_surge":    316,  # BOOM！血条飙绿100% + RESET 100%丝带光波横扫桌面
    "f342_high_five":      342,  # 团子掀开金帽满血蹦起，两萌物开心碰头击掌
    "f360_act1_handoff":   360,  # Act 1 -> Act 2 零跳变精确交接帧
    "f378_whale_kneel":    378,  # 小蓝鲸低伏滑到团子身旁拍背邀请
    "f404_mount_whale":    404,  # 团子抱金勾助跑两步「嘿咻」一跃骑上小蓝鲸背！
    "f436_spiral_soar":    436,  # 小蓝鲸涡轮摇尾载着团子螺旋冲天起飞！
    "f520_slowmo_hush":    520,  # 0.3s电影级慢动作屏息静音开始（距树顶最后几厘米）
    "f528_apex_click":     528,  # 咔哒！大金勾精准按进树顶卡槽！全屋圣诞大爆发！
    "f548_step5_rise":     548,  # 礼盒绽放，STEP 5 PRO蓝金光阶梯晶体+96星尘破盒升空
    "f584_happy_cry":      584,  # 金勾弹回怀中，团子@FrankYouChill喜极而泣+晶莹小泪珠
    "f612_cheek_nuzzle":   612,  # 小蓝鲸扑过来跟团子^_^眯眼贴贴庆祝
    "f644_title_reveal":   644,  # 3D Merry Christmas + Christmas is Saved 华丽渐显
    "f700_hero_hold":      700,  # 黄金终幕构图定格
    "f720_end":            720,  # 30.000s 精确收尾
}

# ----------------------------------------------------------------------------
# 5. Act 1 (f360) -> Act 2 (f361) 精确零跳变交接契约（误差 <= 1e-4）
#    所有骨骼姿态在 f360 与 f361 也必须严格一致！
# ----------------------------------------------------------------------------
HANDOFF_F360 = {
    "step_pos": (0.040, 0.400, BENCH_Z),
    "step_yaw": -0.180,     # 开心面向左侧刚拍完按钮的小蓝鲸
    "step_expr": 3,         # excited
    "step_blush": 0.90,
    "step_head_rot": (0.060, 0.0, 0.0),
    "step_arm_l_rot": (-0.65, 0.0, -0.55),
    "step_hand_l_rot": (-0.15, 0.0, -0.05),
    "step_arm_r_rot": (-0.65, 0.0, 0.55),
    "step_hand_r_rot": (-0.15, 0.0, 0.05),
    "step_tear_scale": 0.001,
    "step_sparkle_scale": 0.90,
    "whale_pos": (-0.200, 0.360, 0.980),
    "whale_yaw": 0.450,     # 面向右侧团子
    "whale_expr": 0,        # cheerful
    "whale_aura": 0.40,
    "gold_check_pos": (0.018, 0.285, BENCH_Z + 0.105),  # 团子双手稳稳抱在胸前
    "gold_check_rot": (0.0, 0.0, -0.180),
    "gold_glow": 0.65,
    "lid_pos": PROPS["gift_box"]["lid_open_pos"],
    "lid_rot": PROPS["gift_box"]["lid_open_rot"],
    "button_press": 1.0,    # 按钮已按下锁定
    "meter_fill": 1.0,      # 100% 满格翡翠绿！
    "meter_hue": 1.0,
    "box_inner_glow": 0.45,
    "reset_ribbon_alpha": 1.0,  # RESET 100% 正亮着（Act 2 在 f395 淡出）
    "tree_crown_alpha": 0.0,
    "step5_cube_alpha": 0.0,
    "title_alpha": 0.0,
    "tree_power": 0.80,
}

# ----------------------------------------------------------------------------
# 6. v2 8 帧故事板检查点（覆盖全部 7 个动态镜头与核心笑点/燃点/泪点）
# ----------------------------------------------------------------------------
STORYBOARD_FRAMES = [
    (48,  "S1_02.0s_CrisisAndSprint"),
    (158, "S2_06.6s_JumpMiss40cm"),
    (190, "S2_07.9s_GoldHelmetBonk"),
    (314, "S3_13.1s_WhaleResetSlap"),
    (436, "S4_18.2s_RideWhaleSoar"),
    (528, "S5_22.0s_ApexTreeClick"),
    (594, "S6_24.8s_HappyCryAndStep5"),
    (700, "S7_29.2s_MerryFinale"),
]

# ----------------------------------------------------------------------------
# 7. 视觉风格与渲染配置（Blender 4.3 Cycles + AgX，满血 1080p 64spp）
# ----------------------------------------------------------------------------
RENDER_CFG = {
    "res_x": 1920,
    "res_y": 1080,
    "preview_x": 480,
    "preview_y": 270,
    "samples_final": 64,
    "adaptive_min_samples": 24,
    "adaptive_threshold": 0.01,
    "max_bounces": 8,
    "view_transform": "AgX",
    "look": "AgX - Medium High Contrast",
    "exposure": 0.08,
    "denoiser": "OPENIMAGEDENOISE",
}

SOUNDTRACK_WAV = os.path.join(OUTPUT_DIR, "stepfun_christmas_v2_30s.wav")
BLEND_PATH = os.path.join(PROJECT_ROOT, "stepfun_christmas_v2_short.blend")


def beat_time(key_or_frame):
    f = KEY_BEATS[key_or_frame] if isinstance(key_or_frame, str) else int(key_or_frame)
    return (f - 1) / float(FPS)
