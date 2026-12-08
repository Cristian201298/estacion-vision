from __future__ import annotations

import pytest

from fakes import samples
from verdict import (
    FAULT_DAMAGED,
    FAULT_EMPTY,
    FAULT_NO_MAJORITY,
    FAULT_VISION_ERROR,
    FAULT_WRONG_TYPE,
    decide,
)
from voting import vote


def test_should_accept_a_good_piece_of_the_ordered_type() -> None:
    verdict = decide(vote(samples("cilindro_ok", "cilindro_ok")), expected_type="cilindro")

    assert verdict.ok is True
    assert verdict.fault_code == 0


def test_should_accept_a_good_piece_when_the_order_names_no_known_type() -> None:
    verdict = decide(vote(samples("rectangulo_ok")), expected_type=None)

    assert verdict.ok is True
    assert verdict.fault_code == 0


@pytest.mark.parametrize("label", ["cilindro_danado", "rectangulo_danado"])
def test_should_reject_a_damaged_piece(label: str) -> None:
    verdict = decide(vote(samples(label)), expected_type=None)

    assert verdict.ok is False
    assert verdict.fault_code == FAULT_DAMAGED


def test_should_reject_an_empty_pallet() -> None:
    verdict = decide(vote(samples("vacio", "vacio")), expected_type="cilindro")

    assert verdict.ok is False
    assert verdict.fault_code == FAULT_EMPTY


def test_should_reject_a_good_piece_of_another_type() -> None:
    verdict = decide(vote(samples("rectangulo_ok", "rectangulo_ok")), expected_type="cilindro")

    assert verdict.ok is False
    assert verdict.fault_code == FAULT_WRONG_TYPE


def test_should_report_damage_before_the_wrong_type() -> None:
    verdict = decide(vote(samples("rectangulo_danado")), expected_type="cilindro")

    assert verdict.fault_code == FAULT_DAMAGED


def test_should_reject_a_tie_even_between_two_good_labels() -> None:
    verdict = decide(vote(samples("cilindro_ok", "rectangulo_ok")), expected_type=None)

    assert verdict.ok is False
    assert verdict.fault_code == FAULT_NO_MAJORITY


def test_should_report_a_vision_error_when_there_are_no_readings() -> None:
    verdict = decide(vote([]), expected_type=None)

    assert verdict.ok is False
    assert verdict.fault_code == FAULT_VISION_ERROR


def test_should_describe_the_fault_in_words() -> None:
    assert decide(vote(samples("vacio")), None).text == "pallet vacio"
    assert decide(vote(samples("cilindro_ok")), None).text == "pieza bien"
