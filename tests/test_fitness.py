from decimal import Decimal

import pytest

from fitness.etl import (
    calculate_burned,
    load_exercise_dataset,
)


def test_load_exercise_dataset():
    exercises = load_exercise_dataset()

    assert len(exercises) == 30
    assert exercises[0]["exercise_name"] == "Bicycling, leisure, under 10 mph"
    assert exercises[0]["met_value"] == "4.0"


def test_calculate_burned_cycling():
    result = calculate_burned(
        {"met_value": "4.0"},
        weight_kg=70,
        duration_min=30,
    )

    assert result == Decimal("140.00")


def test_calculate_burned_yoga():
    result = calculate_burned(
        {"met_value": "2.3"},
        weight_kg=70,
        duration_min=45,
    )

    assert result == Decimal("120.75")


def test_calculate_burned_rounds_half_up():
    result = calculate_burned(
        {"met_value": "1"},
        weight_kg=1,
        duration_min="0.3",
    )

    assert result == Decimal("0.01")


@pytest.mark.parametrize("weight,duration", [
    (0, 30),
    (-70, 30),
    (70, 0),
    (70, -30),
    ("invalid", 30),
    (70, "invalid"),
    (float("inf"), 30),
    (70, float("nan")),
])
def test_calculate_burned_rejects_invalid_inputs(weight, duration):
    with pytest.raises(ValueError):
        calculate_burned(
            {"met_value": "4.0"},
            weight,
            duration,
        )


@pytest.mark.parametrize("met", [
    "0",
    "-2",
    "invalid",
    "NaN",
    "Infinity",
])
def test_calculate_burned_rejects_invalid_met(met):
    with pytest.raises(ValueError):
        calculate_burned(
            {"met_value": met},
            70,
            30,
        )


def test_calculate_burned_rejects_missing_met():
    with pytest.raises(ValueError):
        calculate_burned({}, 70, 30)


def test_calculate_burned_vigorous_cycling():
    result = calculate_burned(
        {"met_value": "9.0"},
        weight_kg=65,
        duration_min=20,
    )

    assert result == Decimal("195.00")
