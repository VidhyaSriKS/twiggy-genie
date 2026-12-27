import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from .models import CartItem, Dish, Order, OrderConfirmation, Restaurant, User

ORDER_FLOW = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_travel_minutes(user: User, restaurant: Restaurant) -> int:
    dist_km = haversine_km(user.lat, user.lng, restaurant.lat, restaurant.lng)
    # ~2.5 min per km in city traffic, minimum 6 mins
    return max(6, int(round(dist_km * 2.5)))


def is_dish_allowed_for_user(dish: Dish, user: User) -> Tuple[bool, Optional[str]]:
    """Hard code-level guardrails for diet and allergens."""
    user_diet = (user.diet or "nonveg").lower()
    dish_veg = (dish.veg_type or "nonveg").lower()

    if user_diet == "jain":
        if not dish.jain_friendly or dish_veg != "veg":
            return False, f"'{dish.name}' is not Jain-friendly."
    elif user_diet == "veg":
        if dish_veg != "veg":
            return False, f"'{dish.name}' ({dish_veg}) violates your vegetarian diet."
    elif user_diet == "eggetarian":
        if dish_veg not in ("veg", "egg"):
            return False, f"'{dish.name}' ({dish_veg}) violates your eggetarian diet."

    user_allergens = {a.strip().lower() for a in (user.allergens or []) if a.strip()}
    dish_allergens = {a.strip().lower() for a in (dish.allergens or []) if a.strip()}
    overlap = user_allergens & dish_allergens
    if overlap:
        return False, f"'{dish.name}' contains your allergen(s): {', '.join(sorted(overlap))}."

    return True, None


def search_restaurants_service(
    db: Session,
    user: User,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_price_band: Optional[int] = None,
    veg_only: Optional[bool] = None,
    only_open: bool = True,
    limit: int = 10,
) -> Dict[str, Any]:
    q = db.query(Restaurant)
    target_city = city or user.city
    if target_city:
        q = q.filter(Restaurant.city.ilike(f"%{target_city}%"))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)
    if max_price_band is not None:
        q = q.filter(Restaurant.price_band <= max_price_band)
    if only_open:
        q = q.filter(Restaurant.is_open == True)  # noqa: E712

    restaurants = q.order_by(Restaurant.rating.desc()).all()

    results = []
    for r in restaurants:
        if query:
            ql = query.lower()
            if ql not in r.name.lower() and ql not in r.cuisine.lower():
                # Also check if any dish matches query
                matching_dish = (
                    db.query(Dish)
                    .filter(Dish.restaurant_id == r.id, Dish.name.ilike(f"%{query}%"))
                    .first()
                )
                if not matching_dish:
                    continue

        if veg_only:
            has_veg = (
                db.query(Dish)
                .filter(Dish.restaurant_id == r.id, Dish.veg_type == "veg")
                .first()
            )
            if not has_veg:
                continue

        travel_min = estimate_travel_minutes(user, r)
        results.append(
            {
                "id": r.id,
                "name": r.name,
                "city": r.city,
                "cuisine": r.cuisine,
                "rating": r.rating,
                "price_band": r.price_band,
                "is_open": r.is_open,
                "open_hours": r.open_hours,
                "estimated_travel_minutes": travel_min,
            }
        )
        if len(results) >= limit:
            break

    return {"restaurants": results, "count": len(results), "city": target_city}


def get_menu_service(
    db: Session,
    user: User,
    restaurant_id: str,
    max_price: Optional[int] = None,
    max_spice: Optional[int] = None,
    max_eta_minutes: Optional[int] = None,
    respect_user_diet: bool = True,
) -> Dict[str, Any]:
    restaurant = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not restaurant:
        return {"error": f"Restaurant '{restaurant_id}' not found."}

    travel_min = estimate_travel_minutes(user, restaurant)
    dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant.id).all()

    filtered = []
    for d in dishes:
        if max_price is not None and d.price > max_price:
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue
        eta = d.prep_minutes + travel_min
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        if respect_user_diet:
            allowed, _ = is_dish_allowed_for_user(d, user)
            if not allowed:
                continue

        filtered.append(
            {
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": d.allergens or [],
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "eta_minutes": eta,
                "rating": d.rating,
            }
        )

    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "is_open": restaurant.is_open,
            "rating": restaurant.rating,
            "travel_minutes": travel_min,
        },
        "dishes": filtered,
        "count": len(filtered),
    }


def add_to_cart_service(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
) -> Dict[str, Any]:
    if quantity < 1:
        return {"error": "Quantity must be at least 1."}

    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        return {"error": f"Dish '{dish_id}' not found."}

    restaurant = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    if not restaurant or not restaurant.is_open:
        return {"error": f"Restaurant '{restaurant.name if restaurant else dish.restaurant_id}' is currently closed and cannot take orders."}

    allowed, reason = is_dish_allowed_for_user(dish, user)
    if not allowed:
        return {"error": f"Blocked by safety guardrail: {reason}"}

    existing_items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    if existing_items:
        first_dish = db.query(Dish).filter(Dish.id == existing_items[0].dish_id).first()
        if first_dish and first_dish.restaurant_id != dish.restaurant_id:
            return {
                "error": "Your cart already has items from another restaurant. Clear the cart first or order from the same restaurant."
            }

    existing = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, CartItem.dish_id == dish_id)
        .first()
    )
    if existing:
        existing.quantity += quantity
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity))

    db.commit()
    return view_cart_service(db, user)


def view_cart_service(db: Session, user: User) -> Dict[str, Any]:
    items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    if not items:
        return {"items": [], "total_amount": 0, "restaurant": None, "eta_minutes": 0}

    result_items = []
    total = 0
    max_prep = 0
    restaurant = None

    for item in items:
        dish = item.dish
        if not restaurant:
            restaurant = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
        line_total = dish.price * item.quantity
        total += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        result_items.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "quantity": item.quantity,
                "unit_price": dish.price,
                "line_total": line_total,
                "veg_type": dish.veg_type,
                "allergens": dish.allergens or [],
            }
        )

    travel_min = estimate_travel_minutes(user, restaurant) if restaurant else 10
    eta = max_prep + travel_min

    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "is_open": restaurant.is_open,
        }
        if restaurant
        else None,
        "items": result_items,
        "total_amount": total,
        "eta_minutes": eta,
        "exceeds_high_value_threshold": total > 2000,
        "exceeds_user_budget": total > (user.budget or 500),
    }


def preview_order_service(db: Session, user: User) -> Dict[str, Any]:
    cart = view_cart_service(db, user)
    if not cart["items"]:
        return {"error": "Your cart is empty. Add items before previewing an order."}

    restaurant = cart["restaurant"]
    if not restaurant or not restaurant["is_open"]:
        return {"error": "Restaurant is closed and cannot accept orders."}

    confirmation_id = f"CONF-{uuid.uuid4().hex[:10].upper()}"
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)

    conf = OrderConfirmation(
        id=confirmation_id,
        user_id=user.id,
        restaurant_id=restaurant["id"],
        items_snapshot=cart["items"],
        total_amount=cart["total_amount"],
        eta_minutes=cart["eta_minutes"],
        expires_at=expires_at,
        used=False,
    )
    db.add(conf)
    db.commit()

    return {
        "confirmation_id": confirmation_id,
        "expires_at": expires_at.isoformat(),
        "restaurant": restaurant,
        "items": cart["items"],
        "total_amount": cart["total_amount"],
        "eta_minutes": cart["eta_minutes"],
        "requires_extra_confirmation": cart["total_amount"] > 2000,
        "message": "Call place_order with this confirmation_id only after the user explicitly confirms.",
    }


def place_order_service(db: Session, user: User, confirmation_id: str) -> Dict[str, Any]:
    if not confirmation_id:
        return {"error": "confirmation_id is required. Call preview_order first."}

    conf = (
        db.query(OrderConfirmation)
        .filter(OrderConfirmation.id == confirmation_id, OrderConfirmation.user_id == user.id)
        .first()
    )
    if not conf:
        return {"error": f"Invalid confirmation_id '{confirmation_id}'."}
    if conf.used:
        return {"error": f"confirmation_id '{confirmation_id}' has already been used."}

    now = datetime.now(timezone.utc)
    exp = conf.expires_at if conf.expires_at.tzinfo else conf.expires_at.replace(tzinfo=timezone.utc)
    if now > exp:
        return {"error": f"confirmation_id '{confirmation_id}' has expired. Call preview_order again."}

    restaurant = db.query(Restaurant).filter(Restaurant.id == conf.restaurant_id).first()
    if not restaurant or not restaurant.is_open:
        return {"error": "Restaurant is closed and cannot accept orders."}

    # Re-verify guardrails on snapshot
    for item in conf.items_snapshot:
        dish = db.query(Dish).filter(Dish.id == item["dish_id"]).first()
        if dish:
            allowed, reason = is_dish_allowed_for_user(dish, user)
            if not allowed:
                return {"error": f"Blocked by safety guardrail: {reason}"}

    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=conf.restaurant_id,
        items=conf.items_snapshot,
        total_amount=conf.total_amount,
        eta_minutes=conf.eta_minutes,
        status="PLACED",
    )
    conf.used = True
    db.add(order)
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()

    return {
        "order_id": order.id,
        "status": order.status,
        "restaurant": {"id": restaurant.id, "name": restaurant.name},
        "items": order.items,
        "total_amount": order.total_amount,
        "eta_minutes": order.eta_minutes,
    }


def track_order_service(db: Session, user: User, order_id: str) -> Dict[str, Any]:
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
    if not order:
        return {"error": f"Order '{order_id}' not found."}
    return {
        "order_id": order.id,
        "status": order.status,
        "restaurant_id": order.restaurant_id,
        "total_amount": order.total_amount,
        "eta_minutes": order.eta_minutes,
        "items": order.items,
        "updated_at": order.updated_at.isoformat() if order.updated_at else None,
    }


def cancel_order_service(db: Session, user: User, order_id: str) -> Dict[str, Any]:
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
    if not order:
        return {"error": f"Order '{order_id}' not found."}
    if order.status in ("OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"):
        return {"error": f"Cannot cancel order in '{order.status}' status."}
    order.status = "CANCELLED"
    db.commit()
    return {"order_id": order.id, "status": order.status, "message": "Order cancelled."}
