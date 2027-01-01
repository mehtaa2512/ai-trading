"""Portfolio C entry checks based on contemporaneous watchlist breadth."""
from statistics import median

from trading.agents.technical import research_context


class DirectionAgent:
    @staticmethod
    def assess(book, observations, config, requested):
        moves = [o["change_bps"] for s, o in observations.items() if len(book["history"][s]) >= 6]
        direction = "unknown"
        if len(moves) >= 5 and len(moves) * 2 >= requested:
            center = median(moves)
            rising = sum(m > 0 for m in moves) / len(moves)
            direction = ("weak" if center < 0 and rising <= .35 else
                         "strong" if center > 0 and rising >= .65 else "mixed")
        research_context(book, observations, observations, config)
        for o in observations.values():
            o["watchlist"] = direction
            relative = o.get("relative_5m_bps", o["change_bps"])
            o["net_strength_bps"] = round(relative - o["cost_bps"], 2)

    @staticmethod
    def block(o):
        # Repeat on the fill minute. A previously approved move may have faded.
        if o["change_bps"] < 2 * o["cost_bps"]:
            return "momentum below twice costs"
        if o["watchlist"] == "weak":
            return "weak watchlist"
        if o["watchlist"] == "unknown":
            return "insufficient market coverage"
        if o["net_strength_bps"] <= 0 and o["watchlist"] != "strong":
            return "insufficient relative strength"
        return ""
