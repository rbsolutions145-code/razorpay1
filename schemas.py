from pydantic import BaseModel
from typing import Optional

class OrderCreate(BaseModel):
    amount: float # amount in rupees
    currency: str = "INR"

class OrderResponse(BaseModel):
    order_id: str
    amount: float
    currency: str

class PaymentVerification(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str

class SubscriptionCreate(BaseModel):
    plan_id: str
    total_count: int = 12

class SubscriptionResponse(BaseModel):
    subscription_id: str
    plan_id: str
    status: str
    short_url: Optional[str] = None

class SubscriptionCancel(BaseModel):
    subscription_id: str
    cancel_at_cycle_end: bool = False
