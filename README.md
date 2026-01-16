

``` python
# import小工具
import sys
sys.path.append('/data/git')
from bi_tools import googlesheet as bigs
gs_id2 = '1sqPkWEKxcofgk4PeGor0Ow4DPZQ1k4jP-fdgLYN07jI'
sheet_name = '时间表'
data = bigs.read_csv(gs_id=gs_id2, sheet_name=sheet_name)
data.drop(columns='备注').melt(id_vars='日期', var_name='时间段', value_name='capacity')
```

使用这个代码可以读取到排班表，

```日期	time_period	capacity
0	2026-01-14	01:00–04:00	1
1	2026-01-15	01:00–04:00	1
2	2026-01-16	01:00–04:00	1
3	2026-01-17	01:00–04:00	0
4	2026-01-18	01:00–04:00	0
...	...	...	...
268	2026-04-10	11:00–13:00	0
269	2026-04-11	11:00–13:00	0
270	2026-04-12	11:00–13:00	0
271	2026-04-13	11:00–13:00	0
272	2026-04-14	11:00–13:00	0
```

我的表结构
``` python
from datetime import date, datetime
from typing import List, Optional
from sqlmodel import Field, SQLModel, Relationship, select, func, create_engine, Session

# 1. 时间安排表
class Schedule(SQLModel, table=True):
    __tablename__ = "schedules"
    id: Optional[int] = Field(default=None, primary_key=True)
    record_date: date = Field(index=True)  # 日期
    time_period: str = Field()             # 时间段
    capacity: int = Field(default=0)       # 该时段总容量 (原 value 字段)

# 2. 实际预约表
class Booking(SQLModel, table=True):
    __tablename__ = "bookings"
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str | None  # 邮箱，如果accept就必须有值
    accept: bool | None  # 用户是否同意预约，如果为False则下面的信息可以为空
    record_date: date | None = Field(index=True)  # 预约日期，如果accept就必须有值
    time_period: str = Field()             # 时间段，如果accept就必须有值
    created_at: datetime = Field(default_factory=datetime.now)
```

我需要一个 fastapi 后端，能够查询排班表，（要支持一个参数limit，可以控制最多查看多少天以内的，和一个start_date参数，可以控制从哪一天开始，和一个参数need_records，用来表示是否需要看预约订单，默认为False），还要新增1列这个时间段的已预约人数，建议直接写sql，不实用sqlmodel关系可能会更简单
返回数据结构：

{
    "success": bool,
    "schedules": [],
    "records": [],  # 实际预约
}


第二个接口可以添加实际预约，添加的时候需要验证crcord_date - time_period 是否在schedules里面以及是否还有容量

第三步需要一个html前端，可以可视化第一个接口的数据，从而看到每个时段的排班和实际的预约情况，
我设想的每天有就是一行，每一个时段就是一个格子，然后显示这个时段的信息（几点到几点，预约人数/可预约人数），还有一个点击查看完整订单，点击后在屏幕的最下面区域展示出来订单


还需要一个更新数据的接口，从我的工具读取排班表然后写入数据库

尽量使用最新的写法（比如依赖注入会话）不要涉及依赖库的安装，我自己来安装。不要改动README.md