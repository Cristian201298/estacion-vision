from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from pycomm3 import SLCDriver

logger = logging.getLogger("vision.plc_client")


@dataclass
class PlcStatus:
    ctrl_orden: int = 0
    num_orden: int = 0
    parametro: int = 0
    num_pallet: int = 0
    est_estado: int = 0
    est_cod_error: int = 0
    arrancar: bool = False
    terminado: bool = False
    falla: bool = False
    no_disponible: bool = False

    @property
    def trigger_vision(self) -> bool:
        # Inicia inspeccion cuando la estacion esta trabajando (1) o recibe orden (1)
        # y el bit ARRANCAR (B41:0/0) esta activo sin haber marcado TERMINADO/FALLA.
        return self.arrancar and (not self.terminado) and (not self.falla) and (not self.no_disponible)

    @property
    def busy(self) -> bool:
        return self.est_estado == 1


class PlcClient:
    """Cliente EtherNet/IP basado en pycomm3 para MicroLogix 1400 Series B."""

    def __init__(
        self,
        ip_address: str,
        poll_interval_sec: float = 0.05,
        heartbeat_interval_sec: float = 0.5,
    ) -> None:
        self.ip_address = ip_address
        self.poll_interval_sec = poll_interval_sec
        self.heartbeat_interval_sec = heartbeat_interval_sec
        self._driver: SLCDriver | None = None
        self._connected: bool = False
        self._last_heartbeat: float = 0.0
        self._heartbeat_state: bool = False

    @property
    def is_connected(self) -> bool:
        return self._connected and self._driver is not None

    def connect(self) -> bool:
        try:
            driver = SLCDriver(self.ip_address)
            driver.open()
            self._driver = driver
            self._connected = True
            logger.info("Conectado al MicroLogix 1400 en %s", self.ip_address)
            return True
        except Exception as exc:
            self._driver = None
            self._connected = False
            logger.warning("No se pudo conectar al PLC (%s): %s", self.ip_address, exc)
            return False

    def disconnect(self) -> None:
        if self._driver is not None:
            try:
                self._driver.close()
            except Exception as exc:
                logger.debug("Error al cerrar conexion PLC: %s", exc)
        self._driver = None
        self._connected = False

    def _ensure_connection(self) -> bool:
        if self.is_connected:
            return True
        return self.connect()

    def tick_heartbeat(self) -> None:
        if not self._ensure_connection() or self._driver is None:
            return
        now = time.monotonic()
        if now - self._last_heartbeat < self.heartbeat_interval_sec:
            return
        self._last_heartbeat = now
        self._heartbeat_state = not self._heartbeat_state
        try:
            # Bit de latido en B3:0/3 (no toca B41:0 ni N40:0-N40:5)
            self._driver.write(("B3:0/3", 1 if self._heartbeat_state else 0))
        except Exception as exc:
            logger.warning("Fallo al escribir heartbeat en PLC: %s", exc)
            self._connected = False

    def read_status(self) -> PlcStatus | None:
        if not self._ensure_connection() or self._driver is None:
            return None
        try:
            tags = [
                "N40:0",
                "N40:1",
                "N40:2",
                "N40:3",
                "N40:5",
                "N40:6",
                "B41:0/0",
                "B41:0/1",
                "B41:0/2",
                "B41:0/3",
            ]
            results = self._driver.read(*tags)
            values = {item.tag: item.value for item in results if not item.error}
            if len(values) < len(tags):
                return None

            return PlcStatus(
                ctrl_orden=int(values["N40:0"] or 0),
                num_orden=int(values["N40:1"] or 0),
                parametro=int(values["N40:2"] or 0),
                num_pallet=int(values["N40:3"] or 0),
                est_estado=int(values["N40:5"] or 0),
                est_cod_error=int(values["N40:6"] or 0),
                arrancar=bool(values["B41:0/0"]),
                terminado=bool(values["B41:0/1"]),
                falla=bool(values["B41:0/2"]),
                no_disponible=bool(values["B41:0/3"]),
            )
        except Exception as exc:
            logger.warning("Error al leer estado del PLC: %s", exc)
            self._connected = False
            return None

    def set_busy(self, busy: bool) -> None:
        if not self._ensure_connection() or self._driver is None:
            return
        try:
            # Si la rutina esta en manual/paro o trabajando, refleja estado en N40:5 solo si no es controlado por LAD 3
            if busy:
                self._driver.write(("N40:6", 0))
        except Exception as exc:
            logger.warning("Error al limpiar codigo de error previo: %s", exc)

    def write_result(self, code: int, error_code: int = 0) -> None:
        if not self._ensure_connection() or self._driver is None:
            return
        try:
            # Escribe codigo de error (N40:6) y senaliza TERMINADO (B41:0/1) o FALLA (B41:0/2)
            # respetando las reglas de la plantilla (LAD 3 resetea B41:0/1 y B41:0/2)
            self._driver.write(("N40:6", int(error_code)))
            if error_code == 0:
                self._driver.write(("N40:6", int(code)))
                self._driver.write(("B41:0/1", 1))
            else:
                self._driver.write(("B41:0/2", 1))
        except Exception as exc:
            logger.warning("Error al escribir resultado en PLC: %s", exc)
            self._connected = False


