"""Generate a professional nutrition dashboard PNG."""

import os
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd

import config
from analytics import stats
from nutrition import targets


# Dashboard colour palette
NAVY = "#142C46"
TEAL = "#008C95"
BLUE = "#367BC3"
ORANGE = "#E58A32"
BACKGROUND = "#F5F7FA"
WHITE = "#FFFFFF"
GRID = "#E5EBF0"
MUTED = "#64748B"

NUTRIENTS = stats.NUTRIENTS

LABELS = [
    "Protein",
    "Carbohydrates",
    "Fat",
    "Fibre"
]


def dashboard_path(username):
    safe = "".join(
        c for c in username
        if c.isalnum() or c in "-_"
    ) or "user"

    return Path(config.OUTPUT_DIR) / f"dashboard_{safe}.png"


def build_frame(entries):
    df = pd.DataFrame(entries)

    if df.empty:
        return df

    for col in ["quantity_g", "calories_kcal", *NUTRIENTS]:
        df[col] = pd.to_numeric(df[col])

    df["day"] = (
        pd.to_datetime(df["consumed_at"], utc=True)
        .dt.tz_convert(config.TIMEZONE)
        .dt.date
    )

    return df


def build_exercise_frame(entries):
    """Convert exercise records into a dashboard-ready DataFrame."""
    columns = [
        "performed_at",
        "exercise_name",
        "duration_min",
        "calories_burned_kcal",
    ]

    df = pd.DataFrame(entries, columns=columns)

    for col in ["duration_min", "calories_burned_kcal"]:
        df[col] = pd.to_numeric(df[col])

    df["performed_at"] = (
        pd.to_datetime(df["performed_at"], utc=True)
        .dt.tz_convert(config.TIMEZONE)
    )

    df["date"] = df["performed_at"].dt.date

    return df


def build_daily_balance(meals, exercises, start, end):
    """Aggregate daily food intake and estimated exercise expenditure."""

    if not meals.empty and "date" not in meals.columns:
        meals = meals.rename(columns={"day": "date"})

    dates = pd.date_range(start=start, end=end, freq="D").date

    daily = pd.DataFrame(index=pd.Index(dates, name="date"))

    if meals.empty:
        daily["calories_eaten"] = 0.0
    else:
        daily["calories_eaten"] = (
            meals.groupby("date")["calories_kcal"]
            .sum()
            .reindex(dates, fill_value=0)
        )

    if exercises.empty:
        daily["calories_burned"] = 0.0
        daily["exercise_minutes"] = 0.0
    else:
        daily["calories_burned"] = (
            exercises.groupby("date")["calories_burned_kcal"]
            .sum()
            .reindex(dates, fill_value=0)
        )

        daily["exercise_minutes"] = (
            exercises.groupby("date")["duration_min"]
            .sum()
            .reindex(dates, fill_value=0)
        )

    daily["net_calories"] = (
        daily["calories_eaten"] - daily["calories_burned"]
    )

    return daily.reset_index()


BALANCE_COLUMNS = ["day", "calories_in", "calories_out", "exercise_min"]


def daily_balance_from_view(rows, start, end):
    """The same table as build_daily_balance, built from the rows of the view presentation_daily_balance (db.get_daily_balance).

    One row for every day from start to end (days without data are zero). The views group days in Europe/Berlin, like build_frame.
    """
    dates = pd.date_range(start=start, end=end, freq="D").date
    view = pd.DataFrame(rows, columns=BALANCE_COLUMNS)
    for col in BALANCE_COLUMNS[1:]:
        view[col] = pd.to_numeric(view[col])
    view = view.set_index("day").reindex(dates, fill_value=0.0)
    daily = pd.DataFrame(index=pd.Index(dates, name="date"))
    daily["calories_eaten"] = view["calories_in"].astype(float)
    daily["calories_burned"] = view["calories_out"].astype(float)
    daily["exercise_minutes"] = view["exercise_min"].astype(float)
    daily["net_calories"] = daily["calories_eaten"] - daily["calories_burned"]
    return daily.reset_index()


def build_exercise_by_type(exercises):
    """Return total exercise minutes grouped by exercise name."""
    if exercises.empty:
        return pd.DataFrame(
            columns=["exercise_name", "duration_min"]
        )

    return (
        exercises.groupby("exercise_name", as_index=False)
        ["duration_min"]
        .sum()
        .sort_values("duration_min", ascending=False)
        .reset_index(drop=True)
    )

def style_axis(ax, title, grid_axis="y"):
    ax.set_facecolor(WHITE)

    ax.set_title(
        title,
        loc="left",
        fontsize=13,
        fontweight="bold",
        color=NAVY,
        pad=14
    )

    ax.set_axisbelow(True)

    ax.grid(
        axis=grid_axis,
        color=GRID,
        linewidth=0.8
    )

    ax.tick_params(
        axis="both",
        colors=NAVY,
        labelsize=9,
        length=0
    )

    for spine in ax.spines.values():
        spine.set_visible(False)

    ax.xaxis.label.set_color(NAVY)
    ax.yaxis.label.set_color(NAVY)


def draw_kpi(ax, label, value, colour, note=None, size=21):
    ax.set_facecolor(WHITE)

    ax.set_xticks([])
    ax.set_yticks([])

    for spine in ax.spines.values():
        spine.set_visible(False)

    ax.text(
        0.06, 0.76 if note else 0.73,
        label,
        transform=ax.transAxes,
        fontsize=10 if note else 11,
        color=MUTED
    )

    ax.text(
        0.06, 0.40 if note else 0.28,
        value,
        transform=ax.transAxes,
        fontsize=size,
        fontweight="bold",
        color=colour
    )

    if note:
        ax.text(
            0.06, 0.10,
            note,
            transform=ax.transAxes,
            fontsize=9,
            color=MUTED
        )


def draw_macro_donut(ax, split):
    """Doughnut with the share of calories from protein, carbohydrates and fat."""
    ax.set_facecolor(WHITE)
    style_axis(ax, "Macro split (% of calories)")
    ax.grid(False)
    ax.set_xticks([])
    ax.set_yticks([])

    if split is None:
        ax.text(0.5, 0.5, "No macro data", transform=ax.transAxes, ha="center", va="center", color=MUTED)
        return

    names = ["Protein", "Carbohydrates", "Fat"]
    keys = ["protein_g", "carbohydrates_g", "fat_g"]
    values = [split["kcal"][k] for k in keys]
    wedges, _ = ax.pie(
        values,
        colors=[TEAL, BLUE, ORANGE],
        startangle=90,
        counterclock=False,
        wedgeprops=dict(width=0.38, edgecolor=WHITE, linewidth=2),
    )

    ax.legend(
        wedges,
        [f"{n} {split['percent'][k]:.1f}%" for n, k in zip(names, keys)],
        loc="upper center",
        bbox_to_anchor=(0.5, 0.0),
        ncol=3,
        frameon=False,
        fontsize=9,
        labelcolor=NAVY,
        handlelength=1.2,
        columnspacing=1.2,
    )


def summary_lines(entries, days=stats.DEFAULT_DAYS, today=None):
    """The key facts of the period as text lines for the terminal (or one friendly message)."""
    full = build_frame(entries)
    df = stats.filter_period(full, days, today)
    if df.empty:
        return [stats.empty_period_message(days, not full.empty)]
    start, end = stats.period_bounds(df, days, today)
    return [f"Key facts ({stats.period_label(days)}):"] + [f"  - {fact}" for fact in stats.key_facts(df, start, end)]


def draw_facts(ax, facts):
    """White box with the facts in two columns (read left to right, then down)."""
    ax.set_facecolor(WHITE)
    ax.set_xticks([])
    ax.set_yticks([])

    for spine in ax.spines.values():
        spine.set_visible(False)

    ax.text(0.015, 0.84, "Key facts", transform=ax.transAxes, fontsize=11,
            fontweight="bold", color=NAVY, va="center")

    slots = [(0.015, 0.50), (0.515, 0.50), (0.015, 0.16), (0.515, 0.16)]
    for (x, y), fact in zip(slots, facts):
        ax.text(x, y, fact, transform=ax.transAxes, fontsize=11, color=NAVY, va="center")


def write_dashboard(entries, username, path=None, days=stats.DEFAULT_DAYS, today=None, profile=None):
    """Write the dashboard PNG for the last `days` days (None = all time) and return its path.

    `profile` (a user_profiles row) adds the calorie target and protein per kg. Without it, or with an
    incomplete profile, those parts are hidden and the image says where to complete them.
    """

    path = Path(path or dashboard_path(username))
    path.parent.mkdir(parents=True, exist_ok=True)

    full = build_frame(entries)
    st = stats.compute_stats(full, None, profile, days, today)     # every number; the code below only draws
    target = st.target
    weight = st.weight_kg

    # Professional 16:9 layout
    fig = plt.figure(
        figsize=(16, 9),
        facecolor=BACKGROUND
    )

    fig.text(
        0.05, 0.95,
        f"Nutrition dashboard - {username}  |  {stats.period_label(days)}",
        fontsize=24,
        fontweight="bold",
        color=NAVY
    )

    # Empty dashboard (no meals at all, or none in the chosen period)
    if st.empty:
        if not st.has_meals:
            headline = "No meals recorded yet"
            detail = "Log your first meal to see your nutrition overview."
        else:
            headline = f"No meals recorded in this period ({stats.period_label(days)})"
            detail = "Try a longer period: /dashboard 30 or /dashboard all."

        fig.text(
            0.5, 0.53,
            headline,
            ha="center",
            va="center",
            fontsize=24,
            fontweight="bold",
            color=NAVY
        )

        fig.text(
            0.5, 0.46,
            detail,
            ha="center",
            va="center",
            fontsize=13,
            color=MUTED
        )

    else:
        start, end = st.start, st.end

        fig.text(
            0.05, 0.91,
            f"{start:%a %d %b %Y} - {end:%a %d %b %Y}",
            fontsize=12,
            color=MUTED
        )

        if target is None:
            fig.text(
                0.95, 0.91,
                stats.TARGET_HINT,
                ha="right",
                fontsize=12,
                fontweight="bold",
                color=ORANGE
            )

        # Dashboard grids: KPI cards, key facts, then charts (separate grids so the gaps can differ)
        chart_grid = fig.add_gridspec(
            2, 6,
            height_ratios=[2.0, 2.3],
            left=0.07,
            right=0.95,
            top=0.55,
            bottom=0.09,
            hspace=0.8,
            wspace=0.7
        )

        # KPI cards (the target and protein cards appear only when the profile allows them)
        total_calories = st.total_calories
        days_logged = st.days_logged
        average_calories = st.average_calories
        total_entries = st.total_entries

        kpis = [
            ("Total calories", f"{total_calories:,.1f} kcal", TEAL, None),
            ("Average / logged day", f"{average_calories:,.1f} kcal", BLUE, None),
        ]

        if target is not None:
            kpis.append((
                "Today vs daily target",
                f"{st.percent_of_target}%",
                TEAL,
                f"{st.eaten_today:,.1f} of {target:,} kcal"
            ))

        protein = st.protein

        if protein is not None:
            per_kg, grams = protein
            kpis.append((
                "Protein per kg / day",
                f"{per_kg:.2f} g/kg",
                BLUE,
                f"{grams:,.1f} g/day at {weight:g} kg"
            ))

        kpis += [
            ("Days logged", str(days_logged), NAVY, None),
            ("Total entries", str(total_entries), ORANGE, None),
        ]

        kpi_grid = fig.add_gridspec(
            1, len(kpis),
            left=0.07,
            right=0.95,
            top=0.86,
            bottom=0.76,
            wspace=0.3 if len(kpis) > 4 else 0.45
        )

        for i, (label, value, colour, note) in enumerate(kpis):
            draw_kpi(
                fig.add_subplot(kpi_grid[0, i]),
                label, value, colour, note,
                size=21 if len(kpis) <= 4 else 17
            )

        # Key facts: a text box with the numbers of this period (same text as the terminal)
        facts_grid = fig.add_gridspec(1, 1, left=0.07, right=0.95, top=0.715, bottom=0.61)

        draw_facts(
            fig.add_subplot(facts_grid[0, 0]),
            st.facts
        )

        # Chart 1: Calories per day
        ax1 = fig.add_subplot(chart_grid[0, :])

        daily = st.daily

        positions = list(range(len(daily)))

        dates = [
            d.strftime("%a %d %b")
            for d in daily.index
        ]

        colours = [
            ORANGE if value == daily.max() and value > 0
            else TEAL
            for value in daily.values
        ]

        many = len(daily) > 31          # long periods: fewer labels so nothing overlaps
        few = len(daily) < 7            # short periods: see "minor 1"

        bars = ax1.bar(
            positions,
            daily.values,
            color=colours,
            width=0.5 if few else 0.65
        )

        style_axis(ax1, "Calories per day")

        ax1.set_ylabel("Calories (kcal)")

        step = max(1, len(daily) // 12) if many else 1
        ax1.set_xticks(positions[::step])

        ax1.set_xticklabels(
            dates[::step],
            rotation=30 if (many or len(daily) <= 14) else 60,
            ha="right",
            fontsize=8
        )

        if few:
            pad = (7 - len(daily)) / 2
            ax1.set_xlim(-0.5 - pad, len(daily) - 0.5 + pad)

        ymax = max(1, daily.max() * 1.40)

        if target is not None:
            ymax = max(ymax, target * 1.2)
            ax1.axhline(
                target,
                color=NAVY,
                linestyle="--",
                linewidth=1.4,
                zorder=3,
                label=f"Daily target {target:,} kcal ({targets.TARGET_LABEL})"
            )
            ax1.legend(
                loc="lower right",
                bbox_to_anchor=(1.0, 1.0),
                frameon=False,
                fontsize=9,
                labelcolor=NAVY
            )

        ax1.set_ylim(0, ymax)

        peak = int(daily.values.argmax())

        ax1.bar_label(
            bars,
            labels=[
                f"{v:,.1f}" if (not many or i == peak) else ""
                for i, v in enumerate(daily.values)
            ],
            padding=3,
            fontsize=8 if len(daily) > 14 else 10,
            rotation=90 if len(daily) > 14 else 0,
            color=NAVY
        )

        # Chart 2: Nutrient totals
        ax2 = fig.add_subplot(chart_grid[1, 0:2])

        totals = st.nutrient_totals

        bars = ax2.barh(
            LABELS,
            totals.values,
            color=[TEAL, BLUE, ORANGE, NAVY],
            height=0.55
        )

        style_axis(
            ax2,
            "Nutrient totals",
            grid_axis="x"
        )

        ax2.set_xlabel("Total (g)")
        ax2.invert_yaxis()

        ax2.set_xlim(
            0,
            max(1, totals.max() * 1.40)
        )

        ax2.bar_label(
            bars,
            labels=[
                f"{v:,.1f} g"
                for v in totals.values
            ],
            padding=5,
            fontsize=9,
            color=NAVY
        )

        # Chart 3: macro split doughnut
        draw_macro_donut(
            fig.add_subplot(chart_grid[1, 2:4]),
            st.macro
        )

        # Chart 4: Top foods by calories
        ax3 = fig.add_subplot(chart_grid[1, 4:6])

        top = st.top_foods

        food_labels = [
            textwrap.fill(str(name), width=22)
            for name in top.index
        ]

        bars = ax3.barh(
            food_labels,
            top.values,
            color=BLUE,
            height=0.55
        )

        style_axis(
            ax3,
            "Top foods by calories",
            grid_axis="x"
        )

        ax3.set_xlabel("Calories (kcal)")

        ax3.set_xlim(
            0,
            max(1, top.max() * 1.40)
        )

        ax3.bar_label(
            bars,
            labels=[
                f"{v:,.1f}"
                for v in top.values
            ],
            padding=5,
            fontsize=9,
            color=NAVY
        )

        fig.text(
            0.05, 0.025,
            "Daily average is based on days with logged entries.",
            fontsize=9,
            color=MUTED
        )

    # Preserve atomic PNG saving
    tmp = path.with_suffix(".tmp.png")

    try:
        fig.savefig(
            tmp,
            dpi=120,
            facecolor=BACKGROUND
        )

        os.replace(tmp, path)

        return path

    finally:
        plt.close(fig)

        if tmp.exists():
            tmp.unlink()