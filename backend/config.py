"""Configuration: reads a simple .env file (no external packages needed)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_env():
    path = os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


_load_env()

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash").strip()
OPENWEATHER_API_KEY = os.environ.get("OPENWEATHER_API_KEY", "").strip()
PORT = int(os.environ.get("PORT", "8000"))
DEMO_SPEED = float(os.environ.get("DEMO_SPEED", "1.0"))  # 2.0 = twice as fast narration
FRONTEND_DIR = os.path.join(ROOT, "frontend")
