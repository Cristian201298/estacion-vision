from __future__ import annotations

import threading

import pytest

from fakes import FakeDriver
from plc_client import PlcClient


def client_for(driver: FakeDriver, **kwargs: float) -> PlcClient:
    return PlcClient("192.168.1.14", driver_factory=lambda ip: driver, **kwargs)


def test_should_read_the_station_block() -> None:
    driver = FakeDriver(N40_0=1, N40_1=7, N40_2=2, N40_3=4, N40_5=1, B41_0_0=1)

    status = client_for(driver).read_status()

    assert status is not None
    assert (status.ctrl_orden, status.num_orden, status.parametro, status.num_pallet) == (1, 7, 2, 4)
    assert status.est_estado == 1
    assert status.arrancar is True
    assert status.terminado is False


@pytest.mark.parametrize(
    ("bits", "expected"),
    [
        ({"B41_0_0": 1}, True),
        ({}, False),
        ({"B41_0_0": 1, "B41_0_1": 1}, False),
        ({"B41_0_0": 1, "B41_0_2": 1}, False),
        ({"B41_0_0": 1, "B41_0_3": 1}, False),
    ],
)
def test_should_ask_for_an_inspection_only_while_arrancar_is_unanswered(
    bits: dict[str, int], expected: bool
) -> None:
    status = client_for(FakeDriver(**bits)).read_status()

    assert status is not None
    assert status.trigger_vision is expected


def test_should_return_no_status_when_the_plc_cannot_be_reached() -> None:
    driver = FakeDriver()
    driver.unreachable = True

    assert client_for(driver).read_status() is None


def test_should_report_a_good_piece_with_terminado_only() -> None:
    driver = FakeDriver(B41_0_0=1)

    assert client_for(driver).report_done() is True
    assert driver.writes == [("B41:0/1", 1)]


def test_should_write_the_fault_code_before_falla() -> None:
    driver = FakeDriver(B41_0_0=1)

    assert client_for(driver).report_fault(3) is True
    assert driver.writes == [("N40:6", 3), ("B41:0/2", 1)]


def test_should_not_set_falla_when_the_code_was_refused() -> None:
    driver = FakeDriver(B41_0_0=1)
    driver.refused.add("N40:6")

    assert client_for(driver).report_fault(3) is False
    assert driver.writes == []


def test_should_say_the_report_failed_when_the_plc_refuses_the_bit() -> None:
    driver = FakeDriver(B41_0_0=1)
    driver.refused.add("B41:0/1")

    assert client_for(driver).report_done() is False


def test_should_say_the_report_failed_when_the_connection_drops() -> None:
    driver = FakeDriver(B41_0_0=1)
    client = client_for(driver)
    assert client.read_status() is not None
    driver.broken = True

    assert client.report_done() is False
    assert client.is_connected is False


def test_should_reconnect_for_the_next_report() -> None:
    driver = FakeDriver(B41_0_0=1)
    client = client_for(driver)
    driver.broken = True
    client.report_done()
    driver.broken = False

    assert client.report_done() is True
    assert driver.opened == 2


def test_should_alternate_the_heartbeat_bit() -> None:
    driver = FakeDriver()
    client = client_for(driver)

    client.beat()
    client.beat()
    client.beat()

    assert driver.writes == [("B3:0/3", 1), ("B3:0/3", 0), ("B3:0/3", 1)]


def test_should_keep_beating_in_its_own_thread_until_stopped() -> None:
    driver = FakeDriver()
    three_beats = threading.Event()
    driver.on_write = lambda address, value: len(driver.writes) >= 3 and three_beats.set()
    client = client_for(driver, heartbeat_interval_sec=0.001)

    client.start_heartbeat()
    beat_alone = three_beats.wait(timeout=5.0)
    client.stop_heartbeat()

    assert beat_alone is True
    assert all(address == "B3:0/3" for address, _ in driver.writes)
    beats_after_stop = len(driver.writes)
    client.beat()
    assert len(driver.writes) == beats_after_stop + 1
    assert client.heartbeat_running is False


ORDER_BLOCK_READS = 10


@pytest.mark.parametrize("lands_before_read", range(1, ORDER_BLOCK_READS + 1))
def test_should_never_pair_arrancar_with_the_data_of_the_previous_order(lands_before_read: int) -> None:
    """pycomm3 lee direccion por direccion: una orden puede llegar a media lectura."""
    driver = FakeDriver(N40_1=7, N40_2=1, N40_3=3)
    reads = 0

    def new_order_lands(address: str) -> None:
        nonlocal reads
        reads += 1
        if reads == lands_before_read:
            driver.tags.update({"N40:0": 1, "N40:1": 8, "N40:2": 2, "N40:3": 4, "N40:5": 1, "B41:0/0": 1})

    driver.on_read = new_order_lands

    status = client_for(driver).read_status()

    assert status is not None
    if status.arrancar:
        assert (status.num_orden, status.parametro, status.num_pallet) == (8, 2, 4)


def test_should_close_the_old_connection_when_it_drops() -> None:
    driver = FakeDriver(B41_0_0=1)
    client = client_for(driver)
    assert client.read_status() is not None
    driver.broken = True

    client.report_done()

    assert driver.closed == 1
