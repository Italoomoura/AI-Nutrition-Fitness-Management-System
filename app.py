"""NutriFit AI: the Streamlit web app (python -m streamlit run app.py).

It shares the code of the terminal app: every number of the Overview page comes from analytics.stats.compute_stats (the same function
the PNG dashboard and /dashboard use), the days are days in config.TIMEZONE (Europe/Berlin), and the daily balance is read from the
presentation_* views of the database.
"""
import logging
import textwrap
import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import psycopg
import streamlit as st

import config
from analytics import compare, dashboard, goal_chart, heart_rate, stats
from analytics.dashboard import build_exercise_by_type, write_dashboard
from assistant import assistant, recommend, whatif
from database import db
from nutrition import targets
from nutrition.etl import match_food, calculate_nutrients
from prediction import forecast, goal_eta

logging.getLogger("matplotlib").setLevel(logging.WARNING)      # "Using categorical units" is not an event of this app
logger = logging.getLogger("nutrifit.app")
if not logging.getLogger().handlers:                    # a plain console log when nobody has configured logging
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Overview periods: the number of days ending today (None = all time), the same values as /dashboard (7, 30, all) plus Today.
PERIODS = {"Today": 1, "Last 7 days": 7, "Last 30 days": 30, "All time": None}
TARGET_HINT = ("Complete your profile (age, height, weight, sex and activity level) and choose a goal to see your daily calorie target.")


# ---------------- ERRORS ----------------

def error_message(error, context="Unable to load this page"):
    """A short text for the user. It never contains the text of the exception (it can contain the database address)."""
    if isinstance(error, psycopg.OperationalError):
        return ("Unable to connect to the database. Check that PostgreSQL is running and that DATABASE_URL is correct. "
                "The details are in the server log.")
    return f"{context} ({error.__class__.__name__}). The details are in the server log."


def report_error(error, context="Unable to load this page"):
    """Write the real exception to the log, then show it (NUTRIFIT_DEBUG=1) or a short message (otherwise)."""
    logger.error("%s", context, exc_info=error)
    if config.DEBUG:
        st.exception(error)
    else:
        st.error(error_message(error, context))


def city():
    """'Berlin' for Europe/Berlin: the short name of the time zone for column titles."""
    return config.TIMEZONE.split("/")[-1].replace("_", " ")


STYLE = """
<style>
[data-testid="stMetric"] {
    background-color: #FFFFFF;
    border: 1px solid #DCE5ED;
    padding: 18px;
    border-radius: 14px;
}
.stButton button {
    border-radius: 10px;
}
</style>
"""


def setup():
    """Page settings, the session defaults and the style. Called first by main(), so importing this file does not touch Streamlit."""
    st.set_page_config(page_title="NutriFit AI", page_icon="🥗", layout="wide")
    if "user_id" not in st.session_state:
        st.session_state.user_id = None
    if "username" not in st.session_state:
        st.session_state.username = None
    st.markdown(STYLE, unsafe_allow_html=True)


# ---------------- AUTHENTICATION ----------------

def authentication():

    st.title("🥗 NutriFit AI")
    st.caption("AI-Powered Nutrition and Fitness Management System")

    left, center, right = st.columns([1, 2, 1])

    with center:

        login_tab, register_tab = st.tabs(
            ["Login", "Create Account"]
        )

        with login_tab:

            st.subheader("Welcome back!")

            with st.form("login_form"):

                username = st.text_input("Username")
                password = st.text_input(
                    "Password", type="password"
                )

                submitted = st.form_submit_button(
                    "Login",
                    width="stretch"
                )

            if submitted:

                try:
                    with db.connect() as conn:
                        user_id = db.login_user(
                            conn, username.strip(), password
                        )

                    if user_id is not None:

                        st.session_state.user_id = user_id
                        st.session_state.username = username.strip()
                        st.rerun()

                    else:
                        st.error("Incorrect username or password.")

                except Exception as error:
                    report_error(error, "Login failed")

        with register_tab:

            st.subheader("Create your account")

            with st.form("register_form"):

                new_username = st.text_input("Choose username")

                new_password = st.text_input(
                    "Choose password",
                    type="password"
                )

                confirm_password = st.text_input(
                    "Confirm password",
                    type="password"
                )

                register = st.form_submit_button(
                    "Create Account",
                    width="stretch"
                )

            if register:

                new_username = new_username.strip()

                if not 3 <= len(new_username) <= 50:
                    st.warning("Username must contain 3–50 characters.")

                elif len(new_password) < 8:
                    st.warning("Password must contain at least 8 characters.")

                elif new_password != confirm_password:
                    st.warning("Passwords do not match.")

                else:

                    try:
                        with db.connect() as conn:
                            user_id = db.register_user(
                                conn,
                                new_username,
                                new_password
                            )

                        if user_id is not None:
                            st.success("Account created. Please log in.")

                        else:
                            st.error("Username already exists.")

                    except Exception as error:
                        report_error(error, "Registration failed")


# ---------------- LOAD USER DATA ----------------
# The frames are built by analytics.dashboard (the same code as the PNG dashboard): the day of a meal is the day in config.TIMEZONE.

def load_user_data(conn):
    """Meals of the logged-in user as a DataFrame (column day = date in config.TIMEZONE)."""
    return dashboard.build_frame(db.get_entries_for_dashboard(conn, st.session_state.user_id))


def load_exercise_data(conn):
    """Exercise records of the logged-in user as a DataFrame (column date = date in config.TIMEZONE)."""
    return dashboard.build_exercise_frame(db.get_exercises_for_dashboard(conn, st.session_state.user_id))


def render_exercise_balance(daily, exercises):
    """Display food intake and estimated exercise expenditure.

    daily      one row per day of the period (dashboard.daily_balance_from_view, read from presentation_daily_balance)
    exercises  the exercise records of the period (for the chart by type)
    """

    st.divider()
    st.subheader("Food & Exercise Balance")

    total_burned = daily["calories_burned"].sum()
    total_minutes = daily["exercise_minutes"].sum()

    # Exercise KPI cards
    col1, col2 = st.columns(2)

    col1.metric(
        "Calories burned (estimated)",
        f"{total_burned:,.1f} kcal"
    )

    col2.metric(
        "Total exercise minutes",
        f"{total_minutes:,.1f}".rstrip("0").rstrip(".") + " min"
    )

    # Daily calorie balance chart
    chart_dates = pd.to_datetime(daily["date"])

    fig = go.Figure()

    fig.add_trace(
        go.Bar(
            x=chart_dates,
            y=daily["calories_eaten"],
            name="Calories eaten",
            marker_color="#008C95",
            hovertemplate="%{y:,.2f} kcal<extra></extra>"
        )
    )

    fig.add_trace(
        go.Bar(
            x=chart_dates,
            y=daily["calories_burned"],
            name="Calories burned (estimated)",
            marker_color="#E58A32",
            hovertemplate="%{y:,.2f} kcal<extra></extra>"
        )
    )

    fig.add_trace(
        go.Scatter(
            x=chart_dates,
            y=daily["net_calories"],
            name="Net calories",
            mode="lines+markers",
            line=dict(
                color="#367BC3",
                width=3
            ),
            marker=dict(size=7),
            hovertemplate="%{y:,.2f} kcal<extra></extra>"
        )
    )

    fig.update_layout(
        title="Daily calorie balance",
        template="plotly_white",
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        barmode="group",
        height=420,
        font=dict(
            color="#142C46",
            size=13
        ),
        margin=dict(
            l=20, r=30, t=80, b=40
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0
        ),
        hovermode="x unified",
        showlegend=True
    )

    fig.update_xaxes(
        title_text="Date",
        type="date",
        tickformat="%d %b",
        nticks=min(12, max(1, len(daily))),
        automargin=True
    )

    fig.update_yaxes(
        title_text="Calories (kcal)",
        gridcolor="#E5EBF0",
        zeroline=True,
        zerolinecolor="#64748B",
        rangemode="tozero",
        automargin=True
    )

    if len(daily) == 1:
        day = chart_dates.iloc[0]

        fig.update_xaxes(
            range=[
                day - pd.Timedelta(days=1),
                day + pd.Timedelta(days=1)
            ],
            tickvals=[day]
        )

    st.plotly_chart(
        fig,
        width="stretch"
    )

    st.caption(
        "Burned calories are estimates based on recorded "
        "exercise, duration and body weight. Net calories "
        "equal calories eaten minus estimated exercise "
        "calories burned, not total daily energy balance."
    )

    # Exercise by type
    st.markdown("#### Exercise by type")

    if exercises.empty:
        st.info(
            "No exercise recorded for this period. "
            "Estimated calories burned and exercise "
            "minutes are shown as zero."
        )
    else:
        by_type = build_exercise_by_type(exercises)

        type_fig = px.bar(
            by_type,
            x="duration_min",
            y="exercise_name",
            orientation="h",
            text="duration_min",
            labels={
                "duration_min": "Total minutes",
                "exercise_name": "Exercise"
            },
            color_discrete_sequence=["#367BC3"]
        )

        type_fig.update_traces(
            texttemplate="%{x:,.2f} min",
            textposition="outside",
            cliponaxis=False
        )

        type_fig.update_layout(
            template="plotly_white",
            paper_bgcolor="#FFFFFF",
            plot_bgcolor="#FFFFFF",
            height=max(250, 45 * len(by_type) + 100),
            font=dict(
                color="#142C46",
                size=13
            ),
            margin=dict(
                l=20, r=60, t=20, b=40
            ),
            showlegend=False
        )

        type_fig.update_yaxes(
            autorange="reversed",
            automargin=True,
            title_text=""
        )

        type_fig.update_xaxes(
            gridcolor="#E5EBF0",
            range=[
                0,
                max(1, by_type["duration_min"].max() * 1.3)
            ]
        )

        st.plotly_chart(
            type_fig,
            width="stretch"
        )

# ---------------- DASHBOARD ----------------

def show_target(profile):
    """The calorie target with its label, or a hint when the profile is not complete."""
    line = targets.format_target(profile)
    if line:
        st.info(line)
    else:
        st.caption(TARGET_HINT)


def overview():
    period = st.selectbox("Select time period", list(PERIODS), index=2)
    days = PERIODS[period]

    with db.connect() as conn:
        user_id = st.session_state.user_id
        meals = load_user_data(conn)
        exercises = load_exercise_data(conn)
        profile = db.get_profile(conn, user_id)
        # Every number comes from compute_stats, the function behind the PNG dashboard and /dashboard.
        result = stats.compute_stats(meals, exercises, profile, days)
        daily_balance = dashboard.daily_balance_from_view(
            db.get_daily_balance(conn, user_id, result.start, result.end), result.start, result.end)

    start, end = result.start, result.end
    filtered_exercises = exercises[exercises["date"].between(start, end)].copy()

    # Dashboard header
    st.title(f"Nutrition Entries — {st.session_state.username}")
    st.caption(f"{start:%a %d %b %Y} – {end:%a %d %b %Y} · {period}")

    # KPI cards
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total calories (kcal)", f"{result.total_calories:,.1f}")
    col2.metric("Average per day (kcal)", f"{result.average_calories:,.1f}")
    col3.metric("Days logged", result.days_logged)
    col4.metric("Total entries", result.total_entries)
    st.caption("Daily average is calculated over days with logged entries.")

    # Today against the calorie target (not limited to the period)
    t1, t2, t3 = st.columns(3)
    t1.metric("Eaten today (kcal)", f"{result.eaten_today:,.1f}")
    t2.metric("Daily calorie target (kcal)", "-" if result.target is None else f"{result.target:,}")
    t3.metric("Today's share of the target", "-" if result.percent_of_target is None else f"{result.percent_of_target}%")
    show_target(profile)

    render_exercise_balance(daily_balance, filtered_exercises)

    # Empty dashboard
    if result.empty:
        if not result.has_meals:
            with tempfile.TemporaryDirectory() as folder:
                path = write_dashboard([], st.session_state.username, Path(folder) / "empty.png")
                st.image(path.read_bytes(), width="stretch")
        else:
            st.info("No meals and exercise recorded for this period. Try a longer period.")
        return

    if result.macro:
        split = result.macro["percent"]
        st.caption(f"Calories from protein {split['protein_g']:g}% · carbohydrates {split['carbohydrates_g']:g}% · fat {split['fat_g']:g}%")
    if result.protein:
        st.caption(f"Protein: {result.protein[1]:,.1f} g per logged day = {result.protein[0]:.2f} g per kg of body weight.")

    # Shared chart styling
    def style(fig, height=350):
        fig.update_layout(
            template="plotly_white",
            paper_bgcolor="#FFFFFF",
            plot_bgcolor="#FFFFFF",
            height=height,
            font=dict(color="#142C46", size=14),
            title_font=dict(size=19, color="#142C46"),
            margin=dict(l=20, r=30, t=55, b=35),
            showlegend=False
        )

        fig.update_xaxes(
            gridcolor="#E5EBF0",
            automargin=True
        )

        fig.update_yaxes(
            gridcolor="#E5EBF0",
            automargin=True
        )

        return fig

    # Calories per day
    daily = result.daily.copy()

    dates = pd.date_range(start, end, freq="D")

    daily.index = pd.to_datetime(daily.index)

    daily = daily.reindex(dates, fill_value=0)

    labels = dates.strftime("%a %d %b %Y")

    fig = px.bar(
        x=labels,
        y=daily.values,
        title="Calories per day",
        labels={
            "x": "Date",
            "y": "Calories (kcal)"
        }
    )

    many = len(daily) > 31
    few = len(daily) < 7
    peak = int(daily.values.argmax())
    step = max(1, len(daily) // 12) if many else 1

    fig.update_traces(
        marker_color=[
            "#E58A32" if v == daily.max() and v > 0 else "#008C95"
            for v in daily
        ],
        text=[
            f"{v:,.1f}" if v > 0 and (not many or i == peak) else ""
            for i, v in enumerate(daily)
        ],
        textposition="outside",
        cliponaxis=False,
        textangle=-90 if len(daily) > 14 else 0,
        width=0.5 if few else None
    )

    fig.update_xaxes(
        type="category",
        tickangle=-60 if (len(daily) > 14 and not many) else -30,
        tickmode="array",
        tickvals=list(labels)[::step],
        ticktext=list(dates.strftime("%a %d %b"))[::step],
        **(
            {"range": [-0.5 - (7 - len(daily)) / 2, len(daily) - 0.5 + (7 - len(daily)) / 2]}
            if few else {}
        )
    )

    fig.update_yaxes(
        range=[0, max(1, daily.max() * 1.35)]
    )

    st.plotly_chart(
        style(fig, 470),
        width="stretch"
    )

    left, right = st.columns(2)

    # Nutrient totals
    with left:
        names = [
            "Protein",
            "Carbohydrates",
            "Fat",
            "Fibre"
        ]

        values = result.nutrient_totals.values

        fig = px.bar(
            x=values,
            y=names,
            orientation="h",
            title="Nutrient totals",
            labels={
                "x": "Total (g)",
                "y": "Nutrient"
            }
        )

        fig.update_traces(
            marker_color=[
                "#008C95",
                "#367BC3",
                "#E58A32",
                "#142C46"
            ],
            text=[f"{v:,.1f} g" for v in values],
            textposition="outside",
            cliponaxis=False
        )

        fig.update_xaxes(
            range=[0, max(1, max(values) * 1.4)]
        )

        st.plotly_chart(
            style(fig),
            width="stretch"
        )

    # Top foods
    with right:
        top = result.top_foods

        fig = px.bar(
            x=top.values,
            y=[
                "<br>".join(textwrap.wrap(str(n), 24))
                for n in top.index
            ],
            orientation="h",
            title="Top foods by calories",
            labels={
                "x": "Calories (kcal)",
                "y": "Food"
            }
        )

        fig.update_traces(
            marker_color="#367BC3",
            text=[f"{v:,.1f}" for v in top],
            textposition="outside",
            cliponaxis=False
        )

        fig.update_xaxes(
            range=[0, max(1, top.max() * 1.4)]
        )

        st.plotly_chart(
            style(fig, 400),
            width="stretch"
        )


# ---------------- MEAL HISTORY ----------------

def meal_history():

    st.title("📋 Meal History")

    with db.connect() as conn:
        df = load_user_data(conn)

    if df.empty:
        st.info("No meal history available.")
        return

    search = st.text_input("Search your meals")

    filtered = df[
        df["food_name"].str.contains(
            search, case=False, regex=False, na=False
        )
    ]

    filtered = filtered.sort_values(
        "consumed_at", ascending=False
    )

    st.dataframe(
        filtered,
        width="stretch",
        hide_index=True
    )

    st.download_button(
        "Download Meal History (CSV)",
        filtered.to_csv(index=False).encode("utf-8"),
        file_name="meal_history.csv",
        mime="text/csv"
    )


# ---------------- FOOD DATABASE ----------------

def food_database():

    st.title("🥑 Food Basket")

    with db.connect() as conn:
        foods = db.load_foods(conn)

    st.metric("Available Foods", len(foods))

    search = st.text_input("Search food")

    df = pd.DataFrame(foods)

    if df.empty:
        st.info("No foods available.")
        return

    filtered = df[
        df["food_name"].str.contains(
            search, case=False, regex=False, na=False
        )
    ]

    st.dataframe(
        filtered,
        width="stretch",
        hide_index=True
    )


# ---------------- EXERCISE HISTORY ----------------

def exercise_history():

    st.title("🏃 Exercise History")

    with db.connect() as conn:
        df = load_exercise_data(conn)

    if df.empty:
        st.info("No exercise history available.")
        return

    search = st.text_input(
        "Search your exercises",
        key="exercise_history_search"
    )

    filtered = df[
        df["exercise_name"].str.contains(
            search,
            case=False,
            regex=False,
            na=False
        )
    ].sort_values(
        "performed_at",
        ascending=False
    )

    columns = {
        "performed_at": f"Date and time ({city()})",
        "exercise_name": "Exercise name",
        "duration_min": "Duration (min)",
        "calories_burned_kcal": "Estimated calories burned (kcal)"
    }

    table = filtered[list(columns)].rename(
        columns=columns
    )

    table[f"Date and time ({city()})"] = (
        filtered["performed_at"]
        .dt.strftime("%Y-%m-%d %H:%M:%S %Z")
    )

    if table.empty:
        st.info("No exercises match your search.")

    st.dataframe(
        table,
        width="stretch",
        hide_index=True
    )

    st.download_button(
        "Download Exercise History (CSV)",
        table.to_csv(index=False).encode("utf-8"),
        file_name="exercise_history.csv",
        mime="text/csv",
        disabled=table.empty
    )

# ---------------- AI MEAL AND EXERCISE LOGGING ----------------

def review_foods(foods, draft, revision):
    """The review section of the foods. Returns (resolved, preview, incomplete): the items to save, the table to show, and whether an item
    is still unfinished."""
    by_id = {int(f["food_id"]): f for f in foods}
    st.subheader("Review detected foods")
    resolved, preview, incomplete = [], [], False
    for i, item in enumerate(draft["items"]):
        key = f"meal_{revision}_{i}"
        st.markdown(f"**Item {i+1}**")
        st.write(item["food_name"])
        if st.checkbox("Skip this item", key=key+"_skip"):
            continue
        matches = match_food(item["food_name"], foods)
        ids = [int(f["food_id"]) for f in matches]
        if len(ids) != 1:
            st.info("Choose the correct food from the database.")
        options = [None] + ids + [k for k in by_id if k not in ids]
        selected = st.selectbox("Food", options, index=1 if len(ids) == 1 else 0,
            format_func=lambda k: "Select a food" if k is None else by_id[k]["food_name"], key=key+"_food")
        grams = st.number_input("Quantity (grams)", min_value=0.0, max_value=10000.0,
            value=float(item["quantity_g"] or 0), step=1.0, format="%.2f", key=key+"_grams")
        if selected is None or grams < 0.01:
            incomplete = True
            st.warning("Select a food and enter a positive quantity, or skip this item.")
            continue
        grams = round(grams, 2)
        row = by_id[selected]
        nutrients = calculate_nutrients(row, grams)
        resolved.append({"food_id": selected, "quantity_g": grams})
        preview.append({"Food": row["food_name"], "Grams": grams, **{k: float(v) for k, v in nutrients.items()}})
    if preview:
        st.subheader("Nutrition preview")
        st.dataframe(pd.DataFrame(preview), hide_index=True, width="stretch")
        st.metric("Estimated calories", f"{sum(r['calories_kcal'] for r in preview):.2f} kcal")
        st.caption("Final nutrition values are calculated by PostgreSQL when saved.")
    return resolved, preview, incomplete


def review_exercises(exercises, draft, revision):
    """The review section of the exercises, the same pattern as the foods: the name is matched with match_food on the exercise table,
    the duration is a number input in minutes, and every item can be skipped. Returns (resolved, preview, incomplete).
    No calories are calculated here: the database does it when the exercise is saved."""
    by_id = {int(e["exercise_id"]): e for e in exercises}
    st.subheader("Review detected exercises")
    resolved, preview, incomplete = [], [], False
    for i, item in enumerate(draft["exercises"]):
        key = f"exercise_{revision}_{i}"
        st.markdown(f"**Exercise {i+1}**")
        st.write(item["exercise_name"])
        if st.checkbox("Skip this exercise", key=key+"_skip"):
            continue
        matches = match_food(item["exercise_name"], exercises, "exercise_name")
        ids = [int(e["exercise_id"]) for e in matches]
        if len(ids) != 1:
            st.info("Choose the correct exercise from the database.")
        options = [None] + ids + [k for k in by_id if k not in ids]
        selected = st.selectbox("Exercise", options, index=1 if len(ids) == 1 else 0,
            format_func=lambda k: "Select an exercise" if k is None else by_id[k]["exercise_name"], key=key+"_exercise")
        minutes = st.number_input("Duration (minutes)", min_value=0.0, max_value=float(assistant.MAX_MINUTES),
            value=float(item["duration_min"] or 0), step=1.0, format="%.1f", key=key+"_minutes")
        if selected is None or minutes < 0.1:
            incomplete = True
            st.warning("Select an exercise and enter a positive duration, or skip this exercise.")
            continue
        minutes = round(minutes, 1)
        resolved.append({"exercise_id": selected, "duration_min": minutes})
        preview.append({"Exercise": by_id[selected]["exercise_name"], "Minutes": minutes, "MET": float(by_id[selected]["met_value"])})
    if preview:
        st.subheader("Exercise preview")
        st.dataframe(pd.DataFrame(preview), hide_index=True, width="stretch")
        st.caption("The calories burned are an estimate (MET x your weight x hours), calculated by PostgreSQL when saved.")
    return resolved, preview, incomplete


def go_to_profile():
    st.session_state.navigation = "👤 My Profile"


def save_entry(user_id, text, foods, exercises):
    """Save the meal and the exercise with the two functions of the terminal (db.save_meal, db.save_exercise), each one alone, so that a
    failure of one never removes the other. Returns {"meal": (state, message), "exercise": (state, message)} for the parts that were given;
    state is "saved", "failed" (nothing was saved: it can be tried again) or "unknown" (the save could not be verified)."""
    done = {}
    if foods:
        try:
            with db.connect() as conn:
                status, error, entries = db.save_meal(conn, user_id, text, foods)
            if status == "PROCESSED":
                done["meal"] = ("saved", f"Meal saved: {sum(e['calories_kcal'] for e in entries):.2f} kcal. Open Overview or Meal History.")
            else:
                done["meal"] = ("failed", "The meal was not saved. Review the selected foods and quantities.")
        except Exception as error:
            logger.error("Saving a meal failed", exc_info=error)
            done["meal"] = ("unknown", "The save of the meal could not be verified. Check Meal History before trying again.")
    if exercises:
        try:
            with db.connect() as conn:
                status, error, entries = db.save_exercise(conn, user_id, text, exercises)
            if status == "PROCESSED":
                burned = sum(e["calories_burned_kcal"] for e in entries)
                done["exercise"] = ("saved", f"Exercise saved: {burned:.2f} kcal burned (estimate, calculated by the database). "
                                             "Open Exercise History.")
            else:
                done["exercise"] = ("failed", "The exercise was not saved. Review the selected exercise and duration. "
                                              "The meal (if any) is not affected.")
        except Exception as error:
            logger.error("Saving an exercise failed", exc_info=error)
            done["exercise"] = ("unknown", "The save of the exercise could not be verified. Check Exercise History before trying again.")
    return done


def ai_meal():
    st.title("✨ Fitness Assistant")
    st.caption("Describe your meal and exercise. Only the description is sent to Gemini.")
    with st.form("analyse_meal and exercise"):
        text = st.text_area("What did you eat and what is your activity?", max_chars=2000,
                            placeholder="I ate 150g banana and 100g apple and I ran for 30 minutes.")
        analyse = st.form_submit_button("Analyse Meal")
    if analyse:
        st.session_state.pop("meal_draft", None)
        st.session_state.pop("meal_notice", None)
        if not text.strip():
            st.warning("Enter a meal description.")
        else:
            try:
                with st.spinner("Analysing meal and exercise..."):
                    items, exercise_items = assistant.extract_items(text.strip())
                if items or exercise_items:
                    st.session_state.meal_revision = st.session_state.get("meal_revision", 0) + 1
                    st.session_state.meal_draft = {"text": text.strip(), "items": items, "exercises": exercise_items}
                else:
                    st.info("No foods or exercises detected. Try another description.")
            except assistant.AssistantError as error:
                st.error(str(error))
    for state, message in st.session_state.pop("meal_notice", None) or []:
        (st.success if state == "saved" else st.error)(message)
    draft = st.session_state.get("meal_draft")
    if not draft:
        return
    revision = st.session_state.meal_revision
    st.write(draft["text"])
    with db.connect() as conn:
        foods = db.load_foods(conn) if draft["items"] else []
        exercises = db.load_exercises(conn) if draft["exercises"] else []
        weight = db.get_profile(conn, st.session_state.user_id)["weight_kg"]
    if draft["items"] and not foods:
        st.warning("Food database is empty.")
        return
    if draft["exercises"] and not exercises:
        st.warning("Exercise database is empty.")
        return
    resolved_foods, resolved_exercises, incomplete = [], [], False
    if draft["items"]:
        resolved_foods, _, incomplete = review_foods(foods, draft, revision)
    if draft["exercises"]:
        resolved_exercises, _, unfinished = review_exercises(exercises, draft, revision)
        incomplete = incomplete or unfinished
    no_weight = bool(resolved_exercises) and weight is None
    if no_weight:
        st.warning("Your profile has no weight, and the calories burned need it. Add your weight in My Profile first, or skip the exercise. "
                   "Nothing is saved until then.")
        st.button("Open My Profile", on_click=go_to_profile)
    left, right = st.columns(2)
    if left.button("Confirm & Save", type="primary", disabled=incomplete or no_weight or not (resolved_foods or resolved_exercises)):
        # Consume the draft before writing so a rerun cannot resubmit it.
        st.session_state.pop("meal_draft", None)
        done = save_entry(st.session_state.user_id, draft["text"], resolved_foods, resolved_exercises)
        st.session_state.meal_notice = list(done.values())
        retry = {"text": draft["text"], "items": draft["items"] if done.get("meal", ("",))[0] == "failed" else [],
                 "exercises": draft["exercises"] if done.get("exercise", ("",))[0] == "failed" else []}
        if retry["items"] or retry["exercises"]:        # only the part that failed stays in the review; what was saved is never saved twice
            st.session_state.meal_draft = retry        # same revision: the choices the user made stay in the widgets
        if "exercise" in done:
            cached_heart_report.clear()                 # the Heart Rate and Coach pages remember their data for 5 minutes
            cached_comparison.clear()
        st.rerun()
    if right.button("Cancel"):
        st.session_state.pop("meal_draft", None)
        st.rerun()


# ---------------- FITNESS ACTIVITY ----------------

def fitness_activity():

    st.title("💪 Fitness Activity")

    st.caption(
        "Exercise reference table. MET describes the intensity of an activity."
    )

    with db.connect() as conn:
        exercises = db.load_exercises(conn)

    st.metric("Available Exercises", len(exercises))

    if not exercises:
        st.info("No exercises available.")
        return

    search = st.text_input(
        "Search exercise",
        key="fitness_activity_search"
    )

    df = pd.DataFrame(exercises)

    filtered = df[
        df["exercise_name"].str.contains(
            search,
            case=False,
            regex=False,
            na=False
        )
    ].copy()

    filtered["met_value"] = pd.to_numeric(
        filtered["met_value"]
    )

    columns = {
        "exercise_id": "Exercise ID",
        "exercise_name": "Exercise Name",
        "met_value": "MET Value",
        "source": "Source"
    }

    if filtered.empty:
        st.info("No exercises match your search.")

    st.dataframe(
        filtered[list(columns)].rename(columns=columns),
        width="stretch",
        hide_index=True
    )

# ---------------- PROFILE AND GOALS ----------------

ACTIVITY = ["sedentary", "light", "moderate", "active", "very_active"]
GOALS = {"lose_weight": "Lose weight", "gain_muscle": "Gain muscle", "maintain": "Maintain weight"}

SEXES = [None, "male", "female"]


def my_profile():
    st.title("👤 My Profile")
    with db.connect() as conn:
        profile = db.get_profile(conn, st.session_state.user_id)
    with st.form("profile_form"):
        age = st.number_input("Age", min_value=10, max_value=120, value=profile["age"])
        sex = st.selectbox("Sex (used only for the calorie estimate)", SEXES, index=SEXES.index(profile["sex"]),
                           format_func=lambda x: x.title() if x else "Not set")
        height = st.number_input("Height (cm)", min_value=80.0, max_value=250.0,
            value=float(profile["height_cm"]) if profile["height_cm"] is not None else None)
        weight = st.number_input("Weight (kg)", min_value=20.0, max_value=400.0,
            value=float(profile["weight_kg"]) if profile["weight_kg"] is not None else None)
        target_weight = st.number_input("Target weight (kg)", min_value=30.0, max_value=300.0,
            value=float(profile["target_weight_kg"]) if profile["target_weight_kg"] is not None else None)
        options = [None] + ACTIVITY
        activity = st.selectbox("Activity level", options, index=options.index(profile["activity_level"]),
            format_func=lambda x: x.replace("_", " ").title() if x else "Not set")
        save = st.form_submit_button("Save Profile")
    if save:
        with db.connect() as conn:
            db.update_profile(conn, st.session_state.user_id, age=age, sex=sex, height_cm=height, weight_kg=weight,
                              target_weight_kg=target_weight, activity_level=activity)
            profile = db.get_profile(conn, st.session_state.user_id)
        st.success("Profile saved.")
    show_target(profile)


def my_goals():
    st.title("🎯 Fitness Expectation")
    with db.connect() as conn:
        profile = db.get_profile(conn, st.session_state.user_id)
    options = [None] + list(GOALS)
    with st.form("goal_form"):
        goal = st.radio("Fitness goal", options, index=options.index(profile["goal"]),
                        format_func=lambda x: GOALS.get(x, "Not set"), key="goal_choice")
        save = st.form_submit_button("Save Goal")
    if save:
        with db.connect() as conn:
            db.update_profile(conn, st.session_state.user_id, goal=goal)
            profile = db.get_profile(conn, st.session_state.user_id)
        st.success("Goal saved.")
    show_target(profile)
    st.caption("Your goal is stored in PostgreSQL. It moves the calorie target: lose weight -500 kcal, gain muscle +300 kcal, "
               "maintain weight 0 kcal, from your estimated daily energy use.")


# ---------------- MAIN APPLICATION ----------------

# ---------------- GOAL, HEART RATE AND COACH (T43) ----------------
# These pages call the same functions as the terminal commands /ask, /heartrate, /recommend and /compare. Every query has a user filter
# (the comparison has the filter of a group); the queries on the big tables are cached for 5 minutes (st.cache_data), keyed by user and day.

CACHE_SECONDS = 300
MAX_WEIGHTS = 730                    # two years of weights at most


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def cached_weights(user_id):
    """[(date, kg)] of the latest weights of one user, oldest first."""
    with db.connect() as conn:
        return [(row["logged_on"], float(row["weight_kg"])) for row in db.get_weights(conn, user_id, limit=MAX_WEIGHTS)]


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def cached_heart_report(user_id, age, days, day):
    """heart_rate.build_report for the last `days` days; `age` and `day` are only part of the cache key (and the age is used for the zones)."""
    with db.connect() as conn:
        return heart_rate.build_report(conn, user_id, {"age": age}, day, days)


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def cached_comparison(user_id, goal, age, day):
    """compare.compare for the group of the user (same goal and age band)."""
    with db.connect() as conn:
        return compare.compare(conn, user_id, {"goal": goal, "age": age}, day)


def lines_box(lines):
    """Show the lines printed by a terminal function (a list of strings) as one block of text."""
    if lines:
        st.markdown("\n".join(lines))


def goal_page():
    st.title("📈 Goal")
    user_id = st.session_state.user_id
    today = stats.today_berlin()
    with db.connect() as conn:
        profile = db.get_profile(conn, user_id)
        baseline, baseline_problem = whatif.build_scenario(conn, user_id, profile)
    weights = cached_weights(user_id)
    chart = st.container()                        # filled after the form, so that a what-if shows in the same run

    # Save today's weight (the same table as /weight)
    with st.expander("Save today's weight"):
        with st.form("weight_form"):
            kg = st.number_input("Weight today (kg)", min_value=20.0, max_value=400.0, step=0.1,
                                 value=float(weights[-1][1]) if weights else None)
            if st.form_submit_button("Save weight") and kg:
                with db.connect() as conn:
                    db.log_weight(conn, user_id, kg, today)
                cached_weights.clear()
                st.success("Weight saved.")
                st.rerun()

    # What-if without the AI: two numbers, the same functions as /ask
    st.subheader("What if...?")
    problem = whatif.profile_problem(profile)
    lines, lines_model, forecasts, scenario = [], [], [], None
    if problem:
        st.info(web_text(problem))
    else:
        default_kcal = round(baseline.kcal) if baseline else round(float(targets.maintenance_kcal(profile)))
        with st.form("whatif_form"):
            kcal = st.number_input("Calories per day", min_value=100, max_value=whatif.MAX_KCAL, value=default_kcal, step=50)
            minutes = st.number_input("Extra exercise (minutes per day)", min_value=0, max_value=whatif.MAX_EXTRA_MIN, value=0, step=5)
            use_model = st.checkbox("Also use the machine-learning model (TabPFN; the first time can take a minute)")
            calculate = st.form_submit_button("Calculate")
        if calculate:
            with db.connect() as conn:
                scenario, scenario_problem = whatif.build_scenario(conn, user_id, profile, float(kcal), float(minutes))
                if scenario_problem:
                    st.info(scenario_problem)
                else:
                    lines.append(whatif.assumptions_line(profile, scenario, source="the form"))
                    lines.append("Estimate (formula): " + goal_eta_text(scenario))
                    if use_model:
                        try:
                            with st.spinner("Calculating with the model..."):
                                result = whatif.model_forecast(conn, profile, scenario, lambda text: None)
                            lines_model.append("Estimate (model): " + whatif._model_line(result))
                            forecasts.append(("What-if (model)", goal_chart.model_forecast_points(
                                today, profile["weight_kg"], result.trajectory), goal_chart.TEAL))
                        except whatif.ModelUnavailable as error:
                            lines_model.append(f"Estimate (model): not available ({error}).")
            if scenario:
                forecasts.insert(0, ("What-if (formula)", goal_chart.straight_forecast(
                    today, profile["weight_kg"], profile["target_weight_kg"], scenario.formula.weeks), goal_chart.BLUE))
        lines_box(lines + lines_model)

    # The chart: history, target, forecast of the habits and the what-if
    if baseline and not problem:
        forecasts.insert(0, ("Forecast at your average intake (formula)", goal_chart.straight_forecast(
            today, profile["weight_kg"], profile["target_weight_kg"], baseline.formula.weeks), goal_chart.ORANGE))
    with chart:
        if not weights:
            st.info("No weight history yet. Save your first weight below, or use /weight in the terminal app.")
        target = profile["target_weight_kg"]
        if weights or any(points for _, points, _ in forecasts):
            st.plotly_chart(goal_chart.weight_figure(weights, target, forecasts), width="stretch")
        if target is None:
            st.info("Your profile has no target weight. Set it in My Profile to see the target line and the forecast.")
        elif baseline is None and not problem:
            st.info(NO_HABITS_WEB if baseline_problem == whatif.NO_HABITS_MESSAGE else web_text(baseline_problem))
        elif baseline and not problem:
            st.caption("Estimate at your average intake (formula): " + goal_eta_text(baseline))
        st.caption("The forecast starts at the weight of your profile and is an estimate, not medical advice.")

    # Ask: the same code as /ask (the AI only turns the question into numbers)
    st.subheader("Ask")
    st.caption("A what-if question in plain words, for example: If I eat 1800 kcal a day, when will I reach my target? "
               "Only the question is sent to Gemini, and it only turns it into numbers.")
    with st.form("ask_form"):
        question = st.text_input("Your question", max_chars=whatif.MAX_QUESTION_CHARS)
        asked = st.form_submit_button("Ask")
    if asked:
        if not question.strip():
            st.warning("Type a question first.")
        else:
            answer_lines = []
            with st.spinner("Thinking..."):
                with db.connect() as conn:
                    whatif.answer(conn, user_id, question, answer_lines.append)
            lines_box(answer_lines)


def goal_eta_text(scenario):
    return goal_eta.format_goal_eta(scenario.formula)


NO_HABITS_WEB = ("There are not enough meals in the last 14 days (at least 3 days) for a forecast at your average intake. "
                 "Log your meals, or use the form below to try a number of calories.")


def web_text(message):
    """A message written for the terminal, said for the web page (no slash commands)."""
    return message.replace("Run /profile", "Open My Profile").replace("/profile", "My Profile").replace(", then ask again", "")


def heart_rate_page():
    st.title("❤️ Heart Rate")
    user_id = st.session_state.user_id
    with db.connect() as conn:
        profile = db.get_profile(conn, user_id)
    choice = st.selectbox("Period", ["Last 7 days", "Last 14 days", "Last 30 days"])
    days = int(choice.split()[1])
    report = cached_heart_report(user_id, profile["age"], days, stats.today_berlin())
    if not report.has_data:
        st.info(heart_rate.NO_DATA_MESSAGE)
        return
    rows = report.days
    if rows:
        avg = sum(float(r["avg_bpm"]) * r["readings"] for r in rows) / sum(r["readings"] for r in rows)
        resting = [float(r["resting_bpm"]) for r in rows if r["resting_bpm"] is not None]
        c1, c2, c3 = st.columns(3)
        c1.metric("Average BPM", f"{avg:.1f}")
        c2.metric("Resting BPM (average of the days)", f"{sum(resting) / len(resting):.1f}" if resting else "-")
        c3.metric("Highest BPM", max(r["max_bpm"] for r in rows))
    figure = heart_rate.heart_rate_figure(report, st.session_state.username)
    st.pyplot(figure)
    plt.close(figure)

    st.subheader("Daily")
    st.dataframe(pd.DataFrame([{"Day": f"{r['day']:%a %d %b}", "Average": round(float(r["avg_bpm"]), 1),
                                "Resting": None if r["resting_bpm"] is None else round(float(r["resting_bpm"]), 1),
                                "Highest": r["max_bpm"], "Readings": r["readings"]} for r in rows]),
                 hide_index=True, width="stretch")
    st.subheader("Last exercise sessions")
    if report.sessions:
        st.dataframe(pd.DataFrame([{"Start": f"{s['start']:%a %d %b %H:%M}", "Exercise": s["name"], "Minutes": s["duration_min"],
                                    "Average BPM": None if s["avg_bpm"] is None else round(float(s["avg_bpm"]), 1), "Highest BPM": s["max_bpm"], "Readings": s["readings"]}
                                   for s in reversed(report.sessions[-10:])]), hide_index=True, width="stretch")
    else:
        st.caption("No exercise sessions in this period.")
    st.subheader("Time in heart-rate zones")
    if report.max_hr is None:
        st.info("Heart-rate zones need your age: set it in My Profile.")
    elif any(report.zone_minutes):
        st.dataframe(pd.DataFrame({"Zone": [name for name, _ in heart_rate.ZONES],
                                   "Minutes": [round(m, 1) for m in report.zone_minutes]}), hide_index=True, width="stretch")
        st.caption(f"Maximum heart rate {report.max_hr:g} bpm = 220 - age. {heart_rate.APPROXIMATION}.")
    else:
        st.caption("No heart-rate readings during exercise sessions in this period.")
    st.caption(f"({heart_rate.LABEL})")


def coach_page():
    st.title("🧑‍🏫 Coach")
    user_id = st.session_state.user_id
    with db.connect() as conn:
        profile = db.get_profile(conn, user_id)

    st.subheader("Suggestions")
    st.caption("Foods and exercises chosen from our lists for the last 14 days. A summary (no name, no single meal) is sent to Gemini; "
               "the AI can only pick names from our lists.")
    key = f"coach_lines_{user_id}"
    if st.button("Get suggestions", type="primary"):
        lines = []
        with st.spinner("Thinking..."):
            with db.connect() as conn:
                recommend.recommend(conn, user_id, lines.append)
        st.session_state[key] = lines
    lines_box(st.session_state.get(key))

    st.subheader("How you compare with similar users")
    if profile["goal"] is None or compare.age_band(profile["age"]) is None:
        st.info(compare.NO_PROFILE_MESSAGE.replace("Use /goal and /profile first, then try /compare again.",
                                                   "Set them in Fitness Expectation and My Profile."))
        return
    report = cached_comparison(user_id, profile["goal"], profile["age"], stats.today_berlin())
    if not report.has_data:
        st.info(compare.NO_DATA_MESSAGE.replace(" and try /compare again", ""))
        return
    lines = compare.format_report(report)
    st.write(lines[0])
    for measure in report.measures:
        if measure.shown:
            st.write(compare.sentence(measure, report.goal))
            st.progress(measure.percent / 100, text=f"{measure.percent}% of {measure.others} other similar users have a lower value")
        else:
            st.caption(f"{compare._title(measure.key)}: not shown, {measure.reason}.")
    if not report.any_shown:
        st.info(lines[-1])
    else:
        st.caption(f"({compare.LABEL})")


PAGES = {
    "🏠 Overview": overview,
    "📈 Goal": goal_page,
    "❤️ Heart Rate": heart_rate_page,
    "🧑‍🏫 Coach": coach_page,
    "✨ Log Meal and Activity": ai_meal,
    "📋 Meal History": meal_history,
    "🏃 Exercise History": exercise_history,
    "🥑 Food Basket": food_database,
    "💪 Fitness Activity": fitness_activity,
    "👤 My Profile": my_profile,
    "🎯 Fitness Expectation": my_goals,
}


def run_page(page):
    """Run one page. An error is logged with its traceback and shown (see report_error); it never hides the real cause."""
    try:
        page()
    except Exception as error:
        report_error(error)


def main():

    setup()

    if st.session_state.user_id is None:
        authentication()
        return

    with st.sidebar:

        st.title("🥗 NutriFit AI")

        st.success(
            f"Logged in as {st.session_state.username}"
        )

        page = st.radio("Navigation", list(PAGES), key="navigation")

        st.divider()

        if st.button(
            "Logout", width="stretch"
        ):
            st.session_state.clear()
            st.rerun()

    run_page(PAGES[page])


if __name__ == "__main__":          # Streamlit runs the script as __main__; importing app (tests) does not start the page
    main()
