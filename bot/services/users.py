from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.repositories.users import UsersRepo
from bot.utils.time import ensure_tzinfo, normalize_timezone_name, to_utc_offset_name


async def ensure_user(session: AsyncSession, user_id: int) -> str:
    user = await UsersRepo(session).get_or_create(user_id)
    # store as fixed UTC offset string
    try:
        tz_offset = to_utc_offset_name(user.timezone)
    except Exception:
        tz_offset = "UTC+03:00"
    if user.timezone != tz_offset:
        user.timezone = tz_offset
        await session.flush()
    return user.timezone


async def set_user_timezone(session: AsyncSession, user_id: int, tz: str) -> None:
    tz_norm = normalize_timezone_name(tz)
    ensure_tzinfo(tz_norm)  # validate input
    tz_offset = to_utc_offset_name(tz_norm)
    await UsersRepo(session).set_timezone(user_id, tz_offset)
