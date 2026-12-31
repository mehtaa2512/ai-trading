"""Check local inference using synthetic evidence."""
from trading.agents.decision import DecisionAgent
from .provider import configured_model


if __name__ == "__main__":
    agent = DecisionAgent(configured_model())
    print(agent.model.name, agent.evaluate({
        "AAPL": {"held": False, "signals": ["5m momentum"], "change_bps": 50,
                 "bid": 10000, "ask": 10001, "headlines": []},
        "MSFT": {"held": True, "signals": [], "change_bps": -12,
                 "bid": 20000, "ask": 20002, "entry": 19950, "headlines": []},
    }))
