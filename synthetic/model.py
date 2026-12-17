"""Synthetic users, meals and weight history (pure simulation, no database).

simulate() returns plain arrays; synthetic/generate.py writes them to PostgreSQL.
The same arguments (seed, number of users, days and end date) always give the same result.

Model, one day at a time for all users:

1. Calories the user plans to eat. Maintenance = Mifflin-St Jeor BMR x activity factor (same formulas as
   nutrition/targets.py) at the user's current weight. A day "on plan" eats maintenance + the goal adjustment
   (lose_weight -500, gain_muscle +300) until the target weight is reached, then maintenance. A day "off plan"
   eats maintenance x a factor that depends on the goal (lose_weight 1.00 to 1.30: overeating; gain_muscle
   0.85 to 1.05: not enough; maintain 0.90 to 1.20). The chance of an on-plan day is the user's adherence
   (12 points lower at the weekend). Weekends add 5 to 15 percent more food and weekdays 4 percent less, so the
   weekly average stays at the plan. Noise: normal, 6 percent.
2. Meals: 2 to 4 per day (breakfast, lunch, snack, dinner), 2 to 3 foods each, foods drawn by category from the
   food table. Grams are scaled so each meal gets its share of the day's calories, rounded to 5 g.
3. Weight: energy balance. Weight change = (calories eaten - maintenance) / 7700 kcal per kg. The 7700 kcal
   per kg of body weight is only an approximation. A small process noise is added; the logged weight is the
   morning weight plus measurement noise (sd 0.25 kg).

4. Exercise. Every 7-day block, a user does 0 to 5 sessions on different days. How many depends on the
   activity level (SESSIONS_PER_WEEK: sedentary about 0.7, light 1.5, moderate 2.6, active 3.6, very active 4.2 on
   average). Each user has 3 favourite exercises (chosen from the exercise table) and picks one of them for each
   session. A session lasts 20 to 90 minutes (steps of 5) and starts between 06:00 and 20:00 UTC. At most one
   session a day. The calories burned are NOT simulated: generate.py calculates them in SQL with the weight of that
   day (MET x weight x minutes / 60). The sessions use their own random generator (seed and 32), so adding exercise
   did not change a single meal or weight of the T31 data.

All times are UTC between 06:00 and 20:59, so the UTC day and the Europe/Berlin day are the same day.
"""
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from nutrition.targets import ACTIVITY_FACTORS, GOAL_ADJUSTMENTS, SEX_CONSTANTS

KCAL_PER_KG = 7700                      # approximation of the energy in 1 kg of body weight change
GOALS = ("lose_weight", "gain_muscle", "maintain")
ACTIVITY_LEVELS = tuple(ACTIVITY_FACTORS)
ADHERENCE_LEVELS = {                    # level: (probability among users, range of the on-plan chance)
    "high": (0.35, (0.85, 0.97)),
    "medium": (0.40, (0.60, 0.80)),
    "low": (0.25, (0.30, 0.50)),
}
MIN_WEIGHT_KG, MAX_WEIGHT_KG = 40.0, 200.0
# Exercise: chance of 0, 1, 2, 3, 4 or 5 sessions in a week, for each activity level.
SESSIONS_PER_WEEK = {
    "sedentary": (0.50, 0.35, 0.12, 0.03, 0.00, 0.00),
    "light": (0.15, 0.35, 0.35, 0.12, 0.03, 0.00),
    "moderate": (0.03, 0.12, 0.30, 0.35, 0.15, 0.05),
    "active": (0.00, 0.03, 0.12, 0.30, 0.35, 0.20),
    "very_active": (0.00, 0.00, 0.05, 0.15, 0.35, 0.45),
}
FAVOURITES = 3                                  # exercises each user chooses from
FAVOURITE_CHANCE = (0.5, 0.3, 0.2)
SESSION_MINUTES = (20, 90)                      # duration range, in steps of 5
SESSION_START = (6 * 60, 20 * 60)               # start minute of the day (UTC)
EXERCISE_STREAM = 32                            # second number of the random generator of the sessions
OFF_PLAN_FACTOR = {"lose_weight": (1.00, 1.30), "gain_muscle": (0.85, 1.05), "maintain": (0.90, 1.20)}
WEEKDAY_FACTOR = 0.96                    # weekdays eat a little less to pay for the weekend (weekend mean is 1.10)

# Food groups of the dataset (category names of nutrition/food_nutrition.csv) and a typical portion in grams.
FOOD_GROUPS = {
    "fruit": (("Fruit",), 120),
    "veg": (("Vegetable",), 120),
    "protein": (("Protein",), 120),
    "grain": (("Grain", "Cereal Grains and Pasta"), 70),            # dry weight
    "legume": (("Legumes and Legume Products",), 70),               # dry weight
    "dairy": (("Dairy Products",), 200),
}
# Each meal: a list of food slots; a slot picks one of its groups at random.
MEALS = {
    "breakfast": ([("dairy",), ("grain", "fruit"), ("fruit",)], 0.25, (450, 25)),      # share of the day, (mean, sd) minute
    "lunch": ([("protein", "legume"), ("grain",), ("veg",)], 0.35, (750, 30)),
    "snack": ([("fruit",), ("dairy", "fruit")], 0.10, (945, 30)),
    "dinner": ([("protein", "legume"), ("veg",), ("grain", "veg")], 0.30, (1125, 35)),
}
FIRST_MINUTE, LAST_MINUTE = 6 * 60, 20 * 60 + 30


@dataclass
class Simulation:
    days: list          # list of dates, oldest first
    users: list         # one dict per user (profile, adherence, start/target/final weight)
    weights: np.ndarray  # (users, days) logged weight in kg, 2 decimals
    planned_kcal: np.ndarray    # (users, days) calories the user aimed for
    intake_kcal: np.ndarray     # (users, days) calories actually in the meals (before database rounding)
    meals: dict         # flat arrays: user, day, ord (position in the day), slot (0 breakfast, 1 lunch, 2 snack,
                        # 3 dinner), food_id, quantity_g, minute
    last_minute: np.ndarray     # (users, days) minute of the last meal of the day
    sessions: dict = None       # flat arrays sorted by user, day: user, day, exercise_id, duration_min, minute (start)


def maintenance_kcal(weight, height, age, sex_constant, factor):
    """Daily energy use in kcal: Mifflin-St Jeor BMR x activity factor (vectorised)."""
    return (10 * weight + 6.25 * height - 5 * age + sex_constant) * factor


def _make_users(rng, n):
    male = rng.random(n) < 0.5
    age = rng.integers(18, 60, n)
    height = np.where(male, np.clip(rng.normal(178, 7, n), 160, 200), np.clip(rng.normal(165, 6.5, n), 148, 185))
    height = np.round(height, 1)
    goal = rng.choice(len(GOALS), size=n, p=[0.45, 0.25, 0.30])
    activity = rng.choice(len(ACTIVITY_LEVELS), size=n, p=[0.15, 0.30, 0.30, 0.18, 0.07])
    bmi_low = np.array([26.0, 20.0, 20.0])[goal]
    bmi_high = np.array([35.0, 25.5, 27.5])[goal]
    start = np.round(np.clip(rng.uniform(bmi_low, bmi_high) * (height / 100) ** 2, 45, 150), 1)

    lose, gain = goal == 0, goal == 1
    target_lose = np.maximum(start * (1 - rng.uniform(0.07, 0.15, n)), 21 * (height / 100) ** 2)
    target_gain = start + rng.uniform(2, 6, n)
    target = np.round(np.where(lose, np.minimum(target_lose, start - 2), np.where(gain, target_gain, start)), 1)

    level_names = list(ADHERENCE_LEVELS)
    level = rng.choice(len(level_names), size=n, p=[ADHERENCE_LEVELS[k][0] for k in level_names])
    low = np.array([ADHERENCE_LEVELS[k][1][0] for k in level_names])[level]
    high = np.array([ADHERENCE_LEVELS[k][1][1] for k in level_names])[level]
    adherence = rng.uniform(low, high)
    return {
        "male": male, "age": age, "height": height, "goal": goal, "activity": activity, "start": start,
        "target": target, "level": level, "adherence": adherence, "level_names": level_names,
    }


def _prepare_foods(foods):
    """Arrays for the foods: food_id, kcal per gram and the positions of each group. foods: dicts with
    food_id, category, serving_size_g and calories_kcal."""
    ordered = sorted(foods, key=lambda f: int(f["food_id"]))
    food_id = np.array([int(f["food_id"]) for f in ordered])
    kcal_per_g = np.array([float(f["calories_kcal"]) / float(f["serving_size_g"]) for f in ordered])
    groups = {}
    for name, (categories, portion) in FOOD_GROUPS.items():
        positions = np.array([i for i, f in enumerate(ordered) if f.get("category") in categories], dtype=int)
        if len(positions) == 0:
            raise ValueError(f"The food table has no foods in the categories {categories} (needed for '{name}').")
        groups[name] = (positions, portion)
    return food_id, kcal_per_g, groups


def _pick(rng, groups, alternatives, n):
    """For n users: a food position and a base portion (g) from one of the alternative groups."""
    which = rng.integers(0, len(alternatives), n)
    position = portion = None
    for j, name in enumerate(alternatives):
        positions, base = groups[name]
        candidate = positions[rng.integers(0, len(positions), n)]
        position = candidate if position is None else np.where(which == j, candidate, position)
        portion = np.full(n, float(base)) if portion is None else np.where(which == j, float(base), portion)
    return position, portion * rng.uniform(0.8, 1.25, n)


def _day_meals(rng, food_id, kcal_per_g, groups, planned):
    """Meals of one day for all users. Returns flat row arrays, the calories eaten and the last meal minute."""
    n = len(planned)
    meals_today = rng.choice([2, 3, 4], size=n, p=[0.12, 0.58, 0.30])
    present = {"breakfast": meals_today >= 3, "lunch": np.ones(n, bool), "snack": meals_today == 4,
               "dinner": np.ones(n, bool)}
    share = {slot: np.where(present[slot], MEALS[slot][1], 0.0) for slot in MEALS}
    total_share = sum(share.values())

    rows = {"user": [], "ord": [], "slot": [], "food_id": [], "quantity_g": [], "minute": []}
    counter = np.zeros(n, dtype=int)
    intake = np.zeros(n)
    last_minute = np.zeros(n, dtype=int)
    for slot_index, (slot, (food_slots, _, (mean, sd))) in enumerate(MEALS.items()):
        picks = [_pick(rng, groups, alternatives, n) for alternatives in food_slots]
        base_kcal = sum(kcal_per_g[position] * grams for position, grams in picks)
        scale = np.clip(planned * share[slot] / total_share / base_kcal, 0.35, 3.5)
        minute = np.clip(np.round(rng.normal(mean, sd, n)), FIRST_MINUTE, LAST_MINUTE).astype(int)
        mask = present[slot]
        users = np.flatnonzero(mask)
        last_minute[users] = np.maximum(last_minute[users], minute[users])
        for position, grams in picks:
            quantity = np.clip(np.round(grams * scale / 5) * 5, 10, 900).astype(int)
            intake[users] += kcal_per_g[position[users]] * quantity[users]
            rows["user"].append(users)
            rows["ord"].append(counter[users].copy())
            rows["slot"].append(np.full(len(users), slot_index))
            rows["food_id"].append(food_id[position[users]])
            rows["quantity_g"].append(quantity[users])
            rows["minute"].append(minute[users])
            counter[users] += 1
    return {k: np.concatenate(v) for k, v in rows.items()}, intake, last_minute


def _simulate_sessions(seed, activity, days, exercise_ids):
    """Exercise sessions of all users. activity: index into ACTIVITY_LEVELS per user. One session at most per day."""
    n = len(activity)
    empty = {key: np.zeros(0, dtype=int) for key in ("user", "day", "exercise_id", "duration_min", "minute")}
    if len(exercise_ids) == 0:
        return empty
    rng = np.random.default_rng([seed, EXERCISE_STREAM])
    ids = np.array(sorted(int(i) for i in exercise_ids))
    k = min(FAVOURITES, len(ids))
    favourites = np.argsort(rng.random((n, len(ids))), axis=1)[:, :k]          # k different exercises per user
    chance = np.array(FAVOURITE_CHANCE[:k]) / sum(FAVOURITE_CHANCE[:k])
    cumulative = np.cumsum(np.array([SESSIONS_PER_WEEK[name] for name in ACTIVITY_LEVELS]), axis=1)[activity]

    parts = []
    for first in range(0, days, 7):
        block = min(7, days - first)
        count = np.minimum((rng.random(n)[:, None] > cumulative).sum(axis=1), block)
        order = np.argsort(rng.random((n, block)), axis=1)                     # a random order of the days
        for j in range(5):
            users = np.flatnonzero(count > j)
            if len(users) == 0:
                continue
            pick = favourites[users, rng.choice(k, size=len(users), p=chance)]
            parts.append({
                "user": users, "day": first + order[users, j], "exercise_id": ids[pick],
                "duration_min": 5 * rng.integers(SESSION_MINUTES[0] // 5, SESSION_MINUTES[1] // 5 + 1, len(users)),
                "minute": rng.integers(SESSION_START[0], SESSION_START[1] + 1, len(users)),
            })
    if not parts:
        return empty
    rows = {key: np.concatenate([part[key] for part in parts]) for key in empty}
    sort = np.lexsort((rows["day"], rows["user"]))
    return {key: value[sort] for key, value in rows.items()}


def simulate(foods, users=50, days=180, seed=42, end_date=None, exercise_ids=()):
    """Simulate users x days. foods: list of dicts (food_id, category, serving_size_g, calories_kcal).
    exercise_ids: the exercises sessions can use (none = no sessions)."""
    if users < 1 or days < 1:
        raise ValueError("users and days must be at least 1.")
    end_date = end_date or date.today() - timedelta(days=1)
    day_list = [end_date - timedelta(days=days - 1 - i) for i in range(days)]
    rng = np.random.default_rng(seed)
    food_id, kcal_per_g, groups = _prepare_foods(foods)
    u = _make_users(rng, users)

    sex_constant = np.where(u["male"], SEX_CONSTANTS["male"], SEX_CONSTANTS["female"]).astype(float)
    factor = np.array([float(ACTIVITY_FACTORS[name]) for name in ACTIVITY_LEVELS])[u["activity"]]
    adjustment = np.array([GOAL_ADJUSTMENTS[name] for name in GOALS], dtype=float)[u["goal"]]
    off_low = np.array([OFF_PLAN_FACTOR[name][0] for name in GOALS])[u["goal"]]
    off_high = np.array([OFF_PLAN_FACTOR[name][1] for name in GOALS])[u["goal"]]

    weight = u["start"].astype(float).copy()          # true body weight, changes every day
    weights = np.zeros((users, days))
    planned_kcal = np.zeros((users, days))
    intake_kcal = np.zeros((users, days))
    last_minute = np.zeros((users, days), dtype=int)
    meal_parts = []
    for d, day in enumerate(day_list):
        weekend = day.weekday() >= 5
        maintenance = maintenance_kcal(weight, u["height"], u["age"], sex_constant, factor)
        reached = np.where(u["goal"] == 0, weight <= u["target"], np.where(u["goal"] == 1, weight >= u["target"], True))
        on_plan = rng.random(users) < u["adherence"] - (0.12 if weekend else 0.0)
        planned = np.where(on_plan, maintenance + np.where(reached, 0.0, adjustment),
                           maintenance * rng.uniform(off_low, off_high))
        planned = planned * (rng.uniform(1.05, 1.15, users) if weekend else WEEKDAY_FACTOR)
        planned = np.clip(planned * (1 + rng.normal(0, 0.06, users)), 1200, 5500)

        weights[:, d] = np.round(np.clip(weight + rng.normal(0, 0.25, users), MIN_WEIGHT_KG, MAX_WEIGHT_KG), 2)
        rows, intake, last = _day_meals(rng, food_id, kcal_per_g, groups, planned)
        rows["day"] = np.full(len(rows["user"]), d)
        meal_parts.append(rows)
        planned_kcal[:, d], intake_kcal[:, d], last_minute[:, d] = planned, intake, last

        weight = np.clip(weight + (intake - maintenance) / KCAL_PER_KG + rng.normal(0, 0.05, users), 45, 190)

    meals = {key: np.concatenate([part[key] for part in meal_parts]) for key in meal_parts[0]}
    profiles = []
    for i in range(users):
        profiles.append({
            "username": f"synth_{i + 1:04d}",
            "sex": "male" if u["male"][i] else "female",
            "age": int(u["age"][i]),
            "height_cm": float(u["height"][i]),
            "activity_level": ACTIVITY_LEVELS[u["activity"][i]],
            "goal": GOALS[u["goal"][i]],
            "adherence_level": u["level_names"][u["level"][i]],
            "adherence": round(float(u["adherence"][i]), 3),
            "start_weight_kg": float(u["start"][i]),
            "target_weight_kg": float(u["target"][i]),
            "weight_kg": round(float(weights[i, -1]), 1),          # the profile shows the latest weight
        })
    sessions = _simulate_sessions(seed, u["activity"], days, exercise_ids)
    return Simulation(day_list, profiles, weights, planned_kcal, intake_kcal, meals, last_minute, sessions)
