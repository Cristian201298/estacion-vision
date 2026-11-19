from __future__ import annotations

import logging
import signal
import sys
import time
from pathlib import Path

import yaml

from detector import VisionDetector
from excel_logger import ExcelLogger
from plc_client import PLCClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("vision.main")


def load_config(config_path: Path) -> dict:
    with config_path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def main() -> int:
    base_dir = Path(__file__).resolve().parent
    cfg = load_config(base_dir / "config.yaml")

    plc_cfg = cfg.get("plc", {})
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

    plc = PLCClient(
        ip_address=str(plc_cfg.get("ip_address", "192.168.1.10")),
        heartbeat_interval_sec=float(plc_cfg.get("heartbeat_interval_sec", 0.5)),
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

    running = True

    def _stop_handler(signum, frame) -> None:
        nonlocal running
        logger.info("Señal %s recibida; cerrando estación de visión...", signum)
        running = False

    signal.signal(signal.SIGINT, _stop_handler)
    signal.signal(signal.SIGTERM, _stop_handler)

    poll_interval = float(plc_cfg.get("poll_interval_sec", 0.05))
    plc.connect()
    detector.open_camera()

    logger.info("Estación de visión iniciada (mock_mode=%s). Esperando disparo B3:0/0...", detector.mock_mode)

    try:
        while running:
            plc.tick_heartbeat()

            req = plc.read_request_flag()
            if req is True:
                t_start = time.perf_counter()
                ctx = plc.read_order_context()
                result = detector.inspect()
                cycle_sec = time.perf_counter() - t_start

                if result is not None:
                    excel_logger.log_inspection(
                        num_orden=ctx.num_orden,
                        num_pallet=ctx.num_pallet,
                        parametro=ctx.parametro,
                        label=result.label,
                        code=result.code,
                        confidence=result.confidence,
                        cycle_seconds=cycle_sec,
                        is_mock=result.is_mock,
                    )
                    sent = plc.send_inspection_result(
                        code=result.code,
                        confidence=result.confidence,
                    )
                    if not sent:
                        logger.error("No se pudo enviar el resultado %d al PLC", result.code)
                else:
                    logger.error("Inspección fallida; enviando error 102 al PLC")
                    plc.send_inspection_error(error_code=102)

                time.sleep(0.1)

            time.sleep(poll_interval)
    finally:
        detector.close_camera()
        plc.close()
        logger.info("Recursos liberados. Hasta luego.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
