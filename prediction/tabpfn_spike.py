"""TabPFN spike (T36): does TabPFN-3 install and run on this machine?

Run it (after the install steps of docs/tabpfn_notes.md):

    python -m prediction.tabpfn_spike

It fits a TabPFNRegressor (TabPFN-3, chosen explicitly, on the CPU) on a small random table, predicts 50 rows and prints a report:
the operating system, the versions, the time and the result of every step, the size of the downloaded weights and, if something
fails, the error with a hint for the fix. Copy the whole report into the comment of the T36 card (one per operating system).

tabpfn and torch are OPTIONAL (requirements-ml.txt). They are imported only inside functions of this module (import_tabpfn()
and weights_folder()), never when this module is imported, so the rest of the application runs without them. The later
forecast module (T37) must do the same.
"""
import argparse
import getpass
import importlib.util
import os
import platform
import sys
import time
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Optional

import numpy as np

MAX_CPU_ROWS = 5000                 # TabPFN-3 on the CPU refuses more training rows (TABPFN_ALLOW_CPU_LARGE_DATASET overrides it)
TEST_ROWS = 50
INSTALL_HELP = ("Install the optional packages: first the CPU build of PyTorch, then "
                "'python -m pip install -r requirements-ml.txt' (see docs/tabpfn_notes.md).")


TOKEN_STEPS = """
TabPFN needs your API key once (the browser login of tabpfn 10.4.0 does not work on Windows):
  1. Open https://ux.priorlabs.ai/account in a browser (log in or register if needed)
  2. Accept the license at https://ux.priorlabs.ai/account/licenses
  3. Copy your API key and paste it below (the text is hidden while you type; Enter alone skips this step)
The key is checked by the library and saved in your home folder (~/.cache/tabpfn/auth_token), so it is asked only once.
"""


class TabPFNUnavailable(RuntimeError):
    """tabpfn (or something it needs) cannot be imported on this machine."""


def import_tabpfn():
    """Import TabPFN on demand. Returns (TabPFNRegressor, ModelVersion). The only place where tabpfn is imported."""
    try:
        from tabpfn import TabPFNRegressor
        from tabpfn.constants import ModelVersion
    except ImportError as exc:
        raise TabPFNUnavailable(f"TabPFN could not be imported ({exc}). {INSTALL_HELP}") from exc
    return TabPFNRegressor, ModelVersion


@dataclass
class Step:
    name: str
    seconds: float
    ok: bool
    detail: str = ""


@dataclass
class Report:
    steps: list = field(default_factory=list)
    rows: int = 0
    features: int = 0
    device: str = "cpu"
    download_mb: Optional[float] = None
    r2: Optional[float] = None
    error: Optional[Exception] = None

    @property
    def ok(self):
        return self.error is None

    @property
    def failed_step(self):
        return next((s.name for s in self.steps if not s.ok), None)


def has_saved_token(environ=None, home=None):
    """True if TabPFN will find a license key without asking: TABPFN_TOKEN, or one of the files the library reads."""
    environ = os.environ if environ is None else environ
    home = Path.home() if home is None else Path(home)
    if (environ.get("TABPFN_TOKEN") or "").strip():
        return True
    for path in (home / ".cache" / "tabpfn" / "auth_token", home / ".tabpfn" / "token"):
        try:
            if path.is_file() and path.read_text().strip():
                return True
        except OSError:
            pass
    return False


def prepare_license(system_name=None, environ=None, home=None, is_tty=None, prompt=getpass.getpass):
    """Windows only: ask for the license key before the first fit and put it in TABPFN_TOKEN for this run.

    tabpfn 10.4.0 waits for the browser login with select() on the keyboard, which fails on Windows
    (OSError WinError 10038), so on Windows the key is pasted by hand. Nothing happens on the other systems,
    or when a key is already saved. Without a key the browser login is switched off, so the library stops with a clear
    message instead of the socket error. Returns "asked", "skipped", "has key" or "not needed".
    """
    system_name = os.name if system_name is None else system_name
    environ = os.environ if environ is None else environ
    if system_name != "nt":
        return "not needed"
    if has_saved_token(environ, home):
        return "has key"
    if (sys.stdin.isatty() if is_tty is None else is_tty):
        print(TOKEN_STEPS)
        key = (prompt("API key: ") or "").strip()
        if key:
            environ["TABPFN_TOKEN"] = key
            return "asked"
    environ["TABPFN_NO_BROWSER"] = "1"
    return "skipped"


def hint_for(error):
    """A short fix for the errors seen on a first run (empty text when there is no known fix)."""
    text = f"{type(error).__name__} {error}".lower()
    if "10038" in text:
        return ("tabpfn 10.4.0 cannot wait for the browser login on Windows. Paste your API key instead: "
                "run the command again and paste it when asked, or set it with: $env:TABPFN_TOKEN=\"<your key>\" "
                "(key from https://ux.priorlabs.ai/account, after accepting the license at /account/licenses).")
    if "gated" in text or "license" in text or "authenticat" in text or "token" in text:
        return ("Accept the license: run it again and log in in the browser window, or accept the terms at "
                "https://huggingface.co/Prior-Labs/tabpfn_3 and set TABPFN_TOKEN or HF_TOKEN (headless machines).")
    if "is_pandas_df" in text or "sklearn" in text or "scikit-learn" in text:
        return "Install a scikit-learn below 1.10: python -m pip install \"scikit-learn<1.10\" (it is pinned in requirements-ml.txt)."
    if "samples" in text and "cpu" in text:
        return (f"On the CPU TabPFN-3 accepts at most {MAX_CPU_ROWS} training rows. Use fewer rows "
                "(TABPFN_ALLOW_CPU_LARGE_DATASET=1 removes the limit, but it is slow).")
    if "403" in text or "connection" in text or "timed out" in text or "huggingface.co" in text or "resolve" in text:
        return "The model weights come from huggingface.co. Check the internet connection, proxy or firewall of this machine."
    if isinstance(error, TabPFNUnavailable) or isinstance(error, ImportError):
        return INSTALL_HELP
    return ""


def _folder_size(path):
    total = 0
    try:
        for item in Path(path).rglob("*"):
            try:
                if item.is_file():
                    total += item.stat().st_size
            except OSError:
                pass
    except OSError:
        pass
    return total


def weights_folder():
    """The folder where tabpfn keeps the weights (Windows: under %APPDATA%), or None if tabpfn cannot be imported."""
    try:
        from tabpfn.model_loading import get_cache_dir
        return Path(get_cache_dir())
    except Exception:                       # not installed, or another version of the library: just do not count this folder
        return None


def cache_bytes():
    """Best-effort size of the places where the weights can be stored: the folder of tabpfn, the Hugging Face cache, ~/.cache/tabpfn."""
    hf_home = Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface")
    folders = {hf_home, Path.home() / ".cache" / "tabpfn"}
    own = weights_folder()
    if own is not None:
        folders.add(own)
    return sum(_folder_size(folder) for folder in folders)


def _version(package):
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "not installed"


def make_table(rows, features, seed):
    """A small random regression table: y = 2 x0 + x1^2 + noise. The last TEST_ROWS rows are for the prediction."""
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(rows + TEST_ROWS, features))
    y = 2 * X[:, 0] + X[:, 1] ** 2 + rng.normal(0, 0.1, rows + TEST_ROWS)
    return X[:rows], y[:rows], X[rows:], y[rows:]


def run_spike(rows=300, features=5, seed=0, device="cpu", importer=import_tabpfn):
    """Run the steps and return a Report. Never raises: the first error stops the run and is kept in report.error."""
    if features < 2:
        raise ValueError("features must be at least 2")
    if rows < 10 or (device == "cpu" and rows > MAX_CPU_ROWS):
        raise ValueError(f"rows must be between 10 and {MAX_CPU_ROWS} on the CPU")
    report = Report(rows=rows, features=features, device=device)
    X, y, X_test, y_test = make_table(rows, features, seed)
    state = {}

    def step(name, action, detail=""):
        started = time.perf_counter()
        try:
            action()
        except Exception as exc:                  # a spike must report every kind of failure, not crash
            first_line = (str(exc).strip().splitlines() or [""])[0][:200]
            report.steps.append(Step(name, time.perf_counter() - started, False, f"{type(exc).__name__}: {first_line}"))
            report.error = exc
            return False
        report.steps.append(Step(name, time.perf_counter() - started, True, detail))
        return True

    def do_import():
        state["cls"], state["version"] = importer()
        state["before"] = cache_bytes()         # after the import, so that the folder of tabpfn is known

    def do_create():
        state["model"] = state["cls"].create_default_for_version(state["version"].V3, device=device)

    def do_predict():
        state["pred"] = np.asarray(state["model"].predict(X_test), dtype=float)

    ok = (step("import tabpfn", do_import)
          and step("create TabPFN-3 regressor", do_create)
          and step("fit 1 (downloads the weights and asks for the license on the first run)",
                   lambda: state["model"].fit(X, y))
          and step("fit 2 (weights already on disk)", lambda: state["model"].fit(X, y))
          and step(f"predict {TEST_ROWS} rows", do_predict))
    if ok:
        residual = ((state["pred"] - y_test) ** 2).sum()
        total = ((y_test - y_test.mean()) ** 2).sum()
        report.r2 = float(1 - residual / total)
    if "before" in state:
        report.download_mb = max(cache_bytes() - state["before"], 0) / 1e6
    return report


def format_report(report):
    lines = [
        "TabPFN spike report (T36)",
        f"Operating system: {platform.platform()} ({platform.machine()})",
        f"Python: {platform.python_version()} | torch: {_version('torch')} | tabpfn: {_version('tabpfn')} | "
        f"scikit-learn: {_version('scikit-learn')}",
        f"Table: {report.rows} training rows x {report.features} features, device {report.device}, model TabPFN-3 (ModelVersion.V3)",
        "",
    ]
    for item in report.steps:
        lines.append(f"{'ok  ' if item.ok else 'FAIL'}  {item.seconds:7.1f} s  {item.name}" + (f"  -> {item.detail}" if item.detail else ""))
    predict = next((s for s in report.steps if s.name.startswith("predict") and s.ok), None)
    lines.append("")
    if predict:
        lines.append(f"Time per prediction: {predict.seconds / TEST_ROWS * 1000:.1f} ms per row ({TEST_ROWS} rows in {predict.seconds:.2f} s)")
    if report.r2 is not None:
        lines.append(f"R2 on the {TEST_ROWS} test rows: {report.r2:.3f}")
    if report.download_mb is not None:
        lines.append(f"Downloaded during this run: about {report.download_mb:.0f} MB (0 if the weights were already on disk)")
    if report.ok:
        lines.append("RESULT: OK - TabPFN-3 installs and runs on this machine")
    else:
        lines.append(f"RESULT: FAILED at '{report.failed_step}': {type(report.error).__name__}")
        message = str(report.error).strip().splitlines()
        if message:
            lines.append(f"Error: {message[0][:300]}")
        hint = hint_for(report.error)
        if hint:
            lines.append(f"Hint: {hint}")
    return "\n".join(lines)


def main(argv=None, license_step=prepare_license):
    parser = argparse.ArgumentParser(description="Check that TabPFN-3 installs and runs (T36).")
    parser.add_argument("--rows", type=int, default=300, help=f"training rows (10 to {MAX_CPU_ROWS} on the CPU)")
    parser.add_argument("--features", type=int, default=5)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--device", default="cpu", help="cpu (default) or auto, cuda, mps")
    args = parser.parse_args(argv)
    if args.rows < 10 or (args.device == "cpu" and args.rows > MAX_CPU_ROWS) or args.features < 2:
        parser.error(f"rows must be between 10 and {MAX_CPU_ROWS} on the CPU, and features at least 2")
    if importlib.util.find_spec("tabpfn") is not None:          # asking for a key is useless if tabpfn is missing
        license_step()
    report = run_spike(args.rows, args.features, args.seed, args.device)
    print(format_report(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
