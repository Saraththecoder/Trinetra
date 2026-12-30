"""Evaluation runner for Trinetra.

Reads a human-labelled CSV (site_id,language,sentence,expected_label[,is_fixture])
and a reviewed records CSV, runs the verdict engine, and reports:
  - False `documented` count
  - Per-label precision and recall
  - Share left `unverified`
  - Release gate status: requires 0 false `documented` on >= 200 real (non-fixture) sentences.

Usage:
  python eval/run_eval.py \
    --eval-csv data/eval/real_sentences_template.csv \
    --records-csv data/records/reviewed_records.csv \
    --json-out eval/report.json
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.engine.models import RecordInput, VALID_LABELS  # noqa: E402
from app.engine.verdict import check_script  # noqa: E402

LABELS_ORDERED = ("documented", "local_tradition", "conflicts_with_record", "unverified")
MIN_REAL_SENTENCES = 200


def _parse_bool(raw: str | None) -> bool:
    return (raw or "").strip().lower() in {"true", "1", "yes"}


def load_records_csv(path: Path) -> list[RecordInput]:
    records: list[RecordInput] = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f), start=1):
            excerpt = (row.get("excerpt") or "").strip()
            sha = (row.get("sha256") or "").strip().lower()
            if not sha and excerpt:
                sha = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
            aliases = tuple(
                a.strip() for a in (row.get("aliases") or "").split("|") if a.strip()
            )
            records.append(
                RecordInput(
                    id=f"csv-{i}",
                    site_id=(row.get("site_id") or "").strip(),
                    language=(row.get("language") or "en").strip(),
                    record_ref=(row.get("record_ref") or "").strip(),
                    version=1,
                    label=(row.get("label") or "").strip(),
                    claim_text=(row.get("claim_text") or "").strip(),
                    aliases=aliases,
                    source_name=(row.get("source_name") or "").strip(),
                    source_url=(row.get("source_url") or "").strip() or None,
                    archive_ref=(row.get("archive_ref") or "").strip() or None,
                    excerpt=excerpt,
                    licence=(row.get("licence") or "").strip(),
                    reviewer=(row.get("reviewer") or "").strip() or None,
                    last_reviewed=(row.get("last_reviewed") or "").strip() or None,
                    sha256=sha,
                    status="reviewed",
                    is_fixture=_parse_bool(row.get("is_fixture")),
                )
            )
    return records


def evaluate(
    eval_rows: list[dict[str, str]],
    records: list[RecordInput],
    *,
    allow_fixtures: bool = False,
) -> dict[str, Any]:
    total = 0
    real_count = 0
    false_documented = 0
    unverified_pred = 0
    per_label: dict[str, dict[str, int]] = {
        lbl: {"tp": 0, "fp": 0, "fn": 0, "support": 0} for lbl in LABELS_ORDERED
    }
    failures: list[dict[str, str]] = []

    for row in eval_rows:
        sentence = (row.get("sentence") or "").strip()
        expected = (row.get("expected_label") or "").strip()
        site_id = (row.get("site_id") or "").strip()
        language = (row.get("language") or "en").strip()
        is_fixture = _parse_bool(row.get("is_fixture"))

        if not sentence or expected not in VALID_LABELS:
            continue

        total += 1
        if not is_fixture:
            real_count += 1

        res = check_script(
            sentence,
            records=records,
            site_id=site_id,
            language=language,
            allow_fixtures=allow_fixtures,
            live_llm_enabled=False,
        )
        # Conservative sentence-level prediction: mixed claims never round up to documented.
        if not res.sentences:
            predicted = "unverified"
        elif len(res.sentences) == 1:
            predicted = res.sentences[0].summary_label
        else:
            uniq = {s.summary_label for s in res.sentences}
            predicted = next(iter(uniq)) if len(uniq) == 1 else "mixed"

        if predicted == "unverified":
            unverified_pred += 1
        if predicted == "documented" and expected != "documented":
            false_documented += 1
            failures.append(
                {
                    "sentence": sentence,
                    "expected": expected,
                    "predicted": predicted,
                    "reason": "FALSE_DOCUMENTED",
                }
            )

        per_label[expected]["support"] += 1
        if predicted == expected:
            per_label[expected]["tp"] += 1
        else:
            per_label[expected]["fn"] += 1
            if predicted in per_label:
                per_label[predicted]["fp"] += 1

    metrics: dict[str, dict[str, Any]] = {}
    for lbl, c in per_label.items():
        denom_p = c["tp"] + c["fp"]
        denom_r = c["tp"] + c["fn"]
        metrics[lbl] = {
            "support": c["support"],
            "precision": round(c["tp"] / denom_p, 4) if denom_p else None,
            "recall": round(c["tp"] / denom_r, 4) if denom_r else None,
        }

    gate_reasons: list[str] = []
    if real_count < MIN_REAL_SENTENCES:
        gate_reasons.append(
            f"Need at least {MIN_REAL_SENTENCES} real (non-fixture) human-labelled sentences; found {real_count}."
        )
    if false_documented > 0:
        gate_reasons.append(f"Found {false_documented} false Documented verdict(s); must be 0.")
    gate_met = len(gate_reasons) == 0

    return {
        "total_sentences": total,
        "real_sentences": real_count,
        "fixture_sentences": total - real_count,
        "false_documented_count": false_documented,
        "unverified_count": unverified_pred,
        "unverified_share": round(unverified_pred / total, 4) if total else None,
        "per_label": metrics,
        "release_gate": {
            "status": "MET" if gate_met else "NOT MET",
            "min_real_sentences": MIN_REAL_SENTENCES,
            "max_false_documented": 0,
            "reasons": gate_reasons,
        },
        "false_documented_examples": failures[:20],
    }


def _print_report(report: dict[str, Any]) -> None:
    print("Trinetra Evaluation Report")
    print("=" * 40)
    print(f"Total sentences   : {report['total_sentences']}")
    print(f"Real sentences    : {report['real_sentences']}")
    print(f"Fixture sentences : {report['fixture_sentences']}")
    print(f"False Documented  : {report['false_documented_count']}")
    share = report["unverified_share"]
    print(f"Unverified share  : {f'{share * 100:.1f}%' if share is not None else 'N/A'}")
    print("\nPer-label metrics:")
    for lbl in LABELS_ORDERED:
        m = report["per_label"][lbl]
        p = f"{m['precision']:.3f}" if m["precision"] is not None else "n/a"
        r = f"{m['recall']:.3f}" if m["recall"] is not None else "n/a"
        print(f"  {lbl:22s} support={m['support']:3d}  precision={p}  recall={r}")
    gate = report["release_gate"]
    print(f"\nRELEASE GATE: {gate['status']}")
    for reason in gate["reasons"]:
        print(f"  - {reason}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Trinetra against a human-labelled CSV.")
    parser.add_argument("--eval-csv", type=Path, required=True, help="Human-labelled evaluation CSV.")
    parser.add_argument("--records-csv", type=Path, required=True, help="Reviewed records CSV.")
    parser.add_argument("--allow-fixtures", action="store_true", help="Allow is_fixture=true records (smoke tests only).")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional JSON report path.")
    parser.add_argument("--require-gate", action="store_true", help="Exit non-zero if release gate is NOT MET.")
    args = parser.parse_args()

    with args.eval_csv.open(encoding="utf-8-sig", newline="") as f:
        eval_rows = list(csv.DictReader(f))
    records = load_records_csv(args.records_csv)
    report = evaluate(eval_rows, records, allow_fixtures=args.allow_fixtures)
    _print_report(report)

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.require_gate and report["release_gate"]["status"] != "MET":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
