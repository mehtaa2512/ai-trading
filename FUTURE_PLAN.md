# Future plan for the US stock trading prototype

Updated January 1, 2027 · Local paper trial · January 4–15, 2027

**The first ten sessions will test reliability and whether every dollar of simulated profit or loss can be explained.** The worker is configured for ten sessions. No market-session results are available yet. Keep capital, market snapshots, execution assumptions and risk limits comparable across portfolios.

See the [original MVP](PROJECT_MVP.md), [code map](trading/README.md) and [operating guide](README.md). The sections below separate established rules, completed engineering, evidence and proposed work.

**2027-01-01** · [Intraday Signal Postmortem and GitHub skills reviewed](TRADING_SKILLS.md) covers the 5, 15 and 30-minute diagnostics, replay checks and future candidates.

**2027-01-01** · [Portfolio C learning agent](TRADING_SKILLS.md#2027-01-01--portfolio-c-learning-agent) records Qwen research proposals, checks later sessions and requires explicit review. Trading rules stay unchanged.

## January 1, 2027 · C v9.1 leadership evidence

Owner Codex · Baseline `1aa7728` plus local C v9 and intraday-v1 · Keep v9.1 experimental. Leave the scheduled trial unchanged.

Test whether bid trends, drawdown and recovery, completed relative volume, session VWAP, break-even price and time to the exit window help distinguish a temporary pullback from a reversal. The daily report now pairs each nomination and model verdict with the next scan. Keep the 60-point minimum, one purchase per ticker and Python-controlled exits. See the [operating guide](README.md#portfolio-c-v91--price-path-and-trading-costs).

On December 16, 30 and 31, the same rotating historical lists and independent $200 starts produced summed net results of −$0.49 for A, −$2.00 for C v8, $0 for C v9 and −$0.55 for C v9.1. Of ten v9.1 reviews, only IREN on December 31 was approved. Its exit lost $0.55. The December 31 tape omitted the first minute. The candidate pools were limited to 76, 94 and 102 stocks. Separately, on the December 17 fixed opening list, A earned $0.82 on six trades while v9.1 declined all eight nominations. No model review failed across the 18 v9.1 decisions. These samples do not demonstrate profitable selection. Compare the incremental value of AI vetoes on new data before considering adoption.

Reconciled the journals, selected symbols, quotes, review timestamps, cash and exits. Tests cover no lookahead, incomplete data, session timing, break-even rounding, parity with v9 nominations, bar request failure and prompt isolation. The suite ran 90 tests with 89 passing and one optional skip. The working tree passed `git diff --check`.

## January 1, 2027 · Profit prompt experiment

Owner Codex · Baseline local C v9 on top of `1aa7728` · Keep the existing prompt.

The existing objective already prioritizes net paper profit. A separate local Qwen prompt compared buying with holding cash, explicitly weighed missed profit and clarified the five- and ten-minute windows. The experiment reused the ten December 16, 30 and 31 nominations and archived research, refreshing simulated portfolio context after fills. Thresholds, next-minute confirmation and risk limits stayed fixed. Two WAIT decisions became BUY. EXC lost $0.16 on December 16 and IREN lost $0.55 on December 31. December 30 stayed flat. The sum across three separate $200 starts fell from $0 to −$0.71. December 31 lacked the first minute. This small, previously inspected sample cannot establish an advantage. All three profitable single-approval alternatives were mutually exclusive IREN entries on December 16. Test richer price-path and volume evidence on other sessions before changing policy.

## January 1, 2027 · Portfolio C v9

Owner Codex · Baseline `1aa7728` plus local paper-v8 and intraday-v1 · Keep v9 opt-in.

Test whether Qwen can improve A’s hourly leadership choices by vetoing weak entries. Python alone nominates one stock per half-hour, confirms it the next minute, prevents repeat purchases and manages exits. The model receives five-minute evidence and bounded research. Separate v8 short-term entry filters and model sales remain in v8. The scheduled trial stays unchanged.

In isolated December 16, 30 and 31 replays, Qwen chose WAIT for all ten nominations. Six still qualified one scan later. V9 held cash throughout, so these runs provide no evidence of profitable fills. A earned $0.15, $0.00 and −$0.64 respectively on separate $200 starts. Pools covered 76, 94 and 102 stocks. December 31 missed the opening minute. Scripted checks covered approvals, vetoes, expiry, limits, exits and restart. The suite ran 85 tests with 84 passing and one optional skip.

## January 1, 2027 · P0 intraday discovery

Owner Codex · Baseline `1aa7728` plus local paper-v8 · Decision to retain `intraday-v1` for the paper trial.

The opening list excluded every later arrival even though the snapshot screen covered roughly 3,280 stocks in six December samples. Refreshing about every 15 minutes may surface emerging moves while they still have time to qualify. The shared screen keeps 50 names when available and replaces at most five per refresh. The opening top 25 and eligible additions get time for leadership confirmation. The [operating guide](README.md#daily-stock-selection) describes the experimental volume, VWAP, breakout, recovery and news weights. Keep all three existing portfolios and risk limits.

Acceptance checks covered bounded completed bars, future news and bar exclusion, rotation, stale results, outages, restart, uninterrupted holdings exits, consecutive history and point-in-time comparison with fractional eligibility. The scripted two-session rehearsal rotated a stock from outside the opening 50, recorded 390 scans and then 389 with an injected outage in each portfolio, and closed all positions. The suite ran 80 tests with 79 passing and one optional integration skipped. `git diff --check` passed. After the idle worker restart a single lock holder reported `intraday-v1`, paid review disabled and the same pretrial balances and schedule.

Review the dated rotation and coverage export alongside missed quotes and incomplete comparisons. December tapes lack point-in-time quotes outside their original lists. No P0 performance conclusion is available.

## January 1, 2027 · Single orchestrator, paper-v8

[Five responsibilities](README.md#one-orchestrator-and-five-responsibilities) share one scheduler. This version integrates after-close learning, limits repetitive HOLD reviews and records P&L by signal combination. Rebounds are tagged for evaluation only. The previous v6 and v7 replays remain separate evidence. Compare review counts, exit latency, missed signals, execution costs and drawdown on common dates before drawing conclusions about returns.

## January 1, 2027 · Python strategy experiment

A pullback prototype lost all five trades in development and was discarded. Portfolio A now supports [hourly leadership](README.md#portfolio-a--hourly-leadership-experiment). Keep B and C unchanged. Compare the original and new Python strategies automatically after close. No additional inference or data requests are needed for the comparison.

| December 2026 sample | Original | Hourly leadership |
|---|---:|---:|
| 14, 15, 16, 30 and 31 · development | −$17.89 | −$1.81 |
| 17 · one reserved date | +$4.18 | +$0.82 |
| 17 · doubled slippage | +$4.11 | +$0.59 |

Independent $200 starts, historical IEX quotes, current listing and fractional eligibility. December 14, 15 and 31 each missed one opening minute. Average exposure on development dates fell from $145.75 to $20.19. December 30 included an unusually wide FTS exit spread in the original strategy. The reserved session had 390 scans and six leadership trades. Its positive result does not establish an edge. Review additional untouched sessions, cost sensitivity, time invested and drawdown before considering any change to B or C.

## Established baseline

The objective is to maximize expected daily net paper profit subject to existing controls. A completed session needs at least 10% net profit on opening equity to pass. Higher returns count in full. Report missed and incomplete sessions separately. The model cannot change limits or chase losses. Profitability remains unproven.

Alpaca supplies read-only IEX market data, sessions, US stock listings and news. A shared daily screen selects up to 50 stocks. The worker samples quotes each minute and continues monitoring carried holdings. Cash, fills, decisions and assessments stay in separate local SQLite journals. No broker orders are sent.

| Portfolio | Starting cash | What it tests |
|---|---:|---|
| A · Rules | $200 | Rolling breakout, momentum and moving average crossover with deterministic exits |
| B · AI entry review | $200 | Whether local Qwen review improves entry selection compared with A |
| C · Multi-agent | $200 | Whether headlines, AI ranking and discretionary exits together improve results compared with B |

Current limits are four positions, twelve entries per day, 25% allocation per stock, 1% planned risk cap per entry and a 3% daily loss shutdown. Stops are 2% below entry and targets 4% above. Entries stop 15 minutes before close. Price gaps, missing quotes and polling delays can produce larger losses or leave positions open.

The initial $50 per-stock budget includes slippage. Alpaca-eligible stocks support fractional purchases down to six decimal places with a $1 minimum. Other stocks require whole shares. The December 31 observation of 8 eligible stocks, 25 spread rejections and 17 over budget came from an earlier 50-stock sample using $1,000 per portfolio. Measure eligibility again with the daily screen.

## Completed work and evidence

| Area | Implemented and available |
|---|---|
| Selection | Preliminary screen 90 minutes before opening, refresh near the open, confirmation with regular-session quotes, persisted watchlists and held-position monitoring. Python filters stale quotes, wide spreads and unaffordable candidates before review and rechecks limits at execution. |
| Orchestration | Separate news and inference workers, local Ollama Qwen, versioned prompts, structured verdict validation, evidence expiry and deterministic protective exits. Three consecutive background failures pause that task for five minutes. |
| Research | C can request up to four calls per batch across company news, price history, market and sector proxies, portfolio context, FMP statements and earnings. Tool reporting tracks availability, latency, cache use, fetch attempts, approvals and linked closed trades. Multiple tools can share a trade. |
| Model controls | Qwen is the trial model. The optional budgeted OpenAI second opinion for borderline C entries is disabled. A fourth portfolio and Anthropic comparison remain deferred. |
| Operations | Single-worker lock, heartbeat, journal transactions, CLI stop and resume, restart from saved books, explicit worker cleanup, incomplete-session flags and stale-price protection. Restart after a crash is manual. |
| Reporting | Daily stock contributions, trade history, realized and unrealized changes, CSV downloads, tool usage and a read-only Qwen review after close. |
| Strategy experiments | [Shadow signals](trading/README.md#shadow-signals-for-a-b-and-c) apply to purchases in A, B and C. Background reads use completed IEX minutes before entry. No extra model or FMP calls. |

### How to read the strategy experiment

In **Daily report → Shadow signals**, review each entry against these initial hypotheses.

1. Relative volume reaches 1.5× average cumulative volume at the same elapsed minute over five prior sessions long enough to compare.
2. The entry quote midpoint exceeds regular-session VWAP.
3. Both SPY and QQQ are above their first regular-session opens.

The combined filter requires all three inputs. Pending or unknown results leave the trade unchanged. Compare skipped winners, skipped losers, unscored trades and the change in realized P&L by entry date. Skipping a loss produces a positive change. Filters overlap, so never add their results. The check uses historical bars retrieved after purchase, which may be revised. It holds other trades fixed and cannot measure capital reuse or new opportunities.

### December 31 validation

- All 46 tests passed with local Ollama enabled. Reproduce with `TEST_OLLAMA=1 .venv/bin/python -m unittest -q`. The default suite skips local inference.
- The [two-day rehearsal](tests/test_rehearsal.py) used synthetic quotes, scripted verdicts and temporary journals. All three portfolios recorded 390 scans on day one and 389 on day two after a forced quote timeout. Day two was correctly marked incomplete. The test exercised planner failures, unavailable FMP data, a manual restart, reports, balance checks and zero positions remaining at close.
- Separate read-only checks reached Alpaca and both FMP endpoints. AAPL and MSFT returned shadow metrics using SPY and QQQ. [Indicator tests](tests/test_shadow.py) cover time boundaries, weighting, missing data, pagination and repeated entries.
- The rehearsal preserved the baseline trades. Its synthetic P&L provides no estimate of future returns. Real-session latency, feed coverage and strategy performance remain open questions.

### January 1 · Portfolio C validation replay

On the December 31 IEX replay, paper-v5 rejected 43 of 184 reviews. There were 23 oversized research batches and 20 sentiment and citation mismatches. The original C made no trades. The paper-v6 planner constrains requests to an allowed menu of four or fewer choices. Verdicts bind sentiment to a valid headline index per ticker. C also receives round-trip cost estimates, two momentum windows and watchlist-relative evidence. Approval still requires a score of at least 60 and an independently matching execution scan.

The completed paper-v6 replay accepted all 179 review batches. Of 26 qualifying BUY verdicts, 12 resulted in trades. Three won and nine lost. The $200 simulation ended at $198.48, compared with $200 for the original C and $198.51 for A. This is a validation improvement with worse trading results. All three used the same 389 scans and missed the first opening minute, leaving the session unscored. The data informed development and cannot establish an independent profit estimate.

For the next comparison, freeze the settings and measure opportunity quality on unseen days. Separate price movement from spread and slippage, record the reasons approvals expire, and compare performance with cash. Avoid tuning entry thresholds to the December 31 outcomes.

## First experiment and review dates

| Date | Planned work | Evidence to keep |
|---|---|---|
| Jan 1–3, 2027 | Verify backups and restart instructions, confirm worker settings and freeze the run configuration | Record the revision, schedule, balances and any unresolved readiness gaps |
| Jan 4–8 | Observe sessions 1–5. Review operations after the Jan 8 close. | Coverage, outages, AI latency, blocked entries and reconciled P&L |
| Jan 11–15 | Observe sessions 6–10. Compare matched sessions after the Jan 15 close. | Daily and cumulative results, limitations and next experiment |

The January 4 opening is scheduled for 15:30 Berlin time. Use the Alpaca calendar for each session, including early closes. Start research 90 minutes before the open. Verify the computer has power, network access, an open lid and a running worker. A responsive dashboard alone does not demonstrate that the worker is healthy.

**Decision rule.** If the worker cannot reconcile its book or enforce risk limits, pause entries and investigate. If proposed improvements are unfinished, keep the tested baseline under supervision. Document urgent fixes and separate results by version. Leave strategy settings unchanged during the comparison. Record missed sessions explicitly and extend the observation period if needed.

## P0 · Reliability and recovery

Start in [the worker](trading/trial.py), [the coordinator](trading/orchestration/coordinator.py) and [session handling](trading/orchestration/session.py). Today, a failed quote request usually waits for the next poll. Background tasks can be rescheduled after failure. The following policies still need implementation and testing.

| Failure | Proposed response | Acceptance test |
|---|---|---|
| Worker crash, hang or duplicate launch | Extend the existing heartbeat with the last committed scan. Use a supervisor with bounded restarts and a manual stop override. | Kill the worker during a scan, restart and verify one worker, one committed scan and no duplicate fills. |
| Alpaca timeout or temporary server failure | Allow up to three retries with increasing delays and jitter inside the remaining scan window. Recheck quote age before use. | Inject timeouts and stale data. No stale fill occurs and the next valid scan resumes. |
| Authentication or rate limit failure | Stop retrying invalid credentials and alert. Respect rate-limit retry instructions. Skip expired work. | Simulate 401, 403 and 429 responses without leaking keys or flooding the API. |
| Qwen timeout or malformed response | Allow one retry while the evidence is fresh. Reject an incomplete batch. Keep protective exits independent. | Stall inference and return invalid JSON. A continues, affected AI entries pause and valid exits still execute. |
| News unavailable | Retry transient errors up to three times. Distinguish an empty response from an outage. Suspend C entries when research is unavailable or stale. | Disable news and confirm A and B continue independently. |
| Repeated service failures | Extend the existing per-task cooldown to provider-specific recovery probes and persistent transition logs. | Verify failure, cooldown, successful recovery and an audit record for each transition. |
| Database lock, disk error or partial portfolio update | Retry transient locks with a bound. Stop affected entries on uncertain state. Save a shared snapshot ID and track each portfolio's commit. | Interrupt between A and B. Reconcile from the saved snapshot or flag the minute as unmatched. Never replay a fill twice. |
| Missing prices near close | Block new entries, keep retrying valid exits during market hours and flag unresolved positions at close. | Simulate a closing outage. No invented fill, stale valuation labelled and overnight recovery recorded. |

- [ ] Reconcile starting cash minus purchases plus sales against cash on hand. Check shares, marked equity, realized P&L and daily stock contributions to the cent. Validate at startup, after fills and at close.
- [ ] Back up each journal through SQLite's backup API after close. Restore into a temporary directory and compare balances, decisions and session counts.
- [ ] Add a dashboard emergency stop with confirmation and a visible persistent state. Preserve the existing CLI stop and resume commands. Test that restart cannot clear a stop.
- [ ] Stress-test the separate news and model workers under sustained load. Track queue time, response time, expiry and rejection reason.

## P1 · Make the results interpretable

- [ ] Freeze a run manifest with Git revision, strategy and prompt versions, model tag and digest, configuration, universe, feed, calendar and cost assumptions. Exclude credentials. Restart onto the intended version before opening and confirm the three existing balances and dates.
- [ ] Add a health panel showing worker heartbeat, quote age, scan coverage, last successful agent response, retries, open circuits and unresolved positions. Record outages locally. Configure external alerts only after choosing an approved destination.
- [ ] Count stocks at every step from scanned through valid, affordable, liquid, signalled, shortlisted, approved and filled. Store every rejection reason. Measure how often an unaffordable candidate consumes one of five AI review slots.
- [ ] Compare the current pre-review eligibility checks with the earlier shortlist order in replay. Count blocked entries by reason and confirm protective exits still run.
- [ ] Add a side-by-side daily comparison with realized and unrealized changes, trading costs, turnover, exposure, drawdown, wins, losses, average trade and time in market. Show missing data separately from a zero return.
- [ ] Record model latency and compare B with a rules-only replay using the same decision delay. This helps distinguish filtering quality from the effect of entering later.

### What to decide on days 5 and 10

After the first three sessions, check tool availability, FMP usage, model failures and shadow coverage. Keep the three portfolios unchanged.

On day 5, inspect each missed scan, unresolved exit and unexplained balance difference. Check whether each portfolio had eligible opportunities. An idle portfolio may reflect an outage, expensive stocks, absent signals or deliberate rejection.

On day 10, review each shadow rule independently and in combination. Require a later held-out replay before changing entry rules. Then compare daily returns and drawdowns on matched sessions alongside the full operational record. Show trade counts, estimated costs and a cash baseline. Treat C versus B as a combined change. To isolate news, ranking or exits, replay with one feature changed at a time. Ten sessions support an operational review and preliminary hypotheses. They cannot establish durable profitability.

## P2 · Replay and strategy research

1. **Market data.** Capture timestamped bid, ask, sizes and one-minute open, high, low, close and volume. Track gaps, corporate actions, feed coverage and the stock universe as it existed on each date. Investigate streaming only after measuring what minute polling misses.
2. **Historical replay.** Reuse the production decision pipeline with a simulated clock and separate journals. Begin with 30–60 sessions of deterministic replay if data is available. Model spreads, fees, slippage, latency, partial fills and available liquidity. Use only evidence available at decision time. Keep a later period untouched for validation.
3. **Fractional shares.** Replay the current fractional implementation against whole shares under identical limits. Test partial exits and residual balances separately before enabling anything beyond full-position sales.
4. **Signals and market conditions.** Replay the three shadow filters using data available at decision time with full capital reallocation. Then test opening range breakout, RSI mean reversion, EMA, MACD and sector momentum separately. Check results across trending, sideways and volatile sessions. Require adequate volume data before interpreting volume signals.
5. **Portfolio D.** Clone C in an isolated replay. Change only the exit policy, starting with a trailing stop. Test time-based exits, ATR-based stops, dynamic targets, partial profit taking and adding to positions in separate runs. Preserve the same total risk budget.
6. **Capital rotation.** Compare holding, selling, switching and holding cash after costs. Account for concentration, liquidity and correlated positions. Require evidence that a replacement improves results beyond simple score ranking.
7. **Research quality.** Extend FMP statements and earnings with filing links, publication timestamps and economic events. Deduplicate conflicting headlines, test misleading text and track whether independent review improves decisions.
8. **Model comparison.** Keep Qwen fixed in the initial trial. Evaluate GPT-OSS separately before enabling an opt-in fallback. Both depend on local Ollama. Log every model switch and label mixed-model runs. Compare full OpenAI or Anthropic reviews only after data-sharing and cost review. Keep prompts, tool evidence and eligibility fixed, record model versions and subtract inference costs. Keep this experiment separate from exit-policy tests.

## P3 · Longer validation and deployment

- [ ] Automate unit tests, simulated outages, replay checks, credential scanning and dashboard smoke tests in CI. Keep authenticated provider tests opt-in.
- [ ] Evaluate 60–90 or more paper sessions across different conditions. Compare returns after costs, drawdown, profit factor, expectancy, Sharpe and Sortino ratios against cash and a documented market benchmark. Report sample sizes and uncertainty.
- [ ] Consider a separate broker paper-execution experiment to compare simulated fills with broker acknowledgements, partial fills and reconciliation. Keep the current local simulator available for reproducible comparisons.
- [ ] Move to a supervised always-on host if laptop availability becomes a constraint. Consider Docker, PostgreSQL, queues, Azure monitoring and managed secrets as operational needs grow. Require authentication before exposing the dashboard beyond localhost.
- [ ] Keep real-money execution disabled. Any future proposal requires separate joint approval, review of broker and regulatory requirements, independent validation and tested shutdown procedures. No strategy or model promotes itself automatically.

## How to maintain this plan

For each change, record the owner, hypothesis, baseline commit, acceptance test, result and decision to retain, revise or revert. Link the relevant issue or pull request. Keep credentials, private journals and raw market data out of Git. Update this plan and the operating guide together when behavior changes.
