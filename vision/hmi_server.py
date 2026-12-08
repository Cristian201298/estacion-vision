from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from flask import Flask, Response, jsonify, render_template_string, request

VALID_UI_STATES = {"IDLE", "WORKING", "DECIDED_OK", "DECIDED_DENIED"}


def resolve_log_dir(log_dir: str | Path) -> Path:
    """Una carpeta relativa se toma junto a este archivo, igual que en CsvLogger.

    Asi la auditoria y el CSV quedan en la misma carpeta (vision/logs) sin
    importar desde donde se lance el programa.
    """
    path = Path(log_dir)
    if path.is_absolute():
        return path
    return Path(__file__).resolve().parent / path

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
      --panel-border: #2c3846;
      --accent: #38bdf8;
    }
    html[data-theme="light"] {
      --bg: #f1f5f9;
      --surface: #ffffff;
      --surface-2: #f8fafc;
      --text: #0f172a;
      --muted: #475569;
      --panel-border: #cbd5e1;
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
    }
    header {
      position: relative;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 14px 20px;
      background: var(--surface);
      border-bottom: 1px solid var(--panel-border);
    }
    header h1 {
      margin: 0;
      font-size: 1.35rem;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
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
      border: 1px solid var(--panel-border);
      border-radius: 6px;
      padding: 7px 12px;
      font-size: 0.85rem;
      font-weight: 600;
      cursor: pointer;
    }
    .btn:hover { border-color: var(--accent); }
    .btn.active { border-color: var(--accent); color: var(--accent); }
    .btn.danger { border-color: #ef4444; color: #ef4444; }
    .layout {
      flex: 1;
      display: grid;
      grid-template-columns: 250px 1fr;
      min-height: calc(100vh - 58px);
    }
    aside {
      background: var(--surface);
      border-right: 1px solid var(--panel-border);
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
      border: 1px solid var(--panel-border);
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
      background: #ef4444;
    }
    .dot.online { background: #22c55e; }
    main {
      padding: 20px 24px;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 16px;
    }
    .view {
      width: 100%;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 16px;
    }
    .hidden { display: none !important; }
    .cam-frame {
      width: 100%;
      max-width: 760px;
      aspect-ratio: 4 / 3;
      max-height: 440px;
      background: #000;
      border-width: 8px;
      border-style: solid;
      border-color: #64748b;
      border-radius: 10px;
      overflow: hidden;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: border-color 0.12s linear, box-shadow 0.12s linear;
    }
    .cam-frame.st-IDLE {
      border-color: #64748b;
      box-shadow: none;
    }
    .cam-frame.st-WORKING {
      border-color: #facc15;
      box-shadow: 0 0 20px rgba(250, 204, 21, 0.45);
    }
    .cam-frame.st-DECIDED_OK {
      border-color: #22c55e;
      box-shadow: 0 0 20px rgba(34, 197, 94, 0.45);
    }
    .cam-frame.st-DECIDED_DENIED {
      border-color: #ef4444;
      box-shadow: 0 0 20px rgba(239, 68, 68, 0.45);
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
      border: 1px solid var(--panel-border);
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
    .field-val { font-size: 1.15rem; font-weight: 700; }
    .tag-pill {
      display: inline-block;
      padding: 4px 12px;
      border-radius: 6px;
      font-weight: 800;
      font-size: 1.05rem;
      border: 1px solid var(--panel-border);
    }
    .tag-2 { color: #22c55e; border-color: #22c55e; background: rgba(34, 197, 94, 0.15); }
    .tag-3 { color: #ef4444; border-color: #ef4444; background: rgba(239, 68, 68, 0.15); }
    .tag-work { color: #facc15; border-color: #facc15; background: rgba(250, 204, 21, 0.15); }
    .hist-box {
      width: 100%;
      max-width: 1020px;
      background: var(--surface);
      border: 1px solid var(--panel-border);
      border-radius: 10px;
      padding: 16px 20px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    .hist-top {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
    }
    .hist-top h2 { margin: 0; font-size: 1.08rem; }
    .filters, .admin-bar {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }
    .admin-bar {
      background: var(--surface-2);
      border: 1px solid var(--panel-border);
      border-radius: 8px;
      padding: 10px 12px;
    }
    input, select {
      background: var(--surface-2);
      color: var(--text);
      border: 1px solid var(--panel-border);
      border-radius: 6px;
      padding: 6px 10px;
      font-size: 0.85rem;
    }
    .status-msg { font-size: 0.82rem; color: var(--muted); }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; }
    th, td {
      padding: 8px 10px;
      border-bottom: 1px solid var(--panel-border);
      text-align: left;
      font-size: 0.88rem;
    }
    th {
      color: var(--muted);
      font-size: 0.75rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }
    .t2 { color: #22c55e; font-weight: 700; }
    .t3 { color: #ef4444; font-weight: 700; }
  </style>
</head>
<body>
  <header>
    <h1>Estacion de Vision</h1>
    <div class="header-actions">
      <button class="btn active" id="tabOperacionBtn" onclick="switchTab('operacion')">Operacion</button>
      <button class="btn" id="tabHistorialBtn" onclick="switchTab('historial')">Historial</button>
      <button class="btn" id="themeBtn" onclick="toggleTheme()">Tema: Oscuro</button>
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
      <div class="view" id="viewOperacion">
        <div class="cam-frame st-IDLE" id="camFrame">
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
      </div>

      <div class="view hidden" id="viewHistorial">
        <section class="hist-box">
          <div class="hist-top">
            <h2>Auditoria de Inspecciones</h2>
            <div class="filters">
              <label class="status-msg">Desde: <input type="date" id="dateFrom" onchange="fetchHistory()" /></label>
              <label class="status-msg">Hasta: <input type="date" id="dateTo" onchange="fetchHistory()" /></label>
              <select id="tagFilter" onchange="fetchHistory()">
                <option value="">Todas (N40:5)</option>
                <option value="2">2 - OK</option>
                <option value="3">3 - DENEGADO</option>
              </select>
              <button class="btn" onclick="clearFilters()">Limpiar</button>
            </div>
          </div>

          <div class="admin-bar" id="adminControls">
            <input type="password" id="adminPass" placeholder="Contrasena autorizada" />
            <button class="btn" onclick="unlockAdmin()">Autorizar borrado</button>
            <button class="btn danger" id="delFilteredBtn" onclick="deleteFiltered()" disabled>Borrar filtrados</button>
            <button class="btn danger" id="delAllBtn" onclick="deleteAll()" disabled>Borrar todo</button>
            <span class="status-msg" id="adminStatus">Solo lectura</span>
          </div>

          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Hora</th>
                  <th>Pieza / Clase</th>
                  <th>Etiqueta N40:5</th>
                  <th>Orden</th>
                  <th>Pallet</th>
                  <th id="thAction">Accion</th>
                </tr>
              </thead>
              <tbody id="histBody"></tbody>
            </table>
          </div>
        </section>
      </div>
    </main>
  </div>

  <script>
    const urlParams = new URLSearchParams(window.location.search);
    const readOnlyMode = urlParams.get("readonly") === "1";
    let adminToken = sessionStorage.getItem("hmi_admin_token") || "";

    const savedTheme = localStorage.getItem("hmi_theme") || "dark";
    applyTheme(savedTheme);

    if (readOnlyMode) {
      document.getElementById("adminControls").classList.add("hidden");
      document.getElementById("thAction").classList.add("hidden");
    }

    function applyTheme(theme) {
      document.documentElement.setAttribute("data-theme", theme);
      localStorage.setItem("hmi_theme", theme);
      document.getElementById("themeBtn").textContent = theme === "dark" ? "Tema: Oscuro" : "Tema: Claro";
    }

    function toggleTheme() {
      const cur = document.documentElement.getAttribute("data-theme") || "dark";
      applyTheme(cur === "dark" ? "light" : "dark");
    }

    function switchTab(tab) {
      const isHist = tab === "historial";
      document.getElementById("viewOperacion").classList.toggle("hidden", isHist);
      document.getElementById("viewHistorial").classList.toggle("hidden", !isHist);
      document.getElementById("tabOperacionBtn").classList.toggle("active", !isHist);
      document.getElementById("tabHistorialBtn").classList.toggle("active", isHist);
      if (isHist) fetchHistory();
    }

    function applyUiState(uiState, lp) {
      const st = ["IDLE", "WORKING", "DECIDED_OK", "DECIDED_DENIED"].includes(uiState) ? uiState : "IDLE";
      const frame = document.getElementById("camFrame");
      frame.classList.remove("st-IDLE", "st-WORKING", "st-DECIDED_OK", "st-DECIDED_DENIED");
      frame.classList.add("st-" + st);

      const badge = document.getElementById("tagBadge");
      if (st === "WORKING") {
        badge.textContent = "EVALUANDO...";
        badge.className = "tag-pill tag-work";
        return;
      }

      if (lp && (Number(lp.n40_5) === 2 || Number(lp.n40_5) === 3)) {
        const tag = Number(lp.n40_5);
        document.getElementById("pieceDetected").textContent = lp.detected ? "Pieza detectada" : "Sin pieza / Vacio";
        document.getElementById("pieceName").textContent = lp.label || "-";
        badge.textContent = tag === 2 ? "2 - OK" : "3 - DENEGADO";
        badge.className = "tag-pill " + (tag === 2 ? "tag-2" : "tag-3");
      } else {
        badge.textContent = "-";
        badge.className = "tag-pill";
      }
    }

    async function pollState() {
      try {
        const res = await fetch("/api/state", { cache: "no-store" });
        if (!res.ok) return;
        const data = await res.json();

        document.getElementById("plcDot").classList.toggle("online", Boolean(data.plc_connected));
        document.getElementById("camDot").classList.toggle("online", Boolean(data.camera_connected));
        document.getElementById("visDot").classList.toggle("online", Boolean(data.vision_ready));

        if (data.plc_ip) document.getElementById("plcIpSub").textContent = data.plc_ip;
        document.getElementById("camSub").textContent = data.camera_connected ? "Activa" : "Desconectada";
        document.getElementById("visSub").textContent = data.vision_ready ? "Listo" : "Inactivo";

        applyUiState(data.ui_state, data.last_piece);
        const curKey = data.last_piece ? data.last_piece.key : null;
        if (curKey && curKey !== window._lastHistKey) {
          window._lastHistKey = curKey;
          if (!document.getElementById("viewHistorial").classList.contains("hidden")) {
            fetchHistory();
          }
        }


      } catch (_) {}
    }

    function updateAdminButtons(enabled, msg) {
      document.getElementById("delFilteredBtn").disabled = !enabled || readOnlyMode;
      document.getElementById("delAllBtn").disabled = !enabled || readOnlyMode;
      if (msg) document.getElementById("adminStatus").textContent = msg;
    }

    async function unlockAdmin() {
      const pw = document.getElementById("adminPass").value;
      if (!pw) {
        updateAdminButtons(false, "Escriba la contrasena");
        return;
      }
      try {
        const res = await fetch("/api/auth", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ password: pw }),
        });
        if (res.ok) {
          const d = await res.json();
          adminToken = d.token || "";
          sessionStorage.setItem("hmi_admin_token", adminToken);
          document.getElementById("adminPass").value = "";
          updateAdminButtons(true, "Borrado autorizado");
          await fetchHistory();
        } else if (res.status === 403) {
          updateAdminButtons(false, "Borrado deshabilitado: falta HMI_ADMIN_PASS");
        } else {
          updateAdminButtons(false, "Contrasena incorrecta (" + res.status + ")");
        }
      } catch (err) {
        updateAdminButtons(false, "Error de red al autenticar");
      }
    }

    function clearFilters() {
      document.getElementById("dateFrom").value = "";
      document.getElementById("dateTo").value = "";
      document.getElementById("tagFilter").value = "";
      fetchHistory();
    }

    async function fetchHistory() {
      const qs = new URLSearchParams();
      const df = document.getElementById("dateFrom").value;
      const dt = document.getElementById("dateTo").value;
      const tf = document.getElementById("tagFilter").value;
      if (df) qs.set("date_from", df);
      if (dt) qs.set("date_to", dt);
      if (tf) qs.set("n40_5", tf);

      const res = await fetch("/api/history?" + qs.toString(), { cache: "no-store" });
      if (!res.ok) return;
      const rows = await res.json();
      const canDel = Boolean(adminToken) && !readOnlyMode;
      updateAdminButtons(canDel);

      const body = document.getElementById("histBody");
      body.innerHTML = rows.map(r => {
        const n405 = Number(r.n40_5) === 2 ? 2 : 3;
        const cls = n405 === 2 ? "t2" : "t3";
        const dtStr = `${r.date || ""} ${r.timestamp || ""}`.trim();
        const delCell = readOnlyMode
          ? ""
          : `<td><button class="btn danger" onclick="deleteOne('${r.id}')" ${canDel ? "" : "disabled"}>Eliminar</button></td>`;
        return `<tr>
          <td>${dtStr || "-"}</td>
          <td>${r.label || "-"}</td>
          <td class="${cls}">${n405} (${n405 === 2 ? "OK" : "DENEGADO"})</td>
          <td>${r.num_orden ?? "-"}</td>
          <td>${r.num_pallet ?? "-"}</td>
          ${delCell}
        </tr>`;
      }).join("");
    }

    function handleAuthFail(code) {
      adminToken = "";
      sessionStorage.removeItem("hmi_admin_token");
      updateAdminButtons(false, "No autorizado (" + code + "): autorice de nuevo");
      fetchHistory();
    }

    async function deleteOne(recId) {
      if (!adminToken) {
        updateAdminButtons(false, "Primero pulse Autorizar borrado");
        return;
      }
      try {
        const res = await fetch("/api/history/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Admin-Token": adminToken },
          body: JSON.stringify({ ids: [String(recId)] }),
        });
        if (res.ok) {
          updateAdminButtons(true, "Registro eliminado");
          await fetchHistory();
        } else {
          handleAuthFail(res.status);
        }
      } catch (_) {
        updateAdminButtons(true, "Error de red al eliminar");
      }
    }

    async function deleteFiltered() {
      if (!adminToken) {
        updateAdminButtons(false, "Primero pulse Autorizar borrado");
        return;
      }
      try {
        const res = await fetch("/api/history/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Admin-Token": adminToken },
          body: JSON.stringify({
            date_from: document.getElementById("dateFrom").value,
            date_to: document.getElementById("dateTo").value,
            n40_5: document.getElementById("tagFilter").value,
          }),
        });
        if (res.ok) {
          updateAdminButtons(true, "Registros filtrados eliminados");
          await fetchHistory();
        } else {
          handleAuthFail(res.status);
        }
      } catch (_) {
        updateAdminButtons(true, "Error de red al borrar filtrados");
      }
    }

    async function deleteAll() {
      if (!adminToken) {
        updateAdminButtons(false, "Primero pulse Autorizar borrado");
        return;
      }
      try {
        const res = await fetch("/api/history/clear", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Admin-Token": adminToken },
        });
        if (res.ok) {
          updateAdminButtons(true, "Historial eliminado");
          await fetchHistory();
        } else {
          handleAuthFail(res.status);
        }
      } catch (_) {
        updateAdminButtons(true, "Error de red al borrar todo");
      }
    }

    if (adminToken && !readOnlyMode) {
      updateAdminButtons(true, "Borrado autorizado");
    }
    setInterval(pollState, 150);
    pollState();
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
        max_history: int = 5000,
        admin_password: str | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.plc_ip = plc_ip
        self.log_dir = resolve_log_dir(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.audit_path = self.log_dir / "auditoria_inspecciones.jsonl"
        self._frame_provider = frame_provider
        self.max_history = max(50, int(max_history))
        # No hay contrasena por defecto: sin HMI_ADMIN_PASS el borrado queda deshabilitado.
        raw_pw = admin_password or os.environ.get("HMI_ADMIN_PASS") or ""
        self._pw_hash = hashlib.sha256(raw_pw.encode("utf-8")).hexdigest() if raw_pw else None
        self._active_token: str | None = None

        self._lock = threading.Lock()
        self._plc_connected = False
        self._camera_connected = False
        self._vision_ready = False
        self._ctrl_orden = 0
        self._evaluating = False
        self._ui_state = "IDLE"
        self._last_piece: dict[str, Any] | None = None
        self._history: list[dict[str, Any]] = []
        self._latest_jpeg: bytes | None = None
        self._seq = 0

        self._load_persisted_history()
        self.app = Flask(__name__)
        self._register_routes()
        self._server_thread: threading.Thread | None = None

    def _load_persisted_history(self) -> None:
        if not self.audit_path.exists():
            return
        try:
            loaded: list[dict[str, Any]] = []
            for line in self.audit_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                item = json.loads(line)
                if isinstance(item, dict) and item.get("id"):
                    loaded.append(item)
            self._history = loaded[-self.max_history :]
            self._seq = len(self._history)
        except Exception:
            pass

    def _remove_from_audit_file(self, removed_ids: set[Any]) -> None:
        """Quita del archivo solo los registros borrados.

        El archivo guarda mas registros de los que caben en memoria
        (`max_history`); reescribirlo desde la memoria perderia los antiguos.
        """
        if not removed_ids or not self.audit_path.exists():
            return
        try:
            kept: list[str] = []
            for line in self.audit_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    kept.append(line)
                    continue
                if isinstance(item, dict) and item.get("id") in removed_ids:
                    continue
                kept.append(line)
            self.audit_path.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
        except Exception:
            pass

    def _clear_audit_file(self) -> None:
        try:
            self.audit_path.write_text("", encoding="utf-8")
        except Exception:
            pass

    def _is_authorized(self) -> bool:
        tok = request.headers.get("X-Admin-Token", "").strip()
        with self._lock:
            return bool(tok and self._active_token and hmac.compare_digest(tok, self._active_token))

    def _register_routes(self) -> None:
        @self.app.get("/")
        def index() -> str:
            return render_template_string(MAIN_HTML)

        @self.app.get("/api/state")
        def api_state() -> Any:
            with self._lock:
                return jsonify(
                    {
                        "plc_ip": self.plc_ip,
                        "plc_connected": self._plc_connected,
                        "camera_connected": self._camera_connected,
                        "vision_ready": self._vision_ready,
                        "ctrl_orden": self._ctrl_orden,
                        "evaluating": self._evaluating,
                        "ui_state": self._ui_state,
                        "last_piece": self._last_piece,
                    }
                )

        @self.app.get("/api/history")
        def api_history() -> Any:
            date_from = (request.args.get("date_from") or "").strip()
            date_to = (request.args.get("date_to") or "").strip()
            n40_5_q = (request.args.get("n40_5") or "").strip()
            with self._lock:
                rows = list(reversed(self._history))
            filtered = []
            for r in rows:
                d = str(r.get("date") or "")
                if date_from and d < date_from:
                    continue
                if date_to and d > date_to:
                    continue
                if n40_5_q in ("2", "3") and str(r.get("n40_5")) != n40_5_q:
                    continue
                filtered.append(r)
            return jsonify(filtered)

        @self.app.post("/api/auth")
        def api_auth() -> Any:
            if self._pw_hash is None:
                return jsonify({"ok": False, "error": "Borrado deshabilitado: falta HMI_ADMIN_PASS"}), 403
            payload = request.get_json(silent=True) or {}
            pw = str(payload.get("password") or "")
            cand = hashlib.sha256(pw.encode("utf-8")).hexdigest()
            if not hmac.compare_digest(cand, self._pw_hash):
                return jsonify({"ok": False}), 401
            tok = hashlib.sha256(f"{time.time_ns()}-{os.urandom(16).hex()}".encode()).hexdigest()
            with self._lock:
                self._active_token = tok
            return jsonify({"ok": True, "token": tok})

        @self.app.post("/api/history/delete")
        def api_history_delete() -> Any:
            if not self._is_authorized():
                return jsonify({"error": "No autorizado"}), 403
            payload = request.get_json(silent=True) or {}
            ids = set(payload.get("ids") or [])
            date_from = str(payload.get("date_from") or "").strip()
            date_to = str(payload.get("date_to") or "").strip()
            n40_5_q = str(payload.get("n40_5") or "").strip()

            with self._lock:
                listed_before = {r.get("id") for r in self._history}
                if ids:
                    self._history = [r for r in self._history if r.get("id") not in ids]
                else:
                    kept = []
                    for r in self._history:
                        d = str(r.get("date") or "")
                        match = True
                        if date_from and d < date_from:
                            match = False
                        if date_to and d > date_to:
                            match = False
                        if n40_5_q in ("2", "3") and str(r.get("n40_5")) != n40_5_q:
                            match = False
                        if not match:
                            kept.append(r)
                    self._history = kept
                self._remove_from_audit_file(listed_before - {r.get("id") for r in self._history})
            return jsonify({"ok": True})

        @self.app.post("/api/history/clear")
        def api_history_clear() -> Any:
            if not self._is_authorized():
                return jsonify({"error": "No autorizado"}), 403
            with self._lock:
                self._history = []
                self._clear_audit_file()
            return jsonify({"ok": True})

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
                    time.sleep(0.05)

            return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")

    def set_frame_provider(self, provider: Callable[[], bytes | None] | None) -> None:
        with self._lock:
            self._frame_provider = provider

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

    def set_ui_state(self, state: str) -> None:
        st = str(state or "IDLE").upper()
        if st not in VALID_UI_STATES:
            st = "IDLE"
        with self._lock:
            self._ui_state = st
            self._evaluating = st == "WORKING"
            self._ctrl_orden = 1 if st == "WORKING" else 0

    def set_cycle_state(self, ctrl_orden: int, evaluating: bool) -> None:
        with self._lock:
            self._ctrl_orden = int(ctrl_orden)
            self._evaluating = bool(evaluating)
            if self._evaluating or self._ctrl_orden == 1:
                self._ui_state = "WORKING"
            else:
                self._ui_state = "IDLE"

    def update_camera_status(self, connected: bool, source: str = "", message: str = "") -> None:
        with self._lock:
            self._camera_connected = bool(connected)

    def update_plc_status(self, connected: bool, ip: str | None = None, message: str = "", **kwargs: Any) -> None:
        with self._lock:
            self._plc_connected = bool(connected)
            if ip:
                self.plc_ip = ip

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
        lbl_norm = str(label or "").strip() or "vacio"
        is_ok = lbl_norm.lower() in ("cilindro_ok", "rectangulo_ok")
        resolved_n40_5 = 2 if is_ok else 3
        if n40_5 in (2, 3):
            resolved_n40_5 = int(n40_5)
        detected = lbl_norm.lower() not in ("", "vacio", "pallet_vacio", "sin_deteccion")
        now = datetime.now()
        date_str = now.strftime("%Y-%m-%d")
        ts_str = now.strftime("%H:%M:%S")

        with self._lock:
            self._seq += 1
            rec_id = f"{now.strftime('%Y%m%d%H%M%S')}-{self._seq}"
            entry = {
                "id": rec_id,
                "key": f"{self._seq}-{time.monotonic_ns()}",
                "date": date_str,
                "timestamp": ts_str,
                "num_orden": num_orden,
                "num_pallet": num_pallet,
                "label": lbl_norm,
                "code": int(code),
                "confidence": round(float(confidence), 4),
                "cycle_seconds": round(float(cycle_seconds), 3),
                "n40_5": resolved_n40_5,
                "n40_5_text": n40_5_text or ("2 - OK" if resolved_n40_5 == 2 else "3 - DENEGADO"),
                "detected": detected,
            }
            self._last_piece = {
                "key": entry["key"],
                "detected": detected,
                "label": entry["label"],
                "n40_5": resolved_n40_5,
            }
            self._evaluating = False
            self._ctrl_orden = 0
            self._ui_state = "DECIDED_OK" if resolved_n40_5 == 2 else "DECIDED_DENIED"
            self._history.append(entry)
            if len(self._history) > self.max_history:
                self._history = self._history[-self.max_history :]
            try:
                with self.audit_path.open("a", encoding="utf-8") as af:
                    af.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except Exception:
                pass
        return entry

    def start(self) -> None:
        if self._server_thread and self._server_thread.is_alive():
            return

        def _run() -> None:
            self.app.run(host=self.host, port=self.port, threaded=True, use_reloader=False)

        self._server_thread = threading.Thread(target=_run, daemon=True)
        self._server_thread.start()
