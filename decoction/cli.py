"""命令行入口。

用法
----
生成看板数据（默认输出到 web/data/board-data.json，页面直接读取）：
    python -m decoction.cli build -p data/prescriptions.json -f data/facility.json

生成单文件看板（数据内嵌，发给别人双击即看）：
    python -m decoction.cli single-html -p ... -f ... -o dashboard-standalone.html

只看某张处方的工艺计算结果：
    python -m decoction.cli inspect -p ... -f ... --rx-no RX2026120201
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .io import load_facility, load_prescriptions
from .planner import plan_prescription
from .scheduler import Scheduler

WORKDAY_HOUR = 8  # 当日开班 08:00，arrival_offset 相对此时刻


def _workday(day: str | None) -> datetime:
    if day:
        return datetime.strptime(day, "%Y-%m-%d").replace(hour=WORKDAY_HOUR)
    return datetime.now().replace(hour=WORKDAY_HOUR, minute=0,
                                  second=0, microsecond=0)


def _board_to_json(board) -> str:
    def default(o):
        return asdict(o)
    return json.dumps(asdict(board), ensure_ascii=False, indent=2,
                      default=default)


def cmd_build(args):
    facility = load_facility(args.facility)
    prescriptions = load_prescriptions(args.prescriptions)
    board = Scheduler(facility, _workday(args.day)).run(prescriptions)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = _board_to_json(board)
    out.write_text(payload, encoding="utf-8")
    # 同步输出 <script> 数据文件：双击 HTML（file://）时浏览器禁止
    # fetch/XHR 读本地 JSON，但 <script src> 不受限，看板优先读它
    js_out = out.parent / "board-data.js"
    js_out.write_text(
        "// 由 decoction.cli build 自动生成，请勿手改\n"
        "window.BOARD_DATA = " + payload + ";\n",
        encoding="utf-8",
    )
    print(f"已生成看板数据: {out} 与 {js_out}（{len(prescriptions)} 张处方，"
          f"时间窗 {board.horizon_start} ~ {board.horizon_end}）")


def cmd_single_html(args):
    facility = load_facility(args.facility)
    prescriptions = load_prescriptions(args.prescriptions)
    board = Scheduler(facility, _workday(args.day)).run(prescriptions)
    payload = _board_to_json(board)
    tpl = Path(__file__).parent.parent / "web" / "index.html"
    html = tpl.read_text(encoding="utf-8")
    # 单文件模式移除外部数据脚本，全部走内嵌数据，避免 404
    import re
    html = re.sub(
        r'<script src="data/board-data\.js"[^>]*></script>\s*', "", html)
    marker = "/*__EMBEDDED_DATA__*/null"
    if marker not in html:
        raise SystemExit("index.html 缺少数据嵌入占位符，无法生成单文件")
    # JSON 里 </script> 转义，防止破坏脚本块
    safe = payload.replace("</", "<\\/")
    html = html.replace(marker, "/*__EMBEDDED_DATA__*/" + safe)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"已生成单文件看板: {out}")


def cmd_inspect(args):
    facility = load_facility(args.facility)
    prescriptions = load_prescriptions(args.prescriptions)
    target = next((r for r in prescriptions if r.rx_no == args.rx_no), None)
    if target is None:
        raise SystemExit(f"找不到处方 {args.rx_no}")
    plan = plan_prescription(target, facility)
    print(f"处方 {plan.rx_no}  患者 {target.patient_code}  科室 {target.department}")
    print(f"帖数 {target.doses}  每日 {target.times_per_day} 次  "
          f"分装 {plan.bag_count} 袋 × {plan.bag_ml}mL（目标 {plan.target_ml}mL）")
    print(f"总投料 {plan.batch_weight_g}g，进锅 {plan.pot_weight_g}g")
    print(f"头煎加水 {plan.first_water_ml}mL，二煎加水 {plan.second_water_ml}mL，"
          f"预计毛出液 {plan.total_yield_ml}mL")
    if plan.lingdun_items:
        print(f"另炖: {'、'.join(plan.lingdun_items)}，加水 {plan.stew_water_ml}mL")
    if plan.baojian_items:
        print(f"包煎: {'、'.join(plan.baojian_items)}")
    if plan.yanghua_items:
        print(f"烊化: {'、'.join(plan.yanghua_items)}")
    if plan.chongfu_items:
        print(f"冲服: {'、'.join(plan.chongfu_items)}（{plan.powder_bags} 小袋）")
    print("工序:")
    for s in plan.steps:
        t = f"{s.start:>3}-{s.end:<3} 分钟" if s.start is not None else "    待排程   "
        print(f"  {t}  {s.label}  {s.note}")
    for w in plan.warnings:
        print(f"  [告警] {w}", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="decoction", description="中医院代煎中心工艺与排程引擎")
    sub = parser.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="生成看板 JSON 数据")
    b.add_argument("-p", "--prescriptions", required=True)
    b.add_argument("-f", "--facility", required=True)
    b.add_argument("-o", "--out", default="web/data/board-data.json")
    b.add_argument("--day", help="工作日 YYYY-MM-DD，默认今天")
    b.set_defaults(func=cmd_build)

    s = sub.add_parser("single-html", help="生成数据内嵌的单文件看板")
    s.add_argument("-p", "--prescriptions", required=True)
    s.add_argument("-f", "--facility", required=True)
    s.add_argument("-o", "--out", default="dashboard-standalone.html")
    s.add_argument("--day", help="工作日 YYYY-MM-DD，默认今天")
    s.set_defaults(func=cmd_single_html)

    i = sub.add_parser("inspect", help="打印单张处方工艺细节")
    i.add_argument("-p", "--prescriptions", required=True)
    i.add_argument("-f", "--facility", required=True)
    i.add_argument("--rx-no", required=True)
    i.set_defaults(func=cmd_inspect)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
