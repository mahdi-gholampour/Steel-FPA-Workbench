# Industrial FP&A Workbench

A local finance review desk for a fictional steel mill. Shipments are up, but the monthly margin is down. The next sales decision is whether to take a profitable 200-tonne cold-rolled coil order on credit without breaching the plant's cash floor.

**Scope** · May 2026 · hot-rolled and cold-rolled coil · synthetic USD data · one analyst

![Monthly close with the reconciled operating profit bridge](evidence/monthly-close.jpg)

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

| Default terms | Additional contribution | Pro forma operating profit | Lowest cash | Closing cash | Closing AR |
|---|---:|---:|---:|---:|---:|
| Defer order · reference | $0 | $48,620 | $210,000 | $310,000 | $1,017,600 |
| Pay on delivery · 8% discount | $27,200 | $75,820 | $237,200 | $337,200 | $1,017,600 |
| Open credit · 30 days | $40,000 | $88,620 | $90,000 | $190,000 | $1,177,600 |

At a $150,000 floor, open credit is $60,000 short. Use [the policy screenshot](evidence/sales-policies.jpg), [the worked reconciliation](docs/verification.md) and [the data dictionary](docs/data-dictionary.md) to reproduce the case.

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

Two modules from [OpenVariance 0.1.0 at the pinned revision](https://github.com/wavebyrd/openvariance/tree/5949a29eae39db1823c49818b8195f4d48111b0e) supply the Shapley and rounding engine. The steel data mapping, operating model, treasury logic, order policy, journal and interface were developed for this workbench. Mohammad Mahdi Gholampour set the project scope and independently reviewed the initial GitHub delivery. [Licenses, contributors and upstream verification](docs/provenance.md).
