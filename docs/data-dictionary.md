# Data dictionary

All three CSVs are hand-built synthetic fixtures for fictional Northline Steel. They use explicit USD, metric tonnes and calendar dates. Identifiers are fictional. Headers must match the bundled files. A file can use UTF-8 with or without a BOM. Financial fields accept two fractional digits and tonnes accept three.

| File / grain | Fields | Meaning |
|---|---|---|
| `operations.csv` / family × Budget or Actual × month | `row_id`, `period`, `basis`, `product`, `tonnes` | A unique shipment aggregate for HRC (hot-rolled coil) or CRC (cold-rolled coil). `period` is YYYY-MM. Each family has one row per basis. |
| `operations.csv` | `net_price_usd_t`, `material_usd_t`, `energy_usd_t`, `conversion_usd_t` | Net realized price after commercial deductions, unit material cost, unit energy cost and other variable conversion cost per metric tonne. |
| `treasury.csv` / one setup row | `row_id`, `period`, `currency`, `budget_fixed_usd`, `actual_fixed_usd` | Monthly fixed operating costs and finance period. Currency is USD for this version. |
| `treasury.csv` | `opening_cash_usd`, `opening_ar_usd`, `cash_floor_usd` | Opening cash, opening trade receivables and the default end-of-day liquidity floor. |
| `treasury.csv` | `order_id`, `order_product`, `delivery_date`, `order_tonnes`, `order_price_usd_t`, `order_cost_usd_t`, `cash_discount_pct`, `credit_days` | Incremental order, in-month delivery, full net credit price, incremental variable cash cost, discounted cash terms and calendar days from delivery to assumed credit collection. |
| `ledger.csv` / posting | `row_id`, `date`, `category`, `amount_usd` | A dated positive cash posting for the Actual baseline. Category determines cash direction. |

**Receipts** are `cash_sales`, `prior_ar_collection`, and `current_ar_collection`. Two receivable cohorts are opening receivables and credit sales in the reporting month. Prior collections cannot exceed opening AR, and cash sales plus current collections cannot exceed Actual revenue. For the demo, Actual current credit billed = Actual net revenue − cash sales.

**Payments** are `material_payment`, `energy_payment`, `payroll_payment`, and `other_payment`. Scenario-only order payments and receipts come from the order terms.

Source IDs are unique across the snapshot, including the order ID. Dates must fall in the statement month. Duplicate imports keep the same digest. The presentation rounds margin percentages for display. Monetary exports retain cents and use decimal strings.
