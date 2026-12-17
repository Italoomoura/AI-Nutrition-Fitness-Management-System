"""Heart-rate analytics on the time-series table integration_heart_rate_readings (T40).

Plain functions, no framework:
* daily_summary      average, resting average and highest BPM per day (time_bucket('1 day', ts) when TimescaleDB is installed,
                     the same days with date_trunc otherwise);
* session_summaries  average and highest BPM of every exercise session, and the time spent in each heart-rate zone;
* build_report / format_report / run_command   the 7-day summary of the /heartrate terminal command;
* heart_rate_figure / write_chart              the chart for the PNG dashboard or for Streamlit (st.pyplot(heart_rate_figure(...))).

Definitions (all of them are approximations, shown as such to the user):
* A day is a calendar day in Europe/Berlin, like the rest of the application.
* Resting average: the average of the readings whose context is 'rest' (the readings taken while no exercise session was running).
* Maximum heart rate = 220 - age. This is only a rough approximation: the real value differs a lot between people.
  Zones are percentages of it: below 50% (no zone), zone 1 50-60%, zone 2 60-70%, zone 3 70-80%, zone 4 80-90%, zone 5 from 90%.
  A lower limit belongs to the zone above it (60% is zone 2).
* Time in a zone: every reading counts until the next reading of the same session (the last one until the end of the session),
  at most 5 minutes, so a gap in the data is not counted as time spent at the last value.
Every result is a general estimate, not medical advice.
"""
import argparse
import statistics
import time
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd

import config
from analytics import stats

TABLE = "integration_heart_rate_readings"
TIME_ZONE = config.TIMEZONE            # Europe/Berlin by default
PERIOD_DAYS = 7
MAX_GAP_MINUTES = 5                    # one reading never counts for more than this
LABEL = "general estimate, not medical advice"
NO_DATA_MESSAGE = ("You have no heart-rate data in the last 7 days. Heart-rate readings come from a sensor or from the demo data "
                   "(python -m synthetic.generate); there is nothing to show yet.")
APPROXIMATION = "Zones are percentages of 220 - age, a rough approximation"

# (name, lower limit in percent of the maximum). The list starts with the readings below zone 1.
ZONES = (("Below zone 1 (under 50%)", 0), ("Zone 1 very light (50-60%)", 50), ("Zone 2 light (60-70%)", 60),
         ("Zone 3 moderate (70-80%)", 70), ("Zone 4 hard (80-90%)", 80), ("Zone 5 maximum (90% and more)", 90))

NAVY, TEAL, BLUE, ORANGE, RED = "#142C46", "#008C95", "#367BC3", "#E58A32", "#C0392B"
BACKGROUND, WHITE, GRID, MUTED = "#F5F7FA", "#FFFFFF", "#E5EBF0", "#64748B"


# ---------------------------------------------------------------- zones (pure functions, no database)
def max_heart_rate(age):
    """220 - age (a rough approximation), or None when the age is missing or not a sensible number (1 to 120)."""
    if isinstance(age, (bool, str)) or age is None:
        return None
    try:
        years = float(age)
    except (TypeError, ValueError):
        return None
    if not 1 <= years <= 120:
        return None
    return 220 - years


def zone_index(bpm, max_hr):
    """0 = below zone 1, 1 to 5 = the zones. A lower limit belongs to the zone above (exactly 60% is zone 2)."""
    index = 0
    for number, (_, low_percent) in enumerate(ZONES):
        if bpm * 100 >= max_hr * low_percent:
            index = number
    return index


def time_in_zones(readings, end, max_hr):
    """Minutes spent in each zone. readings: [(ts, bpm)] sorted by ts; end: when the session ended.

    Each reading counts until the next one (the last until `end`), at most MAX_GAP_MINUTES. Returns a list of
    minutes in the order of ZONES."""
    minutes = [0.0] * len(ZONES)
    cap = MAX_GAP_MINUTES * 60
    for position, (ts, bpm) in enumerate(readings):
        following = readings[position + 1][0] if position + 1 < len(readings) else end
        seconds = max(0.0, min((following - ts).total_seconds(), cap))
        minutes[zone_index(bpm, max_hr)] += seconds / 60
    return minutes


def session_numbers(readings):
    """(number of readings, average, highest) of one session; None for average and highest without readings."""
    if not readings:
        return 0, None, None
    values = [bpm for _, bpm in readings]
    return len(values), sum(values) / len(values), max(values)


# ---------------------------------------------------------------- queries
def has_timescaledb(conn):
    """True when the TimescaleDB extension is installed in this database (time_bucket then exists)."""
    return conn.execute("SELECT 1 FROM pg_extension WHERE extname = 'timescaledb'").fetchone() is not None


def _day_expression(use_time_bucket):
    """The calendar day in Berlin. Both give the same days; time_bucket is the TimescaleDB way to cut a time series."""
    if use_time_bucket:
        return f"(time_bucket(INTERVAL '1 day', ts, '{TIME_ZONE}') AT TIME ZONE '{TIME_ZONE}')::date"
    return f"(ts AT TIME ZONE '{TIME_ZONE}')::date"


def daily_sql(use_time_bucket, table=TABLE):
    """The daily query (the table name is a constant of this module or of the EXPLAIN comparison, never user input)."""
    return f"""
SELECT {_day_expression(use_time_bucket)} AS day,
       AVG(bpm)::float8 AS avg_bpm,
       (AVG(bpm) FILTER (WHERE context = 'rest'))::float8 AS resting_bpm,
       MAX(bpm) AS max_bpm,
       COUNT(*) AS readings
FROM {table}
WHERE user_id = %(user_id)s
  AND ts >= (%(first)s::date)::timestamp AT TIME ZONE '{TIME_ZONE}'
  AND ts <  ((%(last)s::date) + 1)::timestamp AT TIME ZONE '{TIME_ZONE}'
GROUP BY 1 ORDER BY 1"""


def daily_summary(conn, user_id, first_day, last_day):
    """One row per day with readings, between two dates (both included): day, avg_bpm, resting_bpm (None without 'rest'
    readings), max_bpm, readings."""
    rows = conn.execute(daily_sql(has_timescaledb(conn)), {"user_id": user_id, "first": first_day, "last": last_day}).fetchall()
    return [{"day": r["day"], "avg_bpm": r["avg_bpm"], "resting_bpm": r["resting_bpm"], "max_bpm": r["max_bpm"],
             "readings": r["readings"]} for r in rows]


SESSIONS_SQL = f"""
SELECT e.entry_id, e.performed_at, e.duration_min, i.exercise_name
FROM integration_exercises e JOIN integration_exercise_items i USING (exercise_id)
WHERE e.user_id = %(user_id)s
  AND e.performed_at >= (%(first)s::date)::timestamp AT TIME ZONE '{TIME_ZONE}'
  AND e.performed_at <  ((%(last)s::date) + 1)::timestamp AT TIME ZONE '{TIME_ZONE}'
ORDER BY e.performed_at, e.entry_id"""

SESSION_READINGS_SQL = f"""
SELECT e.entry_id, h.ts, h.bpm
FROM integration_exercises e
JOIN {TABLE} h ON h.user_id = e.user_id AND h.ts >= e.performed_at AND h.ts < e.performed_at + e.duration_min * INTERVAL '1 minute'
WHERE e.user_id = %(user_id)s
  AND e.performed_at >= (%(first)s::date)::timestamp AT TIME ZONE '{TIME_ZONE}'
  AND e.performed_at <  ((%(last)s::date) + 1)::timestamp AT TIME ZONE '{TIME_ZONE}'
ORDER BY e.entry_id, h.ts"""


def session_summaries(conn, user_id, first_day, last_day, max_hr=None):
    """Every exercise session that started between two dates: start (Berlin time), name, duration_min, readings, avg_bpm,
    max_bpm and minutes in each zone (None without max_hr). The readings of a session are the ones taken from its start
    until start + duration."""
    params = {"user_id": user_id, "first": first_day, "last": last_day}
    sessions = conn.execute(SESSIONS_SQL, params).fetchall()
    by_session = {}
    for row in conn.execute(SESSION_READINGS_SQL, params).fetchall():
        by_session.setdefault(row["entry_id"], []).append((row["ts"], row["bpm"]))
    result = []
    for session in sessions:
        readings = by_session.get(session["entry_id"], [])
        count, average, highest = session_numbers(readings)
        end = session["performed_at"] + timedelta(minutes=float(session["duration_min"]))
        result.append({
            "start": pd.Timestamp(session["performed_at"]).tz_convert(TIME_ZONE), "name": session["exercise_name"],
            "duration_min": float(session["duration_min"]), "readings": count, "avg_bpm": average, "max_bpm": highest,
            "zone_minutes": time_in_zones(readings, end, max_hr) if max_hr and readings else None})
    return result


# ---------------------------------------------------------------- the report
@dataclass
class HeartRateReport:
    first_day: object
    last_day: object
    days: list
    sessions: list
    max_hr: object                  # 220 - age, or None
    zone_minutes: list = field(default_factory=list)       # total of the sessions, in the order of ZONES (empty without max_hr)

    @property
    def has_data(self):
        return bool(self.days) or any(s["readings"] for s in self.sessions)


def build_report(conn, user_id, profile, today=None, days=PERIOD_DAYS):
    """The last `days` days (ending today) of one user."""
    today = today or stats.today_berlin()
    first = today - timedelta(days=days - 1)
    get = profile.get if hasattr(profile, "get") else (lambda key: None)
    max_hr = max_heart_rate(get("age"))
    daily = daily_summary(conn, user_id, first, today)
    sessions = session_summaries(conn, user_id, first, today, max_hr)
    totals = []
    if max_hr:
        totals = [sum(s["zone_minutes"][n] for s in sessions if s["zone_minutes"]) for n in range(len(ZONES))]
    return HeartRateReport(first, today, daily, sessions, max_hr, totals)


def _bpm(value):
    """One decimal, rounded half up (the same as ROUND() in the view); '-' when there is no value."""
    return "-" if value is None else str(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def format_report(report, chart_path=None):
    """The lines printed by /heartrate."""
    lines = [f"Heart rate, last {(report.last_day - report.first_day).days + 1} days "
             f"({report.first_day:%a %d %b} to {report.last_day:%a %d %b}):",
             "  Day            Average  Resting  Highest  Readings"]
    for row in report.days:
        lines.append(f"  {row['day']:%a %d %b}    {_bpm(row['avg_bpm']):>9}{_bpm(row['resting_bpm']):>9}"
                     f"{row['max_bpm']:>9}{row['readings']:>10}")
    if not report.days:
        lines.append("  (no readings on these days)")
    lines.append(f"Exercise sessions: {len(report.sessions)}")
    for s in report.sessions:
        numbers = ("no heart-rate readings" if not s["readings"]
                   else f"average {s['avg_bpm']:.0f}, highest {s['max_bpm']} bpm")
        lines.append(f"  {s['start']:%a %d %b %H:%M}  {s['name']} ({s['duration_min']:g} min): {numbers}")
    if report.max_hr is None:
        lines.append("Heart-rate zones need your age: run /profile to set it.")
    elif any(report.zone_minutes):
        lines.append(f"Time in heart-rate zones during these sessions (maximum {report.max_hr:g} bpm = 220 - age). "
                     f"{APPROXIMATION}:")
        lines += [f"  {name:32} {minutes:6.1f} min" for (name, _), minutes in zip(ZONES, report.zone_minutes)]
    if chart_path:
        lines.append(f"Chart: {chart_path}")
    lines.append(f"({LABEL})")
    return lines


# ---------------------------------------------------------------- the chart
def chart_path(username):
    safe = "".join(c for c in username if c.isalnum() or c in "-_") or "user"
    return Path(config.OUTPUT_DIR) / f"heartrate_{safe}.png"


def heart_rate_figure(report, username=None):
    """A matplotlib Figure: BPM per day (average, resting, highest) and the minutes per zone during exercise.
    For Streamlit: st.pyplot(heart_rate_figure(report)). The caller closes it (plt.close) when it is done."""
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.6), gridspec_kw={"width_ratios": [2.2, 1]}, facecolor=BACKGROUND)
    for ax in (left, right):
        ax.set_facecolor(WHITE)
        ax.grid(color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)

    if report.days:
        labels = [f"{row['day']:%a %d}" for row in report.days]
        left.plot(labels, [row["max_bpm"] for row in report.days], color=ORANGE, marker="o", label="Highest")
        left.plot(labels, [row["avg_bpm"] for row in report.days], color=BLUE, marker="o", label="Average")
        resting = [row["resting_bpm"] for row in report.days]
        left.plot(labels, [float("nan") if v is None else v for v in resting], color=TEAL, marker="o", label="Resting")
        left.legend(frameon=False, loc="upper left", ncol=3)
        left.margins(y=0.25)
    else:
        left.text(0.5, 0.5, "No heart-rate readings in this period", ha="center", va="center", color=MUTED, transform=left.transAxes)
    left.set_title("Beats per minute per day", color=NAVY, loc="left", fontsize=12, fontweight="bold")
    left.set_ylabel("bpm", color=MUTED)
    left.tick_params(colors=MUTED)

    if report.max_hr and any(report.zone_minutes):
        names = [name.split(" (")[0] for name, _ in ZONES]
        colours = [GRID, "#9CC9E8", BLUE, TEAL, ORANGE, RED]
        right.barh(names, report.zone_minutes, color=colours)
        right.invert_yaxis()
        right.set_xlabel("minutes during exercise", color=MUTED)
    else:
        why = "Set your age in /profile\nto see the zones" if report.max_hr is None else "No exercise sessions\nwith readings"
        right.text(0.5, 0.5, why, ha="center", va="center", color=MUTED, transform=right.transAxes)
    right.set_title("Time in zones (rough)", color=NAVY, loc="left", fontsize=12, fontweight="bold")
    right.tick_params(colors=MUTED)

    who = f" of {username}" if username else ""
    fig.suptitle(f"Heart rate{who}: {report.first_day:%d %b} to {report.last_day:%d %b %Y}", color=NAVY, fontsize=14,
                 fontweight="bold", x=0.01, ha="left")
    fig.text(0.01, 0.01, f"{APPROXIMATION}. This is a {LABEL}.", color=MUTED, fontsize=8)
    fig.tight_layout(rect=(0, 0.03, 1, 0.94))
    return fig


def write_chart(report, username, path=None):
    """Write the chart as a PNG and return its path."""
    path = Path(path or chart_path(username))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig = heart_rate_figure(report, username)
    try:
        fig.savefig(path, dpi=150, facecolor=fig.get_facecolor())
    finally:
        plt.close(fig)
    return path


# ---------------------------------------------------------------- the command
def run_command(conn, user_id, username, say, profile=None, today=None):
    """/heartrate: print the 7-day summary and write the chart. A user without readings gets a friendly message."""
    if profile is None:
        from database import db
        profile = db.get_profile(conn, user_id)
    report = build_report(conn, user_id, profile, today)
    if not report.has_data:
        say(NO_DATA_MESSAGE)
        return
    try:
        path = write_chart(report, username)
    except Exception as error:                  # the numbers are still shown
        say(f"Warning: the chart could not be written ({error.__class__.__name__}).")
        path = None
    for line in format_report(report, path):
        say(line)


# ---------------------------------------------------------------- hypertable against a plain table (EXPLAIN ANALYZE)
def _execution_ms(conn, sql, params):
    plan = conn.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + sql, params).fetchone()
    plan = list(plan.values())[0] if isinstance(plan, dict) else plan[0]
    return plan[0]["Execution Time"], plan[0]["Planning Time"]


def explain_comparison(conn, user_id, last_day, runs=3, copy_name="hr_plain_copy"):
    """EXPLAIN ANALYZE of the daily query on the hypertable and on a plain copy of the same rows (same index).

    Three cases: one user for 7 days, one user for the whole history, all users for 7 days. Returns a list of
    {"case", "rows", "hypertable_ms", "plain_ms"} with the best execution time of `runs` runs. The copy is dropped at the end.
    """
    conn.execute(f"DROP TABLE IF EXISTS {copy_name}")
    conn.execute(f"CREATE TABLE {copy_name} AS SELECT * FROM {TABLE}")
    conn.execute(f"CREATE INDEX ON {copy_name} (user_id, ts DESC)")
    conn.execute(f"ANALYZE {copy_name}")
    conn.commit()
    rows = conn.execute(f"SELECT count(*) AS n FROM {copy_name}").fetchone()["n"]
    first_week = last_day - timedelta(days=6)
    all_users_sql = f"""
SELECT {_day_expression(True)} AS day, AVG(bpm)::float8 AS avg_bpm, MAX(bpm) AS max_bpm
FROM {{table}} WHERE ts >= (%(first)s::date)::timestamp AT TIME ZONE '{TIME_ZONE}'
  AND ts < ((%(last)s::date) + 1)::timestamp AT TIME ZONE '{TIME_ZONE}' GROUP BY 1 ORDER BY 1"""
    cases = [("one user, last 7 days", daily_sql(True, "{table}"), {"user_id": user_id, "first": first_week, "last": last_day}),
             ("one user, whole history", daily_sql(True, "{table}"), {"user_id": user_id, "first": last_day - timedelta(days=400), "last": last_day}),
             ("all users, last 7 days", all_users_sql, {"first": first_week, "last": last_day})]
    result = []
    try:
        for name, template, params in cases:
            best = {}
            for label, table in (("hypertable_ms", TABLE), ("plain_ms", copy_name)):
                sql = template.replace("{table}", table)
                times = [_execution_ms(conn, sql, params)[0] for _ in range(runs)]
                best[label] = min(times)
            result.append({"case": name, "rows": rows, **best})
    finally:
        conn.rollback()
        conn.execute(f"DROP TABLE IF EXISTS {copy_name}")
        conn.commit()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Heart-rate tools. 'explain' compares the daily query on the hypertable and on a plain copy.")
    parser.add_argument("command", choices=["explain"])
    parser.add_argument("--user", type=int, help="user_id for the one-user cases (default: the first synthetic user)")
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args(argv)
    from database import db
    conn = db.connect()
    try:
        user = args.user or conn.execute("SELECT user_id FROM users WHERE is_synthetic ORDER BY user_id LIMIT 1").fetchone()["user_id"]
        last = conn.execute(f"SELECT (max(ts) AT TIME ZONE '{TIME_ZONE}')::date AS d FROM {TABLE}").fetchone()["d"]
        for item in explain_comparison(conn, user, last, args.runs):
            print(f"{item['case']:28} hypertable {item['hypertable_ms']:9.1f} ms   plain table {item['plain_ms']:9.1f} ms "
                  f"({item['rows']:,} rows)")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
