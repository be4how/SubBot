import os
from dataclasses import dataclass


def _load_dotenv(path: str) -> None:
    if not path or not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                key, value = s.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and (key not in os.environ or os.environ.get(key, "") == ""):
                    os.environ[key] = value
    except OSError:
        return


def _getenv(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    if value is None or value == "":
        return default
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    database_url: str
    log_level: str
    seed_demo: bool
    seed_user_id: int | None


def load_settings() -> Settings:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    _load_dotenv(os.path.join(base_dir, ".env"))
    _load_dotenv(os.path.join(os.getcwd(), ".env"))

    bot_token = _getenv("BOT_TOKEN")
    if not bot_token:
        raise RuntimeError(
            "BOT_TOKEN is required. Set env var BOT_TOKEN or create .env рядом с main.py (см. .env.example)."
        )

    database_url = _getenv("DATABASE_URL", "sqlite+aiosqlite:///./data/bot.db")
    log_level = _getenv("LOG_LEVEL", "INFO")
    seed_demo = (_getenv("SEED_DEMO", "0") or "0") in {"1", "true", "True", "yes", "YES"}

    seed_user_id_raw = _getenv("SEED_USER_ID")
    seed_user_id = int(seed_user_id_raw) if seed_user_id_raw else None

    return Settings(
        bot_token=bot_token,
        database_url=database_url,
        log_level=log_level,
        seed_demo=seed_demo,
        seed_user_id=seed_user_id,
    )
