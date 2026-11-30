from __future__ import annotations

import csv
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

from flask import Flask, Response, jsonify, render_template_string


MAIN_HTML = """<!DOCTYPE html>
<html lang="es" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Estacion de Vision</title>
  <style>
    :root {
      --bg: #0f1419;
      --surface: #171e26;
      --surface-2: #1e2732;
      --text: #eef2f6;
      --muted: #94a3b8;
      --border: #2c3846;
      --ok: #22c55e;
      --ok-bg: rgba(34, 197, 94, 0.15);
      --warn: #eab308;
      --warn-bg: rgba(234, 179, 8, 0.16);
      --err: #ef4444;
      --accent: #38bdf8;
    }
    html[data-theme="light"] {
      --bg: #f1f5f9;
      --surface: #ffffff;
      --surface-2: #f8fafc;
      --text: #0f172a;
      --muted: #475569;
      --border: #cbd5e1;
      --ok: #16a34a;
      --ok-bg: rgba(22, 163, 74, 0.12);
      --warn: #ca8a04;
      --warn-bg: rgba(202, 138, 4, 0.14);
      --err: #dc2626;
      --accent: #0284c7;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      transition: background 0.2s, color 0.2s;
    }
    header {
      position: relative;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 14px 20px;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
    }
    header h1 {
      margin: 0;
      font-size: 1.35rem;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      text-align: center;
    }
    .header-actions {
      position: absolute;
      right: 18px;
      display: flex;
      gap: 8px;
      align-items: center;
    }
    .btn {
      background: var(--surface-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 7px 12px;
      font-size: 0.85rem;
      font-weight: 600;
      cursor: pointer;
    }
    .btn:hover { border-color: var(--accent); }
    .layout {
      flex: 1;
      display: grid;
      grid-template-columns: 250px 1fr;
      min-height: calc(100vh - 58px);
    }
    aside {
      background: var(--surface);
      border-right: 1px solid var(--border);
      padding: 18px 16px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    .side-title {
      font-size: 0.75rem;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--muted);
    }
    .conn-item {
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .conn-name { font-size: 0.9rem; font-weight: 600; }
    .conn-sub { font-size: 0.75rem; color: var(--muted); }
    .dot {
      width: 11px;
      height: 11px;
      border-radius: 50%;
      flex-shrink: 0;
      background: var(--err);
    }
    .dot.online { background: var(--ok); }
    main {
      padding: 20px 24px;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 16px;
    }
    .cam-frame {
      width: 100%;
      max-width: 760px;
      aspect-ratio: 4 / 3;
      max-height: 440px;
      background: #000;
      border: 5px solid var(--border);
      border-radius: 10px;
      overflow: hidden;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: border-color 0.2s, box-shadow 0.2s;
    }
    .cam-frame.code-2 {
      border-color: var(--ok);
      box-shadow: 0 0 0 2px var(--ok-bg);
    }
    .cam-frame.code-3 {
      border-color: var(--warn);
      box-shadow: 0 0 0 2px var(--warn-bg);
    }
    .cam-frame img {
      width: 100%;
      height: 100%;
      object-fit: contain;
      display: block;
    }
    .last-piece {
      width: 100%;
      max-width: 760px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px 20px;
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 14px;
      align-items: center;
    }
    .field-lbl {
      font-size: 0.75rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      margin-bottom: 4px;
    }
    .field-val {
      font-size: 1.2rem;
      font-weight: 700;
    }
    .tag-pill {
      display: inline-block;
      padding: 4px 12px;
      border-radius: 6px;
      font-weight: 800;
      font-size: 1.1rem;
      border: 1px solid var(--border);
    }
    .tag-2 {
      color: var(--ok);
      background: var(--ok-bg);
      border-color: var(--ok);
    }
    .tag-3 {
      color: var(--warn);
      background: var(--warn-bg);
      border-color: var(--warn);
    }
    @media (max-width: 820px) {
      .layout { grid-template-columns: 1fr; }
      aside { border-right: none; border-bottom: 1px solid var(--border); }
      .last-piece { grid-template-columns: 1fr; }
      .header-actions { position: static; margin-left: auto; }
      header { justify-content: space-between; }
      header h1 { font-size: 1.1rem; text-align: left; }
    }
  </style>
</head>
<body>
  <header>
    <h1>Estacion de Vision</h1>
    <div class="header-actions">
      <button class="btn" id="themeBtn" onclick="toggleTheme()">Tema: Oscuro</button>
      <button class="btn" onclick="openHistoryWindow()">Historial</button>
    </div>
  </header>

  <div class="layout">
    <aside>
      <div class="side-title">Estado de Conexiones</div>
      <div class="conn-item">
        <div>
          <div class="conn-name">PLC MicroLogix</div>
          <div class="conn-sub" id="plcIpSub">192.168.1.14</div>
        </div>
        <span class="dot" id="plcDot"></span>
      </div>
      <div class="conn-item">
        <div>
          <div class="conn-name">Camara</div>
          <div class="conn-sub" id="camSub">Sin senal</div>
        </div>
        <span class="dot" id="camDot"></span>
      </div>
      <div class="conn-item">
        <div>
          <div class="conn-name">Vision / Modelo</div>
          <div class="conn-sub" id="visSub">En espera</div>
        </div>
        <span class="dot" id="visDot"></span>
      </div>
    </aside>

    <main>
      <div class="cam-frame" id="camFrame">
        <img id="camImg" src="/video_feed" alt="Camara Estacion de Vision" />
      </div>

      <section class="last-piece">
        <div>
          <div class="field-lbl">Deteccion de Pieza</div>
          <div class="field-val" id="pieceDetected">Sin deteccion</div>
        </div>
        <div>
          <div class="field-lbl">Pieza / Clase</div>
          <div class="field-val" id="pieceName">-</div>
        </div>
        <div>
          <div class="field-lbl">Etiqueta N40:5</div>
          <div><span class="tag-pill" id="tagBadge">-</span></div>
        </div>
      </section>
    </main>
  </div>

  <script>
    const savedTheme = localStorage.getItem("hmi_theme") || "dark";
    applyTheme(savedTheme);

    function applyTheme(theme) {
      document.documentElement.setAttribute("data-theme", theme);
      localStorage.setItem("hmi_theme", theme);
      const btn = document.getElementById("themeBtn");
      if (btn) btn.textContent = theme === "dark" ? "Tema: Oscuro" : "Tema: Claro";
    }

    function toggleTheme() {
      const cur = document.documentElement.getAttribute("data-theme") || "dark";
      applyTheme(cur === "dark" ? "light" : "dark");
    }

    function openHistoryWindow() {
      window.open("/historial", "HistorialEstacionVision", "width=900,height=600,noopener");
    }

    let lastSeenKey = null;

    async function pollState() {
      try {
        const res = await fetch("/api/state", { cache: "no-store" });
        if (!res.ok) return;
        const data = await res.json();

        const plcOk = Boolean(data.plc_connected);
        const camOk = Boolean(data.camera_connected);
        const visOk = Boolean(data.vision_ready);

        document.getElementById("plcDot").classList.toggle("online", plcOk);
        document.getElementById("camDot").classList.toggle("online", camOk);
        document.getElementById("visDot").classList.toggle("online", visOk);

        if (data.plc_ip) document.getElementById("plcIpSub").textContent = data.plc_ip;
        document.getElementById("camSub").textContent = camOk ? "Activa" : "Desconectada";
        document.getElementById("visSub").textContent = visOk ? "Listo" : "Inactivo";

        const lp = data.last_piece;
        if (lp && lp.key && lp.key !== lastSeenKey) {
          lastSeenKey = lp.key;
          const tag = Number(lp.n40_5) === 2 ? 2 : 3;
          const isPiece = Boolean(lp.detected);

          document.getElementById("pieceDetected").textContent = isPiece ? "Pieza detectada" : "Sin pieza / Vacio";
          document.getElementById("pieceName").textContent = lp.label || "-";

          const badge = document.getElementById("tagBadge");
          badge.textContent = tag === 2 ? "2 - OK" : "3 - VACIO / DANADO";
          badge.className = "tag-pill " + (tag === 2 ? "tag-2" : "tag-3");

          const frame = document.getElementById("camFrame");
          frame.classList.remove("code-2", "code-3");
          frame.classList.add(tag === 2 ? "code-2" : "code-3");
        }
      } catch (_) {}
    }

    setInterval(pollState, 300);
    pollState();
  </script>
</body>
</html>
"""


HISTORY_HTML = """<!DOCTYPE html>
<html lang="es" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Historial - Estacion de Vision</title>
  <style>
    :root {
      --bg: #0f1419;
      --surface: #171e26;
      --text: #eef2f6;
      --muted: #94a3b8;
      --border: #2c3846;
      --ok: #22c55e;
      --warn: #eab308;
    }
    html[data-theme="light"] {
      --bg: #f1f5f9;
      --surface: #ffffff;
      --text: #0f172a;
      --muted: #475569;
      --border: #cbd5e1;
      --ok: #16a34a;
      --warn: #ca8a04;
    }
    body {
      margin: 0;
      padding: 18px;
      font-family: "Segoe UI", system-ui, sans-serif;
      background: var(--bg);
      color: var(--text);
    }
    h2 { margin: 0 0 14px 0; font-size: 1.15rem; }
    table {
      width: 100%;
      border-collapse: collapse;
      background: var(--surface);
      border: 1px solid var(--border);
    }
    th, td {
      padding: 8px 10px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      font-size: 0.9rem;
    }
    th { color: var(--muted); font-size: 0.78rem; text-transform: uppercase; }
    .t2 { color: var(--ok); font-weight: 700; }
    .t3 { color: var(--warn); font-weight: 700; }
  </style>
</head>
<body>
  <h2>Historial de Inspecciones ? Estacion de Vision</h2>
  <table>
    <thead>
      <tr>
        <th>Hora</th>
        <th>Pieza / Clase</th>
        <th>Etiqueta N40:5</th>
        <th>Orden</th>
        <th>Pallet</th>
      </tr>
    </thead>
    <tbody id="histBody"></tbody>
  </table>
  <script>
    const theme = localStorage.getItem("hmi_theme") || "dark";
    document.documentElement.setAttribute("data-theme", theme);

    async function loadHist() {
      try {
        const res = await fetch("/api/state", { cache: "no-store" });
        if (!res.ok) return;
        const d = await res.json();
        const rows = d.history || [];
        const body = document.getElementById("histBody");
        body.innerHTML = rows.map(r => {
          const n405 = Number(r.n40_5) === 2 ? 2 : 3;
          const cls = n405 === 2 ? "t2" : "t3";
          return `<tr>
            <td>${r.timestamp || "-"}</td>
            <td>${r.label || "-"}</td>
            <td class="${cls}">${n405} (${n405 === 2 ? "OK" : "VACIO/DANADO"})</td>
            <td>${r.num_orden ?? "-"}</td>
            <td>${r.num_pallet ?? "-"}</td>
          </tr>`;
        }).join("");
      } catch (_) {}
    }
    setInterval(loadHist, 1000);
    loadHist();
  </script>
</body>
</html>
"""


class WebHmiServer:
    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8080,
        plc_ip: str = "192.168.1.14",
        log_dir: str | Path = "logs",
        frame_provider: Callable[[], bytes | None] | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.plc_ip = plc_ip
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.csv_path = self.log_dir / "inspecciones.csv"
        self.jsonl_path = self.log_dir / "inspecciones.jsonl"
        self._frame_provider = frame_provider

        self._lock = threading.Lock()
        self._plc_connected = False
        self._camera_connected = False
        self._vision_ready = False
        self._last_piece: dict[str, Any] | None = None
        self._history: list[dict[str, Any]] = []
        self._latest_jpeg: bytes | None = None
        self._seq = 0

        self.app = Flask(__name__)
        self._register_routes()
        self._server_thread: threading.Thread | None = None

    def _register_routes(self) -> None:
        @self.app.get("/")
        def index() -> str:
            return render_template_string(MAIN_HTML)

        @self.app.get("/historial")
        def historial() -> str:
            return render_template_string(HISTORY_HTML)

        @self.app.get("/api/state")
        def api_state() -> Any:
            with self._lock:
                return jsonify(
                    {
                        "plc_ip": self.plc_ip,
                        "plc_connected": self._plc_connected,
                        "camera_connected": self._camera_connected,
                        "vision_ready": self._vision_ready,
                        "last_piece": self._last_piece,
                        "history": list(reversed(self._history[-200:])),
                    }
                )

        @self.app.get("/video_feed")
        def video_feed() -> Response:
            def gen() -> Any:
                while True:
                    frame = self._get_jpeg()
                    if frame:
                        yield (
                            b"--frame\r\n"
                            b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
                        )
                    time.sleep(0.06)

            return Response(
                gen(), mimetype="multipart/x-mixed-replace; boundary=frame"
            )

    def _get_jpeg(self) -> bytes | None:
        if self._frame_provider is not None:
            try:
                f = self._frame_provider()
                if f:
                    return f
            except Exception:
                pass
        with self._lock:
            return self._latest_jpeg

    def set_frame(self, jpeg_bytes: bytes | None) -> None:
        with self._lock:
            self._latest_jpeg = jpeg_bytes
            if jpeg_bytes:
                self._camera_connected = True

    def set_status(
        self,
        plc_connected: bool | None = None,
        camera_connected: bool | None = None,
        vision_ready: bool | None = None,
        plc_ip: str | None = None,
    ) -> None:
        with self._lock:
            if plc_connected is not None:
                self._plc_connected = bool(plc_connected)
            if camera_connected is not None:
                self._camera_connected = bool(camera_connected)
            if vision_ready is not None:
                self._vision_ready = bool(vision_ready)
            if plc_ip:
                self.plc_ip = plc_ip

    def record_inspection(
        self,
        num_orden: int = 0,
        num_pallet: int = 0,
        label: str = "",
        code: int = 0,
        confidence: float = 0.0,
        cycle_seconds: float = 0.0,
        n40_5: int | None = None,
        n40_5_text: str | None = None,
    ) -> dict[str, Any]:
        lbl_norm = str(label or "").strip()
        is_ok = lbl_norm.lower() in ("cilindro_ok", "rectangulo_ok")
        resolved_n40_5 = 2 if is_ok else 3
        if n40_5 in (2, 3):
            resolved_n40_5 = int(n40_5)
        detected = lbl_norm.lower() not in ("", "vacio", "pallet_vacio", "sin_deteccion")
        ts = time.strftime("%H:%M:%S")

        with self._lock:
            self._seq += 1
            entry = {
                "key": f"{self._seq}-{time.monotonic_ns()}",
                "timestamp": ts,
                "num_orden": num_orden,
                "num_pallet": num_pallet,
                "label": lbl_norm or "vacio",
                "code": int(code),
                "confidence": round(float(confidence), 4),
                "cycle_seconds": round(float(cycle_seconds), 3),
                "n40_5": resolved_n40_5,
                "n40_5_text": n40_5_text or ("2 - OK" if resolved_n40_5 == 2 else "3 - VACIO/DANADO"),
                "detected": detected,
            }
            self._last_piece = {
                "key": entry["key"],
                "detected": detected,
                "label": entry["label"],
                "n40_5": resolved_n40_5,
            }
            self._history.append(entry)

        self._append_logs(entry)
        return entry

    def _append_logs(self, entry: dict[str, Any]) -> None:
        try:
            write_header = not self.csv_path.exists()
            with self.csv_path.open("a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=[
                        "timestamp",
                        "num_orden",
                        "num_pallet",
                        "label",
                        "code",
                        "n40_5",
                        "confidence",
                        "cycle_seconds",
                    ],
                )
                if write_header:
                    writer.writeheader()
                writer.writerow({k: entry.get(k) for k in writer.fieldnames})
            with self.jsonl_path.open("a", encoding="utf-8") as jf:
                jf.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def start(self) -> None:
        if self._server_thread and self._server_thread.is_alive():
            return

        def _run() -> None:
            self.app.run(host=self.host, port=self.port, threaded=True, use_reloader=False)

        self._server_thread = threading.Thread(target=_run, daemon=True)
        self._server_thread.start()
