from sqlalchemy import Column, Integer, String, Text, DateTime, Enum, ForeignKey
from sqlalchemy.sql import func
from backend.models.database import Base
import enum


class MessageRole(str, enum.Enum):
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"
    SYSTEM = "system"


class ChatHistory(Base):
    __tablename__ = "chat_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(String(100), nullable=False, index=True)

    role = Column(Enum(MessageRole), nullable=False)
    content = Column(Text, nullable=False)

    timestamp = Column(DateTime, server_default=func.now())

    def __repr__(self):
        return f"<ChatHistory(user={self.user_id}, role={self.role}, session={self.session_id})>"
