import json
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from unittest.mock import patch

from workbench.server import WorkbenchServer
from workbench.storage import Store, ValidationError, load_dataset, read_sources

DATA = Path(__file__).resolve().parents[1] / "data"


class AppTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "fpa.sqlite3")
        self.sources = read_sources(DATA)
        self.key = self.store.import_sources(self.sources)
        self.assumptions = load_dataset(self.sources).treasury.defaults

    def test_import_idempotent_and_invalid_import_atomic(self):
        self.assertEqual(self.store.import_sources(self.sources), self.key)
        invalid = self.sources | {"ledger": self.sources["ledger"] + b"bad"}
        with self.assertRaises(ValidationError):
            self.store.import_sources(invalid)
        self.assertEqual(self.store.dataset_ids(), [self.key])
        self.assertEqual(self.store.sources(self.key), self.sources)

    def test_decision_is_versioned_and_blocked_policy_is_never_recorded(self):
        reviewer = "Demo analyst"
        reason = "Credit policy breaches the closing cash floor."
        with self.assertRaisesRegex(ValidationError, "cash floor"):
            self.store.record(self.key, self.assumptions, "credit", reviewer, reason)
        self.assertEqual(self.store.decisions(self.key), [])
        decision = self.store.record(
            self.key, self.assumptions, "cash", reviewer, reason
        )
        another = self.sources | {
            "treasury": self.sources["treasury"].replace(b"150000", b"140000")
        }
        other_key = self.store.import_sources(another)
        self.assertNotEqual(other_key, self.key)
        self.assertEqual(self.store.decisions(other_key), [])
        reopened = Store(self.store.path).decision(self.key, decision)
        self.assertEqual(reopened["reason"], reason)
        self.assertEqual(reopened["assessment"]["dataset_sha256"], self.key)
        self.assertEqual(
            Decimal(reopened["assessment"]["selected_minimum_cash"]), 237200
        )
        self.assertEqual(reopened["assessment"]["assumptions"]["credit_days"], 30)

    def test_concurrent_retry_creates_one_decision(self):
        def record(_):
            return self.store.record(
                self.key,
                self.assumptions,
                "cash",
                "Demo analyst",
                "Delivery terms keep cash above floor.",
                "a" * 32,
            )

        with ThreadPoolExecutor(max_workers=4) as executor:
            ids = set(executor.map(record, range(8)))
        self.assertEqual(len(ids), 1)
        self.assertEqual(len(self.store.decisions(self.key)), 1)
        with self.assertRaisesRegex(ValidationError, "already submitted"):
            self.store.record(
                self.key,
                self.assumptions,
                "defer",
                "Demo analyst",
                "Changed the choice on an old form.",
                "a" * 32,
            )

    def test_decision_is_idempotent_with_fresh_nonce_and_normalized_assumptions(self):
        args = (self.key, self.assumptions, "cash", "Demo analyst", "Use the delivery terms.")
        original = self.store.record(*args, "a" * 32)
        equivalent = replace(self.assumptions, floor=Decimal("150000.00"))
        duplicate = (self.key, equivalent, *args[2:])
        self.assertEqual(self.store.record(*duplicate, "b" * 32), original)
        self.assertEqual(len(self.store.decisions(self.key)), 1)
        with self.assertRaisesRegex(ValidationError, "already submitted"):
            self.store.record(*duplicate[:-1], "Different reason here.", "b" * 32)

    def test_concurrent_distinct_nonces_create_one_decision(self):
        def record(index):
            return self.store.record(
                self.key, self.assumptions, "cash", "Demo analyst",
                "Identical review from another form.", f"{index:032x}",
            )

        with ThreadPoolExecutor(max_workers=4) as executor:
            ids = set(executor.map(record, range(8)))
        self.assertEqual(len(ids), 1)
        self.assertEqual(len(self.store.decisions(self.key)), 1)

    def test_reopening_existing_database_preserves_legacy_rows(self):
        args = (self.key, self.assumptions, "cash", "Demo analyst", "Use the delivery terms.")
        original = self.store.record(*args, "a" * 32)
        with self.store.connect() as db:
            db.execute("DROP TABLE IF EXISTS decision_retries")
            db.execute(
                """INSERT INTO decisions(dataset_id, choice, reviewer, reason, snapshot, nonce)
                   SELECT dataset_id, choice, reviewer, reason, snapshot, ?
                   FROM decisions WHERE id=?""",
                ("b" * 32, original),
            )
        old_rows = self.store.decisions(self.key)
        records = [self.store.decision(self.key, row[0]) for row in old_rows]
        reopened = Store(self.store.path)
        self.assertEqual(reopened.record(*args, "c" * 32), original)
        self.assertEqual(reopened.record(*args, "b" * 32), old_rows[0][0])
        self.assertEqual(reopened.decisions(self.key), old_rows)
        self.assertEqual([reopened.decision(self.key, row[0]) for row in old_rows], records)
        with self.assertRaisesRegex(ValidationError, "already submitted"):
            reopened.record(*args[:-1], "Different reason here.", "c" * 32)

    def test_meaningful_decision_changes_create_new_records(self):
        original = (self.assumptions, "cash", "Demo analyst", "Use the delivery terms.")
        second_dataset = self.store.import_sources(self.sources | {
            "treasury": self.sources["treasury"].replace(b"150000", b"140000"),
        })
        revisions = (
            original,
            (replace(self.assumptions, floor=Decimal("140000")), *original[1:]),
            (self.assumptions, "defer", *original[2:]),
            (*original[:2], "Another analyst", original[3]),
            (*original[:3], "A different rationale."),
        )
        ids = {self.store.record(self.key, *revision) for revision in revisions}
        ids.add(self.store.record(second_dataset, *original))
        with patch("workbench.storage.MODEL_VERSION", "next"):
            ids.add(self.store.record(self.key, *original))
        self.assertEqual(len(ids), 7)

    def test_unapplied_cash_floor_is_rejected_by_server(self):
        with WorkbenchServer(0, self.store) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            url = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(url, timeout=5) as response:
                    html = response.read().decode()
                form = {
                    **asdict(self.assumptions),
                    "dataset": self.key,
                    "token": re.search(r'name="token" value="([0-9a-f]+)"', html)[1],
                    "nonce": re.search(r'name="nonce" value="([0-9a-f]+)"', html)[1],
                    "evaluation": re.search(r'name="evaluation" value="([0-9a-f]+)"', html)[1],
                    "choice": "cash",
                    "reviewer": "Demo analyst",
                    "reason": "Use the delivery terms.",
                }
                for changes in (
                    {"floor": "237200.01"}, {"price": "801"}, {"cost": "601"},
                    {"discount": "9"}, {"credit_days": "29"}, {"evaluation": "0" * 64},
                ):
                    with self.subTest(changes=changes):
                        request = Request(url + "/decision", data=urlencode(form | changes).encode())
                        with self.assertRaises(HTTPError) as error:
                            urlopen(request, timeout=5)
                        with error.exception as response:
                            self.assertEqual(response.code, 400)
                            self.assertIn(b"Recalculate policies", response.read())
                self.assertEqual(self.store.decisions(self.key), [])
                recalculate = Request(
                    url + "/recalculate", data=urlencode(form | {"floor": "237200.01"}).encode()
                )
                with urlopen(recalculate, timeout=5) as response:
                    self.assertIn("floor=237200.01", response.url)
                    self.assertNotIn("reviewer", response.url)
                    self.assertNotIn("reason", response.url)
                    updated = response.read().decode()
                evaluated = form | {"floor": "237200.01"}
                for field in ("evaluation", "nonce"):
                    evaluated[field] = re.search(rf'name="{field}" value="([0-9a-f]+)"', updated)[1]
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(url + "/decision", data=urlencode(evaluated).encode()), timeout=5)
                with error.exception as response:
                    self.assertEqual(response.code, 400)
                    self.assertIn(b"breaches the cash floor", response.read())
                self.assertEqual(self.store.decisions(self.key), [])
            finally:
                server.shutdown()
                thread.join()

    def test_http_calculation_and_decision_journey(self):
        with WorkbenchServer(0, self.store) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                self.check_http(f"http://127.0.0.1:{server.server_port}")
            finally:
                server.shutdown()
                thread.join()

    def check_http(self, url):
        with urlopen(url, timeout=5) as response:
            html = response.read().decode()
            self.assertIn("Shipments rose. Margin fell.", html)
            self.assertIn("Floor breached", html)
            self.assertRegex(html, r'name="credit_days"[^>]+value="30"')
            self.assertEqual(response.headers["Referrer-Policy"], "same-origin")
            self.assertIn(
                "frame-ancestors", response.headers["Content-Security-Policy"]
            )
        with urlopen(url + "/style.css", timeout=5) as response:
            self.assertEqual(response.headers.get_content_type(), "text/css")
        token = re.search(r'name="token" value="([0-9a-f]+)"', html)[1]
        nonce = re.search(r'name="nonce" value="([0-9a-f]+)"', html)[1]
        evaluation = re.search(r'name="evaluation" value="([0-9a-f]+)"', html)[1]
        with urlopen(url + "/source?name=operations", timeout=5) as response:
            self.assertEqual(response.read(), self.sources["operations"])
        revised = replace(self.assumptions, credit_days=0)
        with urlopen(
            url + "/export?" + urlencode(asdict(revised)), timeout=5
        ) as response:
            payload = json.load(response)
            self.assertTrue(payload["policies"]["credit"]["passes"])
            self.assertEqual(payload["recommendation"], "credit")
        form = {
            **asdict(self.assumptions),
            "token": token,
            "nonce": nonce,
            "evaluation": evaluation,
            "dataset": self.key,
            "choice": "credit",
            "reviewer": "<demo>",
            "reason": "Credit loses the cash-floor test.",
        }
        for updates, status, headers in (
            ({}, 400, {}),
            ({"choice": "cash", "token": "invalid"}, 403, {}),
            ({"choice": "cash"}, 403, {"Origin": "http://outside.test"}),
        ):
            with self.subTest(status=status, headers=headers):
                request = Request(
                    url + "/decision",
                    data=urlencode(form | updates).encode(),
                    headers=headers,
                )
                with self.assertRaises(HTTPError) as error:
                    urlopen(request, timeout=5)
                self.assertEqual(error.exception.code, status)
                error.exception.close()
        request = Request(
            url + "/decision", data=urlencode(form | {"choice": "cash"}).encode()
        )
        with urlopen(request, timeout=5) as response:
            saved = response.read().decode()
            self.assertIn("Decision <a", saved)
            self.assertIn("&lt;demo&gt;", saved)
            self.assertNotIn("<demo>", saved)
        with urlopen(url + "/record?id=1", timeout=5) as response:
            self.assertEqual(json.load(response)["choice"], "cash")
