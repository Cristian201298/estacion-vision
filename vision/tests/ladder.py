"""PLC de la estacion de vision simulado rung por rung, para probar sin PLC.

Sustituye a pycomm3.SLCDriver. Ejecuta el LAD 3 de la plantilla del CIM y el
LAD 4 descrito en plc/LAD4_RUTINA.md. Cada lectura o escritura corre un scan;
`advance` deja pasar tiempo del PLC sin esperar de verdad.
"""
from __future__ import annotations

from fakes import FakeTag

SCAN_SECONDS = 0.01
HEARTBEAT_LIMIT = 3.0
WORK_LIMIT = 20.0


class LadderPlc:
    def __init__(self) -> None:
        self.n40 = [0, 0, 0, 0, 0, 0, 0]
        self.arrancar = False
        self.terminado = False
        self.falla = False
        self.no_disponible = False
        self.heartbeat = 0
        self.first_scan = True
        self.work_timer = 0.0
        self.heartbeat_on_timer = 0.0
        self.heartbeat_off_timer = 0.0
        self.now = 0.0
        self.scan()

    # --- lo que hace la estacion de control con sus dos MSG -----------------

    def control_orders(self, num_orden: int, num_pallet: int, parametro: int) -> None:
        self.n40[0:4] = [1, num_orden, parametro, num_pallet]
        self.scan()

    def control_withdraws(self) -> None:
        self.n40[0] = 0
        self.scan()

    @property
    def state(self) -> int:
        return self.n40[5]

    @property
    def error_code(self) -> int:
        return self.n40[6]

    # --- el programa del PLC --------------------------------------------------

    def advance(self, seconds: float) -> None:
        for _ in range(round(seconds / SCAN_SECONDS)):
            self.scan()

    def scan(self) -> None:
        self._lad3_comunicacion()
        self._lad4_rutina(SCAN_SECONDS)
        self.first_scan = False
        self.now += SCAN_SECONDS

    def _lad3_comunicacion(self) -> None:
        n40 = self.n40
        if self.first_scan:  # rung 0
            n40[5], n40[6] = 4, 0
            self.arrancar = self.terminado = self.falla = False
        if n40[0] == 1 and n40[5] == 0 and not self.no_disponible:  # rung 1
            n40[5], n40[6] = 1, 0
            self.terminado = self.falla = False
            self.arrancar = True
        if self.falla and n40[5] == 1:  # rung 2
            n40[5] = 3
            self.arrancar = False
        if self.terminado and n40[5] == 1:  # rung 3
            n40[5] = 2
            self.arrancar = False
        if n40[0] == 0 and n40[5] == 1:  # rung 4
            self.arrancar = False
        if n40[0] == 0 and n40[5] == 2:  # rung 5
            n40[5] = 0
            self.terminado = False
        if n40[0] == 0 and n40[5] == 3:  # rung 6
            n40[5] = 0
            self.falla = False
        if not self.no_disponible and n40[5] == 4 and n40[0] == 0:  # rung 7
            n40[5] = 0
        if self.no_disponible:  # rung 8
            n40[5] = 4
            self.arrancar = False

    def _lad4_rutina(self, dt: float) -> None:
        # rungs 0 y 1: un temporizador por cada valor del latido
        self.heartbeat_on_timer = self.heartbeat_on_timer + dt if self.heartbeat else 0.0
        self.heartbeat_off_timer = self.heartbeat_off_timer + dt if not self.heartbeat else 0.0
        # rung 2: el latido dejo de cambiar
        self.no_disponible = (
            self.heartbeat_on_timer >= HEARTBEAT_LIMIT or self.heartbeat_off_timer >= HEARTBEAT_LIMIT
        )
        # rung 3: tiempo de trabajo
        self.work_timer = self.work_timer + dt if self.arrancar else 0.0
        # rung 4: Python no contesto a tiempo
        if self.work_timer >= WORK_LIMIT:
            self.n40[6] = 101
            self.falla = True
        # rung 5: Control retiro la orden a media inspeccion
        if self.n40[5] == 1 and not self.arrancar and not self.terminado and not self.falla:
            self.n40[6] = 6
            self.falla = True

    # --- la interfaz de pycomm3 que usa PlcClient ----------------------------

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def _value(self, address: str) -> object:
        bits = {
            "B41:0/0": self.arrancar,
            "B41:0/1": self.terminado,
            "B41:0/2": self.falla,
            "B41:0/3": self.no_disponible,
            "B3:0/3": bool(self.heartbeat),
        }
        if address in bits:
            return bits[address]
        return self.n40[int(address.split(":")[1])]

    def read(self, *addresses: str):
        self.scan()
        found = [FakeTag(address, self._value(address)) for address in addresses]
        return found[0] if len(found) == 1 else found

    def write(self, *pairs: tuple[str, int]):
        done = []
        for address, value in pairs:
            if address == "B41:0/1":
                self.terminado = bool(value)
            elif address == "B41:0/2":
                self.falla = bool(value)
            elif address == "B3:0/3":
                self.heartbeat = int(value)
            elif address == "N40:6":
                self.n40[6] = int(value)
            else:
                raise AssertionError(f"Python no debe escribir {address}")
            done.append(FakeTag(address, value))
        self.scan()
        return done[0] if len(done) == 1 else done
