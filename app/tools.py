from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app import models

TASHKENT_TZ = timezone(timedelta(hours=5))

DAY_ALIASES = {
    "monday": "monday", "dushanba": "monday",
    "tuesday": "tuesday", "seshanba": "tuesday",
    "wednesday": "wednesday", "chorshanba": "wednesday",
    "thursday": "thursday", "payshanba": "thursday",
    "friday": "friday", "juma": "friday",
    "saturday": "saturday", "shanba": "saturday",
    "sunday": "sunday", "yakshanba": "sunday",
}


def get_today_tashkent():
    return datetime.now(TASHKENT_TZ).date()


def create_agent_tools(db: Session):
    """Gemini Function Calling uchun 4 ta bazaviy tool ro'yxatini yaratadi."""

    def get_today_overview() -> dict:
        """Bugungi sana bo'yicha barcha faol odatlar, bajarilish holati va bugungi mashq rejasini qaytaradi."""
        today = get_today_tashkent()
        day_name = today.strftime("%A").lower()

        habits = (
            db.query(models.Habit)
            .filter(models.Habit.is_active == True)
            .order_by(models.Habit.id)
            .all()
        )
        logs = (
            db.query(models.DailyLog)
            .filter(models.DailyLog.log_date == today)
            .all()
        )
        log_map = {log.habit_id: log for log in logs}

        habit_list = []
        done_count = 0
        for h in habits:
            log = log_map.get(h.id)
            is_done = bool(log.completed) if log else False
            if is_done:
                done_count += 1
            habit_list.append({
                "habit_id": h.id,
                "name": h.name,
                "category": h.category,
                "completed": is_done,
                "notes": log.notes if log else None,
            })

        workouts = (
            db.query(models.WorkoutPlan)
            .filter(
                models.WorkoutPlan.day_of_week == day_name,
                models.WorkoutPlan.is_active == True,
            )
            .order_by(models.WorkoutPlan.id)
            .all()
        )

        rate = round((done_count / len(habits)) * 100, 1) if habits else 0.0

        return {
            "date": str(today),
            "day_of_week": day_name,
            "completion_rate_percent": rate,
            "completed_count": done_count,
            "total_habits": len(habits),
            "habits": habit_list,
            "workouts": [
                {
                    "id": w.id,
                    "exercise_name": w.exercise_name,
                    "target_value": w.target_value,
                }
                for w in workouts
            ],
        }

    def log_daily_item(item_name: str, completed: bool = True, notes: str = "") -> dict:
        """Bugungi sana uchun bitta odatni bajarilgan (True) yoki bajarilmagan (False) deb belgilaydi.

        Args:
            item_name: Odat nomi yoki uning bir qismi (masalan: "Kitob o'qish", "uyg'onish", "shadowboxing").
            completed: Bajarilgan bo'lsa True, bekor qilish uchun False.
            notes: Ixtiyoriy qisqa izoh.
        """
        today = get_today_tashkent()
        habits = (
            db.query(models.Habit)
            .filter(models.Habit.is_active == True)
            .all()
        )

        query = item_name.strip().lower()
        matched = None

        # Avval aniq moslik, keyin qisman moslik qidiriladi
        for h in habits:
            if h.name.lower() == query:
                matched = h
                break
        if not matched:
            for h in habits:
                if query in h.name.lower() or h.name.lower() in query:
                    matched = h
                    break

        if not matched:
            return {
                "status": "not_found",
                "message": f"'{item_name}' nomli odat topilmadi.",
                "available_habits": [h.name for h in habits],
            }

        log = (
            db.query(models.DailyLog)
            .filter(
                models.DailyLog.habit_id == matched.id,
                models.DailyLog.log_date == today,
            )
            .first()
        )

        clean_notes = notes.strip() if notes else None
        if log:
            log.completed = completed
            if clean_notes is not None:
                log.notes = clean_notes
        else:
            log = models.DailyLog(
                habit_id=matched.id,
                log_date=today,
                completed=completed,
                notes=clean_notes,
            )
            db.add(log)

        db.commit()
        return {
            "status": "updated",
            "date": str(today),
            "habit_name": matched.name,
            "completed": completed,
            "notes": log.notes,
        }

    def update_workout_plan(day_of_week: str, exercise_name: str, new_target: str) -> dict:
        """Haftaning ma'lum kunidagi mashq maqsadini yangilaydi; mashq mavjud bo'lmasa yangisini qo'shadi.

        Args:
            day_of_week: Hafta kuni (monday, tuesday, wednesday, thursday, friday, saturday, sunday).
            exercise_name: Mashq nomi (masalan: "Yugurish", "Turnik", "Planka").
            new_target: Yangi maqsad qiymati (masalan: "15 min", "4x10", "3x90 sek").
        """
        day_key = DAY_ALIASES.get(day_of_week.strip().lower())
        if not day_key:
            return {
                "status": "error",
                "message": f"Noto'g'ri hafta kuni: {day_of_week}. monday..sunday ko'rinishida yuboring.",
            }

        workouts = (
            db.query(models.WorkoutPlan)
            .filter(
                models.WorkoutPlan.day_of_week == day_key,
                models.WorkoutPlan.is_active == True,
            )
            .all()
        )

        query = exercise_name.strip().lower()
        matched = None
        for w in workouts:
            if query in w.exercise_name.lower() or w.exercise_name.lower() in query:
                matched = w
                break

        if matched:
            old_target = matched.target_value
            matched.target_value = new_target.strip()
            db.commit()
            return {
                "status": "updated",
                "day_of_week": day_key,
                "exercise_name": matched.exercise_name,
                "old_target": old_target,
                "new_target": matched.target_value,
            }

        new_workout = models.WorkoutPlan(
            week_number=1,
            day_of_week=day_key,
            exercise_name=exercise_name.strip(),
            target_value=new_target.strip(),
            is_active=True,
        )
        db.add(new_workout)
        db.commit()
        return {
            "status": "created",
            "day_of_week": day_key,
            "exercise_name": new_workout.exercise_name,
            "new_target": new_workout.target_value,
        }

    def get_stats_summary(days: int = 7) -> dict:
        """Oxirgi N kunlik odatlar intizomi, umumiy foiz, eng kuchli va eng zaif odatlarni hisoblaydi.

        Args:
            days: Tahlil qilinadigan kunlar soni (1 dan 90 gacha, odatda 7 yoki 30).
        """
        days = max(1, min(int(days), 90))
        today = get_today_tashkent()
        start_date = today - timedelta(days=days - 1)

        habits = (
            db.query(models.Habit)
            .filter(models.Habit.is_active == True)
            .order_by(models.Habit.id)
            .all()
        )
        if not habits:
            return {"message": "Faol odatlar topilmadi."}

        logs = (
            db.query(models.DailyLog)
            .filter(
                models.DailyLog.log_date >= start_date,
                models.DailyLog.log_date <= today,
                models.DailyLog.completed == True,
            )
            .all()
        )

        counts = {h.id: 0 for h in habits}
        for log in logs:
            if log.habit_id in counts:
                counts[log.habit_id] += 1

        breakdown = []
        total_done = 0
        for h in habits:
            c = counts[h.id]
            total_done += c
            breakdown.append({
                "habit_name": h.name,
                "completed_days": c,
                "out_of_days": days,
                "rate_percent": round((c / days) * 100, 1),
            })

        breakdown_sorted = sorted(breakdown, key=lambda x: x["completed_days"], reverse=True)
        total_possible = len(habits) * days
        overall_rate = round((total_done / total_possible) * 100, 1) if total_possible else 0.0

        return {
            "period_days": days,
            "from_date": str(start_date),
            "to_date": str(today),
            "overall_completion_percent": overall_rate,
            "strongest_habit": breakdown_sorted[0],
            "weakest_habit": breakdown_sorted[-1],
            "habits_breakdown": breakdown_sorted,
        }

    return [
        get_today_overview,
        log_daily_item,
        update_workout_plan,
        get_stats_summary,
    ]