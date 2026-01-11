from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import Category, Subscription
from bot.services.billing import monthly_equivalent_cents


async def compute_monthly_stats(session: AsyncSession, user_id: int) -> dict[str, dict]:
    stmt = select(Subscription, Category).outerjoin(Category, Subscription.category_id == Category.id).where(
        Subscription.user_id == user_id, Subscription.is_active == True  # noqa: E712
    )
    res = await session.execute(stmt)
    rows = res.all()

    per_currency_total: dict[str, float] = defaultdict(float)
    per_currency_category: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))

    for sub, cat in rows:
        me = monthly_equivalent_cents(sub.price_cents, sub.billing_period, sub.custom_days)
        per_currency_total[sub.currency] += me
        name = cat.name if cat else "Без категории"
        per_currency_category[sub.currency][name] += me

    out: dict[str, dict] = {}
    for currency, total_cents_f in per_currency_total.items():
        cats = per_currency_category[currency]
        top5 = sorted(cats.items(), key=lambda x: x[1], reverse=True)[:5]
        out[currency] = {"total_cents_f": total_cents_f, "top5": top5}
    return out

