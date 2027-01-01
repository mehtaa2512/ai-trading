# US equities · local paper trial

This first milestone uses real-time [Alpaca IEX quotes](https://docs.alpaca.markets/reference/stocklatestquotes-1) and the [market calendar](https://docs.alpaca.markets/us/reference/getcalendar-1). The worker also reads [Alpaca news](https://docs.alpaca.markets/reference/news-3). All broker requests are GET requests. No account balances, orders, deposits or transfers are involved. All fills and the $200 virtual portfolio live in SQLite on this Mac.

See the [code map](trading/README.md) for a file-by-file guide and the order in which the agents run.

See the [future plan](FUTURE_PLAN.md) for trial milestones, recovery policies and strategy experiments.

**2027-01-01** · [Intraday Signal Postmortem and GitHub skills reviewed](TRADING_SKILLS.md) covers the 5, 15 and 30-minute diagnostics, replay checks and future candidates.

**2027-01-01** · [Portfolio C learning agent](TRADING_SKILLS.md#2027-01-01--portfolio-c-learning-agent) records Qwen research proposals, checks later sessions and requires explicit review. Trading rules stay unchanged.

## Daily objective

Maximize expected end-of-day simulated profit after spread and slippage while respecting every risk limit. A completed day with all positions closed passes at a net gain of at least 10% of session-opening equity ($20 on $200), rounded up to the nearest cent. Higher gains count in full. A completed flat or losing day fails. Running sessions remain provisional. Missed and incomplete sessions are unscored. The dashboard and daily.csv show the result per portfolio. The threshold cannot trigger trades or relax controls. A $50 position gaining 4% earns about $2 before costs. The trial has no evidence of sustainable 10% daily returns.

Size fractional purchases down to six decimal places, subject to a $1 minimum entry. Round each fill value and marked holding to the nearest cent, half up. Exits sell the entire position, including fractions. These are local simulation assumptions. No account or order API is used.

## Portfolio A · hourly leadership experiment

Choose `--rules-strategy leadership-v1` with `.venv/bin/python -m trading.trial run --days 10` before the first scan. The journal remembers the choice on restart. New journals default to `original`. This option affects A only. B and C retain their existing candidate selection, so direct A/B differences also reflect strategy choice.

The [Python strategy](trading/agents/leadership.py) uses 60 consecutive one-minute bid samples with acceptable spreads. Every half-hour it compares five-minute medians across the hour, favors steady gains across multiple intervals and penalizes choppy prices. The observed move must exceed three times estimated round-trip friction. The median recent move across the covered watchlist must be positive. Coverage requires at least five symbols and half the watchlist with 30 consecutive samples. A selected stock must still qualify on the next scan with at most 0.25% ask drift. A gap cancels the setup. The strategy permits one purchase per ticker per session, retains existing position and stop limits and uses the same trailing stop as C.

After close, **Rules → Daily report → Python strategies** compares both policies on recorded quotes and repeats the exercise with doubled slippage. Each comparison starts from the configured capital. The actual journal carries its balance forward. Check coverage, average dollars invested and open positions before comparing gains. The dated exports are `python_comparison.csv` and `python_fills.csv`. The latter contains simulated comparison fills only. These screens cannot establish profitability.

## Portfolio C · optional leadership and AI review

For a separate paper trial, choose `--agents-strategy v9` before C's first scan. Pair with `--rules-strategy leadership-v1` for the Python comparison. The C journal remembers its own choice on restart. Existing journals without that option use `v8`. The dashboard and worker heartbeat report C's strategy separately from A's.

- **Python nominates one stock** using A's 60-sample leadership ranking at half-hour checkpoints. C uses its own cash and holdings. An approved purchase excludes that ticker for the rest of the session, even after an exit or restart.
- **Qwen can veto that stock** using the existing bounded research tools, headlines, hour gain, recent momentum, costs and breadth. The v8 five-minute entry filters become evidence for this review. A BUY requires a score of at least 60, positive priority and valid research. A veto leaves the slot unused.
- **The next minute decides the fill.** The review must match the nomination timestamp and signal. Python checks leadership, market coverage, price drift and portfolio risk again. A gap, stale news, a late verdict or a failed check skips the opportunity. No substitute is selected.
- **Python controls exits** with A's stop, target, trailing stop, loss limit, closing window and recovery rules. Qwen does not review holdings for discretionary sales in v9. After-close learning remains advisory.

### Portfolio C v9.1 · price path and trading costs

Use `--agents-strategy v9.1` for the separate experiment. It keeps v9's nomination, next-minute confirmation, score floor of 60 and Python exits. Qwen compares a new entry with holding cash. It gets bid returns over 5, 15, 30 and 60 minutes, the previous five minutes, the decline from a recent high and the bounce from the subsequent low. A 60-minute difference needs 61 consecutive bids. The first nomination may have only the smoothed hour gain.

The review worker requests completed IEX bars for the nominee only. It reports recent relative volume (five minutes versus the previous ten), session VWAP and the bid's distance from it. Missing or stale bars can leave either metric unknown. A failed request skips the review. The risk path never waits for the request. Qwen also sees the estimated entry, required break-even bid after slippage and time to the closing window, which starts 15 minutes before the scheduled close. The break-even move and round-trip cost describe the same friction.

In C's daily report, **Hour leaders · AI review and next scan** pairs each nomination with its verdict and the next minute's execution result, including nominations without a review. Download the CSV to audit each decision. Both leadership versions remain opt-in.

The following descriptions of technical entries, model exits and deferred HOLD reviews apply to the default C v8 strategy.

## One orchestrator and five responsibilities

The paper-v8 [orchestrator](trading/orchestration/coordinator.py) owns the session clock, scheduling and shutdown across all three portfolios. The launcher starts one worker. Learning runs as an after-close task inside it. The dashboard reads the journals independently.

| Responsibility | Work |
|---|---|
| Market intelligence | Select the watchlist, fetch one common quote snapshot, monitor holdings and refresh news. |
| Strategy | Calculate breakout, momentum and crossover signals, measure breadth and costs for C, and rank candidates. |
| AI decision | Run local Qwen reviews asynchronously for B and C. C can request bounded research. |
| Risk and execution | Recheck every fill and protective exit in Python, even if a model request is pending or unavailable. |
| Learning and evaluation | Export journals, track outcomes, run daily critiques and submit C's read-only learning job. |

For C, when the same positions have only HOLD verdicts and there are no new candidates, the coordinator can defer a repeat review. At the normal two-minute check, changes to holdings, signals, watchlist direction or headlines, a 0.25% bid move, a 25 basis point change in momentum or a 10 basis point change in estimated costs end the deferral. It requests a fresh review after five minutes when news and model availability permit. Deferrals count individual scheduling checks, not guaranteed model calls saved. A pending review never extends an expired recommendation.

**Daily report → Performance by entry signal combination** groups each trade once. The dated `strategies.csv` includes open counts and daily P&L. C labels a five-minute rise following a negative ten-minute move as a rebound for reporting only. That label cannot authorize a trade.

## Trading agents and three independent portfolios

Each portfolio starts with $200 virtual cash. At the default 25% allocation limit, a new portfolio can spend up to $50 per stock, including slippage. The worker checks the [Alpaca fractional eligibility flag](https://docs.alpaca.markets/us/docs/fractional-trading) daily. Only a true flag permits fractional purchases. Missing or false flags restrict the symbol to whole shares. The coordinator passes identical minute snapshots to each SQLite book. Never sum their balances. Compare results for the same dates and check data coverage first.

| Dashboard | Entry and exit policy | Storage under .local/trial |
|---|---|---|
| Rules | Python only. Select the original momentum rules or the hourly leadership experiment before the first scan. | Root directory |
| AI entry review | Require Qwen approval on technical evidence. Retain the rules ranking and exits. | review/ |
| Multi-agent | Include company headlines, review held names, rank by priority, score and cost-adjusted relative strength, process SELL recommendations before allocating available cash. | agents/ |

The scanner filters quotes. The technical agent computes returns, rolling breakouts and crossovers. Research collects up to 50 recent articles across the universe from the last 24 hours, retaining up to two headlines per symbol. It starts 90 minutes before the open and refreshes about every five minutes. This is limited headline coverage. An empty list does not establish that no news exists. Entry signals start after the intraday price window warms up.

The decision agent sends candidate data to local Qwen in background batches of up to five candidates plus current holdings for the multi-agent book. It requests a review at most every two minutes under normal operation. The allocator uses BUY scores of 60 or higher, an experimental threshold unrelated to a calibrated probability. Sales can fund new purchases. The allocator does not force a sale just to fill a slot. The risk agent sizes each trade and can veto it. The execution agent owns the local fill calculations. Protective exits never wait for the model.

A recommendation is usable on a later scan for at most five minutes. The position state must match, the bid must remain within 0.5%, and a proposed entry must still have a matching technical signal. Invalid or failed inference blocks new AI entries. A failed or stale news fetch blocks new multi-agent entries. Review inputs, outputs and failures appear in the dashboard and the assessments table. Restarting clears in-memory reviews.

After the first purchase, open **Daily report → Shadow signals** to inspect [relative volume, VWAP and market trend](trading/README.md#shadow-signals-for-a-b-and-c). These experimental filters leave trades unchanged. Portfolio C also includes **Research tool usage** with a downloadable call history.

## Daily stock selection

The [selector](trading/agents/universe.py) screens active, tradable NYSE and Nasdaq listings from Alpaca. A symbol and name filter targets common shares, ordinary shares and depositary shares. This heuristic can miss listings or misclassify securities. There are no permanent watchlist slots.

- **90 minutes before opening** the worker builds an indicative list and starts research. It refreshes the screen 10 minutes before opening. If recent premarket trades are unavailable it labels prior-close prices explicitly.
- **At the open** a fresh IEX snapshot scan confirms up to 50 stocks for all portfolios. The worker restores the last active revision on restart. No preliminary price can trigger an entry. Fewer than 50 eligible stocks in the first five minutes triggers another attempt. Later the list may be shorter.
- **Eligibility** requires a price of at least $5, at least $100,000 in prior IEX dollar volume, a move within 25% of the prior close, and room within the initial allocation for a whole share or an eligible fraction including slippage. The regular screen also checks quote age and spread. Individual portfolios recheck affordability against current equity.
- **Intraday rotation** runs in the background about every 15 minutes. Each refresh can replace up to five of 50 names. The top 25 opening names and subsequent additions get time to reach their first hourly leadership confirmation while eligible. Removed positions still receive minute quotes and risk exits. A returning stock needs fresh consecutive samples after a gap.
- **Ranking** starts with turnover, absolute movement, narrow spreads and mentions in the latest 50 market news items from the past 24 hours. Mentions can be unrelated. Up to 125 names receive a deeper IEX screen, including current members, high scorers, recent volume spikes and news candidates. A completed minute compared with prior daily volume divided by 390 helps choose which stocks to inspect.
- **Completed bars** start contributing after 15 minutes. Recent relative volume compares average volume over five minutes with the prior ten. A ratio of 1.5 or higher adds weight. A live ask above volume-weighted session VWAP, a new closing high over 15 bars or a five-minute recovery of at least 0.4% after a decline can also raise rank. A news mention adds weight to either emerging move. Session VWAP requires at least 80% coverage and a recent bar. Missing evidence stays unknown. These experimental ranks never authorize a purchase.
- **Recovery** keeps the previous selection and retries after a minute on errors, expired results or fewer than 45 eligible incumbents on a full list. Until confirmation, only carried positions are monitored for exits. The scanner preserves missing quotes as skipped observations. Quote coverage measures valid versus requested quotes. The separate scan count shows missed minutes.

In **Daily report**, expand **Daily watchlist** to inspect rotation, data coverage, reasons and current ranks or download CSV. The dated `watchlist_rotation.csv` records each activation. Python comparisons use the active membership and fractional flags at each scan. Missing quotes for hypothetical holdings after removal can make a comparison incomplete. Snapshots of the preliminary and confirmed lists are stored in `.local/trial/watchlists/`. The clock uses New York time.

## Qwen research tools in paper-v8

Portfolio C asks Qwen to select one to four research requests from a menu built for that shortlist. The local adapter uses a JSON schema to limit the choices. Python checks the result and dispatches each unique request once. The planner sees ticker names, held flags, technical signals, price changes and whether headlines exist. It never sees the headlines themselves. Python validates the entire request, fetches bounded results and passes them as untrusted evidence into the final structured review. That review cannot call tools again. The initial daily selection stays deterministic and A and B keep their baseline workflows.

| Tool | Evidence and limits |
|---|---|
| get_company_news | Up to three Alpaca headlines with short summaries over the preceding 24 hours |
| get_historical_prices | Five prior daily IEX bars in USD |
| get_market_sentiment | SPY and QQQ price changes versus prior closes, a market proxy with no social sentiment analysis |
| get_sector_performance | Eleven sector ETF moves. Trades older than five minutes are excluded |
| get_portfolio_context | Local virtual cash, equity, exposure, remaining entry capacity and held quantities |
| get_financial_statements | Optional FMP quarterly income statement extracts filed before the session |
| get_earnings_calendar | Optional FMP earnings dates from today through seven days ahead |

Each batch permits up to four calls. Ticker arguments must match the current shortlist. Results are cached by day and resource, and each tool result is limited to 1,800 bytes. No arbitrary URLs, shell commands, credentials, SQL or order actions are available. The **Research and model reviews** panel records calls and returned evidence under **tools**. A failed requested lookup forces WAIT or HOLD for affected tickers. An empty successful search means no matching evidence. Protective exits remain independent.

Financial Modeling Prep is disabled by default. It requires separate access to [income statements](https://site.financialmodelingprep.com/developer/docs/stable/income-statement) and the [earnings calendar](https://site.financialmodelingprep.com/developer/docs/stable/earnings-calendar). If authorized, set TRADING_FMP=1 and FMP_API_KEY in the local .env and restart the worker. Confirm plan limits first. Only the statement ticker or calendar date range is sent to FMP with its own API key. Both endpoints responded in the December 31, 2026 readiness check.

## Guardrails in paper-v8

The [versioned prompts](trading/models/prompts.py) treat headlines as untrusted. Portfolio A uses rules. B requests a technical review. C combines news interpretation, assessment and relative priority in a single structured review following the tool request. The response schema requires one verdict per ticker and limits actions to those valid for its holding state. Sentiment and the headline index are a single choice. Unknown always uses index zero. Other choices require an existing headline for that ticker. Python independently validates the decoded reviews, research notes, scores and priorities. A reference verifies that an item exists, not that the interpretation is accurate. Negative or mixed sentiment and zero priority veto C entries. Rank surviving C entries by priority, score and cost-adjusted relative strength. Python screens spreads and affordability before a review and checks every limit again before each fill. AI cannot size positions or bypass exits.

C compares the last five minutes with the prior ten minutes, counts rising one-minute steps, and compares the five-minute move with the watchlist median when at least five symbols have enough history. The estimate of round-trip cost includes the current bid-ask spread and adverse slippage on both sides. Absent news is an uncertainty. The model can approve a strong price signal without a news catalyst. Failed research requests still block affected entries.

Portfolio C rechecks five-minute watchlist breadth at selection and fill. At least five stocks and half of requested quotes need six consecutive samples. With a negative median and at most 35% rising, C holds cash for new entries. Otherwise the five-minute move must cover twice estimated round-trip costs and beat the median after costs. When the median is positive with at least 65% rising, C relaxes only the median test. These are experimental thresholds. Watchlist breadth is a proxy for market direction.

C arms a trailing stop when the estimated sale price reaches 0.50% above entry and sells on a 0.25% decline from the observed peak. A stale quote cannot trigger a fill. Sampled prices can gap through the threshold. Existing mandatory exits take precedence.

After close, each portfolio exports rejected signals to its dated `rejections.csv`. The return compares an estimated buy at the ask with a sale at the bid 15 clock minutes later, including simulated slippage. Missing quotes stay unscored. These rows overlap and include blocked or unaffordable entries. Never sum them as portfolio returns.

Under **Research tool usage**, compare rejected batches with valid ticker decisions, BUY recommendations scoring at least 60 and purchases linked to those reviews. Export the decisions CSV for the score, priority, rationale and purchase link. A BUY can lose its matching signal before execution.

The worker locks the trial directory. A dedicated thread fetches news. Three consecutive failures on a background task pause that task for five minutes. The dashboard displays the latest heartbeat and warns after 150 seconds without one. A heartbeat confirms the worker loop is running, not that market data is fresh. A crash still requires a restart.

After close, each book with scans gets a local Qwen critique in **Daily report**. This read-only analysis uses recorded results, never changes settings and never becomes input to future trades. A failed critique is recorded separately from trading results.

### Optional second opinion

Off by default. Only enable after approving external processing of the ticker, derived spread and price change, technical signals and sentiment. Set TRADING_OPENAI_REVIEW=1 and OPENAI_API_KEY in the worker environment before startup. These options are not read from the Alpaca .env file. The dashboard receives no key through the launcher.

For C only, a local BUY score of 60–69 requires an affirmative second opinion from gpt-6.2-sol when enabled. Failure, refusal or depleted budget blocks that entry. No remote order tools are available. The worker reserves $0.05 per request in .local/review-budget.sqlite before sending, including failed attempts. It allows at most 20 such requests per New York date across restarts. This is a conservative $1 reservation limit under the assumed standard rates and bounded request size, not a provider billing guarantee. Verify [pricing](https://developers.openai.com/api/docs/pricing/) before enabling it. Check provider billing separately. The displayed simulated P&L excludes API costs.

## Local model setup

Start Ollama with the installed qwen4:latest model available. Verify it independently using synthetic evidence from the project directory.

```sh
ollama list
.venv/bin/python -m trading.models
TEST_OLLAMA=1 .venv/bin/python -m unittest -v
```

The worker defaults to TRADING_PROVIDER=ollama and TRADING_MODEL=qwen4:latest. To select a different local model that supports structured responses, set TRADING_MODEL before launching. The adapter sends evidence to 127.0.0.1:11434. No API credentials are included in model input. There is no automatic remote fallback. To replace the primary model with OpenAI or Anthropic later, implement ReviewModel in trading/models/provider.py and register the adapter in configured_model(). Keep validation in DecisionAgent and leave risk and execution outside the model. Review data licensing and privacy before enabling any external provider.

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

- Poll up to 50 selected US stocks plus carried positions once per minute. [Basic IEX coverage](https://docs.alpaca.markets/docs/about-market-data-api) represents one venue. Missing, crossed, future, pre-session and older-than-30-second quotes are skipped. A gap resets the affected price window. A missing held quote blocks new entries. Failed polls are logged and retried next minute.
- Use consecutive midpoint samples for a rolling 15-minute high breakout, 0.4% five-minute momentum and a 5/15 simple moving average crossover. Any signal qualifies. Rank by five-minute return, then symbol. These exploratory rules generate the shared candidate universe.
- Buy at the observed ask plus 2 basis points and sell at the bid less 2 basis points, rounded adversely to cents. Reject entry spreads above 20 basis points. Assume immediate full fills and zero commissions. No queue, depth, latency, market impact, dividends or corporate actions are modeled.
- Limit planned risk to 1% and allocation to 25% of equity per entry, with four positions, twelve entries per day and no borrowing. Exit on a sampled 2% stop or 4% target. At 3% daily marked loss, emergency stop or in the last 15 minutes, block entries and attempt exits on fresh quotes. Gaps can exceed limits. Unclosed positions are retried next session.
- Five to ten sessions are useful for checking operations. They cannot establish a durable trading advantage.

## Development

Python 3.11+ and uv. Run `uv sync --locked` and `.venv/bin/python -m unittest -v`. Tests use temporary databases and scripted quotes only. The direct CLI also reads the project .env file. Run `python -m trading.trial check` then `python -m trading.trial run --days 5 --config settings.json` in the activated environment. The optional JSON file overrides keys from trading/config/settings.py DEFAULTS on first initialization. For example, `{"capital": 500000, "positions": 3}` starts with $5,000. Rates are integer basis points and max_age is in seconds.
