from app.database import Base, SessionLocal, engine
from app.models import Habit, WorkoutPlan


INITIAL_HABITS = [
    {"name": "05:50 da uyg'onish", "category": "discipline"},
    {"name": "Toza ovqatlanish (shakar va qovurilgan ovqatsiz)", "category": "nutrition"},
    {"name": "Kechki ovqatni 21:00 gacha yakunlash", "category": "nutrition"},
    {"name": "Soya bilan jang (shadowboxing)", "category": "sport"},
    {"name": "Kod yozish / ML amaliyoti", "category": "study"},
    {"name": "Kitob o'qish", "category": "study"},
    {"name": "22:00 da uyquga yotish", "category": "discipline"},
]

INITIAL_WORKOUTS = [
    # Dushanba — Yuqori tana (kalistenika)
    {"day_of_week": "monday", "exercise_name": "Turnik (pull-ups)", "target_value": "4x8"},
    {"day_of_week": "monday", "exercise_name": "Brus (parallel bar dips)", "target_value": "4x10"},
    {"day_of_week": "monday", "exercise_name": "Mushtda otjimaniya", "target_value": "4x15"},
    {"day_of_week": "monday", "exercise_name": "Planka", "target_value": "3x60 sek"},

    # Seshanba — Kardio va boks
    {"day_of_week": "tuesday", "exercise_name": "Yugurish + sprint (15s/45s)", "target_value": "10 min"},
    {"day_of_week": "tuesday", "exercise_name": "Soya bilan jang", "target_value": "4x3 min"},

    # Chorshanba — Oyoq va press
    {"day_of_week": "wednesday", "exercise_name": "Prisedaniya (squats)", "target_value": "4x20"},
    {"day_of_week": "wednesday", "exercise_name": "Vipad (lunges)", "target_value": "3x12 har oyoq"},
    {"day_of_week": "wednesday", "exercise_name": "Yotib oyoq ko'tarish (leg raises)", "target_value": "4x15"},
    {"day_of_week": "wednesday", "exercise_name": "Skruchivaniye (crunches)", "target_value": "3x20"},

    # Payshanba — Kardio va boks
    {"day_of_week": "thursday", "exercise_name": "Yugurish + sprint (15s/45s)", "target_value": "10 min"},
    {"day_of_week": "thursday", "exercise_name": "Soya bilan jang", "target_value": "4x3 min"},

    # Juma — Yuqori tana (kalistenika)
    {"day_of_week": "friday", "exercise_name": "Turnik (pull-ups)", "target_value": "4x8"},
    {"day_of_week": "friday", "exercise_name": "Brus (parallel bar dips)", "target_value": "4x10"},
    {"day_of_week": "friday", "exercise_name": "Mushtda otjimaniya", "target_value": "4x15"},
    {"day_of_week": "friday", "exercise_name": "Planka", "target_value": "3x60 sek"},

    # Shanba — Oyoq + boks
    {"day_of_week": "saturday", "exercise_name": "Prisedaniya (squats)", "target_value": "4x20"},
    {"day_of_week": "saturday", "exercise_name": "Soya bilan jang", "target_value": "3x3 min"},

    # Yakshanba — Tiklanish
    {"day_of_week": "sunday", "exercise_name": "Yengil cho'zilish va yurish", "target_value": "20 min"},
]


def seed_database():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        added_habits = 0
        for item in INITIAL_HABITS:
            exists = db.query(Habit).filter(Habit.name == item["name"]).first()
            if not exists:
                db.add(Habit(**item))
                added_habits += 1

        added_workouts = 0
        for w in INITIAL_WORKOUTS:
            exists = (
                db.query(WorkoutPlan)
                .filter(
                    WorkoutPlan.day_of_week == w["day_of_week"],
                    WorkoutPlan.exercise_name == w["exercise_name"],
                )
                .first()
            )
            if not exists:
                db.add(WorkoutPlan(**w))
                added_workouts += 1

        db.commit()
        print(f"Tayyor! Qo'shildi: {added_habits} ta odat, {added_workouts} ta mashq.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()