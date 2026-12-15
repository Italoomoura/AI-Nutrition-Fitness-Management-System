# TabPFN notes (T36 spike)

TabPFN is a pre-trained model for tables. For the goal forecast (T37) we want to try it against the plain formula of T35
(`prediction/goal_eta.py`). This page records what was tested, the license, the first-run steps and the decision.

**Decision: GO** (Windows 11, run of 15 December 2026; see "Decision" at the end). TabPFN-3 installs, downloads its weights (233 MB), fits
300 rows in a fraction of a second and predicts 50 rows in about 2 seconds on a laptop CPU, with R2 = 0.999 on a random test table.
The Linux test is partial (the cloud sandbox cannot reach the model server) and no second system was tested. The application never
depends on TabPFN: if it is missing, T37 falls back to the plain formula of T35.

## Which model

* The card asks for **TabPFN-3**, chosen explicitly: `TabPFNRegressor.create_default_for_version(ModelVersion.V3)`.
* Since tabpfn 9.0.0 (September 2026) the default of `TabPFNRegressor()` is TabPFN-3.5, and TabPFN-3 stays available through
  `create_default_for_version`. So **never call `TabPFNRegressor()` without a version**: it would download other weights and ask for another license.
  `ModelVersion.V3_5_FAST` is the smaller, faster variant, if V3 turns out to be too slow.
* Code: `pip install tabpfn` (tested with tabpfn 10.4.0, torch 2.15.0, Python 3.13; it needs Python 3.10 or newer and PyTorch 2.5 or newer).

## License (read this before using it)

* The **code** of the `tabpfn` package is Apache 2.0 (from version 9.0.0).
* The **weights of TabPFN-3 (and 2.5, 2.6, 3.5) are released under non-commercial licenses.** The license allows research, academic use,
  testing, evaluation and internal benchmarking. It does not allow commercial or production use. For that, Prior Labs sells a commercial license.
* This project is a university course project (Fundamentals of Database Technologies), so using the weights is fine here. Do not
  put the weights or the forecast into anything commercial. The full text is on the Hugging Face page of the model; this note is not legal advice.
* Everyone who runs the model has to accept the license once, on their own account.
* Our data is synthetic, and every forecast is labelled "general estimate, not medical advice".

Sources: the README and the CHANGELOG of https://github.com/PriorLabs/TabPFN, the technical reports of TabPFN-3 and TabPFN-3.5 (arXiv),
and the model page https://huggingface.co/Prior-Labs/tabpfn_3.

## Install (any operating system)

TabPFN needs PyTorch. Install the **CPU build first**, so that pip does not pick a big GPU build:

```powershell
# Windows PowerShell, inside the project virtual environment (.\venv\Scripts\Activate.ps1)
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-ml.txt
```

```bash
# macOS / Linux
python3 -m pip install torch --index-url https://download.pytorch.org/whl/cpu      # on macOS the normal "pip install torch" is also fine
python3 -m pip install -r requirements-ml.txt
```

`requirements-ml.txt` is optional and separate from `requirements.txt`: the application, the terminal program and the tests run without it.
It pins `scikit-learn<1.10` (see "Problems found").

## First run (accepting the license)

1. Run `python -m prediction.tabpfn_spike`. It builds a random table of 300 rows, fits TabPFN-3 and predicts 50 rows.
2. The weights are downloaded on the first fit (internet needed, once), and the license has to be accepted with a Prior Labs key:
   * **Windows:** the script asks for the key. Get it first: open https://ux.priorlabs.ai/account (log in or register), accept the license at
     https://ux.priorlabs.ai/account/licenses, copy your API key, and paste it when the script asks (the text is hidden; do not share the key
     and never commit it). The library checks the key and saves it in `~/.cache/tabpfn/auth_token`, so the question does not come back.
     Without the script, the same thing is `$env:TABPFN_TOKEN="<your key>"` in PowerShell.
   * **macOS / Linux with a screen:** a browser window opens, log in and accept the license. The key is saved the same way.
   * **A machine without a browser:** set `TABPFN_TOKEN` (key from the page above). `TABPFN_NO_BROWSER=1` turns the browser window off.
3. Run the command again. Now the weights are on disk, and the report shows the real time of a fit and of a prediction.
4. Copy the whole report into the comment of the T36 card, one comment per operating system.

The browser login of tabpfn 10.4.0 **does not work on Windows**: the library waits for the browser with `select()` on the keyboard, and Windows
only allows that on sockets, so the run stops with `OSError: [WinError 10038]` (found in T36, see "Problems found"). That is why the key is pasted by hand there.

Before the presentation, run it once on the laptop that will be used, with internet, so the weights are already on disk.

## Limits

* On the **CPU** TabPFN-3 accepts at most **5000 training rows** (older versions 1000). More rows give an error, unless
  `TABPFN_ALLOW_CPU_LARGE_DATASET=1` is set (then it can be very slow). Checked in `tabpfn/inference_config.py` of version 10.4.0.
  A forecast for one user would use about 180 rows (one per day), so this is not a problem; training on all 1000 users x 180 days (180,000 rows) would need sampling.
* The weights are downloaded once and stay on disk.

## Results per operating system

| | Linux (cloud sandbox) | Windows | Second system |
|---|---|---|---|
| Machine | 2 CPU cores, no GPU, Python 3.13.18 | Windows 11 (10.0.26300), AMD64, Python 3.13.14 | to fill in |
| Install time | `pip install tabpfn` 71 s | PyTorch CPU 146 s + `requirements-ml.txt` 56 s = 202 s | to fill in |
| Install size | **5.6 GB** of the virtual environment: the Linux PyPI build of PyTorch 2.15.0 brings the CUDA 13 libraries. The CPU index (`download.pytorch.org`) is blocked in the sandbox, so the CPU build could not be tried | **+0.81 GB** (virtual environment 0.45 GB -> 1.26 GB) with `torch 2.15.0+cpu` | to fill in |
| Import | works after pinning scikit-learn (see below), 3 s | works, 3.5 to 5.7 s (tabpfn 10.4.0, scikit-learn 1.9.1) | to fill in |
| `ModelVersion.V3` and `create_default_for_version` | exist and are accepted (with `device="cpu"`) | the same (the step `create TabPFN-3 regressor` is ok) | to fill in |
| Weights download size | not measured: `huggingface.co` is blocked in the sandbox | **233 MB** (220 MB checkpoint + a small config; from the download bar) | to fill in |
| Time of a fit and of a prediction (300 rows x 5 features, CPU) | not measured (no weights) | first fit 20.7 s (includes the download); later fits 0.1 to 0.3 s; predict 50 rows 3.8 s on the first run and 2.1 s on the second (43 ms per row); R2 0.999 | to fill in |
| Result | **partial**: install and import OK, first fit stopped at the license step | **OK** (`RESULT: OK`, twice). The browser login failed with `WinError 10038`; with the key pasted by hand everything ran | to fill in |

## Problems found and their fix

| Problem | Where | Fix |
|---|---|---|
| `ImportError: cannot import name 'is_pandas_df' from 'sklearn.utils._dataframe'` when importing tabpfn 10.4.0 with scikit-learn 1.10.0 | Linux, a clean `pip install tabpfn` | `python -m pip install "scikit-learn<1.10"` (pinned in `requirements-ml.txt`; with 1.9.1 the import works) |
| `TabPFNHuggingFaceGatedRepoError ... This model is gated and requires you to accept its terms` at the first `fit` | Linux, no login | Accept the license (see "First run") |
| `pip install torch` on Linux downloads about 5 GB of CUDA libraries | Linux | Install the CPU build first (`--index-url https://download.pytorch.org/whl/cpu`) |
| `OSError: [WinError 10038] An operation was attempted on something that is not a socket` at the first `fit` (the terminal shows "API key (or press Enter to keep waiting)" and stops at once) | Windows 11, tabpfn 10.4.0, twice | Bug of the library: `browser_auth._poll_for_token` calls `select.select([sys.stdin], ...)`, which Windows does not allow. Paste the API key by hand: the script asks for it (`prepare_license`), or `$env:TABPFN_TOKEN="<key>"`. Worth reporting to Prior Labs |
| `Warning: You are sending unauthenticated requests to the HF Hub. Please set a HF_TOKEN ...` during the download | Windows | Only a warning: the weights are downloaded anyway. Ignore it |
| `403 Forbidden` for `download.pytorch.org` and `huggingface.co` | the cloud sandbox only (its proxy allows only some hosts) | Not a problem on a normal computer; check the proxy or firewall if it happens there |

## Decision

**GO** if, on Windows (the main machine) and on one more operating system if the team has one, `python -m prediction.tabpfn_spike`
ends with `RESULT: OK`, a fit takes less than a minute and a prediction less than a few seconds on the CPU, and the people who run the
demo have accepted the license.

**NO-GO** otherwise (cannot install, license cannot be accepted, too slow, no internet at the presentation). Then T37 becomes an
offline analysis (the forecast is computed on one machine and saved as a table or image) and the application uses only the formula of T35.

**Result: GO.** On Windows 11 the report ends with `RESULT: OK` in both runs: first fit 20.7 s including the 233 MB download, later fits
under 0.5 s, 50 predictions in 2.1 to 3.8 s. Conditions that stay open: (1) the license key has to be pasted by hand on Windows (browser
login bug of tabpfn 10.4.0); (2) the laptop used for the demo needs the weights on disk before the presentation (run the spike once
there, with internet); (3) no second operating system was tested, so T37 must keep working when TabPFN is missing (formula of T35 only).

The code keeps TabPFN optional either way: it is imported only inside `prediction.tabpfn_spike.import_tabpfn()` and, later,
inside the forecast module (`tests/test_tabpfn_spike.py` checks that no module imports `tabpfn` or `torch` at the top level).
