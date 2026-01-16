from sqlmodel import create_engine, Session
from typing import Generator

DATABASE_URL = "sqlite:///./schedule.db"

engine = create_engine(DATABASE_URL, echo=False)


def get_session() -> Generator[Session, None, None]:
    """依赖注入：获取数据库会话"""
    with Session(engine) as session:
        yield session
