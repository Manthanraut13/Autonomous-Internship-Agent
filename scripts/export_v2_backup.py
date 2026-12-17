"""
scripts/export_v2_backup.py
---------------------------
Export legacy v2 `jobs` (or `jobs_v2_legacy`) and `pipeline_runs` (or
`pipeline_runs_v2_legacy`) to JSON and formula-sanitized CSV before v3 cutover.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from sqlalchemy import inspect, text
from db.database import get_engine
from tools.csv_exporter import _sanitize_cell


def _serialize_row(row: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, datetime):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def export_v2_tables(out_dir: str) -> Dict[str, Any]:
    """Export v2 jobs and pipeline_runs tables to JSON and sanitized CSV."""
    engine = get_engine()
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    jobs_table = "jobs_v2_legacy" if "jobs_v2_legacy" in tables else ("jobs" if "jobs" in tables else None)
    runs_table = (
        "pipeline_runs_v2_legacy"
        if "pipeline_runs_v2_legacy" in tables
        else ("pipeline_runs" if "pipeline_runs" in tables else None)
    )

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    counts = {"jobs": 0, "pipeline_runs": 0, "out_dir": str(out_path)}

    with engine.connect() as conn:
        for label, table_name in (("jobs", jobs_table), ("pipeline_runs", runs_table)):
            if not table_name:
                continue
            rows = [
                _serialize_row(dict(r._mapping))
                for r in conn.execute(text(f"SELECT * FROM {table_name}"))
            ]
            counts[label] = len(rows)

            json_file = out_path / f"{label}_v2.json"
            json_file.write_text(json.dumps(rows, indent=2), encoding="utf-8")

            if rows:
                csv_file = out_path / f"{label}_v2.csv"
                headers = list(rows[0].keys())
                with csv_file.open("w", newline="", encoding="utf-8") as fh:
                    writer = csv.writer(fh)
                    writer.writerow(headers)
                    for row in rows:
                        writer.writerow([_sanitize_cell(row.get(h)) for h in headers])

    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Export v2 database tables before v3 migration.")
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    parser.add_argument("--out-dir", default=f"backups/v2_export_{ts}", help="Output directory")
    args = parser.parse_args()

    result = export_v2_tables(args.out_dir)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
