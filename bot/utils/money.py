from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def parse_price_to_cents(text: str) -> int:
    raw = (text or "").strip().replace(" ", "").replace(",", ".")
    if not raw:
        raise ValueError("empty")
    try:
        value = Decimal(raw)
    except InvalidOperation as e:
        raise ValueError("invalid") from e
    if value <= 0:
        raise ValueError("non_positive")
    cents = int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return cents


def format_cents(cents: int, currency: str) -> str:
    amount = Decimal(cents) / Decimal(100)
    q = amount.quantize(Decimal("0.01"))
    return f"{q} {currency}"

