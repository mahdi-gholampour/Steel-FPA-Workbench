"""Loopback HTTP interface for a single analyst's local workbench."""

import hmac
import re
import secrets
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from .domain import assess
from .storage import (
    SCENARIO_FIELDS,
    SHEETS,
    ValidationError,
    display_json,
    load_dataset,
    normalized_assumptions,
    scenario,
)
from .views import calculation_export, dashboard, error_page

ASSETS = Path(__file__).with_name("static")
STATIC = {
    "style.css": "text/css",
    "chart.js": "text/javascript",
    "decision.js": "text/javascript",
}
HTML = "text/html; charset=utf-8"
JSON = "application/json; charset=utf-8"


def form_values(text):
    try:
        fields = parse_qs(
            text, keep_blank_values=True, max_num_fields=16, errors="strict"
        )
    except ValueError:
        raise ValidationError("Invalid form encoding.") from None
    if any(len(values) != 1 for values in fields.values()):
        raise ValidationError("Send one value per field.")
    return {key: values[0] for key, values in fields.items()}


def read_assumptions(fields, imported):
    if any(key in fields for key in SCENARIO_FIELDS):
        if not all(key in fields for key in SCENARIO_FIELDS):
            raise ValidationError("Supply all five order assumptions.")
        return scenario(fields)
    return imported


class WorkbenchServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, store):
        super().__init__(("127.0.0.1", port), Handler)
        self.store = store
        self.hosts = {
            f"{name}:{self.server_port}" for name in ("127.0.0.1", "localhost")
        }
        self.csrf = secrets.token_hex(32)
        self.evaluation_key = secrets.token_bytes(32)

    def evaluation_token(self, dataset, nonce, assumptions):
        payload = urlencode({
            "dataset": dataset,
            "nonce": nonce,
            **normalized_assumptions(assumptions),
        })
        return hmac.digest(self.evaluation_key, payload.encode(), "sha256").hex()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def log_message(self, _format, *_args):
        # URLs and form content can contain analyst inputs.
        pass

    def send_content(self, body, content_type=HTML, status=HTTPStatus.OK, **headers):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
        )
        for key, value in headers.items():
            self.send_header(key.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        if self.headers.get("Host") in self.server.hosts:
            return True
        self.send_content(
            error_page("Open this local workbench using 127.0.0.1 or localhost."),
            status=HTTPStatus.FORBIDDEN,
        )
        return False

    def do_GET(self):
        if not self.valid_host():
            return
        try:
            self.get_content()
        except (ValidationError, ValueError, UnicodeError) as error:
            self.send_content(error_page(error), status=HTTPStatus.BAD_REQUEST)

    def get_content(self):
        url = urlsplit(self.path)
        asset = url.path.removeprefix("/")
        if asset in STATIC:
            self.send_content((ASSETS / asset).read_bytes(), STATIC[asset])
            return
        if url.path not in ("/", "/export", "/record", "/source"):
            self.send_content(
                error_page("This page was not found."), status=HTTPStatus.NOT_FOUND
            )
            return
        fields = form_values(url.query)
        store = self.server.store
        ids = store.dataset_ids()
        key = fields.get("dataset", ids[0])
        sources = store.sources(key)
        if url.path == "/source":
            name = fields.get("name")
            if name not in SHEETS:
                raise ValidationError("Choose one of the source CSV files.")
            self.send_content(
                sources[name],
                "text/csv; charset=utf-8",
                Content_Disposition=f'attachment; filename="{name}.csv"',
            )
            return
        if url.path == "/record":
            entry = fields.get("id", "")
            if not re.fullmatch(r"[1-9][0-9]{0,17}", entry):
                raise ValidationError("Choose an existing decision record.")
            self.send_content(display_json(store.decision(key, int(entry))), JSON)
            return
        dataset = load_dataset(sources)
        assumptions = read_assumptions(fields, dataset.treasury.defaults)
        result = assess(dataset, assumptions)
        if url.path == "/export":
            self.send_content(
                display_json(calculation_export(dataset, result, assumptions, key)),
                JSON,
                Content_Disposition='attachment; filename="assessment.json"',
            )
            return
        saved = fields.get("saved")
        if saved and not re.fullmatch(r"[1-9][0-9]{0,17}", saved):
            raise ValidationError("Invalid decision record ID.")
        if saved:
            store.decision(key, int(saved))
        nonce = secrets.token_hex(16)
        self.send_content(
            dashboard(
                dataset,
                result,
                assumptions,
                key,
                ids,
                self.server.csrf,
                nonce,
                self.server.evaluation_token(key, nonce, assumptions),
                store.decisions(key),
                saved,
                fields.get("reused") == "1",
            )
        )

    def do_POST(self):
        if not self.valid_host():
            return
        try:
            if self.path not in ("/decision", "/recalculate"):
                self.send_content(
                    error_page("This page was not found."), status=HTTPStatus.NOT_FOUND
                )
                return
            origin = self.headers.get("Origin")
            if origin and origin != "http://" + self.headers["Host"]:
                self.send_content(
                    error_page("Submit the form from the local workbench."),
                    status=HTTPStatus.FORBIDDEN,
                )
                return
            length = self.headers.get("Content-Length", "")
            if not re.fullmatch(r"[0-9]{1,5}", length) or not 1 <= int(length) <= 8192:
                raise ValidationError("The decision form must be 1–8,192 bytes.")
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise ValidationError("Submit a URL-encoded decision form.")
            fields = form_values(self.rfile.read(int(length)).decode("utf-8"))
            token = fields.get("token", "")
            if not re.fullmatch(r"[0-9a-f]{64}", token) or not secrets.compare_digest(
                token, self.server.csrf
            ):
                self.send_content(
                    error_page("Reload the workbench to submit a fresh decision form."),
                    status=HTTPStatus.FORBIDDEN,
                )
                return
            if not all(name in fields for name in ("dataset", *SCENARIO_FIELDS)):
                raise ValidationError("Supply the dataset and all five order assumptions.")
            assumptions = scenario(fields)
            key = fields["dataset"]
            terms = {"dataset": key, **asdict(assumptions)}
            if self.path == "/recalculate":
                self.server.store.sources(key)
                self.send_content(
                    "", status=HTTPStatus.SEE_OTHER, Location="/?" + urlencode(terms) + "#decision"
                )
                return
            nonce = fields.get("nonce", "")
            if not all(name in fields for name in ("choice", "reviewer", "reason")) or not re.fullmatch(
                r"[0-9a-f]{32}", nonce
            ):
                raise ValidationError("Complete the decision form.")
            evaluation = fields.get("evaluation", "")
            if not re.fullmatch(r"[0-9a-f]{64}", evaluation) or not secrets.compare_digest(
                evaluation, self.server.evaluation_token(key, nonce, assumptions)
            ):
                raise ValidationError("Order terms changed or the evaluation expired. Recalculate policies before saving.")
            entry, reused = self.server.store.record_with_status(
                key,
                assumptions,
                fields["choice"],
                fields["reviewer"],
                fields["reason"],
                nonce,
            )
            terms["saved"] = entry
            if reused:
                terms["reused"] = 1
            target = "/?" + urlencode(terms) + "#saved-status"
            self.send_content("", status=HTTPStatus.SEE_OTHER, Location=target)
        except (ValidationError, ValueError, UnicodeError) as error:
            self.send_content(error_page(error), status=HTTPStatus.BAD_REQUEST)
