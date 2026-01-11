from __future__ import annotations

from datetime import datetime, timedelta

from dateutil.relativedelta import relativedelta

from bot.db.models import BillingPeriod


def compute_next_payment_at(prev_next_payment_utc: datetime, period: BillingPeriod, custom_days: int | None) -> datetime:
    if period == BillingPeriod.weekly:
        return prev_next_payment_utc + timedelta(days=7)
    if period == BillingPeriod.monthly:
        return prev_next_payment_utc + relativedelta(months=1)
    if period == BillingPeriod.quarterly:
        return prev_next_payment_utc + relativedelta(months=3)
    if period == BillingPeriod.yearly:
        return prev_next_payment_utc + relativedelta(years=1)
    if period == BillingPeriod.custom_days:
        if not custom_days or custom_days <= 0:
            raise ValueError("custom_days must be positive")
        return prev_next_payment_utc + timedelta(days=custom_days)
    raise ValueError(f"unknown period: {period}")


def monthly_equivalent_cents(price_cents: int, period: BillingPeriod, custom_days: int | None) -> float:
    if period == BillingPeriod.weekly:
        return price_cents * (52 / 12)
    if period == BillingPeriod.monthly:
        return float(price_cents)
    if period == BillingPeriod.quarterly:
        return price_cents / 3
    if period == BillingPeriod.yearly:
        return price_cents / 12
    if period == BillingPeriod.custom_days:
        if not custom_days or custom_days <= 0:
            return 0.0
        return price_cents * (30 / custom_days)
    return 0.0

