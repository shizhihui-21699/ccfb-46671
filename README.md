# 中医院代煎中心排程与看板系统

处方进入系统后按医嘱自动拆成 **浸泡 → 先煎 → 主煎（含后下）→ 头煎滤药 → 二煎 → 二煎滤药 → 浓缩 → 分装** 等工序，
估算加水量与分装方案，离散事件排程到具体煎药机/工位，并生成纯手写 JavaScript 看板（无框架、无 CDN，双击 HTML 即可看）。

## 目录结构

```
decoction/            Python 引擎（仅用标准库）
  parameters.py       全部工艺参数（时长、吸水系数、袋量…），按本院 SOP 改这里
  herbs.py            饮片目录：质地类别 + 特殊煎法标记
  models.py           输入输出数据结构
  planner.py          工艺规划：工序拆解、水量估算、分装计算
  scheduler.py        离散事件排程器（浸泡桶/煎药机/另炖位/分装台）
  io.py               JSON 输入校验
  cli.py              命令行入口
data/
  facility.json       设备配置（机器容量、蒸发速率、工位数）
  prescriptions.json  示例处方（覆盖先煎/后下/包煎/另炖/烊化/冲服/儿童方/目录外饮片）
web/
  index.html          看板页面（原生 JS）
  data/board-data.json  后端对接用数据（build 生成）
  data/board-data.js    双击打开用数据（build 同步生成，window.BOARD_DATA）
tests/test_engine.py  15 个单元测试
```

## 快速开始

```bash
# 1. 生成看板数据（同步产出 .json 和 .js 两个数据文件）
python3 -m decoction.cli build -p data/prescriptions.json -f data/facility.json

# 2a. 直接双击 web/index.html 查看（读 data/board-data.js，无 CORS 问题）
open web/index.html

# 2b. 或生成数据完全内嵌的单文件，发给别人双击即看
python3 -m decoction.cli single-html -p data/prescriptions.json -f data/facility.json -o dashboard.html

# 3. 查看单张处方的工艺计算明细
python3 -m decoction.cli inspect -p data/prescriptions.json -f data/facility.json --rx-no RX2026120210

# 4. 跑测试
python3 -m unittest discover -s tests -v
```

## 输入数据格式

### 设备 `facility.json`

| 字段 | 含义 |
|---|---|
| `soak_bins` | 浸泡工位（桶）数量 |
| `pack_stations` | 分装台数量 |
| `pack_seconds_per_bag` | 每袋分装耗时（秒） |
| `machines[].capacity_g` | 单锅最大投料克数，超容量触发告警并由人工分锅 |
| `machines[].evaporation_ml_min` | 煮沸后每分钟蒸发量，用于核算实际出液 |
| `machines[].concentration_ml_min` | 浓缩档每分钟蒸发量 |
| `machines[].stew_slots` | 该机隔水另炖位数量，0 表示不具备 |

### 处方 `prescriptions.json`

每味药只需 `name` + 每帖 `weight_g`，特殊煎法由饮片目录自动识别；
目录外饮片按普通药处理并在结果中给出**复核告警**，绝不静默猜测。
`arrival_offset` 是相对当日开班（08:00）的分钟数。

## 工艺规则与参数依据

### 工序时长（`parameters.py` 可调整）

| 工序 | 时长 | 说明 |
|---|---|---|
| 浸泡 | 30 min | 全矿石贝壳方免浸泡并告警 |
| 先煎 | 矿石 20 / 贝壳甲骨 15 / 毒麻 30 min | 同方多类取最大值 |
| 主煎（头煎） | 普通 20 / 矿石 25 / 毒麻 45 min | 按方中最严格档 |
| 后下 | 主煎出锅前最后 5 min 下锅 | 薄荷、砂仁、大黄等芳香/易挥发药 |
| 二煎 | 15 min | 饮片已泡透，短于头煎 |
| 滤药 | 每次 2 min | 头煎、二煎各一次 |
| 另炖 | 120 min | 人参等贵重药隔水炖，与主锅并行，炖液分装前兑入 |
| 浓缩 | ≥10 min | 按多余液量 ÷ 机器浓缩速率计算 |
| 烊化 | +5 min | 阿胶等胶类在浓缩后、分装前熔化 |
| 分装 | 2 min 准备 + 袋数 × 单袋耗时 | |

### 加水量估算

```
头煎加水 = Σ(各进锅药味重量 × 该质地吸水系数) + 覆盖液量300mL + 头煎目标出液
二煎加水 = 头煎吸水量 × 35%（饮片已饱和） + 覆盖液量150mL + 二煎目标出液
```

- 吸水系数（mL/g）：矿石 0.5、贝壳 0.6、芳香 1.2、普通/毒麻 1.8、花叶 2.5；
  另炖/烊化/冲服药不进锅，不参与吸水。
- 保底水量：头煎 1500mL、二煎 1000mL，防止小处方烧干。
- 两煎目标出液按 55:45 分配。
- 排程时按**实际分配机器**的蒸发速率扣减蒸发量；预计出液低于目标 95% 给出低出液告警。

### 分装计算

```
袋数 = 帖数 × 每日服用次数
每袋 = 成人 200mL / 儿童 120mL
目标总量 = 袋数 × 每袋量
```

两煎合并（含另炖兑入液）后，超过目标 +5% 才安排浓缩，浓缩到目标量；
冲服粉按 `帖数 × 粉味数` 出独立小袋，随药液交付。

## 看板功能

- 顶部统计：处方总数、煎煮中、等待、已完成、运行机器数、已分装袋数
- 煎药机卡片：当前工序、处方号、进度条、**剩余分钟数**、迷你工序链
- 浸泡/分装/另炖工位卡片，空闲时显示下一单开始时间
- 全设备甘特图，红色时间线指示当前时刻
- 处方队列表，点击任意处方/机器卡弹出**工艺单**：水量、袋量、每味药的特殊煎法标记、带设备名的完整工序时间线、告警
- 时间轴可拖动回放全天，也可自动播放（1 秒 = 看板 1 分钟）
- 自动深色模式，无外部依赖

## 排程策略要点

- 事件驱动（最小堆），同刻事件按插入序处理，结果确定可复现
- 浸泡桶与煎药机解耦：泡完即释放桶，处方排队等机器
- 机器选择：满足容量的机器中选最早空闲的，容量满足时优先小机，大机留给大方
- 另炖位独立资源，到达即可申请，与主锅并行；分装同时等待主锅完成与另炖完成
- 全资源时间线保证无双重占用（测试覆盖）

## 安全运行说明

引擎只读取 JSON 数据文件。处理来源不可信的数据文件时，建议用隔离模式并显式指定项目路径：

```bash
python3 -I -c "import sys; sys.path.insert(0, '<项目绝对路径>'); \
  from decoction.cli import main; main(['build','-p','<数据.json>','-f','<设备.json>'])"
```
