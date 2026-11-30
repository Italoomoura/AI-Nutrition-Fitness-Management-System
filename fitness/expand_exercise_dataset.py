import pandas as pd

# Load the existing exercise dataset
file_path = "fitness/exercise_data.csv"
df = pd.read_csv(file_path)

# Additional exercises
new_exercises = [
    ("Slow jogging", "Running", "Light", 4.5),
    ("Running 5 km/h", "Running", "Moderate", 5.5),
    ("Running 8 km/h", "Running", "Moderate", 8.3),
    ("Running 10 km/h", "Running", "Vigorous", 9.8),
    ("Running 12 km/h", "Running", "Vigorous", 11.5),
    ("Walking uphill", "Walking", "Moderate", 5.3),
    ("Walking downhill", "Walking", "Light", 3.8),
    ("Power walking", "Walking", "Moderate", 6.0),
    ("Cycling uphill", "Cycling", "Vigorous", 8.5),
    ("Stationary cycling light", "Cycling", "Light", 3.5),
    ("Stationary cycling moderate", "Cycling", "Moderate", 6.8),
    ("Stationary cycling vigorous", "Cycling", "Vigorous", 10.5),
    ("Swimming freestyle slow", "Swimming", "Moderate", 5.8),
    ("Swimming freestyle fast", "Swimming", "Vigorous", 9.8),
    ("Swimming backstroke", "Swimming", "Moderate", 5.3),
    ("Swimming breaststroke", "Swimming", "Moderate", 5.3),
    ("Water aerobics", "Swimming", "Moderate", 5.5),
    ("Water jogging", "Swimming", "Vigorous", 8.0),
    ("Push-ups", "Strength", "Vigorous", 8.0),
    ("Pull-ups", "Strength", "Vigorous", 8.0),
    ("Bodyweight squats", "Strength", "Moderate", 5.0),
    ("Lunges", "Strength", "Moderate", 5.0),
    ("Plank", "Strength", "Moderate", 3.5),
    ("Mountain climbers", "Conditioning", "Vigorous", 8.0),
    ("Burpees", "Conditioning", "Vigorous", 10.0),
    ("Jumping jacks", "Conditioning", "Vigorous", 8.0),
    ("High knees", "Conditioning", "Vigorous", 8.0),
    ("Stair climbing", "Conditioning", "Vigorous", 8.8),
    ("Stair walking", "Conditioning", "Moderate", 4.0),
    ("Box jumps", "Conditioning", "Vigorous", 8.0),
    ("Weightlifting light", "Strength", "Light", 3.0),
    ("Weightlifting moderate", "Strength", "Moderate", 5.0),
    ("Weightlifting vigorous", "Strength", "Vigorous", 6.0),
    ("Bench press", "Strength", "Moderate", 5.0),
    ("Deadlifts", "Strength", "Vigorous", 6.0),
    ("Leg press", "Strength", "Moderate", 5.0),
    ("Dumbbell training", "Strength", "Moderate", 5.0),
    ("Resistance band training", "Strength", "Light", 3.5),
    ("Circuit training", "Conditioning", "Vigorous", 8.0),
    ("Hiking", "Outdoor", "Moderate", 6.0),
    ("Hiking uphill", "Outdoor", "Vigorous", 7.5),
    ("Mountain hiking", "Outdoor", "Vigorous", 8.0),
    ("Rock climbing", "Outdoor", "Vigorous", 8.0),
    ("Gardening", "Outdoor", "Light", 3.5),
    ("Lawn mowing", "Outdoor", "Moderate", 5.5),
    ("Football", "Sports", "Vigorous", 7.0),
    ("Basketball", "Sports", "Vigorous", 8.0),
    ("Tennis singles", "Sports", "Vigorous", 8.0),
    ("Tennis doubles", "Sports", "Moderate", 5.0),
    ("Badminton", "Sports", "Moderate", 5.5),
    ("Volleyball", "Sports", "Moderate", 4.0),
    ("Table tennis", "Sports", "Moderate", 4.0),
    ("Boxing training", "Sports", "Vigorous", 9.0),
    ("Kickboxing", "Sports", "Vigorous", 10.0),
    ("Martial arts", "Sports", "Vigorous", 10.0),
    ("Dance", "Dance", "Moderate", 5.0),
    ("Aerobic dance", "Dance", "Vigorous", 7.3),
    ("Zumba", "Dance", "Vigorous", 7.5),
    ("Salsa dancing", "Dance", "Moderate", 5.5),
    ("Hatha yoga", "Yoga", "Light", 2.3),
    ("Power yoga", "Yoga", "Moderate", 4.0),
    ("Vinyasa yoga", "Yoga", "Moderate", 4.0),
    ("Pilates", "Yoga", "Moderate", 3.0),
    ("Stretching", "Flexibility", "Light", 2.3),
    ("Tai chi", "Flexibility", "Light", 3.0),
    ("Rowing machine light", "Cardio", "Moderate", 5.0),
    ("Rowing machine vigorous", "Cardio", "Vigorous", 8.5),
    ("Elliptical light", "Cardio", "Moderate", 5.0),
    ("Elliptical vigorous", "Cardio", "Vigorous", 8.0),
    ("Skiing downhill", "Sports", "Vigorous", 8.0),
    ("Cross-country skiing", "Sports", "Vigorous", 9.0),
    ("Skating", "Sports", "Moderate", 7.0),
    ("Roller skating", "Sports", "Moderate", 7.0),
    ("Jump rope slow", "Conditioning", "Moderate", 8.0),
    ("Jump rope fast", "Conditioning", "Vigorous", 12.0),
    ("Cleaning house", "Household", "Light", 3.0),
    ("Sweeping", "Household", "Light", 3.3),
    ("Mopping floors", "Household", "Moderate", 3.5),
    ("Vacuum cleaning", "Household", "Moderate", 3.5),
    ("Washing windows", "Household", "Moderate", 3.5),
    ("Car washing", "Household", "Moderate", 4.0),
    ("Walking with dog", "Walking", "Moderate", 3.5),
    ("Walking carrying load", "Walking", "Vigorous", 6.5),
    ("Walking on sand", "Walking", "Moderate", 4.5),
    ("Walking with stroller", "Walking", "Light", 3.0),
    ("Running stairs", "Conditioning", "Vigorous", 9.0),
    ("Sprint running", "Running", "Vigorous", 12.0),
    ("Treadmill walking", "Walking", "Moderate", 4.0),
    ("Treadmill running", "Running", "Vigorous", 8.0),
    ("Fitness training", "Conditioning", "Moderate", 5.0),
    ("Functional training", "Conditioning", "Vigorous", 7.0),
    ("Core training", "Strength", "Moderate", 4.0),
    ("Abdominal exercises", "Strength", "Moderate", 4.0),
    ("Glute bridges", "Strength", "Light", 3.5),
    ("Squat jumps", "Conditioning", "Vigorous", 8.0),
    ("Lateral lunges", "Strength", "Moderate", 4.5),
    ("Step aerobics low impact", "Dance", "Moderate", 5.0),
    ("Step aerobics high impact", "Dance", "Vigorous", 8.0),
    ("Leisure walking", "Walking", "Light", 2.5),
]

# Prevent duplicate exercise names
existing_names = set(df["exercise_name"].str.lower())

new_rows = []

for name, category, intensity, met in new_exercises:
    if name.lower() not in existing_names:
        new_rows.append({
            "exercise_id": len(df) + len(new_rows) + 1,
            "exercise_name": name,
            "category": category,
            "intensity": intensity,
            "met_value": met,
            "duration_minutes": 30,
            "source_name": "2024 Adult Compendium",
            "source_code": "Estimated MET reference",
            "source_url": "https://pacompendium.com/",
            "estimated_calories": round(met * 3.5 * 70 / 200 * 30, 2)
        })

# Combine datasets
new_df = pd.DataFrame(new_rows)
expanded_df = pd.concat([df, new_df], ignore_index=True)

# Save the expanded dataset
expanded_df.to_csv(file_path, index=False)

# Validation
print("=" * 50)
print("EXERCISE DATASET EXPANSION")
print("=" * 50)
print("Original records:", len(df))
print("New exercises added:", len(new_df))
print("Total records:", len(expanded_df))
print("Duplicate exercise names:", expanded_df["exercise_name"].duplicated().sum())
print("Missing values:", expanded_df.isnull().sum().sum())
print("Unique IDs:", expanded_df["exercise_id"].nunique())
print("Dataset successfully saved!")