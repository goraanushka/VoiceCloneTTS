from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Float, Text
from sqlalchemy.orm import relationship
from datetime import datetime
from app.database.db import Base
class User(Base):
    __tablename__='users'
    id=Column(Integer, primary_key=True); name=Column(String(120), default='Guest'); created_at=Column(DateTime, default=datetime.utcnow)
    generations=relationship('GenerationHistory', back_populates='user')
class GenerationHistory(Base):
    __tablename__='generation_history'
    id=Column(Integer, primary_key=True); user_id=Column(Integer, ForeignKey('users.id'), nullable=False); text=Column(Text); output_file=Column(String(255)); language=Column(String(10)); created_at=Column(DateTime, default=datetime.utcnow)
    user=relationship('User', back_populates='generations')
