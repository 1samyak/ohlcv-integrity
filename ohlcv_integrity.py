"""Validate OHLCV bars, duplicate timestamps and unexpected intraday gaps."""

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from collections import defaultdict, Counter
from bisect import bisect_right
import re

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

def positive(value):
    x = number(value)
    if x <= 0:
        raise ValueError("expected positive number")
    return x

def stamp(value):
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        raise ValueError(f"invalid timestamp: {value!r}") from None
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError("timestamps must include a UTC offset")
    return t.astimezone(timezone.utc)

def day(value):
    return date.fromisoformat(value)

def fmt(value):
    return format(value, "f")


def audit(data):
    bars = data["bars"]
    step = data.get("interval_seconds")
    if step is not None and (not isinstance(step, int) or isinstance(step, bool) or step <= 0):
        raise ValueError("interval_seconds must be a positive integer")
    issues, times = [], []
    for idx, row in enumerate(bars):
        t = stamp(row["timestamp"])
        times.append(t)
        o,h,l,c,v = (number(row[k]) for k in ("open","high","low","close","volume"))
        if l > min(o,c) or h < max(o,c) or l > h:
            issues.append({"row":idx,"type":"ohlc_order"})
        if v < 0:
            issues.append({"row":idx,"type":"negative_volume"})
    if times != sorted(times):
        issues.append({"type":"unsorted"})
    for t,n in sorted(Counter(times).items()):
        if n > 1:
            issues.append({"timestamp":t.isoformat(),"type":"duplicate_timestamp","count":n})
    if step:
        ordered=sorted(set(times))
        for a,b in zip(ordered, ordered[1:]):
            seconds=(b-a).total_seconds()
            if seconds != step:
                issues.append({"type":"gap" if seconds>step else "short_interval",
                               "after":a.isoformat(),"seconds":seconds})
    return {"rows":len(bars),"issues":issues}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", help="JSON input file or - for stdin")
    args = p.parse_args()
    try:
        if args.input == "-":
            data = json.load(sys.stdin)
        else:
            with open(args.input, encoding="utf-8") as source:
                data = json.load(source)
        result = audit(data)
        print(json.dumps(result, indent=2, sort_keys=True))
        return int(bool(result.get("issues")))
    except (ValueError, TypeError, KeyError, InvalidOperation, OSError, OverflowError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    sys.exit(main())
