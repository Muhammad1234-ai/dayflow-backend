from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class HabitCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    category: str = Field(default="general", max_length=50)


class HabitOut(BaseModel):
    id: int
    name: str
    category: str
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DailyLogCreate(BaseModel):
    habit_id: int
    completed: bool = True
    log_date: Optional[date] = None
    notes: Optional[str] = None


class DailyLogOut(BaseModel):
    id: int
    log_date: date
    habit_id: int
    completed: bool
    notes: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class DailyLogHistoryOut(BaseModel):
    id: int
    log_date: date
    habit_id: int
    habit_name: str
    category: str
    completed: bool
    notes: Optional[str] = None


class DailyLogBulkRequest(BaseModel):
    items: List[DailyLogCreate] = Field(..., max_length=500)
    overwrite: bool = False


class DailyLogBulkResult(BaseModel):
    inserted: int
    updated: int
    skipped: int


class WorkoutCreate(BaseModel):
    week_number: int = 1
    day_of_week: str = Field(..., description="monday, tuesday, ... sunday")
    exercise_name: str = Field(..., min_length=2, max_length=120)
    target_value: str = Field(..., min_length=1, max_length=80)


class WorkoutUpdate(BaseModel):
    target_value: Optional[str] = None
    is_active: Optional[bool] = None


class WorkoutOut(BaseModel):
    id: int
    week_number: int
    day_of_week: str
    exercise_name: str
    target_value: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class TodayHabitStatus(BaseModel):
    habit_id: int
    name: str
    category: str
    completed: bool
    notes: Optional[str] = None


class TodayOverviewOut(BaseModel):
    date: date
    day_of_week: str
    completion_rate: float
    habits: List[TodayHabitStatus]
    workouts: List[WorkoutOut]

class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str = Field(default="default", max_length=64)


class ChatResponse(BaseModel):
    reply: str
    session_id: str
    tools_used: List[str]
    data_updated: bool


class ChatMessageOut(BaseModel):
    id: int
    session_id: str
    role: str
    content: str
    tool_used: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)