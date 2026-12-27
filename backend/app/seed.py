import json
from sqlalchemy.orm import Session
from .config import DATA_DIR
from .models import Dish, Restaurant


def seed_database(db: Session) -> dict:
    """Seed restaurants and dishes from the Twiggy Genie JSON dataset if empty."""
    existing_restaurants = db.query(Restaurant).count()
    if existing_restaurants > 0:
        return {
            "restaurants": existing_restaurants,
            "dishes": db.query(Dish).count(),
            "seeded": False,
        }

    restaurants_path = DATA_DIR / "restaurants.json"
    dishes_path = DATA_DIR / "dishes.json"

    with open(restaurants_path, "r", encoding="utf-8") as f:
        restaurants_data = json.load(f)
    with open(dishes_path, "r", encoding="utf-8") as f:
        dishes_data = json.load(f)

    for r in restaurants_data:
        db.add(
            Restaurant(
                id=r["id"],
                name=r["name"],
                city=r["city"],
                cuisine=r["cuisine"],
                description=r.get("description", ""),
                lat=float(r["lat"]),
                lng=float(r["lng"]),
                rating=float(r.get("rating", 4.0)),
                open_hours=r.get("open_hours", "10:00-23:00"),
                is_open=bool(r.get("is_open", True)),
                price_band=int(r.get("price_band", 2)),
            )
        )

    for d in dishes_data:
        db.add(
            Dish(
                id=d["id"],
                restaurant_id=d["restaurant_id"],
                name=d["name"],
                veg_type=d["veg_type"],
                jain_friendly=bool(d.get("jain_friendly", False)),
                spice_level=int(d.get("spice_level", 2)),
                allergens=d.get("allergens", []) or [],
                price=int(d["price"]),
                prep_minutes=int(d.get("prep_minutes", 20)),
                rating=float(d.get("rating", 4.0)),
            )
        )

    db.commit()
    return {
        "restaurants": len(restaurants_data),
        "dishes": len(dishes_data),
        "seeded": True,
    }
