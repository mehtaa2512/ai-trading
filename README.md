# US equities · local paper trial

This first milestone uses real-time [Alpaca IEX quotes](https://docs.alpaca.markets/reference/stocklatestquotes-1) and the [market calendar](https://docs.alpaca.markets/us/reference/getcalendar-1). The worker also reads [Alpaca news](https://docs.alpaca.markets/reference/news-3). All broker requests are GET requests. No account balances, orders, deposits or transfers are involved. All fills and the $1,000 virtual portfolio live in SQLite on this Mac.

See the [code map](trading/README.md) for a file-by-file guide and the order in which the agents run.

See the [future plan](FUTURE_PLAN.md) for trial milestones, recovery policies and strategy experiments.

## Seven agents and three independent portfolios

Each portfolio starts with $1,000 virtual cash. At the default 10% allocation limit, a new portfolio can spend up to $100 per stock, including slippage. Whole shares above that budget are skipped. The coordinator passes identical minute snapshots to each SQLite book. Never sum their balances. Compare results for the same dates and check data coverage first.

| Dashboard | Entry and exit policy | Storage under .local/trial |
|---|---|---|
| Rules | Rank qualifying signals by five-minute return. Deterministic exits. | Root directory |
| AI entry review | Require Qwen approval on technical evidence. Retain the rules ranking and exits. | review/ |
| Multi-agent | Include company headlines, review held names, rank by model score then momentum, process SELL recommendations before allocating available cash. | agents/ |

The scanner filters quotes. The technical agent computes returns, rolling breakouts and crossovers. Research collects up to 50 recent articles across the universe from the last 24 hours, retaining up to two headlines per symbol. It starts 90 minutes before the open and refreshes about every five minutes. This is limited headline coverage. An empty list does not establish that no news exists. Stock selection starts after the intraday price window warms up.

The decision agent sends candidate data to local Qwen in background batches of up to five candidates plus current holdings for the multi-agent book. It requests a review at most every two minutes under normal operation. The allocator uses BUY scores of 60 or higher, an experimental threshold unrelated to a calibrated probability. Sales can fund new purchases. The allocator does not force a sale just to fill a slot. The risk agent sizes each trade and can veto it. The execution agent owns the local fill calculations. Protective exits never wait for the model.

A recommendation is usable on a later scan for at most five minutes. The position state must match, the bid must remain within 0.5%, and a proposed entry must still have a matching technical signal. Invalid or failed inference blocks new AI entries. A failed or stale news fetch blocks new multi-agent entries. Review inputs, outputs and failures appear in the dashboard and the assessments table. Restarting clears in-memory reviews.

## Local model setup

Start Ollama with the installed qwen4:latest model available. Verify it independently using synthetic evidence from the project directory.

```sh
ollama list
.venv/bin/python -m trading.models
TEST_OLLAMA=1 .venv/bin/python -m unittest -v
```

The worker defaults to TRADING_PROVIDER=ollama and TRADING_MODEL=qwen4:latest. To select a different local model that supports structured responses, set TRADING_MODEL before launching. The adapter sends evidence to 127.0.0.1:11434. No API credentials are included in model input. There is no remote fallback. To add OpenAI or Anthropic later, implement ReviewModel in trading/models/provider.py and register the adapter in configured_model(). Keep validation in DecisionAgent and leave risk and execution outside the model. Review data licensing and privacy before enabling any external provider.

## Start a trial

1. Create an [Alpaca Paper Only account](https://docs.alpaca.markets/docs/paper-trading). Generate API credentials in the **Paper** environment. Keep the secret out of chat, Git and shell history. No brokerage password is needed.
2. Fill in both blank values in the local `.env` and save. For a fresh checkout, create it with `(umask 077 && cp -n .env.example .env)`. This file stores the keys in plain text and Git ignores it. Keep `.env.example` blank. Only the worker loads the file. A complete pair of exported Alpaca variables takes precedence.
3. In Terminal, from the project directory, run the following for five sessions. Use 10 instead of 5 for ten. The launcher uses uv if the environment needs installing.

```sh
caffeinate -i ./start.zsh 5
```

4. The launcher checks quotes and the calendar, starts the local dashboard (normally http://127.0.0.1:8501) and runs the worker. If the page opens before scheduling finishes, refresh it. The first run locks in the next full trading sessions, skipping a session already underway. Times use New York local time, including early closes from the calendar.
5. Keep Terminal open, the computer powered, connected and the lid open through market hours. Idle sleep prevention cannot keep a closed laptop collecting data. Run only one worker. After interruption restart with the same command. Existing dates, cash and parameters take precedence. There is no catch-up trading. The dashboard closes with the launcher.

For an emergency stop, use a second terminal in the project directory. Keep the worker running for exits. The stop persists across restarts. Resume only when intended.

```sh
.venv/bin/python -m trading.trial stop
.venv/bin/python -m trading.trial resume
```

## Restart just the dashboard

If the worker is already running, leave it running. In another terminal at the project root, run the Streamlit command below and open http://127.0.0.1:8501. Keep that terminal open. This command only reads the local journals.

```sh
.venv/bin/python -m streamlit run dashboard.py --server.address=127.0.0.1 --server.port=8501 --server.headless=true --browser.gatherUsageStats=false
```

## Review the experiment

Choose **Inspect portfolio → Daily report → Trading date** on the dashboard. The report shows gains and losses from closed trades, the change in unrealized profit or loss, and their sum for that session. Each stock row combines all its trades. Individual trades show prices in USD, shares, entry and exit times in New York, strategy and reasons. A position carried overnight contributes only its change since the preceding session to today's result. Its realized result covers the full holding period.

Download the stocks and trades CSVs for the selected portfolio and date from the dashboard. The worker also writes these files under each portfolio directory in a YYYY-MM-DD folder after a session with positions or fills closes. The command below can regenerate missing files from the SQLite journals without starting a second worker.

```sh
.venv/bin/python -m trading.trial report
```

The dashboard displays USD and refreshes every 15 seconds. The worker updates daily.csv in each portfolio directory every minute. Divide columns ending in `_cents` by 100 for dollars. Daily P&L is the change in cash plus marked holdings from the previous session's ending equity. Realized P&L uses original entry cost. Trial P&L is ending equity less starting capital. A positive number represents simulated profit. Missed sessions have blank results. Check scan counts, valid quote coverage, open positions, feed errors and last scan time before interpreting results. A finished session can still have partial quote coverage. Missing marks retain the last bid, so incomplete valuations can be stale. After the trial, remaining positions are reported, never force-filled at invented prices.

The journal in `.local/trial/journal.sqlite` stores the configuration, book, daily summaries, individual quote decisions and request failures. To start another independent experiment, stop the worker and dashboard and rename the entire trial directory to an unused archive name first.

## Simulation assumptions

- Poll 50 US stocks once per minute. [Basic IEX coverage](https://docs.alpaca.markets/docs/about-market-data-api) represents one venue. Missing, crossed, future, pre-session and older-than-30-second quotes are skipped. A gap resets the affected price window. A missing held quote blocks new entries. Failed polls are logged and retried next minute.
- Use consecutive midpoint samples for a rolling 15-minute high breakout, 0.4% five-minute momentum and a 5/15 simple moving average crossover. Any signal qualifies. Rank by five-minute return, then symbol. These exploratory rules generate the shared candidate universe.
- Buy whole shares at the observed ask plus 2 basis points and sell at the bid less 2 basis points, rounded adversely to cents. Reject entry spreads above 20 basis points. Assume immediate full fills and zero commissions. No queue, depth, latency, market impact, dividends or corporate actions are modeled.
- Limit planned risk to 0.5% and allocation to 10% of equity per entry, with five positions, ten entries per day and no borrowing. Exit on a sampled 1% stop or 2% target. At 1% daily marked loss, emergency stop or in the last 15 minutes, block entries and attempt exits on fresh quotes. Gaps can exceed limits. Unclosed positions are retried next session.
- Five to ten sessions are useful for checking operations. They cannot establish a durable trading advantage.

## Development

Python 3.11+ and uv. Run `uv sync --locked` and `.venv/bin/python -m unittest -v`. Tests use temporary databases and scripted quotes only. The direct CLI also reads the project .env file. Run `python -m trading.trial check` then `python -m trading.trial run --days 5 --config settings.json` in the activated environment. The optional JSON file overrides keys from trading/config/settings.py DEFAULTS on first initialization. For example, `{"capital": 500000, "positions": 3}` starts with $5,000. Rates are integer basis points and max_age is in seconds.
