import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BASE_DIR.parent
DATA_DIR = Path(os.getenv("TWIGGY_DATA_DIR", str(PROJECT_DIR / "data" / "twiggy_genie_v1")))
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'twiggy.db'}")
SECRET_KEY = os.getenv("SECRET_KEY", "twiggy-genie-dev-secret-key-change-in-prod")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7

# LLM settings (Groq or OpenRouter)
LLM_API_KEY = os.getenv("LLM_API_KEY", os.getenv("GROQ_API_KEY", os.getenv("OPENROUTER_API_KEY", "")))
LLM_BASE_URL = os.getenv(
    "LLM_BASE_URL",
    "https://api.groq.com/openai/v1" if os.getenv("GROQ_API_KEY") else "https://openrouter.ai/api/v1",
)
LLM_MODEL = os.getenv(
    "LLM_MODEL",
    "openai/gpt-oss-120b" if os.getenv("GROQ_API_KEY") else "meta-llama/llama-3.3-70b-instruct",
)

# City center coordinates for default user lat/lng
CITY_COORDS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}
