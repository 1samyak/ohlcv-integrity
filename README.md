# ohlcv-integrity

Validate OHLCV bars, duplicate timestamps and unexpected intraday gaps.

## Why use it

Catch malformed bars before modeling. Each bar contains an offset-aware timestamp, open/high/low/close and nonnegative volume. The optional interval_seconds asserts contiguous bars within an uninterrupted session; run separately per instrument and session. A gap is not necessarily missing trades: illiquidity, auctions, halts, and session boundaries require market-specific interpretation.

## Run

Python 3.11+; no dependencies or network access. Clone this repository, then run:

```bash
python ohlcv_integrity.py example.json
python -m unittest discover -v
```

Input is a JSON object with the fields in `example.json`. Use `-` for stdin.
Results are JSON; decimal monetary results are emitted as exact decimal strings.
Exit status: 0 no findings, 1 audit findings (inspect the `issues` array), 2 invalid input.
Import `audit(data)` for the same functionality as the CLI.

Synthetic input only; use authorized sources and verify conventions against the vendor or issuer.
This tool does not supply market data, make trades, or provide investment advice. No warranty.

## License
MIT.
