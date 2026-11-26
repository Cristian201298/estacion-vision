from __future__ import annotations

import logging
import threading
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from flask import Flask, jsonify, render_template_string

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
      --info: #38bdf8;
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
    .badge {
      padding: 6px 12px;
      border-radius: 999px;
      font-weight: 600;
      font-size: 0.85rem;
      background: #334155;
    }
    .badge.ok { background: rgba(34, 197, 94, 0.2); color: var(--ok); border: 1px solid var(--ok); }
    .badge.bad { background: rgba(239, 68, 68, 0.2); color: var(--bad); border: 1px solid var(--bad); }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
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
    .card .val { font-size: 1.45rem; font-weight: 700; }
    .sub { color: var(--muted); font-size: 0.8rem; margin-top: 4px; }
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
    <div id="plc-badge" class="badge bad">PLC: DESCONECTADO</div>
  </div>

  <div class="grid">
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
        const badge = document.getElementById('plc-badge');
        if (d.plc_connected) {
          badge.textContent = 'PLC CONECTADO (' + (d.plc_ip || '') + ')';
          badge.className = 'badge ok';
        } else {
          badge.textContent = 'PLC DESCONECTADO (' + (d.plc_ip || '') + ')';
          badge.className = 'badge bad';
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
</body>
</html>
"""


@dataclass
class HmiState:
    plc_connected: bool = False
    plc_ip: str = ""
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
    """Servidor HTTP ligero con Flask para visualizar el HMI en la red local."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8080, max_history: int = 100) -> None:
        self.host = host
        self.port = port
        self._lock = threading.Lock()
        self._state = HmiState(history=deque(maxlen=max_history))
        self._app = Flask(__name__)
        self._register_routes()
        self._thread: threading.Thread | None = None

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
