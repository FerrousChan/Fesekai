import glob
import json
import os
import random
import time
import asyncio
import re
import base64
import traceback
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from core import Plugin, on_message, MessageEvent

try:
    from loguru import logger
except Exception:  # 兜底：loguru 不可用时退化为标准库日志
    import logging
    logger = logging.getLogger("Entertainment")

# 定时开奖器靠开奖锁文件防重复，不再使用进程级标志位
# （旧标志位在插件重载时会因为旧任务 finally 未执行而卡死新任务）


class SignInPlugin(Plugin):
    name = "综合娱乐系统"
    description = "签到/积分/应援/双色球综合娱乐系统，含偶像「みのり」应援值"
    version = "3.0.0"
    author = "Minori"

    # ==================== 配置 ====================
    LOTTERY_PRICE = 2              # 双色球单注价格

    # 🎰 双色球定时开奖
    LOTTERY_AUTO_DRAW = True          # 总开关
    LOTTERY_DRAW_WEEKDAYS = [1, 3, 6] # 周二 / 周四 / 周日（Python：0=周一 … 6=周日）
    LOTTERY_DRAW_TIME = "21:15"       # 开奖时刻（24 小时制）
    LOTTERY_BUY_LOCK_MINUTES = 15     # （保留兼容）开奖前多少分钟停止投注
    LOTTERY_BUY_DEADLINE = "20:00"    # 双色球停售时刻（优先于 LOTTERY_BUY_LOCK_MINUTES）
    LOTTERY_DRAW_IF_EMPTY = True     # 无人投注时是否照常空开
    ADMIN_QQ = "1271880"           # 管理员QQ（用于开奖）

    # 双色球奖金表：(红球命中, 蓝球是否命中) → (等级名, 单注奖金)
    REWARD_TABLE = {
        (6, True):  ("一等奖", 1000000),
        (6, False): ("二等奖", 250000),
        (5, True):  ("三等奖", 3000),
        (5, False): ("四等奖", 200),
        (4, True):  ("四等奖", 200),
        (4, False): ("五等奖", 10),
        (3, True):  ("五等奖", 10),
        (2, True):  ("六等奖", 5),
        (1, True):  ("六等奖", 5),
        (0, True):  ("六等奖", 5),
    }

    # 复式 / 倍投限制
    LOTTERY_MAX_RED = 20          # 红球最多选几个
    LOTTERY_MAX_BLUE = 16         # 蓝球最多选几个
    LOTTERY_MAX_TICKETS = 10000   # 单次最多买多少注（含倍数）
    LOTTERY_PRICE_PER_TICKET = 2  # 每注价格

    # ==================== 🎲 福彩 3D ====================
    LOTTERY3D_KEY = "lottery3d"            # signin_data 里的存储键
    LOTTERY3D_PRICE = 2                    # 单注价格
    LOTTERY3D_AUTO_DRAW = True             # 每日自动开奖
    LOTTERY3D_DRAW_TIME = "21:15"          # 开奖时刻
    LOTTERY3D_BUY_LOCK_MINUTES = 15        # （保留兼容）开奖前停售分钟数
    LOTTERY3D_BUY_DEADLINE = "20:30"       # 3D 停售时刻
    LOTTERY3D_DRAW_IF_EMPTY = True         # 无人投注也空开（保证每天推进期号）
    LOTTERY3D_PRIZES = {                   # 玩法 → (等级名, 奖金)
        "single": ("单选", 1040),
        "group3": ("组选3", 346),
        "group6": ("组选6", 173),
    }
    LOTTERY3D_NAME = "JUMP!3D"             # 展示名
    LOTTERY_NAME = "JUMP!双色球"           # 双色球展示名
    LOTTERY_MAX_MULTIPLE = 99              # 单票最大倍数（双色球 / 3D 通用）
    LOTTERY_MAX_COST = 20000               # 单票最大花费（积分）

    # ⭐ 应援值配置（粉丝对偶像「みのり」的应援）
    IDOL_NAME = "みのり"                        # 偶像名
    BOND_SIGN_MIN, BOND_SIGN_MAX = 0.5, 1.0     # 当日签到：应援值 +[0.5, 1.0]
    BOND_DECAY_MIN, BOND_DECAY_MAX = 0.1, 0.3   # 当日未签到：应援值 -[0.1, 0.3]
    # 应援值分级：前 9 主级各分 4 小级（翻倍曲线），永恒 1~10，之后 EX 无上限
    BOND_TIERS = [                # (主级名, 图标, 起始, 结束, 小级数)
        ("陌生", "🚶", 0,    8,    4),
        ("眼熟", "👀", 8,    24,   4),
        ("支持", "✨", 24,   56,   4),
        ("陪伴", "🎈", 56,   120,  4),
        ("默契", "🤝", 120,  248,  4),
        ("守护", "☔️", 248,  504,  4),
        ("珍视", "🎀", 504,  1016, 4),
        ("同行", "🛣️", 1016, 2040, 4),
        ("荣光", "🏆", 2040, 3414, 4),
    ]
    ETERNAL_BASE = 3414           # 永恒 1 起点（= 荣光满级）
    ETERNAL_STEP = 100            # 永恒 n 的跨度 = 100 × n（100 → 1000）
    ETERNAL_N = 10                # 永恒共 10 小级
    ETERNAL_ICON = "⏳"
    EX_SPAN = 1000                # EX 每级固定跨度
    EX_ICON = "✨"
    # 📢 偶像的心里话
    BOND_WORDS = {
        "陌生": "那个……我们之前有在哪里见过吗？我是花里实乃理，请多指教！",
        "眼熟": "啊！是经常来看我的那个人！嘿嘿，能被记住名字，我超开心的！",
        "支持": "谢谢你一直以来的支持！你在台下挥舞的荧光棒，真的给了我好多力量哦！",
        "陪伴": "从我开始追逐梦想，到现在站在舞台上……原来你一直都在，真的非常感谢！",
        "默契": "总觉得只要看到你在，我心里就会特别踏实。这大概就是我们的默契吧！",
        "守护": "虽然我平时笨手笨脚的，但我也想努力成为能保护你、为你打气的人！",
        "珍视": "大家说支持自己，自己就会很开心。我非常珍视和你之间的这份羁绊哦！",
        "同行": "不管前方是刮风还是下雨，我们都要一起走下去！毕竟，这可是我们共同选择的道路！",
        "荣光": "我能站在这么大的舞台上，全都是因为有你。我的每一份荣誉，都有你的一半哦！",
        "永恒": "不管发生什么，只要你还在台下，我就会一直一直唱下去！这是我们跨越时间的永恒约定！",
    }
    # 🎡 转盘配置
    WHEEL_PRICE = 3     # 每次花费积分
    GACHA_DAILY_LIMIT = 414  #  每日扭蛋次数上限
    GACHA_CD = 30            # 扭蛋冷却时间（秒）
    WHEEL_POOL = [
        # (权重, 积分值, 显示文案)
        (1,  100, "🎉 聚光灯下，这次有我！+100 积分"),
        (5,  30,  "💃 一段不错的舞步！+30 积分"),
        (15, 8,  "💙 练习室的回声！+8 积分"),
        (29, 1,   "📕 普通的一天，+1 积分"),
        (50, 0,   "😿 这次又落选了……但才第50次！"),
    ]
    # 🎁 应援物品配置
    SUPPORT_ITEMS = {
        "A": {"name": "荧光棒", "icon": "🪄", "price": 20,  "bond": 0.5},
        "B": {"name": "应援扇", "icon": "🪭", "price": 50,  "bond": 1.5},
        "C": {"name": "手幅",   "icon": "🪧", "price": 100, "bond": 3.5},
        "D": {"name": "玩偶",   "icon": "🧸", "price": 200, "bond": 8.0},
        "E": {"name": "花篮",   "icon": "💐", "price": 400, "bond": 20.0},
        "F": {"name": "烟花秀", "icon": "🎆", "price": 800, "bond": 45.0},
    }
    # 🎮 24点游戏配置
    GAME_24_TIMEOUT = 45    # ⭐ 24点限时（秒）

    # 🎭 猜角色配置
    CHAR_GUESS_DIR = ""                 # 题库目录；留空 = images/char_guess
    CHAR_GUESS_ALIAS_FILE = "aliases.json"   # 题库目录下的别名表（可热改，无需重启）
    CHAR_GUESS_REWARD = 50              # 答对奖励积分
    CHAR_GUESS_DAILY_LIMIT = 8         # 每日可获得奖励的次数
    CHAR_GUESS_TIMEOUT = 30             # 抢答时限（秒）
    CHAR_GUESS_CROP = 200               # 每次截取的方块边长（像素）
    CHAR_GUESS_RANDOM_RATIO = 0.10      # 全图纯随机的概率（其余在人体附近截取）
    CHAR_GUESS_CD = 10                  # 同一群出题冷却（秒）
    CHAR_GUESS_TITLE = "猜 猜 是 谁"
    CHAR_RANK_PAGE_SIZE = 10            # 排行榜每页人数
    CHAR_RANK_SHOW_TOP = 5              # 答对后只提示前 N 名的群排名
    CHAR_RANK_NICK_TTL = 7 * 86400      # QQ 昵称缓存有效期（秒）

    # ==================== 🔤 wordle ====================
    WORDLE_DAILY_LIMIT = 5           # 每日可拿积分奖励的局数（Dev 无上限）
    WORDLE_MAX_GUESS = 6             # 每局最多猜几次
    WORDLE_IDLE_TIMEOUT = 600        # 一局多久没操作自动作废（秒）
    WORDLE_DEV_COEF = 2.1            # 奉献值系数
    # 第 1~6 次猜中对应积分奖励
    WORDLE_REWARDS = [300, 200, 150, 100, 50, 30]
    # 词库文件（data_dir 下，每行 word|释义）
    WORDLE_WORD_FILE = "wordle_words.txt"

    # 🗑 撤回服务
    RECALL_COST = 5                    # 每次主动撤回消耗的积分
    RECALL_WORD = "帮我撤回"            # 触发词

    # 🎴 Memory Card 翻牌
    MEMORY_PRICE = 20                                  # 单次价格
    MEMORY_ERROR_LIMIT = 2                             # 错误上限
    MEMORY_ROWS, MEMORY_COLS = 3, 6                    # 3×6
    MEMORY_PAIRS = 9                                   # 9 对（18 格全部可配对，无孤牌）
    MEMORY_MIN_REWARD = 5                              # 保底：一对都没配上时退还的积分
    MEMORY_DEV_PER_PAIR = 1234                         # 每配对 1 对产出的成长值
    MEMORY_DEV_FLOOR = 500                             # 一对都没配上时的成长值（参与奖）
    # 常规对金额权重（相对比例）。注意：3% 的局会刷出 1 对大奖并占用 1 个名额，
    # 所以这些金额的实际出现率 ≈ 权重 × 97%。
    MEMORY_GOODS = [(5, 40), (10, 30), (20, 20), (50, 8), (100, 2)]
    MEMORY_JACKPOT_CHANCE = 3                          # 本局刷出「可配对大奖」的概率（%）
    MEMORY_JACKPOT = [(500, 70), (1000, 30)]           # 大奖对金额权重
    MEMORY_IDLE_TIMEOUT = 300                          # 无操作超时（秒），防止占坑
    
    # 🎫 刮刮乐配置
    # 中奖票里，把奖金拆成「多个池内真实存在的奖级」的概率与最大份数
    # 例：面值10 抽到 20 → 可拆成 10+10；抽到 50 → 可拆成 20+30 或 10+20+20
    SCRATCH_SPLIT_CHANCE = 90      # 百分比；0 = 永不拆（始终单格命中）
    SCRATCH_SPLIT_MAX_PARTS = 0    # 最多拆成几格；0 = 不限制（按格子数自动）

    # 中奖号码区 4 个格子（从左到右）的底色；「我的号码」命中的格子取对应位置的颜色
    HIT_COLORS = ["#ffccaa", "#99ccff", "#ffaacc", "#99eedd"]
    SCRATCH_HIT_WEIGHTS = [(1, 85), (2, 13), (3, 2)]
    SCRATCH_CD = 30          # ⭐ 群共享冷却时间（秒），与扭蛋一致
    SCRATCH_FONT_PATH = "C:/Windows/Fonts/msyh.ttc" # Linux 请改为 /usr/share/fonts/truetype/wqy/wqy-microhei.ttc
    SCRATCH_FONT_TITLE_EN = "C:/Windows/Fonts/Dengb.ttf"   # 标题英文部分（等线粗体）
    SCRATCH_FONT_EMOJI = "C:/Windows/Fonts/seguiemj.ttf"   # 🍀 等 emoji 图案

    # 票面底纹：images/ 下的 4 张角色图，2×2 低不透明度铺底
    SCRATCH_BG_CHARS = ["char_5.png", "char_10.png", "char_20.png", "char_50.png"]
    SCRATCH_BG_IMAGE = "scratch_bg.jpg"   # 单张背景图（在 images 目录），优先于角色图铺底
    SCRATCH_BG_ALPHA = 90                 # 背景图透明度 0~255
    SCRATCH_BG_ANCHOR = 0.3               # 裁切锚点：0=顶部 0.5=居中 1=底部
    SCRATCH_BG_COLOR = "#1a1a1a"          # 票面底色

    # 展示方式询问：买完后先问「图片版 / 交互版」
    SCRATCH_ASK_MODE = True               # 总开关（False = 直接发图片，回到旧行为）
    SCRATCH_ASK_TIMEOUT = 60              # 等待选择的秒数，超时自动发图片版
    SCRATCH_MAX_BATCH = 10                # 交互版连抽次数上限（只看次数，不限积分）

    # 特殊格：出现时独占整票奖金，其余格一律不命中（不兼中兼得）
    SCRATCH_CLOVER_RATIO = 5              # 🍀 格显示值 = 整票奖金 ÷ 5，实际仍拿全额
    SCRATCH_CLOVER_CHANCE = 100           # 满足条件时标记为 🍀 的概率（%）
    SCRATCH_MMJ_CHANCE = 100              # 满足条件时标记为 MMJ! 的概率（%）
    SCRATCH_CELL_FILL = None     # 号码格填充：None=透明（露出底纹），或填 "#1a1c23" 等色值
    SCRATCH_TEXT_STROKE = 2      # 文字描边宽度（底纹透出后建议 2，保证可读）
    TICKET_CONFIGS = {
        "2": {
            "cost": 2,
            "cell_font": (36, 24),   # 我的号码字号（号码, 金额）
            "grid": (3, 2),          # (行, 列) = 6 格
            "pool": 20,           # 号码池上界 1~20
            "title": "JUMP!启幕",
            "max_prize": 50000,
            "win_pool": [(2, 0.16839566),
                         (4, 0.06908125),
                         (10, 0.05347159),
                         (20, 0.01638152),
                         (50, 0.00244201),
                         (100, 0.00022437),
                         (50000, 0.00000360)],
            "distractor_pool": [2, 2, 2, 2, 2, 4, 4, 4, 10, 10, 20, 50, 100, 50000]
        },
        "5": {
            "cost": 5,
            "cell_font": (24, 18),   # 我的号码字号（号码, 金额）
            "grid": (5, 2),          # (行, 列)
            "pool": 30,           # 号码池上界 1~pool
            "title": "JUMP!追光",
            "max_prize": 100000,
            "win_pool": [(5, 0.19526129),
                         (10, 0.08196079),
                         (20, 0.03440298),
                         (50, 0.01091983),
                         (100, 0.00458359),
                         (500, 0.00061068),
                         (1000, 0.00025633),
                         (100000, 0.00000450)],
            "distractor_pool": [5, 5, 5, 5, 5, 10, 10, 10, 20, 20, 50, 100, 500, 1000, 100000]
        },
        "10": {
            "cost": 10,
            "cell_font": (24, 18),   # 我的号码字号（号码, 金额）
            "grid": (5, 2),          # (行, 列)
            "pool": 30,           # 号码池上界 1~pool
            "title": "JUMP!蓄光",
            "max_prize": 300000,
            "win_pool": [(10, 0.19715550),
                         (20, 0.08949919),
                         (30, 0.03414011),
                         (50, 0.01387921),
                         (100, 0.00630089),
                         (200, 0.00286099),
                         (500, 0.00148621),
                         (1000, 0.00067490),
                         (300000, 0.00000300)],
            "distractor_pool": [10, 10, 10, 10, 10, 20, 20, 20, 50, 50, 100, 100, 1000, 300000]
        },
        "20": {
            "cost": 20,
            "cell_font": (26, 18),   # 我的号码字号（号码, 金额）
            "grid": (5, 3),          # (行, 列)
            "pool": 40,           # 号码池上界 1~pool
            "title": "JUMP!登台",
            "max_prize": 800000,
            "win_pool": [(20, 0.22975682),
                         (30, 0.08179433),
                         (50, 0.03068521),
                         (100, 0.01260344),
                         (200, 0.00517752),
                         (500, 0.00237330),
                         (1000, 0.00097535),
                         (5000, 0.00063178),
                         (800000, 0.00000225)],
            "distractor_pool": [20, 20, 20, 20, 20, 50, 50, 50, 100, 100, 500, 500, 1000, 800000]
        },
        "50": {
            "cost": 50,
            "cell_font": (20, 13),   # 我的号码字号（号码, 金额）
            "grid": (6, 5),          # (行, 列)
            "pool": 50,           # 号码池上界 1~pool
            "title": "JUMP!聚光",
            "max_prize": 1000000,
            "win_pool": [(50, 0.24548928),
                         (100, 0.08997366),
                         (200, 0.03297602),
                         (500, 0.00874877),
                         (1000, 0.00320649),
                         (2000, 0.00117520),
                         (5000, 0.00031179),
                         (10000, 0.00011427),
                         (1000000, 0.00000450)],
            "distractor_pool": [50, 50, 50, 50, 50, 100, 100, 100, 200, 200, 500, 1000, 2000, 1000000]
        },
        "100": {
            "cost": 100,
            "cell_font": (20, 13),   # 我的号码字号（号码, 金额）
            "grid": (10, 5),         # (行, 列) = 50 格
            "pool": 66,           # 号码池上界 1~90
            "title": "JUMP!闪耀",
            "max_prize": 2000000,
            "win_pool": [(100, 0.26811600),
                         (200, 0.09503558),
                         (500, 0.02412357),
                         (1000, 0.00855077),
                         (2000, 0.00303088),
                         (5000, 0.00076935),
                         (10000, 0.00027270),
                         (20000, 0.00009666),
                         (2000000, 0.00000450)],
            "distractor_pool": [100, 100, 100, 100, 100, 200, 200, 200, 500, 500,
                                1000, 2000, 5000, 2000000]
        }
    }
    # =============================================

    # ==================== 刮刮乐编号（指令用 / 票号前缀） ====================
    #   编号 = 字母 + 数字：字母 = 玩法，数字 = 面值
    #   J 对数字 · G 赶场 · C 比大 · S 十倍安可
    SCRATCH_CODES = {
        "J2": ("match", "2"), "J5": ("match", "5"), "J10": ("match", "10"),
        "J20": ("match", "20"), "J50": ("match", "50"), "J100": ("match", "100"),
        "G2": ("ganchang", "2"), "G5": ("ganchang", "5"),
        "C5": ("bida", "5"), "C10": ("bida", "10"),
        "S10": ("anco", "10"), "S20": ("anco", "20"),
        "X10": ("xi", "10"), "X20": ("xi", "20"), "X50": ("xi", "50"),
        "L10": ("lumina", "10"), "L20": ("lumina", "20"), "L50": ("lumina", "50"),
    }
    CODE_LETTER_NAME = {"J": "对数字", "G": "赶场", "C": "比大", "S": "十倍安可", "X": "双倍心动", "L": "LUMINA大奖赛"}

    # 🎫 赶场（比时间玩法，只有 5P）
    #   规则：我的时间 < 入场时间 → 得该格积分（不拆奖，无特殊格）
    GANCHANG_FACE = "5"              # 唯一面值
    GANCHANG_CODE = "G5"             # 玩法编号（票号前缀）
    GANCHANG_TITLE = "赶场！"
    GANCHANG_CELLS = 5               # 我的时间 5 个
    GANCHANG_STD_RANGE = (19 * 60, 21 * 60)   # 入场时间 19:00 ~ 21:00（当天分钟数）
    GANCHANG_MIN_EARLY = 45          # 命中格比入场时间早 1~45 分钟
    GANCHANG_MAX_LATE = 60           # 未命中格比入场时间晚 1~60 分钟

    # 🎫 比大（C位争夺战，每轮独立、可拆奖）—— 5P / 10P
    BIDA_CODES = {"5": "C5", "10": "C10"}
    BIDA_TITLE = "C位争夺战"
    BIDA_ROUNDS = {"5": 5, "10": 10}      # 5P → 5 轮；10P → 5×2 十轮

    # 🎫 LUMINA大奖赛 —— 10P / 20P / 50P（4 位成员 × 5 阶段，全胜得该列奖金）
    LUMINA_CODES = {"10": "L10", "20": "L20", "50": "L50"}
    LUMINA_TITLE = "LUMINA大奖赛"
    LUMINA_MEMBERS = (("花里实乃理", "#ffccaa"), ("桐谷遥", "#99ccff"),
                      ("桃井爱莉", "#ffaacc"), ("日野森雫", "#99eedd"))
    LUMINA_STAGES = ("预赛", "复赛", "1/4决赛", "半决赛", "决赛")
    # L50 三玩法：玩法二「猜冠军」+ 玩法三「集齐应援色」(4×2=8 格)
    LUMINA_L50_EN = (("Minori♡", "#ffccaa"), ("Haruka♡", "#99ccff"),
                     ("Airi♡", "#ffaacc"), ("Shizuku♡", "#99eedd"))
    LUMINA_L50_GRID = (2, 4)      # 玩法三：2 行 4 列
    # 未中奖列：赢 0/1/2/3/4 局的概率（10 / 15 / 20 / 30 / 25 %）
    LUMINA_MISS_WINS = ((0, 0.10), (1, 0.15), (2, 0.20), (3, 0.30), (4, 0.25))

    # 🎫 双倍心动！（喜相逢派生）—— 10P / 20P / 50P
    XI_CODES = {"10": "X10", "20": "X20", "50": "X50"}
    XI_TITLE = "双倍心动！"
    XI_GRID = {"10": (5, 2), "20": (5, 4), "50": (10, 5)}   # (行, 列)
    XI_WORDS = ("心动", "应援", "舞台", "安可", "聚光", "偶像", "梦想", "希望",
                "微笑", "闪耀", "欢呼", "心跳", "星愿", "约定", "幸运")
    XI_AREA1_N = 5                 # 50P 玩法一的格子数
    XI_WIN_ICONS = ("heart_star", "heart2_star")

    # 🎫 十倍安可！（好运十倍派生）—— 10P / 20P
    ANCO_CODES = {"10": "S10", "20": "S20"}
    ANCO_TITLE = "十倍安可！"
    ANCO_ROW_COUNTS = (8, 8, 8, 7, 6, 5, 4, 3, 2, 1)   # 10 行号码数
    ANCO_NUM_MAX = 60                                   # 号码池 01~60
    ANCO_TEN = "10"                                     # 出现 10 → 该行奖金 ×10

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.data_file = "signin_data_global.json"
        self.signin_data = self.load_data()
        self.img_dir = os.path.join(os.path.dirname(__file__), "images")
        self.default_img = "sign_success.png"
        self._group_gacha_cd = {}  # ⭐ 记录各群的扭蛋冷却时间（内存缓存）
        self._memory_games = {}    # ⭐ 各群进行中的 Memory Card 局
        self._char_quiz = {}       # ⭐ 各群当前未答完的猜角色题
        self._char_cd = {}         # ⭐ 各群猜角色出题冷却
        self._char_last = {}       # ⭐ 各群上次的答案（避免连续抽到同一个角色）
        self._group_scratch_cd = {}  # ⭐ 记录各群的刮刮乐冷却时间（内存缓存）
        self._scratch_pending = {}   # ⭐ 已出票待选展示方式：{(gid, uid): {...}}
        self._24_points = {}       # ⭐ 记录各群当前 24 点题目
        self._24_time = {}         # ⭐ 记录各群出题时间
        self.flag_file = "need_reload.flag"  #重载标志文件
        self._watch_task = None              # ⭐ 后台巡逻任务引用，避免被 GC 回收

        # 初始化彩票数据
        if "lottery" not in self.signin_data:
            self.signin_data["lottery"] = {
                "period": 1,
                "period_year": datetime.now().year,
                "reds": [],
                "blue": None,
                "is_open": False,
                "bets": {},
                "history": []
            }
            self.save_data()

    # ==================== 数据读写 ====================
    def load_data(self):
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                print(f"加载 {self.data_file} 失败，创建空数据")
                return {}
        return {}

    def save_data(self):
        """写盘前检查：如果磁盘上的开奖进度比内存新，先用磁盘的，
        避免旧实例（重载插件残留）用过期副本覆盖掉刚开的奖。"""
        try:
            if os.path.exists(self.data_file):
                with open(self.data_file, encoding='utf-8') as f:
                    disk = json.load(f)
                # 双色球
                d_lot = disk.get("lottery") or {}
                m_lot = self.signin_data.get("lottery") or {}
                d_stamp = str(d_lot.get("last_auto_draw") or "")
                m_stamp = str(m_lot.get("last_auto_draw") or "")
                if d_stamp > m_stamp:
                    logger.warning("[彩票] 内存数据落后于磁盘（磁盘已开奖），本次改用磁盘数据")
                    self.signin_data["lottery"] = d_lot

                # 3D
                d3 = disk.get("lottery3d") or {}
                m3 = self.signin_data.get("lottery3d") or {}
                d3_stamp = str(d3.get("last_auto_draw") or "")
                m3_stamp = str(m3.get("last_auto_draw") or "")
                try:
                    d3_period = int(d3.get("period") or 0)
                    m3_period = int(m3.get("period") or 0)
                except Exception:
                    d3_period = m3_period = 0
                if d3_stamp > m3_stamp or d3_period > m3_period:
                    logger.warning("[3D] 内存数据落后于磁盘（磁盘已开奖），本次改用磁盘数据")
                    self.signin_data["lottery3d"] = d3
        except Exception:
            pass
        with open(self.data_file, 'w', encoding='utf-8') as f:
            json.dump(self.signin_data, f, ensure_ascii=False, indent=4)

    def get_user_data(self, user_id: str):
        if user_id == "lottery":
            raise ValueError("'lottery' 是保留键名，不可用于用户")
        if user_id not in self.signin_data:
            self.signin_data[user_id] = {
                "last_sign": None,
                "consecutive_days": 0,
                "total_points": 200,
                "bond": 0.0,
                "bond_settle_date": datetime.now().date().isoformat(),
                "supports": {},                                         # ⭐ 应援物品背包
                "gacha_date": "",                                       # ⭐ 扭蛋日期记录
                "gacha_count": 0,                                       # ⭐ 扭蛋次数记录
            }
            self.save_data()
        # ⭐ 旧版本升级：补 bond / bond_settle_date 字段
        if "bond" not in self.signin_data[user_id]:
            self.signin_data[user_id]["bond"] = 0.0
            self.signin_data[user_id]["bond_settle_date"] = datetime.now().date().isoformat()
            self.save_data()
        # ⭐ 补应援背包字段
        if "supports" not in self.signin_data[user_id]:
            self.signin_data[user_id]["supports"] = {}
            self.save_data()
        # ⭐ 补每日扭蛋次数限制字段
        if "gacha_date" not in self.signin_data[user_id]:
            self.signin_data[user_id]["gacha_date"] = ""
            self.signin_data[user_id]["gacha_count"] = 0
            self.save_data()
        return self.signin_data[user_id]

    # ==================== 成长值（Dev） ====================
    # 初始 Dev = total_points×10 + bond×400（应援值按 A 档 40 积分/点折算，再 ×10 转 Dev）
    # 后续 Dev += 获得积分 × 10 × 玩法系数
    EP_PER_POINT = 10
    EP_PER_BOND = 400
    DEV_CAP_PER_HIT = 333_333      # 单次获得成长值的上限（压住头奖级爆发）
    DEV_COEF = {
        "sign":    1.5,     # 签到（日活基础，给点加成）
        "gacha":   0.6,     # 扭蛋（300次/天，压住挂机）
        "24":      2.0,     # 24点（动脑）
        "char":    2.0,     # 猜卡面（知识 + 手速）
        "wordle":  2.1,     # wordle（英文词汇 + 推理）
        "memory":  2.5,     # Memory Card（难拿大分，给最高系数）
        "lottery": 1.5,     # 双色球
        "scratch": 1.0,     # 刮刮乐（纯运气，不加成）
    }

    def ep_of(self, user_data: dict) -> int:
        """读取（必要时初始化）某用户的成长值"""
        if not isinstance(user_data, dict):
            return 0
        if "ep" not in user_data:
            user_data["ep"] = int(user_data.get("total_points", 0) * self.EP_PER_POINT
                                  + user_data.get("bond", 0.0) * self.EP_PER_BOND)
        return int(user_data.get("ep", 0))

    def add_ep(self, user_data: dict, points: int, source: str = ""):
        """增加成长值（只增不减，points 必须为正）

        source 决定玩法系数，未知来源按 1.0 处理。
        """
        if not isinstance(user_data, dict) or points <= 0:
            return 0
        self.ep_of(user_data)                      # 确保先初始化
        coef = float(self.DEV_COEF.get(source, 1.0))
        gain = int(round(int(points) * self.EP_PER_POINT * coef))
        cap = int(getattr(self, "DEV_CAP_PER_HIT", 0))
        if cap > 0 and gain > cap:
            logger.info(f"[成长值] {source} 单次 +{gain:,} 超出上限，截到 {cap:,}")
            gain = cap
        user_data["ep"] = int(user_data["ep"]) + gain

        # 当日增速（跨天自动归零）
        today = datetime.now().date().isoformat()
        if user_data.get("dev_date") != today:
            user_data["dev_date"] = today
            user_data["dev_today"] = 0
        user_data["dev_today"] = int(user_data.get("dev_today", 0)) + gain
        return gain

    def ep_sync_all(self) -> int:
        """给所有缺 ep 的用户补初始值，返回补了几个"""
        fixed = 0
        for uid, info in self.signin_data.items():
            if not uid.isdigit() or not isinstance(info, dict):
                continue          # 只处理纯数字 QQ 号，跳过 lottery / lottery3d / __xxx__
            if "ep" not in info:
                info["ep"] = int(info.get("total_points", 0) * self.EP_PER_POINT
                                 + info.get("bond", 0.0) * self.EP_PER_BOND)
                fixed += 1
        if fixed:
            self.save_data()
        return fixed

    # ==================== 通用回复工具 ====================
    async def _reply(self, ctx, text: str = "", at=None):
        """统一回复出口。
        ctx：可传 MessageEvent，也可传 group_id（int/str）。
        at ：要 @ 的 QQ 号；不传则不加 @。
        注意：text 的前导空格会被保留，与原 [CQ:at] 拼接完全等价。
        """
        group_id = getattr(ctx, "group_id", ctx)
        if at is None or at == "":
            msg = text
        else:
            msg = f"[CQ:at,qq={at}]" + text
        return await self.bot.api.send_group_msg(group_id, msg)
    # ======================================================

    # ==================== ⭐ 应援值系统 ====================
    def get_bond_level(self, bond: float):
        """根据应援值返回 (主级名, 小级号, 图标, 下一级阈值或 None)

        例：(陌生, 1, 🚶, 2.0) / (默契, 3, 🤝, 216.0) / (永恒, 4, ⏳, 4414.0) / (EX, 27, ✨, ...)
        """
        bond = float(bond)

        # ① 前 9 主级：主级区间等分为 N 个小级
        for name, icon, lo, hi, n in self.BOND_TIERS:
            if bond < hi:
                span = (hi - lo) / n
                sub = int((bond - lo) // span) + 1 if span > 0 else 1
                sub = max(1, min(sub, n))
                return name, sub, icon, lo + span * sub

        # ② 永恒 1~10：第 k 级跨度 = ETERNAL_STEP × k
        cur = float(self.ETERNAL_BASE)
        for k in range(1, self.ETERNAL_N + 1):
            span = self.ETERNAL_STEP * k
            if bond < cur + span:
                return "永恒", k, self.ETERNAL_ICON, cur + span
            cur += span

        # ③ EX：每级固定 EX_SPAN，无上限
        k = int((bond - cur) // self.EX_SPAN) + 1
        return "EX", k, self.EX_ICON, cur + self.EX_SPAN * k

    def get_bond_range(self, bond: float):
        """返回当前等级区间的 (起点, 终点)，用于算本级进度"""
        bond = float(bond)
        for name, icon, lo, hi, n in self.BOND_TIERS:
            if bond < hi:
                span = (hi - lo) / n
                sub = int((bond - lo) // span) + 1 if span > 0 else 1
                sub = max(1, min(sub, n))
                return lo + span * (sub - 1), lo + span * sub
        cur = float(self.ETERNAL_BASE)
        for k in range(1, self.ETERNAL_N + 1):
            span = self.ETERNAL_STEP * k
            if bond < cur + span:
                return cur, cur + span
            cur += span
        k = int((bond - cur) // self.EX_SPAN) + 1
        start = cur + self.EX_SPAN * (k - 1)
        return start, start + self.EX_SPAN

    def bond_progress(self, bond: float):
        """返回 (等级标签, 本级进度 0~1)"""
        try:
            start, end = self.get_bond_range(bond)
            pct = (float(bond) - start) / (end - start) if end > start else 0.0
        except Exception:
            return self.bond_tag(bond), 0.0
        return self.bond_tag(bond), max(0.0, min(1.0, pct))

    def bond_tag(self, bond: float) -> str:
        """显示用标签，如「默契 2」「永恒 10」「EX 27」"""
        name, sub, _, _ = self.get_bond_level(bond)
        return f"{name} {sub}"

    def settle_bond(self, user_data: dict) -> float:
        """惰性结算：扣除 [上次结算日+1, 昨天] 每个遗漏日的 0.1~0.3 应援值。
        返回本次实际扣除的总量（正数），并把 bond_settle_date 更新为今天。
        今天不预扣（今天尚未结束，交由签到时判断）。"""
        today = datetime.now().date()
        settle_str = user_data.get("bond_settle_date")

        if not settle_str:                       # 兜底：无记录则视为今天
            user_data["bond_settle_date"] = today.isoformat()
            self.save_data()
            return 0.0

        settle_date = datetime.strptime(settle_str, "%Y-%m-%d").date()
        if settle_date >= today:                 # 今天已结算过，跳过
            return 0.0

        old_bond = user_data.get("bond", 0.0)
        bond = old_bond
        cur = settle_date + timedelta(days=1)
        while cur < today:                       # 补算遗漏日，最低扣到 0.0
            decay = round(random.uniform(self.BOND_DECAY_MIN, self.BOND_DECAY_MAX), 2)
            bond = max(0.0, round(bond - decay, 2))
            cur += timedelta(days=1)

        user_data["bond"] = bond
        user_data["bond_settle_date"] = today.isoformat()
        self.save_data()
        return round(old_bond - bond, 2)
    # ======================================================

    # ==================== 签到功能 ====================
    def calculate_extra_points(self, consecutive_days):
        if consecutive_days < 2:
            return 0
        extra = 10 + (consecutive_days - 2)
        return min(extra, 30)

    @on_message(keywords=["签到", "sign", "qd"])
    async def sign_in(self, event: MessageEvent):
        msg = event.raw_message.strip()
        if msg not in ["签到", "sign", "qd"]:
            return
        user_id = str(event.user_id)
        today = datetime.now().date()

        user_data = self.get_user_data(user_id)
        last_sign_str = user_data.get("last_sign")
        last_consecutive = user_data.get("consecutive_days", 0)

        if last_sign_str == today.isoformat():
            # ⭐ 重复签到时也显示当前应援值
            bond = user_data.get("bond", 0.0)
            tier, sub, level_icon, _ = self.get_bond_level(bond)
            await self.bot.api.send_group_msg(
                event.group_id,
                f"[CQ:at,qq={user_id}] 你今天已经应援过了哦！当前连续应援：{last_consecutive} 天\n"
                f"💕 对{self.IDOL_NAME}的应援值：{bond:.2f}（{tier} {sub} {level_icon}）"
            )
            return

        # ⭐ 结算遗漏日：今天之前未签到的天数，扣除应援值
        deducted = self.settle_bond(user_data)

        if last_sign_str:
            last_sign = datetime.strptime(last_sign_str, "%Y-%m-%d").date()
            if last_sign == today - timedelta(days=1):
                consecutive_days = last_consecutive + 1
            else:
                consecutive_days = 1
        else:
            consecutive_days = 1

        base_points = 20
        extra = self.calculate_extra_points(consecutive_days)
        total_points_award = base_points + extra

        old_total = user_data.get("total_points", 0)
        new_total = old_total + total_points_award

        # ⭐ 签到增加应援值 [0.5, 1.0]
        bond_gain = round(random.uniform(self.BOND_SIGN_MIN, self.BOND_SIGN_MAX), 2)
        user_data["bond"] = round(user_data.get("bond", 0.0) + bond_gain, 2)

        user_data["last_sign"] = today.isoformat()
        user_data["consecutive_days"] = consecutive_days
        user_data["total_points"] = new_total
        sign_dev = self.add_ep(user_data, total_points_award, "sign")     # 成长值 ×1.5
        self.save_data()

        # ⭐ 拼装应援值回复行
        bond = user_data["bond"]
        tier, sub, level_icon, _ = self.get_bond_level(bond)
        bond_line = f"\n💕 应援值 +{bond_gain:.2f} → {bond:.2f}（{tier} {sub} {level_icon}）"
        if deducted > 0:
            bond_line = f"\n（期间有些淡忘你，应援值 -{deducted:.2f}）" + bond_line

        if extra > 0:
            reward_text = (f"获得 {total_points_award}P / {sign_dev:,}Dev"
                           f"（基础20 + 连续{consecutive_days}天奖励{extra}）")
        else:
            reward_text = f"获得 {total_points_award}P / {sign_dev:,}Dev"
        sign_text = (f"[CQ:at,qq={user_id}] 今日应援成功！{reward_text}，"
                     f"当前共 {new_total}P / {user_data['ep']:,}Dev，"
                     f"你已经连续应援了 {consecutive_days} 天哦~{bond_line}")

        img_path = os.path.join(self.img_dir, self.default_img)
        await self.bot.api.send_group_msg(event.group_id, sign_text)
        if os.path.exists(img_path):
            # 注意：send_group_msg 没有 image_path 参数，必须用消息段发送
            try:
                await self._send_local_image(event.group_id, img_path)
            except Exception as e:
                logger.warning(f"[签到] 签到配图发送失败: {type(e).__name__}: {e}")

    # ⭐ 查询应援（旧词「查询好感」保留兼容）
    @on_message(message_type="group", keywords=["查询应援", "查询好感"])
    async def query_bond(self, event: MessageEvent):
        if event.raw_message.strip() not in ("查询应援", "查询好感"):
            return

        user_id = str(event.user_id)
        user_data = self.get_user_data(user_id)

        # 查询时同样惰性结算遗漏日
        deducted = self.settle_bond(user_data)

        bond = user_data.get("bond", 0.0)
        tier, sub, level_icon, next_th = self.get_bond_level(bond)

        reply = f"[CQ:at,qq={user_id}] 💕 对{self.IDOL_NAME}的应援值：{bond:.2f}（{tier} {sub} {level_icon}）"
        
        # ⭐ 拼接心里话（按主级触发，跨小级不换词）
        words = self.BOND_WORDS.get(tier, "")
        if words:
            reply += f"\n🎤 {self.IDOL_NAME}：“{words}”"

        if deducted > 0:
            reply += f"\n（你已经有些日子没签到了，应援值 -{deducted:.2f}）"
        if next_th is not None:
            try:
                _lbl, _pct = self.bond_progress(bond)
                pct_txt = f" · 本级进度 {_pct * 100:.1f}%"
            except Exception:
                pct_txt = ""
            reply += f"\n距「{self.bond_tag(next_th)}」还差 {round(next_th - bond, 2):.2f}{pct_txt}"
        await self.bot.api.send_group_msg(event.group_id, reply)

    @on_message(keywords=["查看积分", "chkpts"])
    async def points_query(self, event: MessageEvent):
        user_id = str(event.user_id)
        user_data = self.get_user_data(user_id)
        points = user_data.get("total_points", 0)
        consec = user_data.get("consecutive_days", 0)
        ep = self.ep_of(user_data)
        today = datetime.now().date().isoformat()
        dev_today = int(user_data.get("dev_today", 0)) if user_data.get("dev_date") == today else 0
        self.save_data()
        await self._reply(
            event.group_id,
            f" 当前积分：{points}P，连续签到：{consec} 天\n"
            f" 成长值：{ep:,}Dev\n"
            f" 今日成长：+{dev_today:,}Dev",
            at=user_id)

    # 🥚 扭蛋 N 连的精确分布（卷积，纯 Python，按 N 缓存）
    GACHA_PROB_MIN = 14       # 概率行下限抽数（414 每日上限 = 14 + 50×8；<14 抽分布太粗、稀有度没意义）

    _GACHA_CDF = {}

    @classmethod
    def _gacha_cdf(cls, n: int):
        """n 连总分的 CDF（n=1..50 需预先调用或按需构建）"""
        cdf = cls._GACHA_CDF.get(n)
        if cdf is None:
            tot_w = float(sum(w for w, _, _ in cls.WHEEL_POOL))
            dist = [1.0]
            for _ in range(n):
                nxt = [0.0] * (len(dist) + max(pr for _, pr, _ in cls.WHEEL_POOL))
                for i, pv in enumerate(dist):
                    if pv <= 0:
                        continue
                    for w, prize, _ in cls.WHEEL_POOL:
                        nxt[i + prize] += pv * (w / tot_w)
                dist = nxt
            acc = 0.0
            cdf = []
            for pv in dist:
                acc += pv
                cdf.append(acc)
            cls._GACHA_CDF[n] = cdf
        return cdf

    @staticmethod
    def _pct_str(p: float) -> str:
        p100 = p * 100.0
        if p100 >= 1:
            return f"{p100:.2f}%"
        if p100 >= 0.01:
            return f"{p100:.4f}%"
        return f"{p100:.3e}%"

    def _gacha_prob_line(self, total_prize: int, n: int) -> str:
        """单边概率行：取 P(X≤x) / P(X≥x) 中较小的那一边（= 更稀有的方向）"""
        cdf = self._gacha_cdf(int(n))
        x = int(total_prize)
        if x < 0 or x >= len(cdf):
            return ""
        le = cdf[x]
        ge = 1.0 - (cdf[x - 1] if x > 0 else 0.0)
        if le <= ge:
            return f"📊 P(X ≤ {x}) = {self._pct_str(le)}\n"
        return f"📊 P(X ≥ {x}) = {self._pct_str(ge)}\n"

    # 🥚 扭蛋机（基于原版修改的连抽版，包含每日上限 & 群共享CD）
    @on_message(message_type="group", keywords=["扭蛋", "gacha"])
    async def twist_gacha(self, event: MessageEvent):
        msg = event.raw_message.strip()
        
        # 1. 解析抽奖次数
        if not (msg.startswith("扭蛋") or msg.startswith("gacha")):
            return
        
        # 把指令词删掉，剩下的如果是数字，就是抽奖次数
        num_str = msg.replace("扭蛋", "").replace("gacha", "").strip()
        count = 1
        if num_str:
            if num_str.isdigit():
                count = int(num_str)
            else:
                return  # 后面跟的不是纯数字（比如“扭蛋 help”），直接忽略

        if count <= 0:
            return
        if count > 50:
            await self._reply(event.group_id, f" 一次最多只能扭 50 次哦！", at=event.user_id)
            return

        user_id = str(event.user_id)
        user_data = self.get_user_data(user_id)
        today = datetime.now().date().isoformat()
        group_id = str(event.group_id)

        # ⭐ 群共享 CD 校验
        import time
        now_ts = time.time()
        cd_until = self._group_gacha_cd.get(group_id, 0)
        if now_ts < cd_until:
            wait_s = int(cd_until - now_ts) + 1
            await self._reply(event.group_id, f" 本群扭蛋机正在冷却中，请等待 {wait_s} 秒后再试哦~", at=user_id)
            return

        # ⭐ 2. 每日上限检查与重置
        if user_data.get("gacha_date") != today:
            user_data["gacha_date"] = today
            user_data["gacha_count"] = 0

        used = user_data.get("gacha_count", 0)
        remain = self.GACHA_DAILY_LIMIT - used

        if remain <= 0:
            await self._reply(event.group_id, f" 你今天已经扭了 {self.GACHA_DAILY_LIMIT} 次啦，明天再来吧！", at=user_id)
            return
        if count > remain:
            await self._reply(event.group_id, f" 你今日剩余的扭蛋次数只有 {remain} 次了，请减少连抽数量！", at=user_id)
            return

        # 3. 检查积分并扣费
        total_cost = self.WHEEL_PRICE * count
        if user_data.get("total_points", 0) < total_cost:
            await self._reply(event.group_id, f" 积分不足！{count} 次扭蛋需要 {total_cost} 积分。", at=user_id)
            return

        user_data["total_points"] -= total_cost
        user_data["gacha_count"] = used + count  # ⭐ 记录已用次数
        self._group_gacha_cd[group_id] = now_ts + self.GACHA_CD  # ⭐ 刷新群 CD
        
        weights = [w[0] for w in self.WHEEL_POOL]
        
        # 4. 循环抽奖并汇总
        results = {}       # 记录抽到的奖项 {文案: 数量}
        total_prize = 0    # 本次总计获得的积分
        total_dev = 0      # 本次总计获得的成长值

        for _ in range(count):
            _, prize, label = random.choices(self.WHEEL_POOL, weights=weights, k=1)[0]
            
            # 累加数据
            user_data["total_points"] += prize
            total_dev += self.add_ep(user_data, prize, "gacha")   # 只算奖品，×0.6
            total_prize += prize
            results[label] = results.get(label, 0) + 1
            
        self.save_data()

        # 5. 组装发送文案
        new_remain = self.GACHA_DAILY_LIMIT - user_data["gacha_count"]
        if count == 1:
            # 单抽：保持原样
            label = list(results.keys())[0]
            got_line = f"获得 {total_prize}P / {total_dev:,}Dev\n" if total_prize > 0 else ""
            reply = (f"[CQ:at,qq={user_id}] 🍀 扭蛋机：\n{label}\n"
                     f"{got_line}"
                     f"当前总积分：{user_data['total_points']}P（今日剩余 {new_remain} 次）")
        else:
            # 连抽：显示汇总
            reply = f"[CQ:at,qq={user_id}] 🍀 扭蛋机 x{count}：\n"
            for label, num in results.items():
                reply += f"  ▸ {label} ×{num}\n"
            reply += f"━━━━━━━━━━━━\n"
            reply += f"消耗：{total_cost}P | 获得：{total_prize}P / {total_dev:,}Dev\n"
            if count >= int(getattr(self, "GACHA_PROB_MIN", 10)):
                try:
                    reply += self._gacha_prob_line(total_prize, count)
                except Exception:
                    logger.debug("[扭蛋] 概率行生成失败", exc_info=True)
            reply += f"当前总积分：{user_data['total_points']}P（今日剩余 {new_remain} 次）"

        # 6. 延迟并发送
        await asyncio.sleep(random.uniform(1.0, 2.0))

        await self.bot.api.send_group_msg(event.group_id, reply)

    # 🎁 管理员赠送/扣除积分
    @on_message(message_type="group", keywords=["赠送"])
    async def admin_give_points(self, event: MessageEvent):
        msg = event.raw_message.strip()
        
        if "赠送" not in msg:
            return
        if str(event.user_id) != self.ADMIN_QQ:
            return

        target_id = None
        amount = None
        text_content = ""

        # 1. 直接解析 event.message 数组（最准的方式）
        if isinstance(event.message, list):
            for seg in event.message:
                if isinstance(seg, dict):
                    if seg.get("type") == "at":
                        target_id = str(seg.get("data", {}).get("qq", ""))
                    elif seg.get("type") == "text":
                        text_content += seg.get("data", {}).get("text", "")
        else:
            text_content = str(event.message)

        # 2. 如果数组里没找到 @，尝试从 raw_message 找 CQ 码（兜底）
        if not target_id:
            at_match = re.search(r'\[CQ:at,qq=(\d+)(?:,[^\]]*)?\]', msg)
            if at_match:
                target_id = at_match.group(1)
                # 清理掉 CQ 码，避免里面的数字被误当成积分
                text_content = re.sub(r'\[CQ:at[^\]]+\]', '', msg)

        # 3. 如果还是没有 @，说明是纯文本格式 "赠送 123456 100"
        if not target_id:
            match = re.search(r'赠送\s+(\d+)\s+(-?\d+)', msg)
            if match:
                target_id = match.group(1)
                amount = int(match.group(2))
        else:
            # 4. 已经有 @ 了，从提取到的文本内容里找积分数字
            nums = re.findall(r'-?\d+', text_content)
            if nums:
                amount = int(nums[-1])  # 通常最后面的数字是积分

        # 最终校验
        if not target_id or amount is None:
            await self.bot.api.send_group_msg(
                event.group_id,
                "格式错误！请使用：赠送 QQ号 积分 或 @对方 赠送 积分\n（正数为增加，负数为扣除）"
            )
            return

        if amount == 0:
            await self.bot.api.send_group_msg(event.group_id, "赠送数量不能为 0！")
            return
        if abs(amount) > 100000:
            await self.bot.api.send_group_msg(event.group_id, "单次操作不能超过 10 万积分，防止手滑！")
            return

        # 发放/扣除
        target_data = self.get_user_data(target_id)
        current_points = target_data.get("total_points", 0)
        target_data["total_points"] = current_points + amount
        self.save_data()

        if amount > 0:
            action_text = f"✅ 管理员已成功赠送 [CQ:at,qq={target_id}] {amount} 积分！"
        else:
            action_text = f"⚠️ 管理员已扣除 [CQ:at,qq={target_id}] {abs(amount)} 积分！"

        await self.bot.api.send_group_msg(
            event.group_id,
            f"{action_text}\n"
            f"TA 当前的总积分为：{target_data['total_points']}"
        )

    # ==================== 🎁 应援系统 ====================
    # 应援商店：查看物品清单
    @on_message(message_type="group", keywords=["应援商店"])
    async def show_support_shop(self, event: MessageEvent):
        if event.raw_message.strip() != "应援商店":
            return
        reply = "🎁 应援商店 🎁\n"
        for code, item in self.SUPPORT_ITEMS.items():
            reply += f"{code}. {item['icon']} {item['name']}：{item['price']} 积分（+{item['bond']} 应援值）\n"
        reply += "发送「购买 编号」购买（如：购买 A）\n"
        reply += "发送「应援 编号」使用（如：应援 A）"
        await self.bot.api.send_group_msg(event.group_id, reply)

    # 购买应援物品
    @on_message(message_type="group", keywords=["购买", "买"])
    async def buy_support(self, event: MessageEvent):
        # 只认「购买/买 + 单个编号」，避免「买彩票」「买不起」之类被截胡
        m = re.fullmatch(r"(?:购买|买)\s*([A-Za-z])", event.raw_message.strip())
        if not m:
            return
        user_id = str(event.user_id)
        code = m.group(1).upper()
        if code not in self.SUPPORT_ITEMS:
            await self._reply(event.group_id, f" 编号无效，发送「应援商店」查看物品清单", at=user_id)
            return

        item = self.SUPPORT_ITEMS[code]
        user_data = self.get_user_data(user_id)
        if user_data.get("total_points", 0) < item["price"]:
            await self._reply(event.group_id, f" 积分不足！{item['name']} 需要 {item['price']} 积分。", at=user_id)
            return

        user_data["total_points"] -= item["price"]
        supports = user_data.setdefault("supports", {})
        supports[code] = supports.get(code, 0) + 1
        self.save_data()

        total = sum(supports.values())
        await self.bot.api.send_group_msg(
            event.group_id,
            f"[CQ:at,qq={user_id}] ✅ 成功购买 {item['icon']} {item['name']}！\n"
            f"当前背包共 {total} 个应援物品，剩余积分 {user_data['total_points']}"
        )

    # 使用应援物品（加应援值）
    @on_message(message_type="group", keywords=["应援"])
    async def use_support(self, event: MessageEvent):
        # 只认「应援 + 单个编号」，避免「应援排行」「应援商店」被截胡
        m = re.fullmatch(r"应援\s*([A-Za-z])", event.raw_message.strip())
        if not m:
            return
        user_id = str(event.user_id)
        code = m.group(1).upper()
        if code not in self.SUPPORT_ITEMS:
            await self._reply(event.group_id, f" 编号无效，发送「应援商店」查看物品清单", at=user_id)
            return

        user_data = self.get_user_data(user_id)
        supports = user_data.get("supports", {})
        if supports.get(code, 0) <= 0:
            item = self.SUPPORT_ITEMS[code]
            await self._reply(event.group_id, f" 你背包里没有 {item['icon']} {item['name']}，先发送「购买 {code}」吧！", at=user_id)
            return

        # 先结算遗漏日
        self.settle_bond(user_data)

        # 消耗物品 + 加应援值
        item = self.SUPPORT_ITEMS[code]
        supports[code] -= 1
        if supports[code] <= 0:
            del supports[code]
        user_data["supports"] = supports

        bond_gain = item["bond"]
        user_data["bond"] = round(user_data.get("bond", 0.0) + bond_gain, 2)
        self.save_data()

        bond = user_data["bond"]
        tier, sub, level_icon, _ = self.get_bond_level(bond)
        await self.bot.api.send_group_msg(
            event.group_id,
            f"[CQ:at,qq={user_id}] {item['icon']} 使用了 {item['name']}！\n"
            f"💕 应援值 +{bond_gain:.2f} → {bond:.2f}（{tier} {sub} {level_icon}）"
        )

    # 查看应援背包
    @on_message(message_type="group", keywords=["我的应援"])
    async def my_supports(self, event: MessageEvent):
        if event.raw_message.strip() != "我的应援":
            return
        user_id = str(event.user_id)
        user_data = self.get_user_data(user_id)
        supports = user_data.get("supports", {})
        if not supports:
            await self._reply(event.group_id, f" 你还没有应援物品，发送「应援商店」逛逛吧！", at=user_id)
            return
        reply = f"[CQ:at,qq={user_id}] 你的应援背包：\n"
        for code, count in supports.items():
            item = self.SUPPORT_ITEMS.get(code)
            if item and count > 0:
                reply += f"{item['icon']} {item['name']} ×{count}\n"
        reply += "发送「应援 编号」使用"
        await self.bot.api.send_group_msg(event.group_id, reply)
    # ======================================================
    # ==================== 🎮 24点游戏 ====================
    def _check_24(self, nums):
        """判断4个数字是否能算出24（用于出题）"""
        if len(nums) == 1:
            return abs(nums[0] - 24) < 1e-5
        for i in range(len(nums)):
            for j in range(len(nums)):
                if i != j:
                    a, b = nums[i], nums[j]
                    rest = [nums[k] for k in range(len(nums)) if k != i and k != j]
                    if self._check_24(rest + [a + b]): return True
                    if self._check_24(rest + [a - b]): return True
                    if self._check_24(rest + [b - a]): return True
                    if self._check_24(rest + [a * b]): return True
                    if b != 0 and self._check_24(rest + [a / b]): return True
                    if a != 0 and self._check_24(rest + [b / a]): return True
        return False

    def _solve_24(self, nums):
        """求解并返回一个正确的算式字符串（带括号）"""
        if len(nums) == 1:
            if abs(nums[0][0] - 24) < 1e-5:
                return nums[0][1]
            return None
        for i in range(len(nums)):
            for j in range(len(nums)):
                if i != j:
                    a, expr_a = nums[i]
                    b, expr_b = nums[j]
                    rest = [nums[k] for k in range(len(nums)) if k != i and k != j]
                    
                    res = self._solve_24(rest + [(a + b, f"({expr_a}+{expr_b})")])
                    if res: return res
                    
                    res = self._solve_24(rest + [(a - b, f"({expr_a}-{expr_b})")])
                    if res: return res
                    
                    res = self._solve_24(rest + [(b - a, f"({expr_b}-{expr_a})")])
                    if res: return res
                    
                    res = self._solve_24(rest + [(a * b, f"({expr_a}*{expr_b})")])
                    if res: return res
                    
                    if b != 0:
                        res = self._solve_24(rest + [(a / b, f"({expr_a}/{expr_b})")])
                        if res: return res
                    if a != 0:
                        res = self._solve_24(rest + [(b / a, f"({expr_b}/{expr_a})")])
                        if res: return res
        return None

    async def _24_timeout_task(self, group_id, nums):
        """后台定时任务：30秒后自动作废并公布答案"""
        await asyncio.sleep(self.GAME_24_TIMEOUT)
        
        # 如果时间到了，且题目还是这道题（没被解开，也没被换掉）
        if self._24_points.get(group_id) == nums:
            self._24_points.pop(group_id, None)
            
            # 计算答案
            ans_expr = self._solve_24([(n, str(n)) for n in nums])
            if ans_expr:
                # 去除最外层多余的括号
                if ans_expr.startswith("(") and ans_expr.endswith(")"):
                    ans_expr = ans_expr[1:-1]
            else:
                ans_expr = "无解（出错了）"

            await self.bot.api.send_group_msg(
                group_id,
                f"⏰ 时间到！这道题作废啦~\n"
                f"【 {nums[0]} , {nums[1]} , {nums[2]} , {nums[3]} 】\n"
                f"🎤 正确答案是：{ans_expr} = 24 哦！\n"
                f"（发送「24点」继续挑战）"
            )

    @on_message(message_type="group", keywords=["24点"])
    async def game_24(self, event: MessageEvent):
        if event.raw_message.strip() != "24点":
            return
            
        group_id = str(event.group_id)
        import time
        
        # 当前群如果已经有题目了，直接提示（不需要再检查超时了，超时会有后台任务自动清理）
        if group_id in self._24_points:
            await self.bot.api.send_group_msg(
                event.group_id, 
                f"[CQ:at,qq={event.user_id}] 当前的题目还没解出来呢，大家再想想！\n"
                f"题目：{self._24_points[group_id]}"
            )
            return

        # 生成必定有解的4个数字
        while True:
            nums = [random.randint(1, 13) for _ in range(4)]
            if self._check_24(nums):
                break
                
        self._24_points[group_id] = nums
        
        # ⭐ 启动 30 秒超时后台任务
        self._track_task(self._24_timeout_task(group_id, nums))
        
        await self.bot.api.send_group_msg(
            event.group_id,
            f"🎵 みのり考考你！\n用这四个数字算出 24 吧（限时 {self.GAME_24_TIMEOUT} 秒）：\n"
            f"【 {nums[0]} , {nums[1]} , {nums[2]} , {nums[3]} 】\n"
            f"直接在群里发送你的算式抢答（例如：1+2+3+4）"
        )

    @on_message(message_type="group")
    async def answer_24(self, event: MessageEvent):
        group_id = str(event.group_id)
        nums = self._24_points.get(group_id)
        
        # 如果当前群没有题目，直接忽略
        if not nums:
            return
            
        msg = event.raw_message.strip()
        
        # 1. 格式过滤：只处理只包含数字、空格、括号和四则运算的纯算式
        if not re.fullmatch(r'[\d\+\-\*\/\(\)\s]{3,50}', msg):
            return
            
        # 2. 提取算式里的所有数字
        used_nums = [int(n) for n in re.findall(r'\d+', msg)]
        
        # 3. 数字比对：如果不是题目里的 4 个数字，说明是在聊别的，直接静默忽略
        if sorted(used_nums) != sorted(nums):
            return
            
        user_id = str(event.user_id)
        
        # 4. 计算
        try:
            result = eval(msg)
            if abs(result - 24) < 1e-5:
                # 答对！
                user_data = self.get_user_data(user_id)
                
                # 每日积分上限（最多 5 次）
                DAILY_24_REWARD_LIMIT = 5
                today = datetime.now().date().isoformat()
                
                if user_data.get("24_date") != today:
                    user_data["24_date"] = today
                    user_data["24_count"] = 0
                
                current_count = user_data.get("24_count", 0)
                
                # 算对清除本题
                self._24_points.pop(group_id, None)
                
                got_points = current_count < DAILY_24_REWARD_LIMIT
                if got_points:
                    user_data["24_count"] = current_count + 1
                    user_data["total_points"] = user_data.get("total_points", 0) + 50
                dev_24 = self.add_ep(user_data, 50, "24")       # 无视每日上限，×2.0
                # 累计答对次数（排行用，永不清零）
                user_data["game24_total"] = user_data.get("game24_total", 0) + 1
                self.save_data()

                lines = ["✨ 回答正确！",
                         f"[CQ:at,qq={user_id}] 算式：{msg} = 24"]
                if got_points:
                    lines.append(f"🎁 获得 50P / {dev_24:,}Dev")
                else:
                    lines.append(f"🎁 获得 {dev_24:,}Dev")
                lines.append(f" 答对次数：{user_data['game24_total']}")
                rank = await self._group_rank(group_id, user_id, "game24_total")
                if rank and rank <= int(getattr(self, "CHAR_RANK_SHOW_TOP", 5)):
                    lines.append(f" 群排名：第 {rank} 名")
                await self.bot.api.send_group_msg(event.group_id, "\n".join(lines))
            else:
                await self._reply(event.group_id, f" 算出来是 {result} 哦，不是 24 呢，再检查一下吧～", at=user_id)
        except ZeroDivisionError:
            await self._reply(event.group_id, f" 数学法则警告：不能除以 0 哦！", at=user_id)
        except Exception:
            pass
    # ======================================================
    

    # ==================== 双色球功能 ====================
    def _get_lottery(self):
        return self.signin_data["lottery"]

    def _save_lottery(self, lottery):
        self.signin_data["lottery"] = lottery
        self.save_data()

    def _generate_ticket(self):
        reds = sorted(random.sample(range(1, 34), 6))  # 保持排序，但开奖不排序
        blue = random.randint(1, 16)
        return reds, blue

    def _calc_prize(self, user_reds, user_blue, win_reds, win_blue):
        """返回 (等级名, 单注奖金)；未中奖返回 (None, 0)"""
        red_hit = len(set(user_reds) & set(win_reds))
        blue_hit = (user_blue == win_blue)
        return self.REWARD_TABLE.get((red_hit, blue_hit), (None, 0))

    def _format_ticket(self, reds, blue):
        return " ".join(f"{r:02d}" for r in reds) + f" + {blue:02d}"

    @staticmethod
    def _bet_blues(bet):
        """读取票的蓝球列表：优先 blues，兼容老的单个 blue 字段"""
        bs = bet.get("blues")
        if isinstance(bs, list):
            return bs
        b0 = bet.get("blue")
        return [b0] if isinstance(b0, int) else []

    def _format_raw(self, bet):
        """按购买时的原始形态展示：胆码 (拖码) + 蓝球 [×N倍] [（N红M蓝）]"""
        dan = bet.get("dan")
        tuo = bet.get("tuo")
        if dan is not None and tuo is not None:
            head = " ".join(f"{r:02d}" for r in dan)
            if tuo:
                head = (head + " (" + " ".join(f"{r:02d}" for r in tuo) + ")").strip()
        else:
            head = " ".join(f"{r:02d}" for r in bet.get("reds") or [])
        reds = head
        blues_l = self._bet_blues(bet)
        blues = " ".join(f"{b:02d}" for b in blues_l)
        s = f"{reds} + {blues}"
        mult = int(bet.get("multiple", 1))
        if mult > 1:
            s += f" ×{mult}倍"
        if dan is not None and tuo is not None:
            n_r = len(dan) + len(tuo)
            cls = "胆拖" if dan else "复式"
        else:
            n_r = len(bet.get("reds") or [])
            cls = "复式"
        n_b = len(blues_l)
        if n_r > 6 or n_b > 1:
            s += f"（{cls} {n_r}红{n_b}蓝）"
        return s

    def _bet_counts(self, reds, blues, multiple):
        """返回 (注数, 花费)"""
        from math import comb
        count = comb(len(reds), 6) * len(blues) * max(1, multiple)
        return count, count * int(getattr(self, "LOTTERY_PRICE_PER_TICKET", 2))

    def _current_period(self):
        """返回当前期号（纯读，不写盘）。

        跨年时只在内存里把期号纠正为 1，等下次开奖 / 买票落盘时才持久化，
        避免「查询类指令」产生副作用。
        """
        now = datetime.now()
        lottery = self._get_lottery()
        if lottery.get("period_year") != now.year:
            lottery["period_year"] = now.year
            lottery["period"] = 1
        return f"{now.year}{lottery['period']:03d}"

    def _advance_period(self):
        lottery = self._get_lottery()
        lottery["period"] += 1
        lottery["period_year"] = datetime.now().year
        lottery["reds"] = []
        lottery["blue"] = None
        lottery["is_open"] = False
        lottery["bets"] = {}
        self._save_lottery(lottery)

    def _lottery_buy_locked(self):
        """开奖日「停售时刻 → 开奖时刻」之间锁定投注，返回 (是否锁定, 距开奖剩余秒数)。

        停售时刻优先取 LOTTERY_BUY_DEADLINE（如 20:00），
        未配置时退回旧的「开奖前 N 分钟」规则。
        """
        now = datetime.now()
        if now.weekday() not in self.LOTTERY_DRAW_WEEKDAYS:
            return False, 0
        try:
            dh, dm = [int(x) for x in self.LOTTERY_DRAW_TIME.split(":")[:2]]
            draw_at = now.replace(hour=dh, minute=dm, second=0, microsecond=0)
        except Exception:
            return False, 0

        deadline = None
        raw = getattr(self, "LOTTERY_BUY_DEADLINE", "")
        if raw:
            try:
                lh, lm = [int(x) for x in raw.split(":")[:2]]
                deadline = now.replace(hour=lh, minute=lm, second=0, microsecond=0)
            except Exception:
                deadline = None
        if deadline is None:
            lock_min = int(getattr(self, "LOTTERY_BUY_LOCK_MINUTES", 15))
            if lock_min <= 0:
                return False, 0
            deadline = draw_at - timedelta(minutes=lock_min)

        if deadline <= now < draw_at:
            return True, int((draw_at - now).total_seconds())
        return False, 0

    @on_message(keywords=["双色球", "买彩票", "ssq", "SSQ", "Ssq", "ssQ"])
    async def buy_lottery(self, event: MessageEvent):
        msg = event.raw_message.strip()
        # 让位给「我的双色球」「双色球信息」等子指令
        if msg.startswith(("我的双色球", "我的彩票", "双色球信息", "双色球状态",
                           "彩票信息", "彩票状态", "历史开奖", "双色球历史")):
            return
        head = None
        if msg.startswith("双色球"):
            head = "双色球"
        elif msg.startswith("买彩票"):
            head = "买彩票"
        elif msg[:3].lower() == "ssq":
            head = msg[:3]
        if head is None:
            return

        user_id = str(event.user_id)
        group_id = event.group_id

        locked, left = self._lottery_buy_locked()
        if locked:
            await self._reply(
                group_id,
                f" 本期已于 {getattr(self, 'LOTTERY_BUY_DEADLINE', '') or str(self.LOTTERY_BUY_LOCK_MINUTES) + ' 分钟前'} 停止投注～\n"
                f"还有 {left // 60} 分 {left % 60} 秒开奖，等开完再买下一期吧",
                at=user_id,
            )
            return

        content = msg[len(head):].strip()
        # 全角括号 / 全角逗号统一成半角，兼容中文输入法
        content = (content.replace("（", "(").replace("）", ")")
                          .replace("，", " ").replace(",", " ")
                          .replace("、", " ").replace("　", " "))

        # 和 3D 一致：前缀后必须跟号码或「机选」，否则完全静默（避免 ssqxxx 之类误触发）
        if not re.match(r"^[(（\d]|^(?:机选|random|auto)", content, re.IGNORECASE):
            return

        sample = "双色球 5 12 23 28 31 33 + 7｜复式/胆拖｜倍投加 x5\n机选：ssq 机选 6+1  或  ssq random 6+1"

        is_random = False
        dan, tuo = [], []

        # 机选：机选 <红球个数>+<蓝球个数> [x倍数]
        m_jx = re.fullmatch(r"(?:机选|random|auto)\s*(\d+)\s*\+\s*(\d+)(?:\s*[xX×]\s*(\d+))?",
                            content, re.IGNORECASE)
        if m_jx:
            n_red = int(m_jx.group(1))
            n_blue = int(m_jx.group(2))
            multiple = int(m_jx.group(3) or 1)
            # 机选只支持单式（6 红 1 蓝），可加倍数
            if n_red != 6 or n_blue != 1:
                await self._reply(
                    group_id,
                    f" 机选只支持单式（6 红 1 蓝），你填的是 {n_red} 红 {n_blue} 蓝\n"
                    f"如需复式 / 胆拖，请自己选号：双色球 1 2 3 4 5 6 7 + 8",
                    at=user_id)
                return
            _maxm = int(getattr(self, "LOTTERY_MAX_MULTIPLE", 99))
            if multiple < 1 or multiple > _maxm:
                await self._reply(group_id, f" 倍数必须在 1~{_maxm} 之间", at=user_id)
                return
            reds = sorted(random.sample(range(1, 34), 6))
            blues = [random.randint(1, 16)]
            is_random = True
        else:
            # 胆拖：<胆码...> (<拖码...>) + <蓝球...> [x倍数]
            m_dt = re.fullmatch(
                r"([\d\s]*)\(([\d\s]*)\)([\d\s]*)\+([\d\s]+)(?:\s*[xX×]\s*(\d+))?",
                content)
            if m_dt:
                try:
                    dan = sorted(int(x) for x in m_dt.group(1).split())
                    tuo = sorted(int(x) for x in (m_dt.group(2) + " " + m_dt.group(3)).split())
                    blues = sorted(int(x) for x in m_dt.group(4).split())
                    multiple = int(m_dt.group(5) or 1)
                except ValueError:
                    await self._reply(group_id, f" 号码必须为数字！\n示例：{sample}", at=user_id)
                    return
                reds = []          # 胆拖不用 reds
            else:
                # 自选：<红球...> + <蓝球...> [x倍数]
                m = re.fullmatch(r"([\d\s]+)\+([\d\s]+)(?:\s*[xX×]\s*(\d+))?", content)
                if not m:
                    if not content or "+" not in content:
                        await self._reply(group_id, f" 缺少 + 号，请用 + 分隔红球和蓝球\n示例：{sample}", at=user_id)
                    else:
                        await self._reply(group_id, f" 号码必须为数字！\n示例：{sample}", at=user_id)
                    return

                try:
                    reds = sorted(int(x) for x in m.group(1).split())
                    blues = sorted(int(x) for x in m.group(2).split())
                    multiple = int(m.group(3) or 1)
                except ValueError:
                    await self._reply(group_id, f" 号码必须为数字！\n示例：{sample}", at=user_id)
                    return

            # 普通单式/复式 → 统一成 dan=[] / tuo=reds
            if not dan and not tuo and reds:
                tuo = list(reds)

        is_dt = bool(dan or tuo)

        # 蓝球与倍数校验（通用）
        if len(blues) < 1:
            await self._reply(group_id, f" 蓝球至少要选 1 个", at=user_id)
            return
        if len(blues) > self.LOTTERY_MAX_BLUE:
            await self._reply(group_id, f" 蓝球最多选 {self.LOTTERY_MAX_BLUE} 个，当前有 {len(blues)} 个", at=user_id)
            return
        _maxm = int(getattr(self, "LOTTERY_MAX_MULTIPLE", 99))
        if multiple < 1 or multiple > _maxm:
            await self._reply(group_id, f" 倍数必须在 1~{_maxm} 之间", at=user_id)
            return
        if len(set(blues)) != len(blues):
            await self._reply(group_id, f" 蓝球不能重复！", at=user_id)
            return
        if any(b < 1 or b > 16 for b in blues):
            await self._reply(group_id, f" 蓝球范围必须是 1~16！", at=user_id)
            return

        if is_dt:
            # ---- 胆拖校验 ----
            if len(dan) > 6:
                await self._reply(group_id, f" 胆码最多 6 个，当前有 {len(dan)} 个", at=user_id)
                return
            need = 6 - len(dan)
            if len(tuo) < need:
                await self._reply(
                    group_id,
                    f" 拖码不足！{len(dan)} 个胆码还需要从拖码里选 {need} 个，"
                    f"当前拖码只有 {len(tuo)} 个", at=user_id)
                return
            if len(dan) + len(tuo) > self.LOTTERY_MAX_RED:
                await self._reply(
                    group_id,
                    f" 红球总数最多 {self.LOTTERY_MAX_RED} 个，当前 {len(dan) + len(tuo)} 个", at=user_id)
                return
            if len(set(dan + tuo)) != len(dan + tuo):
                await self._reply(group_id, f" 胆码和拖码之间不能有重复号码！", at=user_id)
                return
            if any(r < 1 or r > 33 for r in dan + tuo):
                await self._reply(group_id, f" 红球范围必须是 1~33！", at=user_id)
                return
        else:
            # ---- 单式 / 复式校验 ----
            if len(reds) < 6:
                await self._reply(group_id, f" 红球至少要选 6 个，当前只有 {len(reds)} 个", at=user_id)
                return
            if len(reds) > self.LOTTERY_MAX_RED:
                await self._reply(group_id, f" 红球最多选 {self.LOTTERY_MAX_RED} 个，当前有 {len(reds)} 个", at=user_id)
                return
            if len(set(reds)) != len(reds):
                await self._reply(group_id, f" 红球不能重复！", at=user_id)
                return
            if any(r < 1 or r > 33 for r in reds):
                await self._reply(group_id, f" 红球范围必须是 1~33！", at=user_id)
                return

        # 注数校验
        if is_dt:
            from math import comb as _comb
            count = _comb(len(tuo), 6 - len(dan)) * len(blues) * max(1, multiple)
            total_cost = count * int(getattr(self, "LOTTERY_PRICE_PER_TICKET", 2))
        else:
            count, total_cost = self._bet_counts(reds, blues, multiple)
        _maxcost = int(getattr(self, "LOTTERY_MAX_COST", 20000))
        if total_cost > _maxcost:
            await self._reply(
                group_id,
                f" 单票金额超限！本次需要 {total_cost:,} 积分，上限 {_maxcost:,} 积分（{_maxcost // 2:,} 注）",
                at=user_id)
            return
        if count > self.LOTTERY_MAX_TICKETS:
            await self._reply(
                group_id,
                f" 注数超限！{len(reds)} 红 {len(blues)} 蓝 × {multiple} 倍 = {count:,} 注\n"
                f"单次最多 {self.LOTTERY_MAX_TICKETS:,} 注（消耗 {self.LOTTERY_MAX_TICKETS * self.LOTTERY_PRICE_PER_TICKET:,} 积分）",
                at=user_id)
            return

        user_data = self.get_user_data(user_id)
        if user_data.get("total_points", 0) < total_cost:
            await self._reply(
                group_id,
                f" 积分不够！本次需要 {total_cost:,} 积分，当前余额 {user_data.get('total_points', 0):,} 积分",
                at=user_id)
            return

        lottery = self._get_lottery()
        if lottery["is_open"]:
            await self._reply(group_id, f" 当前期已开奖，已自动进入下一期。请重新发送「买彩票」购买。", at=user_id)
            self._advance_period()
            lottery = self._get_lottery()

        user_data["total_points"] = user_data.get("total_points", 0) - total_cost
        self.save_data()

        ticket = {
            "dan": list(dan), "tuo": list(tuo), "blues": blues, "multiple": multiple,
            "count": count, "cost": total_cost, "group_id": group_id,
        }
        if not is_dt:
            ticket["reds"] = reds          # 兼容旧判定/显示
        lottery["bets"].setdefault(user_id, []).append(ticket)
        self._save_lottery(lottery)

        # 本期已投注数（含刚买的）
        my_total = sum(int(t.get("count", 1)) for t in lottery["bets"].get(user_id, []))

        tag = "机选" if is_random else ""
        from math import comb
        if is_dt:
            if not dan and len(tuo) == 6:
                kind = f"{tag}单式 1 注" + (f" × {multiple} 倍" if multiple > 1 else "")
            elif len(dan) == 6 and not tuo:
                kind = f"{tag}单式 1 注" + (f" × {multiple} 倍" if multiple > 1 else "")
            elif not dan:
                kind = f"{tag}复式 {len(tuo)} 红 {len(blues)} 蓝" + (f" × {multiple} 倍" if multiple > 1 else "")
            else:
                kind = (f"{tag}胆拖 {len(dan)} 胆 {len(tuo)} 拖 {len(blues)} 蓝"
                        + (f" × {multiple} 倍" if multiple > 1 else ""))
            reds_str = " ".join(f"{r:02d}" for r in dan)
            if dan and tuo:
                reds_str = (reds_str + " (" + " ".join(f"{r:02d}" for r in tuo) + ")").strip()
            elif tuo:
                reds_str = " ".join(f"{r:02d}" for r in tuo)
            if len(dan) == 6 and not tuo:
                formula = "单式"
            else:
                formula = (f"C({len(tuo)},{6 - len(dan)}) × {len(blues)}"
                           + (f" × {multiple}" if multiple > 1 else ""))
        else:
            if len(reds) == 6 and len(blues) == 1 and multiple == 1:
                kind = f"{tag}单式 1 注"
            elif len(reds) == 6 and len(blues) == 1:
                kind = f"{tag}单式 1 注 × {multiple} 倍"
            else:
                kind = f"{tag}复式 {len(reds)} 红 {len(blues)} 蓝" + (f" × {multiple} 倍" if multiple > 1 else "")
            reds_str = " ".join(f"{r:02d}" for r in reds)
            formula = f"C({len(reds)},6) × {len(blues)}" + (f" × {multiple}" if multiple > 1 else "")

        reply = f"[CQ:at,qq={user_id}] ✅ 投注成功！{kind}，共 {count:,} 注，消耗 {total_cost:,} 积分\n"
        reply += f"红球：{reds_str}\n"
        reply += f"蓝球：{' '.join(f'{b:02d}' for b in blues)}\n"
        reply += f"注数：{formula} = {count:,}\n"
        reply += f"本期：{self._current_period()}，当前余额 {user_data['total_points']:,} 积分，本期已投 {my_total:,} 注"
        await self.bot.api.send_group_msg(group_id, reply)

    @on_message(keywords=["我的双色球", "我的彩票", "myssq"])
    async def my_bets(self, event: MessageEvent):
        msg = event.raw_message.strip()
        if msg not in ["我的双色球", "我的彩票", "myssq"]:
            return

        user_id = str(event.user_id)
        lottery = self._get_lottery()
        bets = lottery["bets"].get(user_id, [])

        if not bets:
            await self._reply(event.group_id, f" 你当前期还没有投注，快去「双色球」试试手气吧！", at=user_id)
            return

        total_cnt = sum(int(t.get("count", 1)) for t in bets)
        reply = f"[CQ:at,qq={user_id}] 你的投注（{len(bets)} 张票，共 {total_cnt:,} 注）：\n"
        for i, t in enumerate(bets, 1):
            reply += f"{i}. {self._format_raw(t)}\n"
        total_cost = sum(int(t.get("cost", 0)) for t in bets)
        reply += f"本期已投入 {total_cost:,} 积分\n"
        reply += f"当前期号：{self._current_period()}，{'已开奖' if lottery['is_open'] else '未开奖'}"
        await self.bot.api.send_group_msg(event.group_id, reply)

    @on_message(keywords=["双色球信息", "双色球状态", "彩票信息", "彩票状态"])
    async def lottery_info(self, event: MessageEvent):
        msg = event.raw_message.strip()
        if msg not in ["双色球信息", "双色球状态", "彩票信息", "彩票状态"]:
            return

        lottery = self._get_lottery()
        period = self._current_period()
        is_open = lottery["is_open"]
        total_bets = sum(len(b) for b in lottery["bets"].values())

        reply = f"🎰 {self.LOTTERY_NAME} 第 {period} 期\n"
        if is_open:
            reds_str = " ".join(f"{r:02d}" for r in lottery["reds"])
            reply += f"开奖号码：红球 {reds_str}  + 蓝球 {lottery['blue']:02d}\n"
        else:
            reply += "状态：未开奖\n"
        reply += f"投注人数：{len(lottery['bets'])} 人，总注数：{total_bets} 注"

        # ⭐ 下次开奖时间（原「开奖时间」指令的功能）
        nxt = self._next_draw_datetime()
        if nxt is not None:
            delta = nxt - datetime.now()
            d, rem = delta.days, delta.seconds
            h, m = rem // 3600, (rem % 3600) // 60
            if d > 0:
                left = f"{d} 天 {h} 小时 {m} 分钟"
            elif h > 0:
                left = f"{h} 小时 {m} 分钟"
            else:
                left = f"{max(1, m)} 分钟"
            wd = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][nxt.weekday()]
            reply += f"\n下次开奖：{nxt.strftime('%m-%d')}（{wd}）{nxt.strftime('%H:%M')}，还有 {left}"

        await self.bot.api.send_group_msg(event.group_id, reply)

    @on_message(keywords=["历史开奖", "双色球历史"])
    async def history_draw(self, event: MessageEvent):
        msg = event.raw_message.strip()
        if msg not in ["历史开奖", "双色球历史"]:
            return

        lottery = self._get_lottery()
        history = lottery.get("history", [])
        if not history:
            await self.bot.api.send_group_msg(event.group_id, "暂无历史开奖记录。")
            return

        reply = "📜 最近开奖记录：\n"
        for h in history[-5:]:
            reds_str = " ".join(f"{r:02d}" for r in h["reds"])
            reply += f"第 {h['period']} 期：红球 {reds_str} + 蓝球 {h['blue']:02d}\n"
        await self.bot.api.send_group_msg(event.group_id, reply)

    def _next_draw_datetime(self):
        """返回下一次开奖的 datetime；未启用定时开奖则返回 None"""
        if not getattr(self, "LOTTERY_AUTO_DRAW", False):
            return None
        now = datetime.now()
        hh, mm = (int(x) for x in self.LOTTERY_DRAW_TIME.split(":"))
        for offset in range(8):
            cand = (now + timedelta(days=offset)).replace(hour=hh, minute=mm, second=0, microsecond=0)
            if cand > now and cand.weekday() in self.LOTTERY_DRAW_WEEKDAYS:
                return cand
        return None

    async def _perform_lottery(self, notify_group_id=None):
        lottery = self._get_lottery()
        if lottery["is_open"]:
            if notify_group_id:
                await self.bot.api.send_group_msg(notify_group_id, "当前期已开奖，无需重复开奖。")
            return

        # 本朝无人投注时静默返回：不发公告、不发中奖详情
        if not (lottery.get("bets") or {}) and not getattr(self, "LOTTERY_DRAW_IF_EMPTY", False):
            logger.info("[彩票] 本期无人投注，跳过开奖")
            return

        # 生成开奖号码
        win_reds = sorted(random.sample(range(1, 34), 6))
        win_blue = random.randint(1, 16)
        lottery["reds"] = win_reds
        lottery["blue"] = win_blue
        lottery["is_open"] = True

        period = self._current_period()

        all_winners = []       # [{user_id, win_total, win_dev, details}]，全局中奖名单
        winner_count = 0

        from itertools import combinations

        for user_id, bets in lottery["bets"].items():
            user_data = self.get_user_data(user_id)
            user_win_total = 0
            user_details = []      # 该用户本次所有中奖票的明细

            for bet in bets:
                blues = self._bet_blues(bet)
                mult = max(1, int(bet.get("multiple", 1)))
                if not blues:
                    continue

                # 兼容：新结构 dan/tuo，旧结构 reds
                dan = bet.get("dan")
                tuo = bet.get("tuo")
                if dan is None or tuo is None:
                    reds = bet.get("reds") or []
                    if len(reds) < 6:
                        continue
                    combos = list(combinations(reds, 6))
                else:
                    need = 6 - len(dan)
                    if need < 0 or len(tuo) < need:
                        continue
                    combos = [tuple(dan) + c for c in combinations(tuo, need)]

                # 展开组合逐注判奖，按等级汇总中奖注数
                levels = {}          # {等级: {"n": 中奖注数, "amt": 该等级总奖金}}
                bet_total = 0
                for red_combo in combos:
                    for blue in blues:
                        level, prize = self._calc_prize(red_combo, blue, win_reds, win_blue)
                        if prize > 0:
                            rec_lv = levels.setdefault(level, {"n": 0, "amt": 0})
                            rec_lv["n"] += mult
                            rec_lv["amt"] += prize * mult
                            bet_total += prize * mult

                if bet_total > 0:
                    user_win_total += bet_total
                    user_details.append({
                        "raw": self._format_raw(bet),
                        "levels": [(lv, info["n"], info["amt"]) for lv, info in levels.items()],
                    })

            if user_win_total > 0:
                winner_count += 1
                user_data["total_points"] = user_data.get("total_points", 0) + user_win_total
                lottery_dev = self.add_ep(user_data, user_win_total, "lottery")   # ×1.5
                all_winners.append({
                    "user_id": user_id,
                    "win_total": user_win_total,
                    "win_dev": lottery_dev,
                    "details": user_details,
                })

        self.save_data()

        # 保存历史
        history = lottery.get("history", [])
        history.append({"period": period, "reds": win_reds, "blue": win_blue})
        if len(history) > 10:
            history = history[-10:]
        lottery["history"] = history
        self._save_lottery(lottery)

        # ---------- 按群分发公告：每个「有投注的群」都能收到自己的结果 ----------
        reds_str = " ".join(f"{r:02d}" for r in win_reds)
        announcement = (
            f"🎉 {self.LOTTERY_NAME} 第 {period} 期开奖结果 🎉\n"
            f"红球：{reds_str}  蓝球：{win_blue:02d}\n"
            f"本期投注人数：{len(lottery['bets'])} 人，中奖人数：{winner_count} 人"
        )

        bet_groups = set()
        for bl in lottery["bets"].values():
            for b in bl:
                gid = b.get("group_id")
                if gid:
                    bet_groups.add(gid)

        # 预先拼好详情（所有群内容一致）
        detail_msg = ""
        if all_winners:
            detail_msg = "--- 本期中奖详情 ---\n"
            for w in all_winners:
                detail_msg += (f"[CQ:at,qq={w['user_id']}] "
                               f"中奖 {w['win_total']:,}P / {w.get('win_dev', 0):,}Dev\n")
                for d in w["details"]:
                    detail_msg += f"  └ {d['raw']}\n"
                    for lv, n, amt in d["levels"]:
                        detail_msg += f"     {lv} × {n} → {amt:,}P\n"

        for gid in bet_groups:
            try:
                await self.bot.api.send_group_msg(gid, announcement)
                if all_winners:
                    await self.bot.api.send_group_msg(gid, detail_msg)
                else:
                    await self.bot.api.send_group_msg(gid, "本期无人中奖，继续加油~")
            except Exception as e:
                logger.warning(f"[彩票] 开奖公告发送失败({gid}): {e}")

        # 推进到下一期
        self._advance_period()

    # ==================== 🎰 定时开奖 ====================
    async def _lottery_scheduler(self):
        """后台定时器：每 30 秒检查一次是否到达开奖时刻

        不用全局标志位：重载时旧任务的 finally 可能还没执行，
        新任务会误判「已在运行」而直接 return，导致定时器永久停摆。
        多实例并发由开奖锁文件挡住。
        """
        await asyncio.sleep(10)          # 启动后稍等片刻，避开插件加载期
        while True:
            try:
                await self._check_auto_draw()
            except Exception:
                logger.exception("[彩票] 定时开奖检查异常")
            await asyncio.sleep(30)

    async def _check_auto_draw(self):
        """检查是否该开奖。核心防重复手段：
        ① 从磁盘重读 last_auto_draw（不信内存副本，多实例各有一份）
        ② 用「锁文件」原子占位，同一时刻只有一个实例能抢到
        """
        if not getattr(self, "LOTTERY_AUTO_DRAW", False):
            return
        now = datetime.now()
        if now.weekday() not in self.LOTTERY_DRAW_WEEKDAYS:
            return
        hh, mm = (int(x) for x in self.LOTTERY_DRAW_TIME.split(":"))
        if now.hour * 60 + now.minute < hh * 60 + mm:
            return

        today = now.strftime("%Y-%m-%d")

        # ① 以磁盘为准
        try:
            fresh = self.load_data() or {}
        except Exception:
            fresh = {}
        if (fresh.get("lottery") or {}).get("last_auto_draw") == today:
            return

        # ② 原子占位锁：只有成功创建锁文件的实例才继续
        lock_path = os.path.join(str(self.data_dir), f"lottery_draw_{today}.lock")
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
        except FileExistsError:
            return                       # 别的实例已经抢到了
        except Exception as e:
            logger.warning(f"[彩票] 创建开奖锁失败：{e}")
            return

        # 用磁盘上的最新数据，避免用过期副本覆盖
        if fresh:
            self.signin_data = fresh
        lottery = self._get_lottery()

        bets = lottery.get("bets", {})
        if not bets and not getattr(self, "LOTTERY_DRAW_IF_EMPTY", False):
            try:
                os.remove(lock_path)     # 无人投注：放锁，等有人买了再开
            except Exception:
                pass
            return

        # 定时场景没有「当前群」，从投注记录里挑一个群作为兜底通知点
        notify = None
        for bl in bets.values():
            for b in bl:
                if b.get("group_id"):
                    notify = b["group_id"]
                    break
            if notify:
                break

        # ⭐ 开奖过程失败时必须释放锁，否则今天再也不会尝试（一次失败锁死一整天）
        try:
            lottery["last_auto_draw"] = today
            self._save_lottery(lottery)
            logger.info(f"[彩票] 定时开奖 {today} {self.LOTTERY_DRAW_TIME}（公告群 {notify}）")
            await self._perform_lottery(notify)
        except Exception as e:
            logger.exception(f"[彩票] 定时开奖执行失败，已释放锁以便 30 秒后重试: {e}")
            try:
                os.remove(lock_path)
            except Exception:
                pass
            raise

    # ======================================================

    # ==================== 🎭 猜角色 ====================
    def _char_folder(self):
        return self.CHAR_GUESS_DIR or os.path.join(self.img_dir, "char_guess")

    def _char_alias_map(self):
        """读取 aliases.json：{"角色全名": ["别名1", "别名2"]}

        键为角色全名，值与全名/文件夹简称一起构成可接受的答案集合。
        文件不存在或格式错误时返回 {}，退化为旧的「文件夹名;」规则。
        """
        path = os.path.join(self._char_folder(),
                            getattr(self, "CHAR_GUESS_ALIAS_FILE", "aliases.json"))
        try:
            with open(path, encoding="utf-8-sig") as f:
                data = json.load(f)
        except Exception:
            return {}
        if not isinstance(data, dict):
            logger.warning(f"[猜角色] {path} 不是 JSON 对象，已忽略")
            return {}

        def norm(s):
            return re.sub(r"\s+", "", str(s)).lower()

        out = {}
        for name, al in data.items():
            if not isinstance(name, str) or name.startswith("_") or not name.strip():
                continue          # 跳过 "_说明" 之类的注释键
            items = al if isinstance(al, list) else [al]
            out[norm(name)] = [norm(x) for x in items if str(x).strip()]
        if out:
            logger.info(f"[猜角色] 已加载别名表：{len(out)} 个角色")
        return out

    def _char_bank(self):
        """扫描题库，返回角色列表：[{full, aliases, files}]

        优先级：
          ① 子文件夹「全名;简称」→ 该文件夹下所有图都属于这个角色
          ② 根目录散图           → 沿用旧规则：文件名去掉 _编号 作为答案
        """
        folder = self._char_folder()
        exts = ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.PNG", "*.JPG", "*.JPEG")
        items = []
        alias_map = self._char_alias_map()          # {全名(归一化): [别名]}

        def norm(s):
            return re.sub(r"\s+", "", str(s)).lower()

        # ① 子文件夹
        if os.path.isdir(folder):
            for name in sorted(os.listdir(folder)):
                sub = os.path.join(folder, name)
                if not os.path.isdir(sub):
                    continue
                parts = re.split(r"[;；]", name, maxsplit=1)
                full = parts[0].strip()
                short = parts[1].strip() if len(parts) > 1 else full
                files = []
                for ext in exts:
                    files += glob.glob(os.path.join(sub, ext))
                files = sorted(set(files))      # Windows 下 glob 不区分大小写，*.png 与 *.PNG 会重复
                if full and files:
                    aliases = {norm(x) for x in (full, short) if x}
                    aliases.add(norm(full))
                    aliases |= set(alias_map.get(norm(full), []))   # 合并别名表
                    items.append({
                        "full": full,
                        "aliases": aliases,
                        "files": files,
                    })

        # ② 根目录散图（旧规则）
        loose = {}
        if os.path.isdir(folder):
            for ext in exts:
                for f in glob.glob(os.path.join(folder, ext)):
                    ans = self._char_answer_of(f)
                    if ans:
                        bucket = loose.setdefault(ans, [])
                        if f not in bucket:
                            bucket.append(f)
        for ans, files in loose.items():
            key = norm(ans)
            # 若已存在同名的子文件夹角色，就把图并进去
            merged = False
            for it in items:
                if key in it["aliases"]:
                    it["files"] += files
                    merged = True
                    break
            if not merged:
                aliases = {key} | set(alias_map.get(key, []))
                items.append({"full": ans, "aliases": aliases, "files": files})
        return items

    @staticmethod
    def _char_answer_of(path):
        """从文件名取答案：mnr.png / mnr_1.png / mnr-2.png → mnr"""
        stem = os.path.splitext(os.path.basename(path))[0]
        return re.sub(r"[_\-]\d+$", "", stem).strip()

    def _char_match(self, guess, aliases):
        """答案匹配：忽略大小写与空格；全名、简称都算对"""
        g = re.sub(r"\s+", "", guess or "").lower()
        if not g:
            return False
        if isinstance(aliases, str):
            aliases = {re.sub(r"\s+", "", aliases).lower()}
        return g in aliases

    @staticmethod
    def _crop_score(crop):
        """用非透明区域的灰度标准差衡量信息量，越大细节越多"""
        alpha = crop.split()[-1]
        mask = alpha.point(lambda v: 255 if v > 40 else 0)
        if mask.histogram()[255] < 64:
            return 0.0
        grey, ap = crop.convert("L"), mask
        vals = [p for p, a in zip(grey.getdata(), ap.getdata()) if a]
        if len(vals) < 64:
            return 0.0
        mean = sum(vals) / len(vals)
        return (sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5

    def _char_crop(self, path):
        """从图片里截取一块

        90%（可配置）在人体附近：用边缘密度+色彩方差找热度最高的区域再抖动；
        10% 全图纯随机，保留一定运气成分。
        """
        img = Image.open(path).convert("RGBA")
        bbox = img.getbbox() or (0, 0, img.width, img.height)
        bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if bw < 24 or bh < 24:
            return None
        side = min(getattr(self, "CHAR_GUESS_CROP", 200), bw, bh)
        if side < 60:
            return None

        ratio = float(getattr(self, "CHAR_GUESS_RANDOM_RATIO", 0.10))
        if random.random() < ratio:
            return self._char_crop_random(img, bbox, side)
        return self._char_crop_body(img, bbox, side) or self._char_crop_random(img, bbox, side)

    def _char_crop_random(self, img, bbox, side):
        """全图纯随机截取，返回信息量最大的一张（原逻辑）"""
        best, best_score = None, -1.0
        for _ in range(16):
            x = random.randint(bbox[0], max(bbox[0], bbox[2] - side))
            y = random.randint(bbox[1], max(bbox[1], bbox[3] - side))
            crop = img.crop((x, y, x + side, y + side))
            score = self._crop_score(crop)
            if score > best_score:
                best, best_score = crop, score
            if score >= 20:                 # 只排除纯色/空白的极端情况
                return crop
        return best

    def _char_crop_body(self, img, bbox, side):
        """在人体附近截取：热度图（边缘密度 + 色彩方差）定位后再随机抖动"""
        try:
            import numpy as np
        except Exception:
            return None

        g = 16                                          # 热度图格子边长
        w, h = max(2, img.width // g), max(2, img.height // g)
        try:
            small = img.convert("RGB").resize((w, h), Image.LANCZOS)
            arr = np.asarray(small, dtype=np.float32)
            gray = arr.mean(axis=2)
            gy, gx = np.gradient(gray)
            heat = np.hypot(gx, gy) + arr.std(axis=2) * 0.3
            pad = np.pad(heat, 1, mode="edge")
            sm = sum(pad[dy:dy + h, dx:dx + w] for dy in range(3) for dx in range(3)) / 9.0

            win = max(1, side // g)
            win = min(win, sm.shape[0], sm.shape[1])
            if win < 1 or sm.shape[0] < win or sm.shape[1] < win:
                return None
            sums = np.lib.stride_tricks.sliding_window_view(sm, (win, win)).mean(axis=(2, 3))
            by, bx = np.unravel_index(int(np.argmax(sums)), sums.shape)
        except Exception:
            return None

        cx, cy = int(bx) * g + side // 2, int(by) * g + side // 2
        jit = int(side * 0.45)                          # 抖动范围：±45% 边长
        left = max(bbox[0], min(cx - side // 2 + random.randint(-jit, jit), bbox[2] - side))
        top = max(bbox[1], min(cy - side // 2 + random.randint(-jit, jit), bbox[3] - side))
        return img.crop((left, top, left + side, top + side))

    def _render_guess_image(self, crop):
        """把截取的局部渲染成题图"""
        fonts = self._load_fonts()
        if fonts is None:
            raise RuntimeError("当前运行环境缺少 PIL._imagingft")
        f_title, f_sub, _f_num, f_small = fonts

        W, H = 500, 640
        img = Image.new("RGB", (W, H), "#2b1112")
        draw = ImageDraw.Draw(img)
        draw.text((W // 2, 46), getattr(self, "CHAR_GUESS_TITLE", "猜 猜 是 谁"),
                  font=f_title, fill="#f5d08a", anchor="mm")
        draw.text((W // 2, 88), "局部截图 · 猜猜这是哪位角色", font=f_small, fill="#a88c8c", anchor="mm")

        box, px, py = 380, (W - 380) // 2, 130
        piece = crop.resize((box, box), Image.LANCZOS)
        draw.rounded_rectangle([px - 8, py - 8, px + box + 8, py + box + 8], radius=16, fill="#1a1c23")
        img.paste(piece, (px, py), piece)          # 用图片自身 alpha 作蒙版，保留透明感
        draw.rounded_rectangle([px - 8, py - 8, px + box + 8, py + box + 8], radius=16,
                               outline="#4a2a2c", width=2)

        draw.text((W // 2, py + box + 46), "直接发送角色名作答", font=f_sub, fill="#a88c8c", anchor="mm")
        draw.text((W // 2, py + box + 78),
                  f"{self.CHAR_GUESS_TIMEOUT} 秒内有效 · 答对 +{self.CHAR_GUESS_REWARD} 积分",
                  font=f_small, fill="#665555", anchor="mm")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "temp_char_guess.png")
        img.save(path, "PNG")
        return path.replace("\\", "/")

    async def _send_local_image(self, group_id, path, max_side=1200, bg="#2b1112",
                                prefix=None, retries=2, timeout=8, want_quality=92, want_id=False):
        """把本地图片发到群里：过大先等比缩小，透明背景合成到底色上。

        - max_side=1200：刮刮乐 100P 高 1020，缩到 720 会二次放大导致糊
        - JPEG quality 92：兼顾清晰度与体积（100P 约 157KB / base64 209KB）
        - 发送带超时，超时或异常自动重试 2 次
        - prefix 传入消息段列表时，会和图片合并成同一条消息（避免刷屏）
        """
        img = Image.open(path).convert("RGBA")
        if max(img.size) > max_side:
            r = max_side / max(img.size)
            img = img.resize((max(1, int(img.width * r)), max(1, int(img.height * r))), Image.LANCZOS)
        if bg:
            canvas = Image.new("RGB", img.size, bg)
            canvas.paste(img, (0, 0), img)
            img = canvas
        buf = BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=want_quality)   # 已合成不透明底，用 JPEG 体积小很多
        b64 = base64.b64encode(buf.getvalue()).decode()
        payload = list(prefix) if prefix else []
        payload.append({"type": "image", "data": {"file": f"base64://{b64}"}})

        last_err = None
        for attempt in range(retries + 1):
            try:
                resp = await asyncio.wait_for(
                    self.bot.api.send_group_msg(group_id, payload), timeout=timeout)
                # ⚠️ core.api 会吞掉异常并返回空，必须靠返回值判断是否真的发出去了
                if isinstance(resp, dict) and resp.get("message_id") is not None:
                    if attempt:
                        logger.info(f"[发图] 第 {attempt + 1} 次尝试成功")
                    return resp if want_id else None
                last_err = f"返回空响应 {resp!r}"
                logger.warning(f"[发图] 未拿到 message_id（{attempt + 1}/{retries + 1}）: {resp!r}")
            except asyncio.TimeoutError:
                # 超时可能只是回执慢、图其实已送达，重试会重复发图 → 直接放弃
                logger.warning(f"[发图] 超时 {timeout}s 放弃（{len(b64)//1024}KB），不再重试")
                raise RuntimeError(f"发送超时 {timeout}s")
            except Exception as e:
                last_err = f"{type(e).__name__}: {e}"
                logger.warning(f"[发图] 失败（{attempt + 1}/{retries + 1}）: {last_err}")
            if attempt < retries:
                await asyncio.sleep(1.2)
        raise RuntimeError(f"发图失败（重试 {retries} 次）：{last_err}")

    # ---------- 出题 ----------
    @on_message(message_type="group", keywords=["pjsk猜卡面"])
    async def char_guess_start(self, event: MessageEvent):
        if (event.raw_message or "").strip() != "pjsk猜卡面":
            return
        group_id = str(event.group_id)
        now = time.time()

        if group_id in self._char_quiz:
            await self._reply(event.group_id, " 本群还有一题没答完，先猜猜现在这张吧～", at=event.user_id)
            return
        cd_until = self._char_cd.get(group_id, 0)
        if now < cd_until:
            wait = int(cd_until - now) + 1
            await self._reply(event.group_id, f" 刚出过题啦，{wait} 秒后再来吧～", at=event.user_id)
            return

        folder = self._char_folder()
        bank = self._char_bank()
        if not bank:
            await self._reply(event.group_id, f" 题库还是空的，把图片放进：{folder}", at=event.user_id)
            return

        picked = crop = chosen = None
        for _ in range(6):
            item = random.choice(bank)
            if item["full"] == self._char_last.get(group_id) and len(bank) > 1:
                continue                      # 别连着出同一个角色
            path = random.choice(item["files"])
            c = self._char_crop(path)
            if c is not None:
                picked, crop, chosen = item, c, path
                break
        if crop is None:
            await self._reply(event.group_id, " 图片读取失败，检查一下题库文件吧～", at=event.user_id)
            return

        try:
            img_path = self._render_guess_image(crop)
        except Exception as e:
            logger.warning(f"[猜角色] 题图生成失败: {type(e).__name__}: {e}")
            await self._reply(event.group_id, " 题图生成失败，请检查运行环境～", at=event.user_id)
            return

        token = f"{now:.3f}"
        self._char_quiz[group_id] = {
            "answer": picked["full"],          # 公布时用全名
            "aliases": picked["aliases"],      # 作答时全名/简称都算对
            "token": token, "time": now, "path": chosen,
        }
        self._char_last[group_id] = picked["full"]
        self._char_cd[group_id] = now + self.CHAR_GUESS_CD

        try:
            await self._send_local_image(event.group_id, img_path)
        except Exception as e:
            # 图发不出去必须撤题，否则本群会卡在「还有一题没答完」
            logger.warning(f"[猜角色] 题图发送失败，已撤回本题: {type(e).__name__}: {e}")
            self._char_quiz.pop(group_id, None)
            self._char_cd.pop(group_id, None)
            try:
                await self._reply(event.group_id, " 题图没能发出来，稍后再试一次吧～", at=event.user_id)
            except Exception as e2:
                logger.warning(f"[猜角色] 提示也发不出去（协议端可能已断）: {type(e2).__name__}")
            return
        self._track_task(self._char_timeout_task(group_id, token))

    # ---------- 抢答 ----------
    @on_message(message_type="group")
    async def char_guess_answer(self, event: MessageEvent):
        group_id = str(event.group_id)
        quiz = self._char_quiz.get(group_id)
        if not quiz:
            return
        msg = self._plain_text(event)
        if not msg or len(msg) > 24:
            return
        if not self._char_match(msg, quiz.get("aliases") or quiz["answer"]):
            return

        quiz = self._char_quiz.pop(group_id, None) or {}
        user_id = str(event.user_id)
        user_data = self.get_user_data(user_id)
        today = datetime.now().date().isoformat()
        if user_data.get("char_date") != today:
            user_data["char_date"] = today
            user_data["char_count"] = 0
        used = user_data.get("char_count", 0)

        # 累计答对次数（排行用，永不清零；每日上限只影响积分，不影响统计）
        user_data["char_total"] = user_data.get("char_total", 0) + 1

        got_points = used < self.CHAR_GUESS_DAILY_LIMIT
        if got_points:
            user_data["char_count"] = used + 1
            user_data["total_points"] = user_data.get("total_points", 0) + self.CHAR_GUESS_REWARD
        char_dev = self.add_ep(user_data, self.CHAR_GUESS_REWARD, "char")   # 无视每日上限，×2.0
        self.save_data()

        # 组装回复：答对 → 积分（达上限则不显示）→ 猜对次数 → 群排名
        lines = [f" 猜对啦！就是「{quiz['answer']}」"]
        if got_points:
            lines.append(f"🎁 获得 {self.CHAR_GUESS_REWARD}P / {char_dev:,}Dev")
        else:
            lines.append(f"🎁 获得 {char_dev:,}Dev")
        lines.append(f" 猜对次数：{user_data.get('char_total', 0)}")
        rank = await self._char_group_rank(group_id, user_id)
        if rank and rank <= int(getattr(self, "CHAR_RANK_SHOW_TOP", 5)):
            lines.append(f" 群排名：第 {rank} 名")
        head = "\n".join(lines)

        # 结果与原图合成一条消息
        prefix = [
            {"type": "at", "data": {"qq": str(user_id)}},
            {"type": "text", "data": {"text": head + "\n"}},
        ]
        src = quiz.get("path")
        if src:
            try:
                await self._send_local_image(group_id, src, max_side=900, prefix=prefix)
                return
            except Exception as e:
                logger.warning(f"[猜角色] 原图发送失败，降级为纯文本: {type(e).__name__}: {e}")
        await self._reply(event.group_id, head, at=user_id)

    async def _group_rank(self, group_id, user_id, field):
        """某人在本群某个累计指标的排名（1 起），失败或不入榜返回 None"""
        try:
            members = await self.bot.api.get_group_member_list(group_id)
            ids = {str(m.get("user_id")) for m in members if m.get("user_id")}
        except Exception as e:
            logger.debug(f"[排行] 取群成员失败: {type(e).__name__}")
            return None
        vals = []
        for uid, info in self.signin_data.items():
            if not uid.isdigit() or not isinstance(info, dict):
                continue
            if uid not in ids:
                continue
            t = info.get(field, 0)
            if t > 0:
                vals.append((uid, t))
        if not vals:
            return None
        vals.sort(key=lambda x: (-x[1], x[0]))
        for i, (uid, _) in enumerate(vals, 1):
            if uid == str(user_id):
                return i
        return None

    async def _char_group_rank(self, group_id, user_id):
        """兼容包装：猜卡面群排名"""
        return await self._group_rank(group_id, user_id, "char_total")

    # ---------- 排行 ----------
    RANK_FONT_BOLD = "Dengb.ttf"        # 标题 / 名次 / 数字
    RANK_FONT_TEXT = "Deng.ttf"         # 昵称
    RANK_FONT_AUX = "msyh.ttc"          # 副标题 / QQ / 尾注

    def _nick_map_from_members(self, members):
        """群成员列表 → {uid: 显示名}，群名片优先，其次 QQ 昵称"""
        out = {}
        for m in members or []:
            uid = str(m.get("user_id") or "")
            if not uid:
                continue
            out[uid] = (m.get("card") or m.get("nickname") or uid).strip() or uid
        return out

    async def _qq_nickname(self, user_id):
        """查 QQ 昵称（带 7 天缓存），失败回落 QQ 号"""
        cache = self.signin_data.setdefault("__nick_cache__", {})
        ent = cache.get(str(user_id))
        if isinstance(ent, dict) and time.time() - ent.get("t", 0) < self.CHAR_RANK_NICK_TTL:
            return ent.get("n") or str(user_id)
        nick = None
        try:
            info = await self.bot.api.get_stranger_info(user_id)
            if isinstance(info, dict):
                nick = info.get("nickname")
        except Exception as e:
            logger.debug(f"[排行] 查昵称失败 {user_id}: {type(e).__name__}")
        nick = (nick or "").strip() or str(user_id)
        cache[str(user_id)] = {"n": nick, "t": int(time.time())}
        return nick

    def _render_rank(self, rows, title, subtitle, tip_main, tip_aux, fmt=None):
        """rows: [(名次, 昵称, QQ, 数值)] 或 [(名次, 昵称, QQ, 数值, 标签, 进度0~1)]

        元素带第 5、6 项时，右侧渲染「标签 + 数值」并在下方画进度条。
        fmt: 数值格式化函数，如 lambda v: f"{v:.2f}"
        """
        fonts = self._load_fonts()
        if fonts is None:
            return None
        font_path = self.SCRATCH_FONT_PATH
        fd = os.path.dirname(font_path)

        def F(name, size):
            p = os.path.join(fd, name)
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                return ImageFont.truetype(font_path, size)

        W, ROW_H, HEAD_H = 720, 52, 116
        FOOT_H = 74
        H = HEAD_H + ROW_H * max(1, len(rows)) + FOOT_H
        img = Image.new("RGB", (W, H), "#18121c")
        d = ImageDraw.Draw(img)

        f_title = F(self.RANK_FONT_BOLD, 34)
        f_sub = F(self.RANK_FONT_AUX, 16)
        f_rank = F(self.RANK_FONT_BOLD, 21)
        f_nick = F(self.RANK_FONT_TEXT, 21)
        f_qq = F(self.RANK_FONT_AUX, 14)
        f_val = F(self.RANK_FONT_BOLD, 23)
        f_unit = F(self.RANK_FONT_AUX, 14)
        f_foot = F(self.RANK_FONT_AUX, 16)

        for y in range(HEAD_H):
            t = y / HEAD_H
            d.line([(0, y), (W, y)],
                   fill=(int(0x2b + 18 * t), int(0x1a + 10 * t), int(0x30 + 16 * t)))

        d.text(((W - d.textlength(title, font=f_title)) / 2, 22), title, font=f_title, fill="#f5d08a")
        d.text(((W - d.textlength(subtitle, font=f_sub)) / 2, 74),
               subtitle, font=f_sub, fill="#a88c8c")

        MEDAL = {1: ("#ffd700", "#3a2a08"), 2: ("#d9d9d9", "#2a2a2a"), 3: ("#cd7f32", "#2e1c08")}
        RIGHT = W - 26
        PCT_W = 42
        BAR_W, BAR_H = 150, 8
        f_lv = F(self.RANK_FONT_TEXT, 14)
        f_pct = F(self.RANK_FONT_BOLD, 13)
        y = HEAD_H
        for row in rows:
            rank, nick, qq, val = row[0], row[1], row[2], row[3]
            label = row[4] if len(row) > 4 else ""
            pct = row[5] if len(row) > 5 else None
            vs = fmt(val) if fmt else str(val)
            has_bar = pct is not None

            if rank in MEDAL:
                bar, bg = MEDAL[rank]
                d.rectangle([0, y, W, y + ROW_H - 4], fill=bg)
                d.rectangle([0, y, 6, y + ROW_H - 4], fill=bar)
                c_rank = c_nick = c_val = c_lv = bar
                c_qq, c_bar, c_pct = "#8a7a70", "#f5d08a", bar
            else:
                d.rectangle([0, y, W, y + ROW_H - 4], fill="#211a26" if rank % 2 else "#1c1621")
                c_rank, c_nick, c_qq = "#7a6a80", "#e8e0ec", "#6a5a70"
                c_val, c_lv = "#c8a8d8", "#a898b0"
                c_bar, c_pct = "#b48ce0", "#e0c8f0"

            d.text((22, y + 16), str(rank), font=f_rank, fill=c_rank)
            d.text((58, y + 8), nick, font=f_nick, fill=c_nick)
            d.text((58, y + 31), qq, font=f_qq, fill=c_qq)

            if has_bar:
                # 第一行：标签 + 数值右对齐；第二行：进度条 + 百分比
                lv_w = d.textlength(label, font=f_lv)
                val_w = d.textlength(vs, font=f_val)
                sx = RIGHT - lv_w - 10 - val_w
                d.text((sx, y + 11), label, font=f_lv, fill=c_lv)
                d.text((sx + lv_w + 10, y + 8), vs, font=f_val, fill=c_val)

                p = max(0.0, min(1.0, float(pct)))
                bx2 = RIGHT - PCT_W - 8
                bx1 = bx2 - BAR_W
                by = y + 36
                d.rounded_rectangle([bx1, by, bx2, by + BAR_H], radius=4,
                                    fill="#0d0a10", outline="#5a4a6a", width=1)
                if p > 0:
                    fw = max(4, int((BAR_W - 2) * p))
                    d.rounded_rectangle([bx1 + 1, by + 1, bx1 + fw, by + BAR_H - 1],
                                        radius=3, fill=c_bar)
                ptxt = f"{p * 100:.1f}%"
                d.text((RIGHT - d.textlength(ptxt, font=f_pct), y + 32),
                       ptxt, font=f_pct, fill=c_pct)
            else:
                vw = d.textlength(vs, font=f_val)
                d.text((RIGHT - vw, y + 9), vs, font=f_val, fill=c_val)
                if label:
                    lw2 = d.textlength(label, font=f_unit)
                    d.text((RIGHT - vw - 6 - lw2, y + 18), label, font=f_unit, fill=c_qq)
            y += ROW_H

        if not rows:
            d.rectangle([0, HEAD_H, W, HEAD_H + ROW_H], fill="#1c1621")
            empty = "暂无记录"
            d.text(((W - d.textlength(empty, font=f_nick)) / 2, HEAD_H + 15),
                   empty, font=f_nick, fill="#6a5a70")
            y = HEAD_H + ROW_H

        d.rectangle([0, y, W, H], fill="#140f18")
        d.line([(24, y + 1), (W - 24, y + 1)], fill="#3a2a45")
        d.text(((W - d.textlength(tip_main, font=f_foot)) / 2, y + 20),
               tip_main, font=f_foot, fill="#c8a8d8")
        if tip_aux:
            d.text(((W - d.textlength(tip_aux, font=f_foot)) / 2, y + 44),
                   tip_aux, font=f_foot, fill="#6a5a70")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "temp_rank_" + str(abs(hash(title)) % 99999) + ".png")
        img.save(path, "PNG")
        return path.replace("\\", "/")

    def _render_char_rank(self, rows, subtitle, tip_main, tip_aux):
        """兼容包装：猜卡面排行榜"""
        return self._render_rank(rows, "猜卡面排行榜", subtitle, tip_main, tip_aux)

    async def _show_rank(self, event, field, title, cmd, fmt=None, unit="", with_bar=False,
                         empty_hint=None):
        """通用排行榜：cmd 为「猜卡面排行」这类基础指令，自动支持 当前/全局 + 页码"""
        msg = (event.raw_message or "").strip()
        pat = re.escape(cmd) + r"[\s\d]*" + r"(?:当前|全局)" + r"[\s\d]*"
        if not re.fullmatch(pat, msg, re.IGNORECASE):
            return                                    # 裸指令不响应
        is_global = "全局" in msg
        # 页码只从「指令名之后」的部分提取，避免「24点排行」里的 24 被当成页码
        rest = re.sub(re.escape(cmd), "", msg, count=1, flags=re.IGNORECASE)
        nums = re.findall(r"\d+", rest)
        page = max(1, int(nums[0]) if nums else 1)
        size = max(1, int(getattr(self, "CHAR_RANK_PAGE_SIZE", 10)))
        scope = "全局" if is_global else "本群"

        # 0) 日速榜：先把跨天的当日增速清零，保证只统计今天
        if field == "dev_today":
            _today = datetime.now().date().isoformat()
            for _uid, _info in self.signin_data.items():
                if _uid.isdigit() and isinstance(_info, dict) and _info.get("dev_date") != _today:
                    _info["dev_today"] = 0

        # 0) 结算前先把遗漏日扣掉，保证排行榜是衰减后的真实值
        if field == "bond":
            try:
                changed = 0
                for uid, info in self.signin_data.items():
                    if not uid.isdigit() or not isinstance(info, dict):
                        continue
                    if "bond" not in info:
                        continue
                    if self.settle_bond(info) > 0:
                        changed += 1
                if changed:
                    logger.info(f"[排行] 结算应援衰减 {changed} 人")
            except Exception as e:
                logger.warning(f"[排行] 结算失败，用现值: {type(e).__name__}: {e}")

        # 1) 收集数据
        name_map = {}
        if is_global:
            pool = [(uid, info.get(field, 0)) for uid, info in self.signin_data.items()
                    if not uid.startswith("__") and uid != "lottery"
                    and isinstance(info, dict) and info.get(field, 0) > 0]
        else:
            ids = None
            try:
                members = await self.bot.api.get_group_member_list(event.group_id)
                name_map = self._nick_map_from_members(members)
                ids = set(name_map)
                if not ids:
                    # 协议端偶发返回空列表/无效数据，此时不能当作「群里没人」→ 降级为全量统计
                    logger.warning(f"[排行] 群成员列表为空或无效（group={event.group_id}，"
                                   f"返回 {type(members).__name__}/{len(members) if isinstance(members, (list, tuple)) else '?'} 项），降级为全量")
                    ids = None
            except Exception as e:
                logger.warning(f"[排行] 取群成员失败: {type(e).__name__}: {e}")
                ids = None
            pool = [(uid, info.get(field, 0)) for uid, info in self.signin_data.items()
                    if not uid.startswith("__") and uid != "lottery"
                    and isinstance(info, dict) and info.get(field, 0) > 0
                    and (ids is None or uid in ids)]

        pool.sort(key=lambda x: (-x[1], x[0]))
        total = len(pool)
        pages = max(1, (total + size - 1) // size)
        if page > pages:
            page = pages
        chunk = pool[(page - 1) * size: page * size]

        # 2) 组行
        rows = []
        for i, (uid, val) in enumerate(chunk):
            rank = (page - 1) * size + i + 1
            nick = (await self._qq_nickname(uid)) if is_global else (name_map.get(uid) or uid)
            if with_bar:
                label, pct = self.bond_progress(val)
                rows.append((rank, nick, uid, val, label, pct))
            else:
                rows.append((rank, nick, uid, val, unit, None))
        if is_global and rows:
            self.save_data()

        # 3) 提示语
        if not total:
            if is_global:
                tip_main = "全服还没有人上榜呢"
            else:
                tip_main = empty_hint or f"发送「{cmd.replace('排行', '')}」开始吧～"
            tip_aux = ""
        elif page < pages:
            tip_main = f"发送「{cmd} 全局 {page + 1}」查看第 {page + 1} 页" if is_global \
                else f"发送「{cmd} 当前 {page + 1}」查看第 {page + 1} 页"
            tip_aux = "全局排行发送「" + cmd + " 全局」"
        else:
            tip_main = "已是最后一页"
            tip_aux = f"共 {total} 人上榜 · 全局排行发送「{cmd} 全局」"

        subtitle = f"{scope}排行 · 第 {page} / {pages} 页"

        path = self._render_rank(rows, title, subtitle, tip_main, tip_aux, fmt=fmt)
        if path:
            try:
                await self._send_local_image(event.group_id, path, max_side=900)
                return
            except Exception as e:
                logger.warning(f"[排行] 图片发送失败，降级文本: {type(e).__name__}: {e}")

        # 降级：纯文本
        if not rows:
            await self._reply(event.group_id, f" {tip_main}", at=event.user_id)
            return
        lines = [f"🎴 {scope}{title}（第 {page}/{pages} 页）"]
        for row in rows:
            rank, nick, uid, val = row[0], row[1], row[2], row[3]
            shown = fmt(val) if fmt else str(val)
            extra = f"（{row[4]}）" if len(row) > 4 and row[4] and row[4] != unit else ""
            lines.append(f"{rank}. {nick}（{uid}）：{shown}{extra}{unit}")
        lines.append(tip_main)
        await self._reply(event.group_id, "\n".join(lines), at=event.user_id)

    @on_message(message_type="group", keywords=["猜卡面排行"])
    async def char_guess_rank(self, event: MessageEvent):
        await self._show_rank(event, "char_total", "猜卡面排行榜", "猜卡面排行",
                              empty_hint="本群还没有人猜中过卡面，发送「pjsk猜卡面」开一局吧～")

    @on_message(message_type="group", keywords=["24点排行"])
    async def game24_rank(self, event: MessageEvent):
        await self._show_rank(event, "game24_total", "24点排行榜", "24点排行",
                              empty_hint="本群还没有人解出 24 点，发送「24点」开一局吧～")

    @on_message(message_type="group", keywords=["应援排行", "好感排行"])
    async def bond_rank_image(self, event: MessageEvent):
        cmd = "好感排行" if (event.raw_message or "").strip().startswith("好感排行") else "应援排行"
        await self._show_rank(event, "bond", "应援排行榜", cmd,
                              fmt=lambda v: f"{v:.2f}", with_bar=True,
                              empty_hint="本群还没有应援记录，发送「签到」开始积累应援值吧～")

    @on_message(message_type="group", keywords=["dev日速", "成长日速"])
    async def dev_daily_rank(self, event: MessageEvent):
        """dev日速 当前/全局 或 成长日速 当前/全局 [页码]，统计当日 0 点起的成长值增量"""
        msg = (event.raw_message or "").strip()
        low = msg.lower()
        if low.startswith("成长日速"):
            cmd = "成长日速"
        elif low.startswith("dev日速"):
            cmd = msg.split()[0]        # 保留用户输入的大小写
        else:
            return
        await self._show_rank(event, "dev_today", "成长日速榜", cmd,
                              fmt=lambda v: f"+{v:,}Dev",
                              empty_hint="今天还没有人积累成长值，发送「签到」开个头吧～")

    @on_message(message_type="group", keywords=["wordle排行"])
    async def wordle_rank(self, event: MessageEvent):
        """wordle排行 [当前|全局] [页码]"""
        msg = (event.raw_message or "").strip()
        parts = msg.split()
        cmd = parts[0] if parts else "wordle排行"
        await self._show_rank(event, "wordle_total", "wordle排行榜", cmd,
                              fmt=lambda v: f"{v:,}胜",
                              empty_hint="本群还没有人猜中过 wordle，发送「wordle」开一局吧～")

    @on_message(message_type="group", keywords=["成长排行", "Dev排行", "dev排行", "积分排行", "ptsrk"])
    async def dev_rank(self, event: MessageEvent):
        """成长排行 [当前|全局] [页码]

        同义指令：Dev排行 / dev排行 / 积分排行 / ptsrk（后者为历史兼容）
        """
        msg = (event.raw_message or "").strip()
        low = msg.lower()
        if low.startswith("ptsrk"):
            cmd = "ptsrk"
        elif msg.startswith("积分排行"):
            cmd = "积分排行"
        elif low.startswith("dev排行"):
            cmd = msg.split()[0]       # 保留用户输入的大小写
        else:
            cmd = "成长排行"
        await self._show_rank(event, "ep", "成长排行榜", cmd,
                              fmt=lambda v: f"{v:,}Dev",
                              empty_hint="本群还没有成长记录，发送「签到」开始积累吧～")

    # ---------- 超时 ----------
    async def _char_timeout_task(self, group_id, token):
        await asyncio.sleep(self.CHAR_GUESS_TIMEOUT)
        quiz = self._char_quiz.get(group_id)
        if not quiz or quiz.get("token") != token:
            return
        self._char_quiz.pop(group_id, None)
        head = f"⏰ 时间到！答案是「{quiz['answer']}」哦～（发送「pjsk猜卡面」再来一题）"
        # 揭晓文案与原图合成一条消息，避免刷屏
        src = quiz.get("path")
        if src:
            try:
                await self._send_local_image(
                    group_id, src, max_side=900,
                    prefix=[{"type": "text", "data": {"text": head + "\n"}}],
                )
                return
            except Exception as e:
                logger.warning(f"[猜角色] 原图发送失败，降级为纯文本: {type(e).__name__}: {e}")
        await self.bot.api.send_group_msg(group_id, head)
    # ====================================================

    # ==================== 消息解析工具 ====================
    @staticmethod
    def _plain_text(event) -> str:
        """取消息里的纯文本：引用消息时 raw_message 会带 [CQ:reply,id=...]，
        直接比较会失败，这里统一剥离非文本段只留文字。"""
        msg = getattr(event, "message", None)
        if isinstance(msg, list):
            out = []
            for seg in msg:
                if isinstance(seg, dict) and seg.get("type") == "text":
                    out.append((seg.get("data") or {}).get("text", ""))
            return "".join(out).strip()
        raw = getattr(event, "raw_message", None) or (msg if isinstance(msg, str) else "")
        return re.sub(r"\[CQ:[^\]]*\]", "", str(raw)).strip()

    @staticmethod
    def _reply_target(event):
        """取出被引用消息的 id；兼容消息段与 CQ 码两种形式"""
        msg = getattr(event, "message", None)
        if isinstance(msg, list):
            for seg in msg:
                if isinstance(seg, dict) and seg.get("type") == "reply":
                    rid = (seg.get("data") or {}).get("id")
                    if rid is not None:
                        return rid
        raw = str(getattr(event, "raw_message", "") or "")
        m = re.search(r"\[CQ:reply,id=(-?\d+)\]", raw)
        return m.group(1) if m else None
    # ====================================================

    # ==================== 🧧 红包（拼手气） ====================
    RED_PACKET_KEY = "__red_packet__"
    RED_PACKET_MAX = 10000        # 单次红包总积分上限，防手滑（红包积分凭空产生，不扣发起人）
    RED_PACKET_TTL = 600          # 红包有效期（秒）；超时未领完则回收剩余积分

    def _red_packets(self):
        m = self.signin_data.get(self.RED_PACKET_KEY)
        if not isinstance(m, dict):
            m = {}
            self.signin_data[self.RED_PACKET_KEY] = m
        return m

    @on_message(message_type="group", keywords=["发红包"])
    async def red_packet_send(self, event: MessageEvent):
        """发红包 <总积分> <份数> —— 仅超管"""
        # 严格整句匹配，"发红包啦 / 我要发红包" 之类一律不理
        m = re.fullmatch(r"发红包\s+(\d+)\s+(\d+)", self._plain_text(event) or "")
        if not m:
            return
        user_id = str(event.user_id)
        if user_id != str(self.ADMIN_QQ):
            return                                  # 非超管完全静默

        total, count = int(m.group(1)), int(m.group(2))
        if count <= 0 or total <= 0 or total < count:
            await self._reply(event.group_id, " 金额和份数不合法：每份至少 1 积分～", at=user_id)
            return
        if total > self.RED_PACKET_MAX:
            await self._reply(event.group_id, f" 单次最多 {self.RED_PACKET_MAX:,} 积分～", at=user_id)
            return

        gid = str(event.group_id)
        packets = self._red_packets()
        if gid in packets:
            old = packets[gid]
            if time.time() - old.get("ts", 0) > self.RED_PACKET_TTL:
                packets.pop(gid, None)          # 过期红包静默回收
                logger.info(f"[红包] 过期回收 group={gid} 剩余{old.get('remain', 0)}分")
            else:
                left = int(self.RED_PACKET_TTL - (time.time() - old.get("ts", 0)))
                await self._reply(
                    event.group_id,
                    f" 本群还有没抢完的红包（还剩 {left // 60} 分 {left % 60} 秒），先抢完再发～",
                    at=user_id,
                )
                return

        # 红包积分凭空产生，不扣发起人（超管发放福利）
        packets[gid] = {
            "total": total,
            "count": count,
            "remain": total,
            "remain_count": count,
            "grabbed": {},
            "creator": user_id,
            "ts": int(time.time()),
        }
        self.save_data()
        logger.info(f"[红包] 发出 group={gid} {total}分/{count}份 by={user_id}")
        await self._reply(
            event.group_id,
            f"🧧 红包已发出！\n共 {total:,} 积分 · {count} 份\n发送「抢红包」拼手气～",
            at=user_id,
        )

    @on_message(message_type="group", keywords=["抢红包"])
    async def red_packet_grab(self, event: MessageEvent):
        """抢红包 —— 拼手气（二倍均值法）"""
        if (self._plain_text(event) or "").strip() != "抢红包":
            return                                  # 只认整句「抢红包」

        gid = str(event.group_id)
        packets = self._red_packets()
        p = packets.get(gid)
        if not p:
            return                                  # 本群没红包：完全静默

        user_id = str(event.user_id)

        if time.time() - p.get("ts", 0) > self.RED_PACKET_TTL:
            packets.pop(gid, None)
            self.save_data()
            logger.info(f"[红包] 过期回收 group={gid} 剩余{p.get('remain', 0)}分")
            await self._reply(event.group_id,
                              f" 红包已超过 {self.RED_PACKET_TTL // 60} 分钟有效期，剩余积分已回收～",
                              at=user_id)
            return
        if user_id in p["grabbed"]:
            await self._reply(event.group_id,
                              f" 你已经抢过啦，抢到 {p['grabbed'][user_id]:,} 积分～", at=user_id)
            return
        if p["remain_count"] <= 0:
            packets.pop(gid, None)
            self.save_data()
            await self._reply(event.group_id, " 手慢了，红包已经被抢光啦～", at=user_id)
            return

        # 二倍均值法：每份不超过「剩余均值 × 2」，保证不会一人独吞
        if p["remain_count"] == 1:
            amount = p["remain"]
        else:
            hi = max(1, (p["remain"] // p["remain_count"]) * 2)
            hi = min(hi, p["remain"] - (p["remain_count"] - 1))   # 给后面的人至少留 1 分
            amount = random.randint(1, max(1, hi))
        amount = max(1, min(amount, p["remain"]))

        p["remain"] -= amount
        p["remain_count"] -= 1
        p["grabbed"][user_id] = amount

        ud = self.get_user_data(user_id)
        ud["total_points"] = ud.get("total_points", 0) + amount

        finished = p["remain_count"] <= 0
        if finished:
            best_id, best_amt = max(p["grabbed"].items(), key=lambda x: x[1])
            packets.pop(gid, None)
        self.save_data()

        logger.info(f"[红包] 领取 group={gid} user={user_id} +{amount} 剩余{p['remain_count']}份")
        if finished:
            tail = f"\n 手气最佳：[CQ:at,qq={best_id}]（{best_amt:,} 积分）"
        else:
            tail = f"\n还剩 {p['remain_count']} 份 · {p['remain']:,} 积分"
        await self._reply(event.group_id, f"🧧 抢到 {amount:,} 积分！{tail}", at=user_id)
    # ====================================================

    async def _red_packet_janitor(self):
        """每 60 秒扫描一次全局红包，过期即回收（不依赖有人来抢）"""
        while True:
            try:
                await asyncio.sleep(60)
                packets = self.signin_data.get(self.RED_PACKET_KEY)
                if not isinstance(packets, dict) or not packets:
                    continue
                now = time.time()
                ttl = getattr(self, "RED_PACKET_TTL", 600)
                expired = [gid for gid, p in packets.items()
                           if isinstance(p, dict) and now - p.get("ts", 0) > ttl]
                if expired:
                    for gid in expired:
                        old = packets.pop(gid, None)
                        if not isinstance(old, dict):
                            old = {}
                        logger.info(f"[红包] 到期自动回收 group={gid} "
                                    f"剩余{old.get('remain', 0)}分/{old.get('remain_count', 0)}份")
                    self.save_data()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("[红包] 清理任务异常")

    # ==================== 🔤 wordle ====================
    def _wordle_dict(self):
        """读取 data_dir/wordle_words.txt → {word: 释义}，首次调用后缓存"""
        cache = getattr(self, "_wordle_cache", None)
        if cache is not None:
            return cache

        path = os.path.join(str(self.data_dir), getattr(self, "WORDLE_WORD_FILE", "wordle_words.txt"))
        out = {}
        try:
            with open(path, encoding="utf-8-sig") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "|" not in line:
                        continue
                    w, _, mean = line.partition("|")
                    w = w.strip().lower()
                    if len(w) == 5 and w.isalpha():
                        out[w] = mean.strip()
        except FileNotFoundError:
            logger.warning(f"[wordle] 词库文件不存在：{path}")
        except Exception as e:
            logger.warning(f"[wordle] 词库读取失败：{type(e).__name__}: {e}")

        if out:
            logger.info(f"[wordle] 已加载词库 {len(out)} 词")
        self._wordle_cache = out
        return out

    def _wordle_key(self, group_id, user_id):
        return f"{group_id}:{user_id}"

    @staticmethod
    def _wordle_judge(answer: str, guess: str):
        """Wordle 判定：g=绿(位置对) y=黄(字对位错) -=灰(无此字母)

        处理重复字母：先标绿，再按剩余字母数量标黄。
        """
        answer, guess = answer.lower(), guess.lower()
        res = ["-"] * 5
        remain = {}
        for i, (a, g) in enumerate(zip(answer, guess)):
            if a == g:
                res[i] = "g"
            else:
                remain[a] = remain.get(a, 0) + 1
        for i, g in enumerate(guess):
            if res[i] == "g":
                continue
            if remain.get(g, 0) > 0:
                res[i] = "y"
                remain[g] -= 1
        return res

    def _wordle_render(self, rows, remain, status="", right_side=""):
        """rows: [(guess, [状态])]，渲染 wordle 棋盘图"""
        fonts = self._load_fonts()
        if fonts is None:
            return None
        fd = os.path.dirname(self.SCRATCH_FONT_PATH)

        def F(name, size):
            p = os.path.join(fd, name)
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                return ImageFont.truetype(self.SCRATCH_FONT_PATH, size)

        COLS, MAXR = 5, int(getattr(self, "WORDLE_MAX_GUESS", 6))
        CELL, GAP, PAD = 92, 10, 40
        W = PAD * 2 + COLS * CELL + (COLS - 1) * GAP
        H = PAD * 2 + MAXR * CELL + (MAXR - 1) * GAP + 112

        img = Image.new("RGB", (W, H), "#18121c")
        d = ImageDraw.Draw(img)
        f_title = F(self.RANK_FONT_BOLD, 36)
        f_cell = F(self.RANK_FONT_BOLD, 50)
        f_hint = F(self.RANK_FONT_AUX, 16)
        f_foot = F(self.RANK_FONT_AUX, 15)

        title = "wordle"
        d.text(((W - d.textlength(title, font=f_title)) / 2, 14), title, font=f_title, fill="#f5d08a")

        COLOR = {"g": ("#6aaa64", "#ffffff"), "y": ("#c9b458", "#ffffff"),
                 "-": ("#4a4450", "#cfc8d6"), "": (None, "#cfc8d6")}
        y0 = 68
        for r in range(MAXR):
            y = y0 + r * (CELL + GAP)
            for c in range(COLS):
                x = PAD + c * (CELL + GAP)
                if r < len(rows):
                    ch, st = rows[r][0][c].upper(), rows[r][1][c]
                else:
                    ch, st = "", ""
                fill, fg = COLOR.get(st, (None, "#cfc8d6"))
                if fill:
                    d.rounded_rectangle([x, y, x + CELL, y + CELL], radius=8, fill=fill)
                else:
                    d.rounded_rectangle([x, y, x + CELL, y + CELL], radius=8,
                                        outline="#4a4450" if r < len(rows) else "#332b3a", width=2)
                if ch:
                    d.text((x + CELL / 2, y + CELL / 2 - 2), ch, font=f_cell, fill=fg, anchor="mm")

        yb = H - 92
        d.line([(PAD, yb), (W - PAD, yb)], fill="#3a2a45")
        msg = status or f"剩余 {remain} 次机会"
        if right_side:
            msg = f"{msg} · {right_side}"
        d.text(((W - d.textlength(msg, font=f_hint)) / 2, yb + 14), msg, font=f_hint, fill="#c8a8d8")
        tip = "发送「猜 CRANE」提交五个字母" if remain > 0 else ""
        if tip:
            d.text(((W - d.textlength(tip, font=f_foot)) / 2, yb + 42), tip, font=f_foot, fill="#6a5a70")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "temp_wordle.png")
        img.save(path, "PNG")
        return path.replace("\\", "/")

    # ---------- 开局 ----------
    @on_message(message_type="group", keywords=["wordle"])
    async def wordle_start(self, event: MessageEvent):
        if (event.raw_message or "").strip().lower() != "wordle":
            return
        group_id = str(event.group_id)
        user_id = str(event.user_id)
        key = self._wordle_key(group_id, user_id)
        games = getattr(self, "_wordle_games", None)
        if games is None:
            games = self._wordle_games = {}

        old = games.get(key)
        if old and time.time() - old.get("ts", 0) > int(getattr(self, "WORDLE_IDLE_TIMEOUT", 600)):
            games.pop(key, None)
            old = None
        if old:
            remain = int(self.WORDLE_MAX_GUESS) - len(old["rows"])
            await self._reply(event.group_id, f" 你还有一局没完成（剩 {remain} 次机会），先猜完它吧～", at=user_id)
            return

        bank = list(self._wordle_dict().keys())
        if not bank:
            await self._reply(event.group_id, " 词库是空的，检查一下配置吧～", at=user_id)
            return

        answer = random.choice(bank)
        game = {"answer": answer, "rows": [], "ts": time.time(),
                "msg_id": None, "last_guess_msg": None}
        games[key] = game
        path = self._wordle_render([], int(self.WORDLE_MAX_GUESS), status="新的一局开始")
        if path:
            try:
                resp = await self._send_local_image(
                    event.group_id, path, max_side=720, want_id=True,
                    prefix=[{"type": "at", "data": {"qq": user_id}},
                            {"type": "text", "data": {"text": " 来猜一个 5 字母单词\n"}}])
                if isinstance(resp, dict) and resp.get("message_id") is not None:
                    game["msg_id"] = resp["message_id"]
                game["last_guess_msg"] = getattr(event, "message_id", None)
                return
            except Exception as e:
                logger.warning(f"[wordle] 开局图发送失败: {type(e).__name__}: {e}")
        await self._reply(event.group_id, " 新的一局开始！发送「猜 CRANE」提交五个字母", at=user_id)

    # ---------- 作答 ----------
    @on_message(message_type="group", keywords=["猜"])
    async def wordle_guess(self, event: MessageEvent):
        msg = self._plain_text(event)
        m = re.fullmatch(r"猜\s*([A-Za-z]{5})", (msg or "").strip())
        if not m:
            return
        group_id = str(event.group_id)
        user_id = str(event.user_id)
        games = getattr(self, "_wordle_games", None)
        if not games:
            return
        key = self._wordle_key(group_id, user_id)
        game = games.get(key)
        if not game:
            return                                  # 没开局就不响应
        if time.time() - game.get("ts", 0) > int(getattr(self, "WORDLE_IDLE_TIMEOUT", 600)):
            games.pop(key, None)
            await self._reply(event.group_id, " 这局已经超时作废了，发送「wordle」重新开始吧～", at=user_id)
            return

        guess = m.group(1).lower()
        bank = self._wordle_dict()
        if guess not in bank:
            await self._reply(event.group_id, f" 「{guess.upper()}」不在词库里，换一个试试～", at=user_id)
            return

        answer = game["answer"]
        res = self._wordle_judge(answer, guess)
        game["rows"].append((guess.upper(), res))
        game["ts"] = time.time()
        used = len(game["rows"])
        maxg = int(self.WORDLE_MAX_GUESS)

        finished = all(x == "g" for x in res)
        if finished:
            _ud = self.get_user_data(user_id)
            _ud["wordle_total"] = _ud.get("wordle_total", 0) + 1
        if not finished and used >= maxg:
            games.pop(key, None)
            path = self._wordle_render(game["rows"], 0,
                                       status=f"失败 · 答案是 {answer.upper()}",
                                       right_side="用尽机会")
            _ud = self.get_user_data(user_id)
            _total = _ud.get("wordle_total", 0)
            _rank = await self._group_rank(group_id, user_id, "wordle_total")
            _lines = [f" 6 次机会用完了…答案是「{answer.upper()}」",
                      f"📖 {bank.get(answer, '')}",
                      f" 猜中次数：{_total}"]
            if _rank and _rank <= int(getattr(self, "CHAR_RANK_SHOW_TOP", 5)):
                _lines.append(f" 群排名：第 {_rank} 名")
            _lines.append("发送「wordle」再来一局")
            await self._wordle_send(event, user_id, path, "\n".join(_lines), game=game)
            return

        if finished:
            games.pop(key, None)
            _ud = self.get_user_data(user_id)
            _total = _ud.get("wordle_total", 0)
            _rank = await self._group_rank(group_id, user_id, "wordle_total")
            reward = self._wordle_reward(user_id, used, answer, bank.get(answer, ""), _total, _rank)
            path = self._wordle_render(game["rows"], 0,
                                       status=f"猜中！{answer.upper()}",
                                       right_side=f"第 {used} 次")
            await self._wordle_send(event, user_id, path, reward, game=game)
            return

        path = self._wordle_render(game["rows"], maxg - used,
                                   status=f"第 {used} 次猜测")
        await self._wordle_send(event, user_id, path, "", game=game)

    def _wordle_reward(self, user_id, used, answer="", meaning="", total=0, rank=None):
        """结算：积分受每日 5 局限制，Dev 无上限"""
        _tail = f"\n📖 {meaning}" if meaning else ""
        _ans = answer.upper() if answer else ""
        rewards = getattr(self, "WORDLE_REWARDS", [300, 200, 150, 100, 50, 30])
        base = rewards[min(max(used - 1, 0), len(rewards) - 1)]

        user_data = self.get_user_data(user_id)
        today = datetime.now().date().isoformat()
        if user_data.get("wordle_date") != today:
            user_data["wordle_date"] = today
            user_data["wordle_count"] = 0
        got = user_data.get("wordle_count", 0)
        limit = int(getattr(self, "WORDLE_DAILY_LIMIT", 5))
        got_points = got < limit
        if got_points:
            user_data["wordle_count"] = got + 1
            user_data["total_points"] = user_data.get("total_points", 0) + base

        dev = self.add_ep(user_data, base, "wordle")
        self.save_data()

        if got_points:
            head = f" 🎉 猜中！答案「{_ans}」第 {used} 次命中\n🎁 {base}P / {dev:,}Dev{_tail}"
        else:
            head = f" 🎉 猜中！答案「{_ans}」第 {used} 次命中\n🎁 {dev:,}Dev{_tail}"
        head += f"\n 猜中次数：{total}"
        if rank and rank <= int(getattr(self, "CHAR_RANK_SHOW_TOP", 5)):
            head += f"\n 群排名：第 {rank} 名"
        return head

    async def _wordle_janitor(self):
        """每 60 秒扫一遍，超时未完成的局公布答案并清理"""
        while True:
            try:
                await asyncio.sleep(60)
                games = getattr(self, "_wordle_games", None)
                if not games:
                    continue
                now = time.time()
                timeout = int(getattr(self, "WORDLE_IDLE_TIMEOUT", 600))
                for key in list(games.keys()):
                    g = games.get(key)
                    if not isinstance(g, dict):
                        games.pop(key, None)
                        continue
                    if now - g.get("ts", 0) <= timeout:
                        continue
                    g = games.pop(key, None) or {}
                    try:
                        gid, uid = key.split(":", 1)
                    except ValueError:
                        continue
                    answer = g.get("answer", "")
                    if not answer:
                        continue
                    meaning = self._wordle_dict().get(answer, "")
                    try:
                        await self._wordle_timeout_notice(gid, uid, g, answer, meaning)
                    except Exception as e:
                        logger.warning(f"[wordle] 超时公布失败({key}): {type(e).__name__}: {e}")
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("[wordle] 超时清理任务异常")

    async def _wordle_timeout_notice(self, group_id, user_id, game, answer, meaning):
        """超时公布：揭晓棋盘 + 答案 + 释义"""
        rows = game.get("rows", [])
        path = self._wordle_render(rows, 0,
                                   status=f"超时 · 答案是 {answer.upper()}",
                                   right_side="未完成")
        head = (f" ⏰ 超过 {int(getattr(self, 'WORDLE_IDLE_TIMEOUT', 600)) // 60} 分钟没有操作，"
                f"本局结束\n答案是「{answer.upper()}」")
        if meaning:
            head += f"\n📖 {meaning}"
        prefix = [{"type": "at", "data": {"qq": user_id}},
                  {"type": "text", "data": {"text": " " + head + "\n"}}]
        if path:
            try:
                await self._send_local_image(group_id, path, max_side=720, prefix=prefix)
                return
            except Exception as e:
                logger.warning(f"[wordle] 超时图发送失败: {type(e).__name__}: {e}")
        await self._reply(group_id, head, at=user_id)

    async def _wordle_send(self, event, user_id, path, head, game=None):
        """发图 + 文案；传 game 时会先撤回上一张图与上一条玩家消息（防刷屏）"""
        group_id = str(event.group_id)

        if game is not None:
            for key in ("msg_id", "last_guess_msg"):
                mid = game.get(key)
                if mid is None:
                    continue
                try:
                    await self.bot.api.delete_msg(mid)
                except Exception as e:
                    # 超时/非管理员/已撤回都会失败，静默忽略
                    logger.debug(f"[wordle] 撤回 {key}={mid} 失败: {type(e).__name__}")
                game[key] = None

        prefix = [{"type": "at", "data": {"qq": user_id}}]
        if head:
            prefix.append({"type": "text", "data": {"text": " " + head + "\n"}})

        if path:
            try:
                resp = await self._send_local_image(group_id, path, max_side=720,
                                                    prefix=prefix, want_id=True)
                if game is not None:
                    if isinstance(resp, dict) and resp.get("message_id") is not None:
                        game["msg_id"] = resp["message_id"]
                    game["last_guess_msg"] = getattr(event, "message_id", None)
                return
            except Exception as e:
                logger.warning(f"[wordle] 图发送失败，降级文本: {type(e).__name__}: {e}")

        if head:
            await self._reply(group_id, head, at=user_id)
        if game is not None:
            game["last_guess_msg"] = getattr(event, "message_id", None)
    # ====================================================

    # ==================== 🎴 Memory Card ====================
    def _memory_new_board(self):
        """生成金额棋盘：全部成对（无孤牌），小概率其中一对是可配对的大奖"""
        pairs = []
        # 小概率刷出「可配对大奖」
        if random.uniform(0, 100) < getattr(self, "MEMORY_JACKPOT_CHANCE", 3):
            amounts = [a for a, _ in self.MEMORY_JACKPOT]
            weights = [w for _, w in self.MEMORY_JACKPOT]
            pairs.append(random.choices(amounts, weights=weights, k=1)[0])
        goods_a = [a for a, _ in self.MEMORY_GOODS]
        goods_w = [w for _, w in self.MEMORY_GOODS]
        while len(pairs) < getattr(self, "MEMORY_PAIRS", 7):
            pairs.append(random.choices(goods_a, weights=goods_w, k=1)[0])

        cells = []
        for p in pairs:
            cells += [p, p]
        random.shuffle(cells)
        cols = getattr(self, "MEMORY_COLS", 4)
        rows = getattr(self, "MEMORY_ROWS", 4)
        return [cells[r * cols:(r + 1) * cols] for r in range(rows)]

    def _memory_floor(self, user_id, game):
        """结算保底：本局一对都没配上时，退还 MEMORY_MIN_REWARD 积分（其他情况不补）"""
        if game.get("matched"):
            return 0
        floor = int(getattr(self, "MEMORY_MIN_REWARD", 15))
        user_data = self.get_user_data(user_id)
        user_data["total_points"] = user_data.get("total_points", 0) + floor
        self.save_data()
        game["gained"] = floor
        game["floor_added"] = floor
        logger.info(f"[Memory] 0 对保底退还 user={user_id} +{floor}")
        return floor

    def _memory_settle_dev(self, user_id, game):
        """结算成长值：0 对给参与奖，N 对给 N × 每对值（积分仍按原金额规则）"""
        pairs = len(game.get("matched", set())) // 2
        per = int(getattr(self, "MEMORY_DEV_PER_PAIR", 1234))
        floor_dev = int(getattr(self, "MEMORY_DEV_FLOOR", 500))
        dev = floor_dev if pairs == 0 else pairs * per
        if dev > 0:
            ud = self.get_user_data(user_id)
            self.ep_of(ud)
            ud["ep"] = int(ud["ep"]) + dev
            self.save_data()
        game["dev_gained"] = dev
        logger.info(f"[Memory] 结算成长值 user={user_id} 配对{pairs}对 → {dev:,}Dev")
        return dev

    def _memory_render(self, game, status="", reveal_all=False):
        """把当前牌面渲染成图片，返回文件路径"""
        fonts = self._load_fonts()
        if fonts is None:
            raise RuntimeError("当前运行环境缺少 PIL._imagingft")
        f_title, f_sub, f_num, f_small = fonts
        cell_guess = 104 if len(game["board"][0]) <= 4 else 84
        f_big = ImageFont.truetype(self.SCRATCH_FONT_PATH, 50)
        f_card = ImageFont.truetype(self.SCRATCH_FONT_PATH, 30 if cell_guess >= 100 else 24)
        f_card_small = ImageFont.truetype(self.SCRATCH_FONT_PATH, 20 if cell_guess >= 100 else 17)

        rows = len(game["board"])
        cols = len(game["board"][0])
        cell = 104 if cols <= 4 else 84        # 列多时缩小格子
        gap = 10 if cols <= 4 else 8
        board_w = cols * cell + (cols - 1) * gap
        board_h = rows * cell + (rows - 1) * gap
        W = board_w + 150
        H = 150 + board_h + 190
        img = Image.new("RGB", (W, H), "#12161f")
        draw = ImageDraw.Draw(img)

        # 标题
        draw.text((W // 2, 52), "Memory Card", font=f_big, fill="#e8d7ff", anchor="mm")
        last_key = f"{'ABCDEFGH'[rows - 1]}{cols}"
        draw.text((W // 2, 96), f"开 A1 ～ {last_key} 翻开对应格子", font=f_small, fill="#7d879c", anchor="mm")

        x0, y0 = 95, 150
        LETTERS = "ABCDEFGH"[:rows]
        # 列号
        for c in range(cols):
            draw.text((x0 + c * (cell + gap) + cell // 2, y0 - 22), str(c + 1),
                      font=f_card_small, fill="#5f6a80", anchor="mm")
        # 行号 + 格子
        for r in range(rows):
            draw.text((x0 - 32, y0 + r * (cell + gap) + cell // 2), LETTERS[r],
                      font=f_card_small, fill="#5f6a80", anchor="mm")
            for c in range(cols):
                x1 = x0 + c * (cell + gap)
                y1 = y0 + r * (cell + gap)
                x2, y2 = x1 + cell, y1 + cell
                key = f"{LETTERS[r]}{c + 1}"
                amount = game["board"][r][c]

                if key in game["matched"]:
                    # 已拿走：暗金底 + 金额
                    draw.rounded_rectangle([x1, y1, x2, y2], radius=12, fill="#2a2417")
                    draw.rounded_rectangle([x1, y1, x2, y2], radius=12, outline="#6b5a2a", width=2)
                    draw.text(((x1 + x2) // 2, (y1 + y2) // 2), f"{amount:,}",
                              font=f_card, fill="#8a7a45", anchor="mm")
                elif reveal_all:
                    # 结束揭示：灰蓝底 + 灰字（看得见但没拿到）
                    draw.rounded_rectangle([x1, y1, x2, y2], radius=12, fill="#1e2536")
                    draw.rounded_rectangle([x1, y1, x2, y2], radius=12, outline="#39445c", width=2)
                    draw.text(((x1 + x2) // 2, (y1 + y2) // 2), f"{amount:,}",
                              font=f_card, fill="#5f6a80", anchor="mm")
                elif key in game["flipped"]:
                    # 正在翻开：亮色
                    draw.rounded_rectangle([x1, y1, x2, y2], radius=12, fill="#f0e6ff")
                    draw.text(((x1 + x2) // 2, (y1 + y2) // 2), f"{amount:,}",
                              font=f_card, fill="#241a33", anchor="mm")
                else:
                    # 背面
                    draw.rounded_rectangle([x1, y1, x2, y2], radius=12, fill="#1d2433")
                    draw.rounded_rectangle([x1, y1, x2, y2], radius=12, outline="#2f3a4f", width=2)
                    draw.text(((x1 + x2) // 2, (y1 + y2) // 2 - 6), "?",
                              font=f_card, fill="#3d4a63", anchor="mm")
                    draw.text(((x1 + x2) // 2, y1 + cell - 18), key,
                              font=f_card_small, fill="#2b3547", anchor="mm")

        # 底部信息
        iy = y0 + board_h + 34
        draw.text((W // 2, iy), f"错误 {game['errors']} / {self.MEMORY_ERROR_LIMIT}",
                  font=f_sub, fill="#8a93a8", anchor="mm")
        if game["gained"] > 0:
            draw.text((W // 2, iy + 44), f"已获得 {game['gained']:,} 积分",
                      font=f_num, fill="#f5d08a", anchor="mm")
        if status:
            draw.text((W // 2, iy + 96), status, font=f_sub, fill="#c8b6e8", anchor="mm")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "temp_memory.png")
        img.save(path, "PNG")
        return path.replace("\\", "/")

    async def _memory_show(self, group_id, game, status="", flip_msg=None, reveal_all=False):
        """渲染并发图。

        每次发新图前，会先撤回「上一张图」和「玩家上一次的开牌指令」，
        群里因此始终只剩最新的状态，避免刷屏；撤回失败（权限/超时）静默忽略。
        """
        path = self._memory_render(game, status, reveal_all=reveal_all)

        for key in ("msg_id", "last_flip_msg"):
            mid = game.get(key)
            if mid is None:
                continue
            try:
                await self.bot.api.delete_msg(mid)
            except Exception as e:
                # 常见原因：超过 2 分钟撤回时限、机器人非管理员
                logger.warning(f"[Memory] 撤回 {key}={mid} 失败: {type(e).__name__}: {e}")
            game[key] = None

        try:
            resp = await self._send_local_image(group_id, path, want_id=True)
            if isinstance(resp, dict) and resp.get("message_id") is not None:
                game["msg_id"] = resp["message_id"]
            else:
                logger.warning(f"[Memory] 发图未拿到 message_id，下次无法撤回: {resp}")
        except Exception as e:
            logger.warning(f"[Memory] 发图失败: {type(e).__name__}: {e}")
        game["last_flip_msg"] = flip_msg

    def _track_task(self, coro):
        """保存后台任务引用。不保存的话 asyncio.create_task 的返回值可能被 GC 回收，
        导致「延迟撤回 / 超时检查」偶发不执行。"""
        if not hasattr(self, "_bg_tasks"):
            self._bg_tasks = set()
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return task

    def _memory_touch(self, group_id, game):
        """每次操作后重置「无操作超时」计时"""
        old = game.get("timeout_task")
        if old and not old.done():
            old.cancel()
        game["timeout_task"] = self._track_task(self._memory_idle_timeout(group_id, game))

    async def _memory_idle_timeout(self, group_id, game):
        """太久没人操作则自动结束，避免一个人占着让其他人玩不了"""
        wait = int(getattr(self, "MEMORY_IDLE_TIMEOUT", 300))
        await asyncio.sleep(wait)
        if self._memory_games.get(group_id) is not game:
            return                            # 已经结束或换局了
        self._memory_games.pop(group_id, None)
        added = self._memory_floor(game["owner"], game)      # 保底补足（积分）
        self._memory_settle_dev(game["owner"], game)         # 成长值按配对数结算
        # 超时结束后公布完整牌面
        try:
            await self._memory_show(group_id, game, reveal_all=True,
                                    status=f"超时结束 · 已获得 {game['gained']:,}P / {game.get('dev_gained', 0):,}Dev")
        except Exception as e:
            logger.warning(f"[Memory] 超时公布牌面失败: {e}")
        try:
            await self.bot.api.send_group_msg(
                group_id,
                f"⏰ 超过 {wait // 60} 分钟没有操作，本局自动结束（已获得 {game['gained']:,} 积分）～"
                + (f"\n（0 对保底退还 {added} 分）" if added else "")
                + f"\n发送「memory」可以重新开始"
            )
        except Exception as e:
            logger.warning(f"[Memory] 超时通知发送失败: {e}")

    async def _memory_delay_recall(self, group_id, game, delay=5):
        """给玩家看几秒后撤回牌面，防止长时间盯着做记忆"""
        target = game.get("msg_id")
        if not target:
            return
        await asyncio.sleep(delay)
        if group_id not in self._memory_games:
            return                         # 局已结束，保留最终结果图
        if game.get("msg_id") != target:
            return                         # 已经被新的一张替换了
        try:
            await self.bot.api.delete_msg(target)
            game["msg_id"] = None
        except Exception:
            pass

    @on_message(message_type="group", keywords=["memory"])
    async def memory_start(self, event: MessageEvent):
        if self._plain_text(event).lower() != "memory":
            return
        group_id = str(event.group_id)
        user_id = str(event.user_id)
        cost = getattr(self, "MEMORY_PRICE", 25)

        if group_id in self._memory_games:
            g = self._memory_games[group_id]
            await self._reply(event.group_id, f" 本群还有一局没结束哦（@{g['owner']} 在玩）", at=user_id)
            return

        user_data = self.get_user_data(user_id)
        points = user_data.get("total_points", 0)
        if points < cost:
            await self._reply(event.group_id, f" 需要 {cost} 积分才能开一局，你当前只有 {points} 积分～", at=user_id)
            return

        user_data["total_points"] = points - cost
        self.save_data()

        game = {
            "owner": user_id,
            "board": self._memory_new_board(),
            "flipped": set(),        # 本轮翻开待配对的坐标
            "matched": set(),        # 已配对拿走的坐标
            "errors": 0,
            "gained": 0,
            "msg_id": None,          # 当前那张图的 message_id，用于下次撤回
            "last_flip_msg": None,   # 玩家上一次「开 X」的 message_id，一起撤回
            "timeout_task": None,    # 无操作超时任务
        }
        self._memory_games[group_id] = game
        self._memory_touch(group_id, game)          # 启动无操作超时计时
        await self._memory_show(group_id, game,
                                status=f"已扣除 {cost} 积分，翻开两张相同金额即可获得奖励")
        await self._reply(event.group_id, " 开局！发送「开 A1」翻开格子～", at=user_id)

    @on_message(message_type="group", keywords=["开"])
    async def memory_flip(self, event: MessageEvent):
        msg = self._plain_text(event)
        m = re.fullmatch(r"开\s*([A-Ha-h])\s*([1-9])", msg)
        if not m:
            return
        group_id = str(event.group_id)
        user_id = str(event.user_id)
        game = self._memory_games.get(group_id)
        if not game:
            return

        if str(game["owner"]) != user_id:
            await self._reply(event.group_id, f" 这一局是 @{game['owner']} 开的哦～", at=user_id)
            return

        self._memory_touch(group_id, game)          # 每次有效操作都重新计时

        r, c = "ABCDEFGH".index(m.group(1).upper()), int(m.group(2)) - 1
        key = f"{m.group(1).upper()}{m.group(2)}"
        rows, cols = len(game["board"]), len(game["board"][0])
        if r >= rows or c >= cols:
            return
        if key in game["matched"] or key in game["flipped"]:
            await self._reply(event.group_id, f" {key} 已经翻过啦，换一个吧～", at=user_id)
            return

        amount = game["board"][r][c]

        # 第一张：翻开等待配对
        if not game["flipped"]:
            game["flipped"].add(key)
            await self._memory_show(group_id, game, flip_msg=event.message_id,
                                    status=f"翻开 {key}：{amount:,} 分，再翻一张配对")
            return

        # 第二张
        first = next(iter(game["flipped"]))
        first_r = "ABCDEFGH".index(first[0])
        first_c = int(first[1]) - 1
        first_amount = game["board"][first_r][first_c]
        game["flipped"].add(key)

        if first_amount == amount:
            # 配对成功
            game["matched"].update({first, key})
            game["flipped"].clear()
            game["gained"] += amount
            user_data = self.get_user_data(user_id)
            user_data["total_points"] = user_data.get("total_points", 0) + amount
            # 成长值改为结束时按配对数统一结算，这里不再累加
            self.save_data()

            left = len(game["board"]) * len(game["board"][0]) - len(game["matched"])
            if left == 0:
                self._memory_games.pop(group_id, None)
                self._memory_settle_dev(user_id, game)
                await self._memory_show(group_id, game, flip_msg=event.message_id, reveal_all=True,
                                        status=f"ALL CLEARED！本次共获得 {game['gained']:,}P / {game.get('dev_gained', 0):,}Dev")
                await self._reply(event.group_id,
                                  f" 🎉 全部配对完成！共获得 {game['gained']:,}P / {game.get('dev_gained', 0):,}Dev",
                                  at=user_id)
            else:
                await self._memory_show(group_id, game, flip_msg=event.message_id,
                                        status=f"配对成功！+{amount:,} 分（剩余 {left} 张）")
            return

        # 配对失败
        game["errors"] += 1
        err = game["errors"]
        limit = getattr(self, "MEMORY_ERROR_LIMIT", 2)

        if err >= limit:
            # 命已满：直接发最终牌面，不再发中间那张「不匹配」的图（避免闪一下就被撤回）
            self._memory_games.pop(group_id, None)
            added = self._memory_floor(user_id, game)      # 保底补足（积分）
            self._memory_settle_dev(user_id, game)         # 成长值按配对数结算
            tail = f"（0 对保底退还 {added} 分）" if added else ""
            await self._memory_show(
                group_id, game, flip_msg=event.message_id, reveal_all=True,
                status=(f"GAME OVER · {first} 与 {key} 不匹配"
                        f"（{first_amount:,} vs {amount:,}）· 已获得 {game['gained']:,} 积分"),
            )
            await self._reply(
                event.group_id,
                f" 💀 GAME OVER！已获得 {game['gained']:,}P / {game.get('dev_gained', 0):,}Dev"
                f"{tail}（发送「memory」再来一局）",
                at=user_id,
            )
            return

        # 还有机会：发当前状态，5 秒后自动撤回，防止盯着做记忆
        await self._memory_show(
            group_id, game, flip_msg=event.message_id,
            status=f"{first} 与 {key} 不匹配（{first_amount:,} vs {amount:,}），错误 {err}/{limit}"
        )
        game["flipped"].clear()
        self._track_task(self._memory_delay_recall(group_id, game, 5))

    # ==================== 🗑 主动撤回 ====================
    @on_message(message_type="group", keywords=["帮我撤回"])
    async def recall_by_request(self, event: MessageEvent):
        """回复自己的消息并发送「帮我撤回」，扣积分撤回该消息。"""
        word = getattr(self, "RECALL_WORD", "帮我撤回")
        if self._plain_text(event) != word:
            return

        user_id = str(event.user_id)
        cost = getattr(self, "RECALL_COST", 10)

        # ① 找出被回复的消息（消息段 / CQ 码两种形式都支持）
        target_id = self._reply_target(event)
        logger.info(f"[撤回] 触发 mid={target_id} message={getattr(event, 'message', None)}")
        if not target_id:
            await self._reply(
                event.group_id,
                f" 先「回复」你想撤回的那条消息，再发送「{word}」哦～",
                at=user_id,
            )
            return

        # ② 查原消息的发送者
        try:
            data = await self.bot.api.get_msg(int(target_id))
        except Exception as e:
            logger.warning(f"[撤回] 读取原消息失败 mid={target_id}: {e}")
            await self._reply(event.group_id, " 找不到这条消息了，可能已被删除或太久远～", at=user_id)
            return

        sender = (data.get("sender") or {}).get("user_id") or data.get("user_id")
        if str(sender) != user_id:
            await self._reply(event.group_id, " 只能撤回自己发送的消息哦～", at=user_id)
            return

        # ③ 积分检查
        user_data = self.get_user_data(user_id)
        points = user_data.get("total_points", 0)
        if points < cost:
            await self._reply(
                event.group_id,
                f" 撤回需要 {cost} 积分，你当前只有 {points} 积分～",
                at=user_id,
            )
            return

        # ④ 撤回（失败不扣分）
        try:
            await self.bot.api.delete_msg(int(target_id))
        except Exception as e:
            logger.warning(f"[撤回] delete_msg 失败 mid={target_id}: {e}")
            await self._reply(
                event.group_id,
                " 撤回失败了：可能已超过可撤回时间，或机器人缺少管理员权限～",
                at=user_id,
            )
            return

        # ⑤ 成功后才扣分
        user_data["total_points"] = points - cost
        self.save_data()
        await self._reply(
            event.group_id,
            f" 已撤回，扣除 {cost} 积分（当前 {user_data['total_points']} 积分）",
            at=user_id,
        )
    # ====================================================

    # ==================== 🕶 刮刮乐黑幕 ====================
    def _rigged_map(self):
        m = self.signin_data.get("__rigged__")
        if not isinstance(m, dict):
            m = {}
            self.signin_data["__rigged__"] = m
        return m

    def _is_rigged(self, user_id, code=None) -> bool:
        """该用户是否有黑幕；code 传入时要求编号匹配"""
        if not user_id:
            return False
        info = self._rigged_map().get(str(user_id))
        if not info:
            return False
        if code is None:
            return True
        return str(info.get("code", "")).upper() == str(code).upper()

    def _clear_rigged(self, user_id, code=None):
        m = self._rigged_map()
        key = str(user_id)
        info = m.get(key)
        if info is None:
            return
        if code is not None and str(info.get("code", "")).upper() != str(code).upper():
            return
        m.pop(key, None)
        self.save_data()

    def _rigged_tier(self, user_id) -> int:
        """取该用户黑幕的档位：1=头奖，2=次头奖……默认 1"""
        info = self._rigged_map().get(str(user_id)) or {}
        try:
            return max(1, int(info.get("tier", 1)))
        except Exception:
            return 1

    def _tier_name(self, tier: int) -> str:
        return "头奖" if tier == 1 else f"倒数第 {tier} 档"

    def _tier_amount(self, code, tier: int) -> int:
        """按编号的奖池算：倒数第 tier 档的金额"""
        game, fv = self.SCRATCH_CODES.get(str(code).upper(), ("match", "5"))
        pool = self.TICKET_CONFIGS[fv]["win_pool"]
        idx = max(0, len(pool) - tier)
        return pool[idx][0]

    def _tier_prizes_text(self, tier: int) -> str:
        """（旧）把「倒数第 tier 档」换算成各面值的具体金额"""
        parts = []
        for fv, c in sorted(self.TICKET_CONFIGS.items(), key=lambda x: int(x[0])):
            pool = c["win_pool"]
            idx = max(0, len(pool) - tier)
            parts.append(f"{fv}→{pool[idx][0]:,}")
        return " / ".join(parts)

    def _max_tier(self, code=None) -> int:
        if code:
            game, fv = self.SCRATCH_CODES.get(str(code).upper(), ("match", "5"))
            return len(self.TICKET_CONFIGS[fv]["win_pool"])
        return min(len(c["win_pool"]) for c in self.TICKET_CONFIGS.values())

    @on_message(message_type="private", keywords=["黑幕"])
    async def rig_scratch(self, event: MessageEvent):
        """管理员私聊操作：(取消)黑幕 <QQ号> <编号> [档位]

        按编号匹配：只对下一张同编号的票生效（消费即清除）
        档位：1=头奖（默认），2=次头奖，3=倒数第 3 档 ……
        """
        if getattr(event, "group_id", None):
            return                                        # 只接受私聊

        msg = (event.raw_message or "").strip()
        codes = " / ".join(self.SCRATCH_CODES.keys())
        usage = (f"用法：黑幕 <QQ号> <编号> [档位]　或　取消黑幕 <QQ号> [编号]\n"
                 f"编号：{codes}\n"
                 f"档位 1={self._tier_name(1)}（默认），2={self._tier_name(2)} …… 按该编号的奖池算\n"
                 f"例：黑幕 123456 S10　黑幕 123456 C5 2")

        m = re.fullmatch(r"(取消)?\s*黑幕\s*(\d{5,12})(?:\s+([JGCSXL]\d+))?(?:\s+(\d{1,2}))?", msg, re.I)
        if not m:
            if "黑幕" in msg and str(event.user_id) == str(self.ADMIN_QQ):
                await self.bot.api.send_private_msg(event.user_id, usage)
            return

        if str(event.user_id) != str(self.ADMIN_QQ):
            return                                        # 非管理员完全静默

        cancel, target = bool(m.group(1)), m.group(2)
        code = m.group(3).upper() if m.group(3) else None
        tier_raw = m.group(4)
        rigged = self._rigged_map()

        if cancel:
            info = rigged.get(target)
            if not info:
                await self.bot.api.send_private_msg(event.user_id, f"{target} 当前没有黑幕状态")
                return
            if code and str(info.get("code", "")).upper() != code:
                await self.bot.api.send_private_msg(
                    event.user_id, f"{target} 当前的黑幕编号是 {info.get('code', '?')}，不是 {code}")
                return
            old = rigged.pop(target, {}) or {}
            self.save_data()
            logger.info(f"[刮刮乐] 取消黑幕 target={target} code={old.get('code')} tier={old.get('tier', 1)} by={event.user_id}")
            await self.bot.api.send_private_msg(
                event.user_id,
                f"已取消 {target} 的黑幕状态（{old.get('code', '?')} · 档位 {old.get('tier', 1)}）")
            return

        if not code:
            await self.bot.api.send_private_msg(event.user_id, "需要指定编号\n" + usage)
            return
        if code not in self.SCRATCH_CODES:
            await self.bot.api.send_private_msg(event.user_id, f"没有编号 {code}\n编号：{codes}")
            return

        tier = int(tier_raw) if tier_raw else 1
        max_tier = self._max_tier(code)
        if tier < 1 or tier > max_tier:
            await self.bot.api.send_private_msg(
                event.user_id,
                f"档位超出范围：应为 1 ~ {max_tier}（1 是头奖）\n当前填写：{tier}")
            return

        rigged[target] = {"by": str(event.user_id), "ts": int(time.time()), "tier": tier, "code": code}
        self.save_data()
        logger.info(f"[刮刮乐] 设置黑幕 target={target} code={code} tier={tier} by={event.user_id}")
        amt = self._tier_amount(code, tier)
        await self.bot.api.send_private_msg(
            event.user_id,
            f"已设置：{target} 的下一张「{code}」必中【{self._tier_name(tier)}】= {amt:,} P（仅一张）")

    # ==================== 🎫 刮刮乐系统 ====================
    @staticmethod
    def _fmt_amt(n: int) -> str:
        """金额简写：1 万以上用「万」，避免窄格子放不下 1,000,000 这种数字"""
        n = int(n)
        if n >= 10000:
            w = n / 10000
            return f"{int(w)}W P" if w == int(w) else f"{w:.1f}W P"
        return f"{n:,} P"

    @staticmethod
    def _pad_code(code) -> str:
        """指令用短编号（G2 / S10），票号/编号显示补零：G002 / S010"""
        c = str(code or "")
        if len(c) >= 2 and c[0].isalpha() and c[1:].isdigit():
            return c[0].upper() + c[1:].zfill(3)
        return c

    SCRATCH_SERIAL_START = 100        # 每档票号从这里开始（第一张 = 000100）

    def _next_scratch_serial(self, face_value: str) -> int:
        """按面值独立发号：J002-000100 / J100-000100，各走各的计数器"""
        m = self.signin_data.setdefault("scratch_serial", {})
        if not isinstance(m, dict):
            m = {}
            self.signin_data["scratch_serial"] = m
        n = int(m.get(face_value, int(getattr(self, "SCRATCH_SERIAL_START", 100)) - 1)) + 1
        m[face_value] = n
        return n

    def _generate_scratch_ticket(self, face_value: str, user_id: str = None, code: str = None) -> dict:
        """生成一张刮刮乐彩票（纯数据，不涉及积分结算）。

        多次中奖 = "拆奖"：整票总奖金仍由 win_pool 抽出（中奖率、返奖率与单命中
        完全一致），再按 SCRATCH_SPLIT_CHANCE 决定是否把它拆成多个奖级之和，
        且拆出来的每一份都必须是奖池里真实存在的金额（不会出现 12+8 这种碎数）。
        """
        code = (code or f"J{face_value}").upper()
        config = self.TICKET_CONFIGS[face_value]
        amounts_pool = [a for a, _ in config["win_pool"]]

        # ① 先抽本票总奖金（返奖率完全由这里决定）
        #    黑幕：仅覆盖这一步，强制取头奖；其余（拆奖/号码/结算）完全不变
        win_amount = 0
        if self._is_rigged(user_id, code):
            tier = self._rigged_tier(user_id)           # 1=头奖, 2=次头奖, ...
            pool = config["win_pool"]
            idx = max(0, len(pool) - tier)              # 超范围时退到最低档
            win_amount = pool[idx][0]
            self._clear_rigged(user_id, code)           # 消费即清除（仅下一张）
            logger.info(f"[刮刮乐] 黑幕触发 user={user_id} code={code} 档位={tier} 金额={win_amount:,}")
        else:
            r = random.random()
            cumulative_p = 0.0
            for amount, p in config["win_pool"]:
                cumulative_p += p
                if r < cumulative_p:
                    win_amount = amount
                    break

        grid_rows, grid_cols = config.get("grid", (5, 2))
        n_cells = grid_rows * grid_cols
        pool_max = int(config.get("pool", 30))            # 号码池上界
        winning_numbers = random.sample(range(1, pool_max + 1), 4)
        available_numbers = [n for n in range(1, pool_max + 1) if n not in winning_numbers]
        my_nums_pool = random.sample(available_numbers, n_cells)

        my_numbers = []
        hit_count = 0

        if win_amount == 0:
            # 未中奖：10 格全部与中奖号无关
            for num in my_nums_pool:
                my_numbers.append({"number": num, "amount": random.choice(config["distractor_pool"])})
        else:
            # ② 默认单格命中；满足条件才尝试拆成多个真实奖级
            parts = [win_amount]
            min_denom = min(amounts_pool)
            if (win_amount > min_denom
                    and random.randint(1, 100) <= self.SCRATCH_SPLIT_CHANCE):
                _maxp = int(getattr(self, "SCRATCH_SPLIT_MAX_PARTS", 0) or 0) or n_cells
                combo = self._compose_prize(win_amount, amounts_pool, _maxp)
                if combo:
                    parts = sorted(combo, reverse=True)

            # ②b 若拆不满，再给 MMJ! 一次机会：尝试精确拆成 n_cells 份
            if len(parts) != n_cells:
                _exact = self._compose_prize(win_amount, amounts_pool, n_cells, want_parts=n_cells)
                if _exact:
                    parts = sorted(_exact, reverse=True)

            hit_count = len(parts)

            # ③ 特殊格判定
            ratio = int(getattr(self, "SCRATCH_CLOVER_RATIO", 5))
            pool_set = set(amounts_pool)
            sp_kind = None

            # 两条路径各自的资格
            ok_clover = (win_amount % ratio == 0 and (win_amount // ratio) in pool_set
                         and random.randint(1, 100) <= int(getattr(self, "SCRATCH_CLOVER_CHANCE", 100)))
            ok_mmj = (len(parts) == n_cells
                      and random.randint(1, 100) <= int(getattr(self, "SCRATCH_MMJ_CHANCE", 100)))

            if ok_clover and ok_mmj:
                # 两者都成立 → 等权抽取（1:1）
                sp_kind = "clover" if random.randint(0, 1) == 0 else "mmj"
            elif ok_clover:
                sp_kind = "clover"
            elif ok_mmj:
                sp_kind = "mmj"

            if sp_kind == "clover":
                hit_count = 1
                sp_amount = win_amount // ratio
                pos = random.randrange(n_cells)
                for i, num in enumerate(my_nums_pool):
                    if i == pos:
                        my_numbers.append({"number": None, "amount": sp_amount, "special": "clover"})
                    else:
                        my_numbers.append({"number": num,
                                           "amount": random.choice(config["distractor_pool"])})
            elif sp_kind == "mmj":
                # 拆满整张：每格显示一份份额，但都不构成命中
                # 只有 MMJ! 格是彩色，代表「把上面所有金额拿走」
                hit_count = 1
                pos = random.randrange(n_cells)
                for i, num in enumerate(my_nums_pool):
                    if i == pos:
                        my_numbers.append({"number": None, "amount": parts[i], "special": "mmj"})
                    else:
                        my_numbers.append({"number": num, "amount": parts[i]})
            else:
                # ④ 正常拆奖：每个命中格从中奖号码里随机取一个（允许重复）
                hit_numbers = [random.choice(winning_numbers) for _ in range(hit_count)]
                hit_positions = random.sample(range(n_cells), hit_count)
                for i, num in enumerate(my_nums_pool):
                    if i in hit_positions:
                        idx = hit_positions.index(i)
                        my_numbers.append({"number": hit_numbers[idx], "amount": parts[idx]})
                    else:
                        my_numbers.append({"number": num,
                                           "amount": random.choice(config["distractor_pool"])})

        random.shuffle(my_numbers)

        return {
            "game": "match",
            "code": code,
            "face_value": face_value,
            "title": config.get("title", "刮 刮 乐"),
            "grid": (grid_rows, grid_cols),
            "win_amount": win_amount,
            "hit_count": hit_count,
            "max_prize": config["max_prize"],
            "winning_numbers": sorted(winning_numbers),
            "my_numbers": my_numbers,
            "serial": self._next_scratch_serial(code),
        }

    def _generate_ganchang_ticket(self, face_value: str = None, user_id: str = None, code: str = None) -> dict:
        """赶场（比时间）：我的时间 早于 入场时间 → 得该格积分。

        中奖面/返奖率沿用对应面值（5P）的 win_pool；不拆奖、无特殊格。
        """
        face_value = str(face_value or getattr(self, "GANCHANG_FACE", "5"))
        code = (code or f"G{face_value}").upper()
        config = self.TICKET_CONFIGS[face_value]

        # ① 抽本票总奖金（与现有玩法同一套 win_pool）
        win_amount = 0
        if self._is_rigged(user_id, code):
            tier = self._rigged_tier(user_id)
            pool = config["win_pool"]
            idx = max(0, len(pool) - tier)
            win_amount = pool[idx][0]
            self._clear_rigged(user_id, code)
            logger.info(f"[刮刮乐] 黑幕触发(赶场) user={user_id} code={code} 档位={tier} 金额={win_amount:,}")
        else:
            r = random.random()
            cum = 0.0
            for amount, p in config["win_pool"]:
                cum += p
                if r < cum:
                    win_amount = amount
                    break

        # ② 入场时间（1 个）
        lo, hi = getattr(self, "GANCHANG_STD_RANGE", (19 * 60, 21 * 60))
        entry = random.randint(lo, hi)

        # ③ 我的时间（5 个）
        n = int(getattr(self, "GANCHANG_CELLS", 5))
        dist = config["distractor_pool"]
        early = int(getattr(self, "GANCHANG_MIN_EARLY", 45))
        late = int(getattr(self, "GANCHANG_MAX_LATE", 60))
        hit_idx = random.randrange(n) if win_amount > 0 else -1

        cells = []
        for i in range(n):
            if i == hit_idx:
                cells.append({"time": entry - random.randint(1, early), "amount": win_amount})
            else:
                cells.append({"time": entry + random.randint(1, late),
                              "amount": random.choice(dist)})

        # ④ 结算自检（严格小于）
        total = sum(c["amount"] for c in cells if c["time"] < entry)
        if total != win_amount:
            logger.warning(f"[刮刮乐] 赶场结算不一致 win={win_amount} total={total} → 以实际为准")
            win_amount = total

        return {
            "game": "ganchang",
            "code": code,
            "face_value": face_value,
            "title": getattr(self, "GANCHANG_TITLE", "赶场！"),
            "grid": (n, 1),
            "win_amount": win_amount,
            "hit_count": 1 if win_amount > 0 else 0,
            "max_prize": config["max_prize"],
            "entry_time": entry,          # 入场时间（当天分钟数）
            "my_times": cells,            # [{"time": 分钟, "amount": 积分}, ...]
            "serial": self._next_scratch_serial(code),
        }

    def _draw_win_amount(self, face_value: str, user_id=None, code: str = None) -> int:
        """抽本票总奖金：黑幕（按编号）优先，否则按该面值 win_pool 概率"""
        config = self.TICKET_CONFIGS[face_value]
        pool = config["win_pool"]
        if self._is_rigged(user_id, code):
            tier = self._rigged_tier(user_id)
            idx = max(0, len(pool) - tier)
            win = pool[idx][0]
            self._clear_rigged(user_id, code)
            logger.info(f"[刮刮乐] 黑幕触发 user={user_id} code={code} 档位={tier} 金额={win:,}")
            return win
        r = random.random()
        cum = 0.0
        for amount, p in pool:
            cum += p
            if r < cum:
                return amount
        return 0

    def _generate_bida_ticket(self, face_value: str = None, user_id: str = None, code: str = None) -> dict:
        """比大（C位争夺战）：每轮独立，我的得分 > 对手得分 → 得该轮积分；支持拆奖"""
        face_value = str(face_value or "5")
        code = (code or self.BIDA_CODES.get(face_value, f"C{face_value}")).upper()
        config = self.TICKET_CONFIGS[face_value]
        n = int(self.BIDA_ROUNDS.get(face_value, 5))
        amounts_pool = [a for a, _ in config["win_pool"]]

        win_amount = self._draw_win_amount(face_value, user_id, code)

        # 拆奖：总奖金拆成若干份（每份占一轮）
        parts = []
        if win_amount > 0:
            parts = [win_amount]
            if (win_amount > min(amounts_pool)
                    and random.randint(1, 100) <= int(getattr(self, "SCRATCH_SPLIT_CHANCE", 90))):
                combo = self._compose_prize(win_amount, amounts_pool, n)
                if combo:
                    parts = sorted(combo, reverse=True)
            if len(parts) > n:
                parts = [win_amount]

        hit_idx = set(random.sample(range(n), len(parts))) if parts else set()
        rounds = []
        hi = 0
        for i in range(n):
            if i in hit_idx:
                opp = random.randint(1, 98)
                me = random.randint(opp + 1, 99)
                amt = parts[hi]; hi += 1
            else:
                opp = random.randint(1, 99)
                me = random.randint(1, opp)
                amt = random.choice(config["distractor_pool"])
            rounds.append({"opp": opp, "me": me, "amt": amt})

        total = sum(r["amt"] for r in rounds if r["me"] > r["opp"])
        if total != win_amount:
            logger.warning(f"[刮刮乐] 比大结算不一致 win={win_amount} total={total}")
            win_amount = total

        return {
            "game": "bida",
            "code": code,
            "face_value": face_value,
            "title": self.BIDA_TITLE,
            "rounds": rounds,
            "win_amount": win_amount,
            "hit_count": len(hit_idx),
            "max_prize": config["max_prize"],
            "serial": self._next_scratch_serial(code),
        }

    def _generate_anco_ticket(self, face_value: str = None, user_id: str = None, code: str = None) -> dict:
        """十倍安可！（好运十倍派生）：命中中奖号码 → 该行奖金；出现 10 → 该行奖金 ×10"""
        face_value = str(face_value or "10")
        code = (code or self.ANCO_CODES.get(face_value, f"S{face_value}")).upper()
        config = self.TICKET_CONFIGS[face_value]
        amounts_pool = [a for a, _ in config["win_pool"]]
        counts = list(self.ANCO_ROW_COUNTS)
        nrows = len(counts)
        ten = self.ANCO_TEN
        nmax = int(self.ANCO_NUM_MAX)

        win_amount = self._draw_win_amount(face_value, user_id, code)

        # 拆奖：每份占一行（普通命中 / 十倍命中）
        parts = []
        if win_amount > 0:
            parts = [win_amount]
            if (win_amount > min(amounts_pool)
                    and random.randint(1, 100) <= int(getattr(self, "SCRATCH_SPLIT_CHANCE", 90))):
                combo = self._compose_prize(win_amount, amounts_pool, nrows)
                if combo:
                    parts = sorted(combo, reverse=True)
            if len(parts) > nrows:
                parts = [win_amount]

        # 中奖号码（01~60，不能是 10）
        while True:
            win_no = f"{random.randint(1, nmax):02d}"
            if win_no != ten:
                break

        # 决定每个中奖行的形态：十倍命中要求 part/10 也是奖池里的真实金额
        pool_set = set(amounts_pool)
        hit_rows = {}
        idxs = list(range(nrows))
        random.shuffle(idxs)
        for k, part in enumerate(parts):
            ri = idxs[k]
            mode, prize = "win", part
            if part % 10 == 0 and (part // 10) in pool_set and random.randint(0, 1) == 0:
                mode, prize = "ten", part // 10
            hit_rows[ri] = (prize, mode)

        # 非中奖号码全局不重复（01~60 排除中奖号码与 "10" 共 58 个，抽 52 个）
        pool = [f"{i:02d}" for i in range(1, nmax + 1)
                if f"{i:02d}" != win_no and f"{i:02d}" != ten]
        random.shuffle(pool)
        _it = iter(pool)

        rows = []
        for i, cnt in enumerate(counts):
            if i in hit_rows:
                prize, mode = hit_rows[i]
            else:
                prize, mode = random.choice(amounts_pool), None

            nums = [next(_it) for _ in range(cnt)]
            if mode == "win":
                nums[random.randrange(cnt)] = win_no
            elif mode == "ten":
                nums[random.randrange(cnt)] = ten
            rows.append({"prize": prize, "nums": nums})

        # 结算自检
        total = 0
        for rd in rows:
            if win_no in rd["nums"]:
                total += rd["prize"]
            if ten in rd["nums"]:
                total += rd["prize"] * 10
        if total != win_amount:
            logger.warning(f"[刮刮乐] 十倍安可结算不一致 win={win_amount} total={total}")
            win_amount = total

        return {
            "game": "anco",
            "code": code,
            "face_value": face_value,
            "title": self.ANCO_TITLE,
            "win": win_no,
            "rows": rows,
            "win_amount": win_amount,
            "hit_count": len(hit_rows),
            "max_prize": config["max_prize"],
            "serial": self._next_scratch_serial(code),
        }

    def _xi_nonwin_icons(self):
        """非中奖图标名列表（data/xi_icons_line/）"""
        try:
            d = Path(self.data_dir) / "xi_icons_line"
            return sorted(p.stem for p in d.glob("*.png"))
        except Exception:
            return []

    def _generate_xi_ticket(self, face_value: str = None, user_id: str = None, code: str = None) -> dict:
        """双倍心动！（喜相逢派生）：彩色心 heart_star = 该格奖金；heart2_star = ×2
        50P 另有 玩法一 5 格（数字得积分 / 词不中）。整张票统一拆奖。"""
        face_value = str(face_value or "10")
        code = (code or self.XI_CODES.get(face_value, f"X{face_value}")).upper()
        config = self.TICKET_CONFIGS[face_value]
        amounts = [a for a, _ in config["win_pool"]]
        rows, cols = self.XI_GRID.get(face_value, (5, 2))
        n_cells = rows * cols
        is50 = (face_value == "50")
        n1_max = int(self.XI_AREA1_N) if is50 else 0

        win_amount = self._draw_win_amount(face_value, user_id, code)

        # —— 拆奖 ——
        max_parts = n_cells + n1_max
        parts = []
        if win_amount > 0:
            parts = [win_amount]
            if (win_amount > min(amounts)
                    and random.randint(1, 100) <= int(getattr(self, "SCRATCH_SPLIT_CHANCE", 90))):
                combo = self._compose_prize(win_amount, amounts, max_parts)
                if combo:
                    parts = sorted(combo, reverse=True)
            if len(parts) > max_parts:
                parts = [win_amount]

        # —— 50P：随机几份放玩法一 ——
        area1 = None
        if is50:
            # 玩法二只有 n_cells 格：装不下的份数必须进玩法一（否则 sample 会越界）
            lo1 = max(0, len(parts) - n_cells)
            hi1 = min(n1_max, len(parts))
            n1 = random.randint(lo1, hi1) if lo1 <= hi1 else hi1
            a1_parts = parts[:n1]
            parts = parts[n1:]
            words = random.sample(self.XI_WORDS, n1_max - n1) if n1 < n1_max else []
            area1 = [{"amt": int(x)} for x in a1_parts] + [{"word": w} for w in words]
            random.shuffle(area1)

        # —— 玩法二：把剩余 parts 放到格子上 ——
        hits = []
        pool_set = set(int(a) for a in amounts)
        for p in parts:
            p = int(p)
            # 双心：显示 p/2 必须是「合法奖级」；否则老老实实单心给 p
            if p % 2 == 0 and (p // 2) in pool_set and random.random() < 0.5:
                hits.append(("heart2_star", p // 2))
            else:
                hits.append(("heart_star", p))

        cells = [None] * n_cells
        hit_idx = random.sample(range(n_cells), len(hits)) if hits else []
        for k, i in enumerate(hit_idx):
            nm, amt = hits[k]
            cells[i] = {"icon": nm, "amt": int(amt)}

        # 其余格：非中奖图标（不重复）+ 干扰金额
        need = n_cells - len(hits)
        pool = self._xi_nonwin_icons()
        random.shuffle(pool)
        if len(pool) < need:
            pool = pool + [x for x in (pool * ((need // max(1, len(pool))) + 1))]
        pi = 0
        for i in range(n_cells):
            if cells[i] is None:
                cells[i] = {"icon": pool[pi % len(pool)], "amt": int(random.choice(config["distractor_pool"]))}
                pi += 1

        # —— 自检 ——
        total = 0
        for c in cells:
            if c["icon"] == "heart_star":
                total += c["amt"]
            elif c["icon"] == "heart2_star":
                total += c["amt"] * 2
        if area1:
            total += sum(x.get("amt", 0) for x in area1)
        if total != win_amount:
            logger.warning(f"[刮刮乐] 双倍心动结算不一致 win={win_amount} total={total}")
            win_amount = total

        return {
            "game": "xi",
            "code": code,
            "face_value": face_value,
            "title": self.XI_TITLE,
            "grid": (rows, cols),
            "cells": cells,
            "area1": area1,
            "win_amount": win_amount,
            "hit_count": len(hits) + (sum(1 for x in (area1 or []) if "amt" in x)),
            "max_prize": config["max_prize"],
            "serial": self._next_scratch_serial(code),
        }

    def _lumina20_tail(self, face_value, code, config, amounts, win_amount, parts):
        """L20：玩法一(4 列) + 玩法二(猜冠军 → 得「奖励」1 份)"""
        A_pool = [int(a) for a in amounts]
        col_parts, reward, gh = None, None, False
        if win_amount > 0:
            m = 1 if random.random() < 0.30 else 0     # 约 30% 的中奖票能拿奖励
            for _try in range(300):
                a = random.choice(A_pool)
                rest = int(win_amount) - m * a
                if rest < 0:
                    continue
                if rest == 0:
                    cp = []
                elif rest in A_pool:
                    cp = [rest]
                elif rest < min(A_pool):
                    continue
                else:
                    cp = self._compose_prize(rest, A_pool, 4)
                    if not cp:
                        continue
                    cp = sorted(cp, reverse=True)
                if len(cp) > 4:
                    continue
                if m and not cp:                   # 猜中 → 至少一位全胜
                    continue
                if (not m) and len(cp) == 4:       # 4 列全胜 → 猜谁都会中，必须命中
                    continue
                col_parts, reward, gh = cp, int(a), bool(m)
                break
            if col_parts is None:                  # 兜底：不走奖励，只走玩法一
                gh = False
                reward = int(random.choice(config["distractor_pool"]))
                cp = self._compose_prize(win_amount, A_pool, 4) or [int(win_amount)]
                col_parts = sorted(cp, reverse=True)
        else:
            reward = int(random.choice(config["distractor_pool"]))
            col_parts = []

        idxs = random.sample(range(4), len(col_parts)) if col_parts else []
        slot = {ix: col_parts[k] for k, ix in enumerate(idxs)}
        members = []
        for i, (nm, col) in enumerate(self.LUMINA_MEMBERS):
            if i in slot:
                members.append({"name": nm, "color": col, "wins": 5, "prize": int(slot[i]), "hit": True})
            else:
                r = random.random(); acc = 0.0; w = 0
                for k, p in self.LUMINA_MISS_WINS:
                    acc += p
                    if r < acc:
                        w = k
                        break
                else:
                    w = self.LUMINA_MISS_WINS[-1][0]
                members.append({"name": nm, "color": col, "wins": int(w),
                                "prize": int(random.choice(config["distractor_pool"])), "hit": False})
        hit_members = [i for i in range(4) if members[i]["hit"]]
        non_hit = [i for i in range(4) if i not in hit_members]
        guess = random.choice(hit_members) if (gh and hit_members) else (
            random.choice(non_hit) if non_hit else random.randrange(4))
        total = sum(m["prize"] for m in members if m["hit"]) + (reward if gh else 0)
        if total != win_amount:
            logger.warning(f"[刮刮乐] LUMINA20结算不一致 win={win_amount} total={total}")
            win_amount = total
        return {
            "game": "lumina",
            "code": code,
            "face_value": face_value,
            "title": self.LUMINA_TITLE,
            "members": members,
            "l20": True,
            "guess": int(guess),
            "reward": reward,
            "guess_hit": bool(gh),
            "colors_hit": False,
            "reward_hit": bool(gh),
            "reward_n": int(bool(gh)),
            "colors": [],
            "win_amount": win_amount,
            "hit_count": len(hit_members) + int(bool(gh)),
            "max_prize": config["max_prize"],
            "serial": self._next_scratch_serial(code),
        }

    def _lumina50_colors(self, collect: bool):
        """玩法三 8 格（成员编号 0~3，可重复）；collect=True 时保证集齐 4 位"""
        if collect:
            arr = [0, 1, 2, 3] + [random.randrange(4) for _ in range(4)]
            random.shuffle(arr)
            return arr
        while True:
            arr = [random.randrange(4) for _ in range(8)]
            if len(set(arr)) < 4:
                return arr

    def _lumina50_tail(self, face_value, code, config, amounts, win_amount, parts):
        """L50：玩法一(4 列) + 玩法二(猜冠军) + 玩法三(集齐应援色)
        玩法二 / 玩法三 共用「奖励」金额，**可叠加**（两个条件都中 → 奖励 ×2）"""
        A_pool = [int(a) for a in amounts]
        col_parts, reward, h2, h3 = None, None, False, False

        if win_amount > 0:
            # 先定「奖励命中次数」m（0/1/2 权重 70/22/8 → 约 30% 的中奖票能拿奖励）
            m = random.choices((0, 1, 2), weights=(70, 22, 8))[0]
            for _try in range(300):
                a = random.choice(A_pool)
                rest = int(win_amount) - m * a
                if rest < 0:
                    continue
                if rest == 0:
                    cp = []
                elif rest in A_pool:
                    cp = [rest]
                elif rest < min(A_pool):
                    continue
                else:
                    cp = self._compose_prize(rest, A_pool, 4)
                    if not cp:
                        continue
                    cp = sorted(cp, reverse=True)
                if len(cp) > 4:
                    continue
                if m == 0:
                    h2 = h3 = False
                elif m == 1:
                    if random.random() < 0.5:
                        h2, h3 = True, False
                    else:
                        h2, h3 = False, True
                else:
                    h2 = h3 = True
                if h2 and not cp:                 # 猜冠军命中 → 至少一位全胜
                    continue
                if (not h2) and len(cp) == 4:     # 4 列全胜 → 猜谁都会中，必须 h2
                    continue
                col_parts, reward = cp, int(a)
                break
            if col_parts is None:                 # 兜底：不走奖励，只走玩法一
                h2 = h3 = False
                reward = int(random.choice(config["distractor_pool"]))
                cp = self._compose_prize(win_amount, A_pool, 4) or [int(win_amount)]
                col_parts = sorted(cp, reverse=True)
        else:
            reward = int(random.choice(config["distractor_pool"]))
            col_parts = []

        idxs = random.sample(range(4), len(col_parts)) if col_parts else []
        slot = {ix: col_parts[k] for k, ix in enumerate(idxs)}
        members = []
        for i, (nm, col) in enumerate(self.LUMINA_MEMBERS):
            if i in slot:
                members.append({"name": nm, "color": col, "wins": 5, "prize": int(slot[i]), "hit": True})
            else:
                r = random.random(); acc = 0.0; w = 0
                for k, p in self.LUMINA_MISS_WINS:
                    acc += p
                    if r < acc:
                        w = k
                        break
                else:
                    w = self.LUMINA_MISS_WINS[-1][0]
                members.append({"name": nm, "color": col, "wins": int(w),
                                "prize": int(random.choice(config["distractor_pool"])), "hit": False})
        hit_members = [i for i in range(4) if members[i]["hit"]]
        non_hit = [i for i in range(4) if i not in hit_members]

        guess = random.choice(hit_members) if (h2 and hit_members) else (
            random.choice(non_hit) if non_hit else random.randrange(4))
        colors = self._lumina50_colors(collect=bool(h3))

        reward_n = int(h2) + int(h3)
        total = sum(m["prize"] for m in members if m["hit"]) + reward * reward_n
        if total != win_amount:
            logger.warning(f"[刮刮乐] LUMINA50结算不一致 win={win_amount} total={total}")
            win_amount = total
        return {
            "game": "lumina",
            "code": code,
            "face_value": face_value,
            "title": self.LUMINA_TITLE,
            "members": members,
            "l50": True,
            "guess": int(guess),              # 玩法二：猜的冠军（成员下标）
            "reward": reward,                 # 玩法二/三 共用奖励金额
            "guess_hit": bool(h2),            # 玩法二 命中
            "colors_hit": bool(h3),           # 玩法三 命中
            "reward_hit": bool(h2 or h3),
            "reward_n": int(reward_n),        # 0/1/2 —— 可叠加
            "colors": list(colors),
            "win_amount": win_amount,
            "hit_count": len(hit_members) + reward_n,
            "max_prize": config["max_prize"],
            "serial": self._next_scratch_serial(code),
        }

    def _generate_lumina_ticket(self, face_value: str = None, user_id: str = None, code: str = None) -> dict:
        """LUMINA大奖赛：4 位成员 × 5 阶段（预赛→决赛）
        每列从上到下都是「胜利↓」= 全胜 → 得该列 Prize；否则「淘汰×」。
        整张票拆奖，最多 4 份（4 位成员）。"""
        face_value = str(face_value or "10")
        code = (code or self.LUMINA_CODES.get(face_value, f"L{face_value}")).upper()
        config = self.TICKET_CONFIGS[face_value]
        amounts = [a for a, _ in config["win_pool"]]

        win_amount = self._draw_win_amount(face_value, user_id, code)

        is50 = str(face_value) == "50"
        is20 = str(face_value) == "20"
        _maxp = 5 if (is50 or is20) else 4   # L50/L20：4 列 + 奖励 1 份
        parts = []
        if win_amount > 0:
            parts = [win_amount]
            if (win_amount > min(amounts)
                    and random.randint(1, 100) <= int(getattr(self, "SCRATCH_SPLIT_CHANCE", 90))):
                combo = self._compose_prize(win_amount, amounts, _maxp)
                if combo:
                    parts = sorted(combo, reverse=True)
            if len(parts) > _maxp:
                parts = [win_amount]

        if is50:
            return self._lumina50_tail(face_value, code, config, amounts, win_amount, parts)
        if is20:
            return self._lumina20_tail(face_value, code, config, amounts, win_amount, parts)

        win_idx = random.sample(range(4), len(parts)) if parts else []
        # ① 全胜成员
        slot = {idx: parts[k] for k, idx in enumerate(win_idx)}
        members = []
        for i, (nm, col) in enumerate(self.LUMINA_MEMBERS):
            if i in slot:
                members.append({"name": nm, "color": col, "wins": 5,
                                "prize": int(slot[i]), "hit": True})
            else:
                # ② 未中奖列：按 LUMINA_MISS_WINS 抽赢几局
                r = random.random(); acc = 0.0; w = 0
                for k, p in self.LUMINA_MISS_WINS:   # 0~4 局 → 10/15/20/30/25%
                    acc += p
                    if r < acc:
                        w = k
                        break
                else:
                    w = self.LUMINA_MISS_WINS[-1][0]
                members.append({"name": nm, "color": col, "wins": int(w),
                                "prize": int(random.choice(config["distractor_pool"])), "hit": False})

        # 成员顺序固定：实乃理 → 遥 → 爱莉 → 雫（不 shuffle）
        total = sum(m["prize"] for m in members if m["hit"])
        if total != win_amount:
            logger.warning(f"[刮刮乐] LUMINA结算不一致 win={win_amount} total={total}")
            win_amount = total

        return {
            "game": "lumina",
            "code": code,
            "face_value": face_value,
            "title": self.LUMINA_TITLE,
            "members": members,
            "win_amount": win_amount,
            "hit_count": sum(1 for m in members if m["hit"]),
            "max_prize": config["max_prize"],
            "serial": self._next_scratch_serial(code),
        }

    @staticmethod
    def _compose_prize(target: int, denominations, max_parts: int = 3, want_parts: int = 0):
        """把 target 拆成若干「奖池内真实存在的金额」之和。
        want_parts > 0 时要求恰好这么多份，并优先选择「最大单格最小」的方案
        （避免出现 10000 这种一眼剧透的格子）。
        """
        denoms_all = sorted({d for d in denominations if 0 < d < target})
        if not denoms_all or target > denoms_all[-1] * max_parts:
            return None

        def search(denoms, exact):
            sols = []
            stop = [False]

            def dfs(remain, start_idx, k_left, path):
                if stop[0] or len(sols) >= 300:
                    return
                if remain == 0:
                    if len(path) >= 2:
                        sols.append(list(path))
                        if exact and len(path) == exact:
                            stop[0] = True
                    return
                if k_left == 0 or remain < 0:
                    return
                if remain < denoms[0] or remain > denoms[-1] * k_left:
                    return
                for i in range(start_idx, len(denoms)):
                    d = denoms[i]
                    if d > remain:
                        break
                    path.append(d)
                    dfs(remain - d, i, k_left - 1, path)
                    path.pop()
                    if stop[0]:
                        return

            dfs(target, 0, max_parts, [])
            return sols

        if want_parts:
            # 从最低档开始逐步放宽上限，取第一个能拆满的档位区间
            for limit in denoms_all:
                sub = [d for d in denoms_all if d <= limit]
                if len(sub) < 2 or target > sub[-1] * want_parts:
                    continue
                if target < sub[0] * want_parts:
                    continue
                sols = [s for s in search(sub, want_parts) if len(s) == want_parts]
                if sols:
                    best_max = min(max(s) for s in sols)
                    cand = [s for s in sols if max(s) == best_max]
                    return random.choice(cand)
            return None

        sols = search(denoms_all, 0)
        return random.choice(sols) if sols else None

    @staticmethod
    def _h_gradient(w: int, h: int, colors):
        """生成横向线性渐变图（colors 为 #rrggbb 列表，等分插值）"""
        stops = [[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in colors]
        n = max(1, len(stops) - 1)
        w, h = max(1, int(w)), max(1, int(h))
        g = Image.new("RGB", (w, h))
        for x in range(w):
            t = x / max(1, w - 1) * n
            i = min(int(t), n - 1)
            f = t - i
            c = tuple(int(stops[i][k] + (stops[i + 1][k] - stops[i][k]) * f) for k in range(3))
            g.paste(c, (x, 0, x + 1, h))
        return g

    def _draw_gradient_text(self, img, xy, text, font, colors):
        """渐变文字：渐变图层 + 文字蒙版套印。xy = (左边界, 垂直中线)"""
        d = ImageDraw.Draw(img)
        gw = int(d.textlength(text, font=font))
        gh = int(getattr(font, "size", 36) * 1.7)
        mask = Image.new("L", (gw + 8, gh), 0)
        ImageDraw.Draw(mask).text((4, gh // 2), text, font=font, fill=255, anchor="lm")
        grad = self._h_gradient(gw + 8, gh, colors)
        img.paste(grad, (int(xy[0]) - 4, int(xy[1] - gh // 2)), mask)

    def _load_fonts(self):
        """安全加载字体，返回 (title, sub, num, small)；返回 None 表示当前环境无法渲染字体。

        背景：LL_XTCAT_Bot.exe 是 PyInstaller 打包的，如果打包时漏了
        PIL._imagingft（FreeType 扩展），ImageFont.truetype() 会抛
        ImportError: cannot import name '_imagingft' from 'PIL'。
        这里做三级兜底：truetype → 手动预加载 _imagingft → 放弃（由上层降级为文本）。
        """
        path = self.SCRATCH_FONT_PATH
        if not os.path.exists(path):
            for cand in (
                "C:/Windows/Fonts/msyh.ttc",
                "C:/Windows/Fonts/msyhbd.ttc",
                "C:/Windows/Fonts/simhei.ttf",
                "C:/Windows/Fonts/simsun.ttc",
                "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            ):
                if os.path.exists(cand):
                    path = cand
                    break

        def _try():
            return (
                ImageFont.truetype(path, 36),
                ImageFont.truetype(path, 20),
                ImageFont.truetype(path, 28),
                ImageFont.truetype(path, 16),
            )

        try:
            return _try()
        except Exception as e:
            logger.warning(f"[刮刮乐] 字体加载失败({type(e).__name__}: {e})，尝试修复 _imagingft")

        # 兜底：手动把 _imagingft 扩展加载进进程，让 ImageFont 能拿到 FreeType 核心
        try:
            import glob
            import ctypes
            import importlib
            import PIL

            pil_dir = os.path.dirname(getattr(PIL, "__file__", "") or "")
            if pil_dir and os.path.isdir(pil_dir):
                if hasattr(os, "add_dll_directory"):
                    try:
                        os.add_dll_directory(pil_dir)
                    except Exception:
                        pass
                for pyd in glob.glob(os.path.join(pil_dir, "_imagingft*")):
                    try:
                        ctypes.WinDLL(pyd)
                    except Exception:
                        continue
            importlib.invalidate_caches()
            return _try()
        except Exception as e:
            logger.warning(f"[刮刮乐] _imagingft 修复失败: {e}")

        return None

    # ==================== 赶场（比时间）票面 ====================
    _GC_POS = [(190, 165, 50), (372, 140, 44), (470, 250, 46), (255, 320, 54), (410, 380, 44)]
    _GC_STD = (84, 425, 48)
    GANCHANG_SCALE = 1.5       # 设计稿 560×560 → 输出 840×840（与 2P 加宽版同理：不然发出来显得太小）

    @staticmethod
    def _gc_mm(m):
        m = int(m)
        return f"{m // 60:02d}:{m % 60:02d}"

    def _render_ganchang_image(self, ticket: dict) -> str:
        """赶场：方形钟表票面（按 GANCHANG_SCALE 等比放大输出）"""
        K = float(getattr(self, "GANCHANG_SCALE", 1.5) or 1.0)
        W = H = int(round(560 * K))
        img = Image.new("RGB", (W, H), getattr(self, "SCRATCH_BG_COLOR", "#1a1a1a"))

        # 底纹（与现行版同参数）
        try:
            bg_name = getattr(self, "SCRATCH_BG_IMAGE", "")
            bg_fp = os.path.join(self.img_dir, bg_name) if bg_name else ""
            if bg_fp and os.path.exists(bg_fp):
                if getattr(self, "_scratch_bg_cache", None) is None:
                    self._scratch_bg_cache = Image.open(bg_fp).convert("RGB")
                lay = self._scratch_bg_cache
                r = max(W / lay.width, H / lay.height)
                nw, nh = int(lay.width * r + 0.5), int(lay.height * r + 0.5)
                lay = lay.resize((nw, nh), Image.LANCZOS)
                l = (nw - W) // 2
                t = int((nh - H) * float(getattr(self, "SCRATCH_BG_ANCHOR", 0.3)))
                lay = lay.crop((l, t, l + W, t + H)).convert("RGBA")
                lay.putalpha(int(getattr(self, "SCRATCH_BG_ALPHA", 90)))
                img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
        except Exception as e:
            logger.warning(f"[刮刮乐] 赶场底纹失败（已忽略）: {e}")

        dr = ImageDraw.Draw(img)
        fp = getattr(self, "SCRATCH_FONT_PATH", "C:/Windows/Fonts/msyh.ttc")

        def kx(v):
            return int(round(v * K))

        def F(sz, bold=False):
            sz = max(6, int(round(sz * K)))
            if bold:
                try:
                    return ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", sz)
                except Exception:
                    pass
            try:
                return ImageFont.truetype(fp, sz)
            except Exception:
                return ImageFont.load_default()

        import math as _math

        def clock(cx, cy, r, tmin, ring, face, hand, hit=False, std=False):
            if hit:
                dr.ellipse([cx - r - kx(8), cy - r - kx(8), cx + r + kx(8), cy + r + kx(8)], fill="#ffffff")
            if std:
                dr.ellipse([cx - r - kx(4), cy - r - kx(4), cx + r + kx(4), cy + r + kx(4)],
                           outline="#ffffff", width=max(1, kx(3)))
            dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=face)
            dr.arc([cx - r, cy - r, cx + r, cy + r], start=0, end=360, fill=ring, width=max(1, kx(5)))
            for k in range(12):
                a = _math.radians(k * 30 - 90)
                r1, r2 = r * (0.84 if k % 3 else 0.78), r * 0.93
                dr.line([(cx + _math.cos(a) * r1, cy + _math.sin(a) * r1),
                         (cx + _math.cos(a) * r2, cy + _math.sin(a) * r2)],
                        fill=hand, width=max(1, kx(2 if k % 3 == 0 else 1)))
            hh, mi = int(tmin) // 60 % 12, int(tmin) % 60
            ah = _math.radians((hh + mi / 60) * 30 - 90)
            am = _math.radians(mi * 6 - 90)
            dr.line([(cx, cy), (cx + _math.cos(ah) * r * 0.46, cy + _math.sin(ah) * r * 0.46)],
                    fill=hand, width=max(1, kx(5)))
            dr.line([(cx, cy), (cx + _math.cos(am) * r * 0.76, cy + _math.sin(am) * r * 0.76)],
                    fill=hand, width=max(1, kx(3)))
            dr.ellipse([cx - kx(4), cy - kx(4), cx + kx(4), cy + kx(4)], fill=hand)

        def money(n):
            n = int(n)
            if n >= 10000:
                w = n / 10000
                return f"{int(w)}W P" if w == int(w) else f"{w:.1f}W P"
            return f"{n:,} P"

        entry = int(ticket.get("entry_time", 0))
        cells = list(ticket.get("my_times") or [])
        colors = getattr(self, "HIT_COLORS", ["#ffccaa", "#99ccff", "#ffaacc", "#99eedd"])

        dr.text((W // 2, kx(34)), ticket.get("title", "赶场！"), font=F(36, True), fill="#f5d08a", anchor="mm")
        dr.text((W // 2, kx(70)),
                f"面值 {ticket['face_value']}积分 · 最高奖 {int(ticket['max_prize']):,} P",
                font=F(14), fill="#a88c8c", anchor="mm")
        sn = ticket.get("serial")
        if sn is not None:
            _code = self._pad_code(ticket.get("code") or getattr(self, "GANCHANG_CODE", "G5"))
            dr.text((W - kx(20), kx(16)), f"{_code}-{int(sn):06d}",
                    font=F(12), fill="#d9d2c8", anchor="rm")
        dr.text((W // 2, kx(120)), "我的时间", font=F(18, True), fill="#a88c8c", anchor="mm")

        for i, cell in enumerate(cells):
            if i >= len(self._GC_POS):
                break
            cx, cy, r = [kx(v) for v in self._GC_POS[i]]
            ring = colors[i % len(colors)]
            tmin = int(cell.get("time", 0))
            amt = int(cell.get("amount", 0))
            hit = tmin < entry
            if hit:
                clock(cx, cy, r, tmin, ring, ring, "#2b1112", hit=True)
                tc, ac = "#ffe9a8", "#f5d08a"
            else:
                clock(cx, cy, r, tmin, ring, "#1a1c23", "#ffffff")
                tc, ac = "#ffffff", "#e56a6a"
            dr.text((cx, cy + r + kx(18)), self._gc_mm(tmin), font=F(18, True), fill=tc, anchor="mm")
            dr.text((cx, cy + r + kx(38)), money(amt), font=F(13), fill=ac, anchor="mm")

        sx, sy, sr = [kx(v) for v in self._GC_STD]
        dr.text((sx, sy - sr - kx(16)), "入场时间", font=F(16, True), fill="#a88c8c", anchor="mm")
        clock(sx, sy, sr, entry, "#88dd44", "#88dd44", "#12401a", std=True)
        dr.text((sx, sy + sr + kx(18)), self._gc_mm(entry), font=F(18, True), fill="#ffffff", anchor="mm")

        if int(ticket.get("win_amount", 0)) > 0:
            dr.text((W // 2, kx(504)), f"恭喜中奖！获得 {int(ticket['win_amount']):,} 积分",
                    font=F(20), fill="#f5d08a", anchor="mm")
        else:
            dr.text((W // 2, kx(504)), "很遗憾，未中奖", font=F(20), fill="#a88c8c", anchor="mm")
        dr.text((W // 2, kx(536)), "我的时间早于「入场时间」→ 得该格积分，兼中兼得",
                font=F(13), fill="#0a1a0a", anchor="mm")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        temp_path = os.path.join(out_dir, "temp_ganchang_result.png")
        img.save(temp_path, "PNG")
        return temp_path.replace("\\", "/")

    # ==================== 比大（C位争夺战）票面 ====================
    def _render_bida_image(self, ticket: dict) -> str:
        K = 1.5
        W = int(round(560 * K))
        rounds = list(ticket.get("rounds") or [])
        n = len(rounds) or 1
        compact = n > 5
        if not compact:
            y0, ch, gap, x1d, x2d = 104, 58, 8, 60, 500
            H0 = y0 + n * (ch + gap) + 60
        else:
            y0, ch, gx, gy, cw, x0 = 104, 56, 8, 8, 238, 34
            rows_n = (n + 1) // 2
            H0 = y0 + rows_n * (ch + gy) + 60
        H = int(round(H0 * K))

        img = Image.new("RGB", (W, H), getattr(self, "SCRATCH_BG_COLOR", "#1a1a1a"))
        try:
            bg_name = getattr(self, "SCRATCH_BG_IMAGE", "")
            bg_fp = os.path.join(self.img_dir, bg_name) if bg_name else ""
            if bg_fp and os.path.exists(bg_fp):
                if getattr(self, "_scratch_bg_cache", None) is None:
                    self._scratch_bg_cache = Image.open(bg_fp).convert("RGB")
                lay = self._scratch_bg_cache
                r = max(W / lay.width, H / lay.height)
                nw, nh = int(lay.width * r + 0.5), int(lay.height * r + 0.5)
                lay = lay.resize((nw, nh), Image.LANCZOS)
                l = (nw - W) // 2
                t0 = int((nh - H) * float(getattr(self, "SCRATCH_BG_ANCHOR", 0.3)))
                lay = lay.crop((l, t0, l + W, t0 + H)).convert("RGBA")
                lay.putalpha(int(getattr(self, "SCRATCH_BG_ALPHA", 90)))
                img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
        except Exception as e:
            logger.warning(f"[刮刮乐] 比大底纹失败（已忽略）: {e}")

        dr = ImageDraw.Draw(img)
        fp = getattr(self, "SCRATCH_FONT_PATH", "C:/Windows/Fonts/msyh.ttc")

        def kx(v):
            return int(round(v * K))

        def F(sz, bold=False):
            sz = max(6, int(round(sz * K)))
            if bold:
                try:
                    return ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", sz)
                except Exception:
                    pass
            try:
                return ImageFont.truetype(fp, sz)
            except Exception:
                return ImageFont.load_default()

        colors = getattr(self, "HIT_COLORS", ["#ffccaa", "#99ccff", "#ffaacc", "#99eedd"])
        OPP, AMT, STK = "#ff7b72", "#e56a6a", "#1a0d0e"
        sw = max(1, kx(2))

        def score(cx0, cy0, num, col, hit):
            dr.text((cx0, cy0), str(num), font=F(28 if not compact else 22, True), fill=col,
                    anchor="mm", stroke_width=sw, stroke_fill=("#ffffff" if hit else STK))

        dr.text((W // 2, kx(30)), ticket.get("title", "C位争夺战"), font=F(32, True), fill="#f5d08a", anchor="mm")
        dr.text((W // 2, kx(62)),
                f"面值 {ticket['face_value']}积分 · 最高奖 {int(ticket['max_prize']):,} P",
                font=F(13), fill="#a88c8c", anchor="mm")
        code = self._pad_code(ticket.get("code") or f"C{ticket.get('face_value')}")
        dr.text((W - kx(20), kx(14)), f"{code}-{int(ticket.get('serial') or 0):06d}",
                font=F(12), fill="#d9d2c8", anchor="rm")
        dr.text((W // 2, kx(84)), "左：我的得分（成员色）　·　右：对手得分（红）",
                font=F(11, True), fill="#8a7c7c", anchor="mm")

        for i, rd in enumerate(rounds):
            opp, me, amt = int(rd.get("opp", 0)), int(rd.get("me", 0)), int(rd.get("amt", 0))
            hit = me > opp
            col = colors[i % len(colors)]
            if not compact:
                x1, x2, yy = x1d, x2d, y0 + i * (ch + gap)
                cy = yy + ch / 2
            else:
                ri, ci = divmod(i, 2)
                x1 = x0 + ci * (cw + gx); x2 = x1 + cw
                yy = y0 + ri * (ch + gy)
                cy = yy + ch / 2
            if hit:
                dr.rounded_rectangle([kx(x1 - 3), kx(yy - 3), kx(x2 + 3), kx(yy + ch + 3)],
                                     radius=kx(11 if compact else 12), outline="#ffffff", width=max(1, kx(3)))
            else:
                dr.rounded_rectangle([kx(x1), kx(yy), kx(x2), kx(yy + ch)],
                                     radius=kx(9 if compact else 10), outline="#ffffff", width=max(1, kx(1)))
            if not compact:
                dr.text((kx(x1 + 14), kx(cy)), f"第 {i + 1} 轮", font=F(12, True), fill="#a88c8c", anchor="lm")
                score(kx(220), kx(cy), me, col, hit)
                dr.text((kx(280), kx(cy)), "VS", font=F(15, True), fill="#8a7c7c", anchor="mm")
                score(kx(330), kx(cy), opp, OPP, False)
                dr.text((kx(x2 - 16), kx(cy)), self._fmt_amt(amt), font=F(14), fill=AMT, anchor="rm")
            else:
                dr.text((kx(x1 + 10), kx(cy - 16)), f"第 {i + 1} 轮", font=F(10, True), fill="#a88c8c", anchor="lm")
                score(kx(x1 + 52), kx(cy + 6), me, col, hit)
                dr.text((kx(x1 + 94), kx(cy + 6)), "VS", font=F(11, True), fill="#8a7c7c", anchor="mm")
                score(kx(x1 + 142), kx(cy + 6), opp, OPP, False)
                dr.text((kx(x2 - 8), kx(cy + 6)), self._fmt_amt(amt), font=F(11), fill=AMT, anchor="rm")

        if not compact:
            ry0 = y0 + n * (ch + gap) + 12
        else:
            ry0 = y0 + rows_n * (ch + gy) + 12
        if int(ticket.get("win_amount", 0)) > 0:
            dr.text((W // 2, kx(ry0)), f"恭喜中奖！获得 {int(ticket['win_amount']):,} 积分",
                    font=F(20), fill="#f5d08a", anchor="mm")
        else:
            dr.text((W // 2, kx(ry0)), "很遗憾，未中奖", font=F(20), fill="#a88c8c", anchor="mm")
        dr.text((W // 2, kx(ry0 + 30)), "每一轮：我的得分 > 对手得分 → 得该轮积分，兼中兼得",
                font=F(13), fill="#0a1a0a", anchor="mm")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        temp_path = os.path.join(out_dir, "temp_bida_result.png")
        img.save(temp_path, "PNG")
        return temp_path.replace("\\", "/")

    # ==================== 十倍安可！（好运十倍派生）票面 ====================
    _ANCO_ROWS = [
        (2,   [(3, 'n'), (13, 'n'), (22, 'n'), (33, 'n'), (42, 'n'), (53, 'n'), (62, 'n'), (72, 'n'), (82, 'p')]),
        (12,  [(3, 'n'), (13, 'n'), (22, 'n'), (33, 'n'), (42, 'n'), (53, 'n'), (62, 'n'), (72, 'n'), (82, 'p')]),
        (22,  [(3, 'n'), (13, 'n'), (22, 'n'), (33, 'n'), (42, 'n'), (53, 'n'), (62, 'n'), (72, 'n'), (82, 'p')]),
        (31.5,[(8, 'n'), (18, 'n'), (28, 'n'), (38, 'n'), (48, 'n'), (58, 'n'), (67, 'n'), (77, 'p')]),
        (41,  [(13, 'n'), (23, 'n'), (33, 'n'), (43, 'n'), (52, 'n'), (62, 'n'), (72, 'p')]),
        (50.5,[(18, 'n'), (28, 'n'), (38, 'n'), (48, 'n'), (58, 'n'), (67, 'p')]),
        (61,  [(23, 'n'), (33, 'n'), (43, 'n'), (52, 'n'), (62, 'p')]),
        (70,  [(28, 'n'), (38, 'n'), (48, 'n'), (57, 'p')]),
        (80,  [(33, 'n'), (43, 'n'), (52, 'p')]),
        (90,  [(38, 'n'), (47, 'p')]),
    ]

    def _render_anco_image(self, ticket: dict) -> str:
        K = 1.5
        W = int(round(560 * K))
        H0 = 788
        H = int(round(H0 * K))
        AX, AY, AW, AH = 22, 104, 544, 600

        img = Image.new("RGB", (W, H), getattr(self, "SCRATCH_BG_COLOR", "#1a1a1a"))
        try:
            bg_name = getattr(self, "SCRATCH_BG_IMAGE", "")
            bg_fp = os.path.join(self.img_dir, bg_name) if bg_name else ""
            if bg_fp and os.path.exists(bg_fp):
                if getattr(self, "_scratch_bg_cache", None) is None:
                    self._scratch_bg_cache = Image.open(bg_fp).convert("RGB")
                lay = self._scratch_bg_cache
                r = max(W / lay.width, H / lay.height)
                nw, nh = int(lay.width * r + 0.5), int(lay.height * r + 0.5)
                lay = lay.resize((nw, nh), Image.LANCZOS)
                l = (nw - W) // 2
                t0 = int((nh - H) * float(getattr(self, "SCRATCH_BG_ANCHOR", 0.3)))
                lay = lay.crop((l, t0, l + W, t0 + H)).convert("RGBA")
                lay.putalpha(int(getattr(self, "SCRATCH_BG_ALPHA", 90)))
                img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
        except Exception as e:
            logger.warning(f"[刮刮乐] 十倍安可底纹失败（已忽略）: {e}")

        dr = ImageDraw.Draw(img)
        fp = getattr(self, "SCRATCH_FONT_PATH", "C:/Windows/Fonts/msyh.ttc")

        def kx(v):
            return int(round(v * K))

        def F(sz, bold=False):
            sz = max(6, int(round(sz * K)))
            if bold:
                try:
                    return ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", sz)
                except Exception:
                    pass
            try:
                return ImageFont.truetype(fp, sz)
            except Exception:
                return ImageFont.load_default()

        HITC, TENC, STK = "#f5d08a", "#88dd44", "#1a0d0e"
        sw = max(1, kx(2))

        dr.text((W // 2, kx(32)), ticket.get("title", "十倍安可！"), font=F(34, True), fill="#f5d08a", anchor="mm")
        dr.text((W // 2, kx(66)),
                f"面值 {ticket['face_value']}积分 · 最高奖 {int(ticket['max_prize']):,} P",
                font=F(13), fill="#a88c8c", anchor="mm")
        code = self._pad_code(ticket.get("code") or f"S{ticket.get('face_value')}")
        dr.text((W - kx(20), kx(14)), f"{code}-{int(ticket.get('serial') or 0):06d}",
                font=F(12), fill="#d9d2c8", anchor="rm")

        win_no = str(ticket.get("win", ""))
        rows = list(ticket.get("rows") or [])
        for i, (top, cells) in enumerate(self._ANCO_ROWS):
            if i >= len(rows):
                break
            rd = rows[i]
            nums = list(rd.get("nums") or [])
            yy = AY + top / 100.0 * AH
            hitN = win_no in nums
            hitT = "10" in nums
            ni = 0
            for left, kind in cells:
                xx = AX + left / 100.0 * AW
                if kind == 'n':
                    v = str(nums[ni]) if ni < len(nums) else "00"
                    ni += 1
                    if v == "10":
                        col, st = TENC, "#ffffff"
                    elif v == win_no:
                        col, st = HITC, "#ffffff"
                    else:
                        col, st = "#ffffff", STK
                    dr.text((kx(xx), kx(yy)), v, font=F(25, True), fill=col, anchor="mm",
                            stroke_width=sw, stroke_fill=st)
                else:
                    dr.text((kx(xx), kx(yy)), self._fmt_amt(rd.get("prize", 0)),
                            font=F(18, True), anchor="mm",
                            fill=("#f5d08a" if (hitN or hitT) else "#e56a6a"))

        wx = AX + 0.07 * AW
        wy = AY + 0.77 * AH
        dr.text((kx(wx), kx(wy - 38)), "中奖号码", font=F(13, True), fill="#a88c8c", anchor="mm")
        dr.text((kx(wx), kx(wy)), win_no, font=F(32, True), fill=TENC, anchor="mm")

        ry0 = AY + AH + 26
        if int(ticket.get("win_amount", 0)) > 0:
            dr.text((W // 2, kx(ry0)), f"恭喜中奖！获得 {int(ticket['win_amount']):,} 积分",
                    font=F(19), fill="#f5d08a", anchor="mm")
        else:
            dr.text((W // 2, kx(ry0)), "很遗憾，未中奖", font=F(19), fill="#a88c8c", anchor="mm")
        dr.text((W // 2, kx(ry0 + 26)), "命中中奖号码 → 得该行奖金；出现 10 → 该行奖金 ×10；兼中兼得",
                font=F(12), fill="#0a1a0a", anchor="mm")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        temp_path = os.path.join(out_dir, "temp_anco_result.png")
        img.save(temp_path, "PNG")
        return temp_path.replace("\\", "/")

    # ==================== LUMINA大奖赛 票面 ====================
    @staticmethod
    def _blend_hex(hexc, f, bg="#1f2430"):
        c = hexc.lstrip("#"); b = bg.lstrip("#")
        r = [int(int(c[i:i + 2], 16) * f + int(b[i:i + 2], 16) * (1 - f)) for i in (0, 2, 4)]
        return "#%02x%02x%02x" % tuple(r)

    def _render_lumina20_image(self, ticket: dict) -> str:
        """L20：玩法一(4 列) + 玩法二(猜冠军)"""
        K = 1.5

        def kx(v):
            return int(round(v * K))

        def F(sz, bold=False):
            sz = max(6, int(round(sz * K)))
            if bold:
                try:
                    return ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", sz)
                except Exception:
                    pass
            try:
                return ImageFont.truetype(getattr(self, "SCRATCH_FONT_PATH", "C:/Windows/Fonts/msyh.ttc"), sz)
            except Exception:
                return ImageFont.load_default()

        W0, H0 = 560, 614
        W, H = kx(W0), kx(H0)
        img = Image.new("RGB", (W, H), getattr(self, "SCRATCH_BG_COLOR", "#1a1a1a"))
        try:
            bg_fp = os.path.join(self.img_dir, getattr(self, "SCRATCH_BG_IMAGE", "")) \
                if getattr(self, "SCRATCH_BG_IMAGE", "") else ""
            if bg_fp and os.path.exists(bg_fp):
                if getattr(self, "_scratch_bg_cache", None) is None:
                    self._scratch_bg_cache = Image.open(bg_fp).convert("RGB")
                lay = self._scratch_bg_cache
                r = max(W / lay.width, H / lay.height)
                lay = lay.resize((int(lay.width * r + 0.5), int(lay.height * r + 0.5)), Image.LANCZOS)
                l = (lay.width - W) // 2
                t0 = int((lay.height - H) * float(getattr(self, "SCRATCH_BG_ANCHOR", 0.3)))
                lay = lay.crop((l, t0, l + W, t0 + H)).convert("RGBA")
                lay.putalpha(int(getattr(self, "SCRATCH_BG_ALPHA", 90)))
                img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
        except Exception as e:
            logger.warning(f"[刮刮乐] LUMINA20 底纹失败（已忽略）: {e}")
        dr = ImageDraw.Draw(img)

        dr.text((kx(W0 / 2), kx(30)), ticket.get("title", self.LUMINA_TITLE), font=F(32, True), fill="#f5d08a", anchor="mm")
        dr.text((kx(W0 / 2), kx(60)),
                f"面值 {ticket['face_value']}积分 · 最高奖 {int(ticket['max_prize']):,} P",
                font=F(13), fill="#a88c8c", anchor="mm")
        _code = self._pad_code(ticket.get("code") or "L20")
        dr.text((kx(W0 - 20), kx(14)), f"{_code}-{int(ticket.get('serial') or 0):06d}",
                font=F(12), fill="#d9d2c8", anchor="rm")

        mx, labw = 26, 62
        cw = (W0 - 2 * mx - labw - 3 * 8) / 4
        x0 = mx + labw
        ytop, nameh, ch, gap, prizh = 96, 34, 46, 4, 44
        yt = ytop + nameh
        yp = yt + 5 * (ch + gap) + 4
        ybot = yp + prizh

        dr.text((kx(mx), kx(84)), "玩法一", font=F(15, True), fill="#ece0e0", anchor="lm")

        members = ticket.get("members") or []
        for i in range(min(4, len(members))):
            m = members[i]
            col = m.get("color", "#ffffff"); win = bool(m.get("hit"))
            x = x0 + i * (cw + 8)
            dr.rounded_rectangle([kx(x), kx(ytop), kx(x + cw), kx(ybot)], radius=kx(14),
                                 outline=(col if win else "#8a8f9a"), width=max(2, kx(2 if win else 1.2)))
            dr.text((kx(x + cw / 2), kx(ytop + nameh / 2)), m.get("name", ""), font=F(14, True), fill=col, anchor="mm")
            dr.line([kx(x + 8), kx(ytop + nameh), kx(x + cw - 8), kx(ytop + nameh)],
                    fill=self._blend_hex(col, 0.35), width=max(1, kx(1)))
            w = int(m.get("wins", 0))
            for s in range(5):
                y = yt + s * (ch + gap)
                if s:
                    dr.line([kx(x + 10), kx(y - 2), kx(x + cw - 10), kx(y - 2)], fill="#333846", width=max(1, kx(0.8)))
                if s < w or win:
                    dr.text((kx(x + cw / 2), kx(y + ch / 2)), "胜利↓", font=F(17, True), fill=col, anchor="mm")
                elif s == w:
                    dr.text((kx(x + cw / 2), kx(y + ch / 2)), "淘汰×", font=F(17, True), fill="#e56a6a", anchor="mm")
                else:
                    dr.text((kx(x + cw / 2), kx(y + ch / 2)), "—", font=F(15), fill="#6a6f7a", anchor="mm")
            dr.line([kx(x + 8), kx(yp - 2), kx(x + cw - 8), kx(yp - 2)],
                    fill=self._blend_hex(col, 0.35), width=max(1, kx(1)))
            dr.text((kx(x + cw / 2), kx(yp + prizh / 2)), self._fmt_amt(m.get("prize", 0)),
                    font=F(17, True), fill=col, anchor="mm")
        for s, st in enumerate(self.LUMINA_STAGES):
            dr.text((kx(mx + labw - 8), kx(yt + s * (ch + gap) + ch / 2)), st, font=F(15, True), fill="#ece0e0", anchor="rm")
        dr.text((kx(mx + labw - 8), kx(yp + prizh / 2)), "Prize", font=F(15, True), fill="#ece0e0", anchor="rm")

        # ---- 玩法二（猜冠军）----
        dr.text((kx(mx), kx(452)), "玩法二", font=F(15, True), fill="#ece0e0", anchor="lm")
        yy, bh = 460, 44
        dr.text((kx(mx), kx(yy + bh / 2)), "我猜的冠军", font=F(15, True), fill="#ece0e0", anchor="lm")
        nx, nw = mx + 92, 104
        dr.rounded_rectangle([kx(nx), kx(yy), kx(nx + nw), kx(yy + bh)], radius=kx(9), outline="#ffffff", width=max(1, kx(1.2)))
        gi = int(ticket.get("guess", 0))
        gnm, gcol = self.LUMINA_MEMBERS[gi % 4] if 0 <= gi < 4 else ("?", "#ffffff")
        dr.text((kx(nx + nw / 2), kx(yy + bh / 2)), gnm, font=F(16, True), fill=gcol, anchor="mm")
        px = W0 - mx - 92
        dr.text((kx(px - 10), kx(yy + bh / 2)), "奖励", font=F(15, True), fill="#ece0e0", anchor="rm")
        dr.rounded_rectangle([kx(px), kx(yy), kx(px + 92), kx(yy + bh)], radius=kx(9),
                             outline=("#f5d08a" if ticket.get("reward_hit") else "#8a8f9a"), width=max(1, kx(1.4)))
        dr.text((kx(px + 46), kx(yy + bh / 2)), self._fmt_amt(ticket.get("reward", 0)),
                font=F(17, True), fill="#f5d08a", anchor="mm")

        ry = yy + bh + 22
        if int(ticket.get("win_amount", 0)) > 0:
            dr.text((kx(W0 / 2), kx(ry)), f"恭喜中奖！获得 {int(ticket['win_amount']):,} 积分",
                    font=F(19), fill="#f5d08a", anchor="mm")
        else:
            dr.text((kx(W0 / 2), kx(ry)), "很遗憾，未中奖", font=F(19), fill="#a88c8c", anchor="mm")
        dr.text((kx(W0 / 2), kx(ry + 26)),
                "玩法一：全胜得该列奖金 ｜ 玩法二：猜中冠军 → 得「奖励」",
                font=F(12), fill="#0a1a0a", anchor="mm")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        temp_path = os.path.join(out_dir, "temp_lumina20_result.png")
        img.save(temp_path, "PNG")
        return temp_path.replace("\\", "/")

    def _render_lumina50_image(self, ticket: dict) -> str:
        """L50：玩法一(4 列) + 玩法二(猜冠军) + 玩法三(集齐应援色)"""
        K = 1.5

        def kx(v):
            return int(round(v * K))

        def F(sz, bold=False):
            sz = max(6, int(round(sz * K)))
            if bold:
                try:
                    return ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", sz)
                except Exception:
                    pass
            try:
                return ImageFont.truetype(getattr(self, "SCRATCH_FONT_PATH", "C:/Windows/Fonts/msyh.ttc"), sz)
            except Exception:
                return ImageFont.load_default()

        def FH(sz):
            sz = max(6, int(round(sz * K)))
            for fp in ("C:/Windows/Fonts/yugothm.ttc", "C:/Windows/Fonts/seguisym.ttf",
                       "C:/Windows/Fonts/msgothic.ttc"):
                try:
                    return ImageFont.truetype(fp, sz)
                except Exception:
                    continue
            return F(sz)

        W0, H0 = 560, 742
        W, H = kx(W0), kx(H0)
        img = Image.new("RGB", (W, H), getattr(self, "SCRATCH_BG_COLOR", "#1a1a1a"))
        try:
            bg_fp = os.path.join(self.img_dir, getattr(self, "SCRATCH_BG_IMAGE", "")) \
                if getattr(self, "SCRATCH_BG_IMAGE", "") else ""
            if bg_fp and os.path.exists(bg_fp):
                if getattr(self, "_scratch_bg_cache", None) is None:
                    self._scratch_bg_cache = Image.open(bg_fp).convert("RGB")
                lay = self._scratch_bg_cache
                r = max(W / lay.width, H / lay.height)
                lay = lay.resize((int(lay.width * r + 0.5), int(lay.height * r + 0.5)), Image.LANCZOS)
                l = (lay.width - W) // 2
                t0 = int((lay.height - H) * float(getattr(self, "SCRATCH_BG_ANCHOR", 0.3)))
                lay = lay.crop((l, t0, l + W, t0 + H)).convert("RGBA")
                lay.putalpha(int(getattr(self, "SCRATCH_BG_ALPHA", 90)))
                img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
        except Exception as e:
            logger.warning(f"[刮刮乐] LUMINA50 底纹失败（已忽略）: {e}")
        dr = ImageDraw.Draw(img)

        dr.text((kx(W0 / 2), kx(30)), ticket.get("title", self.LUMINA_TITLE), font=F(32, True), fill="#f5d08a", anchor="mm")
        dr.text((kx(W0 / 2), kx(60)),
                f"面值 {ticket['face_value']}积分 · 最高奖 {int(ticket['max_prize']):,} P",
                font=F(13), fill="#a88c8c", anchor="mm")
        _code = self._pad_code(ticket.get("code") or "L50")
        dr.text((kx(W0 - 20), kx(14)), f"{_code}-{int(ticket.get('serial') or 0):06d}",
                font=F(12), fill="#d9d2c8", anchor="rm")

        mx, labw = 26, 62
        cw = (W0 - 2 * mx - labw - 3 * 8) / 4
        x0 = mx + labw
        ytop, nameh, ch, gap, prizh = 96, 34, 46, 4, 44
        yt = ytop + nameh
        yp = yt + 5 * (ch + gap) + 4
        ybot = yp + prizh

        dr.text((kx(mx), kx(84)), "玩法一", font=F(15, True), fill="#ece0e0", anchor="lm")

        members = ticket.get("members") or []
        for i in range(min(4, len(members))):
            m = members[i]
            col = m.get("color", "#ffffff"); win = bool(m.get("hit"))
            x = x0 + i * (cw + 8)
            dr.rounded_rectangle([kx(x), kx(ytop), kx(x + cw), kx(ybot)], radius=kx(14),
                                 outline=(col if win else "#8a8f9a"), width=max(2, kx(2 if win else 1.2)))
            dr.text((kx(x + cw / 2), kx(ytop + nameh / 2)), m.get("name", ""), font=F(14, True), fill=col, anchor="mm")
            dr.line([kx(x + 8), kx(ytop + nameh), kx(x + cw - 8), kx(ytop + nameh)],
                    fill=self._blend_hex(col, 0.35), width=max(1, kx(1)))
            w = int(m.get("wins", 0))
            for s in range(5):
                y = yt + s * (ch + gap)
                if s:
                    dr.line([kx(x + 10), kx(y - 2), kx(x + cw - 10), kx(y - 2)], fill="#333846", width=max(1, kx(0.8)))
                if s < w or win:
                    dr.text((kx(x + cw / 2), kx(y + ch / 2)), "胜利↓", font=F(17, True), fill=col, anchor="mm")
                elif s == w:
                    dr.text((kx(x + cw / 2), kx(y + ch / 2)), "淘汰×", font=F(17, True), fill="#e56a6a", anchor="mm")
                else:
                    dr.text((kx(x + cw / 2), kx(y + ch / 2)), "—", font=F(15), fill="#6a6f7a", anchor="mm")
            dr.line([kx(x + 8), kx(yp - 2), kx(x + cw - 8), kx(yp - 2)],
                    fill=self._blend_hex(col, 0.35), width=max(1, kx(1)))
            dr.text((kx(x + cw / 2), kx(yp + prizh / 2)), self._fmt_amt(m.get("prize", 0)),
                    font=F(17, True), fill=col, anchor="mm")
        for s, st in enumerate(self.LUMINA_STAGES):
            dr.text((kx(mx + labw - 8), kx(yt + s * (ch + gap) + ch / 2)), st, font=F(15, True), fill="#ece0e0", anchor="rm")
        dr.text((kx(mx + labw - 8), kx(yp + prizh / 2)), "Prize", font=F(15, True), fill="#ece0e0", anchor="rm")

        # ---- 玩法二 ----
        dr.text((kx(mx), kx(452)), "玩法二", font=F(15, True), fill="#ece0e0", anchor="lm")
        yy, bh = 460, 44
        dr.text((kx(mx), kx(yy + bh / 2)), "我猜的冠军", font=F(15, True), fill="#ece0e0", anchor="lm")
        nx, nw = mx + 92, 104        # 固定框宽（不跟名字长度走，避免剧透）
        dr.rounded_rectangle([kx(nx), kx(yy), kx(nx + nw), kx(yy + bh)], radius=kx(9), outline="#ffffff", width=max(1, kx(1.2)))
        gi = int(ticket.get("guess", 0))
        gnm, gcol = self.LUMINA_MEMBERS[gi % 4] if 0 <= gi < 4 else ("?", "#ffffff")
        dr.text((kx(nx + nw / 2), kx(yy + bh / 2)), gnm, font=F(16, True), fill=gcol, anchor="mm")
        px = W0 - mx - 92
        dr.text((kx(px - 10), kx(yy + bh / 2)), "奖励", font=F(15, True), fill="#ece0e0", anchor="rm")
        dr.rounded_rectangle([kx(px), kx(yy), kx(px + 92), kx(yy + bh)], radius=kx(9),
                             outline=("#f5d08a" if ticket.get("reward_hit") else "#8a8f9a"), width=max(1, kx(1.4)))
        dr.text((kx(px + 46), kx(yy + bh / 2)), self._fmt_amt(ticket.get("reward", 0)),
                font=F(17, True), fill="#f5d08a", anchor="mm")
        if int(ticket.get("reward_n", 0) or 0) == 2:
            dr.text((kx(px + 88), kx(yy + 9)), "×2", font=F(11, True), fill="#f5d08a", anchor="rm")

        # ---- 玩法三 ----
        dr.text((kx(mx), kx(522)), "玩法三", font=F(15, True), fill="#ece0e0", anchor="lm")
        gw = (W0 - 2 * mx - 3 * 8) / 4
        gh, gy, ggap = 46, 530, 6
        colors = ticket.get("colors") or []
        for i in range(8):
            r_, c_ = divmod(i, 4)
            x = mx + c_ * (gw + 8)
            y = gy + r_ * (gh + ggap)
            dr.rounded_rectangle([kx(x), kx(y), kx(x + gw), kx(y + gh)], radius=kx(9), outline="#ffffff", width=max(1, kx(1.2)))
            ci = int(colors[i]) if i < len(colors) else 0
            entxt, encol = self.LUMINA_L50_EN[ci % 4]
            dr.text((kx(x + gw / 2), kx(y + gh / 2)), entxt, font=FH(16), fill=encol, anchor="mm")

        ry = gy + 2 * (gh + ggap) + 16
        if int(ticket.get("win_amount", 0)) > 0:
            dr.text((kx(W0 / 2), kx(ry)), f"恭喜中奖！获得 {int(ticket['win_amount']):,} 积分",
                    font=F(19), fill="#f5d08a", anchor="mm")
        else:
            dr.text((kx(W0 / 2), kx(ry)), "很遗憾，未中奖", font=F(19), fill="#a88c8c", anchor="mm")
        dr.text((kx(W0 / 2), kx(ry + 26)),
                "玩法一：全胜得该列奖金 ｜ 玩法二猜中冠军 / 玩法三集齐四色 → 各得「奖励」（可叠加 ×2）",
                font=F(11), fill="#0a1a0a", anchor="mm")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        temp_path = os.path.join(out_dir, "temp_lumina50_result.png")
        img.save(temp_path, "PNG")
        return temp_path.replace("\\", "/")

    def _render_lumina_image(self, ticket: dict) -> str:
        if ticket.get("l50"):
            return self._render_lumina50_image(ticket)
        if ticket.get("l20"):
            return self._render_lumina20_image(ticket)
        K = 1.5

        def kx(v):
            return int(round(v * K))

        def F(sz, bold=False):
            sz = max(6, int(round(sz * K)))
            if bold:
                try:
                    return ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", sz)
                except Exception:
                    pass
            try:
                return ImageFont.truetype(getattr(self, "SCRATCH_FONT_PATH", "C:/Windows/Fonts/msyh.ttc"), sz)
            except Exception:
                return ImageFont.load_default()

        members = ticket.get("members") or []
        W0 = 560
        mx, labw = 26, 62
        cw = (W0 - 2 * mx - labw - 3 * 8) / 4
        x0 = mx + labw
        ytop = 96; nameh = 34; ch = 46; gap = 4; prizh = 44
        yt = ytop + nameh
        yp = yt + 5 * (ch + gap) + 4
        ybot = yp + prizh
        H0 = ybot + 110

        W, H = kx(W0), kx(H0)
        img = Image.new("RGB", (W, H), getattr(self, "SCRATCH_BG_COLOR", "#1a1a1a"))
        try:
            bg_fp = os.path.join(self.img_dir, getattr(self, "SCRATCH_BG_IMAGE", "")) \
                if getattr(self, "SCRATCH_BG_IMAGE", "") else ""
            if bg_fp and os.path.exists(bg_fp):
                if getattr(self, "_scratch_bg_cache", None) is None:
                    self._scratch_bg_cache = Image.open(bg_fp).convert("RGB")
                lay = self._scratch_bg_cache
                r = max(W / lay.width, H / lay.height)
                lay = lay.resize((int(lay.width * r + 0.5), int(lay.height * r + 0.5)), Image.LANCZOS)
                l = (lay.width - W) // 2
                t0 = int((lay.height - H) * float(getattr(self, "SCRATCH_BG_ANCHOR", 0.3)))
                lay = lay.crop((l, t0, l + W, t0 + H)).convert("RGBA")
                lay.putalpha(int(getattr(self, "SCRATCH_BG_ALPHA", 90)))
                img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
        except Exception as e:
            logger.warning(f"[刮刮乐] LUMINA 底纹失败（已忽略）: {e}")

        dr = ImageDraw.Draw(img)
        dr.text((kx(W0 / 2), kx(30)), ticket.get("title", "LUMINA大奖赛"), font=F(32, True), fill="#f5d08a", anchor="mm")
        dr.text((kx(W0 / 2), kx(60)),
                f"面值 {ticket['face_value']}积分 · 最高奖 {int(ticket['max_prize']):,} P",
                font=F(13), fill="#a88c8c", anchor="mm")
        _code = self._pad_code(ticket.get("code") or f"L{ticket.get('face_value')}")
        dr.text((kx(W0 - 20), kx(14)), f"{_code}-{int(ticket.get('serial') or 0):06d}",
                font=F(12), fill="#d9d2c8", anchor="rm")

        for i in range(min(4, len(members))):
            m = members[i]
            col = m.get("color", "#ffffff")
            win = bool(m.get("hit"))
            x = x0 + i * (cw + 8)
            bc = col if win else "#8a8f9a"
            dr.rounded_rectangle([kx(x), kx(ytop), kx(x + cw), kx(ybot)], radius=kx(14),
                                 outline=bc, width=max(2, kx(2 if win else 1.2)))
            dr.text((kx(x + cw / 2), kx(ytop + nameh / 2)), m.get("name", ""), font=F(14, True), fill=col, anchor="mm")
            dr.line([kx(x + 8), kx(ytop + nameh), kx(x + cw - 8), kx(ytop + nameh)],
                    fill=self._blend_hex(col, 0.35), width=max(1, kx(1)))
            w = int(m.get("wins", 0))
            for s in range(5):
                y = yt + s * (ch + gap)
                if s:
                    dr.line([kx(x + 10), kx(y - 2), kx(x + cw - 10), kx(y - 2)], fill="#333846", width=max(1, kx(0.8)))
                if s < w:
                    dr.text((kx(x + cw / 2), kx(y + ch / 2)), "胜利↓", font=F(17, True), fill=col, anchor="mm")
                elif s == w and not win:
                    dr.text((kx(x + cw / 2), kx(y + ch / 2)), "淘汰×", font=F(17, True), fill="#e56a6a", anchor="mm")
                elif win:
                    dr.text((kx(x + cw / 2), kx(y + ch / 2)), "胜利↓", font=F(17, True), fill=col, anchor="mm")
                else:
                    dr.text((kx(x + cw / 2), kx(y + ch / 2)), "—", font=F(15), fill="#6a6f7a", anchor="mm")
            dr.line([kx(x + 8), kx(yp - 2), kx(x + cw - 8), kx(yp - 2)],
                    fill=self._blend_hex(col, 0.35), width=max(1, kx(1)))
            dr.text((kx(x + cw / 2), kx(yp + prizh / 2)), self._fmt_amt(m.get("prize", 0)),
                    font=F(17, True), fill=col, anchor="mm")

        for s, st in enumerate(self.LUMINA_STAGES):
            y = yt + s * (ch + gap) + ch / 2
            dr.text((kx(mx + labw - 8), kx(y)), st, font=F(15, True), fill="#ece0e0", anchor="rm")
        dr.text((kx(mx + labw - 8), kx(yp + prizh / 2)), "Prize", font=F(15, True), fill="#ece0e0", anchor="rm")

        ry = ybot + 22
        if int(ticket.get("win_amount", 0)) > 0:
            dr.text((kx(W0 / 2), kx(ry)), f"恭喜中奖！获得 {int(ticket['win_amount']):,} 积分",
                    font=F(19), fill="#f5d08a", anchor="mm")
        else:
            dr.text((kx(W0 / 2), kx(ry)), "很遗憾，未中奖", font=F(19), fill="#a88c8c", anchor="mm")
        dr.text((kx(W0 / 2), kx(ry + 26)), "每列从上到下都是「胜利↓」= 全胜，得该列奖金",
                font=F(12), fill="#0a1a0a", anchor="mm")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        temp_path = os.path.join(out_dir, "temp_lumina_result.png")
        img.save(temp_path, "PNG")
        return temp_path.replace("\\", "/")

    # ==================== 双倍心动！（喜相逢派生）票面 ====================
    def _xi_icon(self, name, size, line=False):
        base = Path(self.data_dir) / ("xi_icons_line" if line else "xi_icons")
        fp = base / f"{name}.png"
        try:
            im = Image.open(fp).convert("RGBA")
        except Exception:
            return None
        return im.resize((size, size), Image.LANCZOS)

    def _render_xi_image(self, ticket: dict) -> str:
        K = 1.5

        def kx(v):
            return int(round(v * K))

        def F(sz, bold=False):
            sz = max(6, int(round(sz * K)))
            if bold:
                try:
                    return ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", sz)
                except Exception:
                    pass
            try:
                return ImageFont.truetype(getattr(self, "SCRATCH_FONT_PATH", "C:/Windows/Fonts/msyh.ttc"), sz)
            except Exception:
                return ImageFont.load_default()

        W0 = 560
        is50 = str(ticket.get("face_value")) == "50"
        rows, cols = ticket.get("grid") or (5, 2)
        cells = ticket.get("cells") or []
        area1 = ticket.get("area1")

        if not is50:
            mx, gap = 30, 12
            cw = (W0 - 2 * mx - (cols - 1) * gap) / cols
            ch = 104 if cols <= 2 else 96
            gy, y0 = 10, 104
            H0 = y0 + rows * (ch + gy) + 74
        else:
            mx = 26
            cw = (W0 - 2 * mx - 4 * 8) / 5
            ch1, ch2, g = 52, 66, 6
            y1 = 100
            y2 = y1 + 26 + ch1 + 30
            H0 = y2 + 26 + 10 * (ch2 + g) + 70

        W, H = kx(W0), kx(H0)
        img = Image.new("RGB", (W, H), getattr(self, "SCRATCH_BG_COLOR", "#1a1a1a"))
        try:
            bg_name = getattr(self, "SCRATCH_BG_IMAGE", "")
            bg_fp = os.path.join(self.img_dir, bg_name) if bg_name else ""
            if bg_fp and os.path.exists(bg_fp):
                if getattr(self, "_scratch_bg_cache", None) is None:
                    self._scratch_bg_cache = Image.open(bg_fp).convert("RGB")
                lay = self._scratch_bg_cache
                r = max(W / lay.width, H / lay.height)
                lay = lay.resize((int(lay.width * r + 0.5), int(lay.height * r + 0.5)), Image.LANCZOS)
                l = (lay.width - W) // 2
                t0 = int((lay.height - H) * float(getattr(self, "SCRATCH_BG_ANCHOR", 0.3)))
                lay = lay.crop((l, t0, l + W, t0 + H)).convert("RGBA")
                lay.putalpha(int(getattr(self, "SCRATCH_BG_ALPHA", 90)))
                img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
        except Exception as e:
            logger.warning(f"[刮刮乐] 双倍心动底纹失败（已忽略）: {e}")

        dr = ImageDraw.Draw(img)
        dr.text((kx(W0 / 2), kx(32)), ticket.get("title", "双倍心动！"), font=F(34, True), fill="#f5d08a", anchor="mm")
        dr.text((kx(W0 / 2), kx(64)),
                f"面值 {ticket['face_value']}积分 · 最高奖 {int(ticket['max_prize']):,} P",
                font=F(13), fill="#a88c8c", anchor="mm")
        _code = self._pad_code(ticket.get("code") or f"X{ticket.get('face_value')}")
        dr.text((kx(W0 - 20), kx(14)), f"{_code}-{int(ticket.get('serial') or 0):06d}",
                font=F(12), fill="#d9d2c8", anchor="rm")

        if not is50:
            icon_sz = kx(58)
            for i, c in enumerate(cells[: rows * cols]):
                r_, c_ = divmod(i, cols)
                x = mx + c_ * (cw + gap)
                y = y0 + r_ * (ch + gy)
                dr.rounded_rectangle([kx(x), kx(y), kx(x + cw), kx(y + ch)],
                                     radius=kx(10), outline="#ffffff", width=max(1, kx(1.5)))
                hit = c["icon"] in self.XI_WIN_ICONS
                ic = self._xi_icon(c["icon"], icon_sz, line=not hit)
                if ic is not None:
                    img.paste(ic, (kx(x + cw / 2) - icon_sz // 2, kx(y + 8)), ic)
                dr.text((kx(x + cw / 2), kx(y + 86)), self._fmt_amt(c["amt"]), font=F(18, True),
                        fill=("#f5d08a" if hit else "#e56a6a"), anchor="mm")
            ry = y0 + rows * (ch + gy) + 12
        else:
            # 玩法一
            dr.text((kx(mx), kx(y1 - 12)), "玩法一", font=F(15, True), fill="#c9b3b3", anchor="lm")
            for i, a in enumerate((area1 or [])[:5]):
                x = mx + i * (cw + 8)
                y = y1 + 16
                dr.rounded_rectangle([kx(x), kx(y), kx(x + cw), kx(y + ch1)],
                                     radius=kx(8), outline="#ffffff", width=max(1, kx(1.2)))
                if "amt" in a:
                    txt, col = self._fmt_amt(a["amt"]), "#f5d08a"
                else:
                    txt, col = a.get("word", ""), "#cfd6e4"
                dr.text((kx(x + cw / 2), kx(y + ch1 / 2)), txt, font=F(19, True), fill=col, anchor="mm")

            # 玩法二
            dr.text((kx(mx), kx(y2 - 12)), "玩法二", font=F(15, True), fill="#c9b3b3", anchor="lm")
            icon_sz = kx(38)
            for i, c in enumerate(cells[:50]):
                r_, c_ = divmod(i, 5)
                x = mx + c_ * (cw + 8)
                y = y2 + 16 + r_ * (ch2 + g)
                dr.rounded_rectangle([kx(x), kx(y), kx(x + cw), kx(y + ch2)],
                                     radius=kx(7), outline="#ffffff", width=max(1, kx(1)))
                hit = c["icon"] in self.XI_WIN_ICONS
                ic = self._xi_icon(c["icon"], icon_sz, line=not hit)
                if ic is not None:
                    img.paste(ic, (kx(x + cw / 2) - icon_sz // 2, kx(y + 4)), ic)
                dr.text((kx(x + cw / 2), kx(y + 54)), self._fmt_amt(c["amt"]), font=F(14, True),
                        fill=("#f5d08a" if hit else "#e56a6a"), anchor="mm")
            ry = y2 + 16 + 10 * (ch2 + g) + 6

        if int(ticket.get("win_amount", 0)) > 0:
            dr.text((kx(W0 / 2), kx(ry)), f"恭喜中奖！获得 {int(ticket['win_amount']):,} 积分",
                    font=F(19), fill="#f5d08a", anchor="mm")
        else:
            dr.text((kx(W0 / 2), kx(ry)), "很遗憾，未中奖", font=F(19), fill="#a88c8c", anchor="mm")
        dr.text((kx(W0 / 2), kx(ry + 26)),
                "彩色心 = 得该格奖金；双心 = 该格奖金 ×2；兼中兼得",
                font=F(12), fill="#0a1a0a", anchor="mm")

        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        temp_path = os.path.join(out_dir, "temp_xi_result.png")
        img.save(temp_path, "PNG")
        return temp_path.replace("\\", "/")

    def _render_scratch_image(self, ticket: dict) -> str:
        _g = ticket.get("game")
        if _g == "ganchang":
            return self._render_ganchang_image(ticket)
        if _g == "bida":
            return self._render_bida_image(ticket)
        if _g == "anco":
            return self._render_anco_image(ticket)
        if _g == "xi":
            return self._render_xi_image(ticket)
        if _g == "lumina":
            return self._render_lumina_image(ticket)
        fonts = self._load_fonts()
        if fonts is None:
            raise RuntimeError("当前运行环境缺少 PIL._imagingft，无法渲染中文字体")
        font_title, font_sub, font_num, font_small = fonts

        # ---- 按布局计算画布与格子尺寸 ----
        grid_rows, grid_cols = ticket.get("grid", (5, 2))

        # 只有 2P（2 列 3 行）用加宽版画布，其余保持原尺寸
        if grid_cols <= 2 and grid_rows <= 3:
            W = 560
            g_margin = 44
            g_gap = 12
            g_box_h = 88
        else:
            W = 500
            g_margin = 40
            g_gap = 10 if grid_cols <= 3 else 8
            g_box_h = 62 if grid_rows <= 5 else 54
        g_box_w = (W - g_margin * 2 - (grid_cols - 1) * g_gap) // grid_cols
        H = 280 + grid_rows * (g_box_h + g_gap) + 120

        img = Image.new("RGB", (W, H), color=getattr(self, "SCRATCH_BG_COLOR", "#2b1112"))

        # ---- 底纹：优先单张背景图等比裁切铺满，回退到 4 张角色图 2x2 ----
        try:
            bg_name = getattr(self, "SCRATCH_BG_IMAGE", "")
            bg_fp = os.path.join(self.img_dir, bg_name) if bg_name else ""
            if bg_fp and os.path.exists(bg_fp):
                if getattr(self, "_scratch_bg_cache", None) is None:
                    self._scratch_bg_cache = Image.open(bg_fp).convert("RGB")
                lay = self._scratch_bg_cache
                _r = max(W / lay.width, H / lay.height)
                _nw, _nh = int(lay.width * _r + 0.5), int(lay.height * _r + 0.5)
                lay = lay.resize((_nw, _nh), Image.LANCZOS)
                _l = (_nw - W) // 2
                _t = int((_nh - H) * float(getattr(self, "SCRATCH_BG_ANCHOR", 0.3)))
                lay = lay.crop((_l, _t, _l + W, _t + H)).convert("RGBA")
                lay.putalpha(int(getattr(self, "SCRATCH_BG_ALPHA", 90)))
                img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
            else:
                # 回退：4 张角色图 2x2 铺底
                if not hasattr(self, "_bg_char_cache"):
                    self._bg_char_cache = {}
                layers = []
                for name in getattr(self, "SCRATCH_BG_CHARS", []):
                    fp = os.path.join(self.img_dir, name)
                    if not os.path.exists(fp):
                        continue
                    if name not in self._bg_char_cache:
                        self._bg_char_cache[name] = Image.open(fp).convert("RGBA")
                    layers.append(self._bg_char_cache[name])
                if layers:
                    rgba = img.convert("RGBA")
                    cell_w, cell_h = W // 2, H // 2
                    for i, im in enumerate(layers[:4]):
                        th = int(cell_h * 0.94)
                        tw = max(1, int(th * im.size[0] / im.size[1]))
                        small = im.resize((tw, th), Image.LANCZOS)
                        small.putalpha(getattr(self, "SCRATCH_BG_ALPHA", 40))
                        x = (i % 2) * cell_w + (cell_w - tw) // 2
                        y = (i // 2) * cell_h + (cell_h - th) // 2
                        rgba.alpha_composite(small, (x, y))
                    img = rgba.convert("RGB")
        except Exception as e:
            logger.warning(f"[刮刮乐] 底纹贴图失败（已忽略）: {e}")

        draw = ImageDraw.Draw(img)
        cell_fill = getattr(self, "SCRATCH_CELL_FILL", "#1a1c23")
        t_stroke = int(getattr(self, "SCRATCH_TEXT_STROKE", 0) or 0)
        t_stroke_fill = "#1a0d0e"

        # ---- 标题：英文部分走 4 色渐变、中文部分单色（金色） ----
        title_text = ticket.get("title", "刮 刮 乐")
        m = re.match(r"^([\x00-\x7F]+)(.*)$", title_text)          # 拆出「英文前缀」和「中文后缀」
        en_part, cn_part = (m.group(1), m.group(2)) if m else ("", title_text)

        def _load_en(size):
            try:
                return ImageFont.truetype(self.SCRATCH_FONT_TITLE_EN, size)
            except Exception:
                return font_title

        en_size = 38                       # 英文略大，视觉重量才和中文平衡
        cn_size = getattr(font_title, "size", 36)
        f_en, f_cn = _load_en(en_size), font_title
        for _ in range(10):                # 超宽时逐级缩字号（正常文案不会触发）
            tw = ((draw.textlength(en_part, font=f_en) if en_part else 0)
                  + (draw.textlength(cn_part, font=f_cn) if cn_part else 0))
            if tw <= W - 80 or en_size <= 22:
                break
            en_size -= 2
            cn_size -= 2
            f_en = _load_en(en_size)
            try:
                f_cn = ImageFont.truetype(self.SCRATCH_FONT_PATH, cn_size)
            except Exception:
                f_cn = font_title

        w_en = draw.textlength(en_part, font=f_en) if en_part else 0
        w_cn = draw.textlength(cn_part, font=f_cn) if cn_part else 0
        x_title = (W - (w_en + w_cn)) / 2

        if en_part:
            self._draw_gradient_text(img, (x_title, 40), en_part, f_en, self.HIT_COLORS)
        if cn_part:
            draw.text((x_title + w_en, 40), cn_part, font=f_cn, fill="#f5d08a", anchor="lm")
        max_str = f"{ticket['max_prize']:,}"
        draw.text((W // 2, 80), f"面值 {ticket['face_value']}积分 · 最高奖 {max_str} P",
                  font=font_small, fill="#a88c8c", anchor="mm")

        # ⭐ 命中号码：我的号码里与中奖号码相同的那些（正常只有 1 个，兼容多个）
        win_set = set(ticket["winning_numbers"])
        hit_set = {item["number"] for item in ticket["my_numbers"] if item["number"] in win_set}

        # ---- 中奖号码区：4 格从左到右各取一个颜色；命中的那格额外加白色描边 ----
        draw.rounded_rectangle([30, 110, W - 30, 214], radius=10, fill=cell_fill)
        draw.text((W // 2, 134), "中奖号码", font=font_sub, fill="#a88c8c", anchor="mm")

        wn = list(ticket["winning_numbers"])
        cell_w, cell_gap, cell_h = 90, 12, 48
        total_w = len(wn) * cell_w + (len(wn) - 1) * cell_gap
        sx = (W - total_w) // 2
        for i, n in enumerate(wn):
            x1 = sx + i * (cell_w + cell_gap)
            y1 = 156
            x2, y2 = x1 + cell_w, y1 + cell_h
            # 颜色按「位置」取，不按号码值：第 1 个中奖号=第 1 色，第 2 个=第 2 色……
            cell_color = self.HIT_COLORS[i % len(self.HIT_COLORS)]
            if n in hit_set:
                draw.rounded_rectangle([x1 - 3, y1 - 3, x2 + 3, y2 + 3], radius=12, fill="#ffffff")
            draw.rounded_rectangle([x1, y1, x2, y2], radius=8, fill=cell_color)
            draw.text(((x1 + x2) // 2, (y1 + y2) // 2), f"{n:02d}",
                      font=font_num, fill="#2b1112", anchor="mm")

        # ---- 我的号码区：按面值布局动态排布，命中的格子金色高亮 ----
        draw.text((W // 2, 250), "我的号码", font=font_sub, fill="#a88c8c", anchor="mm")
        start_y = 280

        # 窄格子（≥5 列）改为上下两行：号码在上、金额在下，避免左右挤成一团
        two_line = grid_cols >= 5
        _cfg = self.TICKET_CONFIGS.get(str(ticket.get("face_value", "")), {})
        _cf = _cfg.get("cell_font")
        if _cf:
            f_cell_num = ImageFont.truetype(self.SCRATCH_FONT_PATH, int(_cf[0]))
            f_cell_amt = ImageFont.truetype(self.SCRATCH_FONT_PATH, int(_cf[1]))
        elif two_line:
            f_cell_num = ImageFont.truetype(self.SCRATCH_FONT_PATH, 20)
            f_cell_amt = ImageFont.truetype(self.SCRATCH_FONT_PATH, 13)
        else:
            f_cell_num = ImageFont.truetype(self.SCRATCH_FONT_PATH, 24 if grid_cols <= 3 else 19)
            f_cell_amt = ImageFont.truetype(self.SCRATCH_FONT_PATH, 18 if grid_cols <= 3 else 12)
        pad_x = 18 if g_box_w >= 120 else 9

        for i, item in enumerate(ticket["my_numbers"]):
            row, col = i // grid_cols, i % grid_cols
            x1 = g_margin + col * (g_box_w + g_gap)
            y1 = start_y + row * (g_box_h + g_gap)
            x2, y2 = x1 + g_box_w, y1 + g_box_h
            mid_x, mid_y = x1 + g_box_w // 2, y1 + g_box_h // 2
            amt_txt = self._fmt_amt(item["amount"])
            is_hit = item["number"] in hit_set

            if is_hit:
                hit_color = self.HIT_COLORS[wn.index(item["number"]) % len(self.HIT_COLORS)]
                draw.rounded_rectangle([x1 - 3, y1 - 3, x2 + 3, y2 + 3], radius=12, fill="#ffffff")
                draw.rounded_rectangle([x1, y1, x2, y2], radius=9, fill=hit_color)
                num_fill, amt_fill = "#2b1112", "#8a1f1f"
            else:
                draw.rounded_rectangle([x1, y1, x2, y2], radius=8, fill=cell_fill)
                num_fill, amt_fill = "#ffffff", "#e56a6a"

            sw, sf = (0, None) if is_hit else (1 if two_line else t_stroke, t_stroke_fill)
            _sp = item.get("special")

            if _sp == "clover":
                try:
                    f_emoji = ImageFont.truetype(
                        getattr(self, "SCRATCH_FONT_EMOJI", "C:/Windows/Fonts/seguiemj.ttf"),
                        int(g_box_h * 0.42))
                except Exception:
                    f_emoji = f_cell_num
                if two_line:
                    draw.text((mid_x, y1 + int(g_box_h * 0.34)), "🍀",
                              font=f_emoji, fill="#88dd44", anchor="mm")
                    draw.text((mid_x, y1 + int(g_box_h * 0.76)), amt_txt,
                              font=f_cell_amt, fill=amt_fill, anchor="mm")
                else:
                    draw.text((x1 + pad_x, mid_y), "🍀",
                              font=f_emoji, fill="#88dd44", anchor="lm")
                    draw.text((x2 - pad_x, mid_y), amt_txt,
                              font=f_cell_amt, fill=amt_fill, anchor="rm")
            elif _sp == "mmj":
                # MMJ! 格：标记 + 自己那份金额（规则是「拿走全场之和」）
                try:
                    f_mmj = ImageFont.truetype(self.SCRATCH_FONT_PATH,
                                               17 if two_line else 20)
                except Exception:
                    f_mmj = f_cell_num
                if two_line:
                    draw.text((mid_x, y1 + int(g_box_h * 0.34)), "MMJ!",
                              font=f_mmj, fill="#88dd44", anchor="mm")
                    draw.text((mid_x, y1 + int(g_box_h * 0.76)), amt_txt,
                              font=f_cell_amt, fill=amt_fill, anchor="mm")
                else:
                    draw.text((x1 + pad_x, mid_y), "MMJ!",
                              font=f_mmj, fill="#88dd44", anchor="lm")
                    draw.text((x2 - pad_x, mid_y), amt_txt,
                              font=f_cell_amt, fill=amt_fill, anchor="rm")
            elif two_line:
                draw.text((mid_x, y1 + int(g_box_h * 0.32)), f"{item['number']:02d}",
                          font=f_cell_num, fill=num_fill, anchor="mm",
                          stroke_width=sw, stroke_fill=sf)
                draw.text((mid_x, y1 + int(g_box_h * 0.74)), amt_txt,
                          font=f_cell_amt, fill=amt_fill, anchor="mm",
                          stroke_width=sw, stroke_fill=sf)
            else:
                draw.text((x1 + pad_x, mid_y), f"{item['number']:02d}",
                          font=f_cell_num, fill=num_fill, anchor="lm",
                          stroke_width=sw, stroke_fill=sf)
                draw.text((x2 - pad_x, mid_y), amt_txt,
                          font=f_cell_amt, fill=amt_fill, anchor="rm",
                          stroke_width=sw, stroke_fill=sf)

        result_y = start_y + grid_rows * (g_box_h + g_gap) + 26
        if ticket["win_amount"] > 0:
            # 注意：msyh.ttc 没有 emoji 字形，图里不要放 emoji（会变成豆腐块），emoji 留给文字消息
            res_text = f"恭喜中奖！获得 {ticket['win_amount']:,} 积分"
            res_color = "#f5d08a"
        else:
            res_text = "很遗憾，未中奖"
            res_color = "#a88c8c"

        draw.text((W // 2, result_y), res_text, font=font_sub, fill=res_color, anchor="mm")
        draw.text((W // 2, result_y + 40), "玩法：号码相同即中该格积分，兼中兼得。",
                  font=font_small, fill="#0a1a0a", anchor="mm")
        draw.text((W // 2, result_y + 60), "四叶草 = 该格积分 ×5；MMJ! = 全部格子积分之和。",
                  font=font_small, fill="#0a1a0a", anchor="mm")

        # 票号：顶部右侧，J002-000100 这种格式
        _sn = ticket.get("serial")
        if _sn is not None:
            try:
                f_sn = ImageFont.truetype(self.SCRATCH_FONT_PATH, 13)
            except Exception:
                f_sn = font_small
            _code = self._pad_code(ticket.get("code") or f"J{int(ticket['face_value'])}")
            draw.text((W - 22, 24), f"{_code}-{int(_sn):06d}",
                      font=f_sn, fill="#d9d2c8", anchor="rm")

        # 存到 data_dir，避免插件目录只读/加密发行后写不进去
        out_dir = str(getattr(self, "data_dir", "") or os.path.dirname(__file__))
        os.makedirs(out_dir, exist_ok=True)
        temp_path = os.path.join(out_dir, "temp_scratch_result.png")
        img.save(temp_path, "PNG")
        return temp_path.replace("\\", "/")

    @on_message(message_type="group", keywords=["销量统计"])
    async def scratch_sales(self, event: MessageEvent):
        """销量统计：各面值累计发行量"""
        msg = (event.raw_message or "").strip() if hasattr(event, "raw_message") else str(event.message).strip()
        if msg != "销量统计":
            return
        m = self.signin_data.get("scratch_serial") or {}
        start = int(getattr(self, "SCRATCH_SERIAL_START", 100)) - 1
        parts, total, total_p = [], 0, 0
        for code, (game_, fv) in self.SCRATCH_CODES.items():
            n = max(0, int(m.get(code, start)) - start)
            total += n
            total_p += n * int(fv)
            parts.append(f"{code} {n:,}")
        await self._reply(
            event.group_id,
            " 销量统计\n" + "\n".join(parts)
            + f"\n合计 {total:,} 张 · {total_p:,}P",
            at=event.user_id)

    @on_message(message_type="group", keywords=["刮刮乐", "A", "B", "a", "b"])
    async def play_scratch_card(self, event: MessageEvent):
        msg = (event.raw_message or "").strip() if hasattr(event, "raw_message") else str(event.message).strip()

        # ---- 纯「A」/「B」：只在该用户有未选票时响应，否则完全静默 ----
        if msg.upper() in ("A", "B") and len(msg) == 1:
            import time as _t
            _key = (str(event.group_id), str(event.user_id))
            _p = getattr(self, "_scratch_pending", {}).get(_key)
            if not _p:
                return                                     # 没有待选票，不响应
            _timeout = int(getattr(self, "SCRATCH_ASK_TIMEOUT", 60))
            if _t.time() - _p["ts"] > _timeout:
                return                                     # 已超时，交给 janitor
            _mode = "pic" if msg.upper() == "A" else "html"
            try:
                await self._do_scratch(event, _p["face"], mode=_mode,
                                       game=_p.get("game", "match"),
                                       code=_p.get("code"))
            except Exception:
                logger.exception("[刮刮乐] 选 A/B 处理失败")
            return

        # ==================== 编号制：刮刮乐 <编号> [a|b] [xN] ====================
        codes = " / ".join(self.SCRATCH_CODES.keys())
        usage = (" 用法：刮刮乐 <编号> [a | b]　例：刮刮乐 S10 / 刮刮乐 S10 b\n"
                 f" 完整编号表：菜单 刮刮乐\n"
                  " a = 图片版 · b = 交互版（b xN 连抽，最多 10 张）")

        if msg == "刮刮乐":
            await self._reply(event.group_id, usage, at=event.user_id)
            return

        m = re.fullmatch(
            r"刮刮乐\s*([JGCSXL]\d+)\s*([ABab]|图|图片|刮|交互)?(?:\s*[xX×]\s*(\d+|∞|无限|inf(?:inite)?))?",
            msg, re.I)
        if not m:
            if msg.startswith("刮刮乐"):
                await self._reply(event.group_id, usage, at=event.user_id)
            return

        code = m.group(1).upper()
        if code not in self.SCRATCH_CODES:
            _letter = code[0]
            _same = [c for c in self.SCRATCH_CODES if c.startswith(_letter)]
            if _same:                      # 只提示该玩法的编号（例：L2 → L10 / L20 / L50）
                _gname = self.CODE_LETTER_NAME.get(_letter, _letter)
                await self._reply(
                    event.group_id,
                    f" 没有 {code} 这个编号哦～\n {_gname} 的编号：{' / '.join(_same)}\n" + usage,
                    at=event.user_id)
            else:
                await self._reply(
                    event.group_id,
                    f" 没有 {code} 这个编号哦～\n 编号：{codes}\n" + usage, at=event.user_id)
            return
        game, face_value = self.SCRATCH_CODES[code]

        raw_mode = (m.group(2) or "").upper()
        mode = None                      # None = 还没选，先询问
        if raw_mode in ("A", "图", "图片"):
            mode = "pic"
        elif raw_mode in ("B", "刮", "交互"):
            mode = "html"

        _raw_cnt = (m.group(3) or "1")
        _infinite = _raw_cnt.lower() in ("∞", "无限", "inf", "infinite")
        if _infinite:
            # 仅管理员：无限连抽（不扣分、不返分，每张重新生成）
            if str(event.user_id) != str(self.ADMIN_QQ):
                await self._reply(event.group_id, " 只有管理员可以使用无限连抽哦～", at=event.user_id)
                return
            mode = "html"
            count = 1
            try:
                await self._do_scratch(event, face_value, mode="html", count=1,
                                       game=game, code=code, infinite=True)
            except Exception:
                logger.exception("[刮刮乐] 无限连抽异常")
                await self._reply(event.group_id, " 无限连抽出错了～", at=event.user_id)
            return

        count = int(_raw_cnt)
        _maxn = int(getattr(self, "SCRATCH_MAX_BATCH", 10))
        if count < 1 or count > _maxn:
            await self._reply(event.group_id, f" 连抽张数必须在 1~{_maxn} 之间", at=event.user_id)
            return
        if count > 1 and mode != "html":
            await self._reply(
                event.group_id,
                f" 连抽只在交互版（b）可用～\n写法：刮刮乐 {code} b x{count}",
                at=event.user_id)
            return
        try:
            await self._do_scratch(event, face_value, mode=mode, count=count,
                                   game=game, code=code)
        except Exception:
            logger.exception("[刮刮乐] 未捕获异常")
            await self._reply(event.group_id, f" 刮刮乐开奖出错，本次不扣积分，请稍后再试～", at=event.user_id)

    def _scratch_gen(self, game: str):
        """按玩法选生成器"""
        if game == "ganchang":
            return self._generate_ganchang_ticket
        if game == "bida":
            return self._generate_bida_ticket
        if game == "anco":
            return self._generate_anco_ticket
        if game == "xi":
            return self._generate_xi_ticket
        if game == "lumina":
            return self._generate_lumina_ticket
        return self._generate_scratch_ticket

    async def _do_scratch(self, event: MessageEvent, face_value: str, mode=None, count=1,
                          game: str = "match", code: str = None, infinite: bool = False):
        """mode=None 先询问展示方式；"pic" 发图片；"html" 发可刮网页。"""
        import time
        if not code:
            for k, v in self.SCRATCH_CODES.items():
                if v == (game, str(face_value)):
                    code = k
                    break
        config = self.TICKET_CONFIGS[face_value]
        user_id = str(event.user_id)
        group_id = str(event.group_id)
        key = (group_id, user_id)

        # ---- ⓪ 管理员无限连抽：不扣分、不返分、不写数据；每张都重新生成 ----
        if infinite:
            try:
                _gen = self._scratch_gen(game)
                # 生成期间临时冻结 scratch_serial（不涨销量统计），生成完原样恢复
                snap = json.dumps(self.signin_data.get("scratch_serial") or {}, ensure_ascii=False)
                try:
                    batch = [_gen(face_value, user_id, code=code)]      # 首张；之后由前端 JS 现生成
                finally:
                    self.signin_data["scratch_serial"] = json.loads(snap)
                for tk in batch:
                    tk["infinite"] = True
                    tk["unit"] = 0
                    tk["balance_in"] = 0
                    tk["balance_after"] = 0
                inf = {"on": True, "code": code, "game": game, "face": str(face_value),
                       "cfg": self._scratch_inf_cfg()}
                await self._reply(
                    event.group_id,
                    f" 👑 [管理员]「{batch[0].get('title', '刮刮乐')}」无限试刮（真随机）\n"
                    f"不扣积分、不返积分、不计销量～\n"
                    f"「再来一张」= 当场重新生成一张新票（不需要联网）",
                    at=user_id)
                await self._send_scratch_html(event, batch, inf=inf)
            except Exception:
                logger.exception("[刮刮乐] 无限连抽生成失败")
                await self._reply(event.group_id, " 无限连抽生成失败～", at=user_id)
            return

        # ---- ① 若已有待选票且面值一致，直接复用（不再扣分）----
        pending = self._scratch_pending.get(key)
        timeout = int(getattr(self, "SCRATCH_ASK_TIMEOUT", 60))
        fresh = bool(pending and pending.get("face") == face_value
                     and pending.get("game", "match") == game
                     and (pending.get("code") or code) == code
                     and (time.time() - pending["ts"]) <= timeout)
        if fresh:
            self._scratch_pending.pop(key, None)
        elif pending and (time.time() - pending["ts"]) > timeout:
            # 超时的旧票直接丢弃（janitor 也会补发图片，这里不重复处理）
            self._scratch_pending.pop(key, None)
            pending = None

        def _ask_text(t, fc, cst):
            return (
                f" 购买「{t.get('title', '刮刮乐')}」成功！扣除 {cst}P\n"
                f"请选择展示方式（{timeout} 秒内有效）：\n"
                f"  A. 图片版 —— 直接看结果\n"
                f"  B. 交互版 —— 自己动手刮开\n"
                f"直接回复「A」或「B」即可\n"
                f"想连抽可回「Bx5」一次买 5 张（最多 10 张）\n"
                f"不回复则 {timeout} 秒后自动发送 A（图片版）"
            )

        if fresh:
            ticket = pending["ticket"]
            img_path = pending.get("img_path")
            scratch_dev = pending.get("dev", 0)
            cost = pending.get("cost", 0)
            total_cost = cost          # 复用待选票时不重新计费，保持变量可用
            user_data = self.get_user_data(user_id)

            # 已有待选票、但这次又只发了面值：刷新计时并重新询问，不直接发送
            if mode is None and getattr(self, "SCRATCH_ASK_MODE", True):
                pending["ts"] = time.time()
                self._scratch_pending[key] = pending
                await self._reply(event.group_id, _ask_text(ticket, face_value, cost), at=user_id)
                return
        else:
            # ---- ② 全新购买：CD / 积分 → 出票 → 结算 ----
            now_ts = time.time()
            cd_until = self._group_scratch_cd.get(group_id, 0)
            if now_ts < cd_until:
                wait_s = int(cd_until - now_ts) + 1
                await self._reply(event.group_id, f" 本群刮刮乐正在冷却中，请等待 {wait_s} 秒后再试哦~", at=user_id)
                return

            user_data = self.get_user_data(user_id)
            unit = config["cost"]
            total_cost = unit * max(1, count)
            if user_data.get("total_points", 0) < total_cost:
                await self._reply(
                    event.group_id,
                    f" 积分不足！「{config.get('title', '刮刮乐')}」×{count} 需要 {total_cost} 积分，"
                    f"你当前只有 {user_data.get('total_points', 0)} 积分。",
                    at=user_id,
                )
                return

            # ---- 连抽：一次生成 N 张，逐张累进结算 ----
            if count > 1 and mode == "html":
                _gen = self._scratch_gen(game)
                batch = [_gen(face_value, user_id, code=code) for _ in range(count)]
                running = int(user_data.get("total_points", 0))      # 购买前余额
                user_data["total_points"] -= total_cost
                batch_dev = 0
                win_sum = 0
                for tk in batch:
                    running -= unit                                   # 扣本张
                    tk["balance_in"] = running                        # 进入这张时的余额（已扣本张）
                    tk["unit"] = unit                                 # 本张花费，供前端提示
                    if tk["win_amount"] > 0:
                        running += tk["win_amount"]                   # 加本张奖金
                        user_data["total_points"] += tk["win_amount"]
                        batch_dev += self.add_ep(user_data, tk["win_amount"], "scratch")
                        win_sum += tk["win_amount"]
                    tk["balance_after"] = running                     # 这张结算后的余额
                self.save_data()
                self._group_scratch_cd[group_id] = now_ts + self.SCRATCH_CD

                win_cnt = sum(1 for tk in batch if tk["win_amount"] > 0)
                await self._reply(
                    event.group_id,
                    f" 请求成功！已购买「{batch[0].get('title', '刮刮乐')}」×{count} 张\n"
                    f"用浏览器（如Via Edge）打开文件，逐张刮开查看～\n"
                    f"（标题旁会显示「第 N/{count} 张 · 余额」）",
                    at=user_id)
                await self._send_scratch_html(event, batch)
                return

            ticket = self._scratch_gen(game)(face_value, user_id, code=code)
            ticket["unit"] = unit
            img_path = None
            try:
                img_path = self._render_scratch_image(ticket)
            except Exception as e:
                logger.warning(f"[刮刮乐] 出图失败，降级为纯文本: {type(e).__name__}: {e}")

            user_data["total_points"] -= total_cost
            ticket["balance_in"] = int(user_data["total_points"])      # 扣掉本张后的余额
            scratch_dev = 0
            if ticket["win_amount"] > 0:
                user_data["total_points"] += ticket["win_amount"]
                scratch_dev = self.add_ep(user_data, ticket["win_amount"], "scratch")   # ×1.0
            ticket["balance_after"] = int(user_data["total_points"])
            self.save_data()
            self._group_scratch_cd[group_id] = now_ts + self.SCRATCH_CD

            # ---- ③ 还没选：先询问 ----
            if mode is None and getattr(self, "SCRATCH_ASK_MODE", True):
                self._scratch_pending[key] = {
                    "ticket": ticket, "img_path": img_path, "dev": scratch_dev,
                    "cost": total_cost, "face": face_value, "game": game,
                    "code": code, "ts": now_ts,
                }
                await self._reply(event.group_id, _ask_text(ticket, face_value, total_cost), at=user_id)
                return

        # ---- ④ 已确定要发：先发文本，再补图或网页 ----
        if mode == "html":
            # 交互版不主动报余额：避免玩家从余额变动推断结果
            text_reply = (
                f" 请求成功！已购买「{ticket.get('title', '刮刮乐')}」\n"
                f"用浏览器（如Via Edge）打开文件刮开查看～\n"
                f"（想一次买多张：刮刮乐 {code} b x5，最多 10 张）"
            )
        else:
            if ticket["win_amount"] > 0:
                result_line = f"🎉 恭喜中奖！获得 {ticket['win_amount']:,}P / {scratch_dev:,}Dev"
            else:
                result_line = "😭 很遗憾，未中奖"
            text_reply = (
                f" 购买「{ticket.get('title', '刮刮乐')}」成功！扣除 {total_cost}P\n"
                f"{result_line}\n"
                f"当前积分余额：{user_data['total_points']}P"
            )
        await self._reply(event.group_id, text_reply, at=user_id)

        if mode == "html":
            await self._send_scratch_html(event, ticket)
        elif img_path:
            try:
                await self._send_local_image(event.group_id, img_path)
            except Exception as e:
                logger.warning(f"[刮刮乐] 发图失败（文本已送达）: {type(e).__name__}: {e}")

    async def _send_scratch_html(self, event, ticket, inf=None):
        """生成可交互的刮开网页并作为文件发送。ticket 可以是单张，也可以是连抽的 list。"""
        batch = ticket if isinstance(ticket, list) else [ticket]
        first = batch[0]
        try:
            fp = self._build_scratch_html(batch, inf=inf)
        except Exception as e:
            logger.warning(f"[刮刮乐] 网页生成失败，降级发图: {type(e).__name__}: {e}")
            return
        group_id = event.group_id
        # 文件名 = 票面标题（清洗 Windows 非法字符）
        _title = str(first.get("title") or f"刮刮乐{first['face_value']}P")
        if len(batch) > 1:
            _title += f"x{len(batch)}"
        name = re.sub(r'[\\/:*?"<>|]', "_", _title).strip() + ".html"

        logger.warning(f"[刮刮乐] 发送网页 file={fp} size={os.path.getsize(fp)}B")

        def _failed(resp):
            """只有「明确报错」才算失败。
            实测 upload_group_file 成功时可能返回 {}，若当作失败会导致重复发送。"""
            if not isinstance(resp, dict):
                return False                      # None 等 → 无法判断，按成功处理
            rc = resp.get("retcode")
            if isinstance(rc, int) and rc != 0:
                return True                       # 明确的错误码（如 -402 配额满）
            if resp.get("status") in ("failed", "error"):
                return True
            return False                          # {} 或正常结构 → 视为成功

        # 只走一条通道，避免重复发送
        try:
            r = await self.bot.api.upload_group_file(group_id, fp, name=name)
            logger.warning(f"[刮刮乐] 群文件上传返回: {r}")
            if not _failed(r):
                return
            logger.warning(f"[刮刮乐] 群文件上传明确失败: {r}")
        except Exception as e:
            logger.warning(f"[刮刮乐] 群文件上传异常: {type(e).__name__}: {e}")

        # 都失败则降级发图片，并把临时网页删掉
        try:
            img = self._render_scratch_image(first)
            await self._send_local_image(group_id, img)
            await self.bot.api.send_group_msg(
                group_id, "（交互版发送失败，已改为图片版）")
        except Exception:
            pass
        try:
            os.remove(fp)
        except Exception:
            pass

    def _scratch_inf_cfg(self) -> dict:
        """无限模式：把生成器需要的常量打包给前端 JS（scratch_inf_gen.js）"""
        pool = {}
        for fv, c in self.TICKET_CONFIGS.items():
            pool[str(fv)] = {
                "win": [[int(a), float(p)] for a, p in c["win_pool"]],
                "dist": list(c.get("distractor_pool") or []),
                "max": int(c.get("max_prize", 0)),
                "title": str(c.get("title", "")),
                "grid": list(c.get("grid", (5, 2))),
                "numPool": int(c.get("pool", 30)),
            }
        try:
            icons = sorted(p.stem for p in (Path(self.data_dir) / "xi_icons_line").glob("*.png"))
        except Exception:
            icons = []
        return {
            "split": int(getattr(self, "SCRATCH_SPLIT_CHANCE", 90)),
            "cloverRatio": int(getattr(self, "SCRATCH_CLOVER_RATIO", 5)),
            "cloverChance": int(getattr(self, "SCRATCH_CLOVER_CHANCE", 100)),
            "mmjChance": int(getattr(self, "SCRATCH_MMJ_CHANCE", 100)),
            "pool": pool,
            "ganchang": {"cells": int(getattr(self, "GANCHANG_CELLS", 5)),
                         "stdLo": int(self.GANCHANG_STD_RANGE[0]),
                         "stdHi": int(self.GANCHANG_STD_RANGE[1]),
                         "early": int(self.GANCHANG_MIN_EARLY),
                         "late": int(self.GANCHANG_MAX_LATE),
                         "title": getattr(self, "GANCHANG_TITLE", "赶场！")},
            "bida": {"rounds": {str(k): int(v) for k, v in self.BIDA_ROUNDS.items()},
                     "title": getattr(self, "BIDA_TITLE", "C位争夺战")},
            "anco": {"rows": list(self.ANCO_ROW_COUNTS), "numMax": int(self.ANCO_NUM_MAX),
                     "ten": self.ANCO_TEN, "title": getattr(self, "ANCO_TITLE", "十倍安可！")},
            "xi": {"grid": {str(k): list(v) for k, v in self.XI_GRID.items()},
                   "words": list(self.XI_WORDS), "area1": int(self.XI_AREA1_N),
                   "title": self.XI_TITLE, "icons": icons},
            "lumina": {"members": [list(m) for m in self.LUMINA_MEMBERS],
                       "miss": [[int(k), float(p)] for k, p in self.LUMINA_MISS_WINS],
                       "title": self.LUMINA_TITLE},
        }

    def _scratch_ui_ticket(self, tk) -> dict:
        """把内部 ticket dict 转成给 HTML 的 JSON 结构（_build_scratch_html / 无限模式共用）"""
        game = str(tk.get("game", "match") or "match")
        _base = {
            "face": int(tk["face_value"]),
            "title": tk.get("title", "刮刮乐"),
            "maxPrize": tk.get("max_prize", 0),
            "total": tk.get("win_amount", 0),
            "hitCount": tk.get("hit_count", 0),
            "balance": int(tk.get("balance_after", 0)),
            "balanceIn": int(tk.get("balance_in", 0)),
            "cost": int(tk.get("unit", 0)),
            "serial": int(tk.get("serial", 0) or 0),
            "code": self._pad_code(tk.get("code", "")),
            "inf": bool(tk.get("infinite", False)),
        }
        if game == "ganchang":
            _base.update({
                "entry": int(tk.get("entry_time", 0)),
                "cells": [{"t": int(c["time"]), "amt": int(c["amount"])}
                          for c in (tk.get("my_times") or [])],
            })
        elif game == "bida":
            _base.update({
                "rounds": [{"opp": int(r["opp"]), "me": int(r["me"]), "amt": int(r["amt"])}
                           for r in (tk.get("rounds") or [])],
            })
        elif game == "anco":
            _base.update({
                "win": str(tk.get("win", "")),
                "rows": [{"prize": int(r["prize"]), "nums": list(r["nums"])}
                         for r in (tk.get("rows") or [])],
            })
        elif game == "lumina":
            _base.update({
                "members": [{"name": m.get("name", ""), "color": m.get("color", "#ffffff"),
                             "wins": int(m.get("wins", 0)), "prize": int(m.get("prize", 0)),
                             "hit": bool(m.get("hit"))}
                            for m in (tk.get("members") or [])],
            })
            if tk.get("l50") or tk.get("l20"):
                _base.update({
                    "l50": bool(tk.get("l50")),
                    "l20": bool(tk.get("l20")),
                    "guess": int(tk.get("guess", 0)),
                    "reward": int(tk.get("reward", 0)),
                    "rewardHit": bool(tk.get("reward_hit")),
                    "guessHit": bool(tk.get("guess_hit")),
                    "colorsHit": bool(tk.get("colors_hit")),
                    "rewardN": int(tk.get("reward_n", 0) or 0),
                    "colors": list(tk.get("colors") or []),
                })
        elif game == "xi":
            _rr, _cc = tk.get("grid", (5, 2))
            _base.update({
                "rows": _rr, "cols": _cc,
                "cells": [{"i": c["icon"], "a": int(c["amt"])}
                          for c in (tk.get("cells") or [])],
                "area1": ([{"amt": int(x["amt"])} if "amt" in x else {"word": x.get("word", "")}
                           for x in (tk.get("area1") or [])]
                          if tk.get("area1") is not None else None),
            })
        else:
            _r, _c = tk.get("grid", (5, 2))
            _base.update({
                "cols": _c,
                "rows": _r,
                "winNumbers": tk.get("winning_numbers") or [],
                "cells": [{"n": c["number"], "amt": c["amount"], "sp": c.get("special")}
                          for c in tk.get("my_numbers", [])],
            })
        return _base

    def _build_scratch_html(self, tickets, inf=None):
        """把票数据注入 HTML 模板，返回生成的文件路径。tickets 可以是单张 dict 或 list
        inf: 无限模式信息 {token, api}（管理员无限连抽）"""
        import json as _json
        import json
        batch = tickets if isinstance(tickets, list) else [tickets]
        ticket = batch[0]
        game = ticket.get("game", "match")
        tpl_name = {"ganchang": "scratch_ganchang.html",
                    "bida": "scratch_bida.html",
                    "anco": "scratch_anco.html",
                    "xi": "scratch_xi.html",
                    "lumina": "scratch_lumina.html"}.get(game, "scratch_template.html")
        cands = []
        pd = getattr(self, "plugin_dir", None)
        if pd:
            cands.append(os.path.join(str(pd), "ui", tpl_name))
        cands.append(os.path.join(str(self.data_dir).replace("\\data", ""), "ui", tpl_name))
        cands.append(os.path.join(str(self.data_dir), "ui", tpl_name))
        tpl_fp = next((p for p in cands if os.path.exists(p)), None)
        if not tpl_fp:
            raise FileNotFoundError(f"{tpl_name} 缺失")
        tpl = open(tpl_fp, encoding="utf-8").read()

        all_data = [self._scratch_ui_ticket(tk) for tk in batch]
        html = tpl.replace("__TICKETS_JSON__", json.dumps(all_data, ensure_ascii=False))
        html = html.replace("__INF_JSON__", _json.dumps(inf, ensure_ascii=False) if inf else "null")
        if inf:
            try:                      # 无限模式：注入前端票生成器（scratch_inf_gen.js）
                gj = Path(self.plugin_dir) / "ui" / "scratch_inf_gen.js"
                if gj.exists():
                    html = html.replace("/*__INF_GEN__*/", gj.read_text(encoding="utf-8"))
            except Exception:
                logger.exception("[刮刮乐] 无限模式 JS 生成器注入失败")
        html = html.replace("/*__INF_GEN__*/", "")
        if game == "xi":                       # 双倍心动：内嵌 52/53 个小图标（data URL）
            try:
                import base64 as _b64
                icons = {}
                for nm in ("heart_star", "heart2_star", "coat_sparkle4"):
                    fp = Path(self.data_dir) / "xi_icons" / f"{nm}.png"
                    if fp.exists():
                        icons[nm] = "data:image/png;base64," + _b64.b64encode(fp.read_bytes()).decode()
                ld = Path(self.data_dir) / "xi_icons_line"
                if ld.exists():
                    for fp in ld.glob("*.png"):
                        icons[fp.stem] = "data:image/png;base64," + _b64.b64encode(fp.read_bytes()).decode()
                html = html.replace("__XI_ICONS__", json.dumps(icons, ensure_ascii=False))
            except Exception:
                logger.exception("[刮刮乐] 双倍心动图标内嵌失败")
        html = html.replace("__XI_ICONS__", "{}")

        # 内嵌压缩后的背景图，保证离线可用
        try:
            import base64, io
            bg_name = getattr(self, "SCRATCH_BG_IMAGE", "")
            bg_fp = os.path.join(self.img_dir, bg_name) if bg_name else ""
            if bg_fp and os.path.exists(bg_fp):
                if getattr(self, "_scratch_bg_b64", None) is None:
                    from PIL import Image as _Img
                    im = _Img.open(bg_fp).convert("RGB")
                    if im.width > 500:
                        im = im.resize((500, int(im.height * 500 / im.width)), _Img.LANCZOS)
                    buf = io.BytesIO()
                    im.save(buf, "JPEG", quality=78, optimize=True)
                    self._scratch_bg_b64 = base64.b64encode(buf.getvalue()).decode()
                html = html.replace("__BG_BASE64__", self._scratch_bg_b64)
        except Exception as e:
            logger.warning(f"[刮刮乐] 背景图内嵌失败: {type(e).__name__}: {e}")
        html = html.replace("__BG_BASE64__", "")

        token = f"{int(time.time())}_{random.randint(1000, 9999)}"
        fp = os.path.join(str(self.data_dir), f"scratch_{token}.html")
        with open(fp, "w", encoding="utf-8") as f:
            f.write(html)
        return fp

    async def _scratch_inf_loop(self):
        """无限模式服务：读 data/scratch_inf_req.json → 现生成一张票 → 写 data/scratch_inf_res.json"""
        req_fp = os.path.join(str(self.data_dir), "scratch_inf_req.json")
        res_fp = os.path.join(str(self.data_dir), "scratch_inf_res.json")
        while True:
            await asyncio.sleep(0.3)
            try:
                if getattr(self, "_retired", False):
                    return
                if not os.path.exists(req_fp):
                    continue
                try:
                    with open(req_fp, encoding="utf-8") as f:
                        req = json.load(f) or {}
                except Exception:
                    continue
                try:
                    os.remove(req_fp)
                except Exception:
                    pass
                tok = str(req.get("token", ""))
                spec = (getattr(self, "_inf_tokens", {}) or {}).get(tok)
                if not spec:
                    continue
                snap = json.dumps(self.signin_data.get("scratch_serial") or {}, ensure_ascii=False)
                try:
                    tk = self._scratch_gen(spec["game"])(spec["face"], spec.get("uid"), code=spec["code"])
                finally:
                    self.signin_data["scratch_serial"] = json.loads(snap)
                tk["infinite"] = True
                tk["unit"] = 0
                tk["balance_in"] = 0
                tk["balance_after"] = 0
                ui = self._scratch_ui_ticket(tk)
                ui["inf"] = True
                with open(res_fp, "w", encoding="utf-8") as f:
                    json.dump({"seq": req.get("seq"), "ts": time.time(), "ticket": ui}, f, ensure_ascii=False)
            except Exception:
                logger.exception("[刮刮乐] 无限模式生成失败")

    async def _scratch_ask_janitor(self):
        """超时未选择展示方式的票，自动补发图片版"""
        import time
        while True:
            await asyncio.sleep(10)
            try:
                timeout = int(getattr(self, "SCRATCH_ASK_TIMEOUT", 60))
                now = time.time()
                for key, p in list(self._scratch_pending.items()):
                    if now - p["ts"] <= timeout:
                        continue
                    self._scratch_pending.pop(key, None)
                    gid = key[0]
                    img = p.get("img_path")
                    if not img:
                        try:
                            img = self._render_scratch_image(p["ticket"])
                        except Exception:
                            continue
                    try:
                        await self.bot.api.send_group_msg(
                            gid, f"[CQ:at,qq={key[1]}] 超时未选择，已自动发送图片版")
                        await self._send_local_image(gid, img)
                    except Exception as e:
                        logger.warning(f"[刮刮乐] 超时补发失败: {type(e).__name__}: {e}")
                # 清理超过 10 分钟的临时网页
                try:
                    for f in os.listdir(str(self.data_dir)):
                        if f.startswith("scratch_") and f.endswith(".html"):
                            fp = os.path.join(str(self.data_dir), f)
                            if now - os.path.getmtime(fp) > 600:
                                os.remove(fp)
                except Exception:
                    pass
            except Exception:
                logger.exception("[刮刮乐] 待选票巡逻异常")

    # ======================================================

    # ==================== 🎲 福彩 3D ====================
    def _get_lottery3d(self):
        """取 3D 期数据，缺失时自动初始化"""
        key = getattr(self, "LOTTERY3D_KEY", "lottery3d")
        d = self.signin_data.get(key)
        if not isinstance(d, dict) or not d:
            d = {
                "period": 1,
                "period_year": datetime.now().year,
                "is_open": False,
                "digits": [],
                "bets": {},
                "history": [],
                "last_auto_draw": "",
            }
            self.signin_data[key] = d
        d.setdefault("bets", {})
        d.setdefault("history", [])
        return d

    def _save_lottery3d(self, d):
        self.signin_data[getattr(self, "LOTTERY3D_KEY", "lottery3d")] = d
        self.save_data()

    def _current_period_3d(self):
        now = datetime.now()
        d = self._get_lottery3d()
        if d.get("period_year") != now.year:
            d["period_year"] = now.year
            d["period"] = 1
        return f"{now.year}{d['period']:03d}"

    def _advance_period_3d(self):
        d = self._get_lottery3d()
        d["period"] += 1
        d["period_year"] = datetime.now().year
        d["digits"] = []
        d["is_open"] = False
        d["bets"] = {}
        self._save_lottery3d(d)

    def _lottery3d_buy_locked(self):
        """开奖日「停售时刻 → 开奖时刻」之间锁定投注，返回 (是否锁定, 距开奖剩余秒数)"""
        now = datetime.now()
        try:
            dh, dm = [int(x) for x in getattr(self, "LOTTERY3D_DRAW_TIME", "21:15").split(":")[:2]]
            draw_at = now.replace(hour=dh, minute=dm, second=0, microsecond=0)
        except Exception:
            return False, 0

        deadline = None
        raw = getattr(self, "LOTTERY3D_BUY_DEADLINE", "")
        if raw:
            try:
                lh, lm = [int(x) for x in raw.split(":")[:2]]
                deadline = now.replace(hour=lh, minute=lm, second=0, microsecond=0)
            except Exception:
                deadline = None
        if deadline is None:
            lock_min = int(getattr(self, "LOTTERY3D_BUY_LOCK_MINUTES", 15))
            if lock_min <= 0:
                return False, 0
            deadline = draw_at - timedelta(minutes=lock_min)

        if deadline <= now < draw_at:
            return True, int((draw_at - now).total_seconds())
        return False, 0

    @staticmethod
    def _fmt_3d(digits):
        """[1,2,3] → '1 2 3'"""
        return " ".join(str(d) for d in digits)

    def _calc_3d_prize(self, bet_type, bet_digits, win_digits):
        """返回 (等级名, 奖金)；未中奖返回 (None, 0)"""
        w = list(win_digits)
        d = list(bet_digits)
        if bet_type == "single":
            if d == w:
                name, prize = self.LOTTERY3D_PRIZES["single"]
                return name, prize
            return None, 0
        # 组选：排序后相同即中（投注时已保证结构匹配）
        if sorted(d) != sorted(w):
            return None, 0
        key = "group3" if bet_type == "group3" else "group6"
        name, prize = self.LOTTERY3D_PRIZES.get(key, (None, 0))
        return name, prize

    @staticmethod
    def _parse_3d_digits(raw):
        """'1 2 3' / '123' / '1,2,3' → [1,2,3]；失败返回 None"""
        s = re.sub(r"[\s,，、]+", "", raw or "")
        if not re.fullmatch(r"\d{3}", s):
            return None
        return [int(c) for c in s]

    @on_message(message_type="group", keywords=["3D", "3d"])
    async def buy_lottery3d(self, event: MessageEvent):
        """3D 单选 1 2 3 / 3D 组选 1 1 2 / 3D 组选 1 2 3"""
        msg = (event.raw_message or "").strip()
        # 严格匹配，避免「3DMV」之类误触发；末尾可选 xN 倍数
        m = re.fullmatch(r"3\s*[dD]\s*(单选|组选)\s*([\d\s,，、]+?)(?:\s*[xX×]\s*(\d+))?", msg)
        if not m:
            return

        kind_raw, digits_raw = m.group(1), m.group(2)
        multiple = int(m.group(3) or 1)
        _maxm = int(getattr(self, "LOTTERY_MAX_MULTIPLE", 99))
        if multiple < 1 or multiple > _maxm:
            await self._reply(event.group_id, f" 倍数必须在 1~{_maxm} 之间", at=event.user_id)
            return
        user_id = str(event.user_id)
        group_id = str(event.group_id)

        digits = self._parse_3d_digits(digits_raw)
        if digits is None:
            await self._reply(event.group_id, " 号码格式错误！请输入 3 个数字（0~9），如：3D 单选 123", at=user_id)
            return

        if kind_raw == "单选":
            bet_type = "single"
        else:
            uniq = len(set(digits))
            if uniq == 1:
                await self._reply(event.group_id, " 组选不支持三个相同的数字（如 111），请改用「单选」", at=user_id)
                return
            bet_type = "group3" if uniq == 2 else "group6"

        locked, left = self._lottery3d_buy_locked()
        if locked:
            await self._reply(
                event.group_id,
                f" 本期 3D 已于 {getattr(self, 'LOTTERY3D_BUY_DEADLINE', '') or str(self.LOTTERY3D_BUY_LOCK_MINUTES) + ' 分钟前'} 停止投注～\n"
                f"还有 {left // 60} 分 {left % 60} 秒开奖，等开完再买下一期吧",
                at=user_id)
            return

        user_data = self.get_user_data(user_id)
        cost = int(self.LOTTERY3D_PRICE) * multiple
        _maxcost = int(getattr(self, "LOTTERY_MAX_COST", 20000))
        if cost > _maxcost:
            await self._reply(
                event.group_id,
                f" 单票金额超限！本次需要 {cost:,} 积分，上限 {_maxcost:,} 积分",
                at=user_id)
            return
        if user_data.get("total_points", 0) < cost:
            await self._reply(
                event.group_id,
                f" 积分不足！3D 需要 {cost} 积分，你当前只有 {user_data.get('total_points', 0)} 积分",
                at=user_id)
            return

        d = self._get_lottery3d()
        if d["is_open"]:
            await self._reply(event.group_id, " 当前期已开奖，已自动进入下一期。请重新投注。", at=user_id)
            self._advance_period_3d()
            d = self._get_lottery3d()

        user_data["total_points"] = user_data.get("total_points", 0) - cost
        self.save_data()

        d["bets"].setdefault(user_id, []).append({
            "type": bet_type,
            "digits": digits,
            "multiple": multiple,
            "cost": cost,
            "group_id": event.group_id,
        })
        self._save_lottery3d(d)

        type_label = {"single": "单选", "group3": "组选3", "group6": "组选6"}[bet_type]
        _mtxt = f" ×{multiple}倍" if multiple > 1 else ""
        reply = (f"[CQ:at,qq={user_id}] ✅ 3D 投注成功！{type_label}{_mtxt}\n"
                 f"号码：{self._fmt_3d(digits)}\n"
                 f"消耗 {cost} 积分，本期已投 "
                 f"{len(d['bets'].get(user_id, []))} 注\n"
                 f"当期：{self._current_period_3d()}，余额：{user_data['total_points']}P")
        await self.bot.api.send_group_msg(group_id, reply)

    @on_message(message_type="group", keywords=["我的3D", "我的3d", "3D我的", "3d我的",
                                                "3D彩票", "3d彩票", "my3D", "my3d", "MY3D"])
    async def my_bets3d(self, event: MessageEvent):
        msg = (event.raw_message or "").strip()
        if msg.lower() not in ("我的3d", "3d我的", "3d彩票", "my3d"):
            return
        user_id = str(event.user_id)
        d = self._get_lottery3d()
        bets = d["bets"].get(user_id, [])
        if not bets:
            await self._reply(event.group_id, " 你当前期还没有投注 3D，快去「3D 单选 123」试试手气吧！", at=user_id)
            return
        reply = f"[CQ:at,qq={user_id}] 你的 3D 投注（{len(bets)} 注）：\n"
        for i, b in enumerate(bets, 1):
            label = {"single": "单选", "group3": "组选3", "group6": "组选6"}[b["type"]]
            _mt = f" ×{b['multiple']}倍" if int(b.get("multiple", 1)) > 1 else ""
            reply += f"{i}. [{label}] {self._fmt_3d(b['digits'])}{_mt}\n"
        reply += f"当期：{self._current_period_3d()}，{'已开奖' if d['is_open'] else '未开奖'}"
        await self.bot.api.send_group_msg(event.group_id, reply)

    @on_message(message_type="group", keywords=["3D信息", "3d信息", "3D状态", "3d状态"])
    async def lottery3d_info(self, event: MessageEvent):
        msg = (event.raw_message or "").strip()
        if msg not in ("3D信息", "3d信息", "3D状态", "3d状态"):
            return
        d = self._get_lottery3d()
        period = self._current_period_3d()
        total_bets = sum(len(v) for v in d["bets"].values())
        reply = f"🎲 {self.LOTTERY3D_NAME} 第 {period} 期\n"
        if d["is_open"] and d["digits"]:
            reply += f"开奖号码：{self._fmt_3d(d['digits'])}\n"
        reply += f"状态：{'已开奖' if d['is_open'] else '未开奖'}\n"
        reply += f"投注人数：{len(d['bets'])} 人，总注数：{total_bets} 注"
        nxt = self._next_draw_datetime_3d()
        if nxt:
            left = nxt - datetime.now()
            h, rem = divmod(int(left.total_seconds()), 3600)
            mi = rem // 60
            left_txt = f"{h} 小时 {mi} 分钟" if h else f"{max(1, mi)} 分钟"
            reply += f"\n下次开奖：{nxt.strftime('%m-%d')} {nxt.strftime('%H:%M')}，还有 {left_txt}"
        await self.bot.api.send_group_msg(event.group_id, reply)

    @on_message(message_type="group", keywords=["3D历史", "3d历史"])
    async def lottery3d_history(self, event: MessageEvent):
        msg = (event.raw_message or "").strip()
        if msg not in ("3D历史", "3d历史"):
            return
        d = self._get_lottery3d()
        hist = d.get("history", [])
        if not hist:
            await self._reply(event.group_id, " 还没有 3D 开奖记录")
            return
        reply = "📜 最近 3D 开奖记录：\n"
        for h in hist[-5:]:
            reply += f"第 {h['period']} 期：{self._fmt_3d(h['digits'])}\n"
        await self.bot.api.send_group_msg(event.group_id, reply.rstrip())

    def _next_draw_datetime_3d(self):
        """下一次开奖时间（每天固定时刻）"""
        try:
            hh, mm = [int(x) for x in getattr(self, "LOTTERY3D_DRAW_TIME", "21:15").split(":")[:2]]
        except Exception:
            return None
        now = datetime.now()
        target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target

    async def _perform_lottery3d(self, notify_group_id=None):
        """开奖：生成 3 位号码 → 结算 → 按群分发"""
        key = getattr(self, "LOTTERY3D_KEY", "lottery3d")
        fresh = None
        try:
            fresh = self.load_data() or {}
        except Exception:
            fresh = None
        if isinstance(fresh, dict) and isinstance(fresh.get(key), dict) and fresh[key].get("bets"):
            self.signin_data = fresh

        d = self._get_lottery3d()
        if d["is_open"]:
            if notify_group_id:
                await self.bot.api.send_group_msg(notify_group_id, "当前期 3D 已开奖，无需重复开奖。")
            return
        if not (d.get("bets") or {}) and not getattr(self, "LOTTERY3D_DRAW_IF_EMPTY", True):
            logger.info("[3D] 本期无人投注，跳过开奖")
            return

        win_digits = [random.randint(0, 9) for _ in range(3)]
        d["digits"] = win_digits
        d["is_open"] = True
        period = self._current_period_3d()

        all_winners = []
        winner_count = 0

        for user_id, bets in d["bets"].items():
            ud = self.get_user_data(user_id)
            total = 0
            details = []
            for b in bets:
                name, prize = self._calc_3d_prize(b["type"], b["digits"], win_digits)
                if prize > 0:
                    mult = max(1, int(b.get("multiple", 1)))
                    got = prize * mult
                    total += got
                    details.append({"label": name,
                                    "digits": self._fmt_3d(b["digits"]),
                                    "mult": mult,
                                    "prize": got})
            if total > 0:
                winner_count += 1
                ud["total_points"] = ud.get("total_points", 0) + total
                dev = self.add_ep(ud, total, "lottery")
                all_winners.append({"user_id": user_id, "win_total": total,
                                    "win_dev": dev, "details": details})
        self.save_data()

        hist = d.get("history", [])
        hist.append({"period": period, "digits": win_digits})
        d["history"] = hist[-30:]
        self._save_lottery3d(d)

        announcement = (
            f"🎲 {self.LOTTERY3D_NAME} 第 {period} 期开奖 🎲\n"
            f"号码：{self._fmt_3d(win_digits)}\n"
            f"本期投注人数：{len(d['bets'])} 人，中奖人数：{winner_count} 人"
        )

        detail_msg = ""
        if all_winners:
            detail_msg = "--- 本期中奖详情 ---\n"
            for w in all_winners:
                detail_msg += (f"[CQ:at,qq={w['user_id']}] "
                               f"中奖 {w['win_total']:,}P / {w.get('win_dev', 0):,}Dev\n")
                for x in w["details"]:
                    _mt = f" ×{x['mult']}倍" if x.get("mult", 1) > 1 else ""
                    detail_msg += f"  └ [{x['label']}] {x['digits']}{_mt} → {x['prize']:,}P\n"

        bet_groups = set()
        for bl in d["bets"].values():
            for b in bl:
                gid = b.get("group_id")
                if gid:
                    bet_groups.add(gid)

        for gid in bet_groups:
            try:
                await self.bot.api.send_group_msg(gid, announcement)
                if all_winners:
                    await self.bot.api.send_group_msg(gid, detail_msg)
                else:
                    await self.bot.api.send_group_msg(gid, "本期无人中奖，继续加油~")
            except Exception as e:
                logger.warning(f"[3D] 开奖公告发送失败({gid}): {e}")

        self._advance_period_3d()

    async def _lottery3d_scheduler(self):
        """后台：每天到点开奖（锁文件防多实例重复）

        不用全局标志位：重载时旧任务的 finally 可能还没执行，
        新任务会误判「已在运行」而直接 return，导致定时器永久停摆。
        多实例重复开奖由锁文件挡住。
        """
        await asyncio.sleep(12)
        while True:
            try:
                await self._check_auto_draw_3d()
            except Exception:
                logger.exception("[3D] 定时检查异常")
            await asyncio.sleep(30)

    async def _check_auto_draw_3d(self):
        if not getattr(self, "LOTTERY3D_AUTO_DRAW", False):
            return
        now = datetime.now()
        try:
            hh, mm = [int(x) for x in getattr(self, "LOTTERY3D_DRAW_TIME", "21:15").split(":")[:2]]
        except Exception:
            return
        if now.hour * 60 + now.minute < hh * 60 + mm:
            return

        today = now.strftime("%Y-%m-%d")
        key = getattr(self, "LOTTERY3D_KEY", "lottery3d")

        try:
            fresh = self.load_data() or {}
        except Exception:
            fresh = {}
        if (fresh.get(key) or {}).get("last_auto_draw") == today:
            return

        lock_path = os.path.join(str(self.data_dir), f"lottery3d_draw_{today}.lock")
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
        except FileExistsError:
            return
        except Exception as e:
            logger.warning(f"[3D] 创建开奖锁失败：{e}")
            return

        if fresh:
            self.signin_data = fresh
        d = self._get_lottery3d()
        if not (d.get("bets") or {}) and not getattr(self, "LOTTERY3D_DRAW_IF_EMPTY", True):
            try:
                os.remove(lock_path)
            except Exception:
                pass
            return

        notify = None
        for bl in d["bets"].values():
            for b in bl:
                if b.get("group_id"):
                    notify = b["group_id"]
                    break
            if notify:
                break

        try:
            d["last_auto_draw"] = today
            self._save_lottery3d(d)
            logger.info(f"[3D] 定时开奖 {today} {self.LOTTERY3D_DRAW_TIME}（公告群 {notify}）")
            await self._perform_lottery3d(notify)
        except Exception as e:
            logger.exception(f"[3D] 定时开奖失败，释放锁: {e}")
            try:
                os.remove(lock_path)
            except Exception:
                pass
            raise

    # ======================================================

    # ==================== 🔄 跨进程同步 ====================
    def _retire_other_instances(self):
        """重载后旧实例可能还活着（框架仍握引用）
        → 取消它的后台任务，避免多个 _ui_stats_loop 轮流写 stats.json（数据会「闪」）"""
        try:
            import gc
            cls = type(self)
            for o in gc.get_objects():
                if o is self:
                    continue
                try:
                    oc = type(o)
                    if oc.__name__ != cls.__name__ or "Entertainment" not in str(oc.__module__ or ""):
                        continue
                    o._retired = True
                    for nm in ("_watch_task", "_draw_task", "_red_packet_task", "_wordle_task",
                               "_scratch_ask_task", "_lottery3d_task", "_ui_stats_task"):
                        t = getattr(o, nm, None)
                        if t is not None and not t.done():
                            t.cancel()
                except Exception:
                    pass
        except Exception:
            logger.debug("[娱乐] 旧实例清理失败", exc_info=True)

    async def on_load(self):
        """插件加载时，启动后台巡逻任务与定时开奖任务"""
        self._retired = False
        self._retire_other_instances()
        self._watch_task = asyncio.create_task(self._watch_flag_file())
        self._draw_task = asyncio.create_task(self._lottery_scheduler())
        self._red_packet_task = asyncio.create_task(self._red_packet_janitor())
        self._wordle_task = asyncio.create_task(self._wordle_janitor())
        self._scratch_ask_task = asyncio.create_task(self._scratch_ask_janitor())
        self._lottery3d_task = asyncio.create_task(self._lottery3d_scheduler())
        self._ui_stats_task = asyncio.create_task(self._ui_stats_loop())
        # 成长值：给存量用户补初始值（Dev = 持有积分×10 + 应援值×400）
        try:
            fixed = self.ep_sync_all()
            if fixed:
                logger.info(f"[Dev] 已为 {fixed} 个用户初始化成长值")
        except Exception as e:
            logger.warning(f"[Dev] 初始化失败: {type(e).__name__}: {e}")

    async def on_unload(self):
        """插件卸载时，停掉后台任务，避免重复 enable 起多个协程"""
        self._retired = True
        for name in ("_watch_task", "_draw_task", "_red_packet_task", "_wordle_task",
                     "_scratch_ask_task", "_lottery3d_task", "_ui_stats_task"):
            task = getattr(self, name, None)
            if task is not None and not task.done():
                task.cancel()

    # ==================== WebUI 数据快照 ====================
    UI_STATS_INTERVAL = 30        # 秒：面板数据刷新间隔

    async def _ui_stats_loop(self):
        """后台把统计快照写到 data/stats.json，供 WebUI 读取"""
        while True:
            try:
                if getattr(self, "_retired", False):
                    return
                self._write_ui_snapshot()
            except Exception as e:
                logger.warning(f"[WebUI] 快照失败: {type(e).__name__}: {e}")
            await asyncio.sleep(int(self.UI_STATS_INTERVAL))

    def _write_ui_snapshot(self):
        import json as _json
        import time as _time
        users = {k: v for k, v in self.signin_data.items()
                 if isinstance(k, str) and k.isdigit() and isinstance(v, dict)}
        nicks = self.signin_data.get("__nick_cache__") or {}
        if not isinstance(nicks, dict):
            nicks = {}

        def nick(qq):
            n = nicks.get(qq)
            if isinstance(n, dict):
                return n.get("n") or qq
            return qq

        rows = []
        for qq, u in users.items():
            rows.append({
                "qq": qq,
                "nick": nick(qq),
                "points": int(u.get("total_points", 0) or 0),
                "ep": int(u.get("ep", 0) or 0),
                "dev": int(u.get("dev_today", 0) or 0),
                "streak": int(u.get("consecutive_days", 0) or 0),
                "bond": round(float(u.get("bond", 0) or 0), 2),
                "sign": u.get("last_sign", ""),
            })

        def top(key, n=30, reverse=True, filt=None):
            src = [r for r in rows if (filt is None or filt(r))]
            return sorted(src, key=lambda r: r[key], reverse=reverse)[:n]

        lo = self.signin_data.get("lottery") or {}
        l3 = self.signin_data.get("lottery3d") or {}
        sc = self.signin_data.get("scratch_serial") or {}
        start = int(getattr(self, "SCRATCH_SERIAL_START", 100)) - 1
        scratch = []
        for code, (game_, fv) in self.SCRATCH_CODES.items():
            n = max(0, int(sc.get(code, start)) - start)
            if game_ == "ganchang":
                ttl = getattr(self, "GANCHANG_TITLE", "赶场！")
            elif game_ == "bida":
                ttl = getattr(self, "BIDA_TITLE", "C位争夺战")
            elif game_ == "anco":
                ttl = getattr(self, "ANCO_TITLE", "十倍安可！")
            elif game_ == "xi":
                ttl = getattr(self, "XI_TITLE", "双倍心动！")
            else:
                ttl = str(self.TICKET_CONFIGS[fv].get("title", "")).replace("JUMP!", "")
            scratch.append({
                "code": code,
                "face": fv,
                "title": ttl,
                "count": n,
                "amount": n * int(fv),
            })

        snap = {
            "updated": _time.strftime("%Y-%m-%d %H:%M:%S"),
            "summary": {
                "users": len(rows),
                "points": sum(r["points"] for r in rows),
                "ep": sum(r["ep"] for r in rows),
                "dev_today": sum(r["dev"] for r in rows),
                "bond": round(sum(r["bond"] for r in rows), 2),
                "streak_sum": sum(r["streak"] for r in rows),
            },
            "top_points": top("points"),
            "top_ep": top("ep"),
            "top_dev": top("dev"),
            "top_streak": top("streak"),
            "top_bond": top("bond"),
            "all_users": sorted(rows, key=lambda r: r["points"], reverse=True),
            "lottery": {
                "period": lo.get("period"),
                "is_open": bool(lo.get("is_open")),
                "reds": lo.get("reds") or [],
                "blue": lo.get("blue"),
                "bet_users": len(lo.get("bets") or {}),
                "bet_total": sum(
                    sum(int(t.get("cost", 0) or 0) for t in (ts or []))
                    for ts in (lo.get("bets") or {}).values()
                ),
                "history": (lo.get("history") or [])[-10:],
            },
            "lottery3d": {
                "period": l3.get("period"),
                "is_open": bool(l3.get("is_open")),
                "digits": l3.get("digits") or [],
                "bet_users": len(l3.get("bets") or {}),
                "history": (l3.get("history") or [])[-10:],
            },
            "scratch": scratch,
        }

        out = os.path.join(str(self.data_dir), "stats.json")
        with open(out, "w", encoding="utf-8") as f:
            _json.dump(snap, f, ensure_ascii=False, separators=(",", ":"))

    async def _watch_flag_file(self):
        """后台巡逻：每 1/2 秒看一眼有没有标志文件，有就重载数据并删掉"""
        while True:
            await asyncio.sleep(0.5)
            # 获取标志文件相对路径
            if os.path.exists(self.flag_file):
                # 重新读取硬盘最新数据
                self.signin_data = self.load_data()
                # 删掉标志文件，防止重复重载
                try:
                    os.remove(self.flag_file)
                except:
                    pass
    # ======================================================