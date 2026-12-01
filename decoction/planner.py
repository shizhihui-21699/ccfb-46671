"""工艺规划引擎：处方 → 工序拆解 + 水量估算 + 分装计算。

设计约定
--------
1. 一张处方的全部帖数合并投料（医院代煎通行做法），煎好合并两煎后统一分装。
2. 另炖、烊化、冲服三类药不进主煎锅：
   - 另炖：隔水炖 2 小时，出液在分装前兑入；
   - 烊化：浓缩完成后在分装台投入熔化；
   - 冲服：打粉做独立小袋，随药液交付，完全不参与煎煮。
3. 水量只按实际进锅饮片计算，单位 mL，重量单位 g。
4. 蒸发量与浓缩工序在排程阶段按具体分配到的煎药机参数计算
   （不同机器蒸发速率不同），本模块只产出“毛出液量”。
"""

from __future__ import annotations

import math

from . import parameters as P
from .herbs import HERB_CATALOG, Herb
from .models import (
    Facility,
    HerbItem,
    Prescription,
    ProcessPlan,
    Step,
)


def resolve_items(rx: Prescription) -> list[HerbItem]:
    """把处方药名对照饮片目录，回填类别与特殊处理标记。"""
    resolved: list[HerbItem] = []
    for item in rx.items:
        herb: Herb | None = HERB_CATALOG.get(item.name.strip())
        if herb is None:
            # 目录外饮片：按普通药处理，标记未知并告警，交药师复核
            resolved.append(HerbItem(
                name=item.name.strip(),
                weight_g=item.weight_g,
                cls="regular",
                mark=None,
                prefry_kind=None,
                catalog_known=False,
            ))
        else:
            resolved.append(HerbItem(
                name=herb.name,
                weight_g=item.weight_g,
                cls=herb.cls,
                mark=herb.mark,
                prefry_kind=herb.prefry_kind,
                catalog_known=True,
            ))
    return resolved


def _plan_packaging(rx: Prescription) -> tuple[int, int, int]:
    """返回 (袋数, 每袋 mL, 目标总液量 mL)。"""
    bag_count = rx.doses * rx.times_per_day
    bag_ml = P.BAG_ML_PEDIATRIC if rx.pediatric else P.BAG_ML_ADULT
    target_ml = bag_count * bag_ml
    return bag_count, bag_ml, target_ml


def plan_prescription(rx: Prescription, facility: Facility) -> ProcessPlan:
    items = resolve_items(rx)
    warnings: list[str] = []

    def total_w(part: list[HerbItem]) -> float:
        return sum(it.weight_g * rx.doses for it in part)

    # ---- 分类 ----
    unknown = [it.name for it in items if not it.catalog_known]
    if unknown:
        warnings.append(
            f"饮片 {('、'.join(sorted(set(unknown))))} 不在目录内，已按普通饮片处理，需药师复核特殊煎法"
        )

    xianjian = [it for it in items if it.mark == "xianjian"]
    houxia = [it for it in items if it.mark == "houxia"]
    baojian = [it for it in items if it.mark == "baojian"]
    lingdun = [it for it in items if it.mark == "lingdun"]
    yanghua = [it for it in items if it.mark == "yanghua"]
    chongfu = [it for it in items if it.mark == "chongfu"]
    off_pot = {"lingdun", "yanghua", "chongfu"}
    pot_items = [it for it in items if it.mark not in off_pot]

    batch_weight = total_w(items)
    pot_weight = total_w(pot_items)

    prefry_kinds = sorted({it.prefry_kind for it in xianjian if it.prefry_kind})
    # 主煎类别：毒麻 > 矿石 > 贝壳 > 普通（取最严格档）
    if any(it.cls == "toxic" for it in xianjian):
        boil_cls = "toxic"
    elif any(it.prefry_kind == "mineral" for it in xianjian):
        boil_cls = "mineral"
    elif prefry_kinds:
        boil_cls = "shell"
    else:
        boil_cls = "regular"

    # ---- 容量校验 ----
    max_cap = max(m.capacity_g for m in facility.machines)
    if pot_weight > max_cap:
        warnings.append(
            f"进锅重量 {pot_weight:.0f}g 超过最大单机容量 {max_cap}g，需人工分锅处理"
        )

    # ---- 分装 ----
    bag_count, bag_ml, target_ml = _plan_packaging(rx)
    powder_bags = rx.doses * len(chongfu)

    # ---- 吸水与加水 ----
    absorb_first = sum(
        w * P.ABSORB_FACTOR[it.cls]
        for it in pot_items
        for w in [it.weight_g * rx.doses]
    )
    absorb_second = absorb_first * P.SECOND_SOAK_RATIO

    first_yield_target = target_ml * P.FIRST_YIELD_RATIO
    second_yield_target = target_ml * (1 - P.FIRST_YIELD_RATIO)

    first_water = max(
        P.MIN_FIRST_WATER_ML,
        int(round(absorb_first + P.COVER_ML_FIRST + first_yield_target)),
    )
    second_water = max(
        P.MIN_SECOND_WATER_ML,
        int(round(absorb_second + P.COVER_ML_SECOND + second_yield_target)),
    )
    # 毛出液量（未扣蒸发，蒸发在排程阶段按机器参数核算）
    gross_first = first_water - absorb_first
    gross_second = second_water - absorb_second
    gross_total = gross_first + gross_second

    # ---- 另炖 ----
    stew_weight = total_w(lingdun)
    stew_water = int(P.STEW_WATER_BASE_ML + stew_weight * P.STEW_WATER_FACTOR) if lingdun else 0

    # ---- 工序时间线（相对分钟，资源与绝对时刻由排程回填）----
    steps: list[Step] = []
    stew_steps: list[Step] = []

    only_mineral = pot_items and all(it.cls in ("mineral", "shell") for it in pot_items)
    cursor = 0
    if not only_mineral:
        steps.append(Step(
            step="soak", label=P.STEP_META["soak"]["label"],
            start=cursor, end=cursor + P.SOAK_MINUTES, duration=P.SOAK_MINUTES,
            note="常规饮片冷水浸泡" + ("（包煎药装袋同泡）" if baojian else ""),
        ))
        cursor += P.SOAK_MINUTES
    else:
        warnings.append("全方为矿石贝壳类，按 SOP 免浸泡，直接先煎")

    if xianjian:
        prefry_min = max(P.PREFRY_MINUTES[k] for k in prefry_kinds)
        kinds_cn = {"mineral": "矿石类", "shell": "贝壳甲骨类", "toxic": "毒麻类"}
        note = "、".join(kinds_cn[k] for k in prefry_kinds) + "提前下锅"
        steps.append(Step(
            step="prefry", label=P.STEP_META["prefry"]["label"],
            start=cursor, end=cursor + prefry_min, duration=prefry_min, note=note,
        ))
        cursor += prefry_min

    first_boil_min = P.FIRST_BOIL_MINUTES[boil_cls]
    fb_note = ""
    if houxia:
        fb_note = (
            f"后下药（{'、'.join(it.name for it in houxia)}）"
            f"在出锅前最后 {P.HOUXIA_LAST_MINUTES} 分钟下锅"
        )
    if baojian:
        fb_note = (fb_note + "；" if fb_note else "") + \
                  f"包煎药（{'、'.join(it.name for it in baojian)}）无纺布袋同煎"
    steps.append(Step(
        step="first_boil", label=P.STEP_META["first_boil"]["label"],
        start=cursor, end=cursor + first_boil_min, duration=first_boil_min, note=fb_note,
    ))
    cursor += first_boil_min

    steps.append(Step(
        step="drain1", label=P.STEP_META["drain1"]["label"],
        start=cursor, end=cursor + P.DRAIN_MINUTES, duration=P.DRAIN_MINUTES,
        note="头煎滤出药液",
    ))
    cursor += P.DRAIN_MINUTES

    steps.append(Step(
        step="second_boil", label=P.STEP_META["second_boil"]["label"],
        start=cursor, end=cursor + P.SECOND_BOIL_MINUTES,
        duration=P.SECOND_BOIL_MINUTES, note="二次加水复煎",
    ))
    cursor += P.SECOND_BOIL_MINUTES

    steps.append(Step(
        step="drain2", label=P.STEP_META["drain2"]["label"],
        start=cursor, end=cursor + P.DRAIN_MINUTES, duration=P.DRAIN_MINUTES,
        note="二煎滤出，两煎药液合并",
    ))
    cursor += P.DRAIN_MINUTES

    # 浓缩工序（如需要）由排程器按实际机器蒸发参数插入到 drain2 与 pack 之间

    pack_min = math.ceil(
        P.PACK_SETUP_MINUTES + bag_count * facility.pack_seconds_per_bag / 60
    )
    pack_note = f"分装 {bag_count} 袋 × {bag_ml}mL"
    if yanghua:
        pack_note += f"；烊化（{'、'.join(it.name for it in yanghua)}）浓缩后投入熔化"
    if chongfu:
        pack_note += f"；冲服粉 {powder_bags} 小袋随药交付"
    if lingdun:
        pack_note += "；另炖液分装前兑入"
    steps.append(Step(
        step="pack", label=P.STEP_META["pack"]["label"],
        start=None, end=None, duration=pack_min, note=pack_note,
    ))

    if lingdun:
        stew_steps.append(Step(
            step="stew", label=P.STEP_META["stew"]["label"],
            start=0, end=P.STEW_MINUTES, duration=P.STEW_MINUTES,
            note=f"隔水另炖（{'、'.join(it.name for it in lingdun)}），加水 {stew_water}mL，炖液兑入",
        ))

    return ProcessPlan(
        rx_no=rx.rx_no,
        batch_weight_g=round(batch_weight, 1),
        pot_weight_g=round(pot_weight, 1),
        prefry_kinds=prefry_kinds,
        has_houxia=bool(houxia),
        baojian_items=[it.name for it in baojian],
        lingdun_items=[it.name for it in lingdun],
        yanghua_items=[it.name for it in yanghua],
        chongfu_items=[it.name for it in chongfu],
        unknown_items=unknown,
        first_water_ml=first_water,
        second_water_ml=second_water,
        first_yield_ml=max(0, int(round(gross_first))),
        second_yield_ml=max(0, int(round(gross_second))),
        total_yield_ml=max(0, int(round(gross_total))),
        target_ml=target_ml,
        concentrate_ml=0,
        bag_ml=bag_ml,
        bag_count=bag_count,
        powder_bags=powder_bags,
        stew_water_ml=stew_water,
        warnings=warnings,
        steps=steps,
        stew_steps=stew_steps,
    )
