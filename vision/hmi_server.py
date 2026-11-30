from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Callable

import cv2
import numpy as np
from flask import Flask, Response, jsonify, render_template_string

logger = logging.getLogger("vision.hmi_server")

HTML_TEMPLATE = """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>HMI Estacion de Vision - CIM</title>
  <style>
    :root {
      --bg: #0f172a;
      --card: #1e293b;
      --text: #f8fafc;
      --muted: #94a3b8;
      --ok: #22c55e;
      --warn: #f59e0b;
      --bad: #ef4444;
      --border: #334155;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      padding: 20px;
    }
    .header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 20px;
      padding-bottom: 12px;
      border-bottom: 1px solid var(--border);
    }
    .header h1 { margin: 0; font-size: 1.35rem; }
    .badges { display: flex; flex-wrap: wrap; gap: 10px; }
    .badge {
      padding: 6px 12px;
      border-radius: 999px;
      font-weight: 700;
      font-size: 0.82rem;
      background: #334155;
    }
    .badge.ok { background: rgba(34, 197, 94, 0.2); color: var(--ok); border: 1px solid var(--ok); }
    .badge.bad { background: rgba(239, 68, 68, 0.2); color: var(--bad); border: 1px solid var(--bad); }
    .main-layout {
      display: grid;
      grid-template-columns: minmax(300px, 480px) 1fr;
      gap: 16px;
      margin-bottom: 20px;
    }
    @media (max-width: 920px) {
      .main-layout { grid-template-columns: 1fr; }
    }
    .cam-box {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px;
    }
    .cam-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 10px;
    }
    .cam-header .label { color: var(--muted); font-size: 0.88rem; font-weight: 600; }
    .cam-frame {
      width: 100%;
      aspect-ratio: 16 / 9;
      border-radius: 8px;
      background: #090d16;
      border: 1px solid var(--border);
      overflow: hidden;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .cam-frame img {
      width: 100%;
      height: 100%;
      object-fit: contain;
      display: block;
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 14px;
      margin-bottom: 20px;
    }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px;
    }
    .card .label { color: var(--muted); font-size: 0.8rem; margin-bottom: 6px; }
    .card .val { font-size: 1.4rem; font-weight: 700; }
    .sub { color: var(--muted); font-size: 0.8rem; margin-top: 6px; }
    table {
      width: 100%;
      border-collapse: collapse;
      background: var(--card);
      border-radius: 10px;
      overflow: hidden;
      border: 1px solid var(--border);
    }
    th, td {
      padding: 10px 12px;
      text-align: left;
      border-bottom: 1px solid var(--border);
      font-size: 0.9rem;
    }
    th { background: #172033; color: var(--muted); font-weight: 600; }
    tr:last-child td { border-bottom: none; }
  </style>
</head>
<body>
  <div class="header">
    <div>
      <h1>Estacion de Vision Artificial — Celda CIM</h1>
      <div class="sub" id="updated-at">Esperando datos...</div>
    </div>
    <div class="badges">
      <div id="cam-badge-top" class="badge bad">CAMARA: DESCONECTADA</div>
      <div id="plc-badge" class="badge bad">PLC: DESCONECTADO</div>
    </div>
  </div>

  <div class="main-layout">
    <div class="cam-box">
      <div class="cam-header">
        <span class="label">Vista de Camara en Vivo</span>
        <span id="cam-badge-box" class="badge bad">DESCONECTADA</span>
      </div>
      <div class="cam-frame">
        <img id="cam-stream" src="/video_feed" alt="Vista de camara" />
      </div>
      <div class="sub" id="cam-detail">Fuente: -</div>
    </div>

    <div class="grid">
      <div class="card" style="border-left: 4px solid #38bdf8;">
        <div class="muted">Salida N40:5 (Control)</div>
        <div id="n405Badge" style="font-size: 1.4rem; font-weight: 700; margin-top: 6px;">-</div>
        <div id="n405Detail" class="muted" style="margin-top: 4px;">2 = OK (cil/rect ok) | 3 = Vacio/Danado</div>
      </div>
 style="margin-bottom: 0;">
      <div class="card">
        <div class="label">Ultima Clasificacion (N40:4)</div>
        <div class="val" id="last-label">-</div>
        <div class="sub" id="last-meta">Codigo: - | Conf: -</div>
      </div>
      <div class="card">
        <div class="label">Orden / Pallet</div>
        <div class="val" id="order-pallet">- / -</div>
        <div class="sub" id="ctrl-order">CTRL_ORDEN (N40:0): -</div>
      </div>
      <div class="card">
        <div class="label">Estado Estacion (N40:5)</div>
        <div class="val" id="est-estado">-</div>
        <div class="sub" id="est-error">Error (N40:6): 0</div>
      </div>
      <div class="card">
        <div class="label">Tiempo de Ciclo</div>
        <div class="val" id="cycle-time">-</div>
        <div class="sub" id="total-insp">Total inspecciones: 0</div>
      </div>
    </div>
  </div>

  <div class="grid">
    <div class="card"><div class="label">0 - Vacio</div><div class="val" id="c-vacio">0</div></div>
    <div class="card"><div class="label">1 - Cilindro OK</div><div class="val" id="c-cil-ok">0</div></div>
    <div class="card"><div class="label">2 - Cilindro Danado</div><div class="val" id="c-cil-bad">0</div></div>
    <div class="card"><div class="label">3 - Rectangulo OK</div><div class="val" id="c-rect-ok">0</div></div>
    <div class="card"><div class="label">4 - Rectangulo Danado</div><div class="val" id="c-rect-bad">0</div></div>
  </div>

  <table>
    <thead>
      <tr>
        <th>Hora</th>
        <th>Orden</th>
        <th>Pallet</th>
        <th>Etiqueta</th>
        <th>Codigo</th>
        <th>Confianza</th>
        <th>Ciclo (s)</th>
      </tr>
    </thead>
    <tbody id="history-body"></tbody>
  </table>

  <script>
    async function refreshState() {
      try {
        const res = await fetch('/api/state', { cache: 'no-store' });
        if (!res.ok) return;
        const d = await res.json();

        document.getElementById('updated-at').textContent = 'Actualizado: ' + (d.timestamp || '-');

        const plcBadge = document.getElementById('plc-badge');
        if (d.plc_connected) {
          plcBadge.textContent = 'PLC CONECTADO (' + (d.plc_ip || '') + ')';
          plcBadge.className = 'badge ok';
        } else {
          plcBadge.textContent = 'PLC DESCONECTADO (' + (d.plc_ip || '') + ')';
          plcBadge.className = 'badge bad';
        }

        const camTop = document.getElementById('cam-badge-top');
        const camBox = document.getElementById('cam-badge-box');
        const camDetail = document.getElementById('cam-detail');
        if (d.camera_connected) {
          camTop.textContent = 'CAMARA: CONECTADA';
          camTop.className = 'badge ok';
          camBox.textContent = 'CONECTADA';
          camBox.className = 'badge ok';
          camDetail.textContent = 'Fuente activa: ' + (d.camera_source ?? '-');
        } else {
          camTop.textContent = 'CAMARA: DESCONECTADA';
          camTop.className = 'badge bad';
          camBox.textContent = 'DESCONECTADA';
          camBox.className = 'badge bad';
          camDetail.textContent = 'Fuente: ' + (d.camera_source ?? '-') + (d.camera_error ? ' | ' + d.camera_error : '');
        }

        document.getElementById('last-label').textContent = d.last_label || '-';
        document.getElementById('last-meta').textContent =
          'Codigo: ' + (d.last_code ?? '-') + ' | Conf: ' + (d.last_confidence ?? '-');
        document.getElementById('order-pallet').textContent =
          (d.num_orden ?? '-') + ' / ' + (d.num_pallet ?? '-');
        document.getElementById('ctrl-order').textContent =
          'CTRL_ORDEN (N40:0): ' + (d.ctrl_orden ?? '-');
        document.getElementById('est-estado').textContent = d.est_estado ?? '-';
        document.getElementById('est-error').textContent =
          'Error (N40:6): ' + (d.est_cod_error ?? 0);
        document.getElementById('cycle-time').textContent =
          d.last_cycle_seconds != null ? Number(d.last_cycle_seconds).toFixed(2) + ' s' : '-';
        document.getElementById('total-insp').textContent =
          'Total inspecciones: ' + (d.total_inspections ?? 0);

        const counts = d.counts || {};
        document.getElementById('c-vacio').textContent = counts.vacio ?? 0;
        document.getElementById('c-cil-ok').textContent = counts.cilindro_ok ?? 0;
        document.getElementById('c-cil-bad').textContent = counts.cilindro_danado ?? 0;
        document.getElementById('c-rect-ok').textContent = counts.rectangulo_ok ?? 0;
        document.getElementById('c-rect-bad').textContent = counts.rectangulo_danado ?? 0;

        const tbody = document.getElementById('history-body');
        tbody.innerHTML = '';
        for (const row of (d.history || [])) {
          const tr = document.createElement('tr');
          tr.innerHTML =
            '<td>' + (row.time || '') + '</td>' +
            '<td>' + (row.num_orden ?? '') + '</td>' +
            '<td>' + (row.num_pallet ?? '') + '</td>' +
            '<td>' + (row.label || '') + '</td>' +
            '<td>' + (row.code ?? '') + '</td>' +
            '<td>' + (row.confidence != null ? Number(row.confidence).toFixed(2) : '') + '</td>' +
            '<td>' + (row.cycle_seconds != null ? Number(row.cycle_seconds).toFixed(2) : '') + '</td>';
          tbody.appendChild(tr);
        }
      } catch (err) {
        console.error(err);
      }
    }
    refreshState();
    setInterval(refreshState, 1000);
  </script>

<script>
(function(){
  function refreshN405(){
    fetch("/api/state").then(r => r.json()).then(st => {
      const hist = st.history || st.inspections || [];
      const last = hist.length ? hist[0] : null;
      const badge = document.getElementById("n405Badge");
      const detail = document.getElementById("n405Detail");
      if (!badge || !detail) return;
      if (!last) {
        badge.textContent = "-";
        badge.style.color = "#94a3b8";
        detail.textContent = "Esperando inspeccion...";
        return;
      }
      const val = last.n40_5 ?? ((["cilindro_ok","rectangulo_ok"].includes((last.label||"").toLowerCase())) ? 2 : 3);
      const isOk = Number(val) === 2;
      badge.textContent = isOk ? "N40:5 = 2 (OK)" : "N40:5 = 3 (VACIO/DANADO)";
      badge.style.color = isOk ? "#22c55e" : "#f59e0b";
      detail.textContent = `Pieza: ${last.label || "-"} | Orden: ${last.num_orden ?? "-"} / Pallet: ${last.num_pallet ?? "-"}`;
    }).catch(() => {});
  }
  setInterval(refreshN405, 500);
  refreshN405();
})();
</script>

</body>
</html>
"""


def _build_offline_placeholder(message: str = "CAMARA DESCONECTADA") -> Any:
    img = np.zeros((360, 640, 3), dtype=np.uint8)
    img[:] = (22, 15, 9)
    cv2.rectangle(img, (16, 16), (624, 344), (68, 68, 239), 2)
    cv2.putText(img, message, (135, 175), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (68, 68, 239), 2, cv2.LINE_AA)
    cv2.putText(img, "Verifique indice USB / conexion", (175, 215), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 180, 180), 1, cv2.LINE_AA)
    return img


@dataclass
class HmiState:
    plc_connected: bool = False
    plc_ip: str = ""
    camera_connected: bool = False
    camera_source: str = "-"
    camera_error: str = ""
    ctrl_orden: int = 0
    num_orden: int = 0
    num_pallet: int = 0
    est_estado: int = 0
    est_cod_error: int = 0
    last_label: str = "-"
    last_code: int | None = None
    last_confidence: float | None = None
    last_cycle_seconds: float | None = None
    total_inspections: int = 0
    timestamp: str = ""
    counts: dict[str, int] = field(
        default_factory=lambda: {
            "vacio": 0,
            "cilindro_ok": 0,
            "cilindro_danado": 0,
            "rectangulo_ok": 0,
            "rectangulo_danado": 0,
        }
    )
    history: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=100))


class WebHmiServer:
    """Servidor HTTP ligero con Flask para visualizar el HMI y camara en red local."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8080,
        max_history: int = 100,
        frame_provider: Callable[[], Any] | None = None,
        stream_fps: float = 12.0,
    ) -> None:
        self.host = host
        self.port = port
        self._frame_provider = frame_provider
        self._stream_delay = 1.0 / max(1.0, float(stream_fps))
        self._lock = threading.Lock()
        self._state = HmiState(history=deque(maxlen=max_history))
        self._app = Flask(__name__)
        self._register_routes()
        self._thread: threading.Thread | None = None

    def set_frame_provider(self, provider: Callable[[], Any] | None) -> None:
        with self._lock:
            self._frame_provider = provider

    def update_camera_status(self, connected: bool, source: str = "-", error: str = "") -> None:
        with self._lock:
            self._state.camera_connected = bool(connected)
            self._state.camera_source = str(source)
            self._state.camera_error = str(error)

    def _mjpeg_generator(self) -> Any:
        placeholder = _build_offline_placeholder()
        while True:
            with self._lock:
                provider = self._frame_provider

            frame = None
            if provider is not None:
                try:
                    frame = provider()
                except Exception:
                    frame = None

            out_frame = frame if frame is not None else placeholder
            ok, buf = cv2.imencode(".jpg", out_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
            if ok:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
                )

            time.sleep(self._stream_delay)

    def _register_routes(self) -> None:
        @self._app.get("/")
        def index() -> str:
            return render_template_string(HTML_TEMPLATE)

        @self._app.get("/api/state")
        def api_state() -> Any:
            with self._lock:
                data = asdict(self._state)
                data["history"] = list(self._state.history)
                return jsonify(data)

        @self._app.get("/video_feed")
        def video_feed() -> Response:
            return Response(
                self._mjpeg_generator(),
                mimetype="multipart/x-mixed-replace; boundary=frame",
            )

    def update_plc_status(
        self,
        connected: bool,
        ip: str = "",
        ctrl_orden: int = 0,
        num_orden: int = 0,
        num_pallet: int = 0,
        est_estado: int = 0,
        est_cod_error: int = 0,
    ) -> None:
        with self._lock:
            self._state.plc_connected = connected
            if ip:
                self._state.plc_ip = ip
            self._state.ctrl_orden = ctrl_orden
            self._state.num_orden = num_orden
            self._state.num_pallet = num_pallet
            self._state.est_estado = est_estado
            self._state.est_cod_error = est_cod_error
            self._state.timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def record_inspection(
        self,
        n40_5: int | None = None,
        n40_5_text: str | None = None,
        num_orden: int,
        num_pallet: int,
        label: str,
        code: int,
        confidence: float,
        cycle_seconds: float,
    ) -> None:
        now_full = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        now_time = datetime.now().strftime("%H:%M:%S")
        with self._lock:
            self._state.last_label = label
            self._state.last_code = code
            self._state.last_confidence = confidence
            self._state.last_cycle_seconds = cycle_seconds
            self._state.num_orden = num_orden
            self._state.num_pallet = num_pallet
            self._state.total_inspections += 1
            self._state.timestamp = now_full
            if label in self._state.counts:
                self._state.counts[label] += 1
            self._state.history.appendleft(
                {
                    "time": now_time,
                    "num_orden": num_orden,
                    "num_pallet": num_pallet,
                    "label": label,
                    "code": code,
                    "confidence": confidence,
                    "cycle_seconds": cycle_seconds,
                }
            )

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return

        def _run() -> None:
            log = logging.getLogger("werkzeug")
            log.setLevel(logging.WARNING)
            logger.info("HMI Web HTTP disponible en http://%s:%d", self.host, self.port)
            self._app.run(host=self.host, port=self.port, debug=False, use_reloader=False, threaded=True)

        self._thread = threading.Thread(target=_run, name="web-hmi-thread", daemon=True)
        self._thread.start()
