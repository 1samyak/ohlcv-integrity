"""Integration tests for opt-in grouping, CSV input and offline reports."""

from html.parser import HTMLParser
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

from ohlcv_integrity import audit, read_csv, render_html, render_svg

ROOT = Path(__file__).resolve().parent
CLI = ROOT / "ohlcv_integrity.py"


def bar(ts, instrument, session, **kwargs):
    return {"timestamp": ts, "open": 10, "high": 12, "low": 9, "close": 11,
            "volume": 20, "instrument": instrument, "session": session, **kwargs}


class TagParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class ReportingTests(unittest.TestCase):
    def run_cli(self, *args, stdin=None):
        return subprocess.run([sys.executable, str(CLI), *args], input=stdin,
                              capture_output=True, text=True)

    def test_grouped_messy_integration(self):
        with TemporaryDirectory() as td:
            report = Path(td) / "audit.html"
            p = self.run_cli(str(ROOT / "example-messy.csv"), "--group-by", "instrument,session",
                             "--interval-seconds", "60", "--html", str(report))
            self.assertEqual(p.returncode, 1, p.stderr)
            d = json.loads(p.stdout)
            self.assertEqual((d["rows"], len(d["groups"]), len(d["issues"])), (12, 3, 6))
            self.assertEqual({i["type"] for i in d["issues"]},
                             {"ohlc_order", "negative_volume", "unsorted",
                              "duplicate_timestamp", "gap", "short_interval"})
            self.assertEqual([g["findings"] for g in d["groups"]], [6, 0, 0])
            self.assertIn("Review required", report.read_text())
            self.assertIn("Streams to review", report.read_text())

    def test_clean_integration_exit_zero(self):
        p = self.run_cli(str(ROOT / "example-clean.csv"), "--group-by", "instrument,session",
                         "--interval-seconds", "60")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["issues"], [])

    def test_grouping_prevents_overnight_or_symbol_false_positive(self):
        d = {"bars":[bar("2026-01-02T09:00Z", "A", "Fri"),
                      bar("2026-01-02T09:00Z", "B", "Fri"),
                      bar("2026-01-05T09:00Z", "A", "Mon")],
             "interval_seconds": 60, "group_by": ["instrument", "session"]}
        self.assertEqual(audit(d)["issues"], [])
        self.assertEqual(len(audit(d)["groups"]), 3)

    def test_original_row_index_with_grouping(self):
        d = {"bars":[bar("2026-01-02T09:00Z", "B", "Fri"),
                      bar("2026-01-02T09:00Z", "A", "Fri", volume=-5)],
             "group_by":["instrument", "session"]}
        i = audit(d)["issues"][0]
        self.assertEqual((i["row"], i["group"]), (1, {"instrument": "A", "session": "Fri"}))

    def test_json_grouping_matches_csv_output(self):
        with open(ROOT / "example-messy.csv", encoding="utf-8") as file:
            d = read_csv(file)
        d["interval_seconds"] = 60
        d["group_by"] = ["instrument", "session"]
        p = self.run_cli("-", stdin=json.dumps(d))
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout), audit(d))

    def test_csv_stdin(self):
        p = self.run_cli("-", "--format", "csv", "--interval-seconds", "60",
                         stdin="timestamp,open,high,low,close,volume\n2026-01-02T09:00Z,1,2,0.5,1.5,10\n")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout), {"rows": 1, "issues": []})

    def test_bad_csv_header(self):
        with self.assertRaisesRegex(ValueError, "missing CSV columns"):
            read_csv(io.StringIO("timestamp,open,high,low,volume\n"))
        with self.assertRaisesRegex(ValueError, "duplicate CSV header"):
            read_csv(io.StringIO("timestamp,open,high,low,close,volume,volume\n"))

    def test_ragged_csv(self):
        with self.assertRaisesRegex(ValueError, "uneven field count"):
            read_csv(io.StringIO("timestamp,open,high,low,close,volume\n2026-01-02T09:00Z,1,2,1,2\n"))

    def test_cli_bad_group_reports_row(self):
        p = self.run_cli(str(ROOT / "example-clean.csv"), "--group-by", "exchange")
        self.assertEqual(p.returncode, 2)
        self.assertIn("row 0", p.stderr)
        self.assertEqual(p.stdout, "")

    def test_cli_bad_json_and_existing_input_untouched(self):
        p = self.run_cli("-", stdin='{"bars": [}')
        self.assertEqual(p.returncode, 2)
        with TemporaryDirectory() as td:
            file = Path(td) / "bars.json"
            file.write_text('{"bars":[]}')
            p = self.run_cli(str(file), "--html", str(file))
            self.assertEqual(p.returncode, 2)
            self.assertEqual(file.read_text(), '{"bars":[]}')

    def test_output_path_failure(self):
        with TemporaryDirectory() as td:
            p = self.run_cli(str(ROOT / "example.json"), "--html", str(Path(td) / "missing" / "report.html"))
            self.assertEqual(p.returncode, 2)
            self.assertEqual(p.stdout, "")

    def test_xss_and_offline_report(self):
        malicious = "'><img src=x onerror=alert(1)><script>alert(2)</script>"
        result = audit({"group_by":["instrument", "session"], "bars":[
            bar("2026-01-02T09:00Z", malicious, "Fri", volume=-1)]})
        html = render_html(result, malicious)
        parser = TagParser()
        parser.feed(html)
        self.assertNotIn(malicious, html)
        self.assertIn("&lt;script&gt;", html)
        self.assertFalse(any(tag in ("img", "script", "link", "iframe") for tag, attrs in parser.tags))
        self.assertFalse(any(any(key.startswith("on") for key in attrs) for tag, attrs in parser.tags))
        self.assertTrue(any(tag == "meta" and attrs.get("http-equiv") == "Content-Security-Policy"
                            for tag, attrs in parser.tags))
        self.assertTrue(any(tag == "th" and attrs.get("scope") == "col" for tag, attrs in parser.tags))

    def test_deterministic_json_and_html(self):
        with open(ROOT / "example-messy.csv", encoding="utf-8") as file:
            data = read_csv(file)
        data.update(group_by=["instrument","session"], interval_seconds=60)
        a, b = audit(data), audit(data)
        self.assertEqual(a, b)
        self.assertEqual(render_html(a), render_html(b))

    def test_invalid_group_configuration(self):
        for invalid in ("instrument", ["instrument", "instrument"], [""]):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    audit({"bars": [], "group_by": invalid})

    def test_safe_reproducible_svg(self):
        result = audit({"bars":[]})
        unsafe = "<script>alert(1)</script>"
        svg = render_svg(result, unsafe)
        root = ElementTree.fromstring(svg)
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertNotIn(unsafe, svg)
        self.assertFalse(any(el.tag.endswith("script") for el in root.iter()))
        self.assertEqual(svg, render_svg(result, unsafe))

    def test_svg_cli_and_output_collision(self):
        with TemporaryDirectory() as td:
            out = Path(td) / "summary.svg"
            p = self.run_cli(str(ROOT / "example.json"), "--svg", str(out))
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue(out.exists())
            self.assertIn("Rows scanned", out.read_text())
            previous = out.read_text()
            p = self.run_cli(str(ROOT / "example.json"), "--svg", str(out), "--html", str(out))
            self.assertEqual(p.returncode, 2)
            self.assertEqual(out.read_text(), previous)

    def test_empty_group_report(self):
        r = audit({"bars": [], "group_by": ["instrument"]})
        self.assertEqual(r["groups"], [])
        self.assertIn("No streams found", render_html(r))


if __name__ == "__main__":
    unittest.main()
