import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from assistant import assistant
from nutrition.etl import match_food, calculate_nutrients
from database import db
from analytics.dashboard import (
    write_dashboard,
    build_exercise_frame,
    build_daily_balance,
    build_exercise_by_type,
)
import tempfile
from pathlib import Path
import textwrap

st.set_page_config(
    page_title="NutriFit AI",
    page_icon="🥗",
    layout="wide"
)

# ---------------- SESSION ----------------

if "user_id" not in st.session_state:
    st.session_state.user_id = None

if "username" not in st.session_state:
    st.session_state.username = None


# ---------------- STYLING ----------------

st.markdown("""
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
""", unsafe_allow_html=True)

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

                except Exception:
                    st.error("Database connection failed.")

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

                    except Exception:
                        st.error("Registration failed.")


# ---------------- LOAD USER DATA ----------------

def load_user_data():

    with db.connect() as conn:

        entries = db.get_entries_for_dashboard(
            conn,
            st.session_state.user_id
        )

    df = pd.DataFrame(entries)

    if not df.empty:

        numeric_columns = [
            "quantity_g",
            "calories_kcal",
            "protein_g",
            "carbohydrates_g",
            "fat_g",
            "fibre_g"
        ]

        for col in numeric_columns:
            df[col] = pd.to_numeric(df[col])

        df["consumed_at"] = pd.to_datetime(
            df["consumed_at"], utc=True
        ).dt.tz_convert("Europe/Berlin")

        df["date"] = df["consumed_at"].dt.date

    return df


def load_exercise_data():
    """Load exercise records for the logged-in user."""
    with db.connect() as conn:
        entries = db.get_exercises_for_dashboard(
            conn,
            st.session_state.user_id
        )

    return build_exercise_frame(entries)


def render_exercise_balance(meals, exercises, start, end):
    """Display food intake and estimated exercise expenditure."""

    st.divider()
    st.subheader("Food & Exercise Balance")

    daily = build_daily_balance(
        meals, exercises, start, end
    )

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

def overview():
    df = load_user_data()
    exercises = load_exercise_data()

    today = pd.Timestamp.now(tz="Europe/Berlin").date()

    period = st.selectbox(
        "Select time period",
        ["Today", "Last 7 days", "Last 30 days", "All time"],
        index=2
    )

    start = today - pd.Timedelta(
        days={
            "Today": 0,
            "Last 7 days": 6,
            "Last 30 days": 29
        }.get(period, 0)
    )

    end = today


    if period == "All time":
        available_dates = []

        if not df.empty:
            available_dates.extend(df["date"].tolist())

        if not exercises.empty:
            available_dates.extend(exercises["date"].tolist())

        if available_dates:
            start = min(available_dates)
            end = max(available_dates)

    filtered = (
        df if df.empty
        else df[df["date"].between(start, end)]
    )

    filtered_exercises = exercises[
        exercises["date"].between(start, end)
    ].copy()

    # Dashboard header
    st.title(
        f"Nutrition Entries — {st.session_state.username}"
    )

    st.caption(
        f"{start:%a %d %b %Y} – "
        f"{end:%a %d %b %Y} · {period}"
    )

    # KPI cards
    total = (
        0 if filtered.empty
        else filtered["calories_kcal"].sum()
    )

    days = (
        0 if filtered.empty
        else filtered["date"].nunique()
    )

    average = total / days if days else 0

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Total calories (kcal)", f"{total:,.1f}")

    col2.metric(
        "Average per day (kcal)",
        f"{average:,.1f}"
    )

    col3.metric("Days logged", days)

    col4.metric("Total entries", len(filtered))

    st.caption(
        "Daily average is calculated over days with logged entries."
    )

    render_exercise_balance(
        filtered,
        filtered_exercises,
        start,
        end
    )

    # Empty dashboard
    if filtered.empty:
        if df.empty:
            with tempfile.TemporaryDirectory() as folder:
                path = write_dashboard(
                    [],
                    st.session_state.username,
                    Path(folder) / "empty.png"
                )
                st.image(path.read_bytes(), width="stretch")
        else:
            st.info("No meals and exercise recorded for this period. Try a longer period.")

        return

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
    daily = filtered.groupby("date")["calories_kcal"].sum()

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

        values = filtered[
            [
                "protein_g",
                "carbohydrates_g",
                "fat_g",
                "fibre_g"
            ]
        ].sum().values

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
        top = (
            filtered.groupby("food_name")["calories_kcal"]
            .sum()
            .nlargest(5)
            .sort_values()
        )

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

    df = load_user_data()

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

    df = load_exercise_data()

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
        "performed_at": "Date and time (Berlin)",
        "exercise_name": "Exercise name",
        "duration_min": "Duration (min)",
        "calories_burned_kcal": "Estimated calories burned (kcal)"
    }

    table = filtered[list(columns)].rename(
        columns=columns
    )

    table["Date and time (Berlin)"] = (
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

# ---------------- AI MEAL LOGGING ----------------

def ai_meal():
    st.title("✨ Fitness Assistant")
    st.caption("Describe your meal and Exercise. Only the meal and activity description is sent to Gemini.")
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
                    items = assistant.extract_foods(text.strip())
                if items:
                    st.session_state.meal_revision = st.session_state.get("meal_revision", 0) + 1
                    st.session_state.meal_draft = {"text": text.strip(), "items": items}
                else:
                    st.info("No foods detected. Try another description.")
            except assistant.AssistantError as error:
                st.error(str(error))
    notice = st.session_state.pop("meal_notice", None)
    if notice:
        st.success(notice)
    draft = st.session_state.get("meal_draft")
    if not draft:
        return
    with db.connect() as conn:
        foods = db.load_foods(conn)
    by_id = {int(f["food_id"]): f for f in foods}
    if not by_id:
        st.warning("Food database is empty.")
        return
    st.subheader("Review detected foods")
    st.write(draft["text"])
    resolved, preview = [], []
    incomplete = False
    for i, item in enumerate(draft["items"]):
        key = f"meal_{st.session_state.meal_revision}_{i}"
        st.markdown(f"**Item {i+1}**")
        st.write(item["food_name"])
        if st.checkbox("Skip this item", key=key+"_skip"):
            continue
        matches = match_food(item["food_name"], foods)
        ids = [int(f["food_id"]) for f in matches]
        if len(ids) != 1:
            st.info("Choose the correct food from the database.")
        options = [None] + ids + [k for k in by_id if k not in ids]
        selected = st.selectbox("Food", options, index=1 if len(ids)==1 else 0,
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
        preview.append({"Food": row["food_name"], "Grams": grams,
                        **{k: float(v) for k,v in nutrients.items()}})
    if preview:
        st.subheader("Nutrition preview")
        st.dataframe(pd.DataFrame(preview), hide_index=True, width="stretch")
        st.metric("Estimated calories", f"{sum(r['calories_kcal'] for r in preview):.2f} kcal")
        st.caption("Final nutrition values are calculated by PostgreSQL when saved.")
    left, right = st.columns(2)
    if left.button("Confirm & Save", type="primary", disabled=incomplete or not resolved):
        # Consume the draft before writing so a rerun cannot resubmit it.
        st.session_state.pop("meal_draft", None)
        try:
            with db.connect() as conn:
                status, error, entries = db.save_meal(conn, st.session_state.user_id, draft["text"], resolved)
            if status == "PROCESSED":
                st.session_state.meal_notice = f"Meal saved: {sum(e['calories_kcal'] for e in entries):.2f} kcal. Open Overview or Meal History."
                st.rerun()
            else:
                st.session_state.meal_draft = draft
                st.error("Meal was not saved. Review the selected foods and quantities.")
        except Exception:
            st.error("Save result could not be verified. Check Meal History before trying again.")
    if right.button("Cancel meal"):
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

def my_profile():
    st.title("👤 My Profile")
    with db.connect() as conn:
        profile = db.get_profile(conn, st.session_state.user_id)
    with st.form("profile_form"):
        age = st.number_input("Age", min_value=10, max_value=120, value=profile["age"])
        height = st.number_input("Height (cm)", min_value=80.0, max_value=250.0,
            value=float(profile["height_cm"]) if profile["height_cm"] is not None else None)
        weight = st.number_input("Weight (kg)", min_value=20.0, max_value=400.0,
            value=float(profile["weight_kg"]) if profile["weight_kg"] is not None else None)
        options = [None] + ACTIVITY
        activity = st.selectbox("Activity level", options, index=options.index(profile["activity_level"]),
            format_func=lambda x: x.replace("_", " ").title() if x else "Not set")
        save = st.form_submit_button("Save Profile")
    if save:
        with db.connect() as conn:
            db.update_profile(conn, st.session_state.user_id, age=age, height_cm=height,
                              weight_kg=weight, activity_level=activity)
        st.success("Profile saved.")


def my_goals():
    st.title("🎯 Fitness Expectation")
    with db.connect() as conn:
        profile = db.get_profile(conn, st.session_state.user_id)
    options = [None] + list(GOALS)
    with st.form("goal_form"):
        goal = st.radio("Fitness goal", options, index=options.index(profile["goal"]),
                        format_func=lambda x: GOALS.get(x, "Not set"))
        save = st.form_submit_button("Save Goal")
    if save:
        with db.connect() as conn:
            db.update_profile(conn, st.session_state.user_id, goal=goal)
        st.success("Goal saved.")
    st.caption("Your fitness goal is stored in PostgreSQL. Numeric calorie targets are not yet supported by the database schema.")


# ---------------- MAIN APPLICATION ----------------

def main():

    if st.session_state.user_id is None:
        authentication()
        return

    with st.sidebar:

        st.title("🥗 NutriFit AI")

        st.success(
            f"Logged in as {st.session_state.username}"
        )

        page = st.radio(
            "Navigation",
            [
                "🏠 Overview",
                "✨ Log Meal and Activity",
                "📋 Meal History",
                "🏃 Exercise History",
                "🥑 Food Basket",
                "💪 Fitness Activity",
                "👤 My Profile",
                "🎯 Fitness Expectation"
            ]
        )

        st.divider()

        if st.button(
            "Logout", width="stretch"
        ):
            st.session_state.clear()
            st.rerun()

    try:

        if page == "🏠 Overview":
            overview()

        elif page == "✨ Log Meal and Activity":
            ai_meal()

        elif page == "👤 My Profile":
            my_profile()

        elif page == "🎯 Fitness Expectation":
            my_goals()


        elif page == "📋 Meal History":
            meal_history()

        elif page == "🏃 Exercise History":
            exercise_history()

        elif page == "🥑 Food Basket":
            food_database()

        elif page == "💪 Fitness Activity":
            fitness_activity()

    except Exception:
        st.error("Unable to load data. Check your database connection.")


main()