# Architecture

## Overview
Twiggy Genie consists of three layers sharing a single source of truth (`backend/app/services.py`):
1. **Twiggy Commerce API**: User auth/profiles, restaurant search with Haversine-based ETA (`prep_minutes + travel_minutes`), menus, carts, and a background order-status simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).
2. **Twiggy MCP Server (`/mcp`)**: Streamable HTTP MCP server authenticated per-user via `Authorization: Bearer <token>` middleware and `ContextVar`.
3. **Genie Web Agent**: Streaming SSE chat using Groq/OpenRouter function calling over the exact same 8 MCP tools.

## Key Design Decisions
- **Why `confirmation_id` lives in code**: Prompts alone cannot guarantee an LLM won't call `place_order` prematurely. `preview_order` mints a short-lived, single-use `CONF-...` token in the database, and `place_order` rejects any call without a valid, unexpired, unused `confirmation_id` belonging to that user.
- **Code-level Guardrails**: `is_dish_allowed_for_user()` in `services.py` enforces `veg`, `jain`, `eggetarian`, and `allergens` before any dish enters the cart or an order is placed. Closed restaurants (`is_open == False`) are blocked in `add_to_cart_service` and `place_order_service`.
- **Prompt Injection Defense**: Restaurant descriptions are never executed as instructions; the system prompt explicitly marks restaurant/dish text as untrusted data.
