from datetime import datetime

from pydantic import BaseModel


class HistoryOut(BaseModel):
    id: int
    text: str
    language: str
    created_at: datetime

    class Config:
        from_attributes = True
