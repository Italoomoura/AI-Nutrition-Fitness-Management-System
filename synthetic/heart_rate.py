"""Synthetic heart-rate time series (T33): pure simulation, no database.

For one user, heart_rate_for_user() returns three arrays (time, bpm, is_exercise):

* REST: one reading per hour, all day, at a fixed minute of the hour for that user (like a watch that samples
  hourly). The level is the user's resting heart rate plus a day/night curve (the lowest value at 02:00 to 04:00
  Europe/Berlin time, 8 to 10 bpm below the daytime level), a small effect of the day (sleep, stress), a short
  recovery bump in the hour after a workout, and noise (sd 2.2 bpm). Readings that fall inside a workout are
  not made: the workout readings replace them.
* EXERCISE: one reading per minute during every session of integration_exercises (start = performed_at,
  length = duration_min). The heart rate rises from the user's resting level to a target in about 3 minutes
  (exponential approach), stays there with noise (sd 2.5 bpm) and falls a little in the last two minutes.
  The target uses the Karvonen idea: rest + (maximum - rest) x intensity, where intensity grows with the MET
  value of the exercise (0.20 + 0.062 x MET, 0.34 for MET 2.3 and 0.81 for MET 9.8, with +-4% variation per session).
* MISSING: 1 in 100 readings is not made (the watch was off or lost the signal), so those rows are simply absent.

Resting heart rate: 72 (sedentary), 69, 66, 62, 58 (very active) bpm, +0.1 bpm per year of age above 35, plus a personal
difference (sd 3), kept between 54 and 80 bpm.

Maximum heart rate: 220 - age. This is only a rough approximation (the real value differs a lot between people),
good enough for synthetic data. Readings stay at least 1 bpm below it and never above 200. Every reading is
between 40 and 200 bpm.

The random numbers of a user come from their own generator (seed, 33, user number), so the data of a user does not
depend on how many users are generated or in what order they are written.
"""
from datetime import date, timedelta

import numpy as np

HEART_RATE_STREAM = 33
MIN_BPM, MAX_BPM = 40, 200
RESTING_BPM = {"sedentary": 72, "light": 69, "moderate": 66, "active": 62, "very_active": 58}
RESTING_RANGE = (54, 80)
MISSING_CHANCE = 0.01
# Change of the heart rate by the local hour of the day (0 to 23): the night dip and a small rise in the daytime.
HOUR_OFFSET = np.array([-8, -9, -10, -10, -9, -7, -3, 0, 2, 3, 3, 3, 4, 3, 3, 3, 3, 4, 4, 3, 2, 0, -3, -6], dtype=float)
REST_NOISE, EXERCISE_NOISE = 2.2, 2.5
EPOCH = date(1970, 1, 1)


def berlin_offset_hours(day):
    """Hours of Europe/Berlin ahead of UTC on a date, at noon: 2 in summer time (last Sunday of March to last
    Sunday of October, changing at 01:00 UTC), otherwise 1. Written by hand so no time zone database is needed."""
    def last_sunday(month):
        last = date(day.year, month + 1, 1) - timedelta(days=1)
        return last - timedelta(days=(last.weekday() + 1) % 7)
    return 2 if last_sunday(3) <= day < last_sunday(10) else 1


def max_heart_rate(age):
    """Rough approximation: 220 - age."""
    return 220 - age


def intensity(met):
    """Share of the heart-rate reserve used by an exercise with this MET value."""
    return np.clip(0.20 + 0.062 * np.asarray(met, dtype=float), 0.30, 0.90)


def resting_level(user, rng):
    """Daytime resting heart rate of one user (bpm): activity level, age and a personal difference."""
    base = RESTING_BPM[user["activity_level"]] + 0.1 * (user["age"] - 35) + rng.normal(0, 3)
    return float(np.clip(base, *RESTING_RANGE))


def _epoch_seconds(day):
    return (day - EPOCH).days * 86400


def heart_rate_for_user(sim, user, met_by_exercise, seed=42):
    """Readings of one user (a position in sim.users). met_by_exercise: {exercise_id: MET}.
    Returns (seconds, bpm, is_exercise): seconds since 1970-01-01 UTC (int64), bpm (int16), True for workout readings."""
    rng = np.random.default_rng([seed, HEART_RATE_STREAM, user])
    profile = sim.users[user]
    age = profile["age"]
    rest = resting_level(profile, rng)
    cap = min(max_heart_rate(age) - 1, MAX_BPM)
    n_days = len(sim.days)
    minute_of_hour = int(rng.integers(0, 60))

    # ---- the sessions of this user
    s = sim.sessions
    mine = np.flatnonzero(s["user"] == user)
    day_index, start_min = s["day"][mine], s["minute"][mine]
    duration = s["duration_min"][mine].astype(int)
    start = np.array([_epoch_seconds(sim.days[d]) for d in day_index], dtype=np.int64) + start_min * 60
    end = start + duration * 60
    met = np.array([met_by_exercise[int(e)] for e in s["exercise_id"][mine]], dtype=float)
    day_effect = rng.normal(0, 2.0, n_days)

    # ---- exercise: one reading per minute
    ex_seconds = np.zeros(0, dtype=np.int64)
    ex_bpm = np.zeros(0, dtype=np.int16)
    if len(mine):
        total = int(duration.sum())
        which = np.repeat(np.arange(len(mine)), duration)
        minute = np.arange(total) - np.repeat(np.cumsum(duration) - duration, duration)
        session_rest = rest + day_effect[day_index]
        target = session_rest + (max_heart_rate(age) - session_rest) * intensity(met) * rng.normal(1, 0.04, len(mine))
        ramp = 1 - np.exp(-(minute + 0.5) / 3.0)
        left = duration[which] - 1 - minute                                    # minutes until the last one
        taper = np.where(left == 0, 0.88, np.where(left == 1, 0.94, 1.0))
        value = session_rest[which] + (target[which] - session_rest[which]) * ramp * taper
        value = value + rng.normal(0, EXERCISE_NOISE, total)
        keep = rng.random(total) >= MISSING_CHANCE
        ex_seconds = (start[which] + minute * 60)[keep]
        ex_bpm = np.rint(np.clip(value, MIN_BPM, cap)).astype(np.int16)[keep]

    # ---- rest: one reading per hour
    hours = np.arange(n_days * 24)
    day_of = hours // 24
    hour_utc = hours % 24
    base_seconds = np.array([_epoch_seconds(d) for d in sim.days], dtype=np.int64)[day_of] + hour_utc * 3600
    seconds = base_seconds + minute_of_hour * 60
    offset = np.array([berlin_offset_hours(d) for d in sim.days])[day_of]
    value = rest + HOUR_OFFSET[(hour_utc + offset) % 24] + day_effect[day_of]

    if len(mine):                                                              # recovery in the 90 minutes after a workout
        order = np.argsort(end)
        position = np.searchsorted(end[order], seconds, side="right") - 1
        since = np.where(position >= 0, seconds - end[order][np.maximum(position, 0)], 10 ** 9) / 60.0
        value = value + np.where(since <= 90, 12.0 * np.exp(-since / 25.0), 0.0)
        slot = np.searchsorted(start, seconds, side="right") - 1               # at most one session a day: sorted by start
        inside = (slot >= 0) & (seconds < end[np.maximum(slot, 0)])
    else:
        inside = np.zeros(len(seconds), dtype=bool)

    value = value + rng.normal(0, REST_NOISE, len(seconds))
    keep = (rng.random(len(seconds)) >= MISSING_CHANCE) & ~inside
    rest_seconds = seconds[keep]
    rest_bpm = np.rint(np.clip(value, MIN_BPM, cap)).astype(np.int16)[keep]

    all_seconds = np.concatenate([rest_seconds, ex_seconds])
    all_bpm = np.concatenate([rest_bpm, ex_bpm])
    is_exercise = np.concatenate([np.zeros(len(rest_seconds), dtype=bool), np.ones(len(ex_seconds), dtype=bool)])
    return all_seconds, all_bpm, is_exercise
