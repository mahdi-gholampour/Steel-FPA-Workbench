"""One-month steel mill P&L, driver attribution and credit policy evaluation."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

from ._vendor.openvariance.attribution import Bridge, build_bridge
from ._vendor.openvariance.money import CENT, round_half_up, round_money

ZERO = Decimal(0)
PRODUCTS = {"HRC": "Hot-rolled coil", "CRC": "Cold-rolled coil"}
COST_FIELDS = ("material", "energy", "conversion")
RECEIPTS = ("cash_sales", "prior_ar_collection", "current_ar_collection")
PAYMENTS = ("material_payment", "energy_payment", "payroll_payment", "other_payment")
POLICY_LABELS = {
    "cash": "Pay on delivery",
    "credit": "Open credit",
    "defer": "Defer order",
}
GROUPS = {
    "Volume": ["volume"],
    "Product mix": ["mix"],
    "Net selling price": ["price"],
    "Material rate": ["material"],
    "Energy rate": ["energy"],
    "Conversion rate": ["conversion"],
    "Fixed operating cost": ["fixed"],
}


def total(values):
    return sum(values, ZERO)


@dataclass(frozen=True)
class Operation:
    row_id: str
    basis: str
    product: str
    tonnes: Decimal
    net_price: Decimal
    material: Decimal
    energy: Decimal
    conversion: Decimal

    @property
    def revenue(self):
        return round_money(self.tonnes * self.net_price)

    def cost(self, field):
        return round_money(self.tonnes * getattr(self, field))


@dataclass(frozen=True)
class Assumptions:
    price: Decimal
    cost: Decimal
    discount: Decimal
    credit_days: int
    floor: Decimal


@dataclass(frozen=True)
class Treasury:
    row_id: str
    period: str
    budget_fixed: Decimal
    actual_fixed: Decimal
    opening_cash: Decimal
    opening_ar: Decimal
    order_id: str
    product: str
    delivery: date
    tonnes: Decimal
    defaults: Assumptions

    @property
    def start(self):
        return date.fromisoformat(self.period + "-01")

    @property
    def end(self):
        return self.start.replace(day=monthrange(self.start.year, self.start.month)[1])


@dataclass(frozen=True)
class CashEvent:
    row_id: str
    day: date
    category: str
    amount: Decimal

    @property
    def is_receipt(self):
        return self.category in (*RECEIPTS, "order_collection")


@dataclass(frozen=True)
class Dataset:
    operations: tuple[Operation, ...]
    treasury: Treasury
    ledger: tuple[CashEvent, ...]


@dataclass(frozen=True)
class Statement:
    tonnes: Decimal
    revenue: Decimal
    material: Decimal
    energy: Decimal
    conversion: Decimal
    fixed: Decimal

    @property
    def variable(self):
        return self.material + self.energy + self.conversion

    @property
    def contribution(self):
        return self.revenue - self.variable

    @property
    def profit(self):
        return self.contribution - self.fixed

    @property
    def margin(self):
        return 100 * self.profit / self.revenue if self.revenue else None


@dataclass(frozen=True)
class CashPoint:
    day: date
    receipts: Decimal
    payments: Decimal
    balance: Decimal
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Policy:
    key: str
    invoice: Decimal
    cost: Decimal
    collection: date | None
    operating_profit: Decimal
    collected_ar: Decimal
    new_credit: Decimal
    closing_ar: Decimal
    timeline: tuple[CashPoint, ...]
    floor: Decimal

    @property
    def trough(self):
        return min(self.timeline, key=lambda point: point.balance)

    @property
    def closing_cash(self):
        return self.timeline[-1].balance

    @property
    def headroom(self):
        return self.trough.balance - self.floor

    @property
    def shortfall(self):
        return max(ZERO, -self.headroom)

    @property
    def passes(self):
        return self.headroom >= 0

    @property
    def contribution(self):
        return self.invoice - self.cost


@dataclass(frozen=True)
class Assessment:
    budget: Statement
    actual: Statement
    bridges: dict[str, Bridge]
    baseline: Policy
    policies: dict[str, Policy]

    @property
    def recommendation(self):
        feasible = [
            p for p in self.policies.values() if p.passes and p.contribution > 0
        ]
        if not feasible:
            return self.baseline
        return max(feasible, key=lambda p: (p.operating_profit, p.headroom))


def statement(rows, fixed):
    costs = [total(row.cost(field) for row in rows) for field in COST_FIELDS]
    return Statement(
        total(row.tonnes for row in rows),
        total(row.revenue for row in rows),
        *costs,
        fixed,
    )


def bridge_inputs(rows, fixed):
    tonnes = total(row.tonnes for row in rows)
    # Product shares need a neutral value for a period with no shipments.
    mix = {
        row.product: Fraction(row.tonnes) / Fraction(tonnes) if tonnes else Fraction(0)
        for row in rows
    }
    return {
        "volume": Fraction(tonnes),
        "mix": mix,
        "price": {row.product: Fraction(row.net_price) for row in rows},
        **{
            field: {row.product: Fraction(getattr(row, field)) for row in rows}
            for field in COST_FIELDS
        },
        "fixed": Fraction(fixed),
    }


def driver_metric(parts, key):
    # Round each family ledger posting to cents, matching the P&L.
    def extended(field):
        postings = []
        for product, share in parts["mix"].items():
            value = parts["volume"] * share * parts[field][product]
            postings.append(CENT * round_half_up(value / Fraction(CENT)))
        return total(postings)

    if key == "Revenue":
        return extended("price")
    variable = total(extended(field) for field in COST_FIELDS)
    if key == "Variable cost":
        return -variable
    return (
        extended("price")
        - variable
        - Decimal(parts["fixed"].numerator) / parts["fixed"].denominator
    )


def variance_bridges(budget, actual, treasury):
    base = bridge_inputs(budget, treasury.budget_fixed)
    observed = bridge_inputs(actual, treasury.actual_fixed)
    if not base["volume"]:
        base["mix"] = observed["mix"]
    if not observed["volume"]:
        observed["mix"] = base["mix"]
    groups_by_metric = {
        "Operating profit": tuple(GROUPS),
        "Revenue": ("Volume", "Product mix", "Net selling price"),
        "Variable cost": (
            "Volume",
            "Product mix",
            "Material rate",
            "Energy rate",
            "Conversion rate",
        ),
    }
    bridges = {}
    for key, names in groups_by_metric.items():
        bridges[key] = build_bridge(
            lambda parts, metric=key: driver_metric(parts, metric),
            base,
            observed,
            {name: GROUPS[name] for name in names},
            metric_label="Variable cost (favorable sign)"
            if key == "Variable cost"
            else key,
        )
    return bridges


def cash_timeline(treasury, events):
    by_day = {treasury.start: [], treasury.end: []}
    for event in events:
        by_day.setdefault(event.day, []).append(event)
    balance = treasury.opening_cash
    points = [
        CashPoint(
            treasury.start, ZERO, ZERO, balance, (treasury.row_id + " opening cash",)
        )
    ]
    for day, entries in sorted(by_day.items()):
        receipts = total(event.amount for event in entries if event.is_receipt)
        payments = total(event.amount for event in entries if not event.is_receipt)
        balance += receipts - payments
        if entries or day == treasury.end:
            points.append(
                CashPoint(
                    day,
                    receipts,
                    payments,
                    balance,
                    tuple(event.row_id for event in entries),
                )
            )
    return tuple(points)


def evaluate_policy(dataset, actual, assumptions, key):
    treasury = dataset.treasury
    ledger = list(dataset.ledger)
    receipts = {
        category: total(e.amount for e in ledger if e.category == category)
        for category in RECEIPTS
    }
    invoice, cost, new_credit = ZERO, ZERO, ZERO
    collection = None
    collected_ar = receipts["prior_ar_collection"] + receipts["current_ar_collection"]
    if key != "defer":
        cost = round_money(treasury.tonnes * assumptions.cost)
        is_credit = key == "credit"
        price_factor = Decimal(1) if is_credit else 1 - assumptions.discount / 100
        invoice = round_money(treasury.tonnes * assumptions.price * price_factor)
        collection = treasury.delivery + timedelta(
            days=assumptions.credit_days if is_credit else 0
        )
        ledger.append(
            CashEvent(
                treasury.order_id + " cost", treasury.delivery, "order_cost", cost
            )
        )
        if is_credit:
            new_credit = invoice
        if collection <= treasury.end:
            ledger.append(
                CashEvent(
                    treasury.order_id + " receipt",
                    collection,
                    "order_collection",
                    invoice,
                )
            )
            if is_credit:
                collected_ar += invoice
    current_credit = actual.revenue - receipts["cash_sales"]
    closing_ar = treasury.opening_ar + current_credit + new_credit - collected_ar
    return Policy(
        key,
        invoice,
        cost,
        collection,
        actual.profit + invoice - cost,
        collected_ar,
        current_credit + new_credit,
        closing_ar,
        cash_timeline(treasury, ledger),
        assumptions.floor,
    )


def assess(dataset, assumptions):
    budget_rows = tuple(row for row in dataset.operations if row.basis == "Budget")
    actual_rows = tuple(row for row in dataset.operations if row.basis == "Actual")
    budget = statement(budget_rows, dataset.treasury.budget_fixed)
    actual = statement(actual_rows, dataset.treasury.actual_fixed)
    bridges = variance_bridges(budget_rows, actual_rows, dataset.treasury)
    expected = {
        "Operating profit": (budget.profit, actual.profit),
        "Revenue": (budget.revenue, actual.revenue),
        "Variable cost": (-budget.variable, -actual.variable),
    }
    if any(
        not bridge.reconciles or (bridge.start, bridge.end) != expected[key]
        for key, bridge in bridges.items()
    ):
        raise ArithmeticError("Variance bridges failed P&L reconciliation.")
    policies = {
        key: evaluate_policy(dataset, actual, assumptions, key)
        for key in ("cash", "credit")
    }
    return Assessment(
        budget,
        actual,
        bridges,
        evaluate_policy(dataset, actual, assumptions, "defer"),
        policies,
    )
