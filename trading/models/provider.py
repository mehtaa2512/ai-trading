"""Define the model interface and select the configured adapter."""
import os
from typing import Protocol


class ReviewModel(Protocol):
    name: str

    def plan(self, evidence: dict, definitions: list) -> list: ...

    def review(self, evidence: dict, *, trace=None) -> dict: ...

    def evaluate_day(self, evidence: dict) -> dict: ...

    def propose_experiment(self, prompt: str, schema: dict, evidence: dict) -> dict: ...


def configured_model() -> ReviewModel:
    from .ollama import Ollama

    if os.getenv("TRADING_PROVIDER", "ollama") != "ollama":
        raise ValueError("Only the local Ollama provider is configured")
    name = os.getenv("TRADING_MODEL", "qwen4:latest")
    if "cloud" in name.lower():
        raise ValueError("Select an installed local model")
    return Ollama(name)
