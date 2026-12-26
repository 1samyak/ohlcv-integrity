# OHLCV Integrity

Before feeding candles into a backtest, check that the close actually sits between the high and low, the volume is sensible, and no minute is missing. With a combined export, check each instrument and trading session independently: a weekend isn't a missing quote.

This Python tool reads CSV or JSON, reports exactly what looks wrong and writes a local HTML dashboard and SVG summary.

![Real synthetic audit summary: 12 rows, 3 streams, 6 findings, 1 stream flagged.](example-preview.svg)

## Try the included data

Python 3.11 or later. There is nothing to install beyond Python.

```bash
git clone https://github.com/1samyak/ohlcv-integrity.git
cd ohlcv-integrity
python ohlcv_integrity.py example-messy.csv \
  --group-by instrument,session --interval-seconds 60 \
  --html audit.html --svg audit.svg > findings.json
# Exit 1 is expected: the fixture contains intentional data errors.
```

Open `audit.html` in a browser. The [generated report](example-audit.html), [JSON findings](example-audit.json) and [synthetic input](example-messy.csv) are also in the repository. The HTML is entirely offline. The SVG can be attached to a pull request or CI report.

The first stream in the messy fixture contains six findings: inconsistent OHLC, negative volume, unsorted timestamps, an offset-equivalent duplicate timestamp, a long interval and a short interval. The other two streams contain no findings.

| File | Rows | Streams | Findings | Streams to review | Exit code |
|---|---:|---:|---:|---:|---:|
| example-messy.csv | 12 | 3 | 6 | 1 | 1 |
| example-clean.csv | 11 | 3 | 0 | 0 | 0 |

```bash
python ohlcv_integrity.py example-clean.csv \
  --group-by instrument,session --interval-seconds 60
# Exit 0
```

The clean fixture is separately provided synthetic data. The tool does not interpolate, delete or silently repair bars.

## Reading your own export

At minimum, the CSV needs `timestamp,open,high,low,close,volume`. Additional columns can identify streams:

```csv
instrument,session,timestamp,open,high,low,close,volume
SYN,2026-01-02-AM,2026-01-02T09:00:00+00:00,100,101,99,100.5,105
```

- Timestamps need an explicit offset or `Z`; equal instants are normalized to UTC. Prices and volume must be finite numbers.
- `--group-by instrument,session` checks each continuous stream separately. Choose session labels that account for market day, extended sessions, auctions or breaks.
- `--interval-seconds 60` compares consecutive unique timestamps within each stream. Without an interval, OHLC, sorting, duplicate and volume checks still run.
- Results include original zero-based row indices where applicable (CSV header excluded), the stream key and its observed timestamp range.
- Malformed input fails with code 2 rather than producing ambiguous results.

JSON remains supported through an object containing `bars`, optionally `group_by` and `interval_seconds`. Use `-` for stdin (defaults to JSON) or choose `--format csv` / `--format json`.

```bash
python ohlcv_integrity.py example.json
```

## A small quality gate before a backtest

```bash
status=0
python ohlcv_integrity.py incoming.csv \
  --group-by instrument,session --interval-seconds 60 \
  --html audit.html --svg audit.svg > findings.json || status=$?
case "$status" in
  0) echo "Proceed to feature computation" ;;
  1) echo "Inspect audit.html before proceeding"; exit 1 ;;
  *) echo "Input or output error"; exit "$status" ;;
esac
```

Or import the same functions into Python:

```python
from ohlcv_integrity import audit, read_csv, render_html

with open("example-messy.csv", encoding="utf-8", newline="") as data_file:
    data = read_csv(data_file)
data.update(group_by=["instrument", "session"], interval_seconds=60)
result = audit(data)
for issue in result["issues"]:
    print(issue)
# Save render_html(result) to a UTF-8 .html file to share the report.
```

## Things the report does not prove

- Missing bars before the first or after the last reported timestamp cannot be detected. A correctly supplied exchange calendar is useful for that.
- A long interval can be illiquidity, an actual exchange halt, a bad session label or lost source data. The tool doesn't decide which.
- Use either bar starts or bar closes consistently. Negative prices are possible in some markets and aren't rejected solely for being negative.
- The file is read into memory; partition very large exports by instrument and session.
- Reports include group names and finding timestamps. Keep proprietary reports private. There are no external scripts, remote assets or telemetry.

This is a data-quality check, not a market-data service, trade instruction or investment recommendation.

## Tests and contributions

```bash
python -m unittest discover -v
```

Useful contributions include reproducible synthetic cases for unfamiliar timestamp or session conventions. Please don't attach private market data.

MIT license.
