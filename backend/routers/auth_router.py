"""
Auth Router — Google OAuth2 endpoints for Google Fit access.

Endpoints:
- GET  /auth/google/login    → Redirects to Google consent screen
- GET  /auth/google/callback → Handles OAuth callback, stores tokens
- POST /auth/google/refresh  → Refresh expired tokens
- GET  /auth/status          → Check current auth status
- POST /auth/logout          → Clear user session
"""

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime

from backend.auth.google_oauth import (
    get_authorization_url,
    exchange_code_for_tokens,
    refresh_credentials,
)
from backend.models.database import get_db
from backend.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/google/login")
async def google_login(request: Request):
    """Start the Google OAuth2 flow. Redirects to Google consent screen."""
    authorization_url, state = get_authorization_url()

    # Store state in a direct cookie (session cookies can get lost during OAuth redirects)
    response = RedirectResponse(url=authorization_url)
    response.set_cookie(
        key="oauth_state",
        value=state,
        max_age=600,  # 10 minutes
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/google/callback")
async def google_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    db: AsyncSession = Depends(get_db),
):
    """Handle Google OAuth2 callback after user grants consent."""
    if error:
        return RedirectResponse(url=f"/?error={error}")

    if not code:
        raise HTTPException(status_code=400, detail="No authorization code received")

    # Verify state for CSRF protection (read from direct cookie)
    stored_state = request.cookies.get("oauth_state")
    if not stored_state or stored_state != state:
        raise HTTPException(status_code=400, detail="Invalid OAuth state")

    try:
        token_data = exchange_code_for_tokens(code, state)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Token exchange failed: {str(e)}")

    email = token_data["email"]
    name = token_data["name"]

    # Find or create user
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user:
        # Update tokens
        user.google_access_token = token_data["access_token"]
        user.google_refresh_token = token_data["refresh_token"]
        if token_data.get("token_expiry"):
            user.token_expiry = datetime.fromisoformat(token_data["token_expiry"])
    else:
        # Create new user
        user = User(
            email=email,
            name=name,
            google_access_token=token_data["access_token"],
            google_refresh_token=token_data["refresh_token"],
            token_expiry=datetime.fromisoformat(token_data["token_expiry"])
            if token_data.get("token_expiry")
            else None,
        )
        db.add(user)

    await db.commit()
    await db.refresh(user)

    # Store user info in session
    request.session["user_id"] = user.id
    request.session["user_email"] = user.email
    request.session["user_name"] = user.name

    # Clear OAuth state cookie
    response = RedirectResponse(url="/dashboard")
    response.delete_cookie("oauth_state")
    return response


@router.post("/google/refresh")
async def refresh_tokens(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Refresh expired Google OAuth tokens."""
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user or not user.google_refresh_token:
        raise HTTPException(status_code=400, detail="No refresh token available")

    new_tokens = refresh_credentials(
        user.google_access_token, user.google_refresh_token
    )

    if not new_tokens:
        # Refresh failed — user needs to re-authenticate
        return {"status": "failed", "message": "Token refresh failed. Please re-authenticate."}

    user.google_access_token = new_tokens["access_token"]
    if new_tokens.get("token_expiry"):
        user.token_expiry = datetime.fromisoformat(new_tokens["token_expiry"])

    await db.commit()

    return {"status": "refreshed"}


@router.get("/status")
async def auth_status(request: Request, db: AsyncSession = Depends(get_db)):
    """Check current authentication status."""
    user_id = request.session.get("user_id")
    if not user_id:
        return {"authenticated": False}

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        request.session.clear()
        return {"authenticated": False}

    # Check if tokens are still valid
    token_valid = True
    if user.token_expiry and user.token_expiry < datetime.utcnow():
        token_valid = False

    return {
        "authenticated": True,
        "user": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "google_fit_connected": bool(user.google_access_token),
            "token_valid": token_valid,
        },
    }


@router.post("/logout")
async def logout(request: Request):
    """Clear user session."""
    request.session.clear()
    return RedirectResponse(url="/", status_code=303)
