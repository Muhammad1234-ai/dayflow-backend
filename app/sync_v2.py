from app.database import SessionLocal
from app.models import Habit, WorkoutPlan

CORE_HABITS = [
    ("Ertalabki mashg'ulot (06:00–06:40)", "sport"),
    ("2 litr toza suv", "water"),
    ("Toza ovqatlanish (shirinlik, xamir va zararli taomlarsiz)", "meal"),
    ("Sifatli uyqu (22:00–23:00 gacha yotish)", "sleep"),
]

# Joriy 3-hafta mashq rejasi (sportProgram.js bilan 100% mos)
STRENGTH_DAY = [
    ("Razminka", "5 daqiqa (06:00-06:05)"),
    ("Turnik", "3 × 4 marta"),
    ("Brus", "3 × 4-5 marta"),
    ("Otjimaniya", "3 × 7-8 marta"),
    ("Bolgarcha prisedaniye", "3 × 10 (har oyoqqa)"),
    ("Bir oyoqda ikra ko'tarish", "3 × 15 (har oyoqqa)"),
    ("Zaminka va cho'zilish", "3 daqiqa (06:37-06:40)"),
]

CARDIO_BOXING_DAY = [
    ("Razminka", "5 daqiqa (06:00-06:05)"),
    ("Yengil yugurish", "10 daq yengil temp + oxirida 3 × 15 son sprint"),
    ("Soya bilan jang (texnika)", "4 raund × 2 daq • Dam: 1 daq"),
    ("Skruchivaniye", "3 × 15 marta"),
    ("Yotib oyoq ko'tarish", "3 × 12 marta"),
    ("Tirsakda planka", "3 × 35 son"),
    ("Zaminka va cho'zilish", "3 daqiqa (06:37-06:40)"),
]

SATURDAY_DAY = [
    ("Razminka", "5 daqiqa (06:00-06:05)"),
    ("Yengil yugurish (15-20 daq)", "15-20 daqiqa yengil yugurish"),
    ("Erkin soya bilan jang (2 raund)", "2 raund × 2 daq • Dam: 1 daq"),
    ("Zaminka va cho'zilish", "3 daqiqa (06:37-06:40)"),
]

WEEK_PLAN = {
    "monday": STRENGTH_DAY,
    "tuesday": CARDIO_BOXING_DAY,
    "wednesday": STRENGTH_DAY,
    "thursday": CARDIO_BOXING_DAY,
    "friday": STRENGTH_DAY,
    "saturday": SATURDAY_DAY,
}


def sync_database():
    db = SessionLocal()
    try:
        # 1. Eski odatlarni nofaol qilish va faqat 4 ta asosiy odatni faollashtirish
        db.query(Habit).update({Habit.is_active: False})
        for name, category in CORE_HABITS:
            existing = db.query(Habit).filter(Habit.name == name).first()
            if existing:
                existing.category = category
                existing.is_active = True
            else:
                db.add(Habit(name=name, category=category, is_active=True))

        # 2. Eski mashqlarni nofaol qilish va yangi haftalik rejani yozish
        db.query(WorkoutPlan).update({WorkoutPlan.is_active: False})
        for day_of_week, exercises in WEEK_PLAN.items():
            for exercise_name, target_value in exercises:
                db.add(
                    WorkoutPlan(
                        week_number=3,
                        day_of_week=day_of_week,
                        exercise_name=exercise_name,
                        target_value=target_value,
                        is_active=True,
                    )
                )

        db.commit()
        active_habits = db.query(Habit).filter(Habit.is_active == True).count()
        active_workouts = db.query(WorkoutPlan).filter(WorkoutPlan.is_active == True).count()
        print(f"OK! Faol odatlar: {active_habits} ta, faol mashqlar: {active_workouts} ta.")
    finally:
        db.close()


if __name__ == "__main__":
    sync_database()