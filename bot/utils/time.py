from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo


_OFFSET_RE = re.compile(r"^(?:UTC)?\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?\s*$", re.IGNORECASE)


def normalize_timezone_name(text: str) -> str:
    raw = (text or "").strip()
    if raw.upper() in {"UTC", "GMT", "Z"}:
        return "UTC+00:00"
    m = _OFFSET_RE.match(raw)
    if not m:
        return raw
    sign_s, hh_s, mm_s = m.group(1), m.group(2), m.group(3) or "00"
    hours = int(hh_s)
    minutes = int(mm_s)
    if hours > 14 or minutes > 59:
        raise ValueError("invalid utc offset")
    sign = 1 if sign_s == "+" else -1
    total = sign * (hours * 60 + minutes)
    if total < -12 * 60 or total > 14 * 60:
        raise ValueError("invalid utc offset range")
    sign_out = "+" if total >= 0 else "-"
    total = abs(total)
    oh, om = divmod(total, 60)
    return f"UTC{sign_out}{oh:02d}:{om:02d}"


def ensure_tzinfo(tz_name: str) -> tzinfo:
    name = normalize_timezone_name(tz_name)
    if name.startswith("UTC") and len(name) >= 6:
        if name == "UTC+00:00":
            return timezone.utc
        sign = 1 if name[3] == "+" else -1
        hh = int(name[4:6])
        mm = int(name[7:9])
        return timezone(sign * timedelta(hours=hh, minutes=mm))
    if name.upper() in {"UTC", "GMT"}:
        return timezone.utc
    return ZoneInfo(name)


def to_utc_offset_name(tz_name: str, at_utc: datetime | None = None) -> str:
    name = normalize_timezone_name(tz_name)
    if name.startswith("UTC") and len(name) >= 6:
        return name

    tz = ensure_tzinfo(name)
    if at_utc is None:
        at_utc = datetime.now(timezone.utc)
    if at_utc.tzinfo is None:
        at_utc = at_utc.replace(tzinfo=timezone.utc)

    offset = at_utc.astimezone(tz).utcoffset()
    if offset is None:
        raise ValueError("timezone has no offset")

    total_min = int(offset.total_seconds() // 60)
    sign = "+" if total_min >= 0 else "-"
    total_min = abs(total_min)
    hh, mm = divmod(total_min, 60)
    return f"UTC{sign}{hh:02d}:{mm:02d}"


def now_utc_naive() -> datetime:
    return datetime.utcnow()


def user_to_utc_naive(dt_local_naive: datetime, tz_name: str) -> datetime:
    tz = ensure_tzinfo(tz_name)
    aware = dt_local_naive.replace(tzinfo=tz)
    return aware.astimezone(timezone.utc).replace(tzinfo=None)


def utc_naive_to_user(dt_utc_naive: datetime, tz_name: str) -> datetime:
    tz = ensure_tzinfo(tz_name)
    aware = dt_utc_naive.replace(tzinfo=timezone.utc)
    return aware.astimezone(tz).replace(tzinfo=None)
