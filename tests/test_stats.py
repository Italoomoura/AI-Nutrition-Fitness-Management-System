import datetime as dt

import pandas as pd
import pytest

from analytics import dashboard, stats

TODAY = dt.date(2026, 12, 10)


def entry(days_ago, food, kcal):
    """One dashboard row `days_ago` days before TODAY (noon UTC, so the Berlin day is the same)."""
    moment = dt.datetime(2026, 12, 10, 12, tzinfo=dt.timezone.utc) - dt.timedelta(days=days_ago)
    return {"consumed_at": moment, "food_name": food, "quantity_g": 100, "calories_kcal": kcal,
            "protein_g": 1, "carbohydrates_g": 2, "fat_g": 3, "fibre_g": 4}


ENTRIES = [
    entry(0, "Banana", 100), entry(0, "Rice", 300),      # today: 400
    entry(2, "Banana", 600),                              # 2 days ago: 600
    entry(6, "Apple", 200),                               # 6 days ago: 200 (last day of the 7-day window)
    entry(7, "Apple", 1000),                              # 7 days ago: only in the 30-day window
    entry(25, "Apple", 800),                              # 25 days ago
    entry(40, "Salmon", 5000),                            # outside 30 days
]


def frame():
    return dashboard.build_frame(ENTRIES)


# ---------------------------------------------------------------- the command argument
@pytest.mark.parametrize("text, expected", [
    ("", 7), ("   ", 7), (None, 7), ("7", 7), (" 30 ", 30), ("all", None), ("ALL", None), (" All ", None),
])
def test_parse_period(text, expected):
    assert stats.parse_period(text) == expected


@pytest.mark.parametrize("text", ["0", "14", "-7", "seven", "7 30", "all time", "7d", "1e1"])
def test_parse_period_rejects_other_values_with_the_usage_message(text):
    with pytest.raises(ValueError) as error:
        stats.parse_period(text)
    assert str(error.value) == "Use /dashboard 7, /dashboard 30 or /dashboard all."


def test_period_label():
    assert stats.period_label(7) == "Last 7 days"
    assert stats.period_label(30) == "Last 30 days"
    assert stats.period_label(None) == "All time"


# ---------------------------------------------------------------- the period filter
def test_same_data_gives_different_rows_for_7_and_30_days_and_all():
    df = frame()
    rows = {days: len(stats.filter_period(df, days, TODAY)) for days in (7, 30, None)}
    assert rows == {7: 4, 30: 6, None: 7}


def test_period_edges_are_inclusive_for_the_last_day_only():
    days = set(stats.filter_period(frame(), 7, TODAY)["day"])
    assert dt.date(2026, 12, 4) in days                    # 6 days ago: inside
    assert dt.date(2026, 12, 3) not in days                # 7 days ago: outside


def test_future_rows_are_not_in_a_fixed_period_but_are_in_all_time():
    df = dashboard.build_frame(ENTRIES + [entry(-3, "Banana", 50)])
    assert len(stats.filter_period(df, 7, TODAY)) == 4
    assert len(stats.filter_period(df, None, TODAY)) == 8


def test_filter_of_an_empty_frame_is_empty():
    assert stats.filter_period(dashboard.build_frame([]), 7, TODAY).empty


def test_period_bounds():
    df = frame()
    assert stats.period_bounds(df, 7, TODAY) == (dt.date(2026, 12, 4), TODAY)
    assert stats.period_bounds(df, 30, TODAY) == (dt.date(2026, 11, 11), TODAY)
    assert stats.period_bounds(df, None, TODAY) == (dt.date(2026, 10, 31), TODAY)


# ---------------------------------------------------------------- the facts
def test_key_facts_for_7_and_30_days_differ_and_match_the_data():
    df = frame()
    seven = stats.key_facts(stats.filter_period(df, 7, TODAY), *stats.period_bounds(df, 7, TODAY))
    thirty = stats.key_facts(stats.filter_period(df, 30, TODAY), *stats.period_bounds(df, 30, TODAY))
    assert seven == [
        "Average: 400.0 kcal per logged day",
        "Highest day: Tue 08 Dec (600.0 kcal); lowest logged day: Fri 04 Dec (200.0 kcal)",
        "Days logged: 3 of 7",
        "Most frequent food: Banana (2 entries)",
    ]
    assert thirty == [
        "Average: 600.0 kcal per logged day",
        "Highest day: Thu 03 Dec (1,000.0 kcal); lowest logged day: Fri 04 Dec (200.0 kcal)",
        "Days logged: 5 of 30",
        "Most frequent food: Apple (3 entries)",
    ]
    assert seven != thirty


def test_there_are_always_four_facts_when_there_is_data():
    for days in (7, 30, None):
        df = frame()
        part = stats.filter_period(df, days, TODAY)
        assert len(stats.key_facts(part, *stats.period_bounds(part, days, TODAY))) == 4


def test_one_logged_day_says_so_instead_of_comparing_a_day_with_itself():
    df = dashboard.build_frame([entry(0, "Banana", 100), entry(0, "Banana", 50)])
    facts = stats.key_facts(df, TODAY, TODAY)
    assert facts[1] == "Only one day logged: Thu 10 Dec (150.0 kcal)"
    assert facts[2] == "Days logged: 1 of 1" and facts[3] == "Most frequent food: Banana (2 entries)"


def test_a_single_entry_uses_the_singular():
    facts = stats.key_facts(dashboard.build_frame([entry(0, "Banana", 100)]), TODAY, TODAY)
    assert facts[3] == "Most frequent food: Banana (1 entry)"


def test_ties_are_resolved_the_same_way_every_time():
    df = dashboard.build_frame([entry(1, "Rice", 500), entry(0, "Apple", 500)])
    facts = stats.key_facts(df, TODAY - dt.timedelta(days=6), TODAY)
    assert facts[1].startswith("Highest day: Wed 09 Dec")            # equal days: the earliest day
    assert facts[1].endswith("lowest logged day: Wed 09 Dec (500.0 kcal)")
    assert facts[3] == "Most frequent food: Apple (1 entry)"        # equal counts: first name A-Z


def test_no_data_gives_no_facts():
    assert stats.key_facts(dashboard.build_frame([])) == []


def test_facts_only_state_numbers_from_the_data():
    for fact in stats.key_facts(frame(), dt.date(2026, 10, 31), TODAY):
        assert not any(word in fact.lower() for word in ("should", "try", "recommend", "healthy", "diet", "doctor"))


# ---------------------------------------------------------------- friendly messages
def test_empty_period_messages():
    assert stats.empty_period_message(7, has_other_data=False).startswith("No meals recorded yet.")
    assert stats.empty_period_message(7, True) == "No meals recorded in the last 7 days. Try /dashboard 30 or /dashboard all."
    assert stats.empty_period_message(30, True) == "No meals recorded in the last 30 days. Try /dashboard all."


# ---------------------------------------------------------------- terminal text and image
def test_summary_lines_for_a_period_with_data():
    lines = dashboard.summary_lines(ENTRIES, 7, TODAY)
    assert lines[0] == "Key facts (Last 7 days):"
    assert len(lines) == 5 and all(line.startswith("  - ") for line in lines[1:])
    assert dashboard.summary_lines(ENTRIES, 30, TODAY) != lines


def test_summary_lines_for_a_period_without_data_is_one_friendly_message():
    old = [entry(100, "Banana", 100)]
    assert dashboard.summary_lines(old, 7, TODAY) == [
        "No meals recorded in the last 7 days. Try /dashboard 30 or /dashboard all."]
    assert dashboard.summary_lines([], 7, TODAY)[0].startswith("No meals recorded yet.")


@pytest.mark.parametrize("days", [7, 30, None])
def test_the_image_is_written_for_every_period(tmp_path, days):
    path = dashboard.write_dashboard(ENTRIES, "tester", tmp_path / "d.png", days=days, today=TODAY)
    assert path.exists() and path.stat().st_size > 10_000
    assert not (tmp_path / "d.tmp.png").exists()


def test_7_and_30_days_give_different_images(tmp_path):
    a = dashboard.write_dashboard(ENTRIES, "tester", tmp_path / "a.png", days=7, today=TODAY)
    b = dashboard.write_dashboard(ENTRIES, "tester", tmp_path / "b.png", days=30, today=TODAY)
    assert a.read_bytes() != b.read_bytes()


def test_the_image_is_written_when_the_period_has_no_data(tmp_path):
    path = dashboard.write_dashboard([entry(100, "Banana", 100)], "tester", tmp_path / "d.png", days=7, today=TODAY)
    assert path.exists()
