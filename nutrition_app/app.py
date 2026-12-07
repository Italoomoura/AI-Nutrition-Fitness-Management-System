
import streamlit as st
import pandas as pd
import plotly.express as px

from assistant import assistant
from nutrition.etl import match_food, calculate_nutrients
from database import db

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
    background-color: rgba(46, 160, 90, 0.08);
    border: 1px solid rgba(46, 160, 90, 0.25);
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
                    use_container_width=True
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
                    use_container_width=True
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


# ---------------- DASHBOARD ----------------

def overview():

    st.title(
        f"Welcome back, {st.session_state.username}! 👋"
    )

    st.caption("Your personal nutrition dashboard")

    df = load_user_data()

    if df.empty:

        cols = st.columns(5)

        for col, label in zip(
            cols,
            ["Calories", "Protein", "Carbs", "Fat", "Fibre"]
        ):
            col.metric(label, "0")

        st.info("No meals recorded yet. Use AI Log Meal to record your first meal.")
        return

    today = pd.Timestamp.now(
        tz="Europe/Berlin"
    ).date()

    period = st.selectbox(
        "Select time period",
        ["Today", "Last 7 days", "Last 30 days", "All time"], index=1
    )

    if period == "Today":
        filtered = df[df["date"] == today]

    elif period == "Last 7 days":
        start = today - pd.Timedelta(days=6)
        filtered = df[df["date"].between(start, today)]

    elif period == "Last 30 days":
        start = today - pd.Timedelta(days=29)
        filtered = df[df["date"].between(start, today)]

    else:
        filtered = df.copy()

    # KPI cards

    c1, c2, c3, c4, c5 = st.columns(5)

    c1.metric(
        "Calories",
        f"{filtered['calories_kcal'].sum():,.1f} kcal"
    )

    c2.metric(
        "Protein",
        f"{filtered['protein_g'].sum():,.1f} g"
    )

    c3.metric(
        "Carbohydrates",
        f"{filtered['carbohydrates_g'].sum():,.1f} g"
    )

    c4.metric(
        "Fat",
        f"{filtered['fat_g'].sum():,.1f} g"
    )

    c5.metric(
        "Fibre",
        f"{filtered['fibre_g'].sum():,.1f} g"
    )

    if filtered.empty:
        st.info("No meals recorded for this period.")
        return

    st.divider()

    # Interactive charts

    left, right = st.columns(2)

    with left:

        daily = filtered.groupby(
            "date", as_index=False
        )["calories_kcal"].sum()

        fig = px.bar(
            daily,
            x="date",
            y="calories_kcal",
            title="Daily Calorie Intake",
            labels={
                "date": "Date",
                "calories_kcal": "Calories (kcal)"
            },
            color_discrete_sequence=["#2EAD68"]
        )

        st.plotly_chart(
            fig, use_container_width=True
        )

    with right:

        macros = pd.DataFrame({
            "Nutrient": [
                "Protein",
                "Carbohydrates",
                "Fat"
            ],
            "Energy": [
                filtered["protein_g"].sum() * 4,
                filtered["carbohydrates_g"].sum() * 4,
                filtered["fat_g"].sum() * 9
            ]
        })

        fig = px.pie(
            macros,
            names="Nutrient",
            values="Energy",
            hole=0.55,
            title="Estimated Macro Energy Distribution",
            color_discrete_sequence=[
                "#3498DB",
                "#F4B942",
                "#9B59B6"
            ]
        )

        st.plotly_chart(
            fig, use_container_width=True
        )

    # Top foods

    top = filtered.groupby(
        "food_name", as_index=False
    )["calories_kcal"].sum()

    top = top.nlargest(10, "calories_kcal")

    fig = px.bar(
        top,
        x="calories_kcal",
        y="food_name",
        orientation="h",
        title="Top Foods by Calories",
        labels={
            "food_name": "Food",
            "calories_kcal": "Calories (kcal)"
        },
        color_discrete_sequence=["#2EAD68"]
    )

    fig.update_layout(
        yaxis={"categoryorder": "total ascending"}
    )

    st.plotly_chart(fig, use_container_width=True)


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
        use_container_width=True,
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

    st.title("🥑 Food Nutrition Database")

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
        use_container_width=True,
        hide_index=True
    )


# ---------------- AI MEAL LOGGING ----------------

def ai_meal():
    st.title("✨ AI Meal Assistant")
    st.caption("Describe your meal. Only the meal description is sent to Gemini.")
    with st.form("analyse_meal"):
        text = st.text_area("What did you eat?", max_chars=2000,
                            placeholder="I ate 150g banana and 100g apple")
        analyse = st.form_submit_button("Analyse Meal")
    if analyse:
        st.session_state.pop("meal_draft", None)
        st.session_state.pop("meal_notice", None)
        if not text.strip():
            st.warning("Enter a meal description.")
        else:
            try:
                with st.spinner("Analysing meal..."):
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
        st.dataframe(pd.DataFrame(preview), hide_index=True, use_container_width=True)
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
    st.title("🎯 My Goals")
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
                "✨ AI Log Meal",
                "📋 Meal History",
                "🥑 Food Database",
                "👤 My Profile",
                "🎯 My Goals"
            ]
        )

        st.divider()

        if st.button(
            "Logout", use_container_width=True
        ):
            st.session_state.clear()
            st.rerun()

    try:

        if page == "🏠 Overview":
            overview()

        elif page == "✨ AI Log Meal":
            ai_meal()

        elif page == "👤 My Profile":
            my_profile()

        elif page == "🎯 My Goals":
            my_goals()

        elif page == "📋 Meal History":
            meal_history()

        elif page == "🥑 Food Database":
            food_database()

    except Exception:
        st.error("Unable to load data. Check your database connection.")


main()
