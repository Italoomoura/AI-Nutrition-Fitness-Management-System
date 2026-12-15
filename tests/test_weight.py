import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import psycopg
import pytest

import main
from database import db


def new_user(pg, prefix="w"):
    return db.register_user(pg, f"{prefix}_{uuid.uuid4().hex[:8]}", "password123")


# ---------------------------------------------------------------- weight log
def test_log_weight_saves_and_same_day_updates(pg):
    uid = new_user(pg)
    db.log_weight(pg, uid, 82.5, date(2026, 12, 1))
    db.log_weight(pg, uid, "81.9", date(2026, 12, 1))          # same day: replaces
    db.log_weight(pg, uid, 81.2, date(2026, 12, 2))
    rows = db.get_weights(pg, uid)
    assert [(r["logged_on"], r["weight_kg"]) for r in rows] == [
        (date(2026, 12, 1), Decimal("81.90")), (date(2026, 12, 2), Decimal("81.20"))]


def test_log_weight_defaults_to_today(pg):
    uid = new_user(pg)
    db.log_weight(pg, uid, 70)
    assert db.get_weights(pg, uid)[0]["logged_on"] == date.today()


@pytest.mark.parametrize("bad", [0, -5, 19.9, 400.1, "abc", "", None, "nan", "inf"])
def test_log_weight_rejects_invalid_values(pg, bad):
    uid = new_user(pg)
    with pytest.raises(ValueError):
        db.log_weight(pg, uid, bad)
    assert db.get_weights(pg, uid) == []


def test_weights_are_isolated_between_users(pg):
    a, b = new_user(pg), new_user(pg)
    db.log_weight(pg, a, 60, date(2026, 12, 1))
    db.log_weight(pg, b, 90, date(2026, 12, 1))
    assert [r["weight_kg"] for r in db.get_weights(pg, a)] == [Decimal("60.00")]
    assert [r["weight_kg"] for r in db.get_weights(pg, b)] == [Decimal("90.00")]


def test_database_rejects_a_non_positive_weight_even_without_python_checks(pg):
    uid = new_user(pg)
    with pytest.raises(psycopg.errors.CheckViolation):
        pg.execute("INSERT INTO integration_weight_log (user_id, logged_on, weight_kg) VALUES (%s, %s, 0)",
                   (uid, date(2026, 12, 1)))
    pg.rollback()


def test_weight_log_is_deleted_with_the_user(pg):
    uid = new_user(pg)
    db.log_weight(pg, uid, 70, date(2026, 12, 1))
    pg.execute("DELETE FROM users WHERE user_id = %s", (uid,))
    pg.commit()
    assert db.get_weights(pg, uid) == []


# ---------------------------------------------------------------- target weight
def test_target_weight_is_saved_and_checked(pg):
    uid = new_user(pg)
    assert db.get_profile(pg, uid)["target_weight_kg"] is None
    db.update_profile(pg, uid, target_weight_kg=75.5)
    assert db.get_profile(pg, uid)["target_weight_kg"] == Decimal("75.50")
    for bad in (29.9, 300.1):
        with pytest.raises(psycopg.errors.CheckViolation):
            db.update_profile(pg, uid, target_weight_kg=bad)
        pg.rollback()


def test_new_users_are_not_synthetic_by_default(pg):
    uid = new_user(pg)
    assert pg.execute("SELECT is_synthetic FROM users WHERE user_id = %s", (uid,)).fetchone()["is_synthetic"] is False


# ---------------------------------------------------------------- view
def test_weight_progress_view_joins_the_target(pg):
    uid = new_user(pg)
    db.log_weight(pg, uid, 90, date(2026, 12, 1))
    row = pg.execute("SELECT * FROM presentation_weight_progress WHERE user_id = %s", (uid,)).fetchone()
    assert row["day"] == date(2026, 12, 1) and row["weight_kg"] == Decimal("90.00") and row["target_weight_kg"] is None
    db.update_profile(pg, uid, target_weight_kg=80)
    row = pg.execute("SELECT * FROM presentation_weight_progress WHERE user_id = %s", (uid,)).fetchone()
    assert row["target_weight_kg"] == Decimal("80.00")


# ---------------------------------------------------------------- heart-rate table
def test_heart_rate_table_accepts_valid_and_rejects_invalid_bpm(pg):
    uid = new_user(pg)
    ts = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
    pg.execute("INSERT INTO integration_heart_rate_readings (user_id, ts, bpm, context) VALUES (%s, %s, 62, 'rest')",
               (uid, ts))
    pg.commit()
    for bad in (29, 231):
        with pytest.raises(psycopg.errors.CheckViolation):
            pg.execute("INSERT INTO integration_heart_rate_readings (user_id, ts, bpm) VALUES (%s, %s, %s)",
                       (uid, ts, bad))
        pg.rollback()


# ---------------------------------------------------------------- upgrade of an old database
def test_setup_upgrades_a_database_created_before_schema_v2(pg):
    pg.execute("DROP VIEW presentation_weight_progress")
    pg.execute("DROP VIEW presentation_heart_rate_daily")           # it depends on the heart-rate table (T40)
    pg.execute("ALTER TABLE user_profiles DROP COLUMN target_weight_kg")
    pg.execute("ALTER TABLE users DROP COLUMN is_synthetic")
    pg.execute("DROP TABLE integration_weight_log, integration_heart_rate_readings")
    pg.commit()
    db.setup(pg)
    db.setup(pg)                                                # running it again is safe
    uid = new_user(pg, "old")
    db.update_profile(pg, uid, target_weight_kg=70)
    db.log_weight(pg, uid, 72, date(2026, 12, 1))
    assert pg.execute("SELECT count(*) AS n FROM presentation_weight_progress WHERE user_id = %s",
                      (uid,)).fetchone()["n"] == 1


# ---------------------------------------------------------------- terminal commands
@pytest.fixture
def terminal(monkeypatch):
    said, answers = [], []
    monkeypatch.setattr(main, "say", lambda text="": said.append(text))
    monkeypatch.setattr(main, "ask", lambda prompt: answers.pop(0))
    return said, answers


def test_weight_command_saves_and_replaces_today(pg, terminal):
    said, _ = terminal
    uid = new_user(pg)
    main.log_weight(pg, uid, "82.5")
    main.log_weight(pg, uid, "82,1")                            # comma accepted; same day replaces
    rows = db.get_weights(pg, uid)
    assert len(rows) == 1 and rows[0]["weight_kg"] == Decimal("82.10")
    assert said == ["Weight saved: 82.5 kg.", "Weight saved: 82.1 kg."]


@pytest.mark.parametrize("bad", ["", "abc", "5", "-3", "500"])
def test_weight_command_explains_bad_input(pg, terminal, bad):
    said, _ = terminal
    uid = new_user(pg)
    main.log_weight(pg, uid, bad)
    assert db.get_weights(pg, uid) == [] and "Example: /weight 82.5" in said[0]


def test_session_routes_the_weight_command(pg, terminal):
    said, answers = terminal
    uid = new_user(pg)
    answers.extend(["/weight 80", "/weight", "/WEIGHT 79.5", "/weightx 1", "/logout"])
    main.session(pg, uid, "tester")
    assert db.get_weights(pg, uid)[0]["weight_kg"] == Decimal("79.50")
    assert "Unknown command. Type /help." in said          # /weightx is not /weight


def test_profile_asks_for_the_target_weight_and_enter_keeps_it(pg, terminal):
    said, answers = terminal
    uid = new_user(pg)
    #           age  height weight level sex  target
    answers.extend(["30", "175", "85", "3", "male", "75"])
    main.update_profile(pg, uid)
    assert db.get_profile(pg, uid)["target_weight_kg"] == Decimal("75.00")
    answers.extend(["", "", "", "", "", ""])                    # Enter everywhere keeps every value
    main.update_profile(pg, uid)
    assert db.get_profile(pg, uid)["target_weight_kg"] == Decimal("75.00")


def test_profile_rejects_an_out_of_range_target_then_accepts(pg, terminal):
    said, answers = terminal
    uid = new_user(pg)
    answers.extend(["", "", "", "", "", "10", "400", "70"])      # 10 and 400 are refused, 70 is kept
    main.update_profile(pg, uid)
    assert db.get_profile(pg, uid)["target_weight_kg"] == Decimal("70.00")
    assert said.count("Please type a value between 30 and 300.") == 2
