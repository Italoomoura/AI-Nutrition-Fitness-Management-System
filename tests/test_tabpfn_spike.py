"""Tests of prediction/tabpfn_spike.py (T36). They need neither tabpfn nor torch nor a database nor the internet:
the real model is replaced by a small fake with the same two methods (fit, predict)."""
import ast
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from prediction import tabpfn_spike
from prediction.tabpfn_spike import (MAX_CPU_ROWS, TEST_ROWS, TabPFNUnavailable, format_report, hint_for, main,
                                     make_table, run_spike)

ROOT = Path(__file__).resolve().parent.parent


class FakeVersion:
    V3 = "v3"


class FakeRegressor:
    """Least squares on [x, x^2, 1]: enough to give a good R2 on the table of the spike."""
    created_with = None

    @classmethod
    def create_default_for_version(cls, version, device=None):
        cls.created_with = (version, device)
        return cls()

    def fit(self, X, y):
        self.fitted = np.hstack([X, X ** 2, np.ones((len(X), 1))])
        self.coef = np.linalg.lstsq(self.fitted, y, rcond=None)[0]
        return self

    def predict(self, X):
        return np.hstack([X, X ** 2, np.ones((len(X), 1))]) @ self.coef


def fake_importer():
    return FakeRegressor, FakeVersion


# ---- optional dependency: nothing imports tabpfn or torch at module level
def test_importing_the_module_does_not_import_tabpfn_or_torch():
    code = ("import sys; sys.path.insert(0, %r); import prediction.tabpfn_spike, prediction.goal_eta; "
            "bad = [m for m in ('tabpfn', 'torch') if m in sys.modules]; assert not bad, bad" % str(ROOT))
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_no_module_of_the_application_imports_tabpfn_or_torch_at_the_top_level():
    offenders = []
    for path in ROOT.rglob("*.py"):
        relative = path.relative_to(ROOT)
        if relative.parts[0] in ("tests", "venv", ".venv") or any(part.startswith(".") for part in relative.parts):
            continue
        for node in ast.parse(path.read_text(encoding="utf-8")).body:            # module level only
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            if any(name.split(".")[0] in ("tabpfn", "torch") for name in names):
                offenders.append(str(relative))
    assert offenders == []


def test_the_requirements_of_the_application_do_not_include_the_ml_packages():
    main_requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "tabpfn" not in main_requirements and "torch" not in main_requirements
    ml = (ROOT / "requirements-ml.txt").read_text(encoding="utf-8").lower()
    assert "tabpfn" in ml and "scikit-learn" in ml


def test_missing_tabpfn_gives_a_clear_message(monkeypatch):
    monkeypatch.setitem(sys.modules, "tabpfn", None)        # makes "import tabpfn" raise ImportError
    with pytest.raises(TabPFNUnavailable) as info:
        tabpfn_spike.import_tabpfn()
    assert "requirements-ml.txt" in str(info.value)


# ---- a run that works
def test_a_working_model_gives_an_ok_report():
    report = run_spike(rows=200, features=4, importer=fake_importer)
    assert report.ok and report.failed_step is None
    assert [s.name.split(" (")[0] for s in report.steps] == [
        "import tabpfn", "create TabPFN-3 regressor", "fit 1", "fit 2", f"predict {TEST_ROWS} rows"]
    assert FakeRegressor.created_with == ("v3", "cpu")                 # TabPFN-3 is chosen explicitly, on the CPU
    assert report.r2 > 0.95                                             # the fake model fits y = 2 x0 + x1^2 well
    text = format_report(report)
    assert "RESULT: OK" in text and "ms per row" in text and "R2 on the 50 test rows" in text
    assert "Operating system:" in text and "ModelVersion.V3" in text


def test_the_table_is_the_same_for_the_same_seed_and_has_the_right_shape():
    X1, y1, Xt1, yt1 = make_table(120, 3, seed=7)
    X2, y2, Xt2, yt2 = make_table(120, 3, seed=7)
    assert X1.shape == (120, 3) and Xt1.shape == (TEST_ROWS, 3) and len(y1) == 120 and len(yt1) == TEST_ROWS
    assert np.array_equal(X1, X2) and np.array_equal(yt1, yt2)
    assert not np.array_equal(X1, make_table(120, 3, seed=8)[0])
    assert not np.array_equal(Xt1, X1[:TEST_ROWS])                        # the test rows are new rows
    assert np.abs(y1 - (2 * X1[:, 0] + X1[:, 1] ** 2)).max() < 1          # y = 2 x0 + x1^2 + small noise


# ---- runs that fail: the report says where and why, and never raises
class Gated(Exception):
    pass


class GatedRegressor(FakeRegressor):
    def fit(self, X, y):
        raise Gated("HuggingFace authentication error. This model is gated and requires you to accept its terms.\nsecond line")


def test_a_license_error_is_reported_with_the_fix():
    report = run_spike(rows=100, importer=lambda: (GatedRegressor, FakeVersion))
    assert not report.ok and report.failed_step.startswith("fit 1")
    assert [s.ok for s in report.steps] == [True, True, False]            # it stops at the first error
    text = format_report(report)
    assert "RESULT: FAILED at 'fit 1" in text and "Gated" in text
    assert "second line" not in text                                        # only the first line of the error is shown
    assert "Accept the license" in text and "TABPFN_TOKEN" in text


def test_a_missing_package_stops_at_the_import_step(monkeypatch):
    monkeypatch.setitem(sys.modules, "tabpfn", None)
    report = run_spike(rows=100)
    assert not report.ok and report.failed_step == "import tabpfn" and len(report.steps) == 1
    assert "requirements-ml.txt" in format_report(report)


@pytest.mark.parametrize("message, expected", [
    ("cannot import name 'is_pandas_df' from 'sklearn.utils._dataframe'", "scikit-learn<1.10"),
    ("Running on CPU with more than 5000 samples is not allowed", "5000 training rows"),
    ("Tunnel connection failed: 403 Forbidden", "internet connection"),
    ("This model is gated and requires you to accept its terms", "Accept the license"),
])
def test_hints_for_the_errors_of_a_first_run(message, expected):
    assert expected in hint_for(RuntimeError(message))


def test_an_unknown_error_has_no_hint_but_is_still_reported():
    class Boom(FakeRegressor):
        def predict(self, X):
            raise ValueError("something else")
    report = run_spike(rows=100, importer=lambda: (Boom, FakeVersion))
    text = format_report(report)
    assert report.failed_step.startswith("predict") and "ValueError" in text and "Hint:" not in text


# ---- arguments and command line
@pytest.mark.parametrize("rows", [0, 9, MAX_CPU_ROWS + 1])
def test_rows_outside_the_cpu_limit_are_refused(rows):
    with pytest.raises(ValueError):
        run_spike(rows=rows, importer=fake_importer)


def test_the_cpu_limit_is_5000_and_the_largest_table_is_accepted():
    assert MAX_CPU_ROWS == 5000
    assert run_spike(rows=5000, features=3, importer=fake_importer).ok


def test_the_command_line_returns_1_and_prints_the_report_when_tabpfn_is_missing(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "tabpfn", None)
    assert main(["--rows", "100"]) == 1
    out = capsys.readouterr().out
    assert "TabPFN spike report" in out and "RESULT: FAILED" in out


def test_the_command_line_refuses_too_many_rows(capsys):
    with pytest.raises(SystemExit) as info:
        main(["--rows", "6000"])
    assert info.value.code == 2


def test_at_least_two_features_are_needed():
    with pytest.raises(ValueError):
        run_spike(rows=100, features=1, importer=fake_importer)


def test_the_download_size_is_the_growth_of_the_cache(monkeypatch):
    sizes = iter([1_000_000, 501_000_000])
    monkeypatch.setattr(tabpfn_spike, "cache_bytes", lambda: next(sizes))
    report = run_spike(rows=100, importer=fake_importer)
    assert report.download_mb == 500.0
    assert "about 500 MB" in format_report(report)
    sizes = iter([5_000_000, 1_000_000])                       # a cache that got smaller is never a negative download
    monkeypatch.setattr(tabpfn_spike, "cache_bytes", lambda: next(sizes))
    assert run_spike(rows=100, importer=fake_importer).download_mb == 0


def test_time_per_prediction_is_in_milliseconds_per_row():
    report = tabpfn_spike.Report(rows=100, features=5, steps=[tabpfn_spike.Step(f"predict {TEST_ROWS} rows", 0.5, True)], r2=0.9)
    assert "10.0 ms per row (50 rows in 0.50 s)" in format_report(report)


# ---- the license key on Windows (tabpfn 10.4.0 cannot wait for the browser login there: WinError 10038)
def _no_prompt(text):
    raise AssertionError("the key must not be asked here")


def test_other_systems_are_not_touched():
    env = {}
    assert tabpfn_spike.prepare_license("posix", env, "/nonexistent", True, _no_prompt) == "not needed"
    assert env == {}


@pytest.mark.parametrize("variable", ["TABPFN_TOKEN"])
def test_a_key_in_the_environment_is_enough(variable, tmp_path):
    env = {variable: "abc"}
    assert tabpfn_spike.prepare_license("nt", env, tmp_path, True, _no_prompt) == "has key"
    assert env == {variable: "abc"}


@pytest.mark.parametrize("relative", [(".cache", "tabpfn", "auth_token"), (".tabpfn", "token")])
def test_a_saved_key_file_is_enough(relative, tmp_path):
    path = tmp_path.joinpath(*relative)
    path.parent.mkdir(parents=True)
    path.write_text("saved-key\n")
    env = {}
    assert tabpfn_spike.prepare_license("nt", env, tmp_path, True, _no_prompt) == "has key"
    assert env == {}


def test_an_empty_key_file_or_variable_does_not_count(tmp_path):
    (tmp_path / ".tabpfn").mkdir()
    (tmp_path / ".tabpfn" / "token").write_text("  \n")
    assert not tabpfn_spike.has_saved_token({"TABPFN_TOKEN": "  "}, tmp_path)


def test_on_windows_the_key_is_asked_and_used_for_this_run(tmp_path, capsys):
    env, asked = {}, []
    result = tabpfn_spike.prepare_license("nt", env, tmp_path, True, lambda text: asked.append(text) or "  my-key \n")
    assert result == "asked" and env == {"TABPFN_TOKEN": "my-key"} and len(asked) == 1
    assert "https://ux.priorlabs.ai/account/licenses" in capsys.readouterr().out
    assert "TABPFN_NO_BROWSER" not in env


@pytest.mark.parametrize("answer", ["", "   "])
def test_without_a_key_the_browser_login_is_switched_off(answer, tmp_path):
    env = {}
    assert tabpfn_spike.prepare_license("nt", env, tmp_path, True, lambda text: answer) == "skipped"
    assert env == {"TABPFN_NO_BROWSER": "1"}


def test_without_a_terminal_nothing_is_asked(tmp_path):
    env = {}
    assert tabpfn_spike.prepare_license("nt", env, tmp_path, False, _no_prompt) == "skipped"
    assert env == {"TABPFN_NO_BROWSER": "1"}


def test_the_windows_socket_error_has_a_hint():
    hint = hint_for(OSError("[WinError 10038] An operation was attempted on something that is not a socket"))
    assert "TABPFN_TOKEN" in hint and "Windows" in hint


def test_the_command_line_asks_for_the_key_only_when_tabpfn_is_installed(monkeypatch):
    calls = []
    monkeypatch.setattr(tabpfn_spike, "run_spike", lambda *a: tabpfn_spike.Report(rows=100, features=5))
    monkeypatch.setitem(sys.modules, "tabpfn", None)                     # not importable: no question
    assert main(["--rows", "100"], license_step=lambda: calls.append(1)) == 0 and calls == []
    monkeypatch.delitem(sys.modules, "tabpfn")
    import importlib.util as util
    monkeypatch.setattr(util, "find_spec", lambda name: object())          # importable: the step runs once, before the fit
    assert main(["--rows", "100"], license_step=lambda: calls.append(1)) == 0 and calls == [1]


# ---- the size of the download (on Windows tabpfn keeps the weights under %APPDATA%, not in ~/.cache)
def test_the_folder_of_tabpfn_is_part_of_the_download_size(monkeypatch, tmp_path):
    import types
    weights = tmp_path / "weights"
    weights.mkdir()
    fake_package, fake_loading = types.ModuleType("tabpfn"), types.ModuleType("tabpfn.model_loading")
    fake_loading.get_cache_dir = lambda: weights
    monkeypatch.setitem(sys.modules, "tabpfn", fake_package)
    monkeypatch.setitem(sys.modules, "tabpfn.model_loading", fake_loading)
    assert tabpfn_spike.weights_folder() == weights
    before = tabpfn_spike.cache_bytes()
    (weights / "model.ckpt").write_bytes(b"x" * 1000)
    assert tabpfn_spike.cache_bytes() - before == 1000


def test_without_tabpfn_there_is_no_folder_of_tabpfn(monkeypatch):
    monkeypatch.setitem(sys.modules, "tabpfn", None)
    monkeypatch.setitem(sys.modules, "tabpfn.model_loading", None)      # also when it was imported before
    assert tabpfn_spike.weights_folder() is None


def test_no_download_size_when_the_import_fails(monkeypatch):
    monkeypatch.setattr(tabpfn_spike, "cache_bytes", lambda: pytest.fail("the cache must not be measured"))
    monkeypatch.setitem(sys.modules, "tabpfn", None)
    report = run_spike(rows=100)
    assert report.download_mb is None and "Downloaded" not in format_report(report)
