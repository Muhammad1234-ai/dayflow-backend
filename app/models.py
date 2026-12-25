from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from app.database import Base


class Habit(Base):
    __tablename__ = "habits"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), unique=True, nullable=False)
    category = Column(String(50), default="general")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    logs = relationship("DailyLog", back_populates="habit", cascade="all, delete-orphan")


class DailyLog(Base):
    __tablename__ = "daily_logs"
    __table_args__ = (
        UniqueConstraint("log_date", "habit_id", name="uq_daily_log_date_habit"),
    )

    id = Column(Integer, primary_key=True, index=True)
    log_date = Column(Date, index=True, nullable=False)
    habit_id = Column(Integer, ForeignKey("habits.id"), nullable=False)
    completed = Column(Boolean, default=False)
    notes = Column(Text, nullable=True)

    habit = relationship("Habit", back_populates="logs")


class WorkoutPlan(Base):
    __tablename__ = "workout_plans"

    id = Column(Integer, primary_key=True, index=True)
    week_number = Column(Integer, default=1, index=True)
    day_of_week = Column(String(20), index=True, nullable=False)  # monday, tuesday...
    exercise_name = Column(String(120), nullable=False)
    target_value = Column(String(80), nullable=False)             # masalan: "10 min" yoki "3x12"
    is_active = Column(Boolean, default=True)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), default="default", index=True)
    role = Column(String(20), nullable=False)                     # "user" yoki "model"
    content = Column(Text, nullable=False)
    tool_used = Column(String(80), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))