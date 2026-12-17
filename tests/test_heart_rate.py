"""Tests of analytics/heart_rate.py and of the view presentation_heart_rate_daily (T40).

The pure functions need nothing. The rest needs TEST_DATABASE_URL, and the tests that compare time_bucket with date_trunc need
the TimescaleDB extension on that server (skipped otherwise).

THE FIXED DATASET (hand check). User A, age 40 -> maximum 220 - 40 = 180 bpm. Times are UTC; Berlin is UTC+1 in winter, UTC+2 in summer.

  2026-12-09 12:00Z  bpm  90  exercise      -> Berlin day 9 Dec: only an 'exercise' reading
  2026-12-10 07:00Z  bpm  60  rest          -> 10 Dec (08:00 Berlin)
  2026-12-10 11:00Z  bpm  70  rest          -> 10 Dec
  2026-12-10 22:30Z  bpm  80  rest          -> 10 Dec (23:30 Berlin)
  2026-12-10 23:30Z  bpm 100  rest          -> 11 Dec (00:30 Berlin): the Berlin day, not the UTC day
  session S1: 2026-12-10 17:00Z, 5 minutes, one reading per minute (exercise): 100, 108, 126, 144, 162
  session S2: 2026-12-10 20:00Z, 30 minutes, no readings
  2026-07-10 22:30Z  bpm  75  rest          -> 11 Jul (00:30 Berlin, summer time)

  9 Dec : average 90, resting None, highest 90, 1 reading
  10 Dec: readings 60, 70, 80 + 100, 108, 126, 144, 162 = 8 readings, sum 850 -> average 106.25 (view: 106.3), resting (60+70+80)/3 = 70,
          highest 162
  11 Dec: one reading 100 -> average 100, resting 100, highest 100
  S1: 5 readings, average 640 / 5 = 128, highest 162. Zones of 180 bpm: 100 = 55.6% (zone 1), 108 = 60% (zone 2, the limit belongs to
      the zone above), 126 = 70% (zone 3), 144 = 80% (zone 4), 162 = 90% (zone 5); one minute each -> [0, 1, 1, 1, 1, 1] minutes.
  S2: no readings -> average and highest None, no zones.
"""
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

import main
from analytics import heart_rate
from analytics.heart_rate import (HeartRateReport, ZONES, format_report, max_heart_rate, session_numbers, time_in_zones, zone_index)
from database import db


def utc(month, day, hour, minute=0):
    return datetime(2026, month, day, hour, minute, tzinfo=timezone.utc)


# ---------------------------------------------------------------- pure functions
@pytest.mark.parametrize("age, expected", [(40, 180), (30, 190), (30.0, 190), (1, 219), (120, 100)])
def test_maximum_heart_rate_is_220_minus_age(age, expected):
    assert max_heart_rate(age) == expected


@pytest.mark.parametrize("age", [None, 0, -5, 121, "40", "x", True, False, [40], float("nan"), float("inf")])
def test_maximum_heart_rate_without_a_sensible_age(age):
    assert max_heart_rate(age) is None


@pytest.mark.parametrize("bpm, zone", [(89, 0), (90, 1), (107, 1), (108, 2), (125, 2), (126, 3), (143, 3), (144, 4), (161, 4),
                                       (162, 5), (180, 5), (200, 5), (30, 0)])
def test_the_zones_of_180_bpm(bpm, zone):
    assert zone_index(bpm, 180) == zone                 # 50 / 60 / 70 / 80 / 90 percent of 180 = 90 / 108 / 126 / 144 / 162


def test_the_limits_do_not_depend_on_decimal_rounding():
    assert zone_index(95, 190) == 1 and zone_index(94, 190) == 0          # 50% of 190 = 95
    assert zone_index(133, 190) == 3 and zone_index(132, 190) == 2        # 70% of 190 = 133
    assert [name for name, _ in ZONES][0].startswith("Below zone 1") and len(ZONES) == 6


def test_time_in_zones_by_hand():
    readings = [(utc(12, 10, 8, 0), 100), (utc(12, 10, 8, 1), 108), (utc(12, 10, 8, 3), 126)]
    # 100: 1 minute until the next reading (zone 1); 108: 2 minutes (zone 2); 126: from 08:03 to the end 08:04 = 1 minute (zone 3)
    assert time_in_zones(readings, utc(12, 10, 8, 4), 180) == [0, 1, 2, 1, 0, 0]


def test_a_gap_in_the_data_counts_at_most_5_minutes():
    readings = [(utc(12, 10, 8, 0), 100), (utc(12, 10, 8, 20), 108)]
    assert time_in_zones(readings, utc(12, 10, 8, 25), 180) == [0, 5, 5, 0, 0, 0]       # 20 minutes gap -> 5; 5 minutes to the end -> 5
    assert time_in_zones(readings, utc(12, 10, 8, 40), 180) == [0, 5, 5, 0, 0, 0]       # the last reading also stops at 5 minutes


def test_a_reading_after_the_end_counts_nothing_and_seconds_are_kept():
    assert time_in_zones([(utc(12, 10, 8, 0), 100), (utc(12, 10, 8, 10), 108)], utc(12, 10, 8, 5), 180) == [0, 5, 0, 0, 0, 0]
    half = [(utc(12, 10, 8, 0, ), 100)]
    assert time_in_zones(half, utc(12, 10, 8, 0) + timedelta(seconds=90), 180) == [0, 1.5, 0, 0, 0, 0]
    assert time_in_zones([], utc(12, 10, 8, 5), 180) == [0.0] * 6


def test_session_numbers():
    assert session_numbers([]) == (0, None, None)
    assert session_numbers([(None, 100), (None, 110), (None, 105)]) == (3, 105.0, 110)


# ---------------------------------------------------------------- the report text
def report(**changes):
    start = heart_rate.pd.Timestamp("2026-12-10 18:00", tz="Europe/Berlin")
    values = dict(
        first_day=date(2026, 12, 9), last_day=date(2026, 12, 15),
        days=[{"day": date(2026, 12, 9), "avg_bpm": 90.0, "resting_bpm": None, "max_bpm": 90, "readings": 1},
              {"day": date(2026, 12, 10), "avg_bpm": 106.25, "resting_bpm": 70.0, "max_bpm": 162, "readings": 8}],
        sessions=[{"start": start, "name": "Running", "duration_min": 5.0, "readings": 5, "avg_bpm": 128.0, "max_bpm": 162,
                   "zone_minutes": [0, 1, 1, 1, 1, 1]},
                  {"start": start + timedelta(hours=3), "name": "Yoga", "duration_min": 30.0, "readings": 0, "avg_bpm": None,
                   "max_bpm": None, "zone_minutes": None}],
        max_hr=180, zone_minutes=[0, 1, 1, 1, 1, 1])
    values.update(changes)
    return HeartRateReport(**values)


def test_the_text_of_the_summary():
    lines = format_report(report(), "output/heartrate_x.png")
    assert lines[0] == "Heart rate, last 7 days (Wed 09 Dec to Tue 15 Dec):"
    assert lines[2] == "  Wed 09 Dec         90.0        -       90         1"
    assert lines[3] == "  Thu 10 Dec        106.3     70.0      162         8"          # 106.25 -> 106.3: rounded half up, like the view
    assert "Exercise sessions: 2" in lines
    assert "  Thu 10 Dec 18:00  Running (5 min): average 128, highest 162 bpm" in lines
    assert "  Thu 10 Dec 21:00  Yoga (30 min): no heart-rate readings" in lines
    assert any("maximum 180 bpm = 220 - age" in l and "rough approximation" in l for l in lines)
    assert "  Zone 3 moderate (70-80%)            1.0 min" in lines and "  Below zone 1 (under 50%)            0.0 min" in lines
    assert lines[-2] == "Chart: output/heartrate_x.png" and lines[-1] == "(general estimate, not medical advice)"


def test_the_text_without_an_age_or_without_chart():
    lines = format_report(report(max_hr=None, zone_minutes=[]))
    assert "Heart-rate zones need your age: run /profile to set it." in lines
    assert not any("Chart:" in l for l in lines) and not any("Zone 1" in l for l in lines)
    assert format_report(report(days=[], sessions=[]))[2] == "  (no readings on these days)"
    assert "Exercise sessions: 0" in format_report(report(sessions=[], zone_minutes=[0] * 6))
    assert not any("Zone 1" in l for l in format_report(report(zone_minutes=[0] * 6)))          # sessions without zone minutes: no table


def test_has_data():
    assert report().has_data
    assert not report(days=[], sessions=[]).has_data
    assert not report(days=[], sessions=[report().sessions[1]]).has_data          # a session without readings is not data
    assert report(days=[], sessions=[report().sessions[0]]).has_data


# ---------------------------------------------------------------- the chart
def test_the_figure_and_the_png(tmp_path):
    import matplotlib.pyplot as plt
    before = set(plt.get_fignums())
    fig = heart_rate.heart_rate_figure(report(), "anna")
    assert len(fig.axes) == 2 and "anna" in fig._suptitle.get_text()
    plt.close(fig)
    path = heart_rate.write_chart(report(), "anna", tmp_path / "sub" / "hr.png")
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and path.stat().st_size > 5000
    assert set(plt.get_fignums()) == before                                          # nothing is left open


@pytest.mark.parametrize("changes", [dict(days=[], sessions=[]), dict(max_hr=None, zone_minutes=[]), dict(zone_minutes=[0] * 6)])
def test_the_chart_does_not_fail_without_data(tmp_path, changes):
    assert heart_rate.write_chart(report(**changes), "a b/c", tmp_path / "x.png").exists()


def test_the_chart_file_name_is_safe(monkeypatch, tmp_path):
    monkeypatch.setattr(heart_rate.config, "OUTPUT_DIR", tmp_path)
    assert heart_rate.chart_path("../evil name") == tmp_path / "heartrate_evilname.png"
    assert heart_rate.chart_path("???") == tmp_path / "heartrate_user.png"


# ---------------------------------------------------------------- with a database
def make_user(pg, age=40):
    name = f"hr_{uuid.uuid4().hex[:8]}"
    uid = db.register_user(pg, name, "password123")
    if age is not None:
        db.update_profile(pg, uid, age=age)
    return uid, name


def put(pg, uid, ts, bpm, context):
    pg.execute("INSERT INTO integration_heart_rate_readings (user_id, ts, bpm, context) VALUES (%s, %s, %s, %s)", (uid, ts, bpm, context))


def session(pg, uid, start, minutes):
    sid = pg.execute("""INSERT INTO staging_records (user_id, record_type, raw_text, payload, status)
                        VALUES (%s, 'EXERCISE', 't', '[]', 'PROCESSED') RETURNING id""", (uid,)).fetchone()["id"]
    pg.execute("""INSERT INTO integration_exercises (user_id, staging_id, exercise_id, duration_min, weight_kg_used, calories_burned_kcal,
                                                     performed_at)
                  VALUES (%s, %s, (SELECT min(exercise_id) FROM integration_exercise_items), %s, 70, 100, %s)""", (uid, sid, minutes, start))


def fixed_dataset(pg, age=40):
    uid, name = make_user(pg, age)
    put(pg, uid, utc(12, 9, 12), 90, "exercise")
    for ts, bpm in [(utc(12, 10, 7), 60), (utc(12, 10, 11), 70), (utc(12, 10, 22, 30), 80), (utc(12, 10, 23, 30), 100)]:
        put(pg, uid, ts, bpm, "rest")
    session(pg, uid, utc(12, 10, 17), 5)
    for minute, bpm in enumerate([100, 108, 126, 144, 162]):
        put(pg, uid, utc(12, 10, 17, minute), bpm, "exercise")
    session(pg, uid, utc(12, 10, 20), 30)
    put(pg, uid, utc(7, 10, 22, 30), 75, "rest")
    other, _ = make_user(pg)                       # another user: his readings must never appear
    put(pg, other, utc(12, 10, 12), 200, "rest")
    session(pg, other, utc(12, 10, 12), 10)
    pg.commit()
    return uid, name


def test_daily_summary_by_hand(pg):
    uid, _ = fixed_dataset(pg)
    rows = heart_rate.daily_summary(pg, uid, date(2026, 12, 9), date(2026, 12, 15))
    assert [r["day"] for r in rows] == [date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11)]
    assert rows[0] == {"day": date(2026, 12, 9), "avg_bpm": 90.0, "resting_bpm": None, "max_bpm": 90, "readings": 1}
    assert rows[1] == {"day": date(2026, 12, 10), "avg_bpm": 106.25, "resting_bpm": 70.0, "max_bpm": 162, "readings": 8}
    assert rows[2] == {"day": date(2026, 12, 11), "avg_bpm": 100.0, "resting_bpm": 100.0, "max_bpm": 100, "readings": 1}


def test_the_period_limits_are_whole_berlin_days(pg):
    uid, _ = fixed_dataset(pg)
    only_10 = heart_rate.daily_summary(pg, uid, date(2026, 12, 10), date(2026, 12, 10))
    assert [r["day"] for r in only_10] == [date(2026, 12, 10)] and only_10[0]["readings"] == 8       # the 23:30Z reading is on the 11th
    assert [r["day"] for r in heart_rate.daily_summary(pg, uid, date(2026, 12, 11), date(2026, 12, 11))] == [date(2026, 12, 11)]
    assert heart_rate.daily_summary(pg, uid, date(2026, 12, 12), date(2026, 12, 20)) == []
    assert heart_rate.daily_summary(pg, uid, date(2026, 12, 20), date(2026, 12, 9)) == []            # an upside-down period is empty


def test_session_summaries_by_hand(pg):
    uid, _ = fixed_dataset(pg)
    s1, s2 = heart_rate.session_summaries(pg, uid, date(2026, 12, 9), date(2026, 12, 15), max_hr=180)
    assert str(s1["start"]) == "2026-12-10 18:00:00+01:00" and s1["name"] and s1["duration_min"] == 5
    assert (s1["readings"], s1["avg_bpm"], s1["max_bpm"]) == (5, 128.0, 162)
    assert s1["zone_minutes"] == [0, 1, 1, 1, 1, 1]
    assert (s2["readings"], s2["avg_bpm"], s2["max_bpm"], s2["zone_minutes"]) == (0, None, None, None)
    assert str(s2["start"]) == "2026-12-10 21:00:00+01:00" and s2["duration_min"] == 30


def test_sessions_without_max_heart_rate_have_no_zones(pg):
    uid, _ = fixed_dataset(pg)
    s1, _ = heart_rate.session_summaries(pg, uid, date(2026, 12, 9), date(2026, 12, 15))
    assert s1["zone_minutes"] is None and s1["avg_bpm"] == 128.0


def test_the_readings_of_a_session_end_before_its_end_time(pg):
    uid, _ = make_user(pg)
    session(pg, uid, utc(12, 10, 17), 2)
    for minute in range(4):
        put(pg, uid, utc(12, 10, 17, minute), 100 + minute, "exercise")        # minutes 0 and 1 are inside, 2 is the end (excluded)
    pg.commit()
    (s,) = heart_rate.session_summaries(pg, uid, date(2026, 12, 10), date(2026, 12, 10), 180)
    assert s["readings"] == 2 and s["avg_bpm"] == 100.5 and s["max_bpm"] == 101


def test_build_report_by_hand(pg):
    uid, _ = fixed_dataset(pg)
    r = heart_rate.build_report(pg, uid, {"age": 40}, today=date(2026, 12, 15))
    assert (r.first_day, r.last_day, r.max_hr) == (date(2026, 12, 9), date(2026, 12, 15), 180)
    assert len(r.days) == 3 and len(r.sessions) == 2 and r.zone_minutes == [0, 1, 1, 1, 1, 1] and r.has_data
    older = heart_rate.build_report(pg, uid, {"age": 40}, today=date(2026, 12, 16))
    assert older.first_day == date(2026, 12, 10) and len(older.days) == 2 and older.days[0]["day"] == date(2026, 12, 10)
    assert heart_rate.build_report(pg, uid, {}, today=date(2026, 12, 15)).max_hr is None
    assert heart_rate.build_report(pg, uid, None, today=date(2026, 12, 15)).zone_minutes == []
    assert heart_rate.build_report(pg, uid, {"age": 40}, today=date(2026, 12, 12), days=1).days == []


def test_the_view_matches_the_hand_check(pg):
    uid, _ = fixed_dataset(pg)
    cols = [c["column_name"] for c in pg.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'presentation_heart_rate_daily' ORDER BY ordinal_position").fetchall()]
    assert cols == ["user_id", "day", "avg_bpm", "resting_bpm", "max_bpm"]
    rows = pg.execute("SELECT * FROM presentation_heart_rate_daily WHERE user_id = %s ORDER BY day", (uid,)).fetchall()
    got = [(r["day"], float(r["avg_bpm"]), None if r["resting_bpm"] is None else float(r["resting_bpm"]), r["max_bpm"]) for r in rows]
    assert got == [(date(2026, 7, 11), 75.0, 75.0, 75), (date(2026, 12, 9), 90.0, None, 90),
                   (date(2026, 12, 10), 106.3, 70.0, 162), (date(2026, 12, 11), 100.0, 100.0, 100)]
    assert pg.execute("SELECT count(*) AS n FROM presentation_heart_rate_daily WHERE user_id = (SELECT max(user_id) FROM users)").fetchone()["n"] == 1


def test_the_view_and_the_function_give_the_same_numbers(pg):
    uid, _ = fixed_dataset(pg)
    view = {r["day"]: r for r in pg.execute("SELECT * FROM presentation_heart_rate_daily WHERE user_id = %s", (uid,)).fetchall()}
    for row in heart_rate.daily_summary(pg, uid, date(2026, 12, 1), date(2026, 12, 31)):
        v = view[row["day"]]
        assert float(v["avg_bpm"]) == pytest.approx(row["avg_bpm"], abs=0.051) and v["max_bpm"] == row["max_bpm"]
        assert (v["resting_bpm"] is None) == (row["resting_bpm"] is None)


@pytest.fixture
def timescale(pg):
    with pg.transaction():
        problem = db.timescaledb_problem(pg)
    if problem or not heart_rate.has_timescaledb(pg):
        pytest.skip("the TimescaleDB extension is not available on the test database server")
    return pg


def test_time_bucket_and_date_trunc_cut_the_same_days(timescale):
    uid, _ = fixed_dataset(timescale)                    # includes a reading at 00:30 Berlin time in summer and one in winter
    params = {"user_id": uid, "first": date(2026, 1, 1), "last": date(2026, 12, 31)}
    with_bucket = timescale.execute(heart_rate.daily_sql(True), params).fetchall()
    without = timescale.execute(heart_rate.daily_sql(False), params).fetchall()
    assert with_bucket == without and [r["day"] for r in with_bucket] == [date(2026, 7, 11), date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11)]
    assert "time_bucket" in heart_rate.daily_sql(True) and "time_bucket" not in heart_rate.daily_sql(False)


def test_without_the_extension_the_function_uses_date_trunc(pg, monkeypatch):
    uid, _ = fixed_dataset(pg)
    used = []
    real = heart_rate.daily_sql
    monkeypatch.setattr(heart_rate, "has_timescaledb", lambda conn: False)
    monkeypatch.setattr(heart_rate, "daily_sql", lambda flag, *a: (used.append(flag), real(flag, *a))[1])
    assert len(heart_rate.daily_summary(pg, uid, date(2026, 12, 9), date(2026, 12, 15))) == 3 and used == [False]


def test_explain_comparison_runs_on_both_tables_and_cleans_up(timescale):
    uid, _ = fixed_dataset(timescale)
    result = heart_rate.explain_comparison(timescale, uid, date(2026, 12, 15), runs=1, copy_name="hr_plain_copy_test")
    assert [r["case"] for r in result] == ["one user, last 7 days", "one user, whole history", "all users, last 7 days"]
    assert all(r["hypertable_ms"] > 0 and r["plain_ms"] > 0 and r["rows"] >= 11 for r in result)
    assert timescale.execute("SELECT to_regclass('hr_plain_copy_test') AS t").fetchone()["t"] is None


# ---------------------------------------------------------------- the command
def command(pg, uid, name, monkeypatch, tmp_path, today=date(2026, 12, 15)):
    monkeypatch.setattr(heart_rate.config, "OUTPUT_DIR", tmp_path)
    out = []
    heart_rate.run_command(pg, uid, name, lambda t="": out.append(str(t)), today=today)
    return out


def test_the_command_prints_the_summary_and_writes_the_chart(pg, monkeypatch, tmp_path):
    uid, name = fixed_dataset(pg)
    out = command(pg, uid, name, monkeypatch, tmp_path)
    assert out[0] == "Heart rate, last 7 days (Wed 09 Dec to Tue 15 Dec):"
    assert "  Thu 10 Dec        106.3     70.0      162         8" in out
    assert any(l.startswith("  Thu 10 Dec 18:00  ") and l.endswith("(5 min): average 128, highest 162 bpm") for l in out)
    assert any("no heart-rate readings" in l for l in out) and out[-1] == "(general estimate, not medical advice)"
    assert (tmp_path / f"heartrate_{name}.png").exists() and f"Chart: {tmp_path / f'heartrate_{name}.png'}" in out


def test_a_user_without_heart_rate_data_gets_a_friendly_message(pg, monkeypatch, tmp_path):
    uid, name = make_user(pg)
    out = command(pg, uid, name, monkeypatch, tmp_path)
    assert out == [heart_rate.NO_DATA_MESSAGE] and not list(tmp_path.iterdir())
    old, oname = make_user(pg)
    put(pg, old, utc(11, 1, 12), 70, "rest")
    pg.commit()
    assert command(pg, old, oname, monkeypatch, tmp_path) == [heart_rate.NO_DATA_MESSAGE]            # only old readings: nothing in 7 days


def test_a_user_with_sessions_but_no_readings_is_also_told_there_is_no_data(pg, monkeypatch, tmp_path):
    uid, name = make_user(pg)
    session(pg, uid, utc(12, 14, 10), 30)
    pg.commit()
    assert command(pg, uid, name, monkeypatch, tmp_path) == [heart_rate.NO_DATA_MESSAGE]


def test_a_user_without_an_age_sees_the_days_and_is_asked_for_the_age(pg, monkeypatch, tmp_path):
    uid, name = fixed_dataset(pg, age=None)
    out = command(pg, uid, name, monkeypatch, tmp_path)
    assert "Heart-rate zones need your age: run /profile to set it." in out and any("Thu 10 Dec" in l for l in out)


def test_a_chart_that_cannot_be_written_does_not_hide_the_numbers(pg, monkeypatch, tmp_path):
    uid, name = fixed_dataset(pg)
    monkeypatch.setattr(heart_rate, "write_chart", lambda *a, **k: 1 / 0)
    out = []
    heart_rate.run_command(pg, uid, name, lambda t="": out.append(str(t)), today=date(2026, 12, 15))
    assert out[0].startswith("Warning: the chart could not be written (ZeroDivisionError)") and any("Thu 10 Dec" in l for l in out)
    assert not any("Chart:" in l for l in out)


def test_heartrate_in_a_real_session(pg, monkeypatch, tmp_path):
    uid, name = make_user(pg)
    out, it = [], iter(["/heartrate", "/logout"])
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    monkeypatch.setattr(main, "ask", lambda p: next(it))
    main.session(pg, uid, name)
    assert heart_rate.NO_DATA_MESSAGE in out and "/heartrate" in main.HELP


def test_the_zone_totals_add_up_over_sessions_including_below_zone_1(pg):
    uid, _ = make_user(pg)                                        # age 40: 180 bpm
    session(pg, uid, utc(12, 14, 10), 2)
    session(pg, uid, utc(12, 14, 12), 2)
    for ts, bpm in [(utc(12, 14, 10, 0), 80), (utc(12, 14, 10, 1), 100), (utc(12, 14, 12, 0), 85), (utc(12, 14, 12, 1), 170)]:
        put(pg, uid, ts, bpm, "exercise")
    pg.commit()
    r = heart_rate.build_report(pg, uid, {"age": 40}, today=date(2026, 12, 15))
    assert r.zone_minutes == [2, 1, 0, 0, 0, 1]                  # 80 and 85 are below 90 (50%); 100 is zone 1; 170 is zone 5 (94%)
