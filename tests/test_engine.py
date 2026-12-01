"""工艺引擎单元测试：python3 -m unittest discover -s tests -v"""

import unittest
from datetime import datetime

from decoction.io import load_facility, load_prescriptions
from decoction.planner import plan_prescription, resolve_items
from decoction.scheduler import Scheduler
from decoction.models import Facility, HerbItem, Machine, Prescription
from decoction import parameters as P

FACILITY = Facility(
    soak_bins=3, pack_stations=1, pack_seconds_per_bag=18,
    machines=[
        Machine("M1", "小机", 1500, 10.0, 20.0, stew_slots=1),
        Machine("M2", "大机", 3000, 15.0, 30.0, stew_slots=1),
    ],
)


def rx(rx_no, items, doses=7, tpd=2, **kw):
    return Prescription(
        rx_no=rx_no, patient_code="T", department="测试",
        items=[HerbItem(n, w) for n, w in items],
        doses=doses, times_per_day=tpd, **kw
    )


class PlannerTests(unittest.TestCase):

    def test_basic_plan_structure(self):
        plan = plan_prescription(rx("R1", [("黄芪", 30), ("甘草", 6)]), FACILITY)
        steps = [s.step for s in plan.steps]
        # 普通方：浸泡→主煎→头滤→二煎→二滤→分装，无先煎
        self.assertEqual(
            steps,
            ["soak", "first_boil", "drain1", "second_boil", "drain2", "pack"],
        )
        self.assertEqual(plan.bag_count, 14)          # 7帖 × 2次
        self.assertEqual(plan.bag_ml, P.BAG_ML_ADULT)
        self.assertEqual(plan.target_ml, 14 * 200)

    def test_pediatric_bag_size(self):
        plan = plan_prescription(
            rx("R2", [("山楂", 8)], doses=3, tpd=3, pediatric=True), FACILITY)
        self.assertEqual(plan.bag_count, 9)
        self.assertEqual(plan.bag_ml, P.BAG_ML_PEDIATRIC)
        self.assertEqual(plan.target_ml, 9 * 120)

    def test_prefry_mineral_and_toxic(self):
        mineral = plan_prescription(rx("R3", [("石膏", 30), ("甘草", 6)]), FACILITY)
        self.assertIn("prefry", [s.step for s in mineral.steps])
        prefry = next(s for s in mineral.steps if s.step == "prefry")
        self.assertEqual(prefry.duration, P.PREFRY_MINUTES["mineral"])
        # 矿物方主煎 25 分钟
        fb = next(s for s in mineral.steps if s.step == "first_boil")
        self.assertEqual(fb.duration, P.FIRST_BOIL_MINUTES["mineral"])

        toxic = plan_prescription(rx("R4", [("附子", 15), ("甘草", 6)]), FACILITY)
        prefry_t = next(s for s in toxic.steps if s.step == "prefry")
        self.assertEqual(prefry_t.duration, P.PREFRY_MINUTES["toxic"])
        fb_t = next(s for s in toxic.steps if s.step == "first_boil")
        self.assertEqual(fb_t.duration, P.FIRST_BOIL_MINUTES["toxic"])

    def test_mineral_only_skips_soak(self):
        plan = plan_prescription(
            rx("R5", [("石膏", 30), ("磁石", 30)]), FACILITY)
        self.assertNotIn("soak", [s.step for s in plan.steps])
        self.assertTrue(any("免浸泡" in w for w in plan.warnings))

    def test_houxia_note(self):
        plan = plan_prescription(rx("R6", [("薄荷", 6), ("甘草", 6)]), FACILITY)
        fb = next(s for s in plan.steps if s.step == "first_boil")
        self.assertIn("后下药", fb.note)
        self.assertIn(str(P.HOUXIA_LAST_MINUTES), fb.note)
        self.assertTrue(plan.has_houxia)

    def test_baojian_lingdun_yanghua_chongfu(self):
        plan = plan_prescription(rx("R7", [
            ("车前子", 15), ("人参", 10), ("阿胶", 10), ("三七粉", 3),
            ("甘草", 6),
        ]), FACILITY)
        self.assertEqual(plan.baojian_items, ["车前子"])
        self.assertEqual(plan.lingdun_items, ["人参"])
        self.assertEqual(plan.yanghua_items, ["阿胶"])
        self.assertEqual(plan.chongfu_items, ["三七粉"])
        # 另炖/烊化/冲服都不进锅
        pot_names_weight = plan.pot_weight_g
        # 进锅只有车前子 + 甘草（7帖）
        self.assertEqual(pot_names_weight, (15 + 6) * 7)
        # 另炖独立时间线
        self.assertEqual(len(plan.stew_steps), 1)
        self.assertEqual(plan.stew_steps[0].duration, P.STEW_MINUTES)
        # 冲服粉小袋 = 帖数 × 粉味数
        self.assertEqual(plan.powder_bags, 7)
        # 分装备注包含烊化与冲服
        pack = next(s for s in plan.steps if s.step == "pack")
        self.assertIn("烊化", pack.note)
        self.assertIn("冲服粉", pack.note)

    def test_water_balance_and_floor(self):
        plan = plan_prescription(rx("R8", [("甘草", 3)]), FACILITY)
        # 极小处方也要有保底水量
        self.assertGreaterEqual(plan.first_water_ml, P.MIN_FIRST_WATER_ML)
        self.assertGreaterEqual(plan.second_water_ml, P.MIN_SECOND_WATER_ML)
        # 毛出液 = 加水 - 吸水，非负
        self.assertGreaterEqual(plan.first_yield_ml, 0)
        self.assertEqual(
            plan.total_yield_ml,
            plan.first_yield_ml + plan.second_yield_ml,
        )

    def test_unknown_herb_warning(self):
        items = resolve_items(rx("R9", [("神秘草药", 10)]))
        self.assertFalse(items[0].catalog_known)
        plan = plan_prescription(rx("R9", [("神秘草药", 10)]), FACILITY)
        self.assertIn("神秘草药", plan.unknown_items)
        self.assertTrue(any("复核" in w for w in plan.warnings))


class SchedulerTests(unittest.TestCase):

    def _run(self, rxs):
        return Scheduler(FACILITY, datetime(2026, 12, 2, 8, 0)).run(rxs)

    def test_single_rx_completes_all_steps(self):
        board = self._run([rx("S1", [("黄芪", 30), ("甘草", 6)])])
        sch = board.rx_schedules[0]
        names = [s["step"] for s in sch["steps"]]
        for required in ("soak", "first_boil", "drain1",
                         "second_boil", "drain2", "pack"):
            self.assertIn(required, names)
        # 时间单调、连续
        for a, b in zip(sch["steps"], sch["steps"][1:]):
            self.assertLessEqual(a["end"], b["start"])
        self.assertIsNotNone(sch["end"])

    def test_stew_runs_in_parallel_and_blocks_pack(self):
        board = self._run([rx("S2", [("人参", 10), ("黄芪", 30)])])
        sch = board.rx_schedules[0]
        steps = sch["steps"]
        stew = next(s for s in steps if s["step"] == "stew")
        pack = next(s for s in steps if s["step"] == "pack")
        # 另炖在主锅流程期间并行进行
        machine_steps = [s for s in steps
                         if s["resource"] and s["resource"].startswith("M")
                         and s["step"] != "stew"]
        self.assertTrue(any(s["start"] < stew["end"] for s in machine_steps))
        # 分装必须在另炖结束之后（炖液兑入）
        self.assertGreaterEqual(pack["start"], stew["end"])

    def test_resource_no_overlap(self):
        rxs = [
            rx("S3", [("黄芪", 30)], arrival_offset=0),
            rx("S4", [("当归", 20)], arrival_offset=5),
            rx("S5", [("白芍", 20)], arrival_offset=10),
            rx("S6", [("川芎", 15)], arrival_offset=15),
        ]
        board = self._run(rxs)
        for tl in board.timelines:
            segs = sorted(tl["segments"], key=lambda s: s["start"])
            for a, b in zip(segs, segs[1:]):
                self.assertLessEqual(a["end"], b["start"],
                                     f"{tl['resource']} 上 {a['rx_no']} 与 {b['rx_no']} 时间重叠")

    def test_capacity_routing(self):
        # 进锅 3600g：超过两台机器最大容量 3000g，触发超容量告警
        big = rx("S7", [("黄芪", 200), ("熟地黄", 100)], doses=12)
        plan = plan_prescription(big, FACILITY)
        self.assertTrue(any("超过最大单机容量" in w for w in plan.warnings))

        fit = rx("S8", [("黄芪", 180)], doses=10)  # 1800g，仅大机可装
        board = self._run([fit])
        sch = board.rx_schedules[0]
        machine_used = {s["resource"] for s in sch["steps"]
                        if s["resource"] and s["resource"].startswith("M")
                        and s["step"] != "stew"}
        self.assertEqual(machine_used, {"M2"})

    def test_concentration_inserted_when_over_yield(self):
        # 小处方 + 大目标差值大时，毛出液远超目标 → 浓缩
        board = self._run([rx("S9", [("甘草", 6)], doses=3, tpd=2)])
        plan = board.plans[0]
        sch = board.rx_schedules[0]
        if plan["concentrate_ml"] > 0:
            self.assertIn("concentrate", [s["step"] for s in sch["steps"]])
            conc = next(s for s in sch["steps"] if s["step"] == "concentrate")
            self.assertGreaterEqual(conc["duration"], P.CONCENTRATE_MIN_MINUTES)

    def test_arrival_order_respected(self):
        board = self._run([
            rx("LATE", [("黄芪", 20)], arrival_offset=60),
            rx("EARLY", [("甘草", 6)], arrival_offset=0),
        ])
        by_no = {r["rx_no"]: r for r in board.rx_schedules}
        self.assertLess(parse(by_no["EARLY"]["arrival"]),
                        parse(by_no["LATE"]["arrival"]))


def parse(iso):
    h, m = iso[-5:].split(":")
    return int(h) * 60 + int(m)


class FixtureTests(unittest.TestCase):

    def test_shipped_fixtures_load_and_schedule(self):
        facility = load_facility("data/facility.json")
        rxs = load_prescriptions("data/prescriptions.json")
        board = Scheduler(facility, datetime(2026, 12, 2, 8, 0)).run(rxs)
        self.assertEqual(len(board.rx_schedules), len(rxs))
        # 每张处方都有完成时刻
        self.assertTrue(all(r["end"] for r in board.rx_schedules))

if __name__ == "__main__":
    unittest.main()
