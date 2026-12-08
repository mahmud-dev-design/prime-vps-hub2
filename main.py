import os, json, hmac, hashlib, time, secrets, urllib.parse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional

import requests
from fastapi import FastAPI, HTTPException, Request, Header
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, String, Integer, Boolean, DateTime, Numeric, Text, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

APP_NAME = "PRIME VPS HUB"
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./prime_vps_hub.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160), default="Customer")
    username: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class PackagePrice(Base):
    __tablename__ = "package_prices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    package_name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    selling_price: Mapped[Decimal] = mapped_column(Numeric(12,2))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    telegram_id: Mapped[str] = mapped_column(String(40), index=True)
    package_name: Mapped[str] = mapped_column(String(100))
    amount: Mapped[Decimal] = mapped_column(Numeric(12,2))
    status: Mapped[str] = mapped_column(String(40), default="pending_payment")
    transaction_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, unique=True)
    vps_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    vps_payload: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class VPSRecord(Base):
    __tablename__ = "vps_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[str] = mapped_column(String(40), index=True)
    order_code: Mapped[str] = mapped_column(String(40), unique=True)
    vps_name: Mapped[str] = mapped_column(String(100), unique=True)
    package_name: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(40), default="provisioning")
    details_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(engine)

app = FastAPI(title=APP_NAME, version="1.0.0")
@app.get("/static/{asset_name}")
def static_asset(asset_name: str):
    allowed = {"style.css", "app.js", "admin.js"}
    if asset_name not in allowed:
        raise HTTPException(404, "Asset not found")
    return FileResponse(asset_name)

def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()

def now_ts():
    return int(time.time())

def admin_ok(key: Optional[str]) -> bool:
    return bool(env("ADMIN_KEY")) and hmac.compare_digest(key or "", env("ADMIN_KEY"))

def verify_telegram_init_data(init_data: str) -> dict:
    token = env("TELEGRAM_BOT_TOKEN")
    if not token:
        raise HTTPException(503, "Telegram bot token is not configured")
    parsed = urllib.parse.parse_qs(init_data, keep_blank_values=True)
    received_hash = parsed.get("hash", [""])[0]
    if not received_hash:
        raise HTTPException(401, "Missing Telegram signature")
    data_check = "\n".join(f"{k}={v[0]}" for k, v in sorted(parsed.items()) if k != "hash")
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash):
        raise HTTPException(401, "Invalid Telegram signature")
    auth_date = int(parsed.get("auth_date", ["0"])[0])
    if now_ts() - auth_date > 86400:
        raise HTTPException(401, "Telegram session expired. Reopen the Mini App.")
    try:
        user_data = json.loads(parsed.get("user", ["{}"])[0])
    except Exception:
        raise HTTPException(401, "Invalid Telegram user data")
    if not user_data.get("id"):
        raise HTTPException(401, "Telegram user not found")
    return user_data

def current_user(request: Request, init_data_header: Optional[str]) -> dict:
    init_data = init_data_header or request.headers.get("X-Telegram-Init-Data", "")
    if not init_data:
        raise HTTPException(401, "Open this app from your Telegram bot")
    return verify_telegram_init_data(init_data)

def freepay_headers():
    keys = ["FREEPAY_API_KEY", "FREEPAY_SECRET_KEY", "FREEPAY_BRAND_KEY"]
    missing = [k for k in keys if not env(k)]
    if missing:
        raise HTTPException(503, "Free Pay credentials are not configured: " + ", ".join(missing))
    return {
        "API-KEY": env("FREEPAY_API_KEY"),
        "SECRET-KEY": env("FREEPAY_SECRET_KEY"),
        "BRAND-KEY": env("FREEPAY_BRAND_KEY"),
        "Content-Type": "application/json",
    }

def kids_headers():
    if not env("KIDSVPS_API_KEY"):
        raise HTTPException(503, "KidsVPS API key is not configured")
    return {"Authorization": f"Bearer {env('KIDSVPS_API_KEY')}", "Content-Type": "application/json"}

def public_base(request: Request):
    configured = env("PUBLIC_BASE_URL").rstrip("/")
    if configured:
        return configured
    return str(request.base_url).rstrip("/")

def kids_request(method: str, path: str, **kwargs):
    try:
        extra_headers = kwargs.pop("headers", {}) or {}
        request_headers = {**kids_headers(), **extra_headers}
        response = requests.request(method, "https://api.reseller.wabsite.top/v1" + path,
                                    headers=request_headers, timeout=25, **kwargs)
        data = response.json()
    except requests.RequestException as exc:
        raise HTTPException(502, f"VPS provider connection error: {exc}")
    except ValueError:
        raise HTTPException(502, "VPS provider returned an invalid response")
    if response.status_code >= 400 or (isinstance(data, dict) and data.get("ok") is False):
        raise HTTPException(502, f"VPS provider error: {data.get('error', data) if isinstance(data, dict) else data}")
    return data

def ensure_user(db, tg_user):
    uid = str(tg_user["id"])
    user = db.scalar(select(User).where(User.telegram_id == uid))
    if not user:
        user = User(telegram_id=uid)
        db.add(user)
    user.name = " ".join(x for x in [tg_user.get("first_name"), tg_user.get("last_name")] if x) or "Customer"
    user.username = tg_user.get("username")
    db.commit()
    return user

def get_prices(db):
    return {p.package_name: p for p in db.scalars(select(PackagePrice)).all()}

@app.get("/", response_class=HTMLResponse)
def home():
    with open("index.html", encoding="utf-8") as f:
        return f.read()

@app.get("/health")
def health():
    return {"ok": True, "service": APP_NAME, "time": datetime.now(timezone.utc).isoformat()}

@app.get("/api/config")
def public_config():
    return {"brand": APP_NAME, "currency": "BDT", "telegram_required": True}

@app.get("/api/packages")
def packages(request: Request, x_telegram_init_data: Optional[str] = Header(default=None)):
    current_user(request, x_telegram_init_data)
    provider = kids_request("GET", "/packages")
    raw = provider.get("packages", provider if isinstance(provider, list) else [])
    with SessionLocal() as db:
        prices = get_prices(db)
        result = []
        for item in raw:
            name = item.get("name") or item.get("package") or item.get("id")
            if not name:
                continue
            price = prices.get(str(name))
            result.append({
                "name": str(name),
                "description": item.get("description", ""),
                "specs": item,
                "selling_price": str(price.selling_price) if price and price.enabled else None,
                "available": bool(price and price.enabled),
            })
    return {"packages": result}

class PaymentStart(BaseModel):
    package_name: str = Field(min_length=1, max_length=100)
    cus_email: str = Field(min_length=3, max_length=180)
    cus_name: str = Field(min_length=1, max_length=160)

@app.post("/api/payment/start")
def payment_start(payload: PaymentStart, request: Request, x_telegram_init_data: Optional[str] = Header(default=None)):
    tg = current_user(request, x_telegram_init_data)
    base = public_base(request)
    with SessionLocal() as db:
        ensure_user(db, tg)
        price = db.scalar(select(PackagePrice).where(PackagePrice.package_name == payload.package_name, PackagePrice.enabled == True))
        if not price:
            raise HTTPException(400, "This package is not currently available for sale")
        order_code = "PVH-" + secrets.token_hex(6).upper()
        order = Order(order_code=order_code, telegram_id=str(tg["id"]), package_name=payload.package_name,
                      amount=price.selling_price, status="creating_payment")
        db.add(order)
        db.commit()
        body = {
            "cus_name": payload.cus_name,
            "cus_email": payload.cus_email,
            "amount": str(price.selling_price),
            "success_url": base + "/payment/return",
            "cancel_url": base + "/payment/cancel",
            "metadata": {"order_code": order_code, "telegram_id": str(tg["id"]), "package_name": payload.package_name}
        }
        try:
            response = requests.post("https://freepay-api.bdwab.top/api/payment/create",
                                     headers=freepay_headers(), json=body, timeout=25)
            data = response.json()
        except requests.RequestException:
            order.status = "payment_create_failed"; db.commit()
            raise HTTPException(502, "Free Pay is temporarily unreachable")
        except ValueError:
            order.status = "payment_create_failed"; db.commit()
            raise HTTPException(502, "Free Pay returned an invalid response")
        if response.status_code >= 400 or data.get("status") is not True or not data.get("payment_url"):
            order.status = "payment_create_failed"; db.commit()
            raise HTTPException(502, data.get("message", "Could not create payment"))
        order.status = "pending_payment"
        db.commit()
        return {"ok": True, "order_code": order_code, "payment_url": data["payment_url"]}

def provision_order(db, order: Order, verified: dict):
    txid = str(verified.get("transaction_id") or "")
    if not txid:
        raise HTTPException(409, "Verified transaction has no transaction_id")
    if verified.get("status") != "COMPLETED":
        raise HTTPException(409, "Payment is not completed")
    try:
        verified_amount = Decimal(str(verified.get("amount", "0")))
    except InvalidOperation:
        raise HTTPException(409, "Invalid verified payment amount")
    if verified_amount != Decimal(order.amount):
        raise HTTPException(409, "Payment amount does not match this order")
    metadata = verified.get("metadata") or verified.get("meta_data") or {}
    if str(metadata.get("order_code", "")) != order.order_code:
        raise HTTPException(409, "Payment order reference does not match")
    if str(metadata.get("telegram_id", "")) != order.telegram_id:
        raise HTTPException(409, "Payment customer does not match")
    existing = db.scalar(select(Order).where(Order.transaction_id == txid))
    if existing and existing.id != order.id:
        raise HTTPException(409, "This transaction has already been used")
    if order.status in ("paid", "provisioning", "active"):
        return
    order.transaction_id = txid
    order.status = "paid"
    db.commit()
    # Stable name and idempotency key prevent duplicate VPS creation on retry.
    vps_name = "pvh" + order.order_code.lower().replace("-", "")[:18]
    order.vps_name = vps_name
    order.status = "provisioning"
    db.commit()
    try:
        result = kids_request("POST", "/vps", json={
            "package": order.package_name,
            "name": vps_name,
            "contact": order.telegram_id
        }, headers={"Idempotency-Key": order.order_code})
        vps_data = result.get("vps", result)
        record = db.scalar(select(VPSRecord).where(VPSRecord.order_code == order.order_code))
        if not record:
            record = VPSRecord(telegram_id=order.telegram_id, order_code=order.order_code,
                               vps_name=vps_name, package_name=order.package_name)
            db.add(record)
        record.status = vps_data.get("status", "provisioning")
        record.details_json = json.dumps(vps_data)
        order.vps_payload = json.dumps(vps_data)
        order.status = "active" if record.status == "running" else "provisioning"
        db.commit()
    except Exception as exc:
        order.status = "paid_provision_failed"
        order.vps_payload = json.dumps({"error": str(exc)})
        db.commit()
        raise

@app.get("/payment/return")
def payment_return(request: Request, transactionId: str = "", status: str = ""):
    if not transactionId:
        return HTMLResponse("<h2>Payment reference missing</h2><p>Return to PRIME VPS HUB and contact support if money was deducted.</p>", status_code=400)
    try:
        response = requests.post("https://freepay-api.bdwab.top/api/payment/verify",
                                 headers=freepay_headers(), json={"transaction_id": transactionId}, timeout=25)
        verified = response.json()
    except Exception:
        return HTMLResponse("<h2>Verification pending</h2><p>Reopen the Mini App and check your order shortly.</p>", status_code=503)
    if response.status_code >= 400 or verified.get("status") != "COMPLETED":
        return HTMLResponse("<h2>Payment not confirmed</h2><p>Your order has not been activated. Please check again later.</p>", status_code=400)
    metadata = verified.get("metadata") or verified.get("meta_data") or {}
    order_code = str(metadata.get("order_code", ""))
    if not order_code:
        return HTMLResponse("<h2>Order reference missing</h2><p>Please contact support with your transaction ID.</p>", status_code=409)
    with SessionLocal() as db:
        order = db.scalar(select(Order).where(Order.order_code == order_code))
        if not order:
            return HTMLResponse("<h2>Order not found</h2><p>Please contact support.</p>", status_code=404)
        try:
            provision_order(db, order, verified)
        except Exception:
            return HTMLResponse("<h2>Payment received — VPS processing delayed</h2><p>Your payment was verified. The system will retry provisioning safely. Keep your order code: " + order_code + "</p>", status_code=202)
    return RedirectResponse(url="/?payment=verified&order=" + urllib.parse.quote(order_code), status_code=303)

@app.get("/payment/cancel", response_class=HTMLResponse)
def payment_cancel():
    return HTMLResponse("<h2>Payment cancelled or not completed</h2><p>You can return to PRIME VPS HUB and try again.</p>")

@app.get("/api/orders")
def my_orders(request: Request, x_telegram_init_data: Optional[str] = Header(default=None)):
    tg = current_user(request, x_telegram_init_data)
    with SessionLocal() as db:
        orders = db.scalars(select(Order).where(Order.telegram_id == str(tg["id"])).order_by(Order.id.desc()).limit(30)).all()
        return {"orders": [{"order_code": o.order_code, "package": o.package_name, "amount": str(o.amount),
                            "status": o.status, "created_at": o.created_at.isoformat()} for o in orders]}

@app.get("/api/vps")
def my_vps(request: Request, x_telegram_init_data: Optional[str] = Header(default=None)):
    tg = current_user(request, x_telegram_init_data)
    with SessionLocal() as db:
        records = db.scalars(select(VPSRecord).where(VPSRecord.telegram_id == str(tg["id"])).order_by(VPSRecord.id.desc())).all()
        return {"vps": [{"name": r.vps_name, "package": r.package_name, "status": r.status,
                         "details": json.loads(r.details_json or "{}")} for r in records]}

class PowerRequest(BaseModel):
    action: str

@app.post("/api/vps/{name}/power")
def vps_power(name: str, payload: PowerRequest, request: Request, x_telegram_init_data: Optional[str] = Header(default=None)):
    tg = current_user(request, x_telegram_init_data)
    if payload.action not in {"start", "stop", "restart"}:
        raise HTTPException(400, "Unsupported power action")
    with SessionLocal() as db:
        record = db.scalar(select(VPSRecord).where(VPSRecord.vps_name == name, VPSRecord.telegram_id == str(tg["id"])))
        if not record:
            raise HTTPException(404, "VPS not found")
        result = kids_request("POST", f"/vps/{urllib.parse.quote(name)}/power", json={"action": payload.action})
        record.status = result.get("status", payload.action + "ing")
        db.commit()
        return {"ok": True, "result": result}

@app.get("/api/admin/summary")
def admin_summary(x_admin_key: Optional[str] = Header(default=None)):
    if not admin_ok(x_admin_key):
        raise HTTPException(401, "Unauthorized")
    with SessionLocal() as db:
        return {
            "orders": db.query(Order).count(),
            "paid": db.query(Order).filter(Order.status.in_(["paid","provisioning","active","paid_provision_failed"])).count(),
            "users": db.query(User).count(),
            "vps": db.query(VPSRecord).count(),
            "provider": kids_request("GET", "/balance")
        }

class AdminPrice(BaseModel):
    package_name: str
    selling_price: Decimal
    enabled: bool = True

@app.get("/api/admin/prices")
def admin_prices(x_admin_key: Optional[str] = Header(default=None)):
    if not admin_ok(x_admin_key):
        raise HTTPException(401, "Unauthorized")
    with SessionLocal() as db:
        return {"prices": [{"package_name": p.package_name, "selling_price": str(p.selling_price), "enabled": p.enabled}
                           for p in db.scalars(select(PackagePrice)).all()]}

@app.post("/api/admin/prices")
def save_price(payload: AdminPrice, x_admin_key: Optional[str] = Header(default=None)):
    if not admin_ok(x_admin_key):
        raise HTTPException(401, "Unauthorized")
    if payload.selling_price <= 0:
        raise HTTPException(400, "Selling price must be greater than zero")
    with SessionLocal() as db:
        price = db.scalar(select(PackagePrice).where(PackagePrice.package_name == payload.package_name))
        if not price:
            price = PackagePrice(package_name=payload.package_name, selling_price=payload.selling_price)
            db.add(price)
        price.selling_price = payload.selling_price
        price.enabled = payload.enabled
        db.commit()
        return {"ok": True}

@app.get("/api/admin/orders")
def admin_orders(x_admin_key: Optional[str] = Header(default=None)):
    if not admin_ok(x_admin_key):
        raise HTTPException(401, "Unauthorized")
    with SessionLocal() as db:
        return {"orders": [{"order_code": o.order_code, "telegram_id": o.telegram_id, "package": o.package_name,
                            "amount": str(o.amount), "status": o.status, "transaction_id": o.transaction_id}
                           for o in db.scalars(select(Order).order_by(Order.id.desc()).limit(100)).all()]}


@app.post("/api/admin/orders/{order_code}/retry-provision")
def admin_retry_provision(order_code: str, x_admin_key: Optional[str] = Header(default=None)):
    if not admin_ok(x_admin_key):
        raise HTTPException(401, "Unauthorized")
    with SessionLocal() as db:
        order = db.scalar(select(Order).where(Order.order_code == order_code))
        if not order:
            raise HTTPException(404, "Order not found")
        if not order.transaction_id:
            raise HTTPException(409, "No verified payment transaction is attached to this order")
        try:
            response = requests.post("https://freepay-api.bdwab.top/api/payment/verify",
                                     headers=freepay_headers(),
                                     json={"transaction_id": order.transaction_id}, timeout=25)
            verified = response.json()
        except Exception:
            raise HTTPException(502, "Could not re-verify payment with Free Pay")
        if response.status_code >= 400 or verified.get("status") != "COMPLETED":
            raise HTTPException(409, "Payment could not be re-verified")
        provision_order(db, order, verified)
        return {"ok": True, "order_code": order_code, "status": order.status}

@app.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    token = env("TELEGRAM_BOT_TOKEN")
    if not token:
        raise HTTPException(503, "Bot token missing")
    secret = env("TELEGRAM_WEBHOOK_SECRET")
    if secret and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
        raise HTTPException(401, "Invalid webhook secret")
    update = await request.json()
    message = update.get("message") or update.get("edited_message") or {}
    chat = message.get("chat", {})
    user = message.get("from", {})
    text = message.get("text", "")
    if chat.get("id") and text.startswith("/start"):
        webapp = env("MINI_APP_URL") or public_base(request)
        keyboard = {"inline_keyboard": [[{"text": "🚀 Open PRIME VPS HUB", "web_app": {"url": webapp}}]]}
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json={
            "chat_id": chat["id"],
            "text": "Welcome to PRIME VPS HUB!\nManage your VPS from our premium Mini App.",
            "reply_markup": keyboard
        }, timeout=15)
    return {"ok": True}

@app.get("/admin", response_class=HTMLResponse)
def admin_page():
    with open("admin.html", encoding="utf-8") as f:
        return f.read()
