"""离散事件排程器。

资源模型
--------
- 浸泡工位 SOAK-k：处方到达后先占浸泡桶，泡完释放，再排队上煎药机；
- 煎药机 M-xx：依次执行 先煎(可选) → 主煎 → 头煎滤药 → 二煎 → 二煎滤药
  → 浓缩(可选)，全流程独占；
- 另炖位 STEW:M-xx#k：与主锅并行，处方到达即可申请，炖液在分装前兑入；
- 分装台 PACK-k：两煎合并（+ 另炖液 + 烊化）后分装。

事件驱动，堆按 (时间, 序号) 排序，保证结果确定性、可复现。
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import parameters as P
from .models import (
    BoardData,
    Facility,
    Machine,
    Prescription,
    ProcessPlan,
    ResourceTimeline,
    RxSchedule,
    Segment,
    Step,
)
from .planner import plan_prescription


@dataclass
class _Res:
    name: str
    kind: str
    label: str
    idle_at: int = 0
    segments: list[Segment] = field(default_factory=list)


@dataclass
class _Ctx:
    rx: Prescription
    plan: ProcessPlan
    arrived: bool = False
    soak_done: bool = False
    stew_done: bool = True          # 无另炖方默认已完成
    machine_pending: bool = False
    pack_pending: bool = False
    machine_ready: int = 0          # 机器流程最早可开始时刻
    pack_ready: int = 0
    machine_resource: str | None = None
    steps_out: list[Step] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    finished_at: int | None = None
    started_at: int | None = None


class Scheduler:
    def __init__(self, facility: Facility, workday: datetime):
        self.facility = facility
        self.t0 = workday
        self.resources: dict[str, _Res] = {}
        self.heap: list[tuple[int, int, str, str]] = []
        self._seq = 0
        self.ctx: dict[str, _Ctx] = {}

        for i in range(1, facility.soak_bins + 1):
            self._add(f"SOAK-{i}", "soak", f"浸泡工位 {i}")
        for m in facility.machines:
            self._add(m.machine_id, "machine", m.name, m)
            for k in range(1, m.stew_slots + 1):
                self._add(f"STEW:{m.machine_id}#{k}", "stew",
                          f"{m.name} 另炖位{k}")
        for i in range(1, facility.pack_stations + 1):
            self._add(f"PACK-{i}", "pack", f"分装台 {i}")

    def _add(self, name, kind, label, machine: Machine | None = None):
        self.resources[name] = _Res(name, kind, label)

    def _emit(self, at: int, event: str, rx_no: str):
        self._seq += 1
        heapq.heappush(self.heap, (at, self._seq, event, rx_no))

    def _iso(self, minute: int) -> str:
        return (self.t0 + timedelta(minutes=minute)).strftime("%Y-%m-%d %H:%M")

    def _occupy(self, res_name: str, start: int, end: int, ctx: _Ctx,
                step: str, label: str, note: str = "") -> Segment:
        res = self.resources[res_name]
        seg = Segment(ctx.rx.rx_no, step, label, self._iso(start),
                      self._iso(end), note)
        res.segments.append(seg)
        res.idle_at = max(res.idle_at, end)
        return seg

    def _pick_resource(self, kind: str, ready_at: int,
                       capacity_g: float | None = None) -> str:
        """选当前最早空闲的资源；煎药机需满足容量，容量满足时选小机（大机留给大方）。"""
        candidates = [r for r in self.resources.values() if r.kind == kind]
        if kind == "machine":
            machines = {m.machine_id: m for m in self.facility.machines}
            eligible = [r for r in candidates
                        if machines[r.name].capacity_g >= capacity_g]
            if not eligible:
                # 超容量：挂最大机并告警，由人工分锅
                biggest = max(self.facility.machines, key=lambda m: m.capacity_g)
                return biggest.machine_id
            eligible.sort(key=lambda r: (
                max(r.idle_at, ready_at),
                machines[r.name].capacity_g,
                r.name,
            ))
            return eligible[0].name
        candidates.sort(key=lambda r: (max(r.idle_at, ready_at), r.name))
        return candidates[0].name

    # ---------------- 事件处理 ----------------

    def _on_arrival(self, ctx: _Ctx, now: int):
        ctx.arrived = True
        rx = ctx.rx
        plan = ctx.plan
        ctx.started_at = now

        # 另炖与主流程并行，到达即申请炖位
        if plan.lingdun_items:
            ctx.stew_done = False
            slot = self._pick_resource("stew", now)
            start = max(now, self.resources[slot].idle_at)
            end = start + P.STEW_MINUTES
            self._occupy(slot, start, end, ctx, "stew",
                         P.STEP_META["stew"]["label"],
                         plan.stew_steps[0].note)
            ctx.steps_out.append(Step(
                step="stew", label=P.STEP_META["stew"]["label"],
                start=start, end=end, duration=P.STEW_MINUTES,
                note=plan.stew_steps[0].note, resource=slot,
            ))
            self._emit(end, "stew_done", rx.rx_no)

        # 免浸泡方（全矿石贝壳）直接等机器
        soak_steps = [s for s in plan.steps if s.step == "soak"]
        if not soak_steps:
            ctx.soak_done = True
            ctx.machine_ready = now
            self._emit(now, "try_machine", rx.rx_no)
        else:
            bin_name = self._pick_resource("soak", now)
            start = max(now, self.resources[bin_name].idle_at)
            end = start + soak_steps[0].duration
            self._occupy(bin_name, start, end, ctx, "soak",
                         P.STEP_META["soak"]["label"], soak_steps[0].note)
            ctx.steps_out.append(Step(
                step="soak", label=P.STEP_META["soak"]["label"],
                start=start, end=end, duration=soak_steps[0].duration,
                note=soak_steps[0].note, resource=bin_name,
            ))
            self._emit(end, "soak_done", rx.rx_no)

    def _on_soak_done(self, ctx: _Ctx, now: int):
        ctx.soak_done = True
        ctx.machine_ready = now
        self._emit(now, "try_machine", ctx.rx.rx_no)

    def _on_stew_done(self, ctx: _Ctx, now: int):
        ctx.stew_done = True
        if ctx.pack_pending:
            self._emit(now, "try_pack", ctx.rx.rx_no)

    def _run_machine(self, ctx: _Ctx, start: int):
        """主锅全流程：先煎 → 主煎 → 滤 → 二煎 → 滤 → (浓缩)。"""
        rx, plan = ctx.rx, ctx.plan
        machine = next(m for m in self.facility.machines
                       if m.machine_id == ctx.machine_resource)

        if plan.pot_weight_g > machine.capacity_g:
            ctx.warnings.append(
                f"{machine.machine_id} 容量 {machine.capacity_g}g 小于进锅重量 "
                f"{plan.pot_weight_g:.0f}g，排程仅占位，需人工分锅"
            )

        planned = {s.step: s for s in plan.steps}
        ordered = ["prefry", "first_boil", "drain1",
                   "second_boil", "drain2"]
        cursor = start
        for key in ordered:
            if key not in planned:
                continue
            src = planned[key]
            end = cursor + src.duration
            self._occupy(ctx.machine_resource, cursor, end, ctx,
                         key, src.label, src.note)
            ctx.steps_out.append(Step(
                step=key, label=src.label, start=cursor, end=end,
                duration=src.duration, note=src.note,
                resource=ctx.machine_resource,
            ))
            cursor = end

        # ---- 按本机蒸发速率核算实际出液 ----
        boil_minutes = (
            planned["first_boil"].duration + planned["second_boil"].duration
        )
        evaporated = boil_minutes * machine.evaporation_ml_min
        actual_yield = max(0, plan.total_yield_ml - int(round(evaporated)))
        # 另炖液在分装前兑入，参与总量平衡
        stew_ml = plan.stew_water_ml - int(plan.stew_water_ml * 0.4) \
            if plan.lingdun_items else 0
        combined = actual_yield + stew_ml

        if actual_yield < plan.target_ml * P.LOW_YIELD_THRESHOLD:
            ctx.warnings.append(
                f"预计出液 {actual_yield}mL 低于目标 "
                f"{plan.target_ml}mL 的 95%，建议二煎酌情补加水"
            )

        # ---- 浓缩判定：合并液量超过目标上限才浓缩 ----
        upper = plan.target_ml * (1 + P.YIELD_TOLERANCE)
        if combined > upper:
            excess = int(round(combined - plan.target_ml))
            conc_min = max(P.CONCENTRATE_MIN_MINUTES,
                           math.ceil(excess / machine.concentration_ml_min))
            end = cursor + conc_min
            note = f"蒸发多余药液约 {excess}mL，浓缩至目标 {plan.target_ml}mL"
            self._occupy(ctx.machine_resource, cursor, end, ctx,
                         "concentrate", P.STEP_META["concentrate"]["label"], note)
            ctx.steps_out.append(Step(
                step="concentrate", label=P.STEP_META["concentrate"]["label"],
                start=cursor, end=end, duration=conc_min,
                note=note, resource=ctx.machine_resource,
            ))
            plan.concentrate_ml = excess
            cursor = end
            plan.total_yield_ml = plan.target_ml
        else:
            plan.total_yield_ml = combined

        # 分装前准备（烊化在此期间进行）
        pack_step = planned["pack"]
        if plan.yanghua_items:
            pack_step.note += f"；另留 {P.YANGHUA_MINUTES} 分钟烊化"
            pack_step.duration += P.YANGHUA_MINUTES

        ctx.pack_ready = cursor
        ctx.pack_pending = True
        self._emit(cursor, "try_pack", rx.rx_no)

    def _on_try_machine(self, ctx: _Ctx, now: int):
        if ctx.machine_pending or not (ctx.arrived and ctx.soak_done):
            return
        ctx.machine_pending = True
        res = self._pick_resource("machine", max(now, ctx.machine_ready),
                                  ctx.plan.pot_weight_g)
        start = max(now, ctx.machine_ready, self.resources[res].idle_at)
        ctx.machine_resource = res
        self._run_machine(ctx, start)

    def _on_try_pack(self, ctx: _Ctx, now: int):
        if not (ctx.pack_pending and ctx.stew_done):
            return
        ctx.pack_pending = False
        plan = ctx.plan
        pack_step = next(s for s in plan.steps if s.step == "pack")
        res = self._pick_resource("pack", max(now, ctx.pack_ready))
        start = max(now, ctx.pack_ready, self.resources[res].idle_at)
        end = start + pack_step.duration
        self._occupy(res, start, end, ctx, "pack",
                     P.STEP_META["pack"]["label"], pack_step.note)
        ctx.steps_out.append(Step(
            step="pack", label=P.STEP_META["pack"]["label"],
            start=start, end=end, duration=pack_step.duration,
            note=pack_step.note, resource=res,
        ))
        ctx.finished_at = end
        self._emit(end, "rx_done", ctx.rx.rx_no)

    # ---------------- 主循环 ----------------

    def run(self, prescriptions: list[Prescription]) -> BoardData:
        for rx in sorted(prescriptions, key=lambda r: (r.arrival_offset, r.rx_no)):
            plan = plan_prescription(rx, self.facility)
            self.ctx[rx.rx_no] = _Ctx(rx=rx, plan=plan,
                                      warnings=list(plan.warnings))
            self._emit(rx.arrival_offset, "arrival", rx.rx_no)

        while self.heap:
            now, _, event, rx_no = heapq.heappop(self.heap)
            ctx = self.ctx[rx_no]
            if event == "arrival":
                self._on_arrival(ctx, now)
            elif event == "soak_done":
                self._on_soak_done(ctx, now)
            elif event == "stew_done":
                self._on_stew_done(ctx, now)
            elif event == "try_machine":
                self._on_try_machine(ctx, now)
            elif event == "try_pack":
                self._on_try_pack(ctx, now)
            elif event == "rx_done":
                pass

        return self._build_data()

    def _build_data(self) -> BoardData:
        timelines = []
        for res in self.resources.values():
            timelines.append(ResourceTimeline(
                resource=res.name, kind=res.kind, name=res.label,
                segments=res.segments,
            ))

        rx_schedules = []
        horizon_end = 0
        for rx_no, ctx in self.ctx.items():
            ctx.steps_out.sort(key=lambda s: (s.start, s.step))
            horizon_end = max(horizon_end, ctx.finished_at or 0)
            rx_schedules.append(RxSchedule(
                rx_no=rx_no,
                patient_code=ctx.rx.patient_code,
                department=ctx.rx.department,
                arrival=self._iso(ctx.rx.arrival_offset),
                start=self._iso(ctx.started_at) if ctx.started_at is not None else None,
                end=self._iso(ctx.finished_at) if ctx.finished_at is not None else None,
                makespan_min=ctx.finished_at - ctx.rx.arrival_offset
                if ctx.finished_at is not None else None,
                status_at_generation="done",
                bag_count=ctx.plan.bag_count,
                bag_ml=ctx.plan.bag_ml,
                steps=ctx.steps_out,
                warnings=ctx.warnings,
            ))

        return BoardData(
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            workday=self.t0.strftime("%Y-%m-%d"),
            horizon_start=self._iso(0),
            horizon_end=self._iso(horizon_end + 10),
            facility={
                "soak_bins": self.facility.soak_bins,
                "pack_stations": self.facility.pack_stations,
                "machines": [
                    {
                        "machine_id": m.machine_id,
                        "name": m.name,
                        "capacity_g": m.capacity_g,
                        "evaporation_ml_min": m.evaporation_ml_min,
                        "concentration_ml_min": m.concentration_ml_min,
                        "stew_slots": m.stew_slots,
                    }
                    for m in self.facility.machines
                ],
            },
            prescriptions=[
                {
                    "rx_no": c.rx.rx_no,
                    "patient_code": c.rx.patient_code,
                    "department": c.rx.department,
                    "doses": c.rx.doses,
                    "times_per_day": c.rx.times_per_day,
                    "pediatric": c.rx.pediatric,
                    "arrival": self._iso(c.rx.arrival_offset),
                    "arrival_offset": c.rx.arrival_offset,
                    "notes": c.rx.notes,
                    "items": [
                        {"name": i.name, "weight_g": i.weight_g,
                         "mark": i.mark, "cls": i.cls,
                         "catalog_known": i.catalog_known}
                        for i in c.rx.items
                    ],
                }
                for c in self.ctx.values()
            ],
            plans=[self._plan_dict(c.plan) for c in self.ctx.values()],
            timelines=[
                {
                    "resource": t.resource, "kind": t.kind,
                    "name": t.name,
                    "segments": [s.__dict__ for s in t.segments],
                }
                for t in timelines
            ],
            rx_schedules=[
                {
                    **{k: v for k, v in s.__dict__.items() if k != "steps"},
                    "steps": [st.__dict__ for st in s.steps],
                }
                for s in rx_schedules
            ],
        )

    def _plan_dict(self, plan: ProcessPlan) -> dict:
        d = plan.__dict__.copy()
        d["steps"] = [s.__dict__ for s in plan.steps]
        d["stew_steps"] = [s.__dict__ for s in plan.stew_steps]
        return d
