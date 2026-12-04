from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

import yaml

from detector import VisionDetector
from excel_logger import ExcelLogger

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("vision.sim_local")


def main() -> int:
    base_dir = Path(__file__).resolve().parent
    with (base_dir / "config.yaml").open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}

    cam_cfg = cfg.get("camera", {})
    rf_cfg = cfg.get("roboflow", {})
    excel_cfg = cfg.get("excel", {})
    labels_map = cfg.get(
        "labels_map",
        {
            "vacio": 0,
            "cilindro_ok": 1,
            "cilindro_danado": 2,
            "rectangulo_ok": 3,
            "rectangulo_danado": 4,
        },
    )

    detector = VisionDetector(
        camera_source=cam_cfg.get("source", 0),
        width=int(cam_cfg.get("width", 1280)),
        height=int(cam_cfg.get("height", 720)),
        warmup_frames=int(cam_cfg.get("warmup_frames", 3)),
        mock_mode=bool(rf_cfg.get("mock_mode", True)),
        api_url=str(rf_cfg.get("api_url", "https://detect.roboflow.com")),
        api_key=str(rf_cfg.get("api_key", "")),
        model_id=str(rf_cfg.get("model_id", "")),
        confidence_threshold=float(rf_cfg.get("confidence_threshold", 0.65)),
        labels_map=labels_map,
    )
    excel_logger = ExcelLogger(
        file_path=str(excel_cfg.get("file_path", "../dashboard/Dashboard_Vision.xlsm")),
        sheet_name=str(excel_cfg.get("sheet_name", "BD_Inspecciones")),
    )

    num_ciclos = 5
    logger.info("Ejecutando %d ciclos de prueba local (sin PLC)...", num_ciclos)

    try:
        for i in range(1, num_ciclos + 1):
            t0 = time.perf_counter()
            res = detector.inspect()
            dt = time.perf_counter() - t0
            if res is not None:
                excel_logger.log_inspection(
                    num_orden=1000 + i,
                    num_pallet=i,
                    parametro=1,
                    label=res.label,
                    code=res.code,
                    confidence=res.confidence,
                    cycle_seconds=dt,
                    is_mock=res.is_mock,
                )
            time.sleep(0.2)
    finally:
        detector.close_camera()

    logger.info("Prueba local finalizada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
