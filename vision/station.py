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


@dataclass(frozen=True)
class InspectionSettings:
    max_samples: int = 5
    max_seconds: float = 10.0
    piece_types: Mapping[int, str] = field(default_factory=lambda: dict(DEFAULT_PIECE_TYPES))


@dataclass
class _Pending:
    """Veredicto ya decidido que el PLC todavia no recibe."""

    order: tuple[int, int]
    verdict: Verdict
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

        order = (status.num_orden, status.num_pallet)
        if self._pending is not None and self._pending.order != order:
            self._pending = None

        if self._pending is None:
            verdict = self._inspect(status)
            if verdict is None:
                return
            self._pending = _Pending(order, verdict)

        self._report(self._pending)

    def _inspect(self, status: Any) -> Verdict | None:
        """Devuelve el veredicto, o None si Control retiro la orden a media inspeccion."""
        self.hmi.set_ui_state("WORKING")
        logger.info(
            "ARRANCAR encendido -> Orden=%d, Pallet=%d, Pieza pedida=%d",
            status.num_orden,
            status.num_pallet,
            status.parametro,
        )
        started = self.clock()
        try:
            readings = self._collect(started)
        except Exception as exc:
            logger.error("Error de camara o del modelo durante la inspeccion: %s", exc)
            self.hmi.set_ui_state("DECIDED_DENIED")
            return Verdict(ok=False, fault_code=FAULT_VISION_ERROR)

        if readings is None:
            logger.info("Control retiro la orden %d: inspeccion abandonada, no se reporta", status.num_orden)
            return None

        result = vote(readings)
        verdict = decide(result, self.settings.piece_types.get(status.parametro))
        self._record(status, result, verdict, self.clock() - started)
        return verdict

    def _collect(self, started: float) -> list[Any] | None:
        # La primera lectura se descarta: la pieza todavia se esta asentando.
        self.sample()

        readings: list[Any] = []
        while len(readings) < self.settings.max_samples and self.clock() - started < self.settings.max_seconds:
            if not self._order_still_active():
                return None
            reading = self.sample()
            readings.append(reading)
            if self.on_sample is not None:
                self.on_sample(reading)
            if is_settled(readings, self.settings.max_samples):
                break

        if not self._order_still_active():
            return None
        return readings

    def _order_still_active(self) -> bool:
        status = self.plc.read_status()
        # Si el PLC no contesta no se sabe: se sigue, y el reporte se reintenta.
        return status is None or bool(status.arrancar)

    def _record(self, status: Any, result: Vote, verdict: Verdict, seconds: float) -> None:
        n40_5 = 2 if verdict.ok else 3
        n40_5_text = "2 - OK" if verdict.ok else f"3 - DENEGADO ({verdict.text})"
        if self.on_vote is not None:
            self.on_vote(result)
        self.hmi.record_inspection(
            num_orden=status.num_orden,
            num_pallet=status.num_pallet,
            label=result.label,
            code=result.code,
            confidence=result.confidence,
            cycle_seconds=seconds,
            n40_5=n40_5,
            n40_5_text=n40_5_text,
        )
        self.recorder.log_inspection(
            num_orden=status.num_orden,
            num_pallet=status.num_pallet,
            parametro=status.parametro,
            label=result.label,
            code=result.code,
            confidence=result.confidence,
            cycle_seconds=seconds,
            is_mock=result.is_mock,
        )
        logger.info(
            "Inspeccion decidida -> [%d] %s (conf=%.2f, lecturas=%d, %.1f s) -> %s",
            result.code,
            result.label,
            result.confidence,
            result.samples,
            seconds,
            n40_5_text,
        )

    def _report(self, pending: _Pending) -> None:
        verdict = pending.verdict
        delivered = self.plc.report_done() if verdict.ok else self.plc.report_fault(verdict.fault_code)
        if delivered:
            logger.info("Veredicto entregado al PLC: %s", verdict.text)
        elif not pending.warned:
            pending.warned = True
            logger.warning("El PLC no recibio el veredicto (%s); se reintenta mientras ARRANCAR siga encendido", verdict.text)


def settings_from_config(cfg: Mapping[str, Any]) -> InspectionSettings:
    """Lee la seccion `inspection` de config.yaml; lo que falte toma su valor por defecto."""
    section = cfg.get("inspection") or {}
    defaults = InspectionSettings()
    piece_types = section.get("piece_types") or defaults.piece_types
    return InspectionSettings(
        max_samples=max(1, int(section.get("max_samples", defaults.max_samples))),
        max_seconds=float(section.get("max_seconds", defaults.max_seconds)),
        piece_types={int(code): str(name) for code, name in piece_types.items()},
    )
