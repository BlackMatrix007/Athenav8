from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy import String, Float, Integer, Boolean, DateTime, ForeignKey, JSON, Text, Enum
from datetime import datetime
from typing import Optional, List
import enum
from config import settings

engine = create_async_engine(settings.DATABASE_URL, echo=settings.DEBUG)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

# ── DEPENDENCY ──────────────────────────────────────
async def get_db():
    async with AsyncSessionLocal() as session:
        yield session

# ── ENUMS ───────────────────────────────────────────
class SignalEnum(str, enum.Enum):
    ACT = "ACT"
    SELL = "SELL"
    PRESERVE = "PRESERVE"
    OBSERVE = "OBSERVE"

class RegimeEnum(str, enum.Enum):
    CALM = "CALM"
    VOLATILE = "VOLATILE"
    CHAOTIC = "CHAOTIC"

class PlanEnum(str, enum.Enum):
    STARTER = "STARTER"        # $9/month
    PROFESSIONAL = "PROFESSIONAL"  # $29/month
    INSTITUTION = "INSTITUTION"    # $99/month

class OrderSideEnum(str, enum.Enum):
    BUY = "BUY"
    SELL = "SELL"

class BrokerModeEnum(str, enum.Enum):
    TESTNET = "TESTNET"
    LIVE = "LIVE"

# ── USER ─────────────────────────────────────────────
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    subscription: Mapped[Optional["Subscription"]] = relationship(back_populates="user", uselist=False)
    portfolio: Mapped[Optional["Portfolio"]] = relationship(back_populates="user", uselist=False)
    trades: Mapped[List["Trade"]] = relationship(back_populates="user")
    api_keys: Mapped[Optional["UserAPIKeys"]] = relationship(back_populates="user", uselist=False)
    alerts: Mapped[Optional["AlertConfig"]] = relationship(back_populates="user", uselist=False)
    memory: Mapped[Optional["AgentMemory"]] = relationship(back_populates="user", uselist=False)

# ── SUBSCRIPTION ─────────────────────────────────────
class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    plan: Mapped[PlanEnum] = mapped_column(Enum(PlanEnum), default=PlanEnum.STARTER)
    price_usd: Mapped[float] = mapped_column(Float, default=9.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    trial_ends_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    current_period_start: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    current_period_end: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    mpesa_phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    stripe_customer_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship(back_populates="subscription")

# ── SIGNAL ───────────────────────────────────────────
class Signal(Base):
    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String(20), index=True)
    timeframe: Mapped[str] = mapped_column(String(5))
    signal: Mapped[SignalEnum] = mapped_column(Enum(SignalEnum))
    confidence: Mapped[float] = mapped_column(Float)
    regime: Mapped[RegimeEnum] = mapped_column(Enum(RegimeEnum))
    volatility: Mapped[float] = mapped_column(Float)
    mean_return: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)

    # Pipeline breakdown
    grs_signal: Mapped[str] = mapped_column(String(10))
    galaxy_signal: Mapped[str] = mapped_column(String(10))
    claude_signal: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    nnfx_score: Mapped[int] = mapped_column(Integer, default=0)
    pipeline_log: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Meta
    rl_generation: Mapped[int] = mapped_column(Integer, default=0)
    rl_win_rate: Mapped[float] = mapped_column(Float, default=55.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

# ── PORTFOLIO ────────────────────────────────────────
class Portfolio(Base):
    __tablename__ = "portfolios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    cash: Mapped[float] = mapped_column(Float, default=10000.0)
    equity: Mapped[float] = mapped_column(Float, default=10000.0)
    start_balance: Mapped[float] = mapped_column(Float, default=10000.0)
    total_profit: Mapped[float] = mapped_column(Float, default=0.0)
    wins: Mapped[int] = mapped_column(Integer, default=0)
    losses: Mapped[int] = mapped_column(Integer, default=0)
    daily_loss: Mapped[float] = mapped_column(Float, default=0.0)
    equity_curve: Mapped[Optional[list]] = mapped_column(JSON, default=list)
    open_positions: Mapped[Optional[dict]] = mapped_column(JSON, default=dict)
    broker_mode: Mapped[BrokerModeEnum] = mapped_column(Enum(BrokerModeEnum), default=BrokerModeEnum.TESTNET)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship(back_populates="portfolio")

# ── TRADE ────────────────────────────────────────────
class Trade(Base):
    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(20))
    side: Mapped[OrderSideEnum] = mapped_column(Enum(OrderSideEnum))
    entry_price: Mapped[float] = mapped_column(Float)
    exit_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    quantity: Mapped[float] = mapped_column(Float)
    size_usd: Mapped[float] = mapped_column(Float)
    pnl: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fee: Mapped[float] = mapped_column(Float, default=0.0)
    slippage: Mapped[float] = mapped_column(Float, default=0.0)
    signal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("signals.id"), nullable=True)
    regime: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    pipeline_signal: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    broker_order_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    user: Mapped["User"] = relationship(back_populates="trades")

# ── USER API KEYS ─────────────────────────────────────
class UserAPIKeys(Base):
    __tablename__ = "user_api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    # Encrypted in practice — storing hashed/encrypted versions
    binance_api_key_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    binance_secret_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    binance_testnet: Mapped[bool] = mapped_column(Boolean, default=True)
    anthropic_key_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship(back_populates="api_keys")

# ── ALERT CONFIG ──────────────────────────────────────
class AlertConfig(Base):
    __tablename__ = "alert_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    whatsapp_number: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    telegram_chat_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    push_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    voice_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    min_confidence: Mapped[float] = mapped_column(Float, default=0.65)
    alert_on: Mapped[str] = mapped_column(String(20), default="SIGNAL_CHANGE")
    wa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    tg_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship(back_populates="alerts")

# ── AGENT MEMORY (per user) ───────────────────────────
class AgentMemory(Base):
    __tablename__ = "agent_memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    stm_count: Mapped[int] = mapped_column(Integer, default=0)
    epis_count: Mapped[int] = mapped_column(Integer, default=0)
    sem_count: Mapped[int] = mapped_column(Integer, default=0)
    proc_count: Mapped[int] = mapped_column(Integer, default=0)
    consol_pct: Mapped[float] = mapped_column(Float, default=0.0)
    rl_gen: Mapped[int] = mapped_column(Integer, default=0)
    rl_win_rate: Mapped[float] = mapped_column(Float, default=55.0)
    rl_q_table: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    goals: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    replay_buffer: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship(back_populates="memory")

# ── BACKTEST RESULT ───────────────────────────────────
class BacktestResult(Base):
    __tablename__ = "backtest_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(20))
    period: Mapped[str] = mapped_column(String(10))
    interval: Mapped[str] = mapped_column(String(5))
    start_capital: Mapped[float] = mapped_column(Float)
    final_equity: Mapped[float] = mapped_column(Float)
    total_return_pct: Mapped[float] = mapped_column(Float)
    win_rate: Mapped[float] = mapped_column(Float)
    max_drawdown: Mapped[float] = mapped_column(Float)
    sharpe_ratio: Mapped[float] = mapped_column(Float)
    total_trades: Mapped[int] = mapped_column(Integer)
    grade: Mapped[str] = mapped_column(String(2))
    equity_curve: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    regime_stats: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    trades_log: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    pipeline_stats: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
