"""Export formatters for approved scripts (markdown, txt, json)."""
from __future__ import annotations

from typing import Any

TEST_DATA_BANNER = (
    "TEST DATA — Contains fictional fixture records. Do not present to visitors."
)

LABEL_DISPLAY = {
    "documented": "Documented",
    "local_tradition": "Local tradition",
    "conflicts_with_record": "Conflicts with record",
    "unverified": "Unverified",
}


def render_export_markdown(script: dict[str, Any]) -> str:
    lines: list[str] = []
    if script.get("has_fixture_evidence"):
        lines.extend([f"> **{TEST_DATA_BANNER}**", ""])
    lines.append(f"# {script['title']}")
    lines.append(
        f"Site: `{script['site_id']}` | Language: `{script['language']}` | Status: `{script['status']}`"
    )
    if script.get("approved_at"):
        lines.append(f"Approved: `{script['approved_at']}`")
    lines.append("")

    citations: dict[str, dict[str, Any]] = {}
    for sent in script.get("sentences", []):
        lines.append(f"## Sentence {sent['sentence_index'] + 1} ({sent['summary_label']})")
        for claim in sent.get("claims", []):
            label_text = LABEL_DISPLAY.get(claim["label"], claim["label"])
            text = claim.get("rewrite_text") or claim["claim_text"]
            cit = claim.get("citation")
            if cit:
                ref = cit["record_ref"]
                citations[ref] = cit
                lines.append(f"- **[{label_text}]** {text} _(ref: `{ref}`)_")
            else:
                lines.append(f"- **[{label_text}]** {text}")
        lines.append("")

    if citations:
        lines.append("## Citations")
        for ref, cit in citations.items():
            locator = cit.get("source_url") or cit.get("archive_ref") or ""
            lines.append(
                f"- **`{ref}`** — {cit['source_name']} ({locator}) | "
                f"reviewed: `{cit['last_reviewed']}` | sha256: `{cit['sha256']}`"
            )
            lines.append(f"  > {cit['excerpt']}")
    return "\n".join(lines).strip() + "\n"


def render_export_txt(script: dict[str, Any]) -> str:
    lines: list[str] = []
    if script.get("has_fixture_evidence"):
        lines.extend([TEST_DATA_BANNER, ""])
    lines.append(f"{script['title']} ({script['site_id']} / {script['language']})")
    lines.append("-" * 60)
    lines.append("")
    citations: dict[str, dict[str, Any]] = {}
    for sent in script.get("sentences", []):
        for claim in sent.get("claims", []):
            label_text = LABEL_DISPLAY.get(claim["label"], claim["label"])
            text = claim.get("rewrite_text") or claim["claim_text"]
            cit = claim.get("citation")
            if cit:
                citations[cit["record_ref"]] = cit
                lines.append(f"[{label_text}] {text} ({cit['record_ref']})")
            else:
                lines.append(f"[{label_text}] {text}")
        lines.append("")
    if citations:
        lines.append("CITATIONS")
        for ref, cit in citations.items():
            locator = cit.get("source_url") or cit.get("archive_ref") or ""
            lines.append(
                f"* {ref}: {cit['source_name']} ({locator}) | "
                f"reviewed {cit['last_reviewed']} | sha256 {cit['sha256']}"
            )
    return "\n".join(lines).strip() + "\n"
