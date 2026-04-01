from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from backend.config import get_settings
import json
import os

settings = get_settings()

# Path to store OAuth state temporarily
OAUTH_STATE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data", "oauth_state")
os.makedirs(OAUTH_STATE_DIR, exist_ok=True)


def create_oauth_flow(state: str | None = None) -> Flow:
    """Create a Google OAuth2 flow for Google Fit access."""
    client_config = {
        "web": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uris": [settings.google_redirect_uri],
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }

    flow = Flow.from_client_config(
        client_config,
        scopes=settings.google_fit_scopes + [
            "openid",
            "https://www.googleapis.com/auth/userinfo.email",
            "https://www.googleapis.com/auth/userinfo.profile",
        ],
        redirect_uri=settings.google_redirect_uri,
    )

    if state:
        flow.state = state

    return flow


def get_authorization_url() -> tuple[str, str]:
    """Generate the Google OAuth authorization URL.

    Returns:
        Tuple of (authorization_url, state)
    """
    flow = create_oauth_flow()
    authorization_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    return authorization_url, state


def exchange_code_for_tokens(code: str, state: str) -> dict:
    """Exchange the authorization code for access and refresh tokens.

    Returns:
        Dict with access_token, refresh_token, token_expiry, email, name
    """
    flow = create_oauth_flow(state=state)
    flow.fetch_token(code=code)

    credentials = flow.credentials

    # Get user info
    from googleapiclient.discovery import build
    service = build("oauth2", "v2", credentials=credentials)
    user_info = service.userinfo().get().execute()

    return {
        "access_token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "token_expiry": credentials.expiry.isoformat() if credentials.expiry else None,
        "email": user_info.get("email", ""),
        "name": user_info.get("name", ""),
    }


def refresh_credentials(access_token: str, refresh_token: str) -> dict | None:
    """Refresh expired Google OAuth credentials.

    Returns:
        Dict with new access_token and token_expiry, or None if refresh fails
    """
    try:
        credentials = Credentials(
            token=access_token,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
        )

        if credentials.expired or not credentials.valid:
            credentials.refresh(Request())

        return {
            "access_token": credentials.token,
            "token_expiry": credentials.expiry.isoformat() if credentials.expiry else None,
        }
    except Exception:
        return None


def build_credentials(access_token: str, refresh_token: str) -> Credentials:
    """Build a Credentials object from stored tokens."""
    return Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        scopes=settings.google_fit_scopes,
    )
