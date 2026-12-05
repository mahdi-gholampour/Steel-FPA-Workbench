# Architecture and policy model

The app is one loopback process with a SQLite database. `storage.py` validates and hashes the CSV bytes, `domain.py` calculates the P&L, driver bridges and cash policies, `server.py` handles local requests, and `views.py` renders the results. The only copied implementation is in `workbench/_vendor/openvariance/`.

| Path | Responsibility |
|---|---|
| `python -m workbench import <directory>` | Validate period, currency, product grain, IDs, numeric precision, cash dates and receivable totals. Save the original CSV bytes atomically. |
| `GET /` | Read a snapshot, apply requested assumptions and render derived results. |
| `GET /source`, `/export` | Download original CSV or calculation JSON with full dataset digest, assumptions, source IDs, P&L, exact bridge amounts and all daily cash movements. |
| `POST /recalculate` | Redirect to the dashboard with the submitted financial assumptions. Reviewer and rationale stay out of the redirect URL. |
| `POST /decision` | Match the submitted assumptions to the evaluated dataset and form, then re-evaluate contribution and cash rules before saving. An identical decision returns the existing record ID across forms. |
| `GET /record` | Return the immutable journal entry with model version, digest and evaluated terms. |

## Financial mechanics

The operating model uses shipped metric tonnes. For each family, shipped tonnes multiplied by net price gives revenue. Shipped tonnes multiplied by each cost rate gives material, energy and conversion cost. Each source posting rounds to cents. Contribution is net revenue less these variable costs. Operating profit subtracts fixed operating cost. Operating margin divides operating profit by revenue and is undefined when revenue is zero.

OpenVariance computes three Shapley bridges for revenue, variable cost and operating profit. Driver groups replace total tonnes, family shares, family prices, the three sets of unit costs, and fixed operating costs. Inputs use exact ratios and cent-rounded postings. Cost impacts use a favorable convention so higher costs contribute negatively. The app checks each bridge against both P&L endpoints and requires zero residual. When shipments are zero on one side, the other side's mix serves as the neutral mix for attribution.

The operating P&L is accrued when the order is delivered. The cash model starts with opening cash, nets daily receipts and payments, and finds the lowest balance through month-end. The order's variable cash cost is paid on delivery. The cash policy applies a discount and collects on delivery. Credit collects at the assumed due date at full price. If that date falls beyond the observed month, the amount remains in closing receivables. An end-of-day balance equal to the floor passes.

The recommendation maximizes provisional operating profit among order policies with positive incremental contribution and a passing floor, using headroom to break a tie. If neither candidate qualifies, the recommendation is defer. Deferral retains the base cash profile and shows its headroom even if opening or baseline cash is already below the floor. Decisions are advisory and remain local.

## Traceability and boundaries

Each dataset digest hashes the three CSV files in fixed order with length prefixes. Each ledger point links to the contributing cash posting IDs. Order receipts and payments link to the order ID and the treasury row's imported terms, or to the exact scenario assumptions in the saved decision. The system keeps a reviewer-entered name and UTC timestamp for context.

An evaluation signature binds the dataset, form nonce and five normalized assumptions. The browser warns about unapplied edits, and the server rejects an unreviewed set of terms. Storage checks the dataset, model version, normalized terms, policy, reviewer and rationale inside a SQLite write transaction. Each submitted nonce remains bound to its successful record. The added retry table and lookup index leave existing journal rows intact.

The single-period model assumes deterministic collection, no default, available production capacity and the stated variable cost paid on delivery. The cash ledger is a separate timing view and can contain settlement of prior liabilities. The model omits intraday sequencing, financing, tax, inventory accounting and demand forecasts. Receivables reconcile at the cohort level. The local journal carries no authenticated signer identity. The HTTP server is intended for loopback use.
