from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlmodel import Session, SQLModel, select, text

from database import engine, get_session
from models import Schedule, Booking

# 静态文件目录
STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # 启动时：创建数据库表
    SQLModel.metadata.create_all(engine)
    yield
    # 关闭时：可以在这里做清理工作


app = FastAPI(title="排班系统", lifespan=lifespan)

# 挂载静态文件
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# 依赖注入类型别名
SessionDep = Annotated[Session, Depends(get_session)]


# ========== 请求/响应模型 ==========

class ScheduleResponse(BaseModel):
    success: bool
    schedules: list[dict]
    records: list[dict]


class BookingCreate(BaseModel):
    email: str | None = None
    accept: bool | None = None
    record_date: date | None = None
    time_period: str | None = None


class BookingResponse(BaseModel):
    success: bool
    message: str
    booking: dict | None = None


class SyncResponse(BaseModel):
    success: bool
    message: str
    count: int = 0


# ========== 接口1: 查询排班表 ==========

@app.get("/api/schedules", response_model=ScheduleResponse)
def get_schedules(
    session: SessionDep,
    limit: int = Query(default=30, description="查看多少天以内的排班"),
    start_date: date = Query(default=None, description="从哪一天开始查询"),
    need_records: bool = Query(default=False, description="是否需要查看预约订单")
):
    """
    查询排班表，支持:
    - limit: 控制最多查看多少天以内
    - start_date: 控制从哪一天开始
    - need_records: 是否需要看预约订单
    """
    if start_date is None:
        start_date = date.today()
    
    end_date = date.fromordinal(start_date.toordinal() + limit)
    
    # 查询排班表，并统计已预约人数
    sql = text("""
        SELECT 
            s.id,
            s.record_date,
            s.time_period,
            s.capacity,
            COALESCE(COUNT(b.id), 0) as booked_count
        FROM schedules s
        LEFT JOIN bookings b ON s.record_date = b.record_date 
            AND s.time_period = b.time_period 
            AND b.accept = 1
        WHERE s.record_date >= :start_date AND s.record_date < :end_date
        GROUP BY s.id, s.record_date, s.time_period, s.capacity
        ORDER BY s.record_date, s.time_period
    """)
    
    result = session.exec(sql, params={"start_date": start_date, "end_date": end_date})
    schedules = []
    for row in result:
        schedules.append({
            "id": row[0],
            "record_date": str(row[1]),
            "time_period": row[2],
            "capacity": row[3],
            "booked_count": row[4]
        })
    
    # 如果需要预约记录
    records = []
    if need_records:
        stmt = (
            select(Booking)
            .where(Booking.record_date >= start_date)
            .where(Booking.record_date < end_date)
            .order_by(Booking.record_date, Booking.time_period, Booking.created_at)
        )
        records = [booking.model_dump(mode="json") for booking in session.exec(stmt)]
    
    return ScheduleResponse(success=True, schedules=schedules, records=records)


# ========== 接口2: 添加预约 ==========

@app.post("/api/bookings", response_model=BookingResponse)
def create_booking(
    booking_data: BookingCreate,
    session: SessionDep
):
    """
    添加实际预约
    验证: record_date + time_period 是否在 schedules 里面，且是否还有容量
    """
    # 如果用户接受预约，必须有完整信息
    if booking_data.accept:
        if not booking_data.email or not booking_data.record_date or not booking_data.time_period:
            raise HTTPException(status_code=400, detail="接受预约时必须提供 email、record_date 和 time_period")
        
        # 检查该时段是否存在于排班表中
        check_schedule_sql = text("""
            SELECT id, capacity FROM schedules 
            WHERE record_date = :record_date AND time_period = :time_period
        """)
        result = session.exec(check_schedule_sql, params={
            "record_date": booking_data.record_date,
            "time_period": booking_data.time_period
        })
        schedule_row = result.fetchone()
        
        if not schedule_row:
            raise HTTPException(status_code=400, detail="该时段不存在于排班表中")
        
        capacity = schedule_row[1]
        
        # 检查已预约人数
        check_booked_sql = text("""
            SELECT COUNT(*) FROM bookings 
            WHERE record_date = :record_date 
            AND time_period = :time_period 
            AND accept = 1
        """)
        result = session.exec(check_booked_sql, params={
            "record_date": booking_data.record_date,
            "time_period": booking_data.time_period
        })
        booked_count = result.fetchone()[0]
        
        if booked_count >= capacity:
            raise HTTPException(status_code=400, detail="该时段已满，无法预约")
    
    # 创建预约记录
    booking = Booking(
        email=booking_data.email,
        accept=booking_data.accept,
        record_date=booking_data.record_date,
        time_period=booking_data.time_period
    )
    session.add(booking)
    session.commit()
    session.refresh(booking)
    
    return BookingResponse(
        success=True,
        message="预约创建成功",
        booking=booking.model_dump(mode="json")
    )


# ========== 接口3: 同步排班数据 ==========

@app.post("/api/sync-schedules", response_model=SyncResponse)
def sync_schedules(session: SessionDep):
    """
    从 Google Sheet 读取排班表并同步到数据库
    """
    try:
        import sys
        sys.path.append('/data/git')
        from bi_tools import googlesheet as bigs
        
        gs_id2 = '1sqPkWEKxcofgk4PeGor0Ow4DPZQ1k4jP-fdgLYN07jI'
        sheet_name = '时间表'
        data = bigs.read_csv(gs_id=gs_id2, sheet_name=sheet_name)
        df = data.drop(columns='备注').melt(id_vars='日期', var_name='time_period', value_name='capacity')
        
        count = 0
        for _, row in df.iterrows():
            record_date = row['日期']
            time_period = row['time_period']
            capacity = int(row['capacity']) if row['capacity'] else 0
            
            # 如果是字符串日期，转换为 date 对象
            if isinstance(record_date, str):
                record_date = datetime.strptime(record_date, '%Y-%m-%d').date()
            
            # 使用 UPSERT 逻辑：先查询是否存在，存在则更新，不存在则插入
            check_sql = text("""
                SELECT id FROM schedules 
                WHERE record_date = :record_date AND time_period = :time_period
            """)
            result = session.exec(check_sql, params={
                "record_date": record_date,
                "time_period": time_period
            })
            existing = result.fetchone()
            
            if existing:
                # 更新
                update_sql = text("""
                    UPDATE schedules SET capacity = :capacity 
                    WHERE record_date = :record_date AND time_period = :time_period
                """)
                session.exec(update_sql, params={
                    "capacity": capacity,
                    "record_date": record_date,
                    "time_period": time_period
                })
            else:
                # 插入
                schedule = Schedule(
                    record_date=record_date,
                    time_period=time_period,
                    capacity=capacity
                )
                session.add(schedule)
            count += 1
        
        session.commit()
        return SyncResponse(success=True, message="同步成功", count=count)
    
    except ImportError as e:
        raise HTTPException(status_code=500, detail=f"无法导入 bi_tools: {str(e)}")
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"同步失败: {str(e)}")


# ========== 前端页面 ==========

@app.get("/")
def index():
    """返回前端页面"""
    return FileResponse(STATIC_DIR / "index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
