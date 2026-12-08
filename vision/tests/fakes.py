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
        self.closed = 0
        self.on_write = None
        self.on_read = None

    def open(self) -> None:
        if self.unreachable:
            raise OSError("sin ruta al PLC")
        self.opened += 1

    def close(self) -> None:
        self.closed += 1

    def read(self, *addresses: str):
        """Como pycomm3: una peticion por direccion, en el orden pedido."""
        if self.broken:
            raise OSError("conexion perdida")
        found = []
        for a in addresses:
            if self.on_read is not None:
                self.on_read(a)
            found.append(FakeTag(a, self.tags.get(a), None if a in self.tags else "direccion desconocida"))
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


class FakeStationPlc:
    """PLC de estacion visto desde Python, con el LAD 3 de la plantilla.

    Imita lo que hace la comunicacion: una orden enciende ARRANCAR, TERMINADO o
    FALLA cierran el trabajo y apagan ARRANCAR, y retirar la orden a media
    tarea solo apaga ARRANCAR.
    """

    ip_address = "192.168.1.14"

    def __init__(self) -> None:
        from plc_client import PlcStatus

        self._status_type = PlcStatus
        self.state = PlcStatus()
        self.offline = False
        self.refuse_reports = False
        self.done_reports = 0
        self.fault_reports: list[int] = []
        self.reads = 0
        self.withdraw_at_read: int | None = None
        self.reorder_at_read: int | None = None

    def order(self, num_orden: int = 7, num_pallet: int = 3, parametro: int = 1) -> None:
        self.state = self._status_type(
            ctrl_orden=1,
            num_orden=num_orden,
            parametro=parametro,
            num_pallet=num_pallet,
            est_estado=1,
            arrancar=True,
        )

    def withdraw(self) -> None:
        self.state.ctrl_orden = 0
        self.state.arrancar = False
        if self.state.est_estado in (2, 3):
            self.state.est_estado = 0
            self.state.terminado = False
            self.state.falla = False

    def read_status(self):
        if self.offline:
            return None
        self.reads += 1
        if self.withdraw_at_read is not None and self.reads >= self.withdraw_at_read:
            self.withdraw_at_read = None
            self.withdraw()
        if self.reorder_at_read is not None and self.reads >= self.reorder_at_read:
            # Control cerro la orden anterior y ya pidio la siguiente.
            self.reorder_at_read = None
            self.order(num_orden=8, num_pallet=4, parametro=2)
        return self._status_type(**vars(self.state))

    def report_done(self) -> bool:
        if self.offline or self.refuse_reports:
            return False
        self.done_reports += 1
        if self.state.est_estado == 1:
            self.state.terminado = True
            self.state.est_estado = 2
            self.state.arrancar = False
        return True

    def report_fault(self, code: int) -> bool:
        if self.offline or self.refuse_reports:
            return False
        self.fault_reports.append(code)
        if self.state.est_estado == 1:
            self.state.est_cod_error = code
            self.state.falla = True
            self.state.est_estado = 3
            self.state.arrancar = False
        return True


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class FakeSampler:
    """Entrega las lecturas en orden; al acabarse repite la ultima."""

    def __init__(self, *labels: str, clock: FakeClock | None = None, seconds_each: float = 0.0) -> None:
        self.labels = list(labels)
        self.calls = 0
        self.clock = clock
        self.seconds_each = seconds_each
        self.fail_with: Exception | None = None

    def __call__(self) -> Sample:
        if self.fail_with is not None:
            raise self.fail_with
        label = self.labels[min(self.calls, len(self.labels) - 1)]
        self.calls += 1
        if self.clock is not None:
            self.clock.now += self.seconds_each
        return Sample(label)


class FakeHmi:
    def __init__(self) -> None:
        self.ui_states: list[str] = []
        self.plc_connected: bool | None = None
        self.inspections: list[dict] = []

    def set_ui_state(self, state: str) -> None:
        if not self.ui_states or self.ui_states[-1] != state:
            self.ui_states.append(state)

    def update_plc_status(self, connected: bool, **details: object) -> None:
        self.plc_connected = connected

    def record_inspection(self, **fields: object) -> None:
        self.inspections.append(fields)


class FakeRecorder:
    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.fail_with: Exception | None = None

    def log_inspection(self, **fields: object) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.rows.append(fields)
