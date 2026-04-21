from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timedelta
import httpx
import base64

from models.models import get_db, User, Subscription, PlanEnum
from api.auth import get_current_user
from config import settings

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])

PLAN_PRICES = {
    PlanEnum.STARTER: 9.0,
    PlanEnum.PROFESSIONAL: 29.0,
    PlanEnum.INSTITUTION: 99.0,
}
PLAN_PRICES_KES = {
    PlanEnum.STARTER: 1170,
    PlanEnum.PROFESSIONAL: 3770,
    PlanEnum.INSTITUTION: 12870,
}

class SubscribeRequest(BaseModel):
    plan: PlanEnum
    mpesa_phone: Optional[str] = None

class MPesaCallbackRequest(BaseModel):
    Body: dict

# ── GET MY SUBSCRIPTION ───────────────────────────────
@router.get("/me")
async def get_my_subscription(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Subscription).where(Subscription.user_id == user.id))
    sub = result.scalar_one_or_none()
    if not sub:
        raise HTTPException(status_code=404, detail="No subscription found")

    return {
        "plan": sub.plan.value,
        "price_usd": sub.price_usd,
        "price_kes": PLAN_PRICES_KES.get(sub.plan, 0),
        "is_active": sub.is_active,
        "current_period_end": sub.current_period_end.isoformat() if sub.current_period_end else None,
        "mpesa_phone": sub.mpesa_phone,
        "features": _plan_features(sub.plan),
    }

# ── SUBSCRIBE / UPGRADE ───────────────────────────────
@router.post("/subscribe")
async def subscribe(
    req: SubscribeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Subscription).where(Subscription.user_id == user.id))
    sub = result.scalar_one_or_none()
    if not sub:
        sub = Subscription(user_id=user.id)
        db.add(sub)

    sub.plan = req.plan
    sub.price_usd = PLAN_PRICES[req.plan]
    if req.mpesa_phone:
        sub.mpesa_phone = req.mpesa_phone
        # Initiate M-Pesa STK push
        if settings.MPESA_CONSUMER_KEY:
            try:
                stk_response = await mpesa_stk_push(
                    phone=req.mpesa_phone,
                    amount=PLAN_PRICES_KES[req.plan],
                    reference=f"ATHENA-{user.id}-{req.plan.value}",
                )
                await db.commit()
                return {
                    "message": "M-Pesa payment initiated",
                    "checkout_request_id": stk_response.get("CheckoutRequestID"),
                    "plan": req.plan.value,
                    "amount_kes": PLAN_PRICES_KES[req.plan],
                }
            except Exception as e:
                # Fall through to manual activation
                pass

    # Immediate activation (manual/test mode)
    sub.is_active = True
    sub.current_period_start = datetime.utcnow()
    sub.current_period_end = datetime.utcnow() + timedelta(days=30)
    await db.commit()
    return {
        "message": f"Subscribed to {req.plan.value}",
        "plan": req.plan.value,
        "price_usd": PLAN_PRICES[req.plan],
        "price_kes": PLAN_PRICES_KES[req.plan],
        "active": True,
        "expires": sub.current_period_end.isoformat(),
    }

# ── ADMIN: ALL SUBSCRIBERS + MRR ─────────────────────
@router.get("/admin/all")
async def get_all_subscribers(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin only")

    result = await db.execute(
        select(Subscription, User)
        .join(User, User.id == Subscription.user_id)
        .where(Subscription.is_active == True)
    )
    rows = result.all()
    mrr = sum(PLAN_PRICES[r.Subscription.plan] for r in rows)
    mrr_kes = mrr * 130  # approximate KES rate

    return {
        "subscribers": [
            {
                "user_id": r.User.id,
                "name": r.User.full_name,
                "email": r.User.email,
                "plan": r.Subscription.plan.value,
                "price_usd": r.Subscription.price_usd,
                "joined": r.User.created_at.isoformat(),
                "period_end": r.Subscription.current_period_end.isoformat() if r.Subscription.current_period_end else None,
            }
            for r in rows
        ],
        "total_active": len(rows),
        "mrr_usd": round(mrr, 2),
        "mrr_kes": round(mrr_kes, 0),
        "arr_usd": round(mrr * 12, 2),
        "breakdown": {
            "starter": sum(1 for r in rows if r.Subscription.plan == PlanEnum.STARTER),
            "professional": sum(1 for r in rows if r.Subscription.plan == PlanEnum.PROFESSIONAL),
            "institution": sum(1 for r in rows if r.Subscription.plan == PlanEnum.INSTITUTION),
        }
    }

# ── M-PESA INTEGRATION ───────────────────────────────
async def mpesa_stk_push(phone: str, amount: int, reference: str) -> dict:
    """Daraja API STK Push."""
    if not settings.MPESA_CONSUMER_KEY:
        raise ValueError("M-Pesa not configured")

    # Get access token
    auth = base64.b64encode(
        f"{settings.MPESA_CONSUMER_KEY}:{settings.MPESA_CONSUMER_SECRET}".encode()
    ).decode()
    async with httpx.AsyncClient() as client:
        token_resp = await client.get(
            "https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials",
            headers={"Authorization": f"Basic {auth}"}
        )
        token = token_resp.json()["access_token"]

        # STK push
        import time
        ts = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        password = base64.b64encode(
            f"{settings.MPESA_SHORTCODE}{settings.MPESA_PASSKEY}{ts}".encode()
        ).decode()

        payload = {
            "BusinessShortCode": settings.MPESA_SHORTCODE,
            "Password": password,
            "Timestamp": ts,
            "TransactionType": "CustomerPayBillOnline",
            "Amount": amount,
            "PartyA": phone.replace("+", "").replace(" ", ""),
            "PartyB": settings.MPESA_SHORTCODE,
            "PhoneNumber": phone.replace("+", "").replace(" ", ""),
            "CallBackURL": settings.MPESA_CALLBACK_URL,
            "AccountReference": reference,
            "TransactionDesc": f"ATHENA v8 Subscription",
        }
        resp = await client.post(
            "https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest",
            json=payload,
            headers={"Authorization": f"Bearer {token}"}
        )
        return resp.json()

# ── M-PESA CALLBACK ──────────────────────────────────
@router.post("/mpesa-callback")
async def mpesa_callback(req: Request, db: AsyncSession = Depends(get_db)):
    body = await req.json()
    callback = body.get("Body", {}).get("stkCallback", {})
    result_code = callback.get("ResultCode")

    if result_code == 0:
        # Payment successful
        account_ref = callback.get("CallbackMetadata", {})
        # Parse user_id from reference
        # Activate subscription
        pass

    return {"ResultCode": 0, "ResultDesc": "Success"}

def _plan_features(plan: PlanEnum) -> list[str]:
    base = ["Live GRS signals", "7-layer cognitive pipeline", "Multi-asset monitoring"]
    pro = base + ["Claude AI reasoning", "WhatsApp/Telegram alerts", "Backtest engine", "Paper trading"]
    inst = pro + ["Live broker connection", "Portfolio rebalancing", "Priority support", "API access"]
    return {
        PlanEnum.STARTER: base,
        PlanEnum.PROFESSIONAL: pro,
        PlanEnum.INSTITUTION: inst,
    }.get(plan, base)
