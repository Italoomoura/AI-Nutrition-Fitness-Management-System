"""calorie target line, "Today" card, macro doughnut and protein per kg.

The hand calculation (one test user) is written next to the code so anyone can repeat it:

Profile: male, 30 years, 180 cm, 80 kg, moderate, maintain
  BMR    = 10*80 + 6.25*180 - 5*30 + 5 = 1780          activity 1.55 -> 2759 -> target 2760 kcal

Meals (today = Thu 10 Dec 2026, yesterday = Wed 9 Dec):
  today      1200 kcal (P 60, C 150, F 40)  +  800 kcal (P 40, C 100, F 20)
  yesterday  1800 kcal (P 100, C 250, F 70)

  Today vs target : 2000 / 2760 = 72.46 %                           -> 72 %
  Macro calories  : protein 200 g * 4 = 800 | carbohydrates 500 g * 4 = 2000 | fat 130 g * 9 = 1170 | total 3970
  Macro split     : 800/3970 = 20.15 % -> 20.2 | 2000/3970 = 50.38 % -> 50.4 | 1170/3970 = 29.47 % -> 29.5
  Protein per kg  : (200 g / 2 logged days) / 80 kg = 1.25 g/kg
"""
import datetime as dt
import uuid

import pytest

import main
from analytics import dashboard, stats
from database import db
from nutrition import targets

TODAY = dt.date(2026, 12, 10)
PROFILE = {"age": 30, "height_cm": 180, "weight_kg": 80, "sex": "male", "activity_level": "moderate", "goal": "maintain"}


def meal(days_ago, kcal, protein, carbs, fat, food="Banana"):
    moment = dt.datetime(2026, 12, 10, 12, tzinfo=dt.timezone.utc) - dt.timedelta(days=days_ago)
    return {"consumed_at": moment, "food_name": food, "quantity_g": 100, "calories_kcal": kcal,
            "protein_g": protein, "carbohydrates_g": carbs, "fat_g": fat, "fibre_g": 5}


ENTRIES = [meal(0, 1200, 60, 150, 40), meal(0, 800, 40, 100, 20), meal(1, 1800, 100, 250, 70)]


@pytest.fixture
def frame():
    return dashboard.build_frame(ENTRIES)


# ---------------------------------------------------------------- the hand calculation
def test_the_target_of_the_test_user():
    assert targets.calorie_target(PROFILE) == 2760


def test_today_versus_the_target(frame):
    eaten, percent = stats.today_progress(frame, 2760, TODAY)
    assert eaten == 2000 and percent == 72


def test_macro_split(frame):
    split = stats.macro_split(frame)
    assert split["kcal"] == {"protein_g": 800, "carbohydrates_g": 2000, "fat_g": 1170}
    assert split["percent"] == {"protein_g": 20.2, "carbohydrates_g": 50.4, "fat_g": 29.5}


def test_protein_per_kg(frame):
    per_kg, average = stats.protein_per_kg(frame, 80)
    assert average == 100 and per_kg == 1.25


# ---------------------------------------------------------------- edge cases of the functions
def test_percent_rounds_half_up_and_needs_a_target():
    assert stats.percent_of(12.5, 100) == 13 and stats.percent_of(12.4, 100) == 12
    assert stats.percent_of(1380, 2760) == 50
    assert stats.percent_of(500, 0) is None and stats.percent_of(500, None) is None


def test_nothing_eaten_today_is_zero_percent(frame):
    assert stats.today_progress(frame, 2760, TODAY + dt.timedelta(days=3)) == (0.0, 0)
    assert stats.today_progress(dashboard.build_frame([]), 2760, TODAY) == (0.0, 0)


def test_today_uses_the_berlin_day():
    late = {**meal(1, 300, 1, 1, 1), "consumed_at": dt.datetime(2026, 12, 9, 23, 30, tzinfo=dt.timezone.utc)}
    assert stats.today_progress(dashboard.build_frame([late]), 2760, TODAY)[0] == 300   # 00:30 on the 10th in Berlin


def test_without_a_target_there_is_no_percentage(frame):
    assert stats.today_progress(frame, None, TODAY)[1] is None


@pytest.mark.parametrize("weight", [None, 0, -5, "abc", True, float("nan"), 19.9, 400.1, ""])
def test_protein_per_kg_needs_a_sensible_weight(frame, weight):
    assert stats.protein_per_kg(frame, weight) is None


def test_protein_per_kg_accepts_database_decimals(frame):
    from decimal import Decimal
    assert stats.protein_per_kg(frame, Decimal("80.0"))[0] == 1.25


def test_macro_split_without_data_or_macros():
    assert stats.macro_split(dashboard.build_frame([])) is None
    assert stats.macro_split(dashboard.build_frame([meal(0, 100, 0, 0, 0)])) is None


# ---------------------------------------------------------------- what the image shows
@pytest.fixture
def figure(monkeypatch, tmp_path):
    """Run write_dashboard and hand back the matplotlib figure (it is closed right after saving)."""
    captured = []
    monkeypatch.setattr(dashboard.plt, "close", lambda fig: captured.append(fig))

    def render(profile, entries=ENTRIES, days=7):
        captured.clear()
        dashboard.write_dashboard(entries, "tester", tmp_path / "d.png", days=days, today=TODAY, profile=profile)
        return captured[0]
    return render


def texts(fig):
    return [t.get_text() for t in fig.texts] + [t.get_text() for ax in fig.axes for t in ax.texts] \
        + [t.get_text() for ax in fig.axes for t in (ax.get_legend().get_texts() if ax.get_legend() else [])]


def dashed_lines(fig):
    return [line for ax in fig.axes for line in ax.get_lines() if line.get_linestyle() == "--"]


def test_complete_profile_shows_every_new_element(figure):
    fig = figure(PROFILE)
    shown = texts(fig)
    assert "72%" in shown and "2,000.0 of 2,760 kcal" in shown                  # Today card
    assert "1.25 g/kg" in shown and "100.0 g/day at 80 kg" in shown             # protein per kg
    assert "Protein 20.2%" in shown and "Carbohydrates 50.4%" in shown and "Fat 29.5%" in shown
    assert stats.TARGET_HINT not in shown
    line, = dashed_lines(fig)
    assert list(line.get_ydata()) == [2760, 2760]
    assert any("Daily target 2,760 kcal (general estimate, not medical advice)" in t for t in shown)


def test_the_target_line_is_inside_the_chart_even_when_every_day_is_below_it(figure):
    fig = figure(PROFILE, [meal(0, 100, 1, 1, 1)])
    ax = next(a for a in fig.axes if a.get_title(loc="left") == "Calories per day")
    assert ax.get_ylim()[1] >= 2760


def test_no_profile_hides_the_target_elements_and_shows_the_hint(figure):
    fig = figure(None)
    shown = texts(fig)
    assert stats.TARGET_HINT == "Complete /profile to see your target" and stats.TARGET_HINT in shown
    assert not dashed_lines(fig)
    assert not any("Today vs daily target" in t or "Daily target" in t for t in shown)
    assert not any("Protein per kg" in t for t in shown)
    assert "Protein 20.2%" in shown                                              # the doughnut needs no profile


def test_weight_without_the_rest_of_the_profile_shows_protein_per_kg_but_no_target(figure):
    fig = figure({"weight_kg": 80})
    shown = texts(fig)
    assert "1.25 g/kg" in shown and stats.TARGET_HINT in shown and not dashed_lines(fig)


@pytest.mark.parametrize("missing", ["age", "height_cm", "sex", "activity_level", "goal"])
def test_any_missing_profile_field_hides_the_target(figure, missing):
    fig = figure({**PROFILE, missing: None})
    assert stats.TARGET_HINT in texts(fig) and not dashed_lines(fig)
    assert "1.25 g/kg" in texts(fig)                                             # weight is still known


def test_a_database_row_of_nones_works(figure):
    empty_row = {"age": None, "height_cm": None, "weight_kg": None, "sex": None, "activity_level": None, "goal": None,
                 "target_weight_kg": None}
    fig = figure(empty_row)
    assert stats.TARGET_HINT in texts(fig) and not any("Protein per kg" in t for t in texts(fig))


@pytest.mark.parametrize("profile", [None, PROFILE])
@pytest.mark.parametrize("days", [7, 30, None])
def test_the_image_is_written_for_every_period_with_and_without_a_profile(tmp_path, profile, days):
    path = dashboard.write_dashboard(ENTRIES, "tester", tmp_path / "d.png", days=days, today=TODAY, profile=profile)
    assert path.exists() and path.stat().st_size > 10_000


def test_an_empty_dashboard_still_works_with_a_profile(tmp_path):
    assert dashboard.write_dashboard([], "tester", tmp_path / "e.png", profile=PROFILE).exists()


# ---------------------------------------------------------------- the terminal (needs TEST_DATABASE_URL)
def new_user(pg):
    name = f"info_{uuid.uuid4().hex[:8]}"
    return db.register_user(pg, name, "password123"), name


def run_dashboard(pg, monkeypatch, tmp_path, uid, name):
    monkeypatch.setattr(dashboard.config, "OUTPUT_DIR", tmp_path)
    out = []
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    main.refresh_dashboard(pg, uid, name, 7, show_facts=True)
    return out


def test_the_terminal_prints_the_hint_when_the_profile_is_incomplete(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    out = run_dashboard(pg, monkeypatch, tmp_path, uid, name)
    assert out[-1] == "Complete /profile to see your target"
    assert (tmp_path / f"dashboard_{name}.png").exists()


def test_the_terminal_prints_no_hint_when_the_profile_is_complete(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    db.update_profile(pg, uid, age=30, height_cm=180, weight_kg=80, sex="male", activity_level="moderate", goal="maintain")
    out = run_dashboard(pg, monkeypatch, tmp_path, uid, name)
    assert "Complete /profile to see your target" not in out
    assert any(line.startswith("Dashboard updated") for line in out)
