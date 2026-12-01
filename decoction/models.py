"""输入输出数据结构：处方、设备、工艺计划、工序步骤。"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict


# ---------------- 输入 ----------------

@dataclass
class HerbItem:
    """处方中的一味药。weight_g 为每帖用量（克）。"""
    name: str
    weight_g: float
    # 目录外饮片时引擎回填 regular，并在 warnings 里提示复核
    cls: str = "regular"
    mark: str | None = None
    prefry_kind: str | None = None
    catalog_known: bool = True


@dataclass
class Prescription:
    rx_no: str                 # 处方号
    patient_code: str          # 患者编码（不存真实姓名，保护隐私）
    department: str            # 开方科室
    items: list[HerbItem]
    doses: int                 # 帖数（剂数）
    times_per_day: int         # 每日服用次数
    pediatric: bool = False
    # 到达时间相对当日开班（08:00）的分钟偏移
    arrival_offset: int = 0
    # 备注，如“先煎 30 分钟以上”“温服”等医嘱原文
    notes: str = ""


@dataclass
class Machine:
    machine_id: str
    name: str
    capacity_g: int            # 单锅最大投料（克）
    evaporation_ml_min: float  # 煮沸后每分钟蒸发量
    concentration_ml_min: float  # 浓缩档每分钟蒸发量
    stew_slots: int = 0        # 另炖隔水炖位（0 表示不具备）


@dataclass
class Facility:
    soak_bins: int             # 浸泡工位数量
    pack_stations: int         # 分装台数量
    pack_seconds_per_bag: float
    machines: list[Machine]


# ---------------- 工艺计划输出 ----------------

@dataclass
class Step:
    """一道工序。分钟为相对处方投料的偏移，排程后再落绝对时刻。"""
    step: str
    label: str
    start: int | None = None
    end: int | None = None
    duration: int = 0
    note: str = ""
    # 该工序由哪台设备承担（排程回填），如 M-01 / PACK-2 / SOAK-3 / STEW:M-02#1
    resource: str | None = None


@dataclass
class ProcessPlan:
    rx_no: str
    batch_weight_g: float                  # 全帖总投料
    pot_weight_g: float                    # 实际进锅重量（不含另炖/烊化/冲服）
    prefry_kinds: list[str]
    has_houxia: bool
    baojian_items: list[str]
    lingdun_items: list[str]
    yanghua_items: list[str]
    chongfu_items: list[str]
    unknown_items: list[str]
    first_water_ml: int
    second_water_ml: int
    first_yield_ml: int
    second_yield_ml: int
    total_yield_ml: int
    target_ml: int
    concentrate_ml: int                    # 需要浓缩蒸发的量，0 表示无需浓缩
    bag_ml: int
    bag_count: int
    powder_bags: int                       # 冲服粉独立小袋数
    stew_water_ml: int
    warnings: list[str]
    steps: list[Step] = field(default_factory=list)
    # 另炖独立时间线（与主锅并行）
    stew_steps: list[Step] = field(default_factory=list)


# ---------------- 排程输出 ----------------

@dataclass
class Segment:
    """设备时间线上的一段占用。"""
    rx_no: str
    step: str
    label: str
    start: str       # ISO 时间
    end: str
    note: str = ""


@dataclass
class ResourceTimeline:
    resource: str
    kind: str        # machine / soak / pack / stew
    name: str
    segments: list[Segment]


@dataclass
class RxSchedule:
    rx_no: str
    patient_code: str
    department: str
    arrival: str
    start: str | None
    end: str | None
    makespan_min: int | None
    status_at_generation: str
    bag_count: int
    bag_ml: int
    steps: list[Step]
    warnings: list[str]


@dataclass
class BoardData:
    generated_at: str
    workday: str
    horizon_start: str
    horizon_end: str
    facility: dict
    prescriptions: list[dict]
    plans: list[dict]
    timelines: list[dict]
    rx_schedules: list[dict]


def to_plain(obj):
    """dataclass 递归转 dict，供 JSON 序列化。"""
    return asdict(obj)
