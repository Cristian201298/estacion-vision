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

from detector import DetectionResult, VisionDetector
from excel_logger import CsvLogger
from hmi_server import WebHmiServer
from plc_client import PlcClient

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


def _inspect_with_double_check(
    detector: VisionDetector,
    cam_lock: threading.Lock,
    confirm_delay_sec: float = 0.2,
) -> DetectionResult:
    """Doble comprobacion para absorber latencia/tirones de camara y filtrar pallet vacio (0)."""
    results: list[DetectionResult] = []
    for attempt in range(2):
        with cam_lock:
            res = detector.inspect()
        results.append(res)
        if attempt == 0 and confirm_delay_sec > 0:
            time.sleep(confirm_delay_sec)

    r1, r2 = results[0], results[1]

    # Si ambas coinciden (incluyendo vacio=0 confirmado dos veces), aceptar directamente
    if r1.code == r2.code:
        return r2

    # Si una dio vacio (0) y la otra dio pieza (1..4), revalidar una vez mas para evitar tirón
    with cam_lock:
        r3 = detector.inspect()

    if r3.code == r2.code:
        return r3
    if r3.code == r1.code:
        return r3

    # Ante discrepancia persistente, priorizar confirmacion segura de vacio (0) o mayor confianza
    if r3.code == 0 or r2.code == 0:
        return DetectionResult(label="vacio", code=0, confidence=min(r1.confidence, r2.confidence), is_mock=r3.is_mock)
    return r3 if r3.confidence >= r2.confidence else r2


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
    last_overlay: dict[str, Any] = {"label": "esperando orden", "code": 0, "conf": 0.0, "n40_5": None, "n40_5_text": "-"}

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
            f"N40:6 -> [{code}] {lbl} ({cnf:.2f})",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (34, 197, 94),
            2,
            cv2.LINE_AA,
        )
        return annotated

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

    logger.info("Estacion de vision lista en http://localhost:%d | PLC: %s", hmi.port, plc_ip)
    handled_order_active = False

    try:
        while not _STOP:
            plc.tick_heartbeat()
            status = plc.read_status()

            if status is None:
                hmi.update_plc_status(connected=False, ip=plc_ip)
                time.sleep(max(0.1, poll_sec))
                continue

            hmi.update_plc_status(
                connected=plc.is_connected,
                ip=plc_ip,
                ctrl_orden=status.ctrl_orden,
                num_orden=status.num_orden,
                num_pallet=status.num_pallet,
                est_estado=status.est_estado,
                est_cod_error=status.est_cod_error,
            )

            # Solo actuar cuando la estacion de control envia orden (N40:0 == 1)
            order_requested = int(status.ctrl_orden) == 1
            if not order_requested:
                handled_order_active = False
                time.sleep(poll_sec)
                continue

            if handled_order_active:
                time.sleep(poll_sec)
                continue

            handled_order_active = True
            logger.info(
                "Orden recibida de control -> Orden=%d, Pallet=%d, N40:0=%d",
                status.num_orden,
                status.num_pallet,
                status.ctrl_orden,
            )

            t0 = time.perf_counter()
            try:
                res = _inspect_with_double_check(detector, cam_lock, confirm_delay_sec=0.2)
                dt = time.perf_counter() - t0

                with overlay_lock:
                    last_overlay["label"] = res.label
                    last_overlay["code"] = int(res.code)
                    last_overlay["conf"] = float(res.confidence)

                is_ok = int(res.code) != 0 and str(res.label).lower() != "vacio"
                n40_5_val = 2 if is_ok else 3
                if plc.is_connected and plc._driver is not None:
                    plc._driver.write(("N40:5", n40_5_val))
                    if is_ok:
                        plc._driver.write(("B41:0/1", 1))
                    else:
                        plc._driver.write(("B41:0/2", 1))

                try:
                    hmi.record_inspection(
                        num_orden=status.num_orden,
                        num_pallet=status.num_pallet,
                        label=res.label,
                        code=int(res.code),
                        confidence=float(res.confidence),
                        cycle_seconds=dt,
                        n40_5=n40_5_val,
                        n40_5_text=n40_5_label,
                    )
                except TypeError:
                    hmi.record_inspection(
                        num_orden=status.num_orden,
                        num_pallet=status.num_pallet,
                        label=res.label,
                        code=int(res.code),
                        confidence=float(res.confidence),
                        cycle_seconds=dt,
                    )
                csv_logger.log_inspection(
                    num_orden=status.num_orden,
                    num_pallet=status.num_pallet,
                    parametro=status.parametro,
                    label=res.label,
                    code=int(res.code),
                    confidence=float(res.confidence),
                    cycle_seconds=dt,
                    is_mock=res.is_mock,
                )
                logger.info(
                    "Inspeccion confirmada -> [%d] %s (conf=%.2f) escrito en N40:6",
                    res.code,
                    res.label,
                    res.confidence,
                )
            except Exception as exc:
                logger.error("Error durante inspeccion con orden activa: %s", exc)
                if plc.is_connected and plc._driver is not None:
                    try:
                        plc._driver.write(("N40:6", 1))
                        plc._driver.write(("B41:0/2", 1))
                    except Exception:
                        pass

            time.sleep(poll_sec)
    finally:
        with cam_lock:
            detector.close_camera()
        plc.disconnect()

    return 0


if __name__ == "__main__":
    sys.exit(main())

