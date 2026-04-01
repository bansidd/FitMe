from sqlalchemy import Column, Integer, String, Float, Date, DateTime, ForeignKey, JSON
from sqlalchemy.sql import func
from backend.models.database import Base


class MetricCache(Base):
    __tablename__ = "metric_cache"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)

    metric_type = Column(String(50), nullable=False, index=True)
    # metric_type values: steps, heart_rate, calories, sleep, weight, distance, active_minutes
    date = Column(Date, nullable=False, index=True)
    value = Column(Float, nullable=False)

    # Full API response for detailed queries
    raw_data = Column(JSON, nullable=True)

    fetched_at = Column(DateTime, server_default=func.now())

    class Meta:
        unique_together = ("user_id", "metric_type", "date")

    def __repr__(self):
        return f"<MetricCache(user={self.user_id}, type={self.metric_type}, date={self.date}, value={self.value})>"
