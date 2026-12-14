"""Generate a professional nutrition dashboard PNG."""

import os
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd

import config


# Dashboard colour palette
NAVY = "#142C46"
TEAL = "#008C95"
BLUE = "#367BC3"
ORANGE = "#E58A32"
BACKGROUND = "#F5F7FA"
WHITE = "#FFFFFF"
GRID = "#E5EBF0"
MUTED = "#64748B"

NUTRIENTS = [
    "protein_g",
    "carbohydrates_g",
    "fat_g",
    "fibre_g"
]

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
        .dt.tz_convert("Europe/Berlin")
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
        .dt.tz_convert("Europe/Berlin")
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


def draw_kpi(ax, label, value, colour):
    ax.set_facecolor(WHITE)

    ax.set_xticks([])
    ax.set_yticks([])

    for spine in ax.spines.values():
        spine.set_visible(False)

    ax.text(
        0.06, 0.73,
        label,
        transform=ax.transAxes,
        fontsize=11,
        color=MUTED
    )

    ax.text(
        0.06, 0.28,
        value,
        transform=ax.transAxes,
        fontsize=21,
        fontweight="bold",
        color=colour
    )


def write_dashboard(entries, username, path=None):
    """Write the dashboard PNG and return its path."""

    path = Path(path or dashboard_path(username))
    path.parent.mkdir(parents=True, exist_ok=True)

    df = build_frame(entries)

    # Professional 16:9 layout
    fig = plt.figure(
        figsize=(16, 9),
        facecolor=BACKGROUND
    )

    fig.text(
        0.05, 0.95,
        f"Nutrition dashboard - {username}",
        fontsize=24,
        fontweight="bold",
        color=NAVY
    )

    # Empty dashboard
    if df.empty:
        fig.text(
            0.5, 0.53,
            "No meals recorded yet",
            ha="center",
            va="center",
            fontsize=24,
            fontweight="bold",
            color=NAVY
        )

        fig.text(
            0.5, 0.46,
            "Log your first meal to see your nutrition overview.",
            ha="center",
            va="center",
            fontsize=13,
            color=MUTED
        )

    else:
        start = df["day"].min()
        end = df["day"].max()

        fig.text(
            0.05, 0.91,
            f"{start:%a %d %b %Y} - {end:%a %d %b %Y}",
            fontsize=12,
            color=MUTED
        )

        # Dashboard grid
        gs = fig.add_gridspec(
            3, 4,
            height_ratios=[0.8, 2.2, 2.0],
            left=0.07,
            right=0.95,
            top=0.86,
            bottom=0.09,
            hspace=0.75,
            wspace=0.45
        )

        # Four KPI cards
        total_calories = df["calories_kcal"].sum()
        days_logged = df["day"].nunique()

        average_calories = (
            total_calories / days_logged
            if days_logged else 0
        )

        total_entries = len(df)

        kpis = [
            (
                "Total calories",
                f"{total_calories:,.1f} kcal",
                TEAL
            ),
            (
                "Average / logged day",
                f"{average_calories:,.1f} kcal",
                BLUE
            ),
            (
                "Days logged",
                str(days_logged),
                NAVY
            ),
            (
                "Total entries",
                str(total_entries),
                ORANGE
            )
        ]

        for i, (label, value, colour) in enumerate(kpis):
            ax = fig.add_subplot(gs[0, i])
            draw_kpi(ax, label, value, colour)

        # Chart 1: Calories per day
        ax1 = fig.add_subplot(gs[1, :])

        daily = df.groupby("day")["calories_kcal"].sum()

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

        ax1.set_ylim(0, max(1, daily.max() * 1.40))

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
        ax2 = fig.add_subplot(gs[2, :2])

        totals = df[NUTRIENTS].sum()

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

        # Chart 3: Top foods by calories
        ax3 = fig.add_subplot(gs[2, 2:])

        top = (
            df.groupby("food_name")["calories_kcal"]
            .sum()
            .nlargest(5)
            .sort_values()
        )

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