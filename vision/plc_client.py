from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from pycomm3 import SLCDriver

logger = logging.getLogger(__name__)


@dataclass
class OrderContext:
    """Datos informativos de la orden activa enviados por la estación de control."""
    num_orden: int = 0
    parametro: int = 0
    num_pallet: int = 0


class PLCClient:
    """Cliente EtherNet/IP para MicroLogix 1400 usando direccionamiento SLC/MicroLogix."""

    def __init__(self, ip_address: str, heartbeat_interval_sec: float = 0.5) -> None:
        self.ip_address = ip_address
        self.heartbeat_interval_sec = heartbeat_interval_sec
        self._driver: SLCDriver | None = None
        self._hb_state: bool = False
        self._last_hb_time: float = 0.0

    @property
    def is_connected(self) -> bool:
        return self._driver is not None and self._driver.connected

    def connect(self) -> bool:
        """Abre o reabre la conexión EtherNet/IP con el PLC."""
        try:
            if self._driver is not None:
                try:
                    self._driver.close()
                except Exception:
                    pass
            self._driver = SLCDriver(self.ip_address)
            self._driver.open()
            if self._driver.connected:
                logger.info("Conectado al MicroLogix 1400 en %s", self.ip_address)
                return True
            logger.warning("No se pudo establecer conexión con el PLC en %s", self.ip_address)
            return False
        except Exception as exc:
            logger.error("Error al conectar con el PLC (%s): %s", self.ip_address, exc)
            return False

    def close(self) -> None:
        """Cierra limpiamente la sesión con el PLC."""
        if self._driver is not None:
            try:
                self._driver.close()
            except Exception:
                pass
            self._driver = None

    def _ensure_connected(self) -> bool:
        if self.is_connected:
            return True
        return self.connect()

    def _write_tags(self, writes: list[tuple[str, Any]]) -> bool:
        """Escribe una o varias direcciones (ej. [('B3:0/1', True), ('N7:0', 1)])."""
        if not self._ensure_connected() or self._driver is None:
            return False
        try:
            results = self._driver.write(*writes)
            if not isinstance(results, list):
                results = [results]
            for item in results:
                if item.error:
                    logger.error("Error escribiendo %s: %s", item.tag, item.error)
                    return False
            return True
        except Exception as exc:
            logger.error("Excepción al escribir en PLC: %s", exc)
            self.close()
            return False

    def read_request_flag(self) -> bool | None:
        """Lee B3:0/0 (VIS_REQ_INSP). Devuelve None si hubo error de comunicación."""
        if not self._ensure_connected() or self._driver is None:
            return None
        try:
            resp = self._driver.read("B3:0/0")
            if resp.error:
                logger.error("Error leyendo B3:0/0: %s", resp.error)
                return None
            return bool(resp.value)
        except Exception as exc:
            logger.error("Excepción leyendo B3:0/0: %s", exc)
            self.close()
            return None

    def read_order_context(self) -> OrderContext:
        """Lee N40:1 (orden), N40:2 (parámetro) y N40:3 (pallet) para trazabilidad."""
        ctx = OrderContext()
        if not self._ensure_connected() or self._driver is None:
            return ctx
        try:
            resps = self._driver.read("N40:1", "N40:2", "N40:3")
            if not isinstance(resps, list):
                resps = [resps]
            values: dict[str, int] = {}
            for r in resps:
                if not r.error and r.value is not None:
                    values[r.tag] = int(r.value)
            ctx.num_orden = values.get("N40:1", 0)
            ctx.parametro = values.get("N40:2", 0)
            ctx.num_pallet = values.get("N40:3", 0)
        except Exception as exc:
            logger.warning("No se pudo leer contexto de orden (N40:1-N40:3): %s", exc)
        return ctx

    def send_inspection_result(self, code: int, confidence: int) -> bool:
        """Escribe código (0..4) en N7:0, confianza (0..100) en N7:1 y enclava B3:0/1 (ACK_DONE)."""
        clamped_conf = max(0, min(100, int(confidence)))
        return self._write_tags([
            ("N7:0", int(code)),
            ("N7:1", clamped_conf),
            ("B3:0/2", False),
            ("B3:0/1", True),
        ])

    def send_inspection_error(self, error_code: int = 102) -> bool:
        """Escribe código de error en N7:2 y enclava B3:0/2 (ACK_ERR)."""
        return self._write_tags([
            ("N7:2", int(error_code)),
            ("B3:0/1", False),
            ("B3:0/2", True),
        ])

    def tick_heartbeat(self) -> None:
        """Alterna B3:0/3 (VIS_HB_PC) cada heartbeat_interval_sec para mantener VIS_ONLINE."""
        now = time.monotonic()
        if (now - self._last_hb_time) < self.heartbeat_interval_sec:
            return
        self._last_hb_time = now
        self._hb_state = not self._hb_state
        self._write_tags([("B3:0/3", self._hb_state)])
