from datetime import date, datetime, timedelta, timezone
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

DAY_NAMES_UZ = {
    "monday": "Dushanba",
    "tuesday": "Seshanba",
    "wednesday": "Chorshanba",
    "thursday": "Payshanba",
    "friday": "Juma",
    "saturday": "Shanba",
    "sunday": "Yakshanba",
}


def get_now_tashkent() -> datetime:
    return datetime.now(TASHKENT_TZ)


def get_today_tashkent() -> date:
    return get_now_tashkent().date()


def _is_skipped(log) -> bool:
    return bool(log and not log.completed and "skip" in (log.notes or "").lower())


def _compute_active_streak(done_dates: set[date], today: date) -> int:
    """Kamida 1 ta faol odat bajarilgan ketma-ket kunlar sonini qaytaradi."""
    cursor = today if today in done_dates else today - timedelta(days=1)
    streak = 0
    while cursor in done_dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def build_coach_context(db: Session, days: int = 7) -> str:
    """System prompt uchun Neon DB'dan ixcham va aniq jonli kontekst yig'adi."""
    now = get_now_tashkent()
    today = now.date()
    day_key = today.strftime("%A").lower()
    day_uz = DAY_NAMES_UZ.get(day_key, day_key)

    habits = (
        db.query(models.Habit)
        .filter(models.Habit.is_active == True)
        .order_by(models.Habit.id)
        .all()
    )
    active_ids = {h.id for h in habits}

    history_start = today - timedelta(days=90)
    recent_logs = (
        db.query(models.DailyLog)
        .filter(
            models.DailyLog.log_date >= history_start,
            models.DailyLog.log_date <= today,
        )
        .all()
    )
    recent_logs = [log for log in recent_logs if log.habit_id in active_ids]

    done_dates = {log.log_date for log in recent_logs if log.completed}
    streak_days = _compute_active_streak(done_dates, today)

    today_map = {log.habit_id: log for log in recent_logs if log.log_date == today}
    done_today = []
    skipped_today = []
    pending_today = []

    for h in habits:
        log = today_map.get(h.id)
        if log and log.completed:
            done_today.append(h.name)
        elif _is_skipped(log):
            skipped_today.append(h.name)
        else:
            pending_today.append(h.name)

    total_habits = len(habits)
    today_rate = round((len(done_today) / total_habits) * 100, 1) if total_habits else 0.0

    window_start = today - timedelta(days=days - 1)
    window_dates = [window_start + timedelta(days=i) for i in range(days)]
    logs_in_window = [log for log in recent_logs if log.log_date >= window_start]
    recorded_dates_all = {log.log_date for log in logs_in_window}

    done_by_day = {d: 0 for d in window_dates}
    skip_by_day = {d: 0 for d in window_dates}
    for log in logs_in_window:
        if log.completed:
            done_by_day[log.log_date] += 1
        elif _is_skipped(log):
            skip_by_day[log.log_date] += 1

    # Intizom foizi va qolib ketgan odatlar faqat tugagan (bugundan oldingi) kunlardan olinadi
    past_dates = [d for d in window_dates if d < today]
    past_logs = [log for log in logs_in_window if log.log_date < today]
    past_recorded_dates = {log.log_date for log in past_logs}
    past_day_map = {}
    for log in past_logs:
        past_day_map.setdefault(log.log_date, {})[log.habit_id] = log

    done_by_habit = {h.id: 0 for h in habits}
    skip_by_habit = {h.id: 0 for h in habits}
    for log in past_logs:
        if log.completed:
            done_by_habit[log.habit_id] += 1
        elif _is_skipped(log):
            skip_by_habit[log.habit_id] += 1

    past_days_total = len(past_dates)
    past_recorded_count = len(past_recorded_dates)
    past_empty_count = past_days_total - past_recorded_count
    total_done_past = sum(done_by_habit.values())
    total_possible_past_all = total_habits * past_days_total
    total_possible_past_recorded = total_habits * past_recorded_count

    rate_past_all = (
        round((total_done_past / total_possible_past_all) * 100, 1)
        if total_possible_past_all
        else 0.0
    )
    rate_past_recorded = (
        round((total_done_past / total_possible_past_recorded) * 100, 1)
        if total_possible_past_recorded
        else 0.0
    )

    habit_stats = sorted(
        [
            {
                "name": h.name,
                "done": done_by_habit[h.id],
                "skipped": skip_by_habit[h.id],
            }
            for h in habits
        ],
        key=lambda x: (x["done"], -x["skipped"], x["name"]),
    )
    weakest = [
        f"{x['name']} ({x['done']}/{past_recorded_count} tugagan yozuvli kunda"
        + (f", {x['skipped']} skip" if x["skipped"] else "")
        + ")"
        for x in habit_stats[:4]
        if past_recorded_count > 0 and x["done"] < past_recorded_count
    ]
    strongest = [
        f"{x['name']} ({x['done']}/{past_recorded_count})"
        for x in reversed(habit_stats[-4:])
        if past_recorded_count > 0 and x["done"] > 0
    ]

    daily_lines = []
    missed_lines = []
    for d in window_dates:
        d_uz = DAY_NAMES_UZ.get(d.strftime("%A").lower(), "")[:3]
        if d == today:
            skip_note = f", {skip_by_day[d]} skip" if skip_by_day[d] else ""
            daily_lines.append(
                f"{d} ({d_uz}, bugun - davom etmoqda): {done_by_day[d]}/{total_habits}{skip_note}"
            )
        elif d in recorded_dates_all:
            skip_note = f", {skip_by_day[d]} skip" if skip_by_day[d] else ""
            daily_lines.append(f"{d} ({d_uz}): {done_by_day[d]}/{total_habits}{skip_note}")
            d_map = past_day_map.get(d, {})
            d_missed = []
            for h in habits:
                entry = d_map.get(h.id)
                if entry and entry.completed:
                    continue
                if _is_skipped(entry):
                    d_missed.append(f"{h.name} (skip)")
                else:
                    d_missed.append(h.name)
            if d_missed:
                missed_lines.append(f"{d} ({d_uz}): {', '.join(d_missed)}")
        else:
            daily_lines.append(f"{d} ({d_uz}): yozuv yo'q")

    all_workouts = (
        db.query(models.WorkoutPlan)
        .filter(models.WorkoutPlan.is_active == True)
        .order_by(models.WorkoutPlan.week_number, models.WorkoutPlan.id)
        .all()
    )
    active_weeks = sorted({w.week_number for w in all_workouts if w.week_number is not None})
    week_label = (
        f"{active_weeks[-1]}-hafta"
        if len(active_weeks) == 1
        else (", ".join(f"{w}-hafta" for w in active_weeks) if active_weeks else "belgilanmagan")
    )
    today_workouts = [w for w in all_workouts if w.day_of_week == day_key]
    workout_lines = [
        f"- {w.exercise_name}: {w.target_value}"
        + (f" ({w.week_number}-hafta)" if len(active_weeks) > 1 else "")
        for w in today_workouts
    ]

    lines = [
        f"Sana va vaqt (Toshkent): {today} ({day_uz}), {now.strftime('%H:%M')}",
        f"Ketma-ket faol kunlar (streak, >=1 odat bajarilgan): {streak_days} kun",
        "",
        f"BUGUNGI HOLAT (kun hali tugamagan, pastdagi tarixiy foizga qo'shilmagan: {len(done_today)}/{total_habits} = {today_rate}%):",
        f"- Bajarilgan: {', '.join(done_today) if done_today else 'hali yoq'}",
        f"- Hali kutmoqda: {', '.join(pending_today) if pending_today else 'qolmadi'}",
        f"- O'tkazib yuborilgan (skip): {', '.join(skipped_today) if skipped_today else 'yoq'}",
        "",
        f"TUGAGAN OXIRGI {past_days_total} KUN ({window_start} .. {today - timedelta(days=1)}):",
        f"- Yozuv kiritilgan kunlar: {past_recorded_count}/{past_days_total} ({past_empty_count} kunda yozuv yo'q)",
        f"- Faqat yozuv bor {past_recorded_count} kun bo'yicha intizom: {rate_past_recorded}% ({total_done_past}/{total_possible_past_recorded})",
        f"- Barcha {past_days_total} tugagan kun (bo'sh kunlar=0% qo'shilganda): {rate_past_all}% ({total_done_past}/{total_possible_past_all})",
        f"- Tugagan kunlarda qolib ketgan odatlar: {', '.join(weakest) if weakest else 'yoq (barcha yozuvli tugagan kunlar toliq bajarilgan)'}",
        f"- Tugagan kunlarda barqaror odatlar: {', '.join(strongest) if strongest else 'yoq'}",
        f"- Aniq qaysi tugagan kunda nima qolib ketgan: {' | '.join(missed_lines) if missed_lines else 'yoq (0 ta qolib ketgan, 0 ta skip)'}",
        f"- Kunma-kun ({days} kun): {' | '.join(daily_lines)}",
        "",
        f"SPORT REJASI (faol hafta: {week_label}, bugun: {day_uz}):",
        "\n".join(workout_lines) if workout_lines else "- Bugunga faol mashq belgilanmagan (dam olish kuni).",
    ]
    return "\n".join(lines)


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
        skipped_count = 0
        for h in habits:
            log = log_map.get(h.id)
            is_done = bool(log.completed) if log else False
            is_skip = _is_skipped(log)
            if is_done:
                done_count += 1
            elif is_skip:
                skipped_count += 1
            habit_list.append({
                "habit_id": h.id,
                "name": h.name,
                "category": h.category,
                "completed": is_done,
                "skipped": is_skip,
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
            "skipped_count": skipped_count,
            "total_habits": len(habits),
            "habits": habit_list,
            "workouts": [
                {
                    "id": w.id,
                    "week_number": w.week_number,
                    "exercise_name": w.exercise_name,
                    "target_value": w.target_value,
                }
                for w in workouts
            ],
        }

    def log_daily_item(
        item_name: str,
        completed: bool = True,
        notes: str = "",
        log_date: str = "",
    ) -> dict:
        """Odatni bajarilgan (True), bajarilmagan (False) yoki skip (completed=False, notes="skipped") deb belgilaydi.

        Args:
            item_name: Odat nomi yoki uning bir qismi (masalan: "Kitob o'qish", "uyg'onish", "shadowboxing").
            completed: Bajarilgan bo'lsa True, bekor qilish yoki skip uchun False.
            notes: Ixtiyoriy izoh. O'tkazib yuborish (skip) uchun "skipped" yozing.
            log_date: Ixtiyoriy sana (YYYY-MM-DD). Bo'sh qoldirilsa bugungi sana olinadi.
        """
        today = get_today_tashkent()
        target_date = today
        if log_date and log_date.strip():
            try:
                parsed = date.fromisoformat(log_date.strip())
            except ValueError:
                return {
                    "status": "error",
                    "message": f"Noto'g'ri sana formati: '{log_date}'. YYYY-MM-DD yuboring.",
                }
            if parsed > today:
                return {
                    "status": "error",
                    "message": "Kelajakdagi sana uchun odat belgilab bo'lmaydi.",
                }
            target_date = parsed

        habits = (
            db.query(models.Habit)
            .filter(models.Habit.is_active == True)
            .all()
        )

        query = item_name.strip().lower()
        matched = None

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
                models.DailyLog.log_date == target_date,
            )
            .first()
        )

        clean_notes = notes.strip() if notes else None
        if log:
            log.completed = completed
            if clean_notes is not None:
                log.notes = clean_notes
            elif completed and log.notes and "skip" in log.notes.lower():
                log.notes = None
        else:
            log = models.DailyLog(
                habit_id=matched.id,
                log_date=target_date,
                completed=completed,
                notes=clean_notes,
            )
            db.add(log)

        db.commit()
        return {
            "status": "updated",
            "date": str(target_date),
            "habit_name": matched.name,
            "completed": completed,
            "skipped": _is_skipped(log),
            "notes": log.notes,
        }

    def update_workout_plan(day_of_week: str, exercise_name: str, new_target: str) -> dict:
        """Haftaning ma'lum kunidagi mashq maqsadini yangilaydi; mashq mavjud bo'lmasa yangisini qo'shadi.

        Args:
            day_of_week: Hafta kuni (monday, tuesday, wednesday, thursday, friday, saturday, sunday).
            exercise_name: Mashq nomi (masalan: "Yugurish", "Soya bilan jang", "Planka").
            new_target: Yangi maqsad qiymati (masalan: "15 min", "4x3:00", "3x90 sek").
        """
        day_key = DAY_ALIASES.get(day_of_week.strip().lower())
        if not day_key:
            return {
                "status": "error",
                "message": f"Noto'g'ri hafta kuni: {day_of_week}. monday..sunday ko'rinishida yuboring.",
            }

        all_active = (
            db.query(models.WorkoutPlan)
            .filter(models.WorkoutPlan.is_active == True)
            .all()
        )
        workouts = [w for w in all_active if w.day_of_week == day_key]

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
                "week_number": matched.week_number,
                "day_of_week": day_key,
                "exercise_name": matched.exercise_name,
                "old_target": old_target,
                "new_target": matched.target_value,
            }

        current_week = max(
            (w.week_number for w in all_active if w.week_number is not None),
            default=1,
        )
        new_workout = models.WorkoutPlan(
            week_number=current_week,
            day_of_week=day_key,
            exercise_name=exercise_name.strip(),
            target_value=new_target.strip(),
            is_active=True,
        )
        db.add(new_workout)
        db.commit()
        return {
            "status": "created",
            "week_number": current_week,
            "day_of_week": day_key,
            "exercise_name": new_workout.exercise_name,
            "new_target": new_workout.target_value,
        }

    def get_stats_summary(days: int = 7) -> dict:
        """Oxirgi N kunlik odatlar intizomi, streak, skip soni, eng kuchli va eng zaif odatlarni hisoblaydi.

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

        active_ids = {h.id for h in habits}
        streak_start = min(start_date, today - timedelta(days=90))
        logs = (
            db.query(models.DailyLog)
            .filter(
                models.DailyLog.log_date >= streak_start,
                models.DailyLog.log_date <= today,
            )
            .all()
        )
        logs = [log for log in logs if log.habit_id in active_ids]
        done_dates = {log.log_date for log in logs if log.completed}
        streak_days = _compute_active_streak(done_dates, today)

        exclude_today = days > 1
        eval_days = days - 1 if exclude_today else 1
        eval_end = today - timedelta(days=1) if exclude_today else today
        eval_logs = [
            log for log in logs
            if start_date <= log.log_date <= eval_end
        ]

        recorded_dates = {log.log_date for log in eval_logs}
        recorded_count = len(recorded_dates)
        done_counts = {h.id: 0 for h in habits}
        skip_counts = {h.id: 0 for h in habits}
        eval_day_map = {}

        for log in eval_logs:
            eval_day_map.setdefault(log.log_date, {})[log.habit_id] = log
            if log.completed:
                done_counts[log.habit_id] += 1
            elif _is_skipped(log):
                skip_counts[log.habit_id] += 1

        missed_by_date = []
        total_skipped = 0
        for d in sorted(recorded_dates):
            d_map = eval_day_map.get(d, {})
            d_incomplete, d_skipped = [], []
            for h in habits:
                entry = d_map.get(h.id)
                if entry and entry.completed:
                    continue
                if _is_skipped(entry):
                    d_skipped.append(h.name)
                    total_skipped += 1
                else:
                    d_incomplete.append(h.name)
            if d_incomplete or d_skipped:
                missed_by_date.append({"date": str(d), "incomplete": d_incomplete, "skipped": d_skipped})

        eval_dates = [start_date + timedelta(days=i) for i in range(eval_days)]
        empty_dates = [str(d) for d in eval_dates if d not in recorded_dates]

        breakdown = []
        total_done = 0
        for h in habits:
            c = done_counts[h.id]
            s = skip_counts[h.id]
            total_done += c
            breakdown.append({
                "habit_name": h.name,
                "completed_days": c,
                "skipped_days": s,
                "recorded_days": recorded_count,
                "out_of_days": eval_days,
                "rate_recorded_percent": round((c / recorded_count) * 100, 1) if recorded_count else 0.0,
                "rate_all_days_percent": round((c / eval_days) * 100, 1) if eval_days else 0.0,
            })

        breakdown_sorted = sorted(
            breakdown,
            key=lambda x: (x["completed_days"], -x["skipped_days"]),
            reverse=True,
        )
        total_possible_all = len(habits) * eval_days
        total_possible_recorded = len(habits) * recorded_count
        overall_rate = round((total_done / total_possible_all) * 100, 1) if total_possible_all else 0.0
        recorded_rate = round((total_done / total_possible_recorded) * 100, 1) if total_possible_recorded else 0.0

        return {
            "period_days": eval_days,
            "today_excluded_from_rate": exclude_today,
            "from_date": str(start_date),
            "to_date": str(eval_end),
            "recorded_days": recorded_count,
            "empty_days": len(empty_dates),
            "empty_dates": empty_dates[:14],
            "active_streak_days": streak_days,
            "total_completed": total_done,
            "total_skipped": total_skipped,
            "total_possible_recorded": total_possible_recorded,
            "recorded_days_completion_percent": recorded_rate,
            "total_possible_all_days": total_possible_all,
            "all_days_completion_percent": overall_rate,
            "missed_by_date": missed_by_date,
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
