"""Database and end-to-end tests. They need a PostgreSQL: set TEST_DATABASE_URL (the test database is wiped)."""
import main
import pytest

from analytics import dashboard
from decimal import Decimal

from database import db
from nutrition.etl import NUTRIENT_FIELDS, calculate_nutrients, load_food_dataset
from tests.conftest import SAMPLE


def make_user(pg, name):
    return db.register_user(pg, name, "password123")


def test_register_login(pg):
    uid = make_user(pg, "ana")
    assert uid and make_user(pg, "ana") is None            # duplicate username
    assert db.login_user(pg, "ana", "password123") == uid
    assert db.login_user(pg, "ana", "wrong") is None and db.login_user(pg, "nobody", "x") is None


def test_valid_payload_is_processed_and_matches_python_reference(pg):
    uid = make_user(pg, "bob")
    foods = {int(r["food_id"]): r for r in load_food_dataset(SAMPLE)}
    items = [{"food_id": 1, "quantity_g": 150}, {"food_id": 6, "quantity_g": 250}, {"food_id": 3, "quantity_g": 33.3}]
    status, err, entries = db.save_meal(pg, uid, "test", items)
    assert status == "PROCESSED" and err is None and len(entries) == 3
    for item, entry in zip(items, entries):
        expected = calculate_nutrients(foods[item["food_id"]], item["quantity_g"])
        for field in NUTRIENT_FIELDS:
            assert Decimal(entry[field]) == expected[field], field      # SQL result == Python reference


def test_unknown_food_creates_no_entries_and_is_failed(pg):
    uid = make_user(pg, "carl")
    status, err, entries = db.save_meal(pg, uid, "bad", [{"food_id": 1, "quantity_g": 100}, {"food_id": 9999, "quantity_g": 5}])
    assert status == "FAILED" and err and entries == []
    assert pg.execute("SELECT count(*) AS n FROM integration_meals WHERE user_id = %s", (uid,)).fetchone()["n"] == 0


def test_bad_payloads_fail_safely(pg):
    """Invalid payloads must fail safely and create no meal entries."""
    uid = make_user(pg, "dina")
    invalid_payloads = (
        '[]',
        '{"a": 1}',
        '[{"food_id": 1, "quantity_g": -5}]',
        '[{"food_id": 1, "quantity_g": 0}]',
        '[{"quantity_g": 100}]',
        '[{"food_id": "not-an-integer", "quantity_g": 100}]',
    )
    safe_message = "Invalid meal payload. Check food IDs and positive quantities."

    for payload in invalid_payloads:
        row = pg.execute(
            "INSERT INTO staging_records (user_id, payload) VALUES (%s, %s::jsonb) RETURNING id",
            (uid, payload),
        ).fetchone()

        staging = pg.execute(
            "SELECT status, error_message FROM staging_records WHERE id = %s",
            (row["id"],),
        ).fetchone()

        assert staging["status"] == "FAILED"
        assert staging["error_message"] == safe_message
        assert pg.execute(
            "SELECT count(*) AS n FROM integration_meals WHERE staging_id = %s",
            (row["id"],),
        ).fetchone()["n"] == 0

    assert pg.execute(
        "SELECT count(*) AS n FROM integration_meals WHERE user_id = %s",
        (uid,),
    ).fetchone()["n"] == 0


def test_procedure_does_not_duplicate(pg):
    uid = make_user(pg, "eli")
    status, _, entries = db.save_meal(pg, uid, "once", [{"food_id": 1, "quantity_g": 100}])
    sid = pg.execute("SELECT id FROM staging_records WHERE user_id = %s", (uid,)).fetchone()["id"]
    pg.execute("CALL process_staging_record(%s)", (sid,))
    pg.commit()
    assert pg.execute("SELECT count(*) AS n FROM integration_meals WHERE user_id = %s", (uid,)).fetchone()["n"] == 1


def test_history_isolation_between_users(pg):
    a, b = make_user(pg, "fay"), make_user(pg, "gus")
    db.save_meal(pg, a, "a", [{"food_id": 1, "quantity_g": 100}])
    assert len(db.get_history(pg, a)) == 1 and db.get_history(pg, b) == []


def test_profile_update(pg):
    uid = make_user(pg, "hal")
    db.update_profile(pg, uid, age=30, goal="maintain", height_cm=180)
    p = db.get_profile(pg, uid)
    assert p["age"] == 30 and p["goal"] == "maintain" and p["weight_kg"] is None


# ---- end-to-end: scripted terminal input, fake AI, real database
def run_meal(pg, uid, monkeypatch, tmp_path, answers, llm_output='{"foods":[{"food_name":"banana","quantity_g":150},{"food_name":"apple","quantity_g":100}],"exercises":[]}'):
    monkeypatch.setattr(dashboard.config, "OUTPUT_DIR", tmp_path)
    out, it = [], iter(answers)
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    monkeypatch.setattr(main, "ask", lambda p: next(it))
    foods = db.load_foods(pg)
    main.record_meal(pg, uid, "tester", foods, "I ate banana and apple", llm=lambda t: llm_output)
    return "\n".join(out)


def test_confirm_saves_and_writes_dashboard(pg, monkeypatch, tmp_path):
    uid = db.register_user(pg, "tester", "password123")

    text = run_meal(pg, uid, monkeypatch, tmp_path, ["y"])

    assert "Saved." in text
    assert "133.50 kcal" in text

    # Confirm the dashboard image was created.
    dashboard_file = tmp_path / "dashboard_tester.png"
    assert dashboard_file.exists()

    # Retrieve the same entries used by the dashboard.
    entries = db.get_entries_for_dashboard(pg, uid)
    frame = dashboard.build_frame(entries)

    # Retrieve the authoritative totals from the database.
    totals = pg.execute(
        """
        SELECT
            SUM(calories_kcal) AS calories_kcal,
            SUM(protein_g) AS protein_g,
            SUM(carbohydrates_g) AS carbohydrates_g,
            SUM(fat_g) AS fat_g,
            SUM(fibre_g) AS fibre_g
        FROM integration_meals
        WHERE user_id = %s
        """,
        (uid,)
    ).fetchone()

    # Verify dashboard totals match database totals.
    for field in [
        "calories_kcal",
        "protein_g",
        "carbohydrates_g",
        "fat_g",
        "fibre_g"
    ]:
        assert round(float(frame[field].sum()), 2) == round(
            float(totals[field]), 2
        )

    assert len(db.get_history(pg, uid)) == 2


def test_no_saves_nothing(pg, monkeypatch, tmp_path):
    uid = db.register_user(pg, "tester2", "password123")
    text = run_meal(pg, uid, monkeypatch, tmp_path, ["n"])
    assert "Nothing was saved" in text and db.get_history(pg, uid) == []
    assert pg.execute("SELECT count(*) AS n FROM staging_records WHERE user_id = %s", (uid,)).fetchone()["n"] == 0


def test_bad_ai_output_saves_nothing(pg, monkeypatch, tmp_path):
    uid = db.register_user(pg, "tester3", "password123")
    text = run_meal(pg, uid, monkeypatch, tmp_path, [], llm_output="garbage")
    assert "rephrase" in text and db.get_history(pg, uid) == []


def test_dashboard_empty_creates_file(tmp_path):
    path = dashboard.write_dashboard([], "empty", tmp_path / "d.png")

    assert path.exists()
    assert path.stat().st_size > 0


def test_dashboard_failed_write_preserves_old_file(tmp_path, monkeypatch):
    path = tmp_path / "d.png"
    path.write_bytes(b"previous dashboard")

    def fail_save(*args, **kwargs):
        raise OSError("Simulated file write failure")

    monkeypatch.setattr(dashboard.plt.Figure, "savefig", fail_save)

    with pytest.raises(OSError):
        dashboard.write_dashboard([], "empty", path)

    assert path.read_bytes() == b"previous dashboard"
    assert not path.with_suffix(".tmp.png").exists()


def test_trigger_processes_new_staging_row(pg):
    uid = make_user(pg, "trigger_user")

    row = pg.execute(
        """
        INSERT INTO staging_records (user_id, record_type, raw_text, payload)
        VALUES (%s, 'MEAL', %s, %s::jsonb)
        RETURNING id
        """,
        (
            uid,
            "I ate 150 g of banana",
            '[{"food_id": 1, "quantity_g": 150}]'
        )
    ).fetchone()

    staging_id = row["id"]

    staging = pg.execute(
        "SELECT status FROM staging_records WHERE id = %s",
        (staging_id,)
    ).fetchone()

    entries = pg.execute(
        "SELECT * FROM integration_meals WHERE staging_id = %s",
        (staging_id,)
    ).fetchall()

    assert staging["status"] == "PROCESSED"
    assert len(entries) == 1
    assert entries[0]["food_id"] == 1


# ---- exercise reference data and staging (T16)
def test_exercise_items_are_loaded_and_reload_is_idempotent(pg):
    import csv
    with open(db.EXERCISE_CSV, newline="", encoding="utf-8") as file:
        expected = {int(r["exercise_id"]): r for r in csv.DictReader(file)}
    count = lambda: pg.execute("SELECT count(*) AS n FROM integration_exercise_items").fetchone()["n"]
    assert count() == len(expected) >= 30
    db.load_exercise_items(pg)
    assert count() == len(expected)
    row = pg.execute("SELECT met_value FROM integration_exercise_items WHERE exercise_id = 1").fetchone()
    assert Decimal(row["met_value"]) == Decimal(expected[1]["met_value"])


def test_reload_updates_a_changed_met_value(pg, tmp_path):
    changed = tmp_path / "exercise.csv"
    changed.write_text("exercise_id,exercise_name,met_value,source\n1,Test exercise,9.9,test\n", encoding="utf-8")
    db.load_exercise_items(pg, changed)
    row = pg.execute("SELECT exercise_name, met_value FROM integration_exercise_items WHERE exercise_id = 1").fetchone()
    assert row["exercise_name"] == "Test exercise" and Decimal(row["met_value"]) == Decimal("9.9")
    db.load_exercise_items(pg)  # restore the real data for the other tests


def test_exercise_staging_row_is_accepted_and_does_not_touch_meals(pg):
    uid = make_user(pg, "exercise_user")
    status, err, entries = db.save_exercise(pg, uid, "I ran 30 minutes", [{"exercise_id": 1, "duration_minutes": 30}])
    assert status == "PENDING" and entries == []     # processed by the exercise procedure in T17
    assert pg.execute("SELECT count(*) AS n FROM integration_meals WHERE user_id = %s", (uid,)).fetchone()["n"] == 0
    assert db.get_exercises(pg, uid) == []


def test_sex_can_be_saved_and_invalid_value_is_rejected(pg):
    uid = make_user(pg, "sex_user")
    db.update_profile(pg, uid, sex="female")
    assert db.get_profile(pg, uid)["sex"] == "female"
    with pytest.raises(Exception):
        db.update_profile(pg, uid, sex="other")
    pg.rollback()


def test_presentation_views_exist_and_aggregate_by_day(pg):
    uid = make_user(pg, "view_user")
    pg.execute(
        """INSERT INTO staging_records (user_id, record_type, payload, status) VALUES (%s, 'MEAL', '[]', 'PROCESSED')""",
        (uid,),
    )
    sid = pg.execute("SELECT max(id) AS i FROM staging_records").fetchone()["i"]
    food = pg.execute("SELECT food_id FROM integration_food_items LIMIT 1").fetchone()["food_id"]
    for kcal in (100, 50):
        pg.execute(
            """INSERT INTO integration_meals (user_id, staging_id, food_id, quantity_g, calories_kcal, protein_g,
                                         carbohydrates_g, fat_g, fibre_g, consumed_at)
               VALUES (%s, %s, %s, 100, %s, 1, 1, 1, 1, '2026-01-05 10:00+00')""",
            (uid, sid, food, kcal),
        )
    pg.execute(
        """INSERT INTO integration_exercises (user_id, staging_id, exercise_id, duration_minutes, weight_kg,
                                         calories_burned, performed_at)
           VALUES (%s, %s, 1, 30, 70, 200, '2026-01-05 18:00+00')""",
        (uid, sid),
    )
    pg.commit()
    row = pg.execute("SELECT * FROM presentation_daily_balance WHERE user_id = %s", (uid,)).fetchone()
    assert (row["calories_in"], row["calories_out"], row["net_calories"]) == (150, 200, -50)