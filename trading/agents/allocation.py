"""Rank candidates and assemble the model shortlist."""


class AllocationAgent:
    """Rank approved opportunities. Exit recommendations free cash before entries."""
    @staticmethod
    def rank(observations, symbols, reviews=None):
        def priority(s):
            return (reviews[s].priority if reviews else 0, reviews[s].score if reviews else 0,
                    observations[s].get("net_strength_bps", observations[s]["change_bps"]), s)
        return sorted(symbols, key=priority, reverse=True)

    @staticmethod
    def shortlist(book, observations):
        held = book["holdings"]
        candidates = [s for s, o in observations.items() if o["signals"] and s not in held]
        selected = [s for s in held if s in observations]
        selected += AllocationAgent.rank(observations, candidates)[:5]
        return {s: dict(observations[s], held=s in held, entry=held.get(s, {}).get("entry"))
                for s in selected}
