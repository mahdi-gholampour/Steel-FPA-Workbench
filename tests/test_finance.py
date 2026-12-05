import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from workbench._vendor.openvariance.attribution import build_bridge
from workbench.domain import assess
from workbench.storage import ValidationError, load_dataset, read_sources, scenario

FIXTURES = Path(__file__).resolve().parents[1] / "data"


class FinanceTests(unittest.TestCase):
    def setUp(self):
        self.sources = read_sources(FIXTURES)
        self.dataset = load_dataset(self.sources)
        self.assumptions = self.dataset.treasury.defaults

    def test_upstream_driver_example_checked_by_hand(self):
        result = build_bridge(
            lambda inputs: inputs["q"] * inputs["p"],
            {"q": Fraction(100), "p": Fraction(20)},
            {"q": Fraction(110), "p": Fraction(18)},
            {"Volume": ["q"], "Price": ["p"]},
            metric_label="Revenue",
        )
        self.assertEqual((result.start, result.end, result.residual), (2000, 1980, 0))
        self.assertEqual(
            {s.label: s.amount for s in result.steps}, {"Volume": 190, "Price": -210}
        )

    def test_month_close_matches_manual_pnl(self):
        result = assess(self.dataset, self.assumptions)
        for actual, expected in (
            (result.budget, (1650, 1189750, 738500, 84000, 92250, 275000, 133000)),
            (result.actual, (1920, 1302600, 871800, 120600, 113580, 196620, 48620)),
        ):
            self.assertEqual(
                (
                    actual.tonnes,
                    actual.revenue,
                    actual.material,
                    actual.energy,
                    actual.conversion,
                    actual.contribution,
                    actual.profit,
                ),
                expected,
            )
        self.assertEqual(
            result.actual.margin.quantize(Decimal("0.01")), Decimal("3.73")
        )
        self.assertEqual(
            result.budget.margin.quantize(Decimal("0.01")), Decimal("11.18")
        )

    def test_reconciled_driver_bridges_match_statement_changes(self):
        result = assess(self.dataset, self.assumptions)
        for name, delta in (
            ("Revenue", 112850),
            ("Variable cost", -191230),
            ("Operating profit", -84380),
        ):
            with self.subTest(name=name):
                bridge = result.bridges[name]
                self.assertEqual(bridge.change, delta)
                self.assertEqual(sum(step.amount for step in bridge.steps), delta)
                self.assertEqual(bridge.residual, 0)
        impacts = {
            step.label: step.amount for step in result.bridges["Operating profit"].steps
        }
        self.assertGreater(impacts["Volume"], 0)
        self.assertLess(impacts["Net selling price"], 0)
        self.assertEqual(impacts["Material rate"], -17850)

    def test_cash_order_passes_and_credit_order_breaches(self):
        result = assess(self.dataset, self.assumptions)
        expected = {
            "defer": (0, 48620, 210000, 310000, 1017600, 60000),
            "cash": (27200, 75820, 237200, 337200, 1017600, 87200),
            "credit": (40000, 88620, 90000, 190000, 1177600, -60000),
        }
        for policy in (result.baseline, *result.policies.values()):
            with self.subTest(key=policy.key):
                self.assertEqual(
                    (
                        policy.contribution,
                        policy.operating_profit,
                        policy.trough.balance,
                        policy.closing_cash,
                        policy.closing_ar,
                        policy.headroom,
                    ),
                    expected[policy.key],
                )
                self.assertEqual(policy.trough.day, date(2026, 5, 22))
        self.assertTrue(result.policies["cash"].passes)
        self.assertFalse(result.policies["credit"].passes)
        self.assertGreater(
            result.policies["credit"].closing_cash, self.assumptions.floor
        )
        self.assertEqual(result.policies["credit"].collection, date(2026, 6, 21))
        self.assertEqual(result.recommendation.key, "cash")

    def test_shorter_terms_bring_credit_collection_inside_month(self):
        terms = replace(self.assumptions, credit_days=0)
        result = assess(self.dataset, terms)
        credit = result.policies["credit"]
        self.assertEqual(credit.operating_profit, 88620)
        self.assertEqual(credit.trough.balance, 250000)
        self.assertEqual(credit.closing_cash, 350000)
        self.assertEqual(credit.closing_ar, 1017600)
        self.assertEqual(credit.collected_ar, 665000)
        self.assertEqual(result.recommendation.key, "credit")

    def test_month_end_receipt_counts_but_next_day_does_not(self):
        at_close = assess(
            self.dataset, replace(self.assumptions, credit_days=9)
        ).policies["credit"]
        after_close = assess(
            self.dataset, replace(self.assumptions, credit_days=10)
        ).policies["credit"]
        self.assertEqual(at_close.closing_cash - after_close.closing_cash, 160000)
        self.assertEqual(after_close.closing_ar - at_close.closing_ar, 160000)
        self.assertEqual(at_close.operating_profit, after_close.operating_profit)
        self.assertFalse(at_close.passes)

    def test_floor_equality_passes_and_more_than_both_options_defers(self):
        result = assess(self.dataset, replace(self.assumptions, floor=Decimal(90000)))
        self.assertTrue(result.policies["credit"].passes)
        self.assertEqual(result.recommendation.key, "credit")
        high_floor = assess(
            self.dataset, replace(self.assumptions, floor=Decimal(250000))
        )
        self.assertEqual(high_floor.recommendation.key, "defer")
        self.assertEqual(high_floor.baseline.shortfall, 40000)

    def test_cash_headroom_alone_does_not_make_loss_making_order_viable(self):
        result = assess(
            self.dataset, replace(self.assumptions, cost=Decimal(850), floor=Decimal(0))
        )
        self.assertTrue(result.policies["cash"].passes)
        self.assertEqual(result.recommendation.key, "defer")

    def test_opening_cash_is_in_the_threshold_window(self):
        tr = replace(
            self.dataset.treasury, opening_cash=Decimal(1000), defaults=self.assumptions
        )
        first = replace(self.dataset.ledger[0], day=tr.start, amount=Decimal(300000))
        case = replace(self.dataset, treasury=tr, ledger=(first,))
        result = assess(case, self.assumptions)
        self.assertEqual(result.policies["cash"].trough.balance, 1000)
        self.assertFalse(result.policies["cash"].passes)

    def test_zero_shipments_and_fractional_tonnes(self):
        for quantity in (b"0", b"1000.001"):
            data = self.sources | {
                "operations": self.sources["operations"]
                .replace(b"HRC,1000,", b"HRC," + quantity + b",")
                .replace(b"CRC,650,", b"CRC,0,")
            }
            result = assess(load_dataset(data), self.assumptions)
            self.assertTrue(all(b.reconciles for b in result.bridges.values()))
            if quantity == b"0":
                self.assertIsNone(result.budget.margin)

    def test_rejects_bad_csv_and_overcollections(self):
        cases = (
            ("operations", b"OPS-02", b"OPS-01", "unique"),
            ("operations", b"620", b"NaN", "nonnegative"),
            ("operations", b"2026-05", b"2026-04", "pair"),
            ("operations", b"tonnes", b"tons", "header"),
            ("ledger", b"2026-05-30", b"2026-06-01", "date within"),
            ("ledger", b"160000", b"420001", "opening balance"),
            ("ledger", b"95000", b"1302601", "exceed Actual revenue"),
            ("treasury", b",USD,", b",EUR,", "USD"),
        )
        for field, before, after, message in cases:
            with self.subTest(field=field, after=after):
                with self.assertRaisesRegex(ValidationError, message):
                    load_dataset(
                        self.sources
                        | {field: self.sources[field].replace(before, after)}
                    )

    def test_rejects_invalid_assumption_units(self):
        clean = dict(
            price="800", cost="600", discount="8", credit_days="30", floor="150000"
        )
        for field, value in (
            ("cost", "-1"),
            ("credit_days", "1.5"),
            ("credit_days", "91"),
            ("discount", "101"),
            ("price", "5.123"),
            ("floor", "inf"),
        ):
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValidationError):
                    scenario(clean | {field: value})
