"""Settings from environment variables (or an untracked .env file). Never commit real keys."""
import os
from pathlib import Path
from zoneinfo import ZoneInfo


def _load_env_file():
    env = Path(__file__).parent / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5432/nutrition")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", Path(__file__).parent / "output"))

# One time zone for the days of the application (the PNG dashboard, the web page, /compare, /heartrate). The presentation_* views
# in database/schema.sql write Europe/Berlin in SQL: change both together if you ever change this value.
TIMEZONE = os.environ.get("TIMEZONE", "Europe/Berlin")
try:
    ZoneInfo(TIMEZONE)
except Exception as error:                          # a wrong name must stop the program with a clear message
    raise ValueError(f"TIMEZONE={TIMEZONE!r} is not a valid time zone name (example: Europe/Berlin).") from error

# NUTRIFIT_DEBUG=1 shows the full error on the web page (development). Without it the page shows a short message and the log has the details.
DEBUG = os.environ.get("NUTRIFIT_DEBUG", "").strip().lower() in ("1", "true", "yes")
