# Source, licensing and release evidence

| Component | Origin and review |
|---|---|
| Workbench code, synthetic CSVs, CSS and application captures | Created for this repository. MIT grant in [LICENSE](../LICENSE). The browser uses a system font stack and the repo ships no font, external icon or image assets. Captures contain only the synthetic application and a fictional reviewer. |
| OpenVariance | [v0.1.0 revision `5949a29eae39db1823c49818b8195f4d48111b0e`](https://github.com/wavebyrd/openvariance/tree/5949a29eae39db1823c49818b8195f4d48111b0e), [upstream MIT](https://github.com/wavebyrd/openvariance/blob/5949a29eae39db1823c49818b8195f4d48111b0e/LICENSE), © 2026 Carson Jones. The original `attribution.py`, `money.py` and complete license are reproduced byte for byte in [the vendor directory](../workbench/_vendor/openvariance/). Their imports use the Python standard library. |
| Runtime | The installed Python interpreter and standard library are covered by the [Python license and notices](https://docs.python.org/3.12/license.html). The bundled Python SQLite module calls the [public-domain SQLite core](https://www.sqlite.org/copyright.html). The repository distributes neither runtime executable. No PyPI or npm dependency is required to run the workbench. |
| CI | [Checkout v6 MIT](https://github.com/actions/checkout/blob/d23441a48e516b6c34aea4fa41551a30e30af803/LICENSE) and [Setup Python v6 MIT](https://github.com/actions/setup-python/blob/ece7cb06caefa5fff74198d8649806c4678c61a1/LICENSE) are SHA-pinned in the workflow. Their Node bundles and the runner are provided by GitHub and remain outside the repository. |
| Browser verification | The isolated test environment pins Playwright (Apache-2.0), greenlet (MIT AND PSF-2.0), pyee (MIT) and typing-extensions (PSF-2.0). Their installed distribution metadata and embedded license files were checked. Playwright downloads Chromium as a test tool. The repository ships neither the packages nor the browser. |

## Upstream evaluation

The pinned checkout was installed into a clean Python 3.12 environment. The API, CLI, CSV/Excel import, driver model, attribution, variance and forecast modules and tests were inspected. The CLI demo wrote the variance and forecast workbooks and an HTML dashboard. The source suite ran with **85 tests passing** and three syntax warnings originating in the optional `formulas` dependency. An independent API example computed 100 × 20 → 110 × 18, producing +190 volume and −210 price with zero residual. With unit cost 12 → 13 and fixed operating cost 100 → 120, operating profit tied from 700 to 430, with driver impacts +65 volume, −210 price, −105 unit cost and −20 fixed.

The installed upstream runtime declared `openpyxl` (MIT) and `mcp` (MIT). The active Linux/Python 3.12 dependency graph was checked using installed distribution metadata and embedded license notices where supplied. Its license expressions were MIT, BSD-3-Clause, Apache-2.0 and PSF-2.0. The isolated audit also installed the upstream development extras to run its own test suite. None of those upstream packages, demo datasets, templates or generated workbooks are copied here. The exact reusable engine files and their SPDX provenance are shown above.

The general-purpose driver set groups costs and comes with reporting conventions oriented to its demo company. This app maps steel family, shipped tonnes and distinct material, energy and conversion drivers to the generic bridge API. Receivables, dated cash events, floor decisions and evidence records are workbench code.

## Project contributions

- **OpenVariance / Carson Jones** supplied the vendored Shapley attribution and money helpers.
- **ChatGPT Work** supported scope matching, source and license review, verification of the worked financial case and preparation of the release review.
- **Codex** implemented the workbench, synthetic fixtures, documents and tests, then added repeatable browser verification and CI.
- **Mohammad Mahdi Gholampour** supplied the final strategy and defined the delivery constraints. The owner controls the release decision. Work/Codex performed the browser demonstrations and export comparison linked from the README.

## Publication boundary

The tracked application files and the Git change set are the publication unit. Keep local SQLite journals, analyst data exports, credentials, attached hiring documents and any real plant data outside the tracked tree. Use a publication history cleared for email privacy, with the reviewed source tree and evidence. Publication requires the repository owner’s approval.
