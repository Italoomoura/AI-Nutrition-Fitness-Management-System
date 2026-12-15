"""/compare: how do I compare with similar users? (T41)

One SQL query with window functions (PERCENT_RANK) over the users of the same goal and the same age band. Three measures, all over
the last 8 weeks (56 days, today included, Europe/Berlin days like the rest of the application):

* average daily calories     the average of the calories of the days with at least one meal (needs 7 such days);
* exercise minutes per week  all minutes of the 8 weeks divided by 8 (a user who logged something but did no exercise has 0);
* weight change              last weight minus first weight of the 8 weeks (needs two weights at least 28 days apart).

Definitions:
* Similar users: the same goal and the same age band of 10 years (20-29, 30-39, ...). Only users who logged something in the 8 weeks
  (a meal, an exercise or a weight) are counted, so people who stopped using the system do not push the percentages.
* PERCENT_RANK = (rank - 1) / (users with a value - 1). With the user inside the group, it is the share of the OTHER similar users who
  have a strictly lower value, so "you exercise more than 70% of similar users" is exactly true. Equal values do not count as lower.
  The percentage shown is rounded DOWN, so the sentence is never more flattering than the data.
* Weight change is ranked by progress towards the goal: lose weight = lost more (or gained less), gain muscle = gained more,
  maintain = changed less (in either direction).
* Nothing is shown for a measure with fewer than 30 other similar users with a value.
These are general statistics of the people in this database, not medical advice and not a prediction.
"""
from dataclasses import dataclass, field
from datetime import timedelta

import config
from analytics import stats

TIME_ZONE = config.TIMEZONE            # Europe/Berlin by default
WEEKS = 8
PERIOD_DAYS = WEEKS * 7
MIN_SIMILAR_USERS = 30                  # other similar users with a value, needed to show a measure
MIN_FOOD_DAYS = 7                       # days with meals needed for an average of calories
MIN_WEIGHT_SPAN_DAYS = 28               # days between the first and the last weight needed for a weight change
AGE_BAND_YEARS = 10
LABEL = "general statistics of the users of this system, not medical advice"
NO_DATA_MESSAGE = ("You have nothing logged in the last 8 weeks, so there is nothing to compare yet. "
                   "Log some meals, exercises or your weight and try /compare again.")
NO_PROFILE_MESSAGE = "To find similar users I need your goal and your age. Use /goal and /profile first, then try /compare again."
GOAL_WORDS = {"lose_weight": "lose weight", "gain_muscle": "gain muscle", "maintain": "maintain weight"}

# One row per user of the group, with the value of every measure and its PERCENT_RANK.
#   %(goal)s / %(age_band)s   the group, %(first_day)s / %(last_day)s   the 8 weeks.
# Rows whose measure is NULL get their own partition (the IS NULL flag), so they are never ranked with the others.
RANKING_SQL = f"""
WITH period AS (
    SELECT (%(first_day)s::date)::timestamp AT TIME ZONE '{TIME_ZONE}'            AS t0,
           ((%(last_day)s::date + 1)::timestamp) AT TIME ZONE '{TIME_ZONE}'       AS t1
),
group_users AS (                                    -- same goal and same age band
    SELECT user_id, goal, (age / {AGE_BAND_YEARS}) * {AGE_BAND_YEARS} AS age_band
    FROM user_profiles
    WHERE goal = %(goal)s AND (age / {AGE_BAND_YEARS}) * {AGE_BAND_YEARS} = %(age_band)s
),
food AS (                                           -- average of the daily calories, days with meals only
    SELECT user_id, AVG(day_kcal) AS avg_kcal, COUNT(*) AS food_days
    FROM (SELECT g.user_id, (m.consumed_at AT TIME ZONE '{TIME_ZONE}')::date AS day, SUM(m.calories_kcal) AS day_kcal
          FROM group_users g
          JOIN integration_meals m ON m.user_id = g.user_id
          CROSS JOIN period
          WHERE m.consumed_at >= period.t0 AND m.consumed_at < period.t1
          GROUP BY g.user_id, (m.consumed_at AT TIME ZONE '{TIME_ZONE}')::date) days
    GROUP BY user_id
),
exercise AS (
    SELECT g.user_id, SUM(x.duration_min) AS minutes
    FROM group_users g
    JOIN integration_exercises x ON x.user_id = g.user_id
    CROSS JOIN period
    WHERE x.performed_at >= period.t0 AND x.performed_at < period.t1
    GROUP BY g.user_id
),
weight AS (                                         -- last weight minus first weight
    SELECT g.user_id,
           (ARRAY_AGG(w.weight_kg ORDER BY w.logged_on DESC))[1] - (ARRAY_AGG(w.weight_kg ORDER BY w.logged_on ASC))[1] AS change_kg,
           MAX(w.logged_on) - MIN(w.logged_on) AS span_days
    FROM group_users g
    JOIN integration_weight_log w ON w.user_id = g.user_id
    WHERE w.logged_on BETWEEN %(first_day)s::date AND %(last_day)s::date
    GROUP BY g.user_id
),
people AS (                                         -- one value per measure, NULL when there is not enough data
    SELECT g.user_id, g.goal, g.age_band,
           CASE WHEN f.food_days >= {MIN_FOOD_DAYS} THEN f.avg_kcal END                         AS avg_kcal,
           COALESCE(e.minutes, 0) / {WEEKS}                                                     AS exercise_min_week,
           CASE WHEN w.span_days >= {MIN_WEIGHT_SPAN_DAYS} THEN w.change_kg END                 AS weight_change_kg
    FROM group_users g
    LEFT JOIN food f     ON f.user_id = g.user_id
    LEFT JOIN exercise e ON e.user_id = g.user_id
    LEFT JOIN weight w   ON w.user_id = g.user_id
    WHERE f.user_id IS NOT NULL OR e.user_id IS NOT NULL OR w.user_id IS NOT NULL            -- logged something in the 8 weeks
),
scored AS (                                         -- weight change as progress towards the goal: a higher score is better
    SELECT *,
           CASE goal WHEN 'lose_weight' THEN -weight_change_kg
                     WHEN 'gain_muscle' THEN  weight_change_kg
                     ELSE -ABS(weight_change_kg) END AS weight_score
    FROM people
)
SELECT user_id, goal, age_band, avg_kcal, exercise_min_week, weight_change_kg,
       PERCENT_RANK() OVER (PARTITION BY goal, age_band, avg_kcal IS NULL          ORDER BY avg_kcal)          AS kcal_rank,
       PERCENT_RANK() OVER (PARTITION BY goal, age_band                            ORDER BY exercise_min_week) AS exercise_rank,
       PERCENT_RANK() OVER (PARTITION BY goal, age_band, weight_score IS NULL      ORDER BY weight_score)      AS weight_rank,
       COUNT(avg_kcal)          OVER (PARTITION BY goal, age_band) AS kcal_users,
       COUNT(exercise_min_week) OVER (PARTITION BY goal, age_band) AS exercise_users,
       COUNT(weight_score)      OVER (PARTITION BY goal, age_band) AS weight_users,
       AVG(avg_kcal)            OVER (PARTITION BY goal, age_band) AS kcal_group_mean,
       AVG(exercise_min_week)   OVER (PARTITION BY goal, age_band) AS exercise_group_mean,
       AVG(weight_change_kg)    OVER (PARTITION BY goal, age_band) AS weight_group_mean
FROM scored
"""


# ---------------------------------------------------------------- pure helpers
def age_band(age):
    """The lower limit of the 10-year band of an age (34 -> 30), or None when the age is missing."""
    if isinstance(age, bool) or not isinstance(age, int):
        return None
    return (age // AGE_BAND_YEARS) * AGE_BAND_YEARS


def age_band_label(band):
    return f"{band}-{band + AGE_BAND_YEARS - 1}"


def period_days(today=None):
    """(first day, last day) of the 8 weeks: 56 days, today included."""
    today = today or stats.today_berlin()
    return today - timedelta(days=PERIOD_DAYS - 1), today


def percent_below(percent_rank, users):
    """Percent (whole number, rounded DOWN) of the OTHER users with a strictly lower value.

    PERCENT_RANK = lower values / (users - 1), so lower = PERCENT_RANK * (users - 1) is a whole number: rounding that product to a whole
    number removes the floating-point noise, and the integer division then never gives a percentage above the real one."""
    others = users - 1
    if others <= 0:
        return None
    lower = round(float(percent_rank) * others)
    return lower * 100 // others


def _number(value, places=0):
    from decimal import Decimal, ROUND_HALF_UP
    exponent = Decimal(1).scaleb(-places)
    return str(Decimal(str(value)).quantize(exponent, rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------- the result
@dataclass
class Measure:
    key: str                    # "calories", "exercise" or "weight"
    value: object = None        # the value of the user, None when there is not enough data
    percent: int = None         # % of the other similar users with a lower value (see percent_below)
    others: int = 0             # other similar users with a value
    group_mean: object = None
    reason: str = None          # why nothing is shown (None when the percentile is shown)

    @property
    def shown(self):
        return self.reason is None


@dataclass
class CompareReport:
    goal: str
    band: int
    first_day: object
    last_day: object
    similar_users: int = 0                      # other users of the group who logged something in the 8 weeks
    has_data: bool = False                      # the user logged something in the 8 weeks
    measures: list = field(default_factory=list)

    @property
    def any_shown(self):
        return any(m.shown for m in self.measures)


def _measure(key, value, percent_rank, users, group_mean, missing_reason):
    """Decide whether one measure can be shown."""
    if value is None:
        return Measure(key, reason=missing_reason)
    others = int(users) - 1
    if others < MIN_SIMILAR_USERS:
        return Measure(key, value, others=others, reason=f"only {others} similar users have this value, at least {MIN_SIMILAR_USERS} are needed")
    return Measure(key, value, percent_below(percent_rank, int(users)), others, group_mean)


def compare(conn, user_id, profile, today=None):
    """Run the ranking query for the group of the user and build the report. profile needs goal and age (checked by the caller)."""
    first_day, last_day = period_days(today)
    band = age_band(profile["age"])
    report = CompareReport(profile["goal"], band, first_day, last_day)
    rows = conn.execute(RANKING_SQL, {"goal": profile["goal"], "age_band": band, "first_day": first_day, "last_day": last_day}).fetchall()
    report.similar_users = max(len(rows) - 1, 0)
    mine = next((r for r in rows if r["user_id"] == user_id), None)
    if mine is None:
        return report
    report.has_data = True
    report.measures = [
        _measure("calories", mine["avg_kcal"], mine["kcal_rank"], mine["kcal_users"], mine["kcal_group_mean"],
                 f"fewer than {MIN_FOOD_DAYS} days with meals in the last 8 weeks"),
        _measure("exercise", mine["exercise_min_week"], mine["exercise_rank"], mine["exercise_users"], mine["exercise_group_mean"],
                 "no data"),
        _measure("weight", mine["weight_change_kg"], mine["weight_rank"], mine["weight_users"], mine["weight_group_mean"],
                 f"fewer than two weights at least {MIN_WEIGHT_SPAN_DAYS} days apart in the last 8 weeks"),
    ]
    return report


# ---------------------------------------------------------------- plain words
def _share(percent, at_zero, at_all, template):
    """The sentence of a percentile: 0 and 100 have their own words, the rest uses 'X% of similar users'."""
    if percent == 0:
        return at_zero
    if percent == 100:
        return at_all
    return template.format(percent=percent)


def sentence(measure, goal):
    """One plain sentence for a measure that can be shown. The percentage is the share of the other similar users with a lower value."""
    p, v, m = measure.percent, measure.value, measure.group_mean
    if measure.key == "calories":
        return (_share(p, "No similar user eats fewer calories than you.", "You eat more calories than all similar users.",
                       "You eat more calories than {percent}% of similar users.")
                + f" Your average is {_number(v)} kcal a day, the group average is {_number(m)} kcal.")
    if measure.key == "exercise":
        return (_share(p, "No similar user exercises less than you.", "You exercise more than all similar users.",
                       "You exercise more than {percent}% of similar users.")
                + f" You do {_number(v)} minutes a week, the group average is {_number(m)} minutes.")
    # weight: the percentage is progress towards the goal
    change = f"Your weight changed by {_number(v, 1)} kg in 8 weeks, the group average is {_number(m, 1)} kg."
    if goal == "lose_weight":
        text = _share(p, "No similar user lost less weight (or gained less) than you.", "You lost more weight (or gained less) than all similar users.",
                      "You lost more weight (or gained less) than {percent}% of similar users.")
    elif goal == "gain_muscle":
        text = _share(p, "No similar user gained less weight than you.", "You gained more weight than all similar users.",
                      "You gained more weight than {percent}% of similar users.")
    else:
        text = _share(p, "No similar user changed their weight more than you.", "Your weight changed less than for all similar users.",
                      "Your weight changed less than for {percent}% of similar users.")
    return text + " " + change


def format_report(report):
    """The lines printed by /compare."""
    group = f"people who want to {GOAL_WORDS.get(report.goal, report.goal)} and are {age_band_label(report.band)} years old"
    lines = [f"How you compare with similar users ({group}), {report.first_day:%d %b} to {report.last_day:%d %b %Y}:"]
    shown = [m for m in report.measures if m.shown]
    for measure in report.measures:
        if measure.shown:
            lines.append("  " + sentence(measure, report.goal))
        else:
            lines.append(f"  {_title(measure.key)}: not shown, {measure.reason}.")
    if shown:
        low, high = min(m.others for m in shown), max(m.others for m in shown)
        lines.append(f"  (Compared with {low if low == high else f'{low} to {high}'} other similar users; {LABEL}.)")
    else:
        lines.append(f"  There are {report.similar_users} other similar users who logged something in the last 8 weeks; "
                     f"I show a comparison only with at least {MIN_SIMILAR_USERS} of them.")
    return lines


def _title(key):
    return {"calories": "Average calories", "exercise": "Exercise", "weight": "Weight change"}[key]


# ---------------------------------------------------------------- the command
def run_command(conn, user_id, say, profile=None, today=None):
    """/compare: print the percentile of every measure in plain words, or a friendly message."""
    if profile is None:
        from database import db
        profile = db.get_profile(conn, user_id)
    if not profile or profile["goal"] is None or age_band(profile["age"]) is None:
        say(NO_PROFILE_MESSAGE)
        return
    report = compare(conn, user_id, profile, today)
    if not report.has_data:
        say(NO_DATA_MESSAGE)
        return
    for line in format_report(report):
        say(line)
