from sqlalchemy import Column, Integer, String, Float, DateTime, Enum
from database import Base
import enum
from datetime import datetime, timezone

class PaymentStatus(str, enum.Enum):
    CREATED = "created"
    AUTHORIZED = "authorized"
    CAPTURED = "captured"
    REFUNDED = "refunded"
    FAILED = "failed"

class PaymentLog(Base):
    __tablename__ = "payment_logs"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(String, index=True, nullable=False)
    payment_id = Column(String, index=True, nullable=True)
    signature = Column(String, nullable=True)
    amount = Column(Float, nullable=False) # In rupees
    currency = Column(String, default="INR")
    status = Column(String, default=PaymentStatus.CREATED.value)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class SubscriptionStatus(str, enum.Enum):
    CREATED = "created"
    AUTHENTICATED = "authenticated"
    ACTIVE = "active"
    PAUSED = "paused"
    HALTED = "halted"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    EXPIRED = "expired"

class SubscriptionPlan(Base):
    __tablename__ = "subscription_plans"

    id = Column(Integer, primary_key=True, index=True)
    plan_id = Column(String, unique=True, index=True) # Razorpay plan_id
    name = Column(String)
    amount = Column(Float)
    currency = Column(String, default="INR")
    interval = Column(Integer, default=1)
    period = Column(String, default="monthly")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

class UserSubscription(Base):
    __tablename__ = "user_subscriptions"

    id = Column(Integer, primary_key=True, index=True)
    subscription_id = Column(String, unique=True, index=True) # Razorpay sub_id
    plan_id = Column(String, index=True)
    user_id = Column(String, index=True, nullable=True) # User tracking if any
    status = Column(String, default=SubscriptionStatus.CREATED.value)
    current_start = Column(DateTime, nullable=True)
    current_end = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String, unique=True, index=True, nullable=False)
    event_type = Column(String, nullable=False)
    processed_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
