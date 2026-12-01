"""处方与设备 JSON 的加载、校验。"""

from __future__ import annotations

import json
from pathlib import Path

from .models import Facility, HerbItem, Machine, Prescription


def _require(obj: dict, keys: tuple[str, ...], where: str):
    for key in keys:
        if key not in obj:
            raise ValueError(f"{where} 缺少必填字段: {key}")


def load_facility(path: str | Path) -> Facility:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    _require(data, ("soak_bins", "pack_stations",
                    "pack_seconds_per_bag", "machines"), "设备配置")
    machines = []
    for i, m in enumerate(data["machines"]):
        _require(m, ("machine_id", "name", "capacity_g",
                     "evaporation_ml_min", "concentration_ml_min"),
                 f"machines[{i}]")
        machines.append(Machine(
            machine_id=str(m["machine_id"]),
            name=str(m["name"]),
            capacity_g=int(m["capacity_g"]),
            evaporation_ml_min=float(m["evaporation_ml_min"]),
            concentration_ml_min=float(m["concentration_ml_min"]),
            stew_slots=int(m.get("stew_slots", 0)),
        ))
    if not machines:
        raise ValueError("设备配置至少需要一台煎药机")
    return Facility(
        soak_bins=int(data["soak_bins"]),
        pack_stations=int(data["pack_stations"]),
        pack_seconds_per_bag=float(data["pack_seconds_per_bag"]),
        machines=machines,
    )


def load_prescriptions(path: str | Path) -> list[Prescription]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("处方文件应为处方对象数组")
    rx_list = []
    seen = set()
    for i, row in enumerate(data):
        where = f"prescriptions[{i}]"
        _require(row, ("rx_no", "patient_code", "department",
                       "items", "doses", "times_per_day"), where)
        rx_no = str(row["rx_no"])
        if rx_no in seen:
            raise ValueError(f"处方号重复: {rx_no}")
        seen.add(rx_no)
        if not isinstance(row["items"], list) or not row["items"]:
            raise ValueError(f"{where} 至少包含一味药")
        items = []
        for j, it in enumerate(row["items"]):
            _require(it, ("name", "weight_g"), f"{where}.items[{j}]")
            w = float(it["weight_g"])
            if w <= 0:
                raise ValueError(f"{where}.items[{j}] 用量必须为正数")
            items.append(HerbItem(name=str(it["name"]), weight_g=w))
        doses = int(row["doses"])
        tpd = int(row["times_per_day"])
        if doses <= 0 or tpd <= 0:
            raise ValueError(f"{where} 帖数与每日次数必须为正整数")
        rx_list.append(Prescription(
            rx_no=rx_no,
            patient_code=str(row["patient_code"]),
            department=str(row["department"]),
            items=items,
            doses=doses,
            times_per_day=tpd,
            pediatric=bool(row.get("pediatric", False)),
            arrival_offset=int(row.get("arrival_offset", 0)),
            notes=str(row.get("notes", "")),
        ))
    return rx_list
