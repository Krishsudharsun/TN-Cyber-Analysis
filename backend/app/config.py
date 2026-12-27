"""Runtime settings, read from environment variables."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("CP_DATA_DIR", str(BASE_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)

# SQLite for the prototype; set CP_DATABASE_URL to a postgresql+psycopg:// URL later.
DATABASE_URL = os.getenv("CP_DATABASE_URL", f"sqlite:///{DATA_DIR / 'cyber_patrol.db'}")

AI_URL = os.getenv("CP_AI_URL", "http://127.0.0.1:8000")
AI_ENABLED = os.getenv("CP_AI_ENABLED", "1") == "1"
AI_TIMEOUT = float(os.getenv("CP_AI_TIMEOUT", "120"))

TOKEN_HOURS = 8
SCHEDULER_ENABLED = os.getenv("CP_SCHEDULER", "1") == "1"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_ROWS = 20_000

EVIDENCE_DIR = DATA_DIR / "evidence"
# Keep Chromium's sandbox on. Set 0 only where it cannot start (for example as root in a container).
BROWSER_SANDBOX = os.getenv("CP_BROWSER_SANDBOX", "1") == "1"
VISIT_TIMEOUT = float(os.getenv("CP_VISIT_TIMEOUT", "30"))
# "host:port" pairs that may be private addresses. Only for your own test pages; leave empty.
ALLOW_HOSTS = frozenset(h.strip() for h in os.getenv("CP_ALLOW_HOSTS", "").split(",") if h.strip())


def jwt_secret() -> str:
    """Use CP_SECRET if set, otherwise create one once and keep it in the data folder."""
    if value := os.getenv("CP_SECRET"):
        return value
    path = DATA_DIR / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text().strip()
