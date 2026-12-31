# Future plan for the US stock trading prototype

Updated December 31, 2026 · Baseline commit `f74efbe` · Planning document

**First priority: find out whether the system can run reliably for ten sessions and explain every dollar of simulated profit or loss.** Keep the three portfolios comparable. Use the same market snapshots, execution assumptions, capital and risk limits. Evaluate strategy changes in separate replays.

Read the [original MVP](PROJECT_MVP.md) for the product vision, the [code map](trading/README.md) for implementation details and the [operating guide](README.md) for startup, reporting and emergency controls. Unchecked items below are proposals. Mark an item complete only after recording the commit and test evidence.

## What we have today

Alpaca supplies read-only IEX quotes, market sessions and news. The worker samples 50 stocks once per minute. All money, orders and fills are simulated locally. SQLite stores separate books, decisions and assessments. The dashboard shows daily results by stock and trade.

| Portfolio | Starting cash | What it tests |
|---|---:|---|
| A · Rules | $1,000 | Rolling breakout, momentum and moving average crossover with deterministic exits |
| B · AI entry review | $1,000 | Whether local Qwen review improves entry selection compared with A |
| C · Multi-agent | $1,000 | Whether headlines, AI ranking and discretionary exits together improve results compared with B |

Current limits are five positions, ten entries per day, 10% allocation per stock, 0.5% planned risk per entry and a 1% daily loss shutdown. Stops are 1% below entry and targets 2% above. Entries stop 15 minutes before close. Price gaps, missing quotes and polling delays can produce larger losses or leave positions open.

The initial $100 stock budget includes slippage. In one December 31 snapshot, 8 of 50 stocks passed the entry checks, 25 failed the spread check and 17 exceeded the budget. This is one observation. Count these outcomes throughout each session before changing limits.

## First experiment and review dates

| Date | Planned work | Evidence to keep |
|---|---|---|
| Jan 1, 2027 | Test worker recovery, retry policies, stale quotes and emergency controls | Failure scenarios, logs and resulting book balances |
| Jan 2 | Measure stock eligibility and replay recorded or synthetic quotes. Prototype fractional sizing separately. | Rejection counts, replay results and rounding tests |
| Jan 3 | Run a full rehearsal, verify backups, confirm the worker version and freeze settings | One saved run configuration and readiness checklist |
| Jan 4–8 | Observe sessions 1–5. Review operations after the Jan 8 close. | Coverage, outages, AI latency, blocked entries and reconciled P&L |
| Jan 11–15 | Observe sessions 6–10. Compare matched sessions after the Jan 15 close. | Daily and cumulative results, limitations and next experiment |

The January 4 opening is scheduled for 15:30 Berlin time. Use the Alpaca calendar for each session, including early closes. Start research 90 minutes before the open. Verify the computer has power, network access, an open lid and a running worker. A responsive dashboard alone does not demonstrate that the worker is healthy.

**Decision rule.** If the worker cannot reconcile its book or enforce risk limits, pause entries and investigate. If proposed improvements are unfinished, keep the tested baseline under supervision. Document urgent fixes and separate results by version. Leave strategy settings unchanged during the comparison. Record missed sessions explicitly and extend the observation period if needed.

## P0 · Reliability and recovery

Start in [the worker](trading/trial.py), [the coordinator](trading/orchestration/coordinator.py) and [session handling](trading/orchestration/session.py). Today, a failed quote request usually waits for the next poll. Background tasks can be rescheduled after failure. The following policies still need implementation and testing.

| Failure | Proposed response | Acceptance test |
|---|---|---|
| Worker crash, hang or duplicate launch | Acquire an operating-system lock per trial. Write a heartbeat with the last completed scan. Use a supervisor with bounded restarts and a manual stop override. | Kill the worker during a scan, restart and verify one worker, one committed scan and no duplicate fills. |
| Alpaca timeout or temporary server failure | Allow up to three retries with increasing delays and jitter inside the remaining scan window. Recheck quote age before use. | Inject timeouts and stale data. No stale fill occurs and the next valid scan resumes. |
| Authentication or rate limit failure | Stop retrying invalid credentials and alert. Respect rate-limit retry instructions. Skip expired work. | Simulate 401, 403 and 429 responses without leaking keys or flooding the API. |
| Qwen timeout or malformed response | Allow one retry while the evidence is fresh. Reject an incomplete batch. Keep protective exits independent. | Stall inference and return invalid JSON. A continues, affected AI entries pause and valid exits still execute. |
| News unavailable | Retry transient errors up to three times. Distinguish an empty response from an outage. Suspend C entries when research is unavailable or stale. | Disable news and confirm A and B continue independently. |
| Repeated service failures | Open a circuit breaker for that service after three consecutive failures. Probe after a cooldown and restore service only after a valid response. | Verify failure, cooldown, successful recovery and an audit record for each transition. |
| Database lock, disk error or partial portfolio update | Retry transient locks with a bound. Stop affected entries on uncertain state. Save a shared snapshot ID and track each portfolio's commit. | Interrupt between A and B. Reconcile from the saved snapshot or flag the minute as unmatched. Never replay a fill twice. |
| Missing prices near close | Block new entries, keep retrying valid exits during market hours and flag unresolved positions at close. | Simulate a closing outage. No invented fill, stale valuation labelled and overnight recovery recorded. |

- [ ] Reconcile starting cash minus purchases plus sales against cash on hand. Check shares, marked equity, realized P&L and daily stock contributions to the cent. Validate at startup, after fills and at close.
- [ ] Back up each journal through SQLite's backup API after close. Restore into a temporary directory and compare balances, decisions and session counts.
- [ ] Add a dashboard emergency stop with confirmation and a visible persistent state. Preserve the existing CLI stop and resume commands. Test that restart cannot clear a stop.
- [ ] Separate news and inference capacity so two slow model calls cannot starve research. Track queue time, response time, expiry and rejection reason.

## P1 · Make the results interpretable

- [ ] Freeze a run manifest with Git revision, strategy and prompt versions, model tag and digest, configuration, universe, feed, calendar and cost assumptions. Exclude credentials. Restart onto the intended version before opening and confirm the three existing balances and dates.
- [ ] Add a health panel showing worker heartbeat, quote age, scan coverage, last successful agent response, retries, open circuits and unresolved positions. Record outages locally. Configure external alerts only after choosing an approved destination.
- [ ] Count stocks at every step from scanned through valid, affordable, liquid, signalled, shortlisted, approved and filled. Store every rejection reason. Measure how often an unaffordable candidate consumes one of five AI review slots.
- [ ] Before AI review, filter new entries by quote validity, spread and affordability. Always review held positions for exits. Recheck all limits at execution. Replay against the original selection order before enabling the change across portfolios.
- [ ] Add a side-by-side daily comparison with realized and unrealized changes, trading costs, turnover, exposure, drawdown, wins, losses, average trade and time in market. Show missing data separately from a zero return.
- [ ] Record model latency and compare B with a rules-only replay using the same decision delay. This helps distinguish filtering quality from the effect of entering later.

### What to decide on days 5 and 10

On day 5, inspect each missed scan, unresolved exit and unexplained balance difference. Check whether each portfolio had eligible opportunities. An idle portfolio may reflect an outage, expensive stocks, absent signals or deliberate rejection.

On day 10, compare daily returns and drawdowns on matched sessions alongside the full operational record. Show trade counts, estimated costs and a cash baseline. Treat C versus B as a combined change. To isolate news, ranking or exits, replay with one feature changed at a time. Ten sessions support an operational review and preliminary hypotheses. They cannot establish durable profitability.

## P2 · Replay and strategy research

1. **Market data.** Capture timestamped bid, ask, sizes and one-minute open, high, low, close and volume. Track gaps, corporate actions, feed coverage and the stock universe as it existed on each date. Investigate streaming only after measuring what minute polling misses.
2. **Historical replay.** Reuse the production decision pipeline with a simulated clock and separate journals. Begin with 30–60 sessions of deterministic replay if data is available. Model spreads, fees, slippage, latency, partial fills and available liquidity. Use only evidence available at decision time. Keep a later period untouched for validation.
3. **Fractional shares.** Prototype $10, $20, $50 and $100 allocations for eligible stocks. Use fixed precision for quantity and explicit cash rounding. Verify partial exits, residual shares, minimum order size and exact reconciliation. Compare with whole shares under identical limits.
4. **Signals and market conditions.** Test opening range breakout, VWAP, relative volume, RSI mean reversion, EMA, MACD and sector momentum separately. Check results across trending, sideways and volatile sessions. Require adequate volume data before interpreting volume signals.
5. **Portfolio D.** Clone C in an isolated replay. Change only the exit policy, starting with a trailing stop. Test ATR-based stops, dynamic targets, partial profit taking and adding to positions in separate runs. Preserve the same total risk budget.
6. **Capital rotation.** Compare holding, selling, switching and holding cash after costs. Account for concentration, liquidity and correlated positions. Require evidence that a replacement improves results beyond simple score ranking.
7. **Research quality.** Add earnings, filings, company fundamentals and economic events with publication times and source links. Deduplicate conflicting headlines, test misleading text and track whether independent review improves decisions.
8. **Model comparison.** Keep Qwen fixed in the initial trial. Evaluate GPT-OSS separately before enabling an opt-in fallback. Both depend on local Ollama. Log every model switch and label mixed-model runs. Add OpenAI or Anthropic adapters only after data-sharing and cost review.

## P3 · Longer validation and deployment

- [ ] Automate unit tests, simulated outages, replay checks, credential scanning and dashboard smoke tests in CI. Keep authenticated provider tests opt-in.
- [ ] Evaluate 60–90 or more paper sessions across different conditions. Compare returns after costs, drawdown, profit factor, expectancy, Sharpe and Sortino ratios against cash and a documented market benchmark. Report sample sizes and uncertainty.
- [ ] Consider a separate broker paper-execution experiment to compare simulated fills with broker acknowledgements, partial fills and reconciliation. Keep the current local simulator available for reproducible comparisons.
- [ ] Move to a supervised always-on host if laptop availability becomes a constraint. Consider Docker, PostgreSQL, queues, Azure monitoring and managed secrets as operational needs grow. Require authentication before exposing the dashboard beyond localhost.
- [ ] Keep real-money execution disabled. Any future proposal requires separate joint approval, review of broker and regulatory requirements, independent validation and tested shutdown procedures. No strategy or model promotes itself automatically.

## How to maintain this plan

For each change, record the owner, hypothesis, baseline commit, acceptance test, result and decision to retain, revise or revert. Link the relevant issue or pull request. Keep credentials, private journals and raw market data out of Git. Update this plan and the operating guide together when behavior changes.
