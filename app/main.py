import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agent import run_agent
from app.database import Base, engine, get_db
from app.security import verify_api_key
from app import models, schemas

load_dotenv(override=True)

TASHKENT_TZ = timezone(timedelta(hours=5))
VALID_DAYS = {
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
}


def get_today_tashkent():
    return datetime.now(TASHKENT_TZ).date()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="DayFlow AI Backend", version="1.0.0", lifespan=lifespan)

# CORS — faqat ruxsat berilgan domenlar (oxiridagi "/" avtomatik olib tashlanadi)
raw_origins = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173",
)
allowed_origins = [o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- OCHIQ ENDPOINT'LAR (Render health-check uchun) ---
@app.get("/")
def root():
    return {"service": "DayFlow AI Backend", "docs": "/docs", "health": "/health"}


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DB xatosi: {str(e)}")


# --- HIMOYALANGAN API ROUTER (X-API-Key talab qiladi) ---
api_router = APIRouter(prefix="/api/v1", dependencies=[Depends(verify_api_key)])


@api_router.get("/today", response_model=schemas.TodayOverviewOut)
def get_today_overview(db: Session = Depends(get_db)):
    today = get_today_tashkent()
    day_name = today.strftime("%A").lower()

    habits = (
        db.query(models.Habit)
        .filter(models.Habit.is_active == True)
        .order_by(models.Habit.id)
        .all()
    )
    today_logs = (
        db.query(models.DailyLog)
        .filter(models.DailyLog.log_date == today)
        .all()
    )
    log_map = {log.habit_id: log for log in today_logs}

    habit_statuses = []
    completed_count = 0
    for h in habits:
        log = log_map.get(h.id)
        is_done = bool(log.completed) if log else False
        if is_done:
            completed_count += 1
        habit_statuses.append(
            schemas.TodayHabitStatus(
                habit_id=h.id,
                name=h.name,
                category=h.category,
                completed=is_done,
                notes=log.notes if log else None,
            )
        )

    workouts = (
        db.query(models.WorkoutPlan)
        .filter(
            models.WorkoutPlan.day_of_week == day_name,
            models.WorkoutPlan.is_active == True,
        )
        .order_by(models.WorkoutPlan.id)
        .all()
    )

    rate = round((completed_count / len(habits)) * 100, 1) if habits else 0.0

    return schemas.TodayOverviewOut(
        date=today,
        day_of_week=day_name,
        completion_rate=rate,
        habits=habit_statuses,
        workouts=workouts,
    )


@api_router.get("/habits", response_model=List[schemas.HabitOut])
def list_habits(db: Session = Depends(get_db)):
    return (
        db.query(models.Habit)
        .filter(models.Habit.is_active == True)
        .order_by(models.Habit.id)
        .all()
    )


@api_router.post("/habits", response_model=schemas.HabitOut, status_code=201)
def create_habit(payload: schemas.HabitCreate, db: Session = Depends(get_db)):
    existing = db.query(models.Habit).filter(models.Habit.name == payload.name).first()
    if existing:
        raise HTTPException(status_code=400, detail="Bu nomdagi odat allaqachon mavjud.")
    habit = models.Habit(name=payload.name, category=payload.category)
    db.add(habit)
    db.commit()
    db.refresh(habit)
    return habit


@api_router.post("/logs", response_model=schemas.DailyLogOut)
def upsert_daily_log(payload: schemas.DailyLogCreate, db: Session = Depends(get_db)):
    habit = db.query(models.Habit).filter(models.Habit.id == payload.habit_id).first()
    if not habit:
        raise HTTPException(status_code=404, detail="Bunday ID ga ega odat topilmadi.")

    target_date = payload.log_date or get_today_tashkent()

    log = (
        db.query(models.DailyLog)
        .filter(
            models.DailyLog.habit_id == payload.habit_id,
            models.DailyLog.log_date == target_date,
        )
        .first()
    )

    if log:
        log.completed = payload.completed
        log.notes = payload.notes
    else:
        log = models.DailyLog(
            habit_id=payload.habit_id,
            log_date=target_date,
            completed=payload.completed,
            notes=payload.notes,
        )
        db.add(log)

    db.commit()
    db.refresh(log)
    return log


@api_router.get("/logs", response_model=List[schemas.DailyLogHistoryOut])
def list_daily_logs(
    days: int = Query(default=90, ge=1, le=365),
    db: Session = Depends(get_db),
):
    today = get_today_tashkent()
    start_date = today - timedelta(days=days - 1)
    rows = (
        db.query(models.DailyLog, models.Habit)
        .join(models.Habit, models.DailyLog.habit_id == models.Habit.id)
        .filter(models.DailyLog.log_date >= start_date)
        .order_by(models.DailyLog.log_date.desc(), models.DailyLog.habit_id.asc())
        .all()
    )
    return [
        schemas.DailyLogHistoryOut(
            id=log.id,
            log_date=log.log_date,
            habit_id=log.habit_id,
            habit_name=habit.name,
            category=habit.category,
            completed=bool(log.completed),
            notes=log.notes,
        )
        for log, habit in rows
    ]


@api_router.post("/logs/bulk", response_model=schemas.DailyLogBulkResult)
def bulk_upsert_daily_logs(
    payload: schemas.DailyLogBulkRequest,
    db: Session = Depends(get_db),
):
    valid_habit_ids = {row[0] for row in db.query(models.Habit.id).all()}
    today = get_today_tashkent()
    inserted = 0
    updated = 0
    skipped = 0

    seen_pairs = set()
    for item in payload.items:
        if item.habit_id not in valid_habit_ids:
            skipped += 1
            continue
        target_date = item.log_date or today
        pair = (target_date, item.habit_id)
        if pair in seen_pairs:
            skipped += 1
            continue
        seen_pairs.add(pair)

        existing = (
            db.query(models.DailyLog)
            .filter(
                models.DailyLog.habit_id == item.habit_id,
                models.DailyLog.log_date == target_date,
            )
            .first()
        )
        if existing:
            if payload.overwrite:
                existing.completed = item.completed
                existing.notes = item.notes
                updated += 1
            else:
                skipped += 1
        else:
            db.add(
                models.DailyLog(
                    habit_id=item.habit_id,
                    log_date=target_date,
                    completed=item.completed,
                    notes=item.notes,
                )
            )
            inserted += 1

    db.commit()
    return schemas.DailyLogBulkResult(
        inserted=inserted,
        updated=updated,
        skipped=skipped,
    )


@api_router.get("/workouts", response_model=List[schemas.WorkoutOut])
def list_workouts(
    day_of_week: Optional[str] = Query(default=None, description="Masalan: monday"),
    db: Session = Depends(get_db),
):
    query = db.query(models.WorkoutPlan).filter(models.WorkoutPlan.is_active == True)
    if day_of_week:
        day = day_of_week.strip().lower()
        if day not in VALID_DAYS:
            raise HTTPException(status_code=400, detail=f"Noto'g'ri kun: {day}")
        query = query.filter(models.WorkoutPlan.day_of_week == day)
    return query.order_by(models.WorkoutPlan.id).all()


@api_router.post("/workouts", response_model=schemas.WorkoutOut, status_code=201)
def create_workout(payload: schemas.WorkoutCreate, db: Session = Depends(get_db)):
    day = payload.day_of_week.strip().lower()
    if day not in VALID_DAYS:
        raise HTTPException(status_code=400, detail=f"Noto'g'ri kun: {day}")
    workout = models.WorkoutPlan(
        week_number=payload.week_number,
        day_of_week=day,
        exercise_name=payload.exercise_name,
        target_value=payload.target_value,
    )
    db.add(workout)
    db.commit()
    db.refresh(workout)
    return workout


@api_router.patch("/workouts/{workout_id}", response_model=schemas.WorkoutOut)
def update_workout(
    workout_id: int,
    payload: schemas.WorkoutUpdate,
    db: Session = Depends(get_db),
):
    workout = db.query(models.WorkoutPlan).filter(models.WorkoutPlan.id == workout_id).first()
    if not workout:
        raise HTTPException(status_code=404, detail="Mashq topilmadi.")
    if payload.target_value is not None:
        workout.target_value = payload.target_value
    if payload.is_active is not None:
        workout.is_active = payload.is_active
    db.commit()
    db.refresh(workout)
    return workout


@api_router.post("/chat", response_model=schemas.ChatResponse)
def chat_with_agent(payload: schemas.ChatRequest, db: Session = Depends(get_db)):
    try:
        return run_agent(
            db=db,
            user_message=payload.message,
            session_id=payload.session_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Agent xatosi: {str(e)}")


@api_router.get("/chat/history", response_model=List[schemas.ChatMessageOut])
def get_chat_history(
    session_id: str = Query(default="default"),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
):
    messages = (
        db.query(models.ChatMessage)
        .filter(models.ChatMessage.session_id == session_id)
        .order_by(models.ChatMessage.id.desc())
        .limit(limit)
        .all()
    )
    messages.reverse()
    return messages


@api_router.delete("/chat/history")
def clear_chat_history(
    session_id: str = Query(default="default"),
    db: Session = Depends(get_db),
):
    deleted = (
        db.query(models.ChatMessage)
        .filter(models.ChatMessage.session_id == session_id)
        .delete()
    )
    db.commit()
    return {"status": "cleared", "deleted_messages": deleted}


app.include_router(api_router)