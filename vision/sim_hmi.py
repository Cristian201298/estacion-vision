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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("vision.sim_hmi")

_STOP = False


def _on_sigint(signum: int, frame: Any) -> None:
    global _STOP
    _STOP = True


def main() -> int:
    parser = argparse.ArgumentParser(description="Simulador local de HMI Web con deteccion en tiempo real")
    parser.add_argument("--cycles", type=int, default=0, help="Numero de ciclos (0 = infinito hasta Ctrl+C)")
    parser.add_argument("--interval", type=float, default=1.2, help="Pausa entre detecciones (segundos)")
    parser.add_argument("--camera", type=str, default=None, help="Indice o fuente de camara (ej. 0 o 1)")
    parser.add_argument("--real", action="store_true", help="Usa Roboflow real en lugar de mock")
    args = parser.parse_args()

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

    cam_source = args.camera if args.camera is not None else cam_cfg.get("source", 0)
    use_mock = not args.real
    cam_lock = threading.Lock()
    overlay_lock = threading.Lock()
    last_det: dict[str, Any] = {"label": "esperando", "code": 0, "conf": 0.0}

    detector = VisionDetector(
        camera_source=cam_source,
        width=int(cam_cfg.get("width", 1280)),
        height=int(cam_cfg.get("height", 720)),
        warmup_frames=int(cam_cfg.get("warmup_frames", 3)),
        mock_mode=use_mock,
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
            lbl = last_det["label"]
            code = last_det["code"]
            cnf = last_det["conf"]

        annotated = frm.copy()
        cv2.rectangle(annotated, (12, 12), (480, 54), (15, 23, 42), -1)
        cv2.putText(
            annotated,
            f"[{code}] {lbl} ({cnf:.2f})",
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

    plc_ip = str(plc_cfg.get("ip_address", "192.168.1.14"))
    hmi.update_plc_status(connected=False, ip=plc_ip, est_estado=0, est_cod_error=0)

    csv_logger = CsvLogger(log_dir="logs")

    logger.info(
        "Deteccion continua iniciada (modo=%s, ciclos=%s). Abre http://localhost:%d",
        "ROBOFLOW_REAL" if args.real else "MOCK",
        "INFINITO" if args.cycles <= 0 else args.cycles,
        hmi.port,
    )

    i = 0
    prev_code: int | None = None
    try:
        while not _STOP:
            if args.cycles > 0 and i >= args.cycles:
                break
            i += 1
            num_orden = 2000 + i
            num_pallet = 1

            hmi.update_plc_status(
                connected=False,
                ip=plc_ip,
                ctrl_orden=1,
                num_orden=num_orden,
                num_pallet=num_pallet,
                est_estado=1,
                est_cod_error=0,
            )

            t0 = time.perf_counter()
            with cam_lock:
                res = detector.inspect()
            dt = time.perf_counter() - t0

            with overlay_lock:
                last_det["label"] = res.label
                last_det["code"] = res.code
                last_det["conf"] = res.confidence

            # Actualiza siempre el estado actual en HMI; registra en historial/CSV al iniciar o cambiar de pieza
            with hmi._lock:
                hmi._state.last_label = res.label
                hmi._state.last_code = res.code
                hmi._state.last_confidence = res.confidence
                hmi._state.last_cycle_seconds = dt

            if prev_code is None or res.code != prev_code:
                prev_code = res.code
                csv_logger.log_inspection(
                    num_orden=num_orden,
                    num_pallet=num_pallet,
                    parametro=1,
                    label=res.label,
                    code=res.code,
                    confidence=res.confidence,
                    cycle_seconds=dt,
                    is_mock=res.is_mock,
                )
                hmi.record_inspection(
                    num_orden=num_orden,
                    num_pallet=num_pallet,
                    label=res.label,
                    code=res.code,
                    confidence=res.confidence,
                    cycle_seconds=dt,
                )

            hmi.update_plc_status(
                connected=False,
                ip=plc_ip,
                ctrl_orden=0,
                num_orden=num_orden,
                num_pallet=num_pallet,
                est_estado=2,
                est_cod_error=0,
            )

            slept = 0.0
            while not _STOP and slept < args.interval:
                step = min(0.1, args.interval - slept)
                time.sleep(step)
                slept += step

        logger.info("Deteccion finalizada. Presiona Ctrl+C para cerrar.")
        while not _STOP:
            time.sleep(0.5)
    finally:
        with cam_lock:
            detector.close_camera()

    return 0


if __name__ == "__main__":
    sys.exit(main())
