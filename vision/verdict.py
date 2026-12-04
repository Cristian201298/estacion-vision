"""Veredicto de una inspeccion: pieza bien, o falla con el codigo que va a N40:6."""
from __future__ import annotations

from dataclasses import dataclass

from voting import EMPTY_LABEL, Vote, is_ok_label

# Codigos de falla que Python escribe en N40:6 (0 = sin error).
FAULT_DAMAGED = 1
FAULT_EMPTY = 2
FAULT_WRONG_TYPE = 3
FAULT_NO_MAJORITY = 4
FAULT_VISION_ERROR = 102

_FAULT_TEXT = {
    FAULT_DAMAGED: "pieza danada",
    FAULT_EMPTY: "pallet vacio",
    FAULT_WRONG_TYPE: "tipo distinto al pedido",
    FAULT_NO_MAJORITY: "votacion sin mayoria",
    FAULT_VISION_ERROR: "error de camara o del modelo",
}


@dataclass(frozen=True)
class Verdict:
    ok: bool
    fault_code: int = 0

    @property
    def text(self) -> str:
        if self.ok:
            return "pieza bien"
        return _FAULT_TEXT.get(self.fault_code, f"falla {self.fault_code}")


def piece_type(label: str) -> str:
    """'cilindro_ok' -> 'cilindro'."""
    return label.lower().split("_", 1)[0]


def decide(vote: Vote, expected_type: str | None = None) -> Verdict:
    """Convierte la votacion en veredicto.

    `expected_type` es el tipo de pieza de la orden ('cilindro' o 'rectangulo').
    Con None no se compara el tipo.
    """
    if vote.samples == 0:
        return Verdict(ok=False, fault_code=FAULT_VISION_ERROR)
    if vote.tied:
        return Verdict(ok=False, fault_code=FAULT_NO_MAJORITY)
    if vote.label.lower() == EMPTY_LABEL:
        return Verdict(ok=False, fault_code=FAULT_EMPTY)
    if not is_ok_label(vote.label):
        return Verdict(ok=False, fault_code=FAULT_DAMAGED)
    if expected_type is not None and piece_type(vote.label) != expected_type:
        return Verdict(ok=False, fault_code=FAULT_WRONG_TYPE)
    return Verdict(ok=True)
