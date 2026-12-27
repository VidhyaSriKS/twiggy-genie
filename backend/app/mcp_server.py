from contextvars import ContextVar
from typing import Optional

from mcp.server.mcpserver import MCPServer

from .database import SessionLocal
from .models import User
from .services import (
    add_to_cart_service,
    cancel_order_service,
    get_menu_service,
    place_order_service,
    preview_order_service,
    search_restaurants_service,
    track_order_service,
    view_cart_service,
)

current_mcp_user_id: ContextVar[Optional[int]] = ContextVar("current_mcp_user_id", default=None)

mcp = MCPServer("Twiggy Genie")


def _get_user_and_db():
    user_id = current_mcp_user_id.get()
    if not user_id:
        raise ValueError("Unauthorized: missing user context.")
    db = SessionLocal()
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        db.close()
        raise ValueError("Unauthorized: user not found.")
    return db, user


@mcp.tool()
def search_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_price_band: Optional[int] = None,
    veg_only: Optional[bool] = None,
    only_open: bool = True,
    limit: int = 10,
) -> dict:
    """Search open restaurants in a city with optional cuisine, dish query, rating, and price filters."""
    db, user = _get_user_and_db()
    try:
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
    finally:
        db.close()


@mcp.tool()
def get_menu(
    restaurant_id: str,
    max_price: Optional[int] = None,
    max_spice: Optional[int] = None,
    max_eta_minutes: Optional[int] = None,
) -> dict:
    """Get a restaurant's menu filtered by user's diet/allergens and optional price, spice (1-5), or ETA."""
    db, user = _get_user_and_db()
    try:
        return get_menu_service(
            db,
            user,
            restaurant_id=restaurant_id,
            max_price=max_price,
            max_spice=max_spice,
            max_eta_minutes=max_eta_minutes,
            respect_user_diet=True,
        )
    finally:
        db.close()


@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> dict:
    """Add a dish to the user's cart. Enforces diet, allergen, and open-restaurant guardrails."""
    db, user = _get_user_and_db()
    try:
        return add_to_cart_service(db, user, dish_id=dish_id, quantity=quantity)
    finally:
        db.close()


@mcp.tool()
def view_cart() -> dict:
    """View the current user's cart, total amount, and estimated delivery ETA."""
    db, user = _get_user_and_db()
    try:
        return view_cart_service(db, user)
    finally:
        db.close()


@mcp.tool()
def preview_order() -> dict:
    """Create an order preview and return a short-lived confirmation_id required by place_order."""
    db, user = _get_user_and_db()
    try:
        return preview_order_service(db, user)
    finally:
        db.close()


@mcp.tool()
def place_order(confirmation_id: str) -> dict:
    """Place an order using a valid, unexpired confirmation_id from preview_order."""
    db, user = _get_user_and_db()
    try:
        return place_order_service(db, user, confirmation_id=confirmation_id)
    finally:
        db.close()


@mcp.tool()
def track_order(order_id: str) -> dict:
    """Track the live status of an order (PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED)."""
    db, user = _get_user_and_db()
    try:
        return track_order_service(db, user, order_id=order_id)
    finally:
        db.close()


@mcp.tool()
def cancel_order(order_id: str) -> dict:
    """Cancel an order if it has not yet been dispatched for delivery."""
    db, user = _get_user_and_db()
    try:
        return cancel_order_service(db, user, order_id=order_id)
    finally:
        db.close()
