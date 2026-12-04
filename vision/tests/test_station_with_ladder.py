"""Python y el PLC juntos: PlcClient y Station reales contra el ladder simulado."""
from __future__ import annotations

from fakes import FakeHmi, FakeRecorder, Sample
from ladder import LadderPlc
from plc_client import PlcClient
from station import Station
from verdict import FAULT_WRONG_TYPE

LISTA, TRABAJANDO, TERMINADO, FALLA, NO_DISPONIBLE = 0, 1, 2, 3, 4
ORDEN_RETIRADA = 6
PYTHON_NO_CONTESTO = 101


class Line:
    def __init__(self, label: str = "cilindro_ok", seconds_per_reading: float = 0.5) -> None:
        self.plc = LadderPlc()
        self.client = PlcClient("192.168.1.14", driver_factory=lambda ip: self.plc)
        self.label = label
        self.seconds_per_reading = seconds_per_reading
        self.readings = 0
        self.withdraw_on_reading: int | None = None
        self.stall_on_reading: int | None = None
        self.station = Station(
            plc=self.client,
            sample=self._read_camera,
            hmi=FakeHmi(),
            recorder=FakeRecorder(),
            clock=lambda: self.plc.now,
        )
        self.python_runs(1.0)

    def python_runs(self, seconds: float) -> None:
        """Pasa el tiempo con el hilo de latido vivo (un latido cada 0.5 s)."""
        for _ in range(round(seconds / 0.5)):
            self.client.beat()
            self.plc.advance(0.5)

    def _read_camera(self) -> Sample:
        self.readings += 1
        if self.withdraw_on_reading == self.readings:
            self.plc.control_withdraws()
        if self.stall_on_reading == self.readings:
            self._stall_until_control_moves_on()
        self.python_runs(self.seconds_per_reading)
        return Sample(self.label)

    def _stall_until_control_moves_on(self) -> None:
        """La lectura se queda detenida 25 s. El PLC cierra la orden con 101,
        Control descarta la pieza y pide el pallet siguiente."""
        self.python_runs(25.0)
        self.plc.control_withdraws()
        self.plc.control_orders(num_orden=8, num_pallet=4, parametro=1)


def test_should_close_a_good_piece_the_way_the_template_expects() -> None:
    line = Line("cilindro_ok")
    line.plc.control_orders(num_orden=7, num_pallet=3, parametro=1)
    assert line.plc.state == TRABAJANDO

    line.station.poll()
    assert line.plc.state == TERMINADO
    assert line.plc.error_code == 0

    line.plc.control_withdraws()
    assert line.plc.state == LISTA
    assert line.plc.terminado is False


def test_should_close_a_rejected_piece_with_its_code() -> None:
    line = Line("rectangulo_ok")
    line.plc.control_orders(num_orden=7, num_pallet=3, parametro=1)

    line.station.poll()
    assert line.plc.state == FALLA
    assert line.plc.error_code == FAULT_WRONG_TYPE

    line.plc.control_withdraws()
    assert line.plc.state == LISTA
    assert line.plc.falla is False


def test_should_not_leave_the_station_working_when_control_withdraws_the_order() -> None:
    line = Line("cilindro_ok")
    line.plc.control_orders(num_orden=7, num_pallet=3, parametro=1)
    line.withdraw_on_reading = 2

    line.station.poll()

    assert line.readings == 2
    assert line.plc.error_code == ORDEN_RETIRADA
    assert line.plc.state == LISTA
    assert line.plc.terminado is False


def test_should_take_the_next_order_after_a_withdrawn_one() -> None:
    line = Line("cilindro_ok")
    line.plc.control_orders(num_orden=7, num_pallet=3, parametro=1)
    line.withdraw_on_reading = 2
    line.station.poll()

    line.plc.control_orders(num_orden=8, num_pallet=4, parametro=1)
    line.station.poll()

    assert line.plc.state == TERMINADO
    assert line.plc.error_code == 0


def test_should_be_unavailable_while_python_is_not_running() -> None:
    line = Line()

    line.plc.advance(3.1)
    assert line.plc.state == NO_DISPONIBLE

    line.plc.control_orders(num_orden=7, num_pallet=3, parametro=1)
    assert line.plc.arrancar is False
    line.plc.control_withdraws()

    line.python_runs(0.5)
    assert line.plc.state == LISTA


def test_should_finish_a_slow_inspection_that_stays_under_the_work_limit() -> None:
    line = Line("cilindro_ok", seconds_per_reading=4.0)
    line.plc.control_orders(num_orden=7, num_pallet=3, parametro=1)

    line.station.poll()

    assert line.plc.state == TERMINADO


def test_should_not_pass_the_next_pallet_with_the_readings_of_the_previous_one() -> None:
    line = Line("cilindro_ok")
    line.plc.control_orders(num_orden=7, num_pallet=3, parametro=1)
    line.stall_on_reading = 2

    line.station.poll()

    assert line.plc.state == TRABAJANDO
    assert line.plc.terminado is False
    readings_of_the_first_pallet = line.readings

    line.station.poll()

    assert line.plc.state == TERMINADO
    assert line.readings > readings_of_the_first_pallet


def test_should_fail_the_order_when_python_takes_too_long() -> None:
    line = Line("cilindro_ok", seconds_per_reading=25.0)
    line.plc.control_orders(num_orden=7, num_pallet=3, parametro=1)

    line.station.poll()

    assert line.plc.state == FALLA
    assert line.plc.error_code == PYTHON_NO_CONTESTO
    assert line.plc.terminado is False

    line.plc.control_withdraws()
    assert line.plc.state == LISTA


def test_should_free_a_station_found_working_with_no_order() -> None:
    """El caso del 2026-12-03: N40:5 = 1 con N40:0 = 0 y B41:0 = 0."""
    line = Line()
    line.plc.n40[5] = TRABAJANDO

    line.python_runs(0.5)

    assert line.plc.state == LISTA
    assert line.plc.error_code == ORDEN_RETIRADA
