from datetime import datetime


def parse_date_time_ru(text: str, default_time: str = "10:00") -> datetime:
    raw = (text or "").strip()
    if not raw:
        raise ValueError("empty")
    parts = raw.split()
    if len(parts) == 1:
        date_s = parts[0]
        time_s = default_time
    else:
        date_s = parts[0]
        time_s = parts[1]
    try:
        day, month, year = map(int, date_s.split("."))
        hour, minute = map(int, time_s.split(":"))
        return datetime(year, month, day, hour, minute)
    except Exception as e:
        raise ValueError("invalid") from e

