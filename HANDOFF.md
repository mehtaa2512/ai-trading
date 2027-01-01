# AI trading handoff · January 1, 2027

## Latest status · January 1, 2027

P0 intraday discovery is implemented locally. The idle worker restarted with `intraday-v1` at 14:59 ET. Its lock and pretrial state were verified. See [FUTURE_PLAN.md](FUTURE_PLAN.md#january-1-2027--p0-intraday-discovery) for validation and limitations. Recheck the live heartbeat before any further operational changes. Review actual rotation and coverage after the first scheduled session. Preserve all local work and leave it uncommitted.

## Original handoff before implementation

The user approved P0. **Implementation has not started.** The previous chat paused after inspection to prepare this handoff. Implement and test intraday stock discovery, unusual volume and VWAP screening, and early detection of emerging moves with recent catalysts. Keep the existing orchestrator and three portfolios. Keep replies brief. Do not commit or push unless explicitly requested. Preserve all working tree changes, including untracked Python files and tests. HEAD 1aa7728 is only paper-v6. The current paper-v8 work is local.

Read [the operating guide](README.md), [code map](trading/README.md), [experiment log](FUTURE_PLAN.md), [research and learning notes](TRADING_SKILLS.md) and [original MVP](PROJECT_MVP.md). Record the date, rationale and validation of new changes in FUTURE_PLAN.md.

## Current trial

- Ten US sessions planned for January 4–15, 2027. Three independent $200 simulated accounts, fractional shares where eligible. Use read-only market data. Never submit broker orders or expose .env. The user's 10% daily goal is an evaluation target. Keep risk limits and allow no trade.
- A uses Python leadership-v1. B uses Qwen with technical data. C adds research tools and after-close learning proposals that require review. One orchestrator manages five responsibilities. Keep paid inference off.
- At 14:53 ET January 1, .local/trial/worker.json showed waiting, paper-v8, daily-v1, qwen4:latest, paid false and no failures. The local state matched the pretrial baseline. Recheck before acting. Dashboard URL is http://localhost:8501.
- Inspect the heartbeat and worker lock before starting anything. Do not start a duplicate worker or reset the journal. A running Python worker needs a controlled restart to load new code. Verify it is idle, preserve balances and schedule, and verify heartbeat and lock again afterwards. The existing launch command is recorded below for reference only.

```sh
cat .local/trial/worker.json
lsof .local/trial/worker.lock
.venv/bin/python .local/check-v8-state.py | cmp - .local/v8-start-state
```

The baseline comparison only applies before the first session. The launch command was
```sh
env -u OPENAI_API_KEY TRADING_OPENAI_REVIEW=0 TRADING_MODEL=qwen4:latest TRADING_PROVIDER=ollama caffeinate -i .venv/bin/python -m trading.trial run --days 10 --rules-strategy leadership-v1
```

## P0 implementation notes

The scanner already considers thousands of US stocks. There is no Fortune 500 restriction. The bottleneck is that trading/orchestration/watchlist.py confirms 50 once and keeps them all day. Six December samples screened about 3,280 names each. The opening volume measure was sometimes zero. See .local/audit_watchlist.py and .local/watchlist-audit.csv. This evidence does not establish why trades lost money.

Suggested starting parameters below are experiments, not approved thresholds.

1. Refresh the shared list in the background about every 15 minutes. Keep 50 active, limit churn and retain the last valid list on errors. Reject stale or wrong-session results. Preserve minute scans and risk exits for every holding even after removal. In trading/orchestration/coordinator.py restrict fast polling to initial startup and avoid resetting research for ordering changes alone.
2. In trading/agents/universe.py rank eligible candidates using completed regular-session bars, recent relative volume, price versus volume-weighted average price (VWAP), emerging breakouts or recoveries, and timestamped news. Reuse trading/agents/shadow.py metrics where appropriate. Bound requests through trading/market_data/alpaca.py. Treat unavailable or early data as unknown. Do not use future bars or news. Record why a stock entered the list.
3. Preserve contiguous history for retained symbols. Clear stale history on removal and warm up returning names in trading/agents/scanner.py. Technical signals need 16 samples and leadership needs 60. Avoid displacing candidates before they can qualify.
4. Save watchlist revisions with actual activation times and fractional eligibility in trading/storage/watchlists.py. Update trading/storage/strategy_comparison.py and reports.py so each replay minute uses the list known then. Never apply the closing list to the morning. Show rotation and data coverage in the daily report and update the worker selection label.

## Verification

Add tests for rotation, stale data and failures, restart, retained holdings, warm-up, no lookahead, and comparison accuracy. Mock market calls in tests/test_rehearsal.py. Run the following from the project root.

```sh
.venv/bin/python -m unittest -q
git diff --check
```

The previous suite had 74 tests. Optional local integration uses TEST_OLLAMA=1. Historical .local/replay-202612DD files cover only the original shortlist for intraday quotes. A fair P0 comparison needs point-in-time data for the broader universe. Keep new runs isolated from .local/trial. No P0 performance results exist. Portfolio A's earlier loss reduction mainly coincided with lower exposure. See FUTURE_PLAN.md for figures.

Defer a 100-stock list, afternoon allocation changes, more portfolios and longer validation until P0 is working. Do not add agents for this change.
