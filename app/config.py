"""Settings from the environment. A local .env file is read if present; it never overrides real env vars."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_dotenv()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


SARVAM_API_KEY = env("SARVAM_API_KEY")
MAX_CALL_SECONDS = int(env("MAX_CALL_SECONDS", "3000"))
MAX_DAILY_CALL_MINUTES = int(env("MAX_DAILY_CALL_MINUTES", "300"))

PHONE = {
    "key": env("SARVAM_VOICE_AGENTS_KEY"),
    "org": env("VA_ORG_ID"),
    "workspace": env("VA_WORKSPACE_ID"),
    "agent": env("VA_AGENT_ID"),
    "version": env("VA_AGENT_VERSION", "1"),
    "connection": env("VA_CONNECTION_ID"),
    "from": env("VA_FROM_NUMBER"),
    "code": env("RING_ACCESS_CODE"),
}
PHONE_READY = all(PHONE.values())
