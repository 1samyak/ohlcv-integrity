"""Audit OHLCV data locally, from raw CSV/JSON to shareable HTML quality reports."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html import escape
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

REQUIRED = ("timestamp", "open", "high", "low", "close", "volume")
ISSUE_LABELS = {
    "ohlc_order": "Inconsistent OHLC",
    "negative_volume": "Negative volume",
    "unsorted": "Unsorted timestamps",
    "duplicate_timestamp": "Duplicate timestamp",
    "gap": "Long interval",
    "short_interval": "Short interval",
}


def number(value):
    if isinstance(value, bool) or value is None:
        raise ValueError("expected finite number")
    try:
        n = Decimal(str(value))
    except (InvalidOperation, TypeError):
        raise ValueError(f"invalid number: {value!r}") from None
    if not n.is_finite():
        raise ValueError("non-finite number")
    return n


def stamp(value):
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        raise ValueError(f"invalid timestamp: {value!r}") from None
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError("timestamps must include a UTC offset")
    return t.astimezone(timezone.utc)


def group_columns(raw):
    if not isinstance(raw, list) or any(
        not isinstance(field, str) or not field.strip() for field in raw
    ) or len(set(raw)) != len(raw):
        raise ValueError("group_by must be a list of distinct nonblank field names")
    return raw


def audit(data):
    """Preserve the original single-stream JSON API; group_by is opt-in."""
    bars = data["bars"]
    if not isinstance(bars, list):
        raise ValueError("bars must be a list of objects")
    step = data.get("interval_seconds")
    if step is not None and (not isinstance(step, int) or isinstance(step, bool) or step <= 0):
        raise ValueError("interval_seconds must be a positive integer")
    fields = group_columns(data.get("group_by", []))
    groups = defaultdict(list)
    for idx, row in enumerate(bars):
        if not isinstance(row, dict):
            raise ValueError(f"row {idx}: expected object")
        group = []
        for field in fields:
            key = row.get(field)
            if not isinstance(key, str) or not key.strip():
                raise ValueError(f"row {idx}: missing/blank string grouping field {field!r}")
            group.append(key.strip())
        groups[tuple(group)].append((idx, row))
    if not fields:
        groups.setdefault((), [])
    issues, summaries = [], []
    for key, items in sorted(groups.items()):
        group = dict(zip(fields, key))
        group_issues, times = audit_sequence(items, step)
        if fields:
            for issue in group_issues:
                issue["group"] = group.copy()
            summaries.append({
                "key": group,
                "rows": len(items),
                "findings": len(group_issues),
                "first_utc": min(times).isoformat() if times else None,
                "last_utc": max(times).isoformat() if times else None,
            })
        issues.extend(group_issues)
    result = {"rows": len(bars), "issues": issues}
    if fields:
        result["group_by"] = fields
        result["groups"] = summaries
    return result


def audit_sequence(items, step):
    issues, times = [], []
    for idx, row in items:
        try:
            t = stamp(row["timestamp"])
            o, h, l, c, v = (number(row[k]) for k in REQUIRED[1:])
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"row {idx}: {exc}") from None
        times.append(t)
        if l > min(o, c) or h < max(o, c) or l > h:
            issues.append({"row": idx, "type": "ohlc_order"})
        if v < 0:
            issues.append({"row": idx, "type": "negative_volume"})
    if times != sorted(times):
        issues.append({"type": "unsorted"})
    for t, n in sorted(Counter(times).items()):
        if n > 1:
            issues.append({"timestamp": t.isoformat(), "type": "duplicate_timestamp", "count": n})
    if step:
        ordered = sorted(set(times))
        for a, b in zip(ordered, ordered[1:]):
            seconds = (b - a).total_seconds()
            if seconds != step:
                issues.append({
                    "type": "gap" if seconds > step else "short_interval",
                    "after": a.isoformat(),
                    "seconds": seconds,
                })
    return issues, times


def read_csv(source):
    """Read a CSV stream, rejecting duplicate headers and ragged rows."""
    reader = csv.DictReader(source, strict=True)
    headers = reader.fieldnames
    if not headers:
        raise ValueError("missing CSV header")
    if len(set(headers)) != len(headers):
        raise ValueError("duplicate CSV header")
    missing = set(REQUIRED) - set(headers)
    if missing:
        raise ValueError(f"missing CSV columns: {', '.join(sorted(missing))}")
    records = []
    for i, row in enumerate(reader):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"CSV data row {i}: uneven field count")
        records.append(row)
    return {"bars": records}


def _group_label(group):
    return " / ".join(f"{field}: {value}" for field, value in group.items()) or "All bars"


def render_html(result, title="OHLCV integrity audit"):
    """Return one self-contained report. All dynamic text is HTML escaped."""
    e = lambda value: escape(str(value), quote=True)
    issues = result["issues"]
    kinds = Counter(item["type"] for item in issues)
    groups = result.get("groups", [{
        "key": {}, "rows": result["rows"], "findings": len(issues),
        "first_utc": None, "last_utc": None,
    }])
    flagged = sum(g["findings"] > 0 for g in groups)
    status = "Review required" if issues else "No findings"
    status_class = "warn" if issues else "ok"
    counts = "".join(
        f'<li><span>{e(ISSUE_LABELS.get(kind, kind))}</span><strong>{count}</strong>'
        f'<div class="track" aria-hidden="true"><div style="width:{(count * 100) // max(kinds.values())}%"></div></div></li>'
        for kind, count in sorted(kinds.items(), key=lambda x: (-x[1], x[0]))
    ) if kinds else "<li>No findings across the selected streams.</li>"
    group_rows = "".join(
        f'<tr><th scope="row">{e(_group_label(g["key"]))}</th><td>{g["rows"]}</td>'
        f'<td>{g["findings"]}</td><td>{e(g["first_utc"] or "—")}</td>'
        f'<td>{e(g["last_utc"] or "—")}</td>'
        f'<td><span class="badge {"warn" if g["findings"] else "ok"}">'
        f'{"Review" if g["findings"] else "Clean"}</span></td></tr>'
        for g in groups
    ) or '<tr><td colspan="6">No streams found.</td></tr>'
    issue_rows = "".join(
        f'<tr><td>{n}</td><th scope="row">{e(ISSUE_LABELS.get(item["type"], item["type"]))}</th>'
        f'<td>{e(_group_label(item.get("group", {})))}</td>'
        f'<td>{e(item.get("row", "—"))}</td>'
        f'<td>{e(item.get("timestamp", item.get("after", "—")))}</td>'
        f'<td>{e(json.dumps({key: value for key, value in item.items() if key not in {"type","group","row","timestamp","after"}}, sort_keys=True, ensure_ascii=False))}</td></tr>'
        for n, item in enumerate(issues, 1)
    ) or '<tr><td colspan="6">No findings. Verify source coverage before interpreting this as complete data.</td></tr>'
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{e(title)}</title>
<style>
:root{{--ink:#173328;--muted:#445951;--surface:#ffffff;--line:#ceddd6;--accent:#165b43;--warn:#8f341b;--warn-bg:#fff0e8;--ok-bg:#daf0e7}}
*{{box-sizing:border-box}}body{{margin:0;background:#eef4f1;color:var(--ink);font:16px/1.5 system-ui,sans-serif}}
main{{max-width:1220px;margin:auto;padding:clamp(16px,4vw,44px)}}a:focus{{outline:2px solid var(--accent);outline-offset:2px}}
h1{{font-size:clamp(27px,4vw,45px);margin:.15em 0}}h2{{margin:.1em 0 1em;font-size:20px}}p{{margin:.5em 0 1em}}
.eyebrow{{font-size:13px;letter-spacing:.14em;text-transform:uppercase;font-weight:750;color:var(--accent)}}
.muted{{color:var(--muted)}}.badge{{display:inline-block;padding:5px 12px;border:1px solid currentColor;border-radius:20px;font-weight:650;font-size:13px}}
.warn{{color:var(--warn);background:var(--warn-bg)}}.ok{{color:#195740;background:var(--ok-bg)}}
.grid{{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));margin:28px 0}}
.card,section{{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:18px;margin-bottom:14px}}
.metric{{font-size:36px;font-weight:750;line-height:1.2}}.metric-label{{color:var(--muted);font-weight:600}}
ol.breakdown{{padding:0;list-style:none;display:grid;gap:12px}}.breakdown li{{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px;align-items:center}}
.track{{grid-column:1/3;height:12px;background:#e5ede9;border-radius:6px;overflow:hidden}}.track>div{{height:100%;background:var(--accent)}}
.scroll{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;text-align:left;font-size:14px}}caption{{text-align:left;color:var(--muted);padding-bottom:12px}}
th,td{{padding:12px 10px;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}}
thead th{{background:#eef4f1}}tbody th{{min-width:150px}}.footer{{font-size:13px;color:var(--muted);padding-top:12px}}
</style></head>
<body><main>
<header><div class="eyebrow">OHLCV Integrity / Local audit report</div>
<h1>{e(title)}</h1><p class="muted">Inspect data-quality signals before analytics, research or backtesting.</p>
<span class="badge {status_class}">{status}</span></header>
<div class="grid" aria-label="Summary">
<div class="card"><div class="metric">{result["rows"]:,}</div><div class="metric-label">Rows scanned</div></div>
<div class="card"><div class="metric">{len(groups):,}</div><div class="metric-label">Streams audited</div></div>
<div class="card"><div class="metric">{len(issues):,}</div><div class="metric-label">Findings</div></div>
<div class="card"><div class="metric">{flagged:,}</div><div class="metric-label">Streams to review</div></div></div>
<section><h2>Issue breakdown</h2><p class="muted">Each count is a finding, not a count of unique affected rows.</p>
<ol class="breakdown">{counts}</ol></section>
<section><h2>Stream overview</h2><div class="scroll" tabindex="0"><table><caption>Grouping keys and observed UTC range</caption>
<thead><tr><th scope="col">Stream</th><th scope="col">Rows</th><th scope="col">Findings</th><th scope="col">First UTC</th><th scope="col">Last UTC</th><th scope="col">Status</th></tr></thead>
<tbody>{group_rows}</tbody></table></div></section>
<section><h2>Finding details</h2><div class="scroll" tabindex="0"><table><caption>Row indexes are zero-based original data row indexes (CSV header excluded).</caption>
<thead><tr><th scope="col">#</th><th scope="col">Check</th><th scope="col">Stream</th><th scope="col">Row</th><th scope="col">Time / after</th><th scope="col">Details</th></tr></thead>
<tbody>{issue_rows}</tbody></table></div></section>
<footer class="footer">Offline only. No JavaScript, remote assets, tracking or requests. A long interval can indicate a missing bar, quiet trading, a known halt or an incorrect session definition; verify against your source.</footer>
</main></body></html>
'''


def render_svg(result, title="OHLCV integrity audit"):
    """Build a static, reproducible summary image for README or CI artifacts."""
    e = lambda value: escape(str(value), quote=True)
    issues = result["issues"]
    groups = result.get("groups", [{"findings": len(issues)}])
    flagged = sum(g["findings"] > 0 for g in groups)
    kinds = Counter(item["type"] for item in issues)
    metrics = (("Rows scanned", result["rows"]), ("Streams audited", len(groups)),
               ("Findings", len(issues)), ("Streams to review", flagged))
    cards = []
    for index, (label, count) in enumerate(metrics):
        x = 36+index*284
        cards.append(f'<rect x="{x}" y="138" width="270" height="110" rx="12" fill="#ffffff" stroke="#ceddd6"/>'
                     f'<text x="{x+20}" y="178" class="label">{label}</text>'
                     f'<text x="{x+20}" y="223" class="metric">{count:,}</text>')
    rows = []
    for index, (kind, count) in enumerate(sorted(kinds.items(), key=lambda x: (-x[1],x[0]))):
        y=318+index*43
        label=e(ISSUE_LABELS.get(kind,kind))
        width=600*count//max(kinds.values())
        rows.append(f'<text x="64" y="{y+18}" class="label">{label}</text>'
                    f'<rect x="345" y="{y}" width="600" height="24" rx="5" fill="#e5ede9"/>'
                    f'<rect x="345" y="{y}" width="{width}" height="24" rx="5" fill="#165b43"/>'
                    f'<text x="990" y="{y+18}" class="label">{count}</text>')
    if not kinds:
        rows.append('<text x="64" y="345" class="label">No findings in the selected streams.</text>')
    bottom=338+max(1,len(rows))*43
    status="Review required" if issues else "No findings"
    safe_title=e(str(title)[:58])
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{bottom+68}" viewBox="0 0 1200 {bottom+68}" role="img" aria-labelledby="title desc">
<title id="title">{safe_title}</title><desc id="desc">{result["rows"]} data rows, {len(groups)} streams, {len(issues)} findings, {flagged} streams to review.</desc>
<style>.label{{font:17px system-ui,sans-serif;fill:#445951}}.metric{{font:700 38px system-ui,sans-serif;fill:#173328}}.heading{{font:700 33px system-ui,sans-serif;fill:#173328}}.section{{font:650 21px system-ui,sans-serif;fill:#173328}}</style>
<rect width="1200" height="{bottom+68}" rx="20" fill="#eef4f1"/>
<text x="36" y="47" class="label" letter-spacing="2">OHLCV INTEGRITY / LOCAL AUDIT</text>
<text x="36" y="91" class="heading">{safe_title}</text>
<text x="36" y="119" class="label">{status}</text>
{"".join(cards)}
<rect x="36" y="266" width="1122" height="{bottom-248}" rx="12" fill="#ffffff" stroke="#ceddd6"/>
<text x="64" y="299" class="section">Issue breakdown</text>
{"".join(rows)}
<text x="36" y="{bottom+44}" class="label">Counts are findings, not unique affected rows. Offline analysis; no data transmission.</text>
</svg>'''


def write_text_atomic(path, content):
    path = Path(path)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(content)
        name = tmp.name
    try:
        Path(name).replace(path)
    finally:
        Path(name).unlink(missing_ok=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", help="CSV or JSON input file, or - for stdin")
    p.add_argument("--format", choices=("csv", "json"), help="override input format (stdin defaults to JSON)")
    p.add_argument("--interval-seconds", type=int, help="expected interval inside each stream")
    p.add_argument("--group-by", help="comma-separated grouping fields, e.g. instrument,session")
    p.add_argument("--html", metavar="FILE", help="also write an offline HTML audit dashboard")
    p.add_argument("--svg", metavar="FILE", help="also export static chart summary SVG")
    p.add_argument("--title", default="OHLCV integrity audit", help="report title")
    args = p.parse_args(argv)
    try:
        fmt = args.format or ("csv" if args.input != "-" and Path(args.input).suffix.lower() == ".csv" else "json")
        outputs = [Path(value).resolve() for value in (args.html, args.svg) if value]
        if len(outputs) != len(set(outputs)):
            raise ValueError("HTML and SVG outputs must have different paths")
        if args.input != "-" and Path(args.input).resolve() in outputs:
            raise ValueError("report output cannot overwrite input")
        if args.input == "-":
            data = read_csv(sys.stdin) if fmt == "csv" else json.load(sys.stdin)
        else:
            with open(args.input, encoding="utf-8-sig", newline="") as source:
                data = read_csv(source) if fmt == "csv" else json.load(source)
        if not isinstance(data, dict):
            raise ValueError("JSON input must be an object")
        if args.group_by is not None:
            data["group_by"] = [field.strip() for field in args.group_by.split(",")]
        if args.interval_seconds is not None:
            data["interval_seconds"] = args.interval_seconds
        result = audit(data)
        if args.html:
            write_text_atomic(args.html, render_html(result, args.title))
        if args.svg:
            write_text_atomic(args.svg, render_svg(result, args.title))
        print(json.dumps(result, indent=2, sort_keys=True))
        return int(bool(result["issues"]))
    except (ValueError, TypeError, KeyError, InvalidOperation, OSError, OverflowError, csv.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
