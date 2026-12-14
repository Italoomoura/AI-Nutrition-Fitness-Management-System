"""T28: the dashboard numbers come from plain functions and are tested on a small fixed dataset.

Nothing here needs a database: the data is typed in below, so these tests run without TEST_DATABASE_URL.

Fixed dataset (today = Thu 10 Dec 2026; every meal is at noon UTC, so the Berlin day is the same):

  day            food     kcal  protein  carbs  fat  fibre
  Thu 10 Dec     Banana    100      1      25     0     3
  Thu 10 Dec     Rice      300      6      60     1     1
  Wed  9 Dec     Chicken   700     60       0    30     0
  Wed  9 Dec     Banana    100      1      25     0     3
  Mon  7 Dec     Rice      500     10     100     2     2
  Mon 30 Nov     Chicken   900     70       0    40     0     (inside 30 days, outside 7)
  Sat 31 Oct     Rice     2000     40     400     8     8     (only in "all time")

Exercise: Wed 9 Dec 300 kcal (30 min), Mon 7 Dec 150 kcal (20 min), Mon 30 Nov 200 kcal (25 min).
Profile: male, 30 years, 180 cm, 80 kg, moderate, maintain -> target 2760 kcal.

Hand calculation, last 7 days (Dec 4 - Dec 10: the first five rows):
  per day            Dec 10 = 400 | Dec 9 = 800 | Dec 7 = 500
  total              1700 kcal in 5 entries, 3 logged days -> average 1700 / 3 = 566.67 per LOGGED day (not / 7)
  best / worst day   highest Dec 9 (800) | lowest Dec 10 (400)
  nutrient totals    protein 78 | carbohydrates 210 | fat 33 | fibre 9 grams
  macro calories     protein 78*4 = 312 | carbohydrates 210*4 = 840 | fat 33*9 = 297 | total 1449
  macro percentages  312/1449 = 21.5 | 840/1449 = 58.0 | 297/1449 = 20.5
  protein per kg     (78 g / 3 logged days) / 80 kg = 26 / 80 = 0.325 g/kg
  today vs target    400 / 2760 = 14.49 % -> 14 %
  exercise / net     burned 300 + 150 = 450 -> net = 1700 - 450 = 1250 kcal
  top foods          Rice 800 | Chicken 700 | Banana 200
Last 30 days (Nov 11 - Dec 10): adds the Nov 30 row -> 2600 kcal, 4 days, average 650, burned 650, net 1950.
All time: adds the Oct 31 row -> 4600 kcal, 5 days, average 920, Oct 31 - Dec 10, burned 650, net 3950.
"""
import datetime as dt
from decimal import Decimal

import matplotlib.figure
import pytest

from analytics import dashboard, stats

TODAY = dt.date(2026, 12, 10)
PROFILE = {"age": 30, "height_cm": 180, "weight_kg": 80, "sex": "male", "activity_level": "moderate", "goal": "maintain"}


def meal(days_ago, food, kcal, protein, carbs, fat, fibre):
    moment = dt.datetime(2026, 12, 10, 12, tzinfo=dt.timezone.utc) - dt.timedelta(days=days_ago)
    return {"consumed_at": moment, "food_name": food, "quantity_g": 100, "calories_kcal": kcal,
            "protein_g": protein, "carbohydrates_g": carbs, "fat_g": fat, "fibre_g": fibre}


def workout(days_ago, name, minutes, kcal):
    moment = dt.datetime(2026, 12, 10, 12, tzinfo=dt.timezone.utc) - dt.timedelta(days=days_ago)
    return {"performed_at": moment, "exercise_name": name, "duration_min": minutes, "calories_burned_kcal": kcal}


MEALS = [
    meal(0, "Banana", 100, 1, 25, 0, 3), meal(0, "Rice", 300, 6, 60, 1, 1),
    meal(1, "Chicken", 700, 60, 0, 30, 0), meal(1, "Banana", 100, 1, 25, 0, 3),
    meal(3, "Rice", 500, 10, 100, 2, 2),
    meal(10, "Chicken", 900, 70, 0, 40, 0),
    meal(40, "Rice", 2000, 40, 400, 8, 8),
]
WORKOUTS = [workout(1, "Running", 30, 300), workout(3, "Cycling", 20, 150), workout(10, "Walking", 25, 200)]


@pytest.fixture
def meals():
    return dashboard.build_frame(MEALS)


@pytest.fixture
def exercises():
    return dashboard.build_exercise_frame(WORKOUTS)


def compute(meals, exercises, profile=PROFILE, days=7):
    return stats.compute_stats(meals, exercises, profile, days, TODAY)


def day(number, month=12):
    return dt.date(2026, month, number)


# ---------------------------------------------------------------- totals, averages, best and worst day
def test_totals_and_average_for_the_last_7_days(meals, exercises):
    s = compute(meals, exercises)
    assert (s.total_calories, s.total_entries, s.days_logged) == (1700, 5, 3)
    assert s.average_calories == pytest.approx(1700 / 3)            # per logged day, not 1700 / 7
    assert s.average_calories != pytest.approx(1700 / 7)


def test_calories_per_day(meals, exercises):
    s = compute(meals, exercises)
    assert s.daily.to_dict() == {day(7): 500, day(9): 800, day(10): 400}
    assert list(s.daily.index) == sorted(s.daily.index)               # the bar chart reads it left to right


def test_best_and_worst_day(meals, exercises):
    s = compute(meals, exercises)
    assert s.highest_day == (day(9), 800)
    assert s.lowest_day == (day(10), 400)


def test_best_and_worst_day_of_a_tie_is_the_earliest_day():
    s = compute(dashboard.build_frame([meal(2, "A", 500, 0, 0, 0, 0), meal(1, "B", 500, 0, 0, 0, 0)]), None)
    assert s.highest_day == s.lowest_day == (day(8), 500)


def test_a_single_day_is_both_best_and_worst():
    s = compute(dashboard.build_frame([meal(0, "A", 250, 0, 0, 0, 0)]), None)
    assert s.highest_day == s.lowest_day == (day(10), 250)
    assert s.days_logged == 1 and s.average_calories == 250


def test_the_key_facts_match_the_numbers(meals, exercises):
    facts = compute(meals, exercises).facts
    assert facts[0] == "Average: 566.7 kcal per logged day"
    assert facts[1] == "Highest day: Wed 09 Dec (800.0 kcal); lowest logged day: Thu 10 Dec (400.0 kcal)"
    assert facts[2] == "Days logged: 3 of 7"
    assert facts[3] == "Most frequent food: Banana (2 entries)"


def test_nutrient_totals_and_top_foods(meals, exercises):
    s = compute(meals, exercises)
    assert s.nutrient_totals.to_dict() == {"protein_g": 78, "carbohydrates_g": 210, "fat_g": 33, "fibre_g": 9}
    assert s.top_foods.to_dict() == {"Banana": 200, "Chicken": 700, "Rice": 800}
    assert list(s.top_foods.index) == ["Banana", "Chicken", "Rice"]     # smallest first, as the bar chart draws it


def test_only_the_five_biggest_foods_are_kept():
    rows = [meal(0, f"Food {i}", 100 * i, 0, 0, 0, 0) for i in range(1, 8)]
    s = compute(dashboard.build_frame(rows), None)
    assert list(s.top_foods.index) == ["Food 3", "Food 4", "Food 5", "Food 6", "Food 7"]


# ---------------------------------------------------------------- macro percentages and protein per kg
def test_macro_percentages(meals, exercises):
    s = compute(meals, exercises)
    assert s.macro["kcal"] == {"protein_g": 312, "carbohydrates_g": 840, "fat_g": 297}
    assert s.macro["percent"] == {"protein_g": 21.5, "carbohydrates_g": 58.0, "fat_g": 20.5}


def test_protein_per_kg(meals, exercises):
    per_kg, grams = compute(meals, exercises).protein
    assert grams == pytest.approx(26)                                 # 78 g over 3 logged days
    assert per_kg == pytest.approx(0.325)                             # 26 g / 80 kg


def test_protein_per_kg_changes_with_the_weight(meals, exercises):
    assert compute(meals, exercises, {"weight_kg": 65}).protein[0] == pytest.approx(26 / 65)


def test_no_macro_calories_means_no_split():
    s = compute(dashboard.build_frame([meal(0, "Water", 0, 0, 0, 0, 0)]), None)
    assert s.macro is None and s.total_entries == 1


# ---------------------------------------------------------------- today vs the target
def test_today_against_the_target(meals, exercises):
    s = compute(meals, exercises)
    assert (s.target, s.eaten_today, s.percent_of_target) == (2760, 400, 14)


# ---------------------------------------------------------------- the period filter
@pytest.mark.parametrize("days, total, logged, entries, average, start, end", [
    (7, 1700, 3, 5, 1700 / 3, day(4), day(10)),
    (30, 2600, 4, 6, 650, dt.date(2026, 11, 11), day(10)),
    (None, 4600, 5, 7, 920, dt.date(2026, 10, 31), day(10)),
])
def test_the_period_filter(meals, exercises, days, total, logged, entries, average, start, end):
    s = compute(meals, exercises, days=days)
    assert (s.total_calories, s.days_logged, s.total_entries) == (total, logged, entries)
    assert s.average_calories == pytest.approx(average)
    assert (s.start, s.end) == (start, end)


def test_the_edges_of_the_period():
    """Dec 4 is the first day of the last 7 days (in), Dec 3 is one day before (out)."""
    rows = [meal(6, "In", 100, 0, 0, 0, 0), meal(7, "Out", 900, 0, 0, 0, 0)]
    s = compute(dashboard.build_frame(rows), None)
    assert s.total_calories == 100 and s.start == day(4)


def test_a_future_meal_is_not_counted_in_a_fixed_period():
    s = compute(dashboard.build_frame([meal(0, "Now", 100, 0, 0, 0, 0), meal(-2, "Later", 900, 0, 0, 0, 0)]), None)
    assert s.total_calories == 100


# ---------------------------------------------------------------- exercise and the net value
def test_burned_and_net_calories_for_each_period(meals, exercises):
    seven, thirty, everything = (compute(meals, exercises, days=d) for d in (7, 30, None))
    assert (seven.calories_burned, seven.net_calories) == (450, 1250)
    assert (thirty.calories_burned, thirty.net_calories) == (650, 1950)
    assert (everything.calories_burned, everything.net_calories) == (650, 3950)


@pytest.mark.parametrize("days", [7, 30, None])
def test_net_matches_the_daily_balance_used_by_the_exercise_chart(meals, exercises, days):
    s = compute(meals, exercises, days=days)
    balance = dashboard.build_daily_balance(stats.filter_period(meals, days, TODAY), exercises, s.start, s.end)
    assert balance["net_calories"].sum() == pytest.approx(s.net_calories)
    assert balance["calories_burned"].sum() == pytest.approx(s.calories_burned)


def test_without_exercise_the_net_is_what_was_eaten(meals):
    for none in (None, dashboard.build_exercise_frame([])):
        s = compute(meals, none)
        assert (s.calories_burned, s.net_calories) == (0, 1700)


def test_exercise_without_meals_gives_a_negative_net(exercises):
    s = compute(dashboard.build_frame([]), exercises)
    assert s.empty and (s.calories_burned, s.net_calories) == (450, -450)


# ---------------------------------------------------------------- empty data
def test_no_data_at_all():
    s = compute(dashboard.build_frame([]), None)
    assert s.empty and not s.has_meals
    assert (s.total_calories, s.days_logged, s.total_entries, s.average_calories) == (0, 0, 0, 0)
    assert (s.start, s.end) == (day(4), TODAY)                         # a fixed period keeps its dates
    assert s.facts == [] and s.macro is None and s.protein is None
    assert s.highest_day is None and s.lowest_day is None
    assert s.daily.empty and s.top_foods.empty and s.nutrient_totals.empty
    assert (s.eaten_today, s.percent_of_target) == (0, 0)             # the target still exists, nothing eaten yet


def test_no_data_in_all_time_has_today_as_its_only_day():
    s = compute(dashboard.build_frame([]), None, days=None)
    assert s.empty and (s.start, s.end) == (TODAY, TODAY)


def test_a_period_without_meals_is_empty_but_the_user_has_meals(meals, exercises):
    far_away = [meal(100, "Old", 700, 1, 1, 1, 1)]
    s = compute(dashboard.build_frame(far_away), None, days=7)
    assert s.empty and s.has_meals
    assert s.total_calories == 0 and s.facts == [] and s.macro is None


# ---------------------------------------------------------------- missing or incomplete profile
@pytest.mark.parametrize("profile", [None, {}])
def test_no_profile_means_no_target_and_no_protein_per_kg(meals, exercises, profile):
    s = compute(meals, exercises, profile=profile)
    assert s.target is None and s.percent_of_target is None
    assert s.protein is None and s.weight_kg is None
    assert s.eaten_today == 400                                        # the numbers that need no profile stay
    assert (s.total_calories, s.days_logged) == (1700, 3)


@pytest.mark.parametrize("missing", ["age", "height_cm", "sex", "activity_level", "goal"])
def test_an_incomplete_profile_has_no_target_but_keeps_the_weight(meals, exercises, missing):
    profile = {**PROFILE, missing: None}
    s = compute(meals, exercises, profile=profile)
    assert s.target is None and s.percent_of_target is None
    assert s.protein[0] == pytest.approx(0.325) and s.weight_kg == 80


def test_a_weight_that_is_not_sensible_gives_no_protein_per_kg(meals, exercises):
    assert compute(meals, exercises, profile={**PROFILE, "weight_kg": 5}).protein is None


def test_database_decimals_give_the_same_numbers(meals, exercises):
    rows = [{**m, **{k: Decimal(str(v)) for k, v in m.items() if k.endswith(("_kcal", "_g"))}} for m in MEALS]
    profile = {**PROFILE, "weight_kg": Decimal("80.0")}
    s = compute(dashboard.build_frame(rows), exercises, profile=profile)
    reference = compute(meals, exercises)
    assert float(s.total_calories) == reference.total_calories
    assert s.protein[0] == pytest.approx(reference.protein[0])
    assert s.target == reference.target


# ---------------------------------------------------------------- the image: created, replaced, no temporary file
def png_files(folder):
    return sorted(p.name for p in folder.iterdir())


def test_the_png_is_created_and_leaves_no_temporary_file(tmp_path):
    path = dashboard.write_dashboard(MEALS, "tester", tmp_path / "board.png", days=7, today=TODAY, profile=PROFILE)
    assert path == tmp_path / "board.png"
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert png_files(tmp_path) == ["board.png"]                        # no board.tmp.png


def test_the_png_is_replaced_and_leaves_no_temporary_file(tmp_path):
    target = tmp_path / "board.png"
    dashboard.write_dashboard(MEALS, "tester", target, days=7, today=TODAY, profile=PROFILE)
    first = target.read_bytes()
    dashboard.write_dashboard(MEALS, "tester", target, days=None, today=TODAY, profile=PROFILE)
    second = target.read_bytes()
    assert second[:8] == b"\x89PNG\r\n\x1a\n" and second != first    # the file now shows the other period
    assert png_files(tmp_path) == ["board.png"]


def test_a_failed_save_keeps_the_old_png_and_removes_the_temporary_file(tmp_path, monkeypatch):
    target = tmp_path / "board.png"
    dashboard.write_dashboard(MEALS, "tester", target, days=7, today=TODAY, profile=PROFILE)
    before = target.read_bytes()

    def broken_save(fig, filename, *args, **kwargs):
        open(filename, "wb").write(b"half an image")                  # the temporary file exists when the error happens
        raise OSError("disk full")

    monkeypatch.setattr(matplotlib.figure.Figure, "savefig", broken_save)
    with pytest.raises(OSError):
        dashboard.write_dashboard(MEALS, "tester", target, days=30, today=TODAY, profile=PROFILE)
    assert target.read_bytes() == before
    assert png_files(tmp_path) == ["board.png"]


def test_the_png_for_an_empty_period_replaces_the_old_one(tmp_path):
    target = tmp_path / "board.png"
    dashboard.write_dashboard(MEALS, "tester", target, days=7, today=TODAY, profile=PROFILE)
    full = target.read_bytes()
    dashboard.write_dashboard([], "tester", target, days=7, today=TODAY, profile=None)
    assert target.read_bytes() != full and png_files(tmp_path) == ["board.png"]



def test_the_png_is_swapped_in_with_one_atomic_replace(tmp_path, monkeypatch):
    calls = []
    real_replace = dashboard.os.replace
    monkeypatch.setattr(dashboard.os, "replace", lambda src, dst: (calls.append((src, dst)), real_replace(src, dst))[1])
    target = tmp_path / "board.png"
    dashboard.write_dashboard(MEALS, "tester", target, days=7, today=TODAY, profile=PROFILE)
    assert calls == [(tmp_path / "board.tmp.png", target)]


def test_the_profile_changes_the_image(tmp_path):
    with_profile = dashboard.write_dashboard(MEALS, "tester", tmp_path / "a.png", days=7, today=TODAY, profile=PROFILE)
    without = dashboard.write_dashboard(MEALS, "tester", tmp_path / "b.png", days=7, today=TODAY, profile=None)
    assert with_profile.read_bytes() != without.read_bytes()
