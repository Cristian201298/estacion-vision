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


class FakeTag:
    """Respuesta de pycomm3 a una lectura o escritura."""

    def __init__(self, tag: str, value: object, error: str | None = None) -> None:
        self.tag = tag
        self.value = value
        self.error = error


class FakeDriver:
    """Sustituye a pycomm3.SLCDriver: guarda los registros en un diccionario."""

    BLOCK = ("N40:0", "N40:1", "N40:2", "N40:3", "N40:5", "N40:6", "B41:0/0", "B41:0/1", "B41:0/2", "B41:0/3")

    def __init__(self, **tags: int) -> None:
        self.tags: dict[str, object] = {address: 0 for address in self.BLOCK}
        self.tags.update({address.replace("_", ":", 1).replace("_", "/"): value for address, value in tags.items()})
        self.writes: list[tuple[str, object]] = []
        self.refused: set[str] = set()
        self.unreachable = False
        self.broken = False
        self.opened = 0
        self.on_write = None

    def open(self) -> None:
        if self.unreachable:
            raise OSError("sin ruta al PLC")
        self.opened += 1

    def close(self) -> None:
        pass

    def read(self, *addresses: str):
        if self.broken:
            raise OSError("conexion perdida")
        found = [
            FakeTag(a, self.tags.get(a), None if a in self.tags else "direccion desconocida")
            for a in addresses
        ]
        return found[0] if len(found) == 1 else found

    def write(self, *pairs: tuple[str, object]):
        if self.broken:
            raise OSError("conexion perdida")
        done = []
        for address, value in pairs:
            if address in self.refused:
                done.append(FakeTag(address, None, "escritura rechazada"))
                continue
            self.tags[address] = value
            self.writes.append((address, value))
            done.append(FakeTag(address, value))
            if self.on_write is not None:
                self.on_write(address, value)
        return done[0] if len(done) == 1 else done
