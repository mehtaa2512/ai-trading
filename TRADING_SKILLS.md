# Trading skills research and implementation log

## 2027-01-01 · Intraday Signal Postmortem

**Implemented locally for A, B and C.** The paper-v7 workspace adds an after-close diagnostic to explain why an entry or a rejection looked good or bad later. The code uses local Python and recorded quotes. No GitHub package, agent instructions or third-party scripts were installed. There are no new credentials, model calls, data requests, broker permissions or automatic changes to strategy weights.

Open **Daily report → Signal postmortem → Analyze recorded signals**. Choose a horizon and decision group. The daily folder for each portfolio contains `postmortem.csv` and `postmortem_summary.csv`. The original `rejections.csv` still uses 15 minutes. A worker already running an earlier release needs a restart to produce the new exports.

### How to read the results

- Every BUY and REJECT with a valid quote gets three observations, at 5, 15 and 30 clock minutes. This includes finished and incomplete sessions. The dashboard identifies incomplete coverage.
- Purchases use their recorded fill. Rejections use the ask plus simulated slippage. Each horizon uses the bid less slippage from that exact minute, including when a position closed earlier. A missing or stale quote or a horizon outside the session stays unscored.
- A missed rise means a rejected entry had a positive fixed-time return. It may have been unaffordable, blocked by limits or later purchased. The review WAIT group uses explicit WAIT reasons in the journal. Missing approvals, market blocks and cost checks are separate. One model review can affect multiple minutes.
- The summary counts signal minutes and averages measured percentage returns equally. Observations overlap. Realized USD repeats for each horizon of a purchase. Use the trades CSV for portfolio totals. Never sum simulated opportunities or all three horizons.
- The diagnostic has no role in the order path. Use new dates to evaluate proposed adjustments before changing rules.

### First verification on archived sessions

Each replay started at $200 and covered 389 of 390 scans. Both were incomplete. The table shows Portfolio C’s estimated direction after 15 minutes including execution costs.

| Session | Purchases up / measured | Review WAIT up / measured | Unscored WAIT | Actual paper P&L |
|---|---:|---:|---:|---:|
| 2026-12-14 | 5 / 12 | 15 / 64 | 0 | −$3.83 |
| 2026-12-15 | 2 / 12 | 3 / 22 | 1 | −$2.18 |

Only 7 of 24 purchases were positive after 15 minutes. Four trades closed profitably under the recorded exit rules. Fixed-time outcomes alone cannot tell us whether changing exits would improve portfolio returns. Both A and C reconciled to their original journals and retained identical 15-minute rejection rows.

### GitHub references and decisions

| Reference | Status on 2027-01-01 | What to revisit |
|---|---|---|
| [Signal Postmortem · tradermonty](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/signal-postmortem/SKILL.md) | Adapted the concept independently for intraday use. | Compare outcomes by market conditions and group repeated signals into independent episodes. Upstream multi-day scoring and automatic weight updates remain out of scope. |
| [Trading API Backtesting · Alpaca](https://github.com/alpacahq/alpaca-skills/blob/main/skills/trading-api/backtest/SKILL.md) | Reference only. | Save dataset fingerprints, exact assumptions, benchmark and cost sensitivity for reproducible replays. Keep local cash and read-only market access. |
| [Backtest Expert · tradermonty](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/backtest-expert/SKILL.md) | Reference only. | Examine sample size, expectancy after costs, drawdown and walk-forward validation before assessing a strategy. |
| [Trade Performance Coach · tradermonty](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trade-performance-coach/SKILL.md) | Reference only. | Compare closed trades with entry rationale, risk rules and exit discipline using the existing daily trade journal. |

The links point to evolving upstream branches. Only public descriptions and instructions were reviewed. No external repository was security-cleared. Before importing code, pin a revision, verify licensing, review instructions, dependencies, file access and network destinations, then test offline with synthetic data and no secrets. Keep external code away from the trial journal, broker keys and execution permissions.

### Maintenance

Implementation lives in [postmortem.py](trading/storage/postmortem.py), [report export](trading/storage/reports.py) and [Daily report](trading/dashboard/daily.py). Run `.venv/bin/python -m unittest tests.test_postmortem tests.test_direction` for focused checks. Append dated entries here when adopting another skill, including assumptions, verification evidence and any change to permissions.

## 2027-01-01 · Portfolio C learning agent

Implemented a separate after-close process for Portfolio C. Python computes outcomes and Qwen proposes one offline experiment or asks to observe. This is persistent evidence memory. Model weights, prompts, risk budgets and trading rules stay unchanged. No broker access is needed. The observer reads Portfolio C SQLite in read-only mode and stores its own records under `.local/trial/agents/learning.sqlite`. Back up that file with the trial if archiving the folder.

The scheduled worker at installation runs paper-v6. The uncommitted workspace contains paper-v7. Learning groups sessions by the recorded model/version and journal configuration. Changing strategy code without updating the recorded version can invalidate comparisons. One day gets one record, so a repeat replay cannot inflate the sample. Process past journals in chronological order. Each proposal includes up to ten earlier matched dates and never receives raw headlines, model explanations, account keys or executable tools.

### How proposals are tested

1. After close, compute realized entry results and postmortem summaries at 5, 15 and 30 minutes. Exclude open entries from the filter comparison. Keep incomplete coverage visible.
2. Compare three fixed filters. Delay purchases until 30 minutes after open, retain the first purchase per symbol only, or require the 15-minute breakout signal at purchase. The baseline uses the original closed trades. Each filter holds recorded position sizes and exits fixed. It cannot simulate changed agent behavior, replacement trades, different buying power or subsequent risk stops.
3. Qwen may select one filter or observe. Python validates the response. A failed trial review is retried at later observation cycles with three attempts total. No closed trades means no model call. AI commentary may be mistaken. Inspect the recorded figures.
4. Later historical sessions with the same setup are exploratory checks. Only complete trial dates after the proposal was recorded can qualify. Require reconciled P&L, no open positions, at least three eligible sessions with trades, 20 retained trades and three excluded trades. The filtered total must be positive, exceed baseline and improve a majority of days. These initial research thresholds do not establish statistical significance. Continue testing independent dates and full agent replays.
5. The dashboard shows the research status. An explicit local approval or rejection stores the decision and supporting evidence. Approval authorizes further offline study only. No path applies the proposal to the trading worker. A strategy change requires separate implementation and approval.

### First historical checks

| Proposed from | Setup | Qwen experiment | Checked on | Recorded P&L | Filtered estimate |
|---|---|---|---|---:|---:|
| Dec 14, 2026 | v7 | Require breakout | Dec 15 | −$2.18 | −$1.05 |
| Dec 30, 2026 | v6 | First purchase per symbol | Dec 31 | −$1.52 | −$1.29 |

Both check dates are incomplete and both estimates remain negative. The repeated December 15 replay is excluded. No proposal is approved.

### Operating the learner

Open **Multi-agent → Learning agent** for saved proposals, current screens and historical checks. As of paper-v8 the orchestrator schedules learning after close and on restart for missing closed sessions. The background task opens a separate read-only journal connection and stores findings in learning memory. Keep Ollama available and the computer awake. The standalone watch command has been retired.

```sh
.venv/bin/python -m trading.learn list
.venv/bin/python -m trading.learn import PATH_TO_ARCHIVED_PORTFOLIO_C_JOURNAL
.venv/bin/python -m trading.learn approve YYYY-MM-DD
.venv/bin/python -m trading.learn reject YYYY-MM-DD
```

Only import trusted local Portfolio C journals. Use a separate `--memory PATH` for alternative replays. Dates on approve and reject identify the proposal day. The CLI is local to the operating system user. The guardrail is a review record, without identity authentication or a deployment mechanism.

Code lives in [learning agent](trading/agents/learning.py), [persistent memory](trading/storage/learning.py), [observer](trading/learn.py), [dashboard](trading/dashboard/learning.py) and [tests](tests/test_learning.py).
