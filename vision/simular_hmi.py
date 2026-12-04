from __future__ import annotations

import math
import time
import cv2
import numpy as np

from hmi_server import WebHmiServer

WINDOW_SEC = 1.2


def _make_sim_frame(phase_text: str, frame_idx: int) -> bytes:
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    img[:] = (24, 30, 38)
    x = int((math.sin(frame_idx * 0.15) * 0.5 + 0.5) * 520) + 20
    cv2.rectangle(img, (x, 210), (x + 100, 270), (56, 189, 248), -1)
    cv2.rectangle(img, (12, 12), (628, 56), (15, 23, 42), -1)
    cv2.putText(
        img,
        f"SIMULACION -> {phase_text}",
        (22, 41),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (238, 242, 246),
        2,
        cv2.LINE_AA,
    )
    _, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    return buf.tobytes()


def main() -> None:
    hmi = WebHmiServer(host="0.0.0.0", port=8080, plc_ip="192.168.1.14", log_dir="logs")
    phase = "IDLE (GRIS)"
    idx = 0

    def get_frame() -> bytes:
        nonlocal idx
        idx += 1
        return _make_sim_frame(phase, idx)

    hmi.set_frame_provider(get_frame)
    hmi.set_status(plc_connected=True, camera_connected=True, vision_ready=True, plc_ip="192.168.1.14")
    hmi.set_ui_state("IDLE")
    hmi.start()

    scenarios = [
        (101, 1, ["cilindro_danado", "cilindro_ok", "cilindro_ok", "cilindro_ok"]),
        (102, 2, ["cilindro_ok", "cilindro_danado", "cilindro_danado", "cilindro_ok", "cilindro_danado"]),
        (103, 3, ["vacio", "rectangulo_ok", "rectangulo_ok"]),
        (104, 4, ["cilindro_ok", "cilindro_ok", "cilindro_danado", "cilindro_danado"]),
    ]

    step = 0
    while True:
        # 1. Reposo -> GRIS
        phase = "IDLE - N40:0=0 (GRIS)"
        hmi.set_ui_state("IDLE")
        time.sleep(2.0)

        orden, pallet, mock_votes = scenarios[step % len(scenarios)]
        step += 1

        # 2. Descarte 1ra lectura + ventana -> AMARILLO
        phase = f"WORKING (1ra descarte + ventana) - Orden {orden} (AMARILLO)"
        hmi.set_ui_state("WORKING")
        time.sleep(0.35)
        accepted = mock_votes[1:] if len(mock_votes) > 1 else mock_votes
        t0 = time.monotonic()
        while (time.monotonic() - t0) < WINDOW_SEC:
            time.sleep(0.1)

        # 3. Votacion (empate o vacio -> 3)
        ok_votes = sum(1 for v in accepted if v in ("cilindro_ok", "rectangulo_ok"))
        bad_votes = len(accepted) - ok_votes
        if ok_votes > bad_votes:
            n40_5 = 2
            final_label = next((v for v in accepted if v in ("cilindro_ok", "rectangulo_ok")), "cilindro_ok")
        else:
            n40_5 = 3
            final_label = next((v for v in accepted if v not in ("cilindro_ok", "rectangulo_ok")), "cilindro_danado")

        # 4. Resultado -> VERDE (2) o ROJO (3)
        color_txt = "VERDE" if n40_5 == 2 else "ROJO"
        phase = f"DECIDED N40:5={n40_5} ({color_txt})"
        hmi.record_inspection(
            num_orden=orden,
            num_pallet=pallet,
            label=final_label,
            code=n40_5,
            confidence=0.92,
            cycle_seconds=WINDOW_SEC,
            n40_5=n40_5,
            n40_5_text="2 - OK" if n40_5 == 2 else "3 - DENEGADO",
        )
        time.sleep(2.5)


if __name__ == "__main__":
    main()
