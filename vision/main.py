from __future__ import annotations

import logging
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import yaml

from detector import VisionDetector
from excel_logger import CsvLogger
from hmi_server import WebHmiServer
from plc_client import PlcClient
from station import Station, settings_from_config
from voting import Vote

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("vision.main")

_STOP = False


def _on_sigint(signum: int, frame: Any) -> None:
    global _STOP
    _STOP = True


def _sample_once(detector, cam_lock):
    t_inf = time.perf_counter()
    if hasattr(detector, "capture_frame") and hasattr(detector, "predict"):
        with cam_lock:
            frm = detector.capture_frame()
        # Inferencia FUERA de cam_lock para no congelar el stream de video
        res = detector.predict(frm)
    else:
        with cam_lock:
            res = detector.inspect()
    inf_ms = (time.perf_counter() - t_inf) * 1000.0
    logger.info(
        "[ROBOFLOW] label=%s conf=%.2f mock=%s tiempo=%.0fms",
        getattr(res, "label", "?"),
        float(getattr(res, "confidence", 0.0)),
        bool(getattr(res, "is_mock", False)),
        inf_ms,
    )
    return res


def main() -> int:
    signal.signal(signal.SIGINT, _on_sigint)

    base_dir = Path(__file__).resolve().parent
    with (base_dir / "config.yaml").open("r", encoding="utf-8") as fh:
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

    cam_source = cam_cfg.get("source", 1)
    plc_ip = str(plc_cfg.get("ip_address", "192.168.1.14"))
    poll_sec = float(plc_cfg.get("poll_interval_sec", 0.05))

    cam_lock = threading.Lock()
    overlay_lock = threading.Lock()
    last_overlay: dict[str, Any] = {"label": "esperando orden", "code": 0, "conf": 0.0}

    detector = VisionDetector(
        camera_source=cam_source,
        width=int(cam_cfg.get("width", 1280)),
        height=int(cam_cfg.get("height", 720)),
        warmup_frames=int(cam_cfg.get("warmup_frames", 3)),
        mock_mode=bool(rf_cfg.get("mock_mode", False)),
        api_url=str(rf_cfg.get("api_url", "https://detect.roboflow.com")),
        api_key=str(rf_cfg.get("api_key", "")),
        workspace_name=str(rf_cfg.get("workspace_name", "")),
        workflow_id=str(rf_cfg.get("workflow_id", "")),
        confidence_threshold=float(rf_cfg.get("confidence_threshold", 0.65)),
        labels_map=labels_map,
    )

    hmi = WebHmiServer(
        host=str(hmi_cfg.get("host", "0.0.0.0")),
        port=int(hmi_cfg.get("port", 8080)),
        max_history=int(hmi_cfg.get("max_history", 100)),
    )

    def get_frame() -> Any:
        with cam_lock:
            try:
                frm = detector.capture_frame()
                hmi.update_camera_status(True, str(cam_source), "")
            except Exception as exc:
                hmi.update_camera_status(False, str(cam_source), str(exc))
                return None

        with overlay_lock:
            lbl = last_overlay["label"]
            code = last_overlay["code"]
            cnf = last_overlay["conf"]

        annotated = frm.copy()
        cv2.rectangle(annotated, (12, 12), (520, 54), (15, 23, 42), -1)
        cv2.putText(
            annotated,
            f"VISION -> [{code}] {lbl} ({cnf:.2f})",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (34, 197, 94),
            2,
            cv2.LINE_AA,
        )
        ok, buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        if not ok:
            return None
        return buf.tobytes()

    hmi.set_frame_provider(get_frame)
    hmi.update_camera_status(False, str(cam_source), "Iniciando camara...")
    hmi.start()

    # Pre-abrir camara para mantenerla siempre lista en el visor
    try:
        with cam_lock:
            detector.capture_frame()
            hmi.update_camera_status(True, str(cam_source), "")
    except Exception as exc:
        hmi.update_camera_status(False, str(cam_source), str(exc))

    plc = PlcClient(
        ip_address=plc_ip,
        poll_interval_sec=poll_sec,
        heartbeat_interval_sec=float(plc_cfg.get("heartbeat_interval_sec", 0.5)),
    )
    plc.connect()
    csv_logger = CsvLogger(log_dir="logs")

    def show_reading(reading: Any) -> None:
        with overlay_lock:
            last_overlay["label"] = str(getattr(reading, "label", "vacio"))
            last_overlay["code"] = int(getattr(reading, "code", 0))
            last_overlay["conf"] = float(getattr(reading, "confidence", 0.0))

    def show_vote(result: Vote) -> None:
        with overlay_lock:
            last_overlay["label"] = result.label
            last_overlay["code"] = result.code
            last_overlay["conf"] = result.confidence

    station = Station(
        plc=plc,
        sample=lambda: _sample_once(detector, cam_lock),
        hmi=hmi,
        recorder=csv_logger,
        settings=settings_from_config(cfg),
        on_sample=show_reading,
        on_vote=show_vote,
    )

    # El PLC vigila este latido: mientras no lo vea, la estacion esta "no disponible".
    plc.start_heartbeat()
    hmi.set_status(vision_ready=True)
    logger.info("Estacion de vision lista en http://localhost:%d | PLC: %s", hmi.port, plc_ip)

    try:
        while not _STOP:
            station.poll()
            time.sleep(poll_sec)
    finally:
        plc.stop_heartbeat()
        with cam_lock:
            detector.close_camera()
        plc.disconnect()

    return 0


if __name__ == "__main__":
    sys.exit(main())
