from datetime import date, datetime
from typing import Optional
from sqlmodel import Field, SQLModel


class Schedule(SQLModel, table=True):
    """时间安排表"""
    __tablename__ = "schedules"
    id: Optional[int] = Field(default=None, primary_key=True)
    record_date: date = Field(index=True)  # 日期
    time_period: str = Field()             # 时间段
    capacity: int = Field(default=0)       # 该时段总容量


class Booking(SQLModel, table=True):
    """实际预约表"""
    __tablename__ = "bookings"
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str | None = None  # 邮箱，如果accept就必须有值
    accept: bool | None = None  # 用户是否同意预约
    record_date: date | None = Field(default=None, index=True)  # 预约日期
    time_period: str | None = None  # 时间段
    created_at: datetime = Field(default_factory=datetime.now)
