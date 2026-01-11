from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import User


class UsersRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, user_id: int) -> User | None:
        return await self.session.get(User, user_id)

    async def get_or_create(self, user_id: int, timezone: str = "UTC+03:00") -> User:
        user = await self.get(user_id)
        if user:
            return user
        user = User(id=user_id, timezone=timezone)
        self.session.add(user)
        await self.session.flush()
        return user

    async def set_timezone(self, user_id: int, timezone: str) -> None:
        user = await self.get_or_create(user_id)
        user.timezone = timezone
        await self.session.flush()
