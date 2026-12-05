# Worked reconciliation

All amounts below are USD and synthetic. Run the tests or follow the README walkthrough to reproduce them.

## Check the close by hand

| Calculation | Budget | Actual |
|---|---:|---:|
| Tonnes | 1,000 + 650 = 1,650 | 1,260 + 660 = 1,920 |
| Sales | 1,000 × 660 + 650 × 815 = 1,189,750 | 1,260 × 620 + 660 × 790 = 1,302,600 |
| Variable cost | 1,000 × (420 + 45 + 50) + 650 × (490 + 60 + 65) = 914,750 | 1,260 × (430 + 58 + 54) + 660 × (500 + 72 + 69) = 1,105,980 |
| Contribution | 1,189,750 − 914,750 = 275,000 | 1,302,600 − 1,105,980 = 196,620 |
| Operating profit | 275,000 − 142,000 = 133,000 | 196,620 − 148,000 = 48,620 |
| Operating margin | 133,000 ÷ 1,189,750 = 11.18% | 48,620 ÷ 1,302,600 = 3.73% |

Operating profit bridge: +36,360.98 volume −5,662.12 mix −61,541.12 price −17,850.00 material −22,547.74 energy −7,140.00 conversion −6,000.00 fixed = **−84,380.00**. P&L cross-check: +112,850.00 revenue −191,230.00 variable costs −6,000.00 fixed = **−84,380.00**. Each bridge has zero residual.

## Check liquidity separately

- Opening cash is $550,000. Baseline receipts total $705,000 and payments $945,000, so closing cash is $310,000. Up to and including May 22, those totals are $480,000 and $820,000, giving the baseline trough of $210,000.
- The order cost is 200 × $600 = $120,000. Taking credit bills 200 × $800 = $160,000, so contribution and operating profit increase by $40,000, but May 22 cash falls to $90,000. Closing cash is $190,000. The modeled collection on June 21 adds no cash during May.
- Paying on delivery bills $160,000 × 92% = $147,200. The same-day net receipt is $27,200. May 22 cash is $237,200 and closing cash is $337,200. The May 28 checkpoint is $242,200, above the May 22 low.
- Baseline AR is $420,000 opening + $1,102,600 credit billed − $505,000 AR collections = $1,017,600. Default open credit adds $160,000 to closing AR. At zero credit days that amount is collected in May and AR returns to $1,017,600. The lowest cash becomes $250,000, recommendation switches to open credit, and that option's operating profit stays $88,620.

The Python suite checks cents, headers and duplicate IDs, month-end boundaries, AR collections, recommendation changes, blocked decision recording, exact source export, concurrent retry and the local HTTP workflow.

## Reproduce the browser walkthrough

From the checkout root, install the pinned test dependencies in a dedicated environment.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r browser_tests/requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python -m browser_tests.smoke --evidence-dir .local/browser-evidence
```

On Linux runners, Playwright can also install Chromium's system libraries with `install --with-deps chromium`, as the GitHub workflow does. An existing compatible Chromium binary can be selected with `--chromium-executable /path/to/chromium`. Leave out `--evidence-dir` to print the result without writing screenshots. The test starts its own loopback server and temporary SQLite database.

The script independently computes close and cash figures from the downloaded fixture CSVs. It checks the operating profit bridge, the 30-day floor breach, same-day collection, the server's rejection of the blocked policy, and a decision that survives reload. It also checks the snapshot hash, row IDs, desktop and 390 px mobile workflows, and browser error output.

The decision regression edits the cash floor to $237,200.01 and checks that saving is blocked until recalculation. It checks all five assumption inputs on desktop, verifies server rejection with JavaScript disabled, and confirms that an identical decision submitted after reload returns the original ID on both layouts. The storage tests cover concurrent submissions, normalized amounts, distinct decisions and reopening an existing journal.

See the [current browser receipt](../evidence/browser-verification.json) and the original captures of the [monthly close](../evidence/monthly-close.jpg), [sales policies](../evidence/sales-policies.jpg) and [decision log](../evidence/decision-record.jpg). The script can regenerate these views locally.
