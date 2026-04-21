from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    # App
    APP_NAME: str = "ATHENA v8"
    VERSION: str = "8.0.0"
    CREATOR: str = "LEE"
    CREATOR_CONTACT: str = "wilsonmutiga338@gmail.com"
    DEBUG: bool = False
    SECRET_KEY: str = "change-this-in-production-lee-athena-v8"

    # Database (Railway provides DATABASE_URL)
    DATABASE_URL: str = "postgresql+asyncpg://postgres:password@localhost:5432/athena_v8"

    # Redis (Railway provides REDIS_URL)
    REDIS_URL: str = "redis://localhost:6379"

    # JWT
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 720  # 30 days

    # Binance
    BINANCE_TESTNET_BASE: str = "https://testnet.binance.vision"
    BINANCE_LIVE_BASE: str = "https://api.binance.com"
    BINANCE_TESTNET_WS: str = "wss://testnet.binance.vision/ws"

    # Claude AI
    ANTHROPIC_API_KEY: Optional[str] = None
    CLAUDE_MODEL: str = "claude-sonnet-4-20250514"

    # M-Pesa (Daraja API)
    MPESA_CONSUMER_KEY: Optional[str] = None
    MPESA_CONSUMER_SECRET: Optional[str] = None
    MPESA_SHORTCODE: Optional[str] = None
    MPESA_PASSKEY: Optional[str] = None
    MPESA_CALLBACK_URL: Optional[str] = None

    # Signal engine
    SIGNAL_INTERVAL_SECONDS: int = 60
    SIGNAL_LOOKBACK: int = 80
    MAX_POSITION_PCT: float = 10.0  # % of portfolio per trade

    # CORS
    ALLOWED_ORIGINS: list = [
        "http://localhost:5173",
        "http://localhost:3000",
        "https://athena-v8.up.railway.app",
    ]

    class Config:
        env_file = ".env"
        case_sensitive = True

settings = Settings()
