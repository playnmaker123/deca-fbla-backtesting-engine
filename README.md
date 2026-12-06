# DECA/FBLA Backtesting Engine

A **strategy-neutral, explicit-order, short-account simulator** for SMG-style
research. You supply the orders and historical prices. The engine handles
execution checks, position accounting, fees, corporate actions, and account risk.

**No trading strategies are included.** There is no signal generation, security
selection, prediction, ranking, automatic sizing, or discretionary exit policy.
The engine does not decide what to trade, when to trade, or how much to trade.

The runtime uses only Python's standard library. No ChatGPT subscription, API
keys, trained model, market-data account, or cronjob is needed for the example.
The package never accesses an account or places real orders.

This is an independent student research project, not an official or certified
replica of SIFMA, DECA, or FBLA rules, execution, or accounting. Default account
parameters are research assumptions, not verified current competition rules.

## Why I made this

My team finished **145th out of 6,425 teams** in SMG—roughly the top 2.3%.
That is a team-reported competition result, not an independently verified
performance result for this standalone package.

I stopped actively trading for roughly the last two months. The scheduled
AI-assisted workflow was using so much of my ChatGPT allowance that I did not
have enough left for homework. At that point, keeping the trading workflow
running was not worth losing the usage I needed for school.

I think we might have had a shot at qualifying for ICDC if I had kept trading,
but that is a personal what-if—not something a backtest proves. Our placement
came from team decisions and a broader private research workflow, not a ranking
produced by this package. The team's trading strategies are not distributed here.

One takeaway is that the accounting engine should not need an always-running AI
assistant. This repository separates simulation from the private trading logic
so it can run locally without consuming ChatGPT usage.

## Contents

- [Scope](#scope)
- [Setup](#setup)
- [Run the example](#run-the-example)
- [Python API](#python-api)
- [Input format](#input-format)
- [Account configuration](#account-configuration)
- [Execution and accounting](#execution-and-accounting)
- [Output](#output)
- [Tests and development](#tests-and-development)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [Publication and licensing](#publication-and-licensing)

## Scope

Included:

- Explicit whole-share short sales and full or partial short covers.
- Day-only market/limit execution checks against supplied closing prices.
- Commissions, configurable short-sale fees, and cash interest.
- Position limits, buying power, maintenance margin, and margin-cure liquidation.
- Integer splits, short dividend obligations, and strict unknown-settlement handling.
- Orders, trades, equity curves, cash ledgers, and remaining positions.
- A local JSON CLI, fabricated example, and offline accounting tests.

Not included: strategies, market-data downloaders, trained models, stock screens,
parameter optimization, trading recommendations, live trading, or scheduling.
Mandatory margin liquidation is an account-risk rule, not a discretionary exit
recommendation. All other orders must be supplied explicitly by the caller.

FBLA offers [The Stock Market Game](https://www.fbla.org/stock-market-game/),
the SIFMA Foundation program also used by DECA. A shared platform does not
establish identical competition settings. No validated FBLA-specific rule preset
is included; check the rules for your own session.

## Setup

Requirements: Python **3.11+**, Git, and a terminal. Installation may download
the packaging build dependency. Once installed, the engine makes no network calls.

### Linux / macOS

```bash
git clone https://github.com/playnmaker123/deca-fbla-backtesting-engine.git
cd deca-fbla-backtesting-engine
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

### Windows PowerShell

```powershell
git clone https://github.com/playnmaker123/deca-fbla-backtesting-engine.git
cd deca-fbla-backtesting-engine
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
```

Choose a Python 3.11+ interpreter. Using the Windows environment's Python directly
avoids activation-policy changes. Optional activation:
`.\.venv\Scripts\Activate.ps1`.

No `.env` file is needed. Never place credentials or real account secrets in
scenario files or reports.

## Run the example

From the repository root with the environment active:

```bash
smg-backtest examples/synthetic.json --output report.json
```

Equivalent module command:

```bash
python -m deca_fbla_backtesting_engine examples/synthetic.json --output report.json
```

Windows without activation:

```powershell
.\.venv\Scripts\python.exe -m deca_fbla_backtesting_engine examples/synthetic.json --output report.json
```

The example is a fabricated accounting fixture, **not a trading strategy**.
Its input explicitly requests a sale of 100 `DEMO` shares at a supplied $10 close
and a cover at the following session's supplied $9 close. With $100,000 starting
equity, two $5 commissions, and interest disabled, ending equity is **$100,090**.
The program does not generate either instruction from the price movement.

Choose a new output name for each run: existing files are never overwritten.
Omit `--output` to print JSON to standard output. Exit status `0` means a valid
simulation; `2` means invalid simulation or input/output error. An invalid run
can still save a partial report explaining its failure—do not report it as valid
performance.

## Python API

```python
import json
from pathlib import Path
from deca_fbla_backtesting_engine import Rules, replay

scenario = json.loads(Path("examples/synthetic.json").read_text())
quotes = {(row["symbol"], row["date"]): row for row in scenario["quotes"]}
result = replay(
    scenario["orders"], quotes, scenario["sessions"],
    start=scenario["start"], end=scenario["end"],
    rules=Rules(**scenario.get("rules", {})),
)
assert result["summary"]["valid"]
assert result["summary"]["ending_equity"] == 100090
```

The comprehension assumes unique, uppercase quote keys. For CLI-equivalent
normalization and duplicate checks, call
`deca_fbla_backtesting_engine.cli.run_payload(scenario)` instead.

## Input format

Use [examples/synthetic.json](examples/synthetic.json) as a schema example.
Supply data you are entitled to use. No provider datasets or data redistribution
rights are supplied here.

### Scenario

| Field | Meaning |
| --- | --- |
| `start`, `end` | Inclusive report boundaries, `YYYY-MM-DD`. |
| `sessions` | Unique, sorted actual exchange-session dates. |
| `orders` | Explicit orders in the caller's desired processing order. |
| `quotes` | CLI list of symbol/date observations; API uses tuple-keyed mappings. |
| `rules` | Optional account-parameter overrides. |

The calendar is caller-supplied, not inferred from weekdays. Include holidays
and early closes correctly. There is no hardcoded trading time or project-specific
competition deadline. Orders must fall within the report window and session list.
Unknown scenario/order fields are rejected rather than interpreted as policies.

### Orders

| Field | Meaning |
| --- | --- |
| `order_id` | Unique, nonempty string. |
| `symbol`, `date` | Security and exchange-session date. |
| `action` | `SHORT_SELL` or `SHORT_COVER`. |
| `quantity` | Explicit positive integer; never automatically sized or resized. |
| `order_type` | `MARKET` (default) or `LIMIT`. |
| `limit_price` | Positive price required for a limit order. |
| `eligible` | Caller-verified eligibility assertion; new entries require `true` by default. |

Orders retain input order within each date. There is no ranking or selection
algorithm. Limit instructions expire that day if the supplied close does not
satisfy the limit; the engine never resubmits them automatically. Covers cannot
exceed the current position. Multiple simultaneous entry lots in the same symbol
are not supported; partial covers are supported.

`eligible` is trusted input, not a claim independently verified by this package.
Determine eligibility using the appropriate point-in-time competition data outside
this engine. It is not reconstructed from later prices or a current market cap.

### Quotes

| Field | Meaning |
| --- | --- |
| `symbol`, `date` | CLI identity; symbols normalize to uppercase without historical ticker aliases. |
| `close` | Positive, unadjusted modeled execution/valuation close. |
| `tradable` | Must be explicitly `true` for a fill. |
| `mark_valid` | Must be explicitly `true` for execution and open-position valuation. |
| `submission_session_open` | Optional boolean, default `true`; set `false` if submission is unavailable. |
| `split_ratio` | Optional new-shares/old-shares ratio, default `1`. |
| `dividend_per_share` | Optional nonnegative short dividend obligation, default `0`. |
| `sec_suspended` | Optional flag; an existing suspended position invalidates strict settlement. |

Do not mix adjusted and unadjusted prices or apply splits twice. A held position
needs a valid mark for every exchange session in the reporting period. A closed
market does not need a synthetic quote. The engine neither verifies provider
provenance nor invents executable prices during halts.

## Account configuration

These are configurable **research accounting assumptions**, not a strategy or
a certification of current official SMG rules:

| Parameter | Default |
| --- | --- |
| `initial_equity` | $100,000 |
| `buying_power_multiple` | 1.5 |
| `security_equity_fraction` | 0.30 maximum exposure per new position |
| `maintenance_fraction` | 0.30 of gross short exposure |
| `commission` | $5 per executed entry/cover |
| `short_sale_fee_per_million` | $0; configure explicitly for your experiment |
| `positive_cash_interest` / `negative_cash_interest` | 0.0075 / 0.07 annual rates |
| `margin_cure_days` | 7 calendar days |
| `minimum_entry_price` | $3 at modeled execution |
| `minimum_shares` | 10 |
| `require_eligibility` | `true` |

The position fraction is a capacity limit, **not an allocation instruction**.
The caller chooses quantity. A violating order is rejected, not scaled down.
Entry-price checks are distinct from the caller's eligibility assertion and may
need adjustment for a particular competition's interpretation.

```python
from deca_fbla_backtesting_engine import Rules

rules = Rules(initial_equity=100_000, commission=5)
```

## Execution and accounting

1. Apply splits and dividend obligations to existing positions.
2. Mark positions using supplied valid closes; invalidate unresolved marks or settlements.
3. If an existing maintenance breach remains after its cure period, attempt
   mandatory liquidation of all held positions at tradable closes. Unexecutable
   liquidations remain open; this is account-risk enforcement, not signal-based trading.
4. Process the caller's orders in their supplied order against that day's close.
5. Apply commissions, configured fees, and position/capacity checks.
6. Accrue interest across calendar days, posting accumulated interest on Saturdays.

This is an end-of-day order-stream simulator. A filled cover can free capacity
for a later supplied order on the same date. It does not simulate the intraday
order book, pre-close reservations, fill latency, or unfilled orders carried forward.
All discretionary instructions must be fixed by the caller; the engine does not
establish that the caller avoided look-ahead bias.

Short-sale proceeds are not treated as free buying power in this account model.
Partial covers allocate existing entry fees and dividend obligations proportionally.
Short losses are not capped at the original position value. Fractional split
entitlements and suspended-position settlement remain unresolved rather than
being settled using invented prices.

## Output

| Section | Meaning |
| --- | --- |
| `summary` | Validity, invalid reasons, equity, P&L, drawdown, margin calls, warnings, and rules. |
| `orders` | Caller orders and mandatory margin-liquidation records, with fill/rejection reasons. |
| `trades` | Full/partial covers and their allocated net P&L. |
| `equity_curve` | Daily equity, exposure, buying power, margin state, and accrued interest. |
| `cash_ledger` | Marks, commissions, fees, dividend obligations, and posted interest. |
| `open_positions` | Positions remaining at the report boundary. |

Inspect `summary.valid`, `invalid_reasons`, warnings, and open positions before
comparing results. Ending the report does not close a position. Invalid runs
set headline ending equity and P&L to `null`; last-computed values are diagnostic.
`official_replica_certified` is always `false`.

## Tests and development

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

Tests use fabricated symbols and prices, with no network access. They exercise
explicit-order processing, absence of generated discretionary trades, partial
covers, limits, fees, interest, splits, dividends, missing marks, margin, invalid
inputs, determinism, and CLI output protection.

CI is configured for Python 3.11–3.14 on Linux and Windows. Check Actions for
actual job results; macOS is not in that matrix.

```text
src/deca_fbla_backtesting_engine/
    simulation.py        # explicit-order account simulation
    cli.py               # local JSON wrapper
tests/                   # synthetic accounting and API tests
examples/synthetic.json  # fabricated order-stream fixture
PROVENANCE.md            # publication scope
```

## Limitations

- Short positions only; no long-side, options, bonds, or multi-currency execution.
- Closing-price proxies, not verified SMG fills; no borrow inventory, order book,
  spread/slippage, or intraday-touch model.
- No strategy, calendar downloader, security master, data provenance audit, or
  historical-universe reconstruction.
- No discretionary exits, automatic sizing, optimization, or performance forecasts.
- No imported account continuation state; simulations start from the supplied initial equity.
- One entry lot per symbol, whole-share quantities, strict unresolved settlement.
- Account rules are research assumptions and must be checked for the chosen session.
- Caller data and order creation can still contain look-ahead bias, survivorship
  bias, overfitting, and selection bias. This package cannot certify otherwise.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Command not found | Activate the environment or use its Python with `-m deca_fbla_backtesting_engine`. |
| Output exists | Choose a new name; overwriting is deliberately refused. |
| Unknown fields | Use the explicit-order schema, not a decision/policy packet. |
| No fills | Inspect eligibility, validity/tradability, quantity, limits, and capacity rejection reasons. |
| Invalid simulation | Read `invalid_reasons`; never report partial equity as valid performance. |
| Different results from SMG | Audit prices, account assumptions, calendars, and execution differences. |

## Publication and licensing

This public repository begins with clean history containing only the neutral
engine, documentation, synthetic fixture, and tests. The earlier extraction
and the original research project remain private. Private strategies, credentials,
datasets, trained models, old account records, and operational automation were
not imported. See [PROVENANCE.md](PROVENANCE.md).

No open-source license has been selected yet. Public visibility alone is not an
open-source license grant. A license choice remains a separate release decision.

This software is for education and research, not investment advice. Nothing here
guarantees returns, competition qualification, or official rule compliance.
