from __future__ import annotations

import pytest

from fakes import Sample, samples
from voting import is_settled, vote


def test_should_pick_the_label_with_most_votes() -> None:
    result = vote(samples("cilindro_ok", "cilindro_danado", "cilindro_ok"))

    assert result.label == "cilindro_ok"
    assert result.code == 1
    assert result.tied is False
    assert result.samples == 3


def test_should_average_the_confidence_of_the_winning_label() -> None:
    readings = [
        Sample("cilindro_ok", confidence=0.8),
        Sample("cilindro_danado", confidence=0.1),
        Sample("cilindro_ok", confidence=0.9),
    ]

    assert vote(readings).confidence == pytest.approx(0.85)


def test_should_report_a_tie_and_show_the_rejected_label() -> None:
    result = vote(samples("cilindro_ok", "cilindro_danado"))

    assert result.tied is True
    assert result.label == "cilindro_danado"


def test_should_report_a_tie_between_two_good_labels() -> None:
    result = vote(samples("cilindro_ok", "rectangulo_ok"))

    assert result.tied is True


def test_should_report_an_empty_pallet_when_there_are_no_readings() -> None:
    result = vote([])

    assert result.label == "vacio"
    assert result.code == 0
    assert result.samples == 0
    assert result.tied is False


def test_should_keep_the_mock_flag_of_the_winning_readings() -> None:
    readings = [Sample("vacio", is_mock=True), Sample("vacio", is_mock=True)]

    assert vote(readings).is_mock is True


def test_should_ignore_spaces_around_a_label() -> None:
    result = vote([Sample(" vacio "), Sample("vacio")])

    assert result.label == "vacio"
    assert result.tied is False


@pytest.mark.parametrize(
    ("labels", "max_samples", "expected"),
    [
        ((), 5, False),
        (("cilindro_ok", "cilindro_ok"), 5, False),
        (("cilindro_ok", "cilindro_ok", "cilindro_ok"), 5, True),
        (("cilindro_ok", "vacio", "cilindro_ok", "vacio", "cilindro_ok"), 5, True),
        (("cilindro_ok", "vacio", "rectangulo_ok", "vacio"), 5, False),
        (("cilindro_ok", "cilindro_ok"), 4, False),
        (("cilindro_ok", "cilindro_ok", "cilindro_ok"), 4, True),
        (("cilindro_ok",), 1, True),
    ],
)
def test_should_settle_once_a_label_has_more_than_half_of_the_readings(
    labels: tuple[str, ...], max_samples: int, expected: bool
) -> None:
    assert is_settled(samples(*labels), max_samples) is expected
