from pydantic_settings import BaseSettings
from functools import lru_cache
from dotenv import load_dotenv

load_dotenv()


class Settings(BaseSettings):
    # LLM
    google_api_key: str = ""

    # Web Search
    tavily_api_key: str = ""

    # Google OAuth2 (for Google Fit)
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/auth/google/callback"

    # Database
    database_url: str = "sqlite+aiosqlite:///./fitme.db"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # App
    app_secret_key: str = "change-this-secret-key"
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    # Google Fit API scopes
    google_fit_scopes: list[str] = [
        "https://www.googleapis.com/auth/fitness.activity.read",
        "https://www.googleapis.com/auth/fitness.body.read",
        "https://www.googleapis.com/auth/fitness.heart_rate.read",
        "https://www.googleapis.com/auth/fitness.sleep.read",
        "https://www.googleapis.com/auth/fitness.location.read",
    ]

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
