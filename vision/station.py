"""Ciclo de la estacion de vision segun la plantilla de estacion del CIM.

La comunicacion con Control vive en el LAD 3 del PLC. Python es "la rutina":
espera ARRANCAR (B41:0/0), inspecciona y contesta con TERMINADO (B41:0/1) o
con FALLA (B41:0/2) y un codigo en N40:6. Nunca escribe N40:0 a N40:5.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from verdict import FAULT_VISION_ERROR, Verdict, decide
from voting import Vote, is_settled, vote

logger = logging.getLogger("vision.station")

# N40:2 de la orden -> tipo de pieza que Control espera en el pallet.
DEFAULT_PIECE_TYPES: Mapping[int, str] = {1: "cilindro", 2: "rectangulo"}

# Orden, pallet y tipo de pieza: lo que distingue una orden de la siguiente.
OrderKey = tuple[int, int, int]


def _key_of(status: Any) -> OrderKey:
    return (status.num_orden, status.num_pallet, status.parametro)


@dataclass(frozen=True)
class InspectionSettings:
    max_samples: int = 5
    max_seconds: float = 10.0
    # Preset de T4:0 en el LAD 4 del PLC. Pasado ese tiempo el PLC ya cerro la
    # orden con la falla 101, asi que Python no debe contestarla.
    plc_work_limit_seconds: float = 20.0
    piece_types: Mapping[int, str] = field(default_factory=lambda: dict(DEFAULT_PIECE_TYPES))


@dataclass
class _Pending:
    """Veredicto ya decidido que el PLC todavia no recibe."""

    order: OrderKey
    verdict: Verdict
    started: float
    status: Any
    vote: Vote | None = None
    seconds: float = 0.0
    recorded: bool = False
    warned: bool = False


class Station:
    def __init__(
        self,
        plc: Any,
        sample: Callable[[], Any],
        hmi: Any,
        recorder: Any,
        settings: InspectionSettings | None = None,
        clock: Callable[[], float] = time.monotonic,
        on_sample: Callable[[Any], None] | None = None,
        on_vote: Callable[[Vote], None] | None = None,
    ) -> None:
        self.plc = plc
        self.sample = sample
        self.hmi = hmi
        self.recorder = recorder
        self.settings = settings or InspectionSettings()
        self.clock = clock
        self.on_sample = on_sample
        self.on_vote = on_vote
        self._pending: _Pending | None = None

    def poll(self) -> None:
        """Una vuelta del ciclo: lee el PLC y hace lo que toque."""
        status = self.plc.read_status()
        if status is None:
            self.hmi.update_plc_status(connected=False, ip=self.plc.ip_address)
            return

        self.hmi.update_plc_status(
            connected=True,
            ip=self.plc.ip_address,
            ctrl_orden=status.ctrl_orden,
            num_orden=status.num_orden,
            num_pallet=status.num_pallet,
            est_estado=status.est_estado,
            est_cod_error=status.est_cod_error,
        )

        if not status.trigger_vision:
            # Sin ARRANCAR no hay trabajo: o no hay orden, o ya se contesto,
            # o Control la retiro. Un veredicto sin entregar ya no sirve.
            self._pending = None
            if status.ctrl_orden != 1:
                self.hmi.set_ui_state("IDLE")
            return

        if self._pending is not None:
            another_order = self._pending.order != _key_of(status)
            if another_order or self._too_late(self._pending.started):
                self._pending = None

        if self._pending is None:
            self._pending = self._inspect(status)
            if self._pending is None:
                return

        self._report(self._pending)

    def _inspect(self, status: Any) -> _Pending | None:
        """Devuelve el veredicto, o None si la orden ya no espera respuesta."""
        self.hmi.set_ui_state("WORKING")
        logger.info(
            "ARRANCAR encendido -> Orden=%d, Pallet=%d, Pieza pedida=%d",
            status.num_orden,
            status.num_pallet,
            status.parametro,
        )
        order = _key_of(status)
        started = self.clock()
        try:
            readings = self._collect(order, started)
        except Exception as exc:
            logger.error("Error de camara o del modelo durante la inspeccion: %s", exc)
            if not self._order_still_waits(order, started):
                logger.info("La orden %d ya no espera respuesta: no se reporta el error", status.num_orden)
                return None
            self.hmi.set_ui_state("DECIDED_DENIED")
            return _Pending(order, Verdict(ok=False, fault_code=FAULT_VISION_ERROR), started, status)

        if readings is None:
            logger.info("La orden %d ya no espera respuesta: inspeccion abandonada, no se reporta", status.num_orden)
            return None

        result = vote(readings)
        verdict = decide(result, self.settings.piece_types.get(status.parametro))
        seconds = self.clock() - started
        if self.on_vote is not None:
            self.on_vote(result)
        logger.info(
            "Inspeccion decidida -> [%d] %s (conf=%.2f, lecturas=%d, %.1f s) -> %s",
            result.code,
            result.label,
            result.confidence,
            result.samples,
            seconds,
            verdict.text,
        )
        return _Pending(order, verdict, started, status, vote=result, seconds=seconds)

    def _collect(self, order: OrderKey, started: float) -> list[Any] | None:
        # La primera lectura se descarta: la pieza todavia se esta asentando.
        self.sample()

        readings: list[Any] = []
        # max_seconds impide empezar lecturas nuevas; no corta una que ya empezo.
        while len(readings) < self.settings.max_samples and self.clock() - started < self.settings.max_seconds:
            if not self._order_still_waits(order, started):
                return None
            reading = self.sample()
            readings.append(reading)
            if self.on_sample is not None:
                self.on_sample(reading)
            if is_settled(readings, self.settings.max_samples):
                break

        if not self._order_still_waits(order, started):
            return None
        return readings

    def _too_late(self, started: float) -> bool:
        return self.clock() - started >= self.settings.plc_work_limit_seconds

    def _order_still_waits(self, order: OrderKey, started: float) -> bool:
        """True si la orden que se esta inspeccionando sigue esperando respuesta.

        ARRANCAR encendido no basta: mientras una lectura estaba detenida, el
        PLC pudo cerrar esta orden y Control pedir la siguiente.
        """
        if self._too_late(started):
            return False
        status = self.plc.read_status()
        if status is None:
            # Si el PLC no contesta no se sabe: se sigue, y el reporte se reintenta.
            return True
        return bool(status.arrancar) and _key_of(status) == order

    def _report(self, pending: _Pending) -> None:
        verdict = pending.verdict
        delivered = self.plc.report_done() if verdict.ok else self.plc.report_fault(verdict.fault_code)
        if delivered:
            logger.info("Veredicto entregado al PLC: %s", verdict.text)
            self._record(pending)
        elif not pending.warned:
            pending.warned = True
            logger.warning("El PLC no recibio el veredicto (%s); se reintenta mientras ARRANCAR siga encendido", verdict.text)

    def _record(self, pending: _Pending) -> None:
        """Guarda la inspeccion una sola vez, ya que el PLC recibio el veredicto.

        Un fallo al guardar (por ejemplo, el CSV abierto en Excel) no debe
        detener la estacion: el PLC ya tiene su respuesta.
        """
        if pending.recorded or pending.vote is None:
            return
        pending.recorded = True
        status, result, verdict = pending.status, pending.vote, pending.verdict
        try:
            self.hmi.record_inspection(
                num_orden=status.num_orden,
                num_pallet=status.num_pallet,
                label=result.label,
                code=result.code,
                confidence=result.confidence,
                cycle_seconds=pending.seconds,
                n40_5=2 if verdict.ok else 3,
                n40_5_text="2 - OK" if verdict.ok else f"3 - DENEGADO ({verdict.text})",
            )
        except Exception as exc:
            logger.error("No se pudo guardar la inspeccion en la auditoria de la HMI: %s", exc)
        try:
            self.recorder.log_inspection(
                num_orden=status.num_orden,
                num_pallet=status.num_pallet,
                parametro=status.parametro,
                label=result.label,
                code=result.code,
                confidence=result.confidence,
                cycle_seconds=pending.seconds,
                is_mock=result.is_mock,
            )
        except Exception as exc:
            logger.error("No se pudo guardar la inspeccion en el CSV: %s", exc)


def settings_from_config(cfg: Mapping[str, Any]) -> InspectionSettings:
    """Lee la seccion `inspection` de config.yaml; lo que falte toma su valor por defecto."""
    section = cfg.get("inspection") or {}
    defaults = InspectionSettings()
    piece_types = section.get("piece_types") or defaults.piece_types
    return InspectionSettings(
        max_samples=max(1, int(section.get("max_samples", defaults.max_samples))),
        max_seconds=float(section.get("max_seconds", defaults.max_seconds)),
        plc_work_limit_seconds=float(section.get("plc_work_limit_seconds", defaults.plc_work_limit_seconds)),
        piece_types={int(code): str(name) for code, name in piece_types.items()},
    )
