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


def write_dashboard(entries, username, path=None, days=stats.DEFAULT_DAYS, today=None):
    """Write the dashboard PNG for the last `days` days (None = all time) and return its path."""

    path = Path(path or dashboard_path(username))
    path.parent.mkdir(parents=True, exist_ok=True)

    full = build_frame(entries)
    df = stats.filter_period(full, days, today)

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
    if df.empty:
        if full.empty:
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
        start, end = stats.period_bounds(df, days, today)

        fig.text(
            0.05, 0.91,
            f"{start:%a %d %b %Y} - {end:%a %d %b %Y}",
            fontsize=12,
            color=MUTED
        )

        # Dashboard grid: cards and key facts on top, charts below (two grids so the gaps can differ)
        top_grid = fig.add_gridspec(
            2, 4,
            height_ratios=[0.9, 1.0],
            left=0.07,
            right=0.95,
            top=0.86,
            bottom=0.61,
            hspace=0.35,
            wspace=0.45
        )

        chart_grid = fig.add_gridspec(
            2, 4,
            height_ratios=[2.0, 2.3],
            left=0.07,
            right=0.95,
            top=0.55,
            bottom=0.09,
            hspace=0.8,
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
            ax = fig.add_subplot(top_grid[0, i])
            draw_kpi(ax, label, value, colour)

        # Key facts: a text box with the numbers of this period (same text as the terminal)
        draw_facts(
            fig.add_subplot(top_grid[1, :]),
            stats.key_facts(df, start, end)
        )

        # Chart 1: Calories per day
        ax1 = fig.add_subplot(chart_grid[0, :])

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
        ax2 = fig.add_subplot(chart_grid[1, :2])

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
        ax3 = fig.add_subplot(chart_grid[1, 2:])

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