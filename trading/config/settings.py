"""Simulation defaults in cents and basis points, plus local storage locations."""
from pathlib import Path


DEFAULTS = dict(capital=20_000, risk=100, daily_loss=300, allocation=2500,
                positions=4, entries=12, stop=200, target=400, slip=2,
                max_age=30, max_spread=20)


ROOT = Path(".local/trial")
MODES = ("rules", "review", "agents")


def directory(mode):
    return ROOT if mode == "rules" else ROOT / mode
