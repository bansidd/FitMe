"""
Chat Router — WebSocket chat with the AI fitness coach + REST history endpoints.

Endpoints:
- WS   /chat/ws              → WebSocket for real-time chat streaming
- GET  /chat/history          → Get chat history for current session
- GET  /chat/sessions         → List all chat sessions
- DELETE /chat/sessions/{id}  → Delete a chat session
"""

import asyncio
import json
import uuid
from datetime import datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Request, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, distinct, delete

from backend.models.database import get_db
from backend.models.chat_history import ChatHistory, MessageRole
from backend.agents.fitness_coach import FitnessCoachAgent

router = APIRouter(prefix="/chat", tags=["chat"])

# Store active agent instances per user (in production, use Redis)
_active_agents: dict[int, FitnessCoachAgent] = {}


async def _get_or_create_agent(user_id: int) -> FitnessCoachAgent:
    """Get an existing agent or create a new one for the user."""
    if user_id not in _active_agents:
        agent = FitnessCoachAgent()
        await agent.initialize(user_id)
        _active_agents[user_id] = agent
    return _active_agents[user_id]


@router.websocket("/ws")
async def chat_websocket(websocket: WebSocket):
    """WebSocket endpoint for real-time chat with the fitness coach.

    Expected messages from client:
        {"message": "user text", "session_id": "optional-uuid"}

    Sends back:
        {"type": "stream", "content": "chunk"}  — streaming token
        {"type": "end", "content": "full response"}  — final message
        {"type": "error", "content": "error message"}  — on error
    """
    await websocket.accept()

    # Get user from session cookie (WebSocket shares the HTTP session)
    user_id = websocket.session.get("user_id") if hasattr(websocket, "session") else None

    # For development, allow unauthenticated access with default user
    if not user_id:
        user_id = 1

    try:
        agent = await _get_or_create_agent(user_id)
    except Exception as e:
        await websocket.send_json({"type": "error", "content": f"Failed to initialize agent: {str(e)}"})
        await websocket.close()
        return

    try:
        while True:
            data = await websocket.receive_json()
            user_message = data.get("message", "").strip()
            session_id = data.get("session_id", str(uuid.uuid4()))

            if not user_message:
                await websocket.send_json({"type": "error", "content": "Empty message"})
                continue

            # Save user message to DB
            async for db in get_db():
                user_chat = ChatHistory(
                    user_id=user_id,
                    session_id=session_id,
                    role=MessageRole.USER,
                    content=user_message,
                )
                db.add(user_chat)
                await db.commit()
                break

            # Stream the response
            full_response = ""
            try:
                async for chunk in agent.stream_chat(user_message, session_id):
                    full_response += chunk
                    await websocket.send_json({"type": "stream", "content": chunk})

                # Send end marker
                await websocket.send_json({"type": "end", "content": full_response})

                # Save assistant response to DB
                async for db in get_db():
                    assistant_chat = ChatHistory(
                        user_id=user_id,
                        session_id=session_id,
                        role=MessageRole.ASSISTANT,
                        content=full_response,
                    )
                    db.add(assistant_chat)
                    await db.commit()
                    break

            except Exception as e:
                error_msg = f"Error generating response: {str(e)}"
                await websocket.send_json({"type": "error", "content": error_msg})

    except WebSocketDisconnect:
        # Clean up agent when user disconnects
        pass
    except Exception as e:
        try:
            await websocket.send_json({"type": "error", "content": str(e)})
        except Exception:
            pass


@router.get("/history")
async def get_chat_history(
    request: Request,
    session_id: str = Query(..., description="Chat session ID"),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """Get chat history for a specific session."""
    user_id = request.session.get("user_id", 1)

    result = await db.execute(
        select(ChatHistory)
        .where(ChatHistory.user_id == user_id, ChatHistory.session_id == session_id)
        .order_by(ChatHistory.timestamp.asc())
        .limit(limit)
    )
    messages = result.scalars().all()

    return {
        "session_id": session_id,
        "messages": [
            {
                "id": msg.id,
                "role": msg.role.value,
                "content": msg.content,
                "timestamp": msg.timestamp.isoformat() if msg.timestamp else None,
            }
            for msg in messages
        ],
    }


@router.get("/sessions")
async def list_sessions(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """List all chat sessions for the current user."""
    user_id = request.session.get("user_id", 1)

    result = await db.execute(
        select(
            ChatHistory.session_id,
            func.min(ChatHistory.timestamp).label("started_at"),
            func.max(ChatHistory.timestamp).label("last_message_at"),
            func.count(ChatHistory.id).label("message_count"),
        )
        .where(ChatHistory.user_id == user_id)
        .group_by(ChatHistory.session_id)
        .order_by(func.max(ChatHistory.timestamp).desc())
    )
    sessions = result.all()

    return {
        "sessions": [
            {
                "session_id": s.session_id,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "last_message_at": s.last_message_at.isoformat() if s.last_message_at else None,
                "message_count": s.message_count,
            }
            for s in sessions
        ],
    }


@router.delete("/sessions/{session_id}")
async def delete_session(
    request: Request,
    session_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Delete a chat session and all its messages."""
    user_id = request.session.get("user_id", 1)

    await db.execute(
        delete(ChatHistory).where(
            ChatHistory.user_id == user_id,
            ChatHistory.session_id == session_id,
        )
    )
    await db.commit()

    return {"deleted": True, "session_id": session_id}
