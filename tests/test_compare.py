"""Tests of analytics/compare.py (/compare, T41).

The pure functions need nothing. The rest needs TEST_DATABASE_URL. Every database test makes its own group of users with an age band
that no other test uses, and deletes the users afterwards, so the test database is left as it was.

THE FIXED DATASET (hand check). Goal lose_weight, age 105 (band 100-109), today = 2026-12-14, so the 8 weeks are 2026-10-20 to
2026-12-14 (56 days, Berlin days; Berlin is UTC+2 until 25 Oct and UTC+1 after). Six users:

  user  calories (kcal per day with meals)                      exercise in 8 weeks     weights (first ... last in the period)
  A     7 days of 2000 (one of them 800 + 1200)                 240 min = 30 a week     80 (20 Oct), 90 (15 Nov), 77 (14 Dec)  -> -3.0 kg
  B     7 days of 1800                                           none     =  0 a week     70 (25 Oct), 69 (10 Dec)               -> -1.0 kg
        (a meal of 9999 kcal at 23:30 UTC on 14 Dec is 00:30 on 15 Dec in Berlin: outside; a weight of 100 on 19 Oct: outside)
  C     7 days of 2200 (6 days and one meal at 22:30 UTC on 19 Oct = 00:30 on 20 Oct in Berlin: inside; a meal of 9000 kcal at 21:30 UTC on
        19 Oct = 23:30 on 19 Oct in Berlin: outside)             80 min  = 10 a week     60 (20 Oct), 61.5 (14 Dec)             -> +1.5 kg
  D     7 days of 2000 (the last one on 14 Dec, the last day of the period)                                        240 min = 30 a week     90 (1 Nov), 85 (20 Nov): only 19 days apart -> no weight change
  E     6 days of 3000: too few days -> no calories              160 min = 20 a week     50 (1 Nov), 50 (1 Dec)                 ->  0.0 kg
  F     nothing to eat                                           400 min = 50 a week     no weights
  G     only old data (September): not in the group at all

Calories (A 2000, B 1800, C 2200, D 2000; E and F have no value): sorted B, A = D, C. The mean is 2000.
  A and D tie: PERCENT_RANK = (2 - 1) / (4 - 1) = 1/3, so 1 of the 3 others (B) is lower -> 33%. B: 0%. C: 3 of 3 -> 100%.
Exercise per week (F 50, A 30, D 30, E 20, C 10, B 0): A and D: 3 of the 5 others (B, C, E) are lower -> 60%. F: 100%. B: 0%. Mean 23.33.
Weight, lose weight (score = minus the change; A 3, B 1, E 0, C -1.5; D and F have no value): A is best, 3 of 3 -> 100%, B 2 of 3 -> 66%,
  E 1 of 3 -> 33%, C 0%. The mean change is (-3 - 1 + 1.5 + 0) / 4 = -0.625.
  The same people with the goal gain_muscle (score = the change): C 100%, E 66%, B 33%, A 0%.
  With the goal maintain (score = minus the size of the change; A 3, C 1.5, B 1, E 0): E 100%, B 66%, C 33%, A 0%.
"""
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

import main
from analytics import compare
from analytics.compare import Measure, age_band, age_band_label, percent_below, period_days
from database import db

TODAY = date(2026, 12, 14)


def utc(month, day, hour=12, minute=0, year=2026):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


# ---------------------------------------------------------------- pure functions
@pytest.mark.parametrize("age, band", [(10, 10), (19, 10), (20, 20), (34, 30), (59, 50), (105, 100)])
def test_the_age_band_has_10_years(age, band):
    assert age_band(age) == band


@pytest.mark.parametrize("age", [None, "34", 34.0, True])
def test_no_age_band_without_a_whole_age(age):
    assert age_band(age) is None


def test_the_label_of_a_band():
    assert age_band_label(30) == "30-39"


def test_the_period_is_56_days_with_today_included():
    first, last = period_days(TODAY)
    assert (first, last) == (date(2026, 10, 20), TODAY) and (last - first).days + 1 == 56


@pytest.mark.parametrize("rank, users, percent", [
    (0, 4, 0), (1 / 3, 4, 33), (2 / 3, 4, 66), (1, 4, 100),            # 33.3 and 66.6 are rounded down, never up
    (0.29, 101, 29), (0.07, 101, 7), (0.57, 101, 57),                    # 0.29 * 100 is 28.999999999999996 in floating point
    (0.5, 3, 50), (1, 2, 100), (0, 2, 0),
])
def test_the_percentage_is_exact_and_rounded_down(rank, users, percent):
    assert percent_below(rank, users) == percent


@pytest.mark.parametrize("users", [0, 1])
def test_no_percentage_without_other_users(users):
    assert percent_below(0, users) is None


def test_a_measure_needs_a_value_and_30_other_users():
    assert compare._measure("exercise", None, 0.5, 40, 10, "no data").reason == "no data"
    few = compare._measure("exercise", 10, 0.5, 30, 10, "x")                       # 30 users = 29 others
    assert not few.shown and few.others == 29 and "at least 30" in few.reason
    enough = compare._measure("exercise", 10, 0.5, 31, 10, "x")                    # 31 users = 30 others
    assert enough.shown and enough.others == 30 and enough.percent == 50


@pytest.mark.parametrize("percent, text", [
    (70, "You exercise more than 70% of similar users."),
    (0, "No similar user exercises less than you."),
    (100, "You exercise more than all similar users."),
])
def test_the_sentence_of_the_exercise_measure(percent, text):
    assert compare.sentence(Measure("exercise", 150, percent, 40, 100), "maintain").startswith(text)


@pytest.mark.parametrize("goal, percent, text", [
    ("lose_weight", 40, "You lost more weight (or gained less) than 40% of similar users."),
    ("gain_muscle", 40, "You gained more weight than 40% of similar users."),
    ("maintain", 40, "Your weight changed less than for 40% of similar users."),
    ("lose_weight", 0, "No similar user lost less weight (or gained less) than you."),
    ("gain_muscle", 100, "You gained more weight than all similar users."),
    ("maintain", 0, "No similar user changed their weight more than you."),
])
def test_the_sentences_of_the_weight_measure_follow_the_goal(goal, percent, text):
    line = compare.sentence(Measure("weight", -1.25, percent, 40, -0.625), goal)
    assert line.startswith(text) and line.endswith("Your weight changed by -1.3 kg in 8 weeks, the group average is -0.6 kg.")


@pytest.mark.parametrize("value, places, text", [(2000.5, 0, "2001"), (2000.4, 0, "2000"), (-1.25, 1, "-1.3"), (0.05, 1, "0.1"), (23.333, 1, "23.3")])
def test_numbers_are_rounded_half_up(value, places, text):
    assert compare._number(value, places) == text


def test_the_sentence_of_the_calories():
    line = compare.sentence(Measure("calories", 1999.5, 8, 40, 2270.4), "maintain")
    assert line == "You eat more calories than 8% of similar users. Your average is 2000 kcal a day, the group average is 2270 kcal."


# ---------------------------------------------------------------- the database
def make_user(pg, age, goal="lose_weight"):
    uid = db.register_user(pg, f"cmp_{uuid.uuid4().hex[:10]}", "password123")
    db.update_profile(pg, uid, age=age, goal=goal)
    return uid


def staging(pg, uid, kind):
    return pg.execute("""INSERT INTO staging_records (user_id, record_type, raw_text, payload, status)
                         VALUES (%s, %s, 't', '[]', 'PROCESSED') RETURNING id""", (uid, kind)).fetchone()["id"]


def meal(pg, uid, ts, kcal):
    pg.execute("""INSERT INTO integration_meals (user_id, staging_id, food_id, quantity_g, calories_kcal, protein_g, carbohydrates_g, fat_g,
                                                 fibre_g, consumed_at)
                  VALUES (%s, %s, (SELECT min(food_id) FROM integration_food_items), 100, %s, 1, 1, 1, 1, %s)""",
               (uid, staging(pg, uid, "MEAL"), kcal, ts))


def workout(pg, uid, ts, minutes):
    pg.execute("""INSERT INTO integration_exercises (user_id, staging_id, exercise_id, duration_min, weight_kg_used, calories_burned_kcal,
                                                     performed_at)
                  VALUES (%s, %s, (SELECT min(exercise_id) FROM integration_exercise_items), %s, 70, 100, %s)""",
               (uid, staging(pg, uid, "EXERCISE"), minutes, ts))


def weigh(pg, uid, day, kg):
    pg.execute("INSERT INTO integration_weight_log (user_id, logged_on, weight_kg) VALUES (%s, %s, %s)", (uid, day, kg))


@pytest.fixture
def cleanup(pg):
    """Deletes the users made by a test (their meals, exercises and weights go with them)."""
    made = []
    yield made
    pg.rollback()
    for uid in made:
        for table in ("integration_meals", "integration_exercises", "integration_weight_log", "staging_records"):
            pg.execute(f"DELETE FROM {table} WHERE user_id = %s", (uid,))
        pg.execute("DELETE FROM users WHERE user_id = %s", (uid,))
    pg.commit()


def person(pg, made, age=105, goal="lose_weight"):
    uid = make_user(pg, age, goal)
    made.append(uid)
    return uid


def fixed_dataset(pg, made, age=105, goal="lose_weight"):
    """The six users of the hand check (G is made too: it must not be in the group)."""
    users = {name: person(pg, made, age, goal) for name in "ABCDEFG"}
    u = users
    for day in (1, 2, 3, 4, 5, 6):                                        # A: 7 days of 2000, the first day in two meals
        meal(pg, u["A"], utc(12, day), 2000)
    meal(pg, u["A"], utc(12, 7, 10), 800)
    meal(pg, u["A"], utc(12, 7, 14), 1200)
    for day in range(1, 8):
        meal(pg, u["B"], utc(11, day), 1800)
    for day in range(1, 7):                                               # D: 6 days + the last day of the period (14 Dec) = 7 days
        meal(pg, u["D"], utc(11, day), 2000)
    meal(pg, u["D"], utc(12, 14, 12), 2000)
    meal(pg, u["B"], utc(12, 14, 23, 30), 9999)                          # 00:30 on 15 Dec in Berlin: after the period
    for day in range(1, 7):                                               # C: 6 days + the edge day of 20 Oct below = 7 days
        meal(pg, u["C"], utc(11, day), 2200)
    meal(pg, u["C"], utc(10, 19, 22, 30), 2200)                          # 00:30 on 20 Oct in Berlin: the first day, inside
    meal(pg, u["C"], utc(10, 19, 21, 30), 9000)                          # 23:30 on 19 Oct in Berlin: before the period
    for day in range(1, 7):
        meal(pg, u["E"], utc(11, day), 3000)
    workout(pg, u["A"], utc(11, 3), 100)
    workout(pg, u["A"], utc(12, 3), 140)
    workout(pg, u["C"], utc(11, 9), 80)
    workout(pg, u["D"], utc(11, 9), 240)
    workout(pg, u["E"], utc(11, 9), 160)
    workout(pg, u["F"], utc(11, 9), 400)
    workout(pg, u["G"], utc(9, 9), 500)                                  # September: before the period
    meal(pg, u["G"], utc(9, 9), 2000)
    for who, rows in {"A": [(date(2026, 10, 20), 80), (date(2026, 11, 15), 90), (TODAY, 77)],
                      "B": [(date(2026, 10, 19), 100), (date(2026, 10, 25), 70), (date(2026, 12, 10), 69)],
                      "C": [(date(2026, 10, 20), 60), (TODAY, 61.5)],
                      "D": [(date(2026, 11, 1), 90), (date(2026, 11, 20), 85)],
                      "E": [(date(2026, 11, 1), 50), (date(2026, 12, 1), 50)]}.items():
        for day, kg in rows:
            weigh(pg, u[who], day, kg)
    pg.commit()
    return users


def report_for(pg, uid, monkeypatch, minimum=3):
    monkeypatch.setattr(compare, "MIN_SIMILAR_USERS", minimum)
    return compare.compare(pg, uid, db.get_profile(pg, uid), TODAY)


def measures(report):
    return {m.key: m for m in report.measures}


def test_the_hand_checked_values_of_user_A(pg, cleanup, monkeypatch):
    users = fixed_dataset(pg, cleanup)
    report = report_for(pg, users["A"], monkeypatch)
    m = measures(report)
    assert report.has_data and report.similar_users == 5 and (report.first_day, report.last_day) == (date(2026, 10, 20), TODAY)
    assert (m["calories"].value, m["calories"].percent, m["calories"].others) == (2000, 33, 3)        # the tie with D is not "lower"
    assert float(m["calories"].group_mean) == 2000
    assert (float(m["exercise"].value), m["exercise"].percent, m["exercise"].others) == (30, 60, 5)
    assert float(m["exercise"].group_mean) == pytest.approx(140 / 6)
    assert (m["weight"].value, m["weight"].percent, m["weight"].others) == (-3, 100, 3)              # last minus first, not min or max
    assert float(m["weight"].group_mean) == pytest.approx(-0.625)
    assert all(x.shown for x in report.measures)


@pytest.mark.parametrize("who, calories, exercise, weight", [
    ("B", 0, 0, 66), ("C", 100, 20, 0), ("D", 33, 60, None), ("E", None, 40, 33), ("F", None, 100, None)])
def test_the_hand_checked_percentages_of_the_other_users(pg, cleanup, monkeypatch, who, calories, exercise, weight):
    users = fixed_dataset(pg, cleanup)
    m = measures(report_for(pg, users[who], monkeypatch))
    assert m["calories"].percent == calories and m["exercise"].percent == exercise and m["weight"].percent == weight
    if calories is None:
        assert m["calories"].value is None and "fewer than 7 days" in m["calories"].reason
    if weight is None:
        assert m["weight"].value is None and "28 days apart" in m["weight"].reason


def test_the_exercise_of_B_who_logged_only_food_is_zero_not_missing(pg, cleanup, monkeypatch):
    users = fixed_dataset(pg, cleanup)
    assert float(measures(report_for(pg, users["B"], monkeypatch))["exercise"].value) == 0


def test_the_period_borders_in_berlin_time(pg, cleanup, monkeypatch):
    users = fixed_dataset(pg, cleanup)
    c = measures(report_for(pg, users["C"], monkeypatch))["calories"]
    b = measures(report_for(pg, users["B"], monkeypatch))["calories"]
    assert float(c.value) == 2200 and float(b.value) == 1800            # 9000 and 9999 kcal are outside, the 00:30 meal of 20 Oct is inside
    c_weight = measures(report_for(pg, users["B"], monkeypatch))["weight"]
    assert float(c_weight.value) == -1                                   # the weight of 19 Oct (100 kg) is outside


@pytest.mark.parametrize("goal, order", [("gain_muscle", {"C": 100, "E": 66, "B": 33, "A": 0}),
                                         ("maintain", {"E": 100, "B": 66, "C": 33, "A": 0}),
                                         ("lose_weight", {"A": 100, "B": 66, "E": 33, "C": 0})])
def test_the_weight_is_ranked_towards_the_goal(pg, cleanup, monkeypatch, goal, order):
    users = fixed_dataset(pg, cleanup, goal=goal)
    for who, percent in order.items():
        assert measures(report_for(pg, users[who], monkeypatch))["weight"].percent == percent


def test_only_the_same_goal_and_the_same_age_band_are_similar(pg, cleanup, monkeypatch):
    users = fixed_dataset(pg, cleanup)
    other_goal = person(pg, cleanup, 105, "maintain")                    # same band, other goal
    other_band = person(pg, cleanup, 115, "lose_weight")                 # same goal, other band
    next_band = person(pg, cleanup, 110, "lose_weight")                  # 110 is the next band after 100-109
    for uid in (other_goal, other_band, next_band):
        workout(pg, uid, utc(11, 9), 8000)                               # would change every exercise percentage
    pg.commit()
    report = report_for(pg, users["A"], monkeypatch)
    assert report.similar_users == 5 and measures(report)["exercise"].percent == 60
    assert report_for(pg, other_band, monkeypatch).similar_users == 1    # 115 and 110 are the same band 110-119


@pytest.mark.parametrize("days_apart, has_value", [(27, False), (28, True), (55, True)])
def test_a_weight_change_needs_28_days_between_the_first_and_the_last_weight(pg, cleanup, days_apart, has_value):
    uid = person(pg, cleanup, 105)
    weigh(pg, uid, date(2026, 10, 20), 80)
    weigh(pg, uid, date(2026, 10, 20) + timedelta(days=days_apart), 78)
    meal(pg, uid, utc(11, 1), 2000)
    pg.commit()
    report = compare.compare(pg, uid, db.get_profile(pg, uid), TODAY)
    assert (measures(report)["weight"].value is not None) == has_value


def test_the_group_needs_30_other_users_at_exactly_that_number(pg, cleanup):
    mine = person(pg, cleanup, 120)                                       # age 120, band 120
    workout(pg, mine, utc(11, 9), 100)
    others = [person(pg, cleanup, 120) for _ in range(30)]
    for n, uid in enumerate(others):                                       # 30 others with 10, 20, ..., 300 minutes
        workout(pg, uid, utc(11, 9), (n + 1) * 10)
    pg.commit()
    ex = measures(compare.compare(pg, mine, db.get_profile(pg, mine), TODAY))["exercise"]
    assert ex.others == 30 and ex.shown and ex.percent == 30              # 9 of the 30 others (10 to 90 minutes) are lower: 900 / 30
    pg.execute("DELETE FROM integration_exercises WHERE user_id = %s", (others[-1],))     # this user has nothing logged any more
    pg.commit()
    report = compare.compare(pg, mine, db.get_profile(pg, mine), TODAY)
    ex = measures(report)["exercise"]
    assert ex.others == 29 and not ex.shown and ex.percent is None
    lines = compare.format_report(report)
    assert any("not shown" in line and "only 29 similar users" in line for line in lines)
    assert not any("more than" in line for line in lines)


def test_with_30_others_the_percentage_is_exact(pg, cleanup):
    mine = person(pg, cleanup, 120)
    workout(pg, mine, utc(11, 9), 8 * 305)                               # 305 minutes a week
    for n in range(30):                                                    # 30 others at 10, 20, ..., 300 minutes a week
        workout(pg, person(pg, cleanup, 120), utc(11, 9), 8 * (n + 1) * 10)
    pg.commit()
    ex = measures(compare.compare(pg, mine, db.get_profile(pg, mine), TODAY))["exercise"]
    assert ex.shown and ex.others == 30 and ex.percent == 100             # all 30 are lower
    lines = compare.format_report(compare.compare(pg, mine, db.get_profile(pg, mine), TODAY))
    assert "You exercise more than all similar users. You do 305 minutes a week, the group average is 160 minutes." in lines[2]


def test_the_text_of_the_command_on_the_hand_checked_dataset(pg, cleanup, monkeypatch):
    users = fixed_dataset(pg, cleanup)
    monkeypatch.setattr(compare, "MIN_SIMILAR_USERS", 3)
    out = []
    compare.run_command(pg, users["A"], out.append, today=TODAY)
    assert out == [
        "How you compare with similar users (people who want to lose weight and are 100-109 years old), 20 Oct to 14 Dec 2026:",
        "  You eat more calories than 33% of similar users. Your average is 2000 kcal a day, the group average is 2000 kcal.",
        "  You exercise more than 60% of similar users. You do 30 minutes a week, the group average is 23 minutes.",
        "  You lost more weight (or gained less) than all similar users. Your weight changed by -3.0 kg in 8 weeks, "
        "the group average is -0.6 kg.",
        "  (Compared with 3 to 5 other similar users; general statistics of the users of this system, not medical advice.)",
    ]


def test_a_measure_without_enough_data_is_explained_not_hidden(pg, cleanup, monkeypatch):
    users = fixed_dataset(pg, cleanup)
    monkeypatch.setattr(compare, "MIN_SIMILAR_USERS", 3)
    out = []
    compare.run_command(pg, users["F"], out.append, today=TODAY)
    assert out[1] == "  Average calories: not shown, fewer than 7 days with meals in the last 8 weeks."
    assert out[2].startswith("  You exercise more than all similar users.")
    assert out[3].startswith("  Weight change: not shown, fewer than two weights at least 28 days apart")


def test_with_the_real_minimum_the_small_dataset_shows_no_percentage(pg, cleanup):
    users = fixed_dataset(pg, cleanup)                                     # 5 other users: fewer than 30
    out = []
    compare.run_command(pg, users["A"], out.append, today=TODAY)
    assert len([l for l in out if "not shown" in l]) == 3 and not any("more than" in l or "lost more" in l for l in out)
    assert "There are 5 other similar users who logged something in the last 8 weeks; I show a comparison only with at least 30 of them." in out[-1]


def test_a_user_with_nothing_in_the_8_weeks_gets_a_friendly_message(pg, cleanup):
    users = fixed_dataset(pg, cleanup)
    out = []
    compare.run_command(pg, users["G"], out.append, today=TODAY)            # only September data
    assert out == [compare.NO_DATA_MESSAGE]


def test_a_user_without_goal_or_age_is_asked_for_them(pg, cleanup):
    new = db.register_user(pg, f"cmp_{uuid.uuid4().hex[:10]}", "password123")
    cleanup.append(new)
    out = []
    compare.run_command(pg, new, out.append, today=TODAY)
    db.update_profile(pg, new, age=30)
    compare.run_command(pg, new, out.append, today=TODAY)
    db.update_profile(pg, new, goal="maintain")
    compare.run_command(pg, new, out.append, today=TODAY)
    assert out[:2] == [compare.NO_PROFILE_MESSAGE] * 2 and out[2] == compare.NO_DATA_MESSAGE


def test_the_query_has_no_user_name_and_returns_only_the_group(pg, cleanup):
    users = fixed_dataset(pg, cleanup)
    rows = pg.execute(compare.RANKING_SQL, {"goal": "lose_weight", "age_band": 100, "first_day": date(2026, 10, 20), "last_day": TODAY}).fetchall()
    assert sorted(r["user_id"] for r in rows) == sorted(users[x] for x in "ABCDEF")           # G logged nothing in the period
    assert "username" not in compare.RANKING_SQL and "PERCENT_RANK" in compare.RANKING_SQL


def test_compare_in_a_real_session(pg, cleanup, monkeypatch):
    uid = person(pg, cleanup, 105)
    name = pg.execute("SELECT username FROM users WHERE user_id = %s", (uid,)).fetchone()["username"]
    out, it = [], iter(["/compare", "/logout"])
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    monkeypatch.setattr(main, "ask", lambda p: next(it))
    main.session(pg, uid, name)
    assert compare.NO_DATA_MESSAGE in out and "/compare" in main.HELP
