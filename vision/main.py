from __future__ import annotations

import logging
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

import yaml

from detector import VisionDetector
from excel_logger import CsvLogger
from hmi_server import WebHmiServer
from plc_client import PlcClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("vision.main")

_STOP_REQUESTED = False


def _handle_sigint(signum: int, frame: Any) -> None:
    global _STOP_REQUESTED
    _STOP_REQUESTED = True
    logger.info("Senal de parada recibida (%s). Cerrando limpiamente...", signum)


def main() -> int:
    signal.signal(signal.SIGINT, _handle_sigint)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_sigint)

    base_dir = Path(__file__).resolve().parent
    config_path = base_dir / "config.yaml"
    with config_path.open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}

    plc_cfg = cfg.get("plc", {})
    cam_cfg = cfg.get("camera", {})
    rf_cfg = cfg.get("roboflow", {})
    hmi_cfg = cfg.get("hmi", {})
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

    cam_lock = threading.Lock()
    last_frame: list[Any] = [None]

    detector = VisionDetector(
        camera_source=cam_cfg.get("source", 0),
        width=int(cam_cfg.get("width", 1280)),
        height=int(cam_cfg.get("height", 720)),
        warmup_frames=int(cam_cfg.get("warmup_frames", 3)),
        mock_mode=bool(rf_cfg.get("mock_mode", False)),
        api_url=str(rf_cfg.get("api_url", "https://detect.roboflow.com")),
        api_key=str(rf_cfg.get("api_key", "")),
        workspace_name=str(rf_cfg.get("workspace_name", "")),
        workflow_id=str(rf_cfg.get("workflow_id", "")),
        model_id=str(rf_cfg.get("model_id", "")),
        confidence_threshold=float(rf_cfg.get("confidence_threshold", 0.65)),
        labels_map=labels_map,
    )

    def get_frame() -> Any:
        with cam_lock:
            try:
                frm = detector.capture_frame()
                last_frame[0] = frm
                return frm
            except Exception:
                return last_frame[0]

    hmi_server = WebHmiServer(
        host=str(hmi_cfg.get("host", "0.0.0.0")),
        port=int(hmi_cfg.get("port", 8080)),
        max_history=int(hmi_cfg.get("max_history", 100)),
        frame_provider=get_frame,
    )
    hmi_server.start()

    plc = PlcClient(
        ip_address=str(plc_cfg.get("ip_address", "192.168.1.10")),
        poll_interval_sec=float(plc_cfg.get("poll_interval_sec", 0.05)),
        heartbeat_interval_sec=float(plc_cfg.get("heartbeat_interval_sec", 0.5)),
    )
    csv_logger = CsvLogger(log_dir="logs")

    poll_interval = float(plc_cfg.get("poll_interval_sec", 0.05))
    plc.connect()
    hmi_server.update_plc_status(connected=plc.is_connected, ip=plc.ip_address)

    try:
        while not _STOP_REQUESTED:
            plc.tick_heartbeat()
            status = plc.read_status()
            if status is not None:
                hmi_server.update_plc_status(
                    connected=plc.is_connected,
                    ip=plc.ip_address,
                    ctrl_orden=status.ctrl_orden,
                    num_orden=status.num_orden,
                    num_pallet=status.num_pallet,
                    est_estado=status.est_estado,
                    est_cod_error=status.est_cod_error,
                )

                if status.trigger_vision and not status.busy:
                    t0 = time.perf_counter()
                    plc.set_busy(True)
                    hmi_server.update_plc_status(
                        connected=plc.is_connected,
                        ip=plc.ip_address,
                        ctrl_orden=status.ctrl_orden,
                        num_orden=status.num_orden,
                        num_pallet=status.num_pallet,
                        est_estado=1,
                        est_cod_error=status.est_cod_error,
                    )
                    try:
                        with cam_lock:
                            res = detector.inspect()
                        dt = time.perf_counter() - t0
                        if res is not None:
                            plc.write_result(code=res.code, error_code=0)
                            csv_logger.log_inspection(
                                num_orden=status.num_orden,
                                num_pallet=status.num_pallet,
                                parametro=status.parametro,
                                label=res.label,
                                code=res.code,
                                confidence=res.confidence,
                                cycle_seconds=dt,
                                is_mock=res.is_mock,
                            )
                            hmi_server.record_inspection(
                                num_orden=status.num_orden,
                                num_pallet=status.num_pallet,
                                label=res.label,
                                code=res.code,
                                confidence=res.confidence,
                                cycle_seconds=dt,
                            )
                    except Exception as exc:
                        dt = time.perf_counter() - t0
                        logger.error("Error durante inspeccion: %s", exc)
                        plc.write_result(code=0, error_code=1)
                        hmi_server.update_plc_status(
                            connected=plc.is_connected,
                            ip=plc.ip_address,
                            ctrl_orden=status.ctrl_orden,
                            num_orden=status.num_orden,
                            num_pallet=status.num_pallet,
                            est_estado=3,
                            est_cod_error=1,
                        )
                    finally:
                        plc.set_busy(False)
            else:
                hmi_server.update_plc_status(connected=False, ip=plc.ip_address)

            time.sleep(poll_interval)
    finally:
        with cam_lock:
            detector.close_camera()
        plc.disconnect()

    logger.info("Estacion de vision detenida correctamente.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
