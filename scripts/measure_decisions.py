"""Reproducible pure timings; PostgreSQL API evidence is measured separately.

Run from the repository root with the locked virtual environment. This script
prints a labeled simulated benchmark and never accesses a database or account.
"""

import argparse
from datetime import datetime, timezone
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import statistics
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))


def runtime_info():
    processor = platform.processor() or "Unavailable"
    if platform.system() == "Windows":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                processor = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    return {
        "os": platform.platform(),
        "machine": platform.machine(),
        "processor": processor,
        "logical_cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "packages": {package: version(package) for package in ["fastapi", "sqlalchemy", "psycopg", "numpy", "ortools"]},
    }


def summarize(samples):
    ordered = sorted(samples)
    if not ordered:
        raise ValueError("At least one timing sample is required")

    def percentile(fraction):
        return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]

    return {
        "samples": len(samples),
        "seconds": samples,
        "minimum_seconds": ordered[0],
        "maximum_seconds": ordered[-1],
        "mean_seconds": statistics.mean(samples),
        "median_seconds": statistics.median(samples),
        "p50_seconds": percentile(0.5),
        "p95_seconds": percentile(0.95),
        "p99_seconds": percentile(0.99),
        "percentile_method": "Nearest rank; ceil(percentile * sample_count), one-based",
    }


def seven_criterion_hierarchy():
    return {
        "groups": [
            {"id": "cost", "criterion_ids": ["cost"], "matrix": [[1]]},
            {"id": "quality", "criterion_ids": ["q1", "q2", "q3", "q4"], "matrix": [[1] * 4 for _ in range(4)]},
            {"id": "schedule", "criterion_ids": ["lead"], "matrix": [[1]]},
            {"id": "risk", "criterion_ids": ["risk"], "matrix": [[1]]},
        ],
        "criteria": [
            {"id": "cost", "group": "cost", "direction": "cost"},
            *[{"id": f"q{i}", "group": "quality", "direction": "benefit"} for i in range(1, 5)],
            {"id": "lead", "group": "schedule", "direction": "cost"},
            {"id": "risk", "group": "risk", "direction": "cost"},
        ],
    }


def measure_pure(samples=10, suppliers=20):
    from app import decision

    request = seven_criterion_hierarchy()
    groups = {g["id"]: {"criteria": g["criterion_ids"], "matrix": g["matrix"]} for g in request["groups"]}
    priorities = {"cost": 0.3, "quality": 0.4, "schedule": 0.2, "risk": 0.1}
    offers = [
        {
            "id": f"simulated-supplier-{i:02}",
            "values": {
                "cost": 100000 + i * 5000,
                "q1": 80 + i % 10,
                "q2": 90 - i % 8,
                "q3": 75 + (2 * i) % 10,
                "q4": 82 + i % 7,
                "lead": 20 + i % 6,
                "risk": i % 5,
            },
        }
        for i in range(suppliers)
    ]
    warm = decision.global_weights(priorities, groups)
    criteria = [{**c, "weight": warm["weights"][c["id"]]} for c in request["criteria"]]
    decision.topsis(offers, criteria)
    ahp_times, topsis_times = [], []
    for _ in range(samples):
        started = perf_counter()
        ahp = decision.global_weights(priorities, groups)
        ahp_times.append(perf_counter() - started)
        criteria = [{**c, "weight": ahp["weights"][c["id"]]} for c in request["criteria"]]
        started = perf_counter()
        result = decision.topsis(offers, criteria)
        topsis_times.append(perf_counter() - started)
        if len(result["rankings"]) != suppliers:
            raise RuntimeError("The benchmark did not rank its complete eligible cohort")
    return {
        "classification": "SIMULATED_PURE_CALCULATION_MEASUREMENT",
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime": runtime_info(),
        "dataset": {"suppliers": suppliers, "criteria": 7, "simulated": True},
        "protocol": {
            "warmup_cycles_excluded": 1,
            "transport": "Direct pure Python function calls",
            "disclosure": "Excludes HTTP, authentication, SQL, transactions and persistence; does not by itself establish NFR-04 API performance",
        },
        "ahp": summarize(ahp_times),
        "topsis": summarize(topsis_times),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--suppliers", type=int, default=20)
    args = parser.parse_args()
    if not 10 <= args.samples <= 100 or not 1 <= args.suppliers <= 20:
        parser.error("Use 10..100 samples and 1..20 simulated suppliers")
    print(json.dumps(measure_pure(args.samples, args.suppliers), indent=2))


if __name__ == "__main__":
    main()
