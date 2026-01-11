from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import Category, Subscription


class CategoriesRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def list_with_counts(self, user_id: int) -> list[tuple[Category, int]]:
        stmt = (
            select(Category, func.count(Subscription.id))
            .outerjoin(Subscription, Subscription.category_id == Category.id)
            .where(Category.user_id == user_id)
            .group_by(Category.id)
            .order_by(Category.name.asc())
        )
        res = await self.session.execute(stmt)
        return list(res.all())

    async def list(self, user_id: int) -> list[Category]:
        stmt = select(Category).where(Category.user_id == user_id).order_by(Category.name.asc())
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def get(self, user_id: int, category_id: int) -> Category | None:
        stmt = select(Category).where(Category.user_id == user_id, Category.id == category_id)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def create(self, user_id: int, name: str) -> Category:
        category = Category(user_id=user_id, name=name.strip())
        self.session.add(category)
        await self.session.flush()
        return category

    async def rename(self, user_id: int, category_id: int, new_name: str) -> bool:
        stmt = (
            update(Category)
            .where(Category.user_id == user_id, Category.id == category_id)
            .values(name=new_name.strip())
        )
        res = await self.session.execute(stmt)
        return res.rowcount > 0

    async def delete_and_detach_subscriptions(self, user_id: int, category_id: int) -> None:
        await self.session.execute(
            update(Subscription)
            .where(Subscription.user_id == user_id, Subscription.category_id == category_id)
            .values(category_id=None)
        )
        await self.session.execute(delete(Category).where(Category.user_id == user_id, Category.id == category_id))

