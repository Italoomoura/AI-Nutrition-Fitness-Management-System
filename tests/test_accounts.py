
from unittest.mock import Mock

import pytest

import main
from database import db


def scripted(answers):
    iterator = iter(answers)
    return lambda prompt: next(iterator)


def test_empty_username(monkeypatch, capsys):
    conn = Mock()
    monkeypatch.setattr(main, "ask", lambda p: "")
    register = Mock()
    monkeypatch.setattr(db, "register_user", register)

    main.register(conn)

    register.assert_not_called()
    assert "3 to 50 characters" in capsys.readouterr().out


def test_short_password(monkeypatch, capsys):
    conn = Mock()
    monkeypatch.setattr(main, "ask", lambda p: "testuser")
    monkeypatch.setattr(
        main.getpass, "getpass", lambda p: "123"
    )

    register = Mock()
    monkeypatch.setattr(db, "register_user", register)

    main.register(conn)

    register.assert_not_called()
    assert "at least 8 characters" in capsys.readouterr().out


def test_empty_password(monkeypatch, capsys):
    conn = Mock()
    monkeypatch.setattr(main, "ask", lambda p: "testuser")
    monkeypatch.setattr(
        main.getpass, "getpass", lambda p: ""
    )

    register = Mock()
    monkeypatch.setattr(db, "register_user", register)

    main.register(conn)

    register.assert_not_called()
    assert "at least 8 characters" in capsys.readouterr().out


def test_wrong_password_blocks_session(monkeypatch, capsys):
    monkeypatch.setattr(main, "ask", lambda p: "testuser")
    monkeypatch.setattr(
        main.getpass, "getpass", lambda p: "wrong"
    )
    monkeypatch.setattr(
        db, "login_user", lambda *args: None
    )

    session = Mock()
    monkeypatch.setattr(main, "session", session)

    main.login(Mock())

    session.assert_not_called()
    assert "Invalid username or password" in capsys.readouterr().out


def test_invalid_profile_number(monkeypatch):
    monkeypatch.setattr(
        main, "ask", scripted(["abc", "-5", "25"])
    )

    assert main._number("Age", 10, 120, cast=int) == 25


def test_empty_profile_number_keeps_value(monkeypatch):
    monkeypatch.setattr(main, "ask", lambda p: "")

    assert main._number(
        "Age", 10, 120, current=30, cast=int
    ) == 30


def test_invalid_goal(monkeypatch, capsys):
    monkeypatch.setattr(main, "ask", lambda p: "abc")

    update = Mock()
    monkeypatch.setattr(db, "update_profile", update)

    main.set_goal(Mock(), 1)

    update.assert_not_called()
    assert "Invalid or empty selection" in capsys.readouterr().out


def test_logout_ends_session(monkeypatch, capsys):
    monkeypatch.setattr(db, "load_foods", lambda conn: [])
    monkeypatch.setattr(
        main, "ask", scripted(["/logout"])
    )

    main.session(Mock(), 1, "testuser")

    assert "Logged out." in capsys.readouterr().out


def test_logged_out_protected_commands(monkeypatch, capsys):
    conn = Mock()
    monkeypatch.setattr(db, "connect", lambda: conn)

    monkeypatch.setattr(
        main,
        "ask",
        scripted([
            "/profile",
            "/goal",
            "/history",
            "/dashboard",
            "abc",
            "",
            "3",
        ]),
    )

    profile = Mock()
    goal = Mock()
    history = Mock()
    dashboard = Mock()

    monkeypatch.setattr(main, "update_profile", profile)
    monkeypatch.setattr(main, "set_goal", goal)
    monkeypatch.setattr(main, "show_history", history)
    monkeypatch.setattr(main, "refresh_dashboard", dashboard)

    main.main()

    profile.assert_not_called()
    goal.assert_not_called()
    history.assert_not_called()
    dashboard.assert_not_called()

    output = capsys.readouterr().out
    assert output.count(
        "Please log in to access protected commands."
    ) == 4
    assert output.count("Invalid selection.") == 2
    conn.close.assert_called_once()


def test_password_uses_random_salt():
    password = "SamePassword123"

    first = db.hash_password(password)
    second = db.hash_password(password)

    assert first != second
    assert first.split("$")[0] != second.split("$")[0]
    assert password not in first
    assert password not in second
    assert db.verify_password(password, first)
    assert db.verify_password(password, second)
    assert not db.verify_password("wrong", first)
