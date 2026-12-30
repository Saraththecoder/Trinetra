"""Tests for Trinetra evaluation runner (eval/run_eval.py)."""
from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL_SCRIPT = ROOT / "eval" / "run_eval.py"
FIXTURE_RECORDS = ROOT / "data" / "fixtures" / "fictional_records.csv"
FIXTURE_EVAL = ROOT / "data" / "eval" / "fixture_smoke_test.csv"


def _load_eval_module():
    spec = importlib.util.spec_from_file_location("run_eval", EVAL_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_fixture_smoke_eval_reports_metrics_and_gate_not_met():
    mod = _load_eval_module()
    records = mod.load_records_csv(FIXTURE_RECORDS)
    with FIXTURE_EVAL.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    report = mod.evaluate(rows, records, allow_fixtures=True)
    assert report["total_sentences"] == 5
    assert report["real_sentences"] == 0
    assert report["fixture_sentences"] == 5
    assert report["false_documented_count"] == 0
    assert report["unverified_count"] == 2
    assert report["unverified_share"] == 0.4
    assert report["per_label"]["documented"]["precision"] == 1.0
    assert report["per_label"]["documented"]["recall"] == 1.0
    # Fixture rows can NEVER satisfy the release gate!
    assert report["release_gate"]["status"] == "NOT MET"


def test_eval_detects_false_documented_and_fails_gate():
    mod = _load_eval_module()
    records = mod.load_records_csv(FIXTURE_RECORDS)
    rows = [
        {
            "site_id": "tiruvannamalai",
            "language": "en",
            "sentence": "The fictional Clocktower of Exampleton was completed in 1895.",
            "expected_label": "unverified",
            "is_fixture": "false",
        }
    ]
    report = mod.evaluate(rows, records, allow_fixtures=True)
    assert report["false_documented_count"] == 1
    assert report["release_gate"]["status"] == "NOT MET"
