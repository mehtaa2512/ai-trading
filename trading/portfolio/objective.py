"""Score each portfolio independently using session-opening equity and integer cents."""
TARGET_PERCENT = 10


def daily_result(row):
    pnl, end = row["pnl_cents"], row["equity_cents"]
    result = dict(target_pct=TARGET_PERCENT, target_cents=None, return_pct=None,
                  target_status="unscored")
    if pnl is None or end is None or end <= pnl:
        return result
    start = end - pnl
    required = (start * TARGET_PERCENT + 99) // 100
    result.update(target_cents=required, return_pct=round(100*pnl/start, 6))
    if row["status"] == "finished" and not row["open_positions"]:
        result["target_status"] = "pass" if pnl >= required else "fail"
    elif row["status"] == "running":
        result["target_status"] = "in progress"
    return result
