from __future__ import annotations

import argparse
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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("vision.test_plc_offline")

_STOP = False


def _on_sigint(signum: int, frame: Any) -> None:
    global _STOP
    _STOP = True


def main() -> int:
    parser = argparse.ArgumentParser(description="Prueba offline de PLC (N40:6) + Camara + HMI Web")
    parser.add_argument("--camera", type=str, default=None, help="Indice de camara (ej. 1)")
    parser.add_argument("--interval", type=float, default=3.0, help="Segundos entre cada etiqueta simulada")
    parser.add_argument("--pulse-terminado", action="store_true", help="Activa tambien B41:0/1 (TERMINADO)")
    args = parser.parse_args()

    signal.signal(signal.SIGINT, _on_sigint)

    base_dir = Path(__file__).resolve().parent
    with (base_dir / "config.yaml").open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}

    plc_cfg = cfg.get("plc", {})
    cam_cfg = cfg.get("camera", {})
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

    cam_source = args.camera if args.camera is not None else cam_cfg.get("source", 1)
    plc_ip = str(plc_cfg.get("ip_address", "192.168.1.14"))

    cam_lock = threading.Lock()
    overlay_lock = threading.Lock()
    current_tag: dict[str, Any] = {"label": "esperando", "code": 0}

    detector = VisionDetector(
        camera_source=cam_source,
        width=int(cam_cfg.get("width", 1280)),
        height=int(cam_cfg.get("height", 720)),
        warmup_frames=int(cam_cfg.get("warmup_frames", 3)),
        mock_mode=True,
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
            lbl = current_tag["label"]
            code = current_tag["code"]

        annotated = frm.copy()
        cv2.rectangle(annotated, (12, 12), (480, 54), (15, 23, 42), -1)
        cv2.putText(
            annotated,
            f"N40:6 -> [{code}] {lbl}",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.78,
            (34, 197, 94),
            2,
            cv2.LINE_AA,
        )
        return annotated

    hmi.set_frame_provider(get_frame)
    hmi.update_camera_status(False, str(cam_source), "Iniciando camara...")
    hmi.start()

    plc = PlcClient(
        ip_address=plc_ip,
        poll_interval_sec=float(plc_cfg.get("poll_interval_sec", 0.05)),
        heartbeat_interval_sec=float(plc_cfg.get("heartbeat_interval_sec", 0.5)),
    )
    plc.connect()
    hmi.update_plc_status(connected=plc.is_connected, ip=plc_ip)

    csv_logger = CsvLogger(log_dir="logs")
    sequence = list(labels_map.items())
    idx = 0

    logger.info("Prueba offline lista. Abre http://localhost:%d en el navegador.", hmi.port)

    try:
        while not _STOP:
            plc.tick_heartbeat()
            status = plc.read_status()
            label, code = sequence[idx % len(sequence)]
            idx += 1

            with overlay_lock:
                current_tag["label"] = label
                current_tag["code"] = int(code)

            t0 = time.perf_counter()
            if plc.is_connected and plc._driver is not None:
                plc._driver.write(("N40:6", int(code)))
                if args.pulse_terminado:
                    plc._driver.write(("B41:0/1", 1))
                rb = plc._driver.read("N40:6")
                logger.info("PLC (%s) N40:6 escrito=%d | leido=%s (%s)", plc_ip, code, rb.value, label)
            else:
                logger.warning("PLC desconectado (%s), reintentando conexion...", plc_ip)
                plc.connect()

            dt = time.perf_counter() - t0
            num_orden = status.num_orden if status else 0
            num_pallet = status.num_pallet if status else 0
            ctrl_orden = status.ctrl_orden if status else 0
            est_estado = status.est_estado if status else 0
            est_error = status.est_cod_error if status else 0

            hmi.update_plc_status(
                connected=plc.is_connected,
                ip=plc_ip,
                ctrl_orden=ctrl_orden,
                num_orden=num_orden,
                num_pallet=num_pallet,
                est_estado=est_estado,
                est_cod_error=est_error,
            )
            hmi.record_inspection(
                num_orden=num_orden,
                num_pallet=num_pallet,
                label=label,
                code=int(code),
                confidence=1.0,
                cycle_seconds=dt,
            )
            csv_logger.log_inspection(
                num_orden=num_orden,
                num_pallet=num_pallet,
                parametro=status.parametro if status else 0,
                label=label,
                code=int(code),
                confidence=1.0,
                cycle_seconds=dt,
                is_mock=True,
            )

            slept = 0.0
            while not _STOP and slept < args.interval:
                step = min(0.1, args.interval - slept)
                time.sleep(step)
                slept += step
    finally:
        with cam_lock:
            detector.close_camera()
        plc.disconnect()

    return 0


if __name__ == "__main__":
    sys.exit(main())

