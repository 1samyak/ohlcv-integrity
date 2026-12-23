# OHLCV Integrity

**Bad bars break good research.** Audit multi-instrument market data locally before it reaches a backtest, execution simulator, or feature store.

![Real synthetic audit summary: 12 rows, 3 streams, 6 findings, 1 stream flagged.](example-preview.svg)

A compact Python CLI with deterministic JSON findings, a standalone accessible HTML report and an SVG summary for pull requests or CI. No dependencies, market-data API keys, network calls or third-party JavaScript.

## Catch the silent failures

| Check | What it catches |
|---|---|
| OHLC ordering | A close outside the stated high/low or impossible range |
| Negative volume | Invalid signed volume rather than a legitimate zero-volume bar |
| Duplicate timestamps | Duplicates even if represented with different UTC offsets |
| Unsorted data | Bars arriving out of order within a stream |
| Long and short intervals | Missing/off-grid candidates within the expected stream |
| Explicit stream grouping | Prevents false gaps between symbols, weekends, auctions or session breaks |

## 60-second demo

Python 3.11+. Clone, then run:

```bash
python ohlcv_integrity.py example-messy.csv \
  --group-by instrument,session --interval-seconds 60 \
  --html audit.html --svg audit.svg > findings.json
# Exit 1 is expected: 12 rows, three streams, six findings
```

Open `audit.html` in your browser without network access. Inspect the JSON and identify the source row or UTC timestamp before touching the underlying market data. You can also download the [actual report](example-audit.html), [machine-readable findings](example-audit.json) and [synthetic CSV](example-messy.csv).

### Before → after

The messy fixture includes a malformed OHLC range, a negative volume, an unsorted stream, a timestamp duplicated using an offset-equivalent representation, a missing one-minute interval, and an unexpected 30-second interval. Two other streams are unaffected.

| Fixture | Rows | Streams | Findings | Streams to review | Exit status |
|---|---:|---:|---:|---:|---:|
| example-messy.csv | 12 | 3 | 6 | 1 | 1 |
| example-clean.csv | 11 | 3 | 0 | 0 | 0 |

The clean fixture is separately supplied synthetic data; the tool **does not silently repair or interpolate** historical bars.

```bash
python ohlcv_integrity.py example-clean.csv \
  --group-by instrument,session --interval-seconds 60
# Exit 0
```

## Integrate with your data pipeline

Use the command's exit status as a quality gate. For example, a Linux CI job can stop before a backtest if any validation findings occur and preserve the diagnostic JSON:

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

Or import into an existing Python pipeline:

```python
from ohlcv_integrity import audit, read_csv, render_html

with open("example-messy.csv", encoding="utf-8", newline="") as data_file:
    data = read_csv(data_file)

data.update(group_by=["instrument", "session"], interval_seconds=60)
result = audit(data)
for issue in result["issues"]:
    print(issue)
# Save render_html(result) as a UTF-8 .html file if needed.
```

## Input contract

CSV header requires `timestamp,open,high,low,close,volume` (additional grouping columns can be named freely). JSON uses an object with the equivalent list under `bars`; optionally include `group_by` and `interval_seconds`.

```csv
instrument,session,timestamp,open,high,low,close,volume
SYN,2026-01-02-AM,2026-01-02T09:00:00+00:00,100,101,99,100.5,105
```

- Timestamps must include an explicit UTC offset or `Z`; equal instants are normalized to UTC.
- OHLC and volume must be finite numbers. Non-numeric or malformed input exits 2 rather than generating misleading findings.
- `--group-by instrument,session` treats each instrument and continuous session as a separate ordered stream. Explicit session labels may encode exchange day, regular/extended phase, auction boundary and break if needed. With no grouping, the original single-stream mode is retained.
- `--interval-seconds 60` declares the expected interval between consecutive unique timestamps inside a stream. Without this option (or JSON interval), interval checks are disabled.
- Grouped result includes ordered stream summaries with first/last UTC timestamp and finding counts. Each finding includes its group; row-level findings retain **zero-based original row indices** (CSV header excluded).
- `--format csv` or `--format json` overrides file extension detection; `-` reads stdin (JSON default).
- JSON output is emitted to stdout even if findings exist. Status 0 = no findings, 1 = findings, 2 = invalid input or output failure.

Legacy JSON still works without extra options:

```bash
python ohlcv_integrity.py example.json
```

## Limitations and privacy

This is a data-quality tool, not an exchange calendar or source of market data. It does not detect missing bars outside the first/last observed timestamp, validate session labels, infer real trading hours, verify whether a flat bar is a true no-trade period, or distinguish exchange halts from missing source data. The timestamps must represent comparable bar starts or closes consistently. Negative prices can be valid for some markets and are not rejected merely on sign.

A clean report is not proof that a dataset is complete or appropriate for any financial purpose. The CLI reads the dataset in memory and is intended for bounded audit batches. Large datasets should be partitioned by instrument and session. HTML/SVG reports contain grouping keys and finding timestamps, so keep reports private for proprietary data. They embed no external assets, scripts, telemetry or credentials. Use only authorized market-data sources. No investment advice, order routing, or trade execution.

## Development

```bash
python -m unittest discover -v
```

Tests cover backwards-compatible JSON behavior, CSV ingestion, equal instants, grouped sessions, deterministic output, CLI exit codes, error handling, and HTML/SVG injection safety.

**Contributions welcome:** real-world input conventions, reproducible edge-case fixtures (without proprietary data), and exchange-session-aware use cases.

MIT licensed.
