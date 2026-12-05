"""Reproduce the financial decision walkthrough in Chromium."""

import argparse
import csv
import hashlib
import io
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright

from workbench.server import WorkbenchServer
from workbench.storage import Store, read_sources

DATA = Path(__file__).resolve().parents[1] / "data"
DESKTOP = {"width": 1440, "height": 1000}
MOBILE = {"width": 390, "height": 844}
REASON = "Choose payment on delivery to keep May cash above the policy floor."


def read_csv(contents):
    return list(csv.DictReader(io.StringIO(contents.decode("utf-8"))))


def independent_calculation(sources):
    operations = read_csv(sources["operations"])
    (treasury,) = read_csv(sources["treasury"])
    ledger = read_csv(sources["ledger"])
    statements = {}
    for basis in ("Budget", "Actual"):
        rows = [row for row in operations if row["basis"] == basis]
        revenue = sum(
            Decimal(row["tonnes"]) * Decimal(row["net_price_usd_t"]) for row in rows
        )
        cost_fields = ("material", "energy", "conversion")
        costs = {
            field: sum(
                Decimal(row["tonnes"]) * Decimal(row[f"{field}_usd_t"]) for row in rows
            )
            for field in cost_fields
        }
        contribution = revenue - sum(costs.values())
        fixed = Decimal(treasury[f"{basis.lower()}_fixed_usd"])
        statements[basis.lower()] = {
            "revenue": revenue,
            **costs,
            "contribution": contribution,
            "fixed": fixed,
            "operating_profit": contribution - fixed,
        }

    moves = defaultdict(Decimal)
    cash_categories = {"prior_ar_collection", "current_ar_collection", "cash_sales"}
    for row in ledger:
        amount = Decimal(row["amount_usd"])
        moves[row["date"]] += amount if row["category"] in cash_categories else -amount

    floor = Decimal(treasury["cash_floor_usd"])
    opening_cash = Decimal(treasury["opening_cash_usd"])
    quantity = Decimal(treasury["order_tonnes"])
    cost = quantity * Decimal(treasury["order_cost_usd_t"])
    credit = quantity * Decimal(treasury["order_price_usd_t"])
    pay_on_delivery = credit * (1 - Decimal(treasury["cash_discount_pct"]) / 100)

    troughs = {}
    for policy, delivery_delta in (
        ("cash", pay_on_delivery - cost),
        ("credit", -cost),
        ("same_day", credit - cost),
    ):
        daily = moves.copy()
        daily[treasury["delivery_date"]] += delivery_delta
        running = opening_cash
        trough = running
        for day in sorted(daily):
            running += daily[day]
            trough = min(trough, running)
        troughs[policy] = trough
    return statements, floor, troughs


def check_traceability(page, url, export):
    raw_sources = {}
    for name in ("operations", "treasury", "ledger"):
        href = page.get_by_role("link", name=f"{name}.csv", exact=True).get_attribute(
            "href"
        )
        response = page.request.get(urljoin(url, href))
        assert response.ok, f"Could not retrieve {name}.csv"
        raw_sources[name] = response.body()
        assert raw_sources[name] == (DATA / f"{name}.csv").read_bytes()
        ids = [row["row_id"] for row in read_csv(raw_sources[name])]
        expected_ids = ids[0] if name == "treasury" else ids
        assert export["source_row_ids"][name] == expected_ids

    digest = hashlib.sha256()
    for data in raw_sources.values():
        digest.update(len(data).to_bytes(4, "big"))
        digest.update(data)
    assert export["dataset_sha256"] == digest.hexdigest()
    return independent_calculation(raw_sources)


def verify_close(page, export, statements):
    statement_table = page.get_by_role(
        "table", name="Budget and actual income statement"
    )
    for label, key in (
        ("Net revenue", "revenue"),
        ("Material", "material"),
        ("Energy", "energy"),
        ("Conversion", "conversion"),
        ("Contribution", "contribution"),
        ("Fixed opex", "fixed"),
        ("Operating profit", "operating_profit"),
    ):
        cells = (
            statement_table.get_by_role("row")
            .filter(has_text=label)
            .get_by_role("cell")
        )
        for column, basis in enumerate(("budget", "actual"), start=1):
            value = statements[basis][key]
            assert Decimal(export["statements"][basis][key]) == value
            expect(cells.nth(column)).to_have_text(f"${value:,.0f}")

    bridge = export["bridges"]["Operating profit"]
    delta = (
        statements["actual"]["operating_profit"]
        - statements["budget"]["operating_profit"]
    )
    assert Decimal(bridge["residual"]) == 0
    assert sum(Decimal(step["impact"]) for step in bridge["steps"]) == delta
    expect(page.locator(".bridge-total strong")).to_have_text(f"−${abs(delta):,.0f}")


def verify_blocked_policy(page, url):
    form = page.locator("form.journal-form")
    assert form.locator('option[value="credit"]').get_attribute("disabled") is not None
    data = form.evaluate("(form) => Object.fromEntries(new FormData(form))")
    response = page.request.post(
        url + "/decision",
        form={**data, "choice": "credit", "reviewer": "Demo analyst", "reason": REASON},
        headers={"Origin": url},
    )
    assert response.status == 400
    assert "breaches the cash floor" in response.text()
    expect(page.get_by_text("No decisions recorded for this dataset.")).to_be_visible()


def verify_unapplied_assumptions(page, *, all_fields=False):
    save = page.get_by_role("button", name="Save decision")
    warning = page.locator("#assumptions-warning")
    fields = [("Minimum cash", "237200.01")]
    if all_fields:
        fields += [
            ("Credit price / t", "801"),
            ("Order cash cost / t", "601"),
            ("Pay-on-delivery discount", "9"),
            ("Credit term", "29"),
        ]
    for label, changed in fields:
        field = page.get_by_label(label)
        original = field.input_value()
        field.fill(changed)
        expect(warning).to_be_visible(timeout=1500)
        expect(warning).to_contain_text("Recalculate policies")
        expect(save).to_be_disabled()
        field.fill(original)
        expect(warning).to_be_hidden()
        expect(save).to_be_enabled()

    page.get_by_label("Minimum cash").fill("237200.01")
    page.get_by_label("Reviewed by").fill("Unsaved reviewer")
    page.get_by_label("Decision rationale").fill("This text must stay out of the URL.")
    page.get_by_role("button", name="Recalculate policies").click()
    assert "floor=237200.01" in page.url
    assert "reviewer" not in page.url and "reason" not in page.url
    expect(page.locator(".recommend strong")).to_have_text("Defer order")
    expect(warning).to_be_hidden()
    expect(save).to_be_enabled()
    for policy in ("cash", "credit"):
        assert page.locator(f'option[value="{policy}"]').get_attribute("disabled") is not None
    page.get_by_role("link", name="Reset to imported terms").click()
    expect(page.locator(".recommend strong")).to_have_text("Pay on delivery")


def verify_duplicate_after_reload(page, reviewer):
    rows = page.get_by_role("table", name="Recorded decisions").get_by_role("row")
    decision = rows.filter(has_text=reviewer)
    expect(decision).to_have_count(1)
    original = decision.get_by_role("link").get_attribute("href")
    page.reload()
    page.get_by_label("Minimum cash").fill("150000.00")
    page.get_by_label("Reviewed by").fill(reviewer)
    page.get_by_label("Decision rationale").fill(REASON)
    page.get_by_role("button", name="Save decision").click()
    status = page.get_by_role("status").filter(has_text="already recorded")
    expect(status).to_be_visible(timeout=1500)
    expect(status.get_by_role("link")).to_have_attribute("href", original)
    expect(decision).to_have_count(1)


def verify_without_javascript(browser, url):
    page = browser.new_page(java_script_enabled=False)
    assert page.goto(url).ok
    page.get_by_label("Minimum cash").fill("237200.01")
    page.get_by_label("Reviewed by").fill("No JS analyst")
    page.get_by_label("Decision rationale").fill(REASON)
    with page.expect_navigation() as navigation:
        page.get_by_role("button", name="Save decision").click()
    assert navigation.value.status == 400
    expect(page.get_by_text("Recalculate policies", exact=False)).to_be_visible()
    assert page.goto(url).ok
    expect(page.get_by_text("No JS analyst")).to_have_count(0)
    page.close()


def capture(page, directory, name):
    if directory is not None:
        page.screenshot(path=directory / name, quality=86)


def watch_errors(page, errors):
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "console",
        lambda message: (
            errors.append(message.text) if message.type == "error" else None
        ),
    )


def run_walkthrough(browser, url, evidence_dir):
    errors = []
    page = browser.new_page(viewport=DESKTOP, device_scale_factor=1)
    watch_errors(page, errors)
    assert page.goto(url).ok
    expect(
        page.get_by_role("heading", name="Shipments rose. Margin fell.")
    ).to_be_visible()
    export = page.request.get(url + "/export").json()
    statements, floor, troughs = check_traceability(page, url, export)
    verify_close(page, export, statements)

    expect(page.locator(".recommend strong")).to_have_text("Pay on delivery")
    for policy in ("cash", "credit"):
        card = page.locator(f'[data-policy="{policy}"]')
        expect(card.locator(".policy-main strong")).to_have_text(
            f"${troughs[policy]:,.0f}"
        )
        assert (
            Decimal(export["policies"][policy]["minimum_closing_cash"])
            == troughs[policy]
        )
    assert export["assumptions"]["credit_days"] == 30
    assert troughs["credit"] == 90000 < floor == 150000
    expect(page.locator('[data-policy="credit"] .tag')).to_have_text("Floor breached")
    expect(page.locator('[data-policy="credit"] .policy-main small')).to_contain_text(
        "$60,000 short"
    )
    page.wait_for_function("document.getElementById('cash-chart').width > 300")
    page.evaluate("window.scrollTo(0, 0)")
    capture(page, evidence_dir, "monthly-close.jpg")
    page.locator("#decision").evaluate("(section) => section.scrollIntoView()")
    capture(page, evidence_dir, "sales-policies.jpg")
    verify_blocked_policy(page, url)
    verify_unapplied_assumptions(page, all_fields=True)
    verify_without_javascript(browser, url)

    page.locator('[name="credit_days"]').first.fill("0")
    page.get_by_role("button", name="Recalculate policies").click()
    expect(page.locator(".recommend strong")).to_have_text("Open credit")
    credit = page.locator('[data-policy="credit"]')
    expect(credit.locator(".policy-main strong")).to_have_text(
        f"${troughs['same_day']:,.0f}"
    )
    expect(credit.locator(".tag")).to_have_text("Floor cleared")
    with page.expect_download() as downloaded:
        page.get_by_role("link", name="Download calculations").click()
    revised = json.loads(downloaded.value.path().read_text())
    assert revised["assumptions"]["credit_days"] == 0
    assert revised["recommendation"] == "credit"
    assert (
        Decimal(revised["policies"]["credit"]["minimum_closing_cash"])
        == troughs["same_day"]
        == 250000
    )

    page.get_by_role("link", name="Reset to imported terms").click()
    expect(page.locator(".recommend strong")).to_have_text("Pay on delivery")
    page.get_by_label("Reviewed by").fill("Demo analyst")
    page.get_by_label("Decision rationale").fill(REASON)
    page.get_by_role("button", name="Save decision").click()
    expect(page.get_by_role("status")).to_contain_text("saved")
    page.reload()
    decision = (
        page.get_by_role("table", name="Recorded decisions")
        .get_by_role("row")
        .filter(has_text="Demo analyst")
    )
    expect(decision).to_contain_text(REASON)
    saved_url = decision.get_by_role("link").get_attribute("href")
    saved = page.request.get(urljoin(url, saved_url)).json()
    assert saved["choice"] == "cash"
    assert saved["assessment"]["dataset_sha256"] == export["dataset_sha256"]
    assert Decimal(saved["assessment"]["selected_minimum_cash"]) == troughs["cash"]
    assert saved["assessment"]["assumptions"]["credit_days"] == 30
    page.get_by_text("Cash ledger and source IDs").click()
    expect(
        page.get_by_role("table", name="Closing cash by policy and day")
    ).to_contain_text("QUOTE-17 cost")
    page.get_by_text("Accounts receivable roll-forward").click()
    expect(page.get_by_role("table", name="Receivables roll-forward")).to_contain_text(
        "$1,177,600"
    )
    page.locator("#journal").evaluate("(section) => section.scrollIntoView()")
    capture(page, evidence_dir, "decision-record.jpg")
    verify_duplicate_after_reload(page, "Demo analyst")

    mobile = browser.new_page(viewport=MOBILE, is_mobile=True, has_touch=True)
    watch_errors(mobile, errors)
    assert mobile.goto(url).ok
    expect(
        mobile.get_by_role("heading", name="Shipments rose. Margin fell.")
    ).to_be_visible()
    expect(mobile.locator('[data-policy="credit"] .tag')).to_have_text("Floor breached")
    verify_unapplied_assumptions(mobile)
    mobile.locator('[name="credit_days"]').first.fill("0")
    mobile.get_by_role("button", name="Recalculate policies").click()
    expect(mobile.locator(".recommend strong")).to_have_text("Open credit")
    assert not mobile.evaluate(
        "document.documentElement.scrollWidth > window.innerWidth"
    )
    mobile.get_by_label("Reviewed by").fill("Mobile analyst")
    mobile.get_by_label("Decision rationale").fill(REASON)
    mobile.get_by_role("button", name="Save decision").click()
    expect(mobile.get_by_role("row").filter(has_text="Mobile analyst")).to_contain_text("Open credit")
    verify_duplicate_after_reload(mobile, "Mobile analyst")
    assert not errors, errors
    return {
        "data": "synthetic",
        "browser": browser.version,
        "headless_desktop": DESKTOP,
        "mobile_layout_checked": MOBILE,
        "dataset_sha256": export["dataset_sha256"],
        "default_recommendation": export["recommendation"],
        "default_credit_minimum_cash": export["policies"]["credit"][
            "minimum_closing_cash"
        ],
        "default_credit_headroom": export["policies"]["credit"]["headroom"],
        "same_day_credit_minimum_cash": revised["policies"]["credit"][
            "minimum_closing_cash"
        ],
        "same_day_recommendation": revised["recommendation"],
        "saved_decision": saved["choice"],
        "saved_decision_rationale": REASON,
        "unapplied_assumptions_blocked": ["desktop", "mobile", "javascript disabled"],
        "duplicate_after_reload_reused_record": ["desktop", "mobile"],
        "console_errors": errors,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chromium-executable", type=Path, help="Override the test browser binary."
    )
    parser.add_argument(
        "--evidence-dir", type=Path, help="Save screenshots and the JSON receipt."
    )
    args = parser.parse_args()
    if args.evidence_dir is not None:
        args.evidence_dir.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory() as temp:
        store = Store(Path(temp) / "browser.sqlite3")
        store.import_sources(read_sources(DATA))
        with WorkbenchServer(0, store) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(
                        executable_path=args.chromium_executable
                    )
                    try:
                        result = run_walkthrough(
                            browser,
                            f"http://127.0.0.1:{server.server_port}",
                            args.evidence_dir,
                        )
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()

    receipt = json.dumps(result, indent=2) + "\n"
    if args.evidence_dir is not None:
        (args.evidence_dir / "browser-verification.json").write_text(
            receipt, encoding="utf-8"
        )
    print(receipt, end="")


if __name__ == "__main__":
    main()
