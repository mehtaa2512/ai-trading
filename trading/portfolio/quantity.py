"""Size in integer millionths of a share. Settle each fill to nearest cent, half up."""
SCALE = 1_000_000
MIN_FRACTION_CENTS = 100


def units(qty):
    # JSON and SQLite expose quantities in shares. Restore fixed precision before math.
    return round(qty * SCALE)


def amount(price, qty):
    return (price * units(qty) + SCALE // 2) // SCALE


def quantity(entry, budget, fractional, risk=1, risk_budget=None):
    scale = SCALE if fractional else 1
    count = budget * scale // entry
    if risk_budget is not None:
        count = min(count, risk_budget * scale // risk)
    if not fractional:
        return count
    if count * entry < MIN_FRACTION_CENTS * SCALE:
        return 0
    return count / SCALE
