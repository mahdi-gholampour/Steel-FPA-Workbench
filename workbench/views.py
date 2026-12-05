"""HTML for the review desk, cash decision and evidence trail."""

from dataclasses import asdict
from decimal import Decimal
from html import escape
from urllib.parse import urlencode

from .domain import POLICY_LABELS, PRODUCTS


def safe(value):
    return escape(str(value), quote=True)


def money(amount, *, signed=False):
    sign = "−" if amount < 0 else "+" if signed and amount > 0 else ""
    decimals = 2 if amount % 1 else 0
    return f"{sign}${abs(amount):,.{decimals}f}"


def tonnes(amount):
    return f"{amount:,f}".rstrip("0").rstrip(".") if amount % 1 else f"{amount:,.0f}"


def day(value):
    return f"{value:%b} {value.day}" if value else "—"


def link(path, key, **params):
    return safe(path + "?" + urlencode({"dataset": key, **params}))


def page(title, content):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe(title)} · Industrial FP&amp;A Workbench</title>
<link rel="stylesheet" href="/style.css"><script src="/chart.js" defer></script>
<script src="/decision.js" defer></script></head>
<body>{content}</body></html>"""


def table(headers, rows, caption, *, css=""):
    headings = "".join(f'<th scope="col">{safe(header)}</th>' for header in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>" for row in rows
    )
    return (
        f'<div class="table-wrap"><table class="{css}"><caption class="sr">{safe(caption)}</caption>'
        f"<thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def management_summary(result, treasury):
    budget, actual = result.budget, result.actual
    volume = actual.tonnes - budget.tonnes
    profit = actual.profit - budget.profit
    margins = actual.margin, budget.margin
    margin_label = f"{margins[0]:.1f}%" if margins[0] is not None else "—"
    margin_delta = (
        f"{margins[0] - margins[1]:+.2f} pp vs plan"
        if None not in margins
        else "Margin undefined at zero revenue"
    )
    bridge = result.bridges["Operating profit"]
    losses = sorted(
        (step for step in bridge.steps if step.amount < 0), key=lambda s: s.amount
    )[:2]
    drivers = "; ".join(
        f"{step.label.lower()} {money(step.amount, signed=True)}" for step in losses
    )
    if volume > 0 and None not in margins and margins[0] < margins[1]:
        headline = "Shipments rose. Margin fell."
    elif profit < 0:
        headline = "Operating profit missed plan."
    else:
        headline = "Operating performance against plan."
    description = (
        f"Largest unfavorable drivers: {drivers}."
        if drivers
        else "Review the operating profit bridge for the movement against plan."
    )
    recommendation = result.recommendation
    credit = result.policies["credit"]
    summary = (
        f"Open credit breaches the floor by {money(credit.shortfall)} on {day(credit.trough.day)}."
        if credit.shortfall
        else f"Open credit clears the floor with {money(credit.headroom)} of headroom."
    )
    pills = (
        (
            "Shipped volume",
            f"{tonnes(actual.tonnes)} t",
            f"{volume:+,.3f}".rstrip("0").rstrip(".") + " t vs plan",
        ),
        (
            "Net revenue",
            money(actual.revenue),
            money(actual.revenue - budget.revenue, signed=True) + " vs plan",
        ),
        ("Operating margin", margin_label, margin_delta),
        (
            "Operating profit",
            money(actual.profit),
            money(profit, signed=True) + " vs plan",
        ),
    )
    cards = "".join(
        f'<div class="metric"><span>{label}</span><strong>{value}</strong><small>{delta}</small></div>'
        for label, value, delta in pills
    )
    return f"""<section id="close" class="intro">
<div><p class="eyebrow">Month-end performance</p><h1>{headline}</h1><p class="lead">{description}</p></div>
<aside class="recommend"><span>Order {safe(treasury.order_id)} · Recommended policy</span>
<strong>{POLICY_LABELS[recommendation.key]}</strong><p>{summary}</p>
<a href="#decision">Review the order <span aria-hidden="true">→</span></a></aside></section>
<div class="metrics" aria-label="Actual financial metrics">{cards}</div>"""


def bridge_panel(result, key, assumptions):
    bridge = result.bridges["Operating profit"]
    largest = max((abs(step.amount) for step in bridge.steps), default=Decimal(1))
    bars = "".join(
        f'<li><span>{safe(step.label)}</span><div class="bar" aria-hidden="true">'
        f'<i class="{"up" if step.amount > 0 else "down"}" style="--width:{abs(step.amount) / largest * 100:.3f}%"></i>'
        f"</div><strong>{money(step.amount, signed=True)}</strong></li>"
        for step in bridge.ranked()
    )
    if not bars:
        bars = "<li>No driver movement this period.</li>"
    extra = ""
    for name in ("Revenue", "Variable cost"):
        item = result.bridges[name]
        extra += f"<details><summary>{name} bridge <span>{money(item.change, signed=True)}</span></summary>"
        extra += table(
            ("Driver", "Favorable impact"),
            [
                (safe(step.label), money(step.amount, signed=True))
                for step in item.steps
            ],
            name + " driver bridge",
        )
        extra += f"<p>Budget {money(item.start)} · Actual {money(item.end)} · Residual {money(item.residual)}</p></details>"
    return f"""<section class="panel" aria-labelledby="profit-bridge">
<div class="panel-head"><div><p class="eyebrow">Variance analysis</p><h2 id="profit-bridge">Operating profit bridge</h2></div>
<span class="tag">Reconciled</span></div>
<div class="bridge-total"><span>Budget <b>{money(bridge.start)}</b></span><i aria-hidden="true">→</i>
<span>Actual <b>{money(bridge.end)}</b></span><strong>{money(bridge.change, signed=True)}</strong></div>
<ul class="drivers">{bars}</ul>
<div class="panel-note">Favorable impact in USD · Shapley attribution · Residual {money(bridge.residual)}
<a href="{link("/export", key, **asdict(assumptions))}">Download calculations</a></div>
{extra}</section>"""


def pnl_panel(result):
    fields = (
        ("Net revenue", "revenue"),
        ("Material", "material"),
        ("Energy", "energy"),
        ("Conversion", "conversion"),
        ("Contribution", "contribution"),
        ("Fixed opex", "fixed"),
        ("Operating profit", "profit"),
    )
    pnl = [
        (
            label,
            money(getattr(result.budget, field)),
            money(getattr(result.actual, field)),
        )
        for label, field in fields
    ]
    return f"""<section class="panel profit" aria-labelledby="pnl">
<div class="panel-head"><div><p class="eyebrow">Income statement · USD</p><h2 id="pnl">Budget vs actual</h2></div></div>
{table(("Line item", "Budget", "Actual"), pnl, "Budget and actual income statement", css="income")}
<a class="subtle-link" href="#sources">View shipment and cost inputs <span aria-hidden="true">→</span></a></section>"""


def assumptions_inputs(assumptions):
    fields = (
        ("price", "Credit price / t", "USD"),
        ("cost", "Order cash cost / t", "USD"),
        ("discount", "Pay-on-delivery discount", "%"),
        ("credit_days", "Credit term", "days"),
        ("floor", "Minimum cash", "USD"),
    )
    return "".join(
        f'<label>{label}<span class="input-wrap"><input type="number" form="decision-form" required name="{name}" '
        f'min="0" max="{90 if name == "credit_days" else 100 if name == "discount" else 1000000000}" '
        f'step="{1 if name == "credit_days" else "0.01"}" value="{safe(getattr(assumptions, name))}">'
        f'<span aria-hidden="true">{unit}</span></span></label>'
        for name, label, unit in fields
    )


def scenario_cards(result, treasury):
    output = ""
    for policy in result.policies.values():
        status = "Floor breached" if not policy.passes else "Floor cleared"
        delta = (
            f"{money(policy.shortfall)} short"
            if not policy.passes
            else f"{money(policy.headroom)} headroom"
        )
        output += f"""<article class="policy {"breach" if not policy.passes else "passing"}" data-policy="{policy.key}">
<div class="policy-top"><h3>{POLICY_LABELS[policy.key]}</h3><span class="tag">{status}</span></div>
<div class="policy-main"><span>Lowest cash · {day(policy.trough.day)}</span><strong>{money(policy.trough.balance)}</strong>
<small>{delta} against {money(policy.floor)} floor</small></div>
<dl><div><dt>Order contribution</dt><dd>{money(policy.contribution, signed=True)}</dd></div>
<div><dt>Pro forma operating profit</dt><dd>{money(policy.operating_profit)}</dd></div>
<div><dt>Cash at close</dt><dd>{money(policy.closing_cash)}</dd></div>
<div><dt>Closing receivables</dt><dd>{money(policy.closing_ar)}</dd></div>
<div><dt>Order collection</dt><dd>{day(policy.collection)}{" · after close" if policy.collection > treasury.end else ""}</dd></div></dl></article>"""
    return output


def journal_panel(key, result, token, nonce, evaluation, history):
    options = []
    for choice, label in POLICY_LABELS.items():
        p = result.policies.get(choice)
        disabled = p is not None and (not p.passes or p.contribution <= 0)
        selected = result.recommendation.key == choice
        options.append(
            f'<option value="{choice}" {"disabled" if disabled else ""} {"selected" if selected else ""}>'
            f"{label}{' (floor breach or nonpositive contribution)' if disabled else ''}</option>"
        )
    rows = [
        (
            f'<a href="{link("/record", key, id=entry)}">#{entry}</a>',
            safe(stamp[:16].replace("T", " ") + " UTC"),
            safe(POLICY_LABELS[choice]),
            safe(reviewer),
            safe(reason),
        )
        for entry, stamp, choice, reviewer, reason in history
    ]
    history_html = (
        table(
            ("Record", "Time", "Policy", "Reviewer", "Rationale"),
            rows,
            "Recorded decisions",
        )
        if rows
        else '<p class="muted">No decisions recorded for this dataset.</p>'
    )
    return f"""<section class="panel" id="journal"><div class="panel-head"><div><p class="eyebrow">Decision record</p>
<h2>Record the review</h2></div></div>
<form method="post" action="/decision" class="journal-form" id="decision-form">
<input type="hidden" name="dataset" value="{safe(key)}"><input type="hidden" name="token" value="{safe(token)}">
<input type="hidden" name="nonce" value="{safe(nonce)}"><input type="hidden" name="evaluation" value="{safe(evaluation)}">
<label>Policy<select name="choice">{"".join(options)}</select></label>
<label>Reviewed by<input name="reviewer" required maxlength="64" autocomplete="off"></label>
<label class="reason">Decision rationale<textarea name="reason" required minlength="12" maxlength="500" rows="2"></textarea></label>
<button type="submit" id="save-decision">Save decision</button></form>{history_html}</section>"""


def cash_panel(dataset, result, assumptions):
    tr = dataset.treasury
    policies = (result.baseline, *result.policies.values())
    cash_rows = []
    cash_balances = {}
    for p in policies:
        cash_rows.extend(
            (
                POLICY_LABELS[p.key],
                day(point.day),
                money(point.receipts),
                money(point.payments),
                money(point.balance),
                safe(", ".join(point.sources)) or "—",
            )
            for point in p.timeline
        )
        cash_balances[p.key] = "|".join(
            f"{(point.day - tr.start).days},{point.balance}" for point in p.timeline
        )
    ar_rows = [
        (
            POLICY_LABELS[p.key],
            money(tr.opening_ar),
            money(p.new_credit),
            money(p.collected_ar),
            money(p.closing_ar),
        )
        for p in policies
    ]
    return f"""<section class="panel" id="cash"><div class="panel-head"><div><p class="eyebrow">Treasury · USD</p>
<h2>Cash through the month</h2></div><span class="tag">Daily close</span></div>
<div class="chart-key"><span class="cash-key">Pay on delivery</span><span class="credit-key">Open credit</span>
<span class="base-key">Defer order</span><span class="floor-key">Cash floor {money(assumptions.floor)}</span></div>
<canvas id="cash-chart" role="img" aria-label="Daily closing cash by sales policy. Exact values are in the cash ledger below."
data-days="{(tr.end - tr.start).days}" data-floor="{assumptions.floor}" data-cash="{cash_balances["cash"]}"
data-credit="{cash_balances["credit"]}" data-defer="{cash_balances["defer"]}"></canvas>
<details><summary>Cash ledger and source IDs</summary>{table(("Policy", "Day", "Receipts", "Payments", "Balance", "Source"), cash_rows, "Closing cash by policy and day")}</details>
<details><summary>Accounts receivable roll-forward</summary>{table(("Policy", "Opening", "Credit billed", "AR collections", "Closing"), ar_rows, "Receivables roll-forward")}
<p>Opening receivables + credit billed − AR collections = closing receivables. Cash sales already received are excluded from AR.</p></details></section>"""


def sources_panel(dataset, key, ids, assumptions):
    source_links = "".join(
        f'<a href="{link("/source", key, name=name)}">{name}.csv</a>'
        for name in ("operations", "treasury", "ledger")
    )
    choices = "".join(
        f'<option value="{digest}" {"selected" if key == digest else ""}>{digest[:12]}</option>'
        for digest in ids
    )
    rows = [
        (
            safe(row.row_id),
            safe(row.basis),
            safe(PRODUCTS[row.product]),
            tonnes(row.tonnes),
            money(row.net_price),
            money(row.material),
            money(row.energy),
            money(row.conversion),
        )
        for row in dataset.operations
    ]
    return f"""<section class="panel sources" id="sources"><div class="panel-head"><div><p class="eyebrow">Input lineage</p>
<h2>Source records</h2></div><span class="tag">Synthetic dataset</span></div>
<p class="muted">Snapshot <code>{safe(key[:12])}</code> · Operations, treasury and cash ledger · SHA-256 in the calculation export</p>
{table(("Row", "Basis", "Family", "Tonnes", "Net USD/t", "Material/t", "Energy/t", "Conversion/t"), rows, "Shipment source records")}
<div class="source-links">{source_links}<a href="{link("/export", key, **asdict(assumptions))}">Calculation JSON</a></div>
<form class="variants" method="get" action="/#sources"><label>Imported snapshot <select name="dataset">{choices}</select></label>
<button class="secondary">Load snapshot</button></form>
<p class="muted">To validate and load a new set of files, run <code>python -m workbench import PATH</code>.</p></section>"""


def dashboard(
    dataset, result, assumptions, key, ids, token, nonce, evaluation, history,
    saved=None, reused=False,
):
    tr = dataset.treasury
    nav = f"""<aside class="rail"><a class="brand" href="{link("/", key)}"><i aria-hidden="true"></i><span>Industrial FP&amp;A<small>Workbench</small></span></a>
<nav aria-label="Workbench"><a href="#close">Monthly close</a><a href="#decision">Sales policy</a>
<a href="#cash">Treasury</a><a href="#journal">Decision log</a><a href="#sources">Source records</a></nav>
<div class="rail-bottom"><span>Northline Steel</span><small>Fictional plant · Local demo</small></div></aside>"""
    status = "was already recorded." if reused else "saved."
    banner = (
        f'<p class="notice" role="status">Decision <a href="{link("/record", key, id=saved)}">#{saved}</a> {status}</p>'
        if saved
        else ""
    )
    return page(
        "Monthly close",
        f"""{nav}<main id="main">
<header class="topbar"><span>Northline Steel <i>/</i> Finance review</span><div><span class="tag">Synthetic data</span>
<span>{tr.start:%B %Y}</span></div></header>
<div class="workspace">{management_summary(result, tr)}
<div class="close-grid">{bridge_panel(result, key, assumptions)}{pnl_panel(result)}</div>
<section class="order" id="decision"><div class="section-head"><div><p class="eyebrow">Sales policy review</p>
<h2>Can we take {safe(tr.order_id)}?</h2></div><p>{tonnes(tr.tonnes)} t · {PRODUCTS[tr.product]} · Delivery {day(tr.delivery)}</p></div>
<div class="scenario-grid">{scenario_cards(result, tr)}</div>
<div class="panel assumptions"><div class="panel-head"><h3>Test the order terms</h3>
<a href="{link("/", key)}#decision">Reset to imported terms</a></div>
<div class="assumptions-fields">{assumptions_inputs(assumptions)}</div>
<p id="assumptions-warning" role="status" hidden>Order terms changed. Recalculate policies before saving.</p>
<button type="submit" form="decision-form" formaction="/recalculate" formnovalidate>Recalculate policies</button></div></section>
{cash_panel(dataset, result, assumptions)}
<div id="saved-status">{banner}</div>{journal_panel(key, result, token, nonce, evaluation, history)}{sources_panel(dataset, key, ids, assumptions)}
<footer>Industrial FP&amp;A Workbench · Local portfolio demonstration · No plant or customer data</footer></div></main>""",
    )


def error_page(message):
    return page(
        "Check the input",
        f"""<main class="error"><section class="panel"><h1>Check the input</h1>
<p>{safe(message)}</p><a href="/">Return to the workbench</a></section></main>""",
    )


def calculation_export(dataset, result, assumptions, key):
    tr = dataset.treasury
    return {
        "dataset_sha256": key,
        "data_classification": "Synthetic portfolio demo",
        "period": tr.period,
        "currency": "USD",
        "assumptions": asdict(assumptions),
        "statements": {
            name: {
                **asdict(statement),
                "variable_cost": statement.variable,
                "contribution": statement.contribution,
                "operating_profit": statement.profit,
                "operating_margin_pct": statement.margin,
            }
            for name, statement in (
                ("budget", result.budget),
                ("actual", result.actual),
            )
        },
        "bridges": {name: bridge.to_dict() for name, bridge in result.bridges.items()},
        "source_row_ids": {
            "operations": [row.row_id for row in dataset.operations],
            "treasury": tr.row_id,
            "ledger": [e.row_id for e in dataset.ledger],
        },
        "policies": {
            p.key: {
                **asdict(p),
                "passes": p.passes,
                "headroom": p.headroom,
                "incremental_contribution": p.contribution,
                "minimum_closing_cash": p.trough.balance,
            }
            for p in (result.baseline, *result.policies.values())
        },
        "recommendation": result.recommendation.key,
    }
