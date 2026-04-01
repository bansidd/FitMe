from sqlalchemy import Column, Integer, String, Text, DateTime, JSON
from sqlalchemy.sql import func
from backend.models.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)

    # Google OAuth tokens (encrypted at rest)
    google_access_token = Column(Text, nullable=True)
    google_refresh_token = Column(Text, nullable=True)
    token_expiry = Column(DateTime, nullable=True)

    # User preferences
    preferences = Column(JSON, default=lambda: {
        "sports": [],
        "fitness_level": "intermediate",  # beginner, intermediate, advanced
        "preferred_location": "any",  # home, gym, outdoor, playground, any
        "available_equipment": [],  # list of equipment user has
        "units": "metric",  # metric or imperial
        "daily_step_goal": 10000,
        "notification_time": "21:00",
    })

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    def __repr__(self):
        return f"<User(id={self.id}, email={self.email})>"
