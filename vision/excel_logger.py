from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook

logger = logging.getLogger(__name__)

HEADERS = [
    "Timestamp",
    "Num_Orden",
    "Num_Pallet",
    "Parametro_N40_2",
    "Etiqueta",
    "Codigo_N40_4",
    "Confianza_Pct",
    "Ciclo_Seg",
    "Modo",
]


class ExcelLogger:
    """Registra eventos de inspección de visión en la base de datos de Excel."""

    def __init__(self, file_path: str, sheet_name: str = "BD_Inspecciones") -> None:
        base_dir = Path(__file__).resolve().parent
        resolved = Path(file_path)
        if not resolved.is_absolute():
            resolved = (base_dir / resolved).resolve()
        self.file_path = resolved
        self.sheet_name = sheet_name

    def _ensure_workbook(self) -> tuple[Workbook, any]:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if self.file_path.exists():
            wb = load_workbook(self.file_path, keep_vba=True)
        else:
            wb = Workbook()

        if self.sheet_name in wb.sheetnames:
            ws = wb[self.sheet_name]
        else:
            ws = wb.active
            ws.title = self.sheet_name

        if ws.max_row == 1 and ws.cell(row=1, column=1).value is None:
            ws.append(HEADERS)

        return wb, ws

    def log_inspection(
        self,
        num_orden: int,
        num_pallet: int,
        parametro: int,
        label: str,
        code: int,
        confidence: int,
        cycle_seconds: float,
        is_mock: bool,
    ) -> bool:
        """Agrega una fila nueva al historial de inspecciones y guarda el libro."""
        try:
            wb, ws = self._ensure_workbook()
            row = [
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                int(num_orden),
                int(num_pallet),
                int(parametro),
                str(label),
                int(code),
                int(confidence),
                round(float(cycle_seconds), 3),
                "SIMULACION" if is_mock else "ROBOFLOW",
            ]
            ws.append(row)
            wb.save(self.file_path)
            logger.info("Registro guardado en Excel (%s): %s", self.file_path.name, row)
            return True
        except PermissionError:
            logger.error(
                "No se pudo escribir en '%s': el archivo está abierto o bloqueado en Excel.",
                self.file_path,
            )
            return False
        except Exception as exc:
            logger.error("Error escribiendo en Excel: %s", exc)
            return False
