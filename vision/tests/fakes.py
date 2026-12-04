"""Dobles de prueba: lecturas del detector sin camara ni Roboflow."""
from __future__ import annotations

from dataclasses import dataclass

CODES = {
    "vacio": 0,
    "cilindro_ok": 1,
    "cilindro_danado": 2,
    "rectangulo_ok": 3,
    "rectangulo_danado": 4,
}


@dataclass
class Sample:
    label: str
    confidence: float = 0.9
    is_mock: bool = False

    @property
    def code(self) -> int:
        return CODES[self.label]


def samples(*labels: str) -> list[Sample]:
    return [Sample(label) for label in labels]
