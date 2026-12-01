"""代煎工艺参数（单位：分钟 / 毫升 mL / 克 g）。

所有经验参数集中在此，药房可按本院 SOP 调整，引擎其他部分不写死数值。
参数取值依据写在模块注释里，便于评审与追溯。
"""

# ---------- 工序时长 ----------
# 浸泡：常规饮片 30 分钟。夏季可缩短到 20、冬季延长到 60，由排程输入覆盖。
SOAK_MINUTES = 30
# 先煎：矿石类 20 分钟（石膏、磁石、代赭石等），贝壳/甲骨类 15 分钟，
# 毒麻类（附子、川乌、草乌）30 分钟。同方含多类取最大值。
PREFRY_MINUTES = {
    "mineral": 20,
    "shell": 15,
    "toxic": 30,
}
# 主煎（第一煎）总时长：毒麻方 45 分钟，矿石方 25 分钟，普通方 20 分钟。
FIRST_BOIL_MINUTES = {
    "toxic": 45,
    "mineral": 25,
    "shell": 20,
    "regular": 20,
}
# 后下药物在主煎出锅前最后 5 分钟下锅（薄荷、砂仁、大黄等）。
HOUXIA_LAST_MINUTES = 5
# 第二煎 15 分钟（饮片已泡透，时间短于第一煎）。
SECOND_BOIL_MINUTES = 15
# 每次滤药（出液）操作耗时。
DRAIN_MINUTES = 2
# 浓缩最短耗时，实际按待蒸发量 / 机器浓缩速率计算，不足 10 分钟按 10 分钟计。
CONCENTRATE_MIN_MINUTES = 10
# 另炖（人参、西洋参等贵重药，隔水炖）时长。
STEW_MINUTES = 120
# 烊化（阿胶、鹿角胶等）在浓缩后、分装前投入熔化，给分装台预留的操作时间。
YANGHUA_MINUTES = 5
# 分装台固定准备/清洁时间 + 按袋数计算的走袋时间。
PACK_SETUP_MINUTES = 2

# ---------- 吸水系数（每克药材吸水量 mL） ----------
# 依据：根及根茎类约吸水 1.5~2.0 倍自重，花叶类质地疏松取 2.5，
# 芳香类含挥发油、质地偏松取 1.2，矿石贝壳几乎不吸水取 0.5/0.6。
ABSORB_FACTOR = {
    "mineral": 0.5,
    "shell": 0.6,
    "toxic": 1.8,
    "aromatic": 1.2,
    "flower": 2.5,
    "regular": 1.8,
    "gelatinous": 0.0,   # 烊化类不进煎药锅，不参与吸水
    "powder": 0.0,       # 冲服类不进煎药锅
}

# ---------- 加水量 ----------
# 传统经验“水面高出药面 2~3 cm”，折算为保底覆盖液量。
COVER_ML_FIRST = 300
COVER_ML_SECOND = 150
# 两煎出液目标按 55:45 分配（头煎浓度高、量略大）。
FIRST_YIELD_RATIO = 0.55
# 加水量保底值，防止极小处方算出来水太少烧干。
MIN_FIRST_WATER_ML = 1500
MIN_SECOND_WATER_ML = 1000
# 二煎时饮片已饱和，吸水量按头煎的 35% 估算。
SECOND_SOAK_RATIO = 0.35
# 预计出液低于目标 95% 触发低出液告警。
LOW_YIELD_THRESHOLD = 0.95

# ---------- 分装 ----------
BAG_ML_ADULT = 200       # 成人常规每袋 200 mL
BAG_ML_PEDIATRIC = 120   # 儿童每袋 100~150 mL，取 120
BAG_ML_STEP = 10         # 袋量按 10 mL 取整
YIELD_TOLERANCE = 0.05   # 分装总量允许 ±5% 偏差

# ---------- 另炖 ----------
STEW_WATER_FACTOR = 5    # 另炖加水量 ≈ 药重 × 5
STEW_WATER_BASE_ML = 200

# ---------- 工序元数据（看板配色与中文名） ----------
STEP_META = {
    "soak":        {"label": "浸泡",   "color": "#3b82f6"},
    "prefry":      {"label": "先煎",   "color": "#d97706"},
    "first_boil":  {"label": "主煎",   "color": "#dc2626"},
    "drain1":      {"label": "头煎滤药", "color": "#7c3aed"},
    "second_boil": {"label": "二煎",   "color": "#ea580c"},
    "drain2":      {"label": "二煎滤药", "color": "#7c3aed"},
    "stew":        {"label": "另炖",   "color": "#0d9488"},
    "concentrate": {"label": "浓缩",   "color": "#9333ea"},
    "pack":        {"label": "分装",   "color": "#16a34a"},
    "done":        {"label": "完成",   "color": "#64748b"},
    "wait":        {"label": "等待",   "color": "#94a3b8"},
}
