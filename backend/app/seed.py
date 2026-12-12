"""Repeatable seed. ALL DATA IS FICTIONAL / SYNTHETIC DEMONSTRATION DATA.
Run: python -m app.seed [--reset]"""
import sys

from .store import Store

SYN = {"synthetic": True}


def _m(id, name, type_, loc, status, specs):
    return {"id": id, "name": name, "type": type_, "location": loc, "status": status, "specs": specs, **SYN}


MACHINES = [
    _m("M-101", "Hydraulic Press", "press", "Bay A / Line 1", "operational",
       {"manufacturer": "Fictional Heavy Works", "model": "HP-400", "rated_pressure_bar": 250,
        "motor_kw": 22, "oil_type": "ISO VG 46", "commissioned": "2019-04-12"}),
    _m("M-102", "Centrifugal Pump", "pump", "Utility Room / Cooling Loop", "operational",
       {"manufacturer": "Fictional Flow Systems", "model": "CP-75", "flow_m3h": 120, "head_m": 45,
        "motor_kw": 15, "max_bearing_temp_c": 85, "seal_type": "mechanical", "commissioned": "2020-09-01"}),
    _m("M-103", "CNC Milling Machine", "cnc", "Bay B / Cell 3", "operational",
       {"manufacturer": "Fictional Precision Tools", "model": "VMC-650", "spindle_rpm_max": 12000,
        "axes": 3, "coolant": "water-soluble", "commissioned": "2021-02-18"}),
    _m("M-104", "Industrial Compressor", "compressor", "Compressor House", "maintenance",
       {"manufacturer": "Fictional Air Co", "model": "SC-90", "discharge_bar": 8.5, "motor_kw": 55,
        "max_discharge_temp_c": 110, "commissioned": "2018-11-30"}),
    _m("M-105", "Conveyor Motor", "motor", "Packing Line 2", "operational",
       {"manufacturer": "Fictional Drives", "model": "CM-11", "motor_kw": 11, "rpm": 1450,
        "max_winding_temp_c": 130, "commissioned": "2022-06-07"}),
]

HISTORY = [
    ("H-1", "M-102", "2026-08-14", "Replaced drive-end bearing after elevated vibration.", "Technician T-02", "bearing"),
    ("H-2", "M-102", "2026-10-02", "Reported overheating at drive end; coolant flow restricted by debris. Strainer cleaned.", "Technician T-01", "overheating"),
    ("H-3", "M-102", "2026-11-05", "Mechanical seal weeping slightly; monitored, no action.", "Technician T-02", "seal"),
    ("H-4", "M-101", "2026-09-10", "Hydraulic oil and filter changed.", "Technician T-03", "routine"),
    ("H-5", "M-103", "2026-10-21", "Spindle belt tension adjusted.", "Technician T-03", "routine"),
    ("H-6", "M-104", "2026-11-20", "Intake filter replaced; discharge temperature high; under inspection.", "Technician T-01", "overheating"),
    ("H-7", "M-105", "2026-07-30", "Gearbox oil topped up.", "Technician T-02", "routine"),
]

MANUALS = [
    ("MAN-102-1", "M-102", "Troubleshooting: Overheating", "pump overheating overheat high temperature bearing hot casing warm",
     "Drive-end temperature above 85 C indicates a fault. Probable causes in order of frequency: (1) restricted coolant/process flow (blocked strainer), (2) bearing wear or lubricant degradation, (3) misalignment of pump and motor shaft, (4) dry running due to loss of suction. Verify flow and strainer state before assuming bearing failure."),
    ("MAN-102-2", "M-102", "Troubleshooting: Unusual Noise", "noise noisy sound grinding rattle knocking cavitation vibration squeal",
     "Grinding or rattling noise typically indicates bearing wear or cavitation. High-pitched squeal suggests bearing lubrication failure. Gravel-like crackling suggests cavitation from low suction pressure. Combined overheating and noise raises the likelihood of bearing damage."),
    ("MAN-102-3", "M-102", "Safety: Hot Equipment and Escalation", "safety hazard overheating overheat hot escalate shutdown lockout burn",
     "SAFETY: If casing or bearing housing is too hot to touch, do not approach. Follow site stop procedure only if trained and authorised. Do not open the casing while hot or pressurised. Report to the shift supervisor immediately; maintenance by a qualified technician only after lockout/tagout."),
    ("MAN-102-4", "M-102", "Recommended Spares", "bearing seal spare parts replacement kit strainer gasket",
     "Drive-end bearing 6309-2RS, mechanical seal kit MS-75, and strainer gasket SG-75 are the common service spares for the CP-75."),
    ("MAN-101-1", "M-101", "Troubleshooting: Pressure Loss", "pressure loss hydraulic leak slow ram",
     "Slow ram or pressure loss: check oil level, filter differential pressure, and hose fittings for leaks. Never inspect leaks by hand; high-pressure fluid injection is a serious hazard."),
    ("MAN-103-1", "M-103", "Troubleshooting: Spindle Noise", "spindle noise vibration chatter belt",
     "Spindle chatter or whining: check belt tension, tool holder seating and spindle bearing condition."),
    ("MAN-104-1", "M-104", "Troubleshooting: High Discharge Temperature", "compressor overheating overheat discharge temperature cooler fan oil",
     "Discharge temperature above 110 C: check oil level, oil cooler fouling, intake filter and cooling fan operation. Stop and escalate if temperature continues to rise."),
    ("MAN-105-1", "M-105", "Troubleshooting: Motor Heating", "motor overheating overheat winding vibration belt overload",
     "Winding temperature above 130 C: check for overload, blocked ventilation, and worn bearings. Isolate power before any inspection."),
]

# id, name, part number, qty, reorder level, compatible machines
PARTS = [
    ("P-6309", "Bearing 6309-2RS", "BRG-6309-2RS", 4, 2, ["M-102"]),
    ("P-MS75", "Mechanical Seal Kit MS-75", "SEAL-MS75", 0, 1, ["M-102"]),
    ("P-SG75", "Strainer Gasket SG-75", "GSK-SG75", 12, 4, ["M-102"]),
    ("P-HF46", "Hydraulic Filter Element", "FLT-HF46", 6, 3, ["M-101"]),
    ("P-HO46", "Hydraulic Oil ISO VG 46 (20L)", "OIL-VG46-20", 9, 4, ["M-101"]),
    ("P-SB12", "Spindle Drive Belt", "BLT-SB12", 2, 2, ["M-103"]),
    ("P-CF90", "Compressor Intake Filter", "FLT-SC90", 3, 2, ["M-104"]),
    ("P-CO90", "Compressor Oil Cooler Fan", "FAN-SC90", 1, 1, ["M-104"]),
    ("P-MB11", "Motor Bearing 6206", "BRG-6206", 8, 3, ["M-105"]),
]

TECHS = [("T-01", "Asha Rao", ["pump", "compressor"]), ("T-02", "Vikram Shetty", ["pump", "motor"]),
         ("T-03", "Meera Nair", ["press", "cnc"])]

USERS = [
    ("worker1", "Ravi Kumar", "worker", "worker123"),
    ("worker2", "Sunita Patil", "worker", "worker123"),
    ("supervisor1", "Priya Menon", "supervisor", "super123"),
]


def part_status(qty: int, reorder: int) -> str:
    return "out_of_stock" if qty <= 0 else "low_stock" if qty <= reorder else "in_stock"


def seed(store: Store, reset: bool = False) -> dict:
    from .auth import hash_password
    if reset:
        store.clear()
    for m in MACHINES:
        store.put("machines", m["id"], m)
    for id, mid, date, summary, by, cat in HISTORY:
        store.put("maintenance_history", id, {"id": id, "machine_id": mid, "date": date, "summary": summary,
                                              "performed_by": by, "category": cat, **SYN})
    for id, mid, title, kw, text in MANUALS:
        store.put("manuals", id, {"id": id, "machine_id": mid, "title": title, "keywords": kw, "text": text,
                                  "source": f"SYNTHETIC-MANUAL/{mid}/{title}", **SYN})
    for id, name, pn, qty, reorder, compat in PARTS:
        store.put("spare_parts", id, {"id": id, "name": name, "part_number": pn, "quantity": qty,
                                      "reorder_level": reorder, "compatible_machines": compat,
                                      "status": part_status(qty, reorder), **SYN})
    for id, name, skills in TECHS:
        store.put("technicians", id, {"id": id, "name": name, "skills": skills, "available": True, **SYN})
    for uid, name, role, pw in USERS:
        store.put("users", uid, {"uid": uid, "name": name, "role": role, "password_hash": hash_password(pw), **SYN})
    return {c: len(store.list(c)) for c in
            ["machines", "maintenance_history", "manuals", "spare_parts", "technicians", "users"]}


if __name__ == "__main__":
    from .deps import build_store
    print(seed(build_store(), reset="--reset" in sys.argv))
