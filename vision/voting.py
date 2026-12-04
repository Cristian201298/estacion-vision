"""Votacion por mayoria sobre las lecturas de una inspeccion."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Sequence

OK_LABELS = ("cilindro_ok", "rectangulo_ok")
EMPTY_LABEL = "vacio"


@dataclass(frozen=True)
class Vote:
    """Resultado de la votacion. `tied` avisa que ninguna etiqueta gano sola."""

    label: str
    code: int
    confidence: float
    is_mock: bool
    tied: bool
    samples: int


def is_ok_label(label: str) -> bool:
    return label.lower() in OK_LABELS


def _label_of(sample: Any) -> str:
    return str(getattr(sample, "label", EMPTY_LABEL)).strip()


def vote(samples: Sequence[Any]) -> Vote:
    """Gana la etiqueta con mas lecturas. Sin lecturas, el pallet cuenta como vacio."""
    if not samples:
        return Vote(EMPTY_LABEL, 0, 0.0, False, False, 0)

    counts = Counter(_label_of(s) for s in samples)
    top_votes = max(counts.values())
    winners = [label for label, count in counts.items() if count == top_votes]
    # En un empate se muestra una etiqueta rechazada si la hay: es la lectura mas prudente.
    label = next((w for w in winners if not is_ok_label(w)), winners[0])

    matched = [s for s in samples if _label_of(s) == label]
    confidence = sum(float(getattr(s, "confidence", 0.0)) for s in matched) / len(matched)
    last = matched[-1]
    return Vote(
        label=label,
        code=int(getattr(last, "code", 0)),
        confidence=confidence,
        is_mock=bool(getattr(last, "is_mock", False)),
        tied=len(winners) > 1,
        samples=len(samples),
    )


def is_settled(samples: Sequence[Any], max_samples: int) -> bool:
    """True cuando una etiqueta ya tiene mas de la mitad de `max_samples`.

    Las lecturas que faltan ya no pueden cambiar al ganador, asi que se puede
    dejar de muestrear.
    """
    if not samples:
        return False
    top_votes = max(Counter(_label_of(s) for s in samples).values())
    return top_votes * 2 > max_samples
