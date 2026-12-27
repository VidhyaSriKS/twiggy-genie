# Twiggy Genie

Order food from any AI assistant over **MCP** (Streamable HTTP) or through **Genie**, Twiggy's streaming web agent.

## Architecture
- **Backend (`backend/`)**: FastAPI + SQLAlchemy + SQLite/Postgres + Official `mcp` Python SDK (`MCPServer` mounted at `/mcp`).
- **Frontend (`frontend/`)**: React + Vite + TypeScript with streaming SSE chat, visible tool-call trace, and live cart panel.
- **Dataset (`data/twiggy_genie_v1/`)**: 120 restaurants, 3,000 dishes, and 40 sample intents.

## Quick Start

### 1. Backend
```bash
cd backend
.\.venv\Scripts\activate
set GROQ_API_KEY=your_key_here   # or OPENROUTER_API_KEY
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```bash
cd frontend
npm run dev
```

### 3. Getting a Test Token for MCP
```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500}'
```
Use the returned `token` as `Authorization: Bearer <token>` against `http://localhost:8000/mcp/`.

### 4. Running Tests & Evals
```bash
cd backend
.\.venv\Scripts\python -m pytest tests/test_core.py -v
.\.venv\Scripts\python evals/run_evals.py
```
