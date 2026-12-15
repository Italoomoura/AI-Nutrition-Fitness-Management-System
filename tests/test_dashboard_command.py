import uuid

import pytest

import main
from analytics import dashboard
from database import db


def new_user(pg):
    name = f"dash_{uuid.uuid4().hex[:8]}"
    return db.register_user(pg, name, "password123"), name


def add_meal(pg, uid, days_ago, kcal, food_id=1):
    """A processed meal `days_ago` days before now (midday, so the Berlin day is the same)."""
    sid = pg.execute(
        """INSERT INTO staging_records (user_id, record_type, raw_text, payload, status)
           VALUES (%s, 'MEAL', 'test', '[]', 'PROCESSED') RETURNING id""", (uid,)).fetchone()["id"]
    pg.execute(
        """INSERT INTO integration_meals (user_id, staging_id, food_id, quantity_g, calories_kcal, protein_g,
                                          carbohydrates_g, fat_g, fibre_g, consumed_at)
           VALUES (%s, %s, %s, 100, %s, 1, 2, 3, 4,
                   date_trunc('day', now() AT TIME ZONE 'Europe/Berlin') AT TIME ZONE 'Europe/Berlin'
                   - make_interval(days => %s) + interval '12 hours')""",
        (uid, sid, food_id, kcal, days_ago))
    pg.commit()


def run(pg, monkeypatch, tmp_path, uid, name, commands):
    monkeypatch.setattr(dashboard.config, "OUTPUT_DIR", tmp_path)
    out, it = [], iter(commands + ["/logout"])
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    monkeypatch.setattr(main, "ask", lambda p: next(it))
    main.session(pg, uid, name)
    return out


def facts_of(out, label):
    start = out.index(f"Key facts ({label}):")
    return out[start + 1:start + 5]


def test_default_is_7_days_and_30_and_all_give_different_results(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    add_meal(pg, uid, 0, 400)
    add_meal(pg, uid, 3, 600)
    add_meal(pg, uid, 20, 1000)
    out = run(pg, monkeypatch, tmp_path, uid, name, ["/dashboard", "/dashboard 7", "/dashboard 30", "/dashboard all"])

    assert out.count(f"Dashboard updated (Last 7 days): {tmp_path / f'dashboard_{name}.png'}") == 2
    assert "Dashboard updated (Last 30 days): " + str(tmp_path / f"dashboard_{name}.png") in out
    assert any(line.startswith("Dashboard updated (All time)") for line in out)

    seven, thirty, everything = facts_of(out, "Last 7 days"), facts_of(out, "Last 30 days"), facts_of(out, "All time")
    assert "  - Average: 500.0 kcal per logged day" in seven
    assert "  - Days logged: 2 of 7" in seven
    assert "  - Average: 666.7 kcal per logged day" in thirty
    assert "  - Days logged: 3 of 30" in thirty
    assert "  - Days logged: 3 of 21" in everything
    assert seven != thirty != everything
    assert (tmp_path / f"dashboard_{name}.png").exists()


def test_a_period_without_data_prints_a_friendly_message_and_still_writes_the_image(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    add_meal(pg, uid, 20, 800)
    out = run(pg, monkeypatch, tmp_path, uid, name, ["/dashboard 7", "/dashboard 30"])
    assert "No meals recorded in the last 7 days. Try /dashboard 30 or /dashboard all." in out
    assert not any(line.startswith("Key facts (Last 7 days)") for line in out)
    assert "Key facts (Last 30 days):" in out
    assert (tmp_path / f"dashboard_{name}.png").exists()


def test_a_user_without_meals_gets_a_friendly_message(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    out = run(pg, monkeypatch, tmp_path, uid, name, ["/dashboard all"])
    assert "No meals recorded yet. Log your first meal to see your nutrition overview." in out


@pytest.mark.parametrize("command", ["/dashboard 14", "/dashboard abc", "/dashboard 7 30", "/dashboard -1"])
def test_an_invalid_period_shows_the_usage_and_writes_nothing(pg, monkeypatch, tmp_path, command):
    uid, name = new_user(pg)
    add_meal(pg, uid, 0, 400)
    out = run(pg, monkeypatch, tmp_path, uid, name, [command])
    assert "Use /dashboard 7, /dashboard 30 or /dashboard all." in out
    assert not any(line.startswith("Dashboard updated") for line in out)
    assert not (tmp_path / f"dashboard_{name}.png").exists()


def test_the_command_is_case_insensitive_and_similar_words_stay_unknown(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    add_meal(pg, uid, 0, 400)
    out = run(pg, monkeypatch, tmp_path, uid, name, ["/DASHBOARD ALL", "/dashboardx"])
    assert any(line.startswith("Dashboard updated (All time)") for line in out)
    assert "Unknown command. Type /help." in out


def test_help_lists_the_periods():
    assert "/dashboard 7" in main.HELP and "/dashboard 30" in main.HELP and "/dashboard all" in main.HELP


def test_the_automatic_refresh_after_saving_does_not_print_the_facts(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    add_meal(pg, uid, 0, 400)
    monkeypatch.setattr(dashboard.config, "OUTPUT_DIR", tmp_path)
    out = []
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    main.refresh_dashboard(pg, uid, name)
    assert out == [f"Dashboard updated (Last 7 days): {tmp_path / f'dashboard_{name}.png'}"]
