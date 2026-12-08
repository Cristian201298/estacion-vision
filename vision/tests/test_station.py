from __future__ import annotations

import pytest

from fakes import FakeClock, FakeHmi, FakeRecorder, FakeSampler, FakeStationPlc
from station import InspectionSettings, Station, settings_from_config
from verdict import FAULT_DAMAGED, FAULT_EMPTY, FAULT_NO_MAJORITY, FAULT_VISION_ERROR, FAULT_WRONG_TYPE


class Bench:
    """Una estacion armada con dobles en todos sus bordes."""

    def __init__(self, *labels: str, **settings: object) -> None:
        self.plc = FakeStationPlc()
        self.clock = FakeClock()
        self.sampler = FakeSampler(*labels, clock=self.clock)
        self.hmi = FakeHmi()
        self.recorder = FakeRecorder()
        self.station = Station(
            plc=self.plc,
            sample=self.sampler,
            hmi=self.hmi,
            recorder=self.recorder,
            settings=InspectionSettings(**settings),
            clock=self.clock,
        )

    def poll(self, times: int = 1) -> None:
        for _ in range(times):
            self.station.poll()


def test_should_report_a_good_piece_with_terminado() -> None:
    bench = Bench("cilindro_ok")
    bench.plc.order(parametro=1)

    bench.poll()

    assert bench.plc.done_reports == 1
    assert bench.plc.fault_reports == []
    assert bench.plc.state.est_estado == 2


def test_should_wait_for_arrancar_even_if_the_order_word_is_set() -> None:
    bench = Bench("cilindro_ok")
    bench.plc.state.ctrl_orden = 1
    bench.plc.state.est_estado = 4
    bench.plc.state.no_disponible = True

    bench.poll(3)

    assert bench.sampler.calls == 0
    assert bench.plc.done_reports == 0


def test_should_discard_the_first_reading() -> None:
    bench = Bench("cilindro_danado", "cilindro_ok")
    bench.plc.order(parametro=1)

    bench.poll()

    assert bench.plc.done_reports == 1


def test_should_stop_sampling_once_a_label_has_the_majority() -> None:
    bench = Bench("cilindro_ok", max_samples=5)
    bench.plc.order(parametro=1)

    bench.poll()

    discarded, needed_for_majority = 1, 3
    assert bench.sampler.calls == discarded + needed_for_majority


def test_should_take_every_reading_when_the_labels_are_split() -> None:
    bench = Bench("vacio", "cilindro_ok", "vacio", "cilindro_danado", "cilindro_ok", "rectangulo_ok", max_samples=5)
    bench.plc.order(parametro=1)

    bench.poll()

    assert bench.sampler.calls == 1 + 5


@pytest.mark.parametrize(
    ("label", "parametro", "code"),
    [
        ("cilindro_danado", 1, FAULT_DAMAGED),
        ("vacio", 1, FAULT_EMPTY),
        ("rectangulo_ok", 1, FAULT_WRONG_TYPE),
        ("cilindro_ok", 2, FAULT_WRONG_TYPE),
    ],
)
def test_should_report_a_rejected_piece_with_falla_and_its_code(label: str, parametro: int, code: int) -> None:
    bench = Bench(label)
    bench.plc.order(parametro=parametro)

    bench.poll()

    assert bench.plc.fault_reports == [code]
    assert bench.plc.done_reports == 0
    assert bench.plc.state.est_cod_error == code


def test_should_not_compare_the_type_when_the_order_names_no_known_piece() -> None:
    bench = Bench("rectangulo_ok")
    bench.plc.order(parametro=0)

    bench.poll()

    assert bench.plc.done_reports == 1


def test_should_abandon_the_inspection_when_control_withdraws_the_order() -> None:
    bench = Bench("cilindro_ok", max_samples=5)
    bench.plc.order()
    reads_until_second_sample = 3
    bench.plc.withdraw_at_read = reads_until_second_sample

    bench.poll(3)

    assert bench.plc.done_reports == 0
    assert bench.plc.fault_reports == []
    assert bench.sampler.calls == 2
    assert bench.hmi.inspections == []
    assert bench.recorder.rows == []


def test_should_not_report_when_the_order_is_withdrawn_after_the_last_reading() -> None:
    bench = Bench("cilindro_ok", max_samples=1)
    bench.plc.order()
    bench.plc.withdraw_at_read = 3

    bench.poll()

    assert bench.sampler.calls == 2
    assert bench.plc.done_reports == 0


def test_should_keep_the_verdict_and_retry_while_the_plc_does_not_take_it() -> None:
    bench = Bench("cilindro_ok")
    bench.plc.order()
    bench.plc.refuse_reports = True
    bench.poll(3)
    readings_taken = bench.sampler.calls

    bench.plc.refuse_reports = False
    bench.poll()

    assert bench.plc.done_reports == 1
    assert bench.sampler.calls == readings_taken
    assert len(bench.hmi.inspections) == 1


def test_should_retry_the_report_after_the_plc_comes_back() -> None:
    bench = Bench("cilindro_danado")
    bench.plc.order()
    bench.plc.refuse_reports = True
    bench.poll()
    bench.plc.offline = True
    bench.poll(2)

    bench.plc.offline = False
    bench.plc.refuse_reports = False
    bench.poll()

    assert bench.plc.fault_reports == [FAULT_DAMAGED]


def test_should_inspect_again_if_a_different_order_arrives_before_the_report_got_through() -> None:
    bench = Bench("cilindro_ok")
    bench.plc.order(num_orden=7, num_pallet=3)
    bench.plc.refuse_reports = True
    bench.poll()
    readings_for_first_order = bench.sampler.calls

    bench.plc.order(num_orden=8, num_pallet=4)
    bench.plc.refuse_reports = False
    bench.poll()

    assert bench.sampler.calls == 2 * readings_for_first_order
    assert bench.plc.done_reports == 1


def test_should_inspect_once_per_order() -> None:
    bench = Bench("cilindro_ok")
    bench.plc.order()

    bench.poll(5)

    assert bench.plc.done_reports == 1
    assert bench.sampler.calls == 4


def test_should_inspect_the_next_order_after_control_closes_the_previous_one() -> None:
    bench = Bench("cilindro_ok")
    bench.plc.order(num_orden=7)
    bench.poll()
    bench.plc.withdraw()
    bench.poll()

    bench.plc.order(num_orden=8)
    bench.poll()

    assert bench.plc.done_reports == 2


def test_should_report_a_vision_error_when_the_camera_or_the_model_fails() -> None:
    bench = Bench("cilindro_ok")
    bench.sampler.fail_with = RuntimeError("camara desconectada")
    bench.plc.order()

    bench.poll()

    assert bench.plc.fault_reports == [FAULT_VISION_ERROR]


def test_should_vote_with_the_readings_it_has_when_time_runs_out() -> None:
    bench = Bench("vacio", "cilindro_ok", "cilindro_danado", "cilindro_danado", max_samples=9, max_seconds=10.0)
    bench.sampler.seconds_each = 4.0
    bench.plc.order()

    bench.poll()

    assert bench.sampler.calls == 3
    assert bench.plc.fault_reports == [FAULT_NO_MAJORITY]


def test_should_keep_sampling_if_the_plc_drops_during_the_inspection() -> None:
    bench = Bench("cilindro_ok")
    bench.plc.order()
    original_read = bench.plc.read_status
    answers = iter([True, False, False, False, False])

    def flaky_read():
        if next(answers, True):
            return original_read()
        return None

    bench.plc.read_status = flaky_read

    bench.poll()

    assert bench.sampler.calls == 4
    assert bench.plc.done_reports == 1


def test_should_tell_the_hmi_when_the_plc_does_not_answer() -> None:
    bench = Bench("cilindro_ok")
    bench.plc.offline = True

    bench.poll()

    assert bench.hmi.plc_connected is False
    assert bench.sampler.calls == 0


def test_should_show_the_work_on_the_hmi() -> None:
    bench = Bench("cilindro_ok")
    bench.poll()
    bench.plc.order()
    bench.poll()

    assert bench.hmi.ui_states == ["IDLE", "WORKING"]
    assert bench.hmi.plc_connected is True


def test_should_record_the_inspection_once_with_its_result() -> None:
    bench = Bench("rectangulo_ok")
    bench.sampler.seconds_each = 0.5
    bench.plc.order(num_orden=7, num_pallet=3, parametro=1)

    bench.poll(2)

    assert len(bench.hmi.inspections) == 1
    shown = bench.hmi.inspections[0]
    assert (shown["num_orden"], shown["num_pallet"], shown["label"], shown["code"]) == (7, 3, "rectangulo_ok", 3)
    assert shown["n40_5"] == 3
    assert shown["n40_5_text"] == "3 - DENEGADO (tipo distinto al pedido)"
    assert shown["cycle_seconds"] == pytest.approx(2.0)
    assert len(bench.recorder.rows) == 1
    row = bench.recorder.rows[0]
    assert (row["num_orden"], row["num_pallet"], row["parametro"], row["label"]) == (7, 3, 1, "rectangulo_ok")


def test_should_record_a_good_piece_as_ok() -> None:
    bench = Bench("cilindro_ok")
    bench.plc.order(parametro=1)

    bench.poll()

    assert bench.hmi.inspections[0]["n40_5"] == 2
    assert bench.hmi.inspections[0]["n40_5_text"] == "2 - OK"


def test_should_use_the_default_inspection_settings_without_a_config_section() -> None:
    settings = settings_from_config({})

    assert settings.max_samples == 5
    assert settings.max_seconds == 10.0
    assert settings.piece_types == {1: "cilindro", 2: "rectangulo"}


def test_should_read_the_inspection_settings_from_the_config() -> None:
    settings = settings_from_config(
        {"inspection": {"max_samples": 7, "max_seconds": 4, "piece_types": {"1": "rectangulo", 2: "cilindro"}}}
    )

    assert settings.max_samples == 7
    assert settings.max_seconds == 4.0
    assert settings.piece_types == {1: "rectangulo", 2: "cilindro"}


def test_should_take_at_least_one_reading() -> None:
    assert settings_from_config({"inspection": {"max_samples": 0}}).max_samples == 1


def test_should_record_the_inspection_only_after_the_plc_took_the_verdict() -> None:
    bench = Bench("cilindro_ok")
    bench.plc.order()
    bench.plc.refuse_reports = True

    bench.poll(2)
    assert bench.hmi.inspections == []
    assert bench.recorder.rows == []

    bench.plc.refuse_reports = False
    bench.poll()
    assert len(bench.hmi.inspections) == 1
    assert len(bench.recorder.rows) == 1


def test_should_deliver_the_verdict_even_if_the_csv_cannot_be_written() -> None:
    bench = Bench("cilindro_ok")
    bench.recorder.fail_with = PermissionError("inspecciones.csv abierto en Excel")
    bench.plc.order()

    bench.poll(2)

    assert bench.plc.done_reports == 1
    assert len(bench.hmi.inspections) == 1


def test_should_not_give_the_verdict_of_one_order_to_the_next() -> None:
    bench = Bench("cilindro_ok", max_samples=5)
    bench.plc.order(num_orden=7, num_pallet=3, parametro=1)
    bench.plc.reorder_at_read = 3

    bench.poll()

    assert bench.plc.done_reports == 0
    assert bench.plc.fault_reports == []
    assert bench.hmi.inspections == []


def test_should_inspect_the_next_order_with_its_own_readings() -> None:
    bench = Bench("cilindro_ok", max_samples=5)
    bench.plc.order(num_orden=7, num_pallet=3, parametro=1)
    bench.plc.reorder_at_read = 3
    bench.poll()

    bench.poll()

    rectangular_ordered = [FAULT_WRONG_TYPE]
    assert bench.plc.fault_reports == rectangular_ordered
    assert bench.hmi.inspections[0]["num_orden"] == 8


def test_should_not_report_once_the_plc_work_limit_has_passed() -> None:
    bench = Bench("cilindro_ok", plc_work_limit_seconds=20.0)
    bench.sampler.seconds_each = 25.0
    bench.plc.order()

    bench.poll()

    assert bench.plc.done_reports == 0
    assert bench.plc.fault_reports == []


def test_should_not_report_a_vision_error_for_an_order_that_is_gone() -> None:
    bench = Bench("cilindro_ok")
    bench.sampler.fail_with = RuntimeError("camara desconectada")
    bench.plc.order()
    bench.plc.withdraw_at_read = 2

    bench.poll()

    assert bench.plc.fault_reports == []


def test_should_drop_a_kept_verdict_once_the_plc_work_limit_has_passed() -> None:
    bench = Bench("cilindro_ok", plc_work_limit_seconds=20.0)
    bench.plc.order()
    bench.plc.refuse_reports = True
    bench.poll()
    readings_for_first_inspection = bench.sampler.calls

    bench.clock.now += 21.0
    bench.plc.refuse_reports = False
    bench.poll()

    assert bench.sampler.calls == 2 * readings_for_first_inspection
    assert bench.plc.done_reports == 1
