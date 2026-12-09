"""Dashboard file: a PNG with charts, rewritten from integration_meals after every processed entry."""
import os
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # no window; we only write a file
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

import config  # noqa: E402

NUTRIENTS = ["protein_g", "carbohydrates_g", "fat_g", "fibre_g"]
LABELS = ["Protein", "Carbohydrates", "Fat", "Fibre"]


def dashboard_path(username):
    safe = "".join(c for c in username if c.isalnum() or c in "-_") or "user"
    return Path(config.OUTPUT_DIR) / f"dashboard_{safe}.png"


def build_frame(entries):
    df = pd.DataFrame(entries)
    if df.empty:
        return df
    for col in ["quantity_g", "calories_kcal", *NUTRIENTS]:
        df[col] = pd.to_numeric(df[col])
    df["day"] = pd.to_datetime(df["consumed_at"], utc=True).dt.tz_convert(None).dt.date
    return df


def write_dashboard(entries, username, path=None):
    """Write the PNG (to a temp file, then replace the old one). Returns the path."""
    path = Path(path or dashboard_path(username))
    path.parent.mkdir(parents=True, exist_ok=True)
    df = build_frame(entries)

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    fig.suptitle(f"Nutrition dashboard - {username}", fontsize=14)
    if df.empty:
        for ax in axes:
            ax.axis("off")
        axes[1].text(0.5, 0.5, "No meals recorded yet", ha="center", va="center", fontsize=14)
    else:
        daily = df.groupby("day")["calories_kcal"].sum()
        axes[0].bar([str(d) for d in daily.index], daily.values, color="#2a6f97")
        axes[0].set_title("Calories per day (kcal)")
        axes[0].tick_params(axis="x", rotation=45)

        totals = df[NUTRIENTS].sum()
        axes[1].bar(LABELS, totals.values, color="#52b788")
        axes[1].set_title("Nutrient totals (g)")

        top = df.groupby("food_name")["calories_kcal"].sum().sort_values(ascending=False).head(5)[::-1]
        axes[2].barh([n[:28] for n in top.index], top.values, color="#e9a03b")
        axes[2].set_title("Top foods by calories (kcal)")
    fig.tight_layout()

    tmp = path.with_suffix(".tmp.png")

    try:
        fig.savefig(tmp, dpi=110)
        os.replace(tmp, path)
        return path

    finally:
        plt.close(fig)

        if tmp.exists():
            tmp.unlink()