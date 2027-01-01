# Trading code map

Start with [trial.py](trial.py) for startup and [Orchestrator.cycle](orchestration/coordinator.py) for all five responsibilities. To trace a single trade, open [orchestration/pipeline.py](orchestration/pipeline.py).

**2027-01-01** · [Intraday Signal Postmortem and GitHub skills reviewed](../TRADING_SKILLS.md) covers the 5, 15 and 30-minute diagnostics, replay checks and future candidates.

**2027-01-01** · [Portfolio C learning agent](../TRADING_SKILLS.md#2027-01-01--portfolio-c-learning-agent) records Qwen research proposals, checks later sessions and requires explicit review. Trading rules stay unchanged.

## How a minute of trading works

1. The orchestrator uses [market.py](orchestration/market.py) to fetch quotes once. [session.py](orchestration/session.py) passes that snapshot to each portfolio and saves the decisions in a transaction.
2. [pipeline.py](orchestration/pipeline.py) checks prices, calculates signals and processes exits before new purchases. The risk agent can block any purchase.
3. [coordinator.py](orchestration/coordinator.py) runs research and model reviews in the background. Later scans can use completed reviews while they remain valid.
4. The orchestrator exports results by stock, trade and signal combination. After close it schedules daily reviews and [learning](learn.py) on the background pool. The dashboard reads the database independently.

## Trading agents and after-close evaluation

| File | Responsibility |
|---|---|
| [agents/universe.py](agents/universe.py) | Screen active listings and rank the daily candidates. |
| [orchestration/watchlist.py](orchestration/watchlist.py) | Schedule background discovery, confirmation and limited rotation while protecting warm-up windows. |
| [storage/watchlists.py](storage/watchlists.py) | Archive shared intraday revisions with activation times, fractional eligibility and coverage. |
| [agents/scanner.py](agents/scanner.py) | Validate quotes, skip duplicate minutes and update position prices. |
| [agents/tools.py](agents/tools.py) | Declare, constrain and execute read-only tools for portfolio C. |
| [agents/research.py](agents/research.py) | Select recent company headlines. |
| [agents/leadership.py](agents/leadership.py) | Rank A and C v9 leaders, expose one pending pick for C's review and revalidate on the next minute. |
| [storage/strategy_comparison.py](storage/strategy_comparison.py) | Replay both Python policies after close at two slippage settings. |
| [agents/technical.py](agents/technical.py) | Compute breakout, momentum and moving average signals. |
| [agents/direction.py](agents/direction.py) | Check watchlist breadth, relative strength and estimated costs for C. |
| [agents/leader_context.py](agents/leader_context.py) | Build v9.1 bid trends and break-even costs, then add completed bar evidence on the background review thread. |
| [storage/leader_reviews.py](storage/leader_reviews.py) | Match each nomination to its journaled review and the next clock minute for C's daily report. |
| [agents/decision.py](agents/decision.py) | Validate model output and check whether it still matches the market and position. |
| [agents/allocation.py](agents/allocation.py) | Rank entry candidates and shortlist symbols for review. |
| [agents/risk.py](agents/risk.py) | Size positions, enforce limits and trigger mandatory exits. |
| [agents/execution.py](agents/execution.py) | Simulate fills and update cash, holdings and realized profit. |

[agents/performance.py](agents/performance.py) prepares a read-only after-close review per portfolio.

## Supporting code

| File | Responsibility |
|---|---|
| [storage/rejections.py](storage/rejections.py) | Measure rejected signals after 15 minutes using the daily journal. |
| [config/settings.py](config/settings.py) | Set starting capital, risk limits, portfolio modes and local data paths. |
| [config/credentials.py](config/credentials.py) | Load paper credentials from the environment or the project root’s private `.env`. |
| [market_data/fundamentals.py](market_data/fundamentals.py) | Optional quarterly income statements and upcoming earnings through FMP. |
| [market_data/alpaca.py](market_data/alpaca.py) | Fetch asset metadata, snapshots, quotes, market sessions and news. |
| [models/prompts.py](models/prompts.py) | Versioned decision, research, challenge and after-close instructions. |
| [models/structured.py](models/structured.py) | Build allowed research requests and ticker-specific verdicts for local Qwen. |
| [models/challenge.py](models/challenge.py) | Optional veto for borderline paper entries with a persistent daily budget. |
| [models/provider.py](models/provider.py) | Define the provider interface and choose the adapter. |
| [models/ollama.py](models/ollama.py) | Define the response schema and local Ollama request. |
| [models/__main__.py](models/__main__.py) | Check the model with synthetic input using `python -m trading.models`. |
| [portfolio/book.py](portfolio/book.py) | Create each virtual portfolio and calculate equity. |
| [storage/journal.py](storage/journal.py) | Create SQLite tables, initialize trials and record assessments. |
| [storage/daily.py](storage/daily.py) | Match buys to sales and calculate daily results by stock. |
| [dashboard/daily.py](dashboard/daily.py) | Select a date and download stock and trade reports. |
| [storage/reports.py](storage/reports.py) | Export daily results to CSV. |
| [dashboard/overview.py](dashboard/overview.py) | Display portfolio comparisons, fills, reviews and errors in Streamlit. |

The project root contains [start.zsh](../start.zsh) and the [dashboard entry point](../dashboard.py). See the [setup guide](../README.md) for launch commands. Tests live in [tests](../tests/). Runtime data stays under `.local/trial/`.

### Portfolio C research monitoring

Open **Multi-agent → Daily report → Research tool usage**. Select a New York trading date or include all dates. Expand **Tool calls and decisions** to export the CSV. Each validated, deduplicated call records its data source, elapsed time, availability, model and review time. An empty response can be legitimate, for example when no earnings are scheduled. FMP counts measure uncached fetch attempts, including failures. A rejected plan can fail a review before any tools run.

The journal links each simulated purchase to the exact review used at entry. Stock tools apply to their requested symbol, and shared tools cover all symbols in the review. Realized results appear when positions close, under the original review date. Several tools can share a trade. These associations do not measure incremental profit from a tool.

### Shadow signals for A, B and C

Open **Daily report → Shadow signals** after the first purchase. The worker groups purchases across portfolios by New York entry minute and fetches historical IEX bars in a separate thread. It checks each entry against three experimental rules.

- **Volume** requires cumulative share volume at least 1.5 times the mean through the same elapsed minute of five previous sessions long enough to compare.
- **Above VWAP** requires the entry quote midpoint to exceed the session average of minute VWAPs weighted by their share volumes.
- **Market** requires both SPY and QQQ to close the latest available completed minute above their respective first regular-session opens.

The entry minute is excluded. Each window requires data within the first five and last three minutes. IEX reflects one venue and bars can be sparse or revised. This is a retrospective check of purchased stocks only. These retrospective signals do not affect decisions. The separate intraday screen uses current session VWAP and a five-versus-ten-minute relative volume measure for ranking. The worker requests one Alpaca calendar, one shared benchmark batch and one history per distinct stock per purchase minute, plus any pagination. It adds no FMP or model calls.

**All three** requires complete inputs. Pending and unknown signals leave trades unchanged. P&L change is the negative of the realized P&L on skipped trades grouped by purchase date, including subsequent exits. Open trades are excluded. This comparison holds all other trades fixed and cannot predict returns from reallocating capital. Download the entry CSV for individual decisions.
