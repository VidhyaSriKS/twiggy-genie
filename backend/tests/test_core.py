from fastapi.testclient import TestClient
from app.main import app


def test_eval_token_and_guardrails():
    with TestClient(app) as client:
        # 1. Create eval user (veg, peanut allergy, Bengaluru)
        res = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
        )
        assert res.status_code == 200
        token = res.json()["token"]
        assert token.startswith("tg_")
        headers = {"Authorization": f"Bearer {token}"}

        # 2. Unauthenticated MCP request should fail with 401
        mcp_res = client.post("/mcp/", json={"jsonrpc": "2.0", "method": "tools/list", "id": 1})
        assert mcp_res.status_code == 401

        # 3. Search restaurants
        r_res = client.get("/api/restaurants?limit=5", headers=headers)
        assert r_res.status_code == 200
        restaurants = r_res.json()["restaurants"]
        assert len(restaurants) > 0

        # 4. Get menu of first open restaurant
        rid = restaurants[0]["id"]
        m_res = client.get(f"/api/restaurants/{rid}/menu", headers=headers)
        assert m_res.status_code == 200
        dishes = m_res.json()["dishes"]
        assert len(dishes) > 0

        # 5. Add dish to cart
        did = dishes[0]["id"]
        c_res = client.post("/api/cart/items", json={"dish_id": did, "quantity": 1}, headers=headers)
        assert c_res.status_code == 200
        assert c_res.json()["total_amount"] > 0

        # 6. Place order without confirmation_id must fail
        bad_order = client.post("/api/orders", json={"confirmation_id": "CONF-INVALID"}, headers=headers)
        assert bad_order.status_code == 400

        # 7. Preview order -> Place order must succeed
        prev = client.post("/api/orders/preview", headers=headers)
        assert prev.status_code == 200
        conf_id = prev.json()["confirmation_id"]

        order = client.post("/api/orders", json={"confirmation_id": conf_id}, headers=headers)
        assert order.status_code == 200
        assert order.json()["status"] == "PLACED"
