# Trading code map

Start with [trial.py](trial.py) to follow the worker from startup through the market polling loop. To trace a single trade, open [orchestration/pipeline.py](orchestration/pipeline.py).

## How a minute of trading works

1. The worker fetches quotes once. [session.py](orchestration/session.py) passes that snapshot to each portfolio and saves the decisions in a transaction.
2. [pipeline.py](orchestration/pipeline.py) checks prices, calculates signals and processes exits before new purchases. The risk agent can block any purchase.
3. [coordinator.py](orchestration/coordinator.py) runs research and model reviews in the background. Later scans can use completed reviews while they remain valid.
4. The worker exports daily results. The dashboard reads the database independently.

## Seven agents

| File | Responsibility |
|---|---|
| [agents/scanner.py](agents/scanner.py) | Validate quotes, skip duplicate minutes and update position prices. |
| [agents/research.py](agents/research.py) | Select recent company headlines. |
| [agents/technical.py](agents/technical.py) | Compute breakout, momentum and moving average signals. |
| [agents/decision.py](agents/decision.py) | Validate model output and check whether it still matches the market and position. |
| [agents/allocation.py](agents/allocation.py) | Rank entry candidates and shortlist symbols for review. |
| [agents/risk.py](agents/risk.py) | Size positions, enforce limits and trigger mandatory exits. |
| [agents/execution.py](agents/execution.py) | Simulate fills and update cash, holdings and realized profit. |

## Supporting code

| File | Responsibility |
|---|---|
| [config/settings.py](config/settings.py) | Set starting capital, risk limits, portfolio modes and local data paths. |
| [config/credentials.py](config/credentials.py) | Load paper credentials from the environment or the project root’s private `.env`. |
| [market_data/alpaca.py](market_data/alpaca.py) | Define the stock list and fetch quotes, market sessions and news. |
| [models/provider.py](models/provider.py) | Define the provider interface and choose the adapter. |
| [models/ollama.py](models/ollama.py) | Define the prompt, response schema and local Ollama request. |
| [models/__main__.py](models/__main__.py) | Check the model with synthetic input using `python -m trading.models`. |
| [portfolio/book.py](portfolio/book.py) | Create each virtual portfolio and calculate equity. |
| [storage/journal.py](storage/journal.py) | Create SQLite tables, initialize trials and record assessments. |
| [storage/daily.py](storage/daily.py) | Match buys to sales and calculate daily results by stock. |
| [dashboard/daily.py](dashboard/daily.py) | Select a date and download stock and trade reports. |
| [storage/reports.py](storage/reports.py) | Export daily results to CSV. |
| [dashboard/overview.py](dashboard/overview.py) | Display portfolio comparisons, fills, reviews and errors in Streamlit. |

The project root contains [start.zsh](../start.zsh) and the [dashboard entry point](../dashboard.py). See the [setup guide](../README.md) for launch commands. Tests live in [tests](../tests/). Runtime data stays under `.local/trial/`.
