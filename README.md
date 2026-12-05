# Steel FP&A Workbench

A finance review desk for a fictional steel mill. A finance analyst can reconcile the monthly profit movement and decide whether a 200-tonne cold-rolled coil order can clear the plant's daily cash floor under different payment terms.

[Monthly close image](docs/showcase/monthly-close.webp) · [Sales decision](#which-terms-clear-the-cash-floor) · [Calculation method and data](docs/verification.md)

**May 2026 · Synthetic USD data.** Shipments rose from **1,650 t to 1,920 t**. Operating profit fell from **$133,000 to $48,620**, a **$84,380 decline**. Under the original terms, the workbench recommends pay on delivery.

## Why did profit fall as shipments rose?

![Recorded Monthly Close UI showing higher shipment volume, lower operating profit and a reconciled price, mix and cost bridge](docs/showcase/monthly-close.webp)

Lower selling prices and higher energy rates outweigh the positive volume effect. The Shapley bridge reconciles to zero residual. [Calculation export](docs/showcase/calculations-30-days.json) · [Mobile capture](docs/showcase/monthly-close-mobile.webp).

## Which terms clear the cash floor?

**Original terms — 30 days.** `QUOTE-17` would contribute $40,000 on credit, but cash reaches **$90,000**, which is **$60,000 below the $150,000 floor** on May 22. Pay on delivery preserves a **$237,200** minimum with $27,200 contribution. The default recommendation is **pay on delivery**.

![Recorded Sales Policy UI comparing pay on delivery at 237200 dollars and 30-day credit at 90000 dollars against the cash floor](docs/showcase/policy-30-days.webp)

**Changed assumption — same-day collection.** Change only the credit term to 0 days and recalculate. Minimum cash under credit becomes **$250,000**, the floor clears and the recommendation changes to **open credit**.

![Actual recalculation showing a zero-day credit term and a 250000 dollar cash minimum for open credit](docs/showcase/policy-same-day.webp)

*The change was captured on public commit `381fd6d` with the same three checked-in CSVs. [Original terms on mobile](docs/showcase/policy-30-days-mobile.webp) · [Same-day on mobile](docs/showcase/policy-same-day-mobile.webp) · [Run and dataset hashes](docs/showcase/execution.json) · [Same-day calculation JSON](docs/showcase/calculations-same-day.json) · [Recorded decision example](evidence/decision-record.jpg).*

### Three policies under the original assumptions

| Default terms | Additional contribution | Pro forma operating profit | Lowest cash | Closing cash | Closing AR |
|---|---:|---:|---:|---:|---:|
| Defer order · reference | $0 | $48,620 | $210,000 | $310,000 | $1,017,600 |
| Pay on delivery · 8% discount | $27,200 | $75,820 | $237,200 | $337,200 | $1,017,600 |
| Open credit · 30 days | $40,000 | $88,620 | $90,000 | $190,000 | $1,177,600 |

The open-credit case finishes above the floor but dips below it during the month. See [the data dictionary](docs/data-dictionary.md), [the source CSVs](data/) and [the worked reconciliation](docs/verification.md) for the calculation path. The historical [monthly close](evidence/monthly-close.jpg), [sales policy](evidence/sales-policies.jpg) and [saved decision](evidence/decision-record.jpg) remain separate evidence.

This AI-assisted product is part of Mohammad Mahdi Gholampour’s portfolio. He supplied the portfolio strategy and delivery constraints. Work/Codex performed the browser runs and export comparison documented here. See [provenance and credits](docs/provenance.md) for the OpenVariance components and workbench implementation.

## Run the demo

From a fresh checkout, use Python 3.10 or later with the standard `sqlite3` module. The app needs no package install or network connection.

```bash
python3 -m workbench serve
```

Open [the local workbench](http://127.0.0.1:8765). On its first run it seeds `.local/fpa.sqlite3` from the three CSV files in [data](data/). Leave the terminal running while you use the workbench, then press Ctrl+C to stop it.

1. In **Monthly close**, review the volume increase of 270 t, the operating profit decline of $84,380, and the reconciled price, mix and cost effects.
2. In **Sales policy**, compare the two terms for `QUOTE-17`. The open-credit case ends the month above the floor but breaches it on May 22. In **Treasury**, open the daily cash ledger and the receivables roll-forward.
3. Change **Credit term** from 30 to 0 days and recalculate. Same-day collection lifts the lowest cash balance to $250,000 and changes the recommendation to open credit. Reset the assumptions to return to the original case.
4. Save **Pay on delivery** with a reviewer and rationale. Open the decision ID to inspect the assumptions, outcomes and input digest captured when it was saved. Download the source CSVs and calculation JSON from **Source records**.

## Import and verify

To add another synthetic data snapshot, pass a directory containing valid `operations.csv`, `treasury.csv` and `ledger.csv`.

```bash
python3 -m workbench import ./data
python3 -m unittest discover -s tests -v
```

The optional [browser walkthrough](docs/verification.md#reproduce-the-browser-walkthrough) uses a separate test environment.

Import validates all three files before storing them. Reimporting identical bytes reuses the same snapshot. Use `--db /path/to/file.sqlite3` **before** `import` or `serve` to choose another database.

## Implementation and credits

The workbench uses CSV, SQLite, a local Python HTTP server, browser-native HTML/CSS and Canvas. [Architecture](docs/architecture.md) covers the financial model, default policy rule and traceability. The due date is treated as the modeled collection date, with an end-of-day cash floor and a one-month horizon. Amounts represent a synthetic demonstration only.

Two modules from [OpenVariance 0.1.0 at the pinned revision](https://github.com/wavebyrd/openvariance/tree/5949a29eae39db1823c49818b8195f4d48111b0e) supply the Shapley and rounding engine. The steel data mapping, operating model, treasury logic, order policy, journal and interface were developed for this workbench. [Licenses, contributors and upstream verification](docs/provenance.md).
