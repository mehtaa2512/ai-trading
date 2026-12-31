"""Simulation defaults in cents and basis points, plus local storage locations."""
from pathlib import Path


DEFAULTS = dict(capital=1_000_000, risk=50, daily_loss=100, allocation=1000,
                positions=5, entries=10, stop=100, target=200, slip=2,
                max_age=30, max_spread=20)


ROOT = Path(".local/trial")
MODES = ("rules", "review", "agents")


def directory(mode):
    return ROOT if mode == "rules" else ROOT / mode
