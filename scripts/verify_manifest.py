"""Verify data/manifest.json SHA-256 hashes (stdlib only).

Usage:
  python scripts/verify_manifest.py          # verify all files in data/manifest.json
  python scripts/verify_manifest.py --update # recompute and write hashes (dev only)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "data" / "manifest.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def verify() -> int:
    if not MANIFEST_PATH.exists():
        print(f"ERROR: manifest not found at {MANIFEST_PATH}", file=sys.stderr)
        return 1
    manifest = load_manifest()
    files = manifest.get("files", [])
    if not files:
        print("ERROR: manifest has no file entries", file=sys.stderr)
        return 1

    failures = 0
    for entry in files:
        rel = entry["path"]
        expected = entry["sha256"]
        target = ROOT / rel
        if not target.exists():
            print(f"FAIL: missing {rel}", file=sys.stderr)
            failures += 1
            continue
        actual = sha256_file(target)
        if actual != expected:
            print(f"FAIL: hash mismatch for {rel}\n  expected: {expected}\n  actual:   {actual}", file=sys.stderr)
            failures += 1
        else:
            print(f"OK: {rel} ({actual[:12]}...)")

    if failures:
        print(f"Manifest verification failed: {failures} error(s).", file=sys.stderr)
        return 1
    print(f"Manifest verified: {len(files)} file(s) OK.")
    return 0


def update() -> int:
    manifest = load_manifest()
    for entry in manifest.get("files", []):
        target = ROOT / entry["path"]
        if not target.exists():
            print(f"ERROR: cannot hash missing file {entry['path']}", file=sys.stderr)
            return 1
        entry["sha256"] = sha256_file(target)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {MANIFEST_PATH}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Trinetra SHA-256 data manifest.")
    parser.add_argument("--update", action="store_true", help="Recompute hashes in data/manifest.json")
    args = parser.parse_args()
    return update() if args.update else verify()


if __name__ == "__main__":
    raise SystemExit(main())
