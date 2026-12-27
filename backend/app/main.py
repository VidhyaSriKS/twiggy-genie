import asyncio
import contextlib
import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from .agent import run_agent_turn, stream_agent_turn
from .auth import (
    create_access_token,
    generate_api_token,
    get_current_user,
    get_user_by_token,
    hash_password,
    verify_password,
)
from .config import CITY_COORDS
from .database import Base, SessionLocal, engine, get_db
from .mcp_server import current_mcp_user_id, mcp
from .models import CartItem, Order, User
from .schemas import (
    AddToCartRequest,
    ChatMessageRequest,
    EvalTokenRequest,
    LoginRequest,
    PlaceOrderRequest,
    ProfileUpdateRequest,
    SignupRequest,
)
from .seed import seed_database
from .services import (
    ORDER_FLOW,
    add_to_cart_service,
    cancel_order_service,
    get_menu_service,
    place_order_service,
    preview_order_service,
    search_restaurants_service,
    track_order_service,
    view_cart_service,
)


async def order_simulator_loop():
    """Background task advancing active orders through the lifecycle every 10s."""
    while True:
        await asyncio.sleep(10)
        db = SessionLocal()
        try:
            active_orders = (
                db.query(Order)
                .filter(Order.status.in_(["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"]))
                .all()
            )
            for order in active_orders:
                idx = ORDER_FLOW.index(order.status)
                if idx + 1 < len(ORDER_FLOW):
                    order.status = ORDER_FLOW[idx + 1]
                    order.updated_at = datetime.now(timezone.utc)
            if active_orders:
                db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    sim_task = asyncio.create_task(order_simulator_loop())
    async with mcp.session_manager.run():
        yield
    sim_task.cancel()


app = FastAPI(title="Twiggy Genie API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def mcp_auth_middleware(request: Request, call_next):
    if request.url.path.startswith("/mcp"):
        auth_header = request.headers.get("authorization", "")
        if not auth_header.lower().startswith("bearer "):
            return JSONResponse(status_code=401, content={"detail": "Missing bearer token"})
        token = auth_header.split(" ", 1)[1].strip()
        db = SessionLocal()
        try:
            user = get_user_by_token(db, token)
            if not user:
                return JSONResponse(status_code=401, content={"detail": "Invalid bearer token"})
            ctx_token = current_mcp_user_id.set(user.id)
        finally:
            db.close()
        try:
            return await call_next(request)
        finally:
            current_mcp_user_id.reset(ctx_token)
    return await call_next(request)


# Mount MCP Streamable HTTP server at /mcp
app.mount("/mcp", mcp.streamable_http_app(stateless_http=True))


@app.get("/health")
def health():
    return {"status": "ok"}


# --- Auth & Profile ---
@app.post("/api/auth/signup")
def signup(req: SignupRequest, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == req.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    lat, lng = CITY_COORDS.get(req.city, (12.9716, 77.5946))
    user = User(
        email=req.email,
        password_hash=hash_password(req.password),
        name=req.name,
        address=req.address,
        city=req.city,
        lat=lat,
        lng=lng,
        diet=req.diet,
        allergens=req.allergens,
        budget=req.budget,
        api_token=generate_api_token(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {
        "token": create_access_token(user.id),
        "mcp_token": user.api_token,
        "user": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "city": user.city,
            "diet": user.diet,
            "allergens": user.allergens,
            "budget": user.budget,
        },
    }


@app.post("/api/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {
        "token": create_access_token(user.id),
        "mcp_token": user.api_token,
        "user": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "city": user.city,
            "diet": user.diet,
            "allergens": user.allergens,
            "budget": user.budget,
        },
    }


@app.get("/api/profile")
def get_profile(user: User = Depends(get_current_user)):
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "address": user.address,
        "city": user.city,
        "diet": user.diet,
        "allergens": user.allergens or [],
        "budget": user.budget,
        "mcp_token": user.api_token,
    }


@app.put("/api/profile")
def update_profile(
    req: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if req.name is not None:
        user.name = req.name
    if req.address is not None:
        user.address = req.address
    if req.city is not None:
        user.city = req.city
        user.lat, user.lng = CITY_COORDS.get(req.city, (user.lat, user.lng))
    if req.diet is not None:
        user.diet = req.diet
    if req.allergens is not None:
        user.allergens = req.allergens
    if req.budget is not None:
        user.budget = req.budget
    db.commit()
    return get_profile(user)


# --- Required Eval Contract ---
@app.post("/api/eval/token")
def create_eval_token(req: EvalTokenRequest, db: Session = Depends(get_db)):
    lat, lng = CITY_COORDS.get(req.city, (12.9716, 77.5946))
    token = generate_api_token()
    user = User(
        email=f"eval_{uuid.uuid4().hex[:10]}@twiggy.eval",
        password_hash=hash_password(uuid.uuid4().hex),
        name="Eval User",
        address=f"Center, {req.city}",
        city=req.city,
        lat=lat,
        lng=lng,
        diet=req.diet,
        allergens=req.allergens,
        budget=req.budget,
        api_token=token,
    )
    db.add(user)
    db.commit()
    return {"token": token}


# --- Commerce API ---
@app.get("/api/restaurants")
def list_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_price_band: Optional[int] = None,
    veg_only: Optional[bool] = None,
    only_open: bool = True,
    limit: int = 20,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return search_restaurants_service(
        db,
        user,
        city=city,
        cuisine=cuisine,
        query=query,
        min_rating=min_rating,
        max_price_band=max_price_band,
        veg_only=veg_only,
        only_open=only_open,
        limit=limit,
    )


@app.get("/api/restaurants/{restaurant_id}/menu")
def restaurant_menu(
    restaurant_id: str,
    max_price: Optional[int] = None,
    max_spice: Optional[int] = None,
    max_eta_minutes: Optional[int] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_menu_service(
        db,
        user,
        restaurant_id=restaurant_id,
        max_price=max_price,
        max_spice=max_spice,
        max_eta_minutes=max_eta_minutes,
        respect_user_diet=True,
    )


@app.get("/api/cart")
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return view_cart_service(db, user)


@app.post("/api/cart/items")
def add_cart_item(
    req: AddToCartRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = add_to_cart_service(db, user, dish_id=req.dish_id, quantity=req.quantity)
    if "error" in res:
        raise HTTPException(status_code=400, detail=res["error"])
    return res


@app.delete("/api/cart")
def clear_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()
    return {"items": [], "total_amount": 0, "restaurant": None, "eta_minutes": 0}


@app.post("/api/orders/preview")
def preview_order(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    res = preview_order_service(db, user)
    if "error" in res:
        raise HTTPException(status_code=400, detail=res["error"])
    return res


@app.post("/api/orders")
def place_order(
    req: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = place_order_service(db, user, confirmation_id=req.confirmation_id)
    if "error" in res:
        raise HTTPException(status_code=400, detail=res["error"])
    return res


@app.get("/api/orders")
def list_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    orders = (
        db.query(Order)
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(20)
        .all()
    )
    return {
        "orders": [
            {
                "order_id": o.id,
                "status": o.status,
                "restaurant_id": o.restaurant_id,
                "total_amount": o.total_amount,
                "eta_minutes": o.eta_minutes,
                "items": o.items,
            }
            for o in orders
        ]
    }


@app.get("/api/orders/{order_id}")
def get_order(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    res = track_order_service(db, user, order_id)
    if "error" in res:
        raise HTTPException(status_code=404, detail=res["error"])
    return res


@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    res = cancel_order_service(db, user, order_id)
    if "error" in res:
        raise HTTPException(status_code=400, detail=res["error"])
    return res


@app.get("/api/orders/{order_id}/stream")
async def stream_order_status(order_id: str, user: User = Depends(get_current_user)):
    async def event_gen():
        last_status = None
        for _ in range(30):
            db = SessionLocal()
            try:
                res = track_order_service(db, user, order_id)
            finally:
                db.close()
            if "error" in res:
                yield f"data: {json.dumps(res)}\n\n"
                break
            if res["status"] != last_status:
                last_status = res["status"]
                yield f"data: {json.dumps(res)}\n\n"
            if res["status"] in ("DELIVERED", "CANCELLED"):
                break
            await asyncio.sleep(3)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


# --- Genie Chat ---
@app.post("/api/chat")
def chat(
    req: ChatMessageRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return run_agent_turn(db, user, req.message, history=req.history)


@app.post("/api/chat/stream")
async def chat_stream(
    req: ChatMessageRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return StreamingResponse(
        stream_agent_turn(db, user, req.message, history=req.history),
        media_type="text/event-stream",
    )
