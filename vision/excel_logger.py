from __future__ import annotations

import csv
import json
import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger("vision.logger")


class CsvLogger:
    """Registra inspecciones en CSV y JSONL sin depender de Excel ni macros VBA."""

    def __init__(self, log_dir: str = "logs") -> None:
        base_dir = Path(__file__).resolve().parent
        self.log_dir = Path(log_dir)
        if not self.log_dir.is_absolute():
            self.log_dir = base_dir / self.log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.csv_path = self.log_dir / "inspecciones.csv"
        self.jsonl_path = self.log_dir / "inspecciones.jsonl"
        self._ensure_csv_header()

    def _ensure_csv_header(self) -> None:
        if not self.csv_path.exists():
            with self.csv_path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(
                    [
                        "timestamp",
                        "num_orden",
                        "num_pallet",
                        "parametro",
                        "label",
                        "code",
                        "confidence",
                        "cycle_seconds",
                        "is_mock",
                    ]
                )

    def log_inspection(
        self,
        num_orden: int,
        num_pallet: int,
        parametro: int,
        label: str,
        code: int,
        confidence: float,
        cycle_seconds: float,
        is_mock: bool = False,
    ) -> None:
        row = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "num_orden": int(num_orden),
            "num_pallet": int(num_pallet),
            "parametro": int(parametro),
            "label": str(label),
            "code": int(code),
            "confidence": round(float(confidence), 4),
            "cycle_seconds": round(float(cycle_seconds), 4),
            "is_mock": bool(is_mock),
        }
        with self.csv_path.open("a", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                [
                    row["timestamp"],
                    row["num_orden"],
                    row["num_pallet"],
                    row["parametro"],
                    row["label"],
                    row["code"],
                    row["confidence"],
                    row["cycle_seconds"],
                    row["is_mock"],
                ]
            )
        with self.jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
