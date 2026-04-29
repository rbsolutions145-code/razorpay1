import hmac
import hashlib
from fastapi import FastAPI, Depends, HTTPException, Request, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import os
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func
import razorpay
from database import engine, Base, get_db
from models import PaymentLog, PaymentStatus, SubscriptionPlan, UserSubscription, WebhookEvent, SubscriptionStatus
from schemas import OrderCreate, OrderResponse, PaymentVerification, SubscriptionCreate, SubscriptionResponse, SubscriptionCancel
from datetime import datetime, timezone, timedelta
from config import settings

app = FastAPI(title="Razorpay Integration Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
@app.get("/test", include_in_schema=False)
async def serve_test_page():
    html_path = os.path.join(os.path.dirname(__file__), "test_payment.html")
    return FileResponse(html_path, media_type="text/html")


rzp_client = razorpay.Client(auth=(settings.razorpay_key_id, settings.razorpay_key_secret))

@app.on_event("startup")
async def startup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

@app.post("/create_order", response_model=OrderResponse)
async def create_order(order: OrderCreate, db: AsyncSession = Depends(get_db)):
    # Amount in paise
    amount_in_paise = int(order.amount * 100)
    
    data = {
        "amount": amount_in_paise,
        "currency": order.currency,
        "payment_capture": "1" # Auto capture
    }
    
    print(f"Creating order for amount: {order.amount} {order.currency}")
    try:
        # Create order in Razorpay (running in threadpool to avoid blocking)
        import anyio
        rzp_order = await anyio.to_thread.run_sync(
            lambda: rzp_client.order.create(data=data)
        )
        print(f"Razorpay order created: {rzp_order['id']}")
    except Exception as e:
        print(f"Error creating order: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    
    # Log the order in database
    new_payment = PaymentLog(
        order_id=rzp_order['id'],
        amount=order.amount,
        currency=order.currency,
        status=PaymentStatus.CREATED.value
    )
    db.add(new_payment)
    await db.commit()
    
    return OrderResponse(
        order_id=rzp_order['id'],
        amount=order.amount,
        currency=order.currency
    )

@app.post("/verify_payment")
async def verify_payment(verification: PaymentVerification, db: AsyncSession = Depends(get_db)):
    # Verify signature
    params_dict = {
        'razorpay_order_id': verification.razorpay_order_id,
        'razorpay_payment_id': verification.razorpay_payment_id,
        'razorpay_signature': verification.razorpay_signature
    }
    
    print(f"Verifying payment for order: {verification.razorpay_order_id}")
    try:
        import anyio
        await anyio.to_thread.run_sync(
            lambda: rzp_client.utility.verify_payment_signature(params_dict)
        )
        print("Signature verification successful")
    except razorpay.errors.SignatureVerificationError:
        print("Signature verification failed")
        raise HTTPException(status_code=400, detail="Invalid signature")
    
    # Update database
    query = select(PaymentLog).where(PaymentLog.order_id == verification.razorpay_order_id)
    result = await db.execute(query)
    payment_log = result.scalar_one_or_none()
    
    if not payment_log:
        raise HTTPException(status_code=404, detail="Order not found")
        
    payment_log.payment_id = verification.razorpay_payment_id
    payment_log.signature = verification.razorpay_signature
    payment_log.status = PaymentStatus.CAPTURED.value
    
    await db.commit()
    
    return {"status": "success", "message": "Payment verified successfully"}

@app.get("/admin/revenue")
async def get_revenue(db: AsyncSession = Depends(get_db)):
    query = select(func.sum(PaymentLog.amount)).where(PaymentLog.status == PaymentStatus.CAPTURED.value)
    result = await db.execute(query)
    total_revenue = result.scalar() or 0.0
    return {"total_revenue_inr": total_revenue}

@app.post("/cron/grace_period")
async def grace_period_cron(db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    grace_cutoff = now - timedelta(days=2)
    
    query = select(UserSubscription).where(
        UserSubscription.status == SubscriptionStatus.ACTIVE.value,
        UserSubscription.current_end < grace_cutoff
    )
    result = await db.execute(query)
    subs = result.scalars().all()
    
    expired_count = 0
    for sub in subs:
        sub.status = SubscriptionStatus.EXPIRED.value
        expired_count += 1
        
    if expired_count > 0:
        await db.commit()
        
    return {"message": "Grace period check complete", "expired_subscriptions": expired_count}

@app.post("/seed_plans")
async def seed_plans(db: AsyncSession = Depends(get_db)):
    query = select(SubscriptionPlan)
    result = await db.execute(query)
    plans = result.scalars().all()
    if plans:
        return {"message": "Plans already seeded", "plans": plans}
        
    # Create plan in Razorpay
    plan_data = {
        "period": "monthly",
        "interval": 1,
        "item": {
            "name": "Pro Monthly",
            "amount": 99900, # 999 INR
            "currency": "INR",
            "description": "Pro features monthly subscription"
        }
    }
    
    try:
        rzp_plan = rzp_client.plan.create(data=plan_data)
        new_plan = SubscriptionPlan(
            plan_id=rzp_plan['id'],
            name=plan_data['item']['name'],
            amount=999.00,
            currency="INR",
            interval=1,
            period="monthly"
        )
        db.add(new_plan)
        await db.commit()
        return {"message": "Plan seeded", "plan_id": rzp_plan['id']}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/create_subscription", response_model=SubscriptionResponse)
async def create_subscription(sub_create: SubscriptionCreate, db: AsyncSession = Depends(get_db)):
    data = {
        "plan_id": sub_create.plan_id,
        "total_count": sub_create.total_count,
        "customer_notify": 1
    }
    
    print(f"Creating subscription for plan: {sub_create.plan_id}")
    try:
        import anyio
        rzp_sub = await anyio.to_thread.run_sync(
            lambda: rzp_client.subscription.create(data=data)
        )
        print(f"Razorpay subscription created: {rzp_sub['id']}")
    except Exception as e:
        print(f"Error creating subscription: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
        
    new_user_sub = UserSubscription(
        subscription_id=rzp_sub['id'],
        plan_id=sub_create.plan_id,
        status=rzp_sub['status']
    )
    db.add(new_user_sub)
    await db.commit()
    
    return SubscriptionResponse(
        subscription_id=rzp_sub['id'],
        plan_id=sub_create.plan_id,
        status=rzp_sub['status'],
        short_url=rzp_sub.get('short_url')
    )

@app.post("/cancel_subscription")
async def cancel_subscription(sub_cancel: SubscriptionCancel, db: AsyncSession = Depends(get_db)):
    try:
        # Razorpay cancellation options
        cancel_data = {"cancel_at_cycle_end": 1 if sub_cancel.cancel_at_cycle_end else 0}
        rzp_sub = rzp_client.subscription.cancel(sub_cancel.subscription_id, data=cancel_data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
    query = select(UserSubscription).where(UserSubscription.subscription_id == sub_cancel.subscription_id)
    result = await db.execute(query)
    user_sub = result.scalar_one_or_none()
    
    if user_sub:
        user_sub.status = rzp_sub['status']
        await db.commit()
        
    return {"message": "Subscription cancelled", "status": rzp_sub['status']}

@app.post("/webhook")
async def razorpay_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    payload = await request.body()
    signature = request.headers.get("X-Razorpay-Signature")
    
    if not signature:
        raise HTTPException(status_code=400, detail="Missing signature")
        
    try:
        rzp_client.utility.verify_webhook_signature(
            payload.decode('utf-8'),
            signature,
            settings.razorpay_webhook_secret
        )
    except razorpay.errors.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Invalid webhook signature")
        
    data = await request.json()
    event = data.get("event")
    event_id = request.headers.get("X-Razorpay-Event-Id") or (data.get("account_id", "") + "-" + event)
    
    if event_id:
        query = select(WebhookEvent).where(WebhookEvent.event_id == event_id)
        result = await db.execute(query)
        if result.scalar_one_or_none():
            return {"status": "ok", "message": "Event already processed"}
            
        new_event = WebhookEvent(event_id=event_id, event_type=event)
        db.add(new_event)
    
    if event == "payment.captured":
        payment_entity = data['payload']['payment']['entity']
        order_id = payment_entity.get('order_id')
        payment_id = payment_entity.get('id')
        
        if order_id:
            query = select(PaymentLog).where(PaymentLog.order_id == order_id)
            result = await db.execute(query)
            payment_log = result.scalar_one_or_none()
            
            if payment_log:
                payment_log.payment_id = payment_id
                payment_log.status = PaymentStatus.CAPTURED.value
                await db.commit()
                
    elif event == "payment.failed":
        payment_entity = data['payload']['payment']['entity']
        order_id = payment_entity.get('order_id')
        
        if order_id:
            query = select(PaymentLog).where(PaymentLog.order_id == order_id)
            result = await db.execute(query)
            payment_log = result.scalar_one_or_none()
            
            if payment_log:
                payment_log.status = PaymentStatus.FAILED.value
                await db.commit()
                
    elif event and event.startswith("subscription."):
        sub_entity = data['payload']['subscription']['entity']
        sub_id = sub_entity.get('id')
        status = sub_entity.get('status')
        current_start = sub_entity.get('current_start')
        current_end = sub_entity.get('current_end')
        
        if sub_id:
            query = select(UserSubscription).where(UserSubscription.subscription_id == sub_id)
            result = await db.execute(query)
            user_sub = result.scalar_one_or_none()
            
            if user_sub:
                user_sub.status = status
                if current_start:
                    user_sub.current_start = datetime.fromtimestamp(current_start, timezone.utc)
                if current_end:
                    user_sub.current_end = datetime.fromtimestamp(current_end, timezone.utc)
                await db.commit()
                
    await db.commit()
    return {"status": "ok"}
