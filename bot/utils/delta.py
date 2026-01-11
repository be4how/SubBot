from __future__ import annotations

from datetime import datetime


def format_time_left(target_utc_naive: datetime, now_utc_naive: datetime) -> str:
    seconds = int((target_utc_naive - now_utc_naive).total_seconds())
    if seconds < 0:
        seconds = abs(seconds)
        prefix = "просрочено на "
    else:
        prefix = "осталось "

    minutes = seconds // 60
    days, rem_min = divmod(minutes, 60 * 24)
    hours, mins = divmod(rem_min, 60)

    parts: list[str] = []
    if days:
        parts.append(f"{days}д")
    if hours or days:
        parts.append(f"{hours}ч")
    parts.append(f"{mins}м")
    return prefix + " ".join(parts)

