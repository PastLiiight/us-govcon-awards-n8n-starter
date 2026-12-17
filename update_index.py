from __future__ import annotations

import argparse
import pathlib
import sys

from fetch_govcon_awards import (
    APIFY_ACTOR_URL,
    PASTLIGHT_URL,
    escape_md,
    fetch_awards,
    format_usd,
)

TECH_NAICS = ["541511", "541512", "541513", "541519", "541330", "541715", "518210"]


def render_live_snapshot(records: list[dict], summary: dict) -> str:
    mega_rows = [r for r in records if "MEGA_AWARD" in r["signal_flags"]]
    recompete_rows = [r for r in records if "RECOMPETE_WINDOW" in r["signal_flags"]]

    lines = [
        "# Live US Federal Tech, Cyber & Engineering Contract Awards Index",
        "",
        "Auto-updated daily snapshot of newly obligated multi-million-dollar US federal IT, software, cybersecurity, R&D, and engineering contract awards from the official **USAspending.gov API v2** (`NAICS 541511, 541512, 541513, 541519, 541330, 541715, 518210`).",
        "",
        f"- **Updated (UTC):** `{summary['queried_at_utc']}`",
        f"- **Lookback Window:** Last `{summary['days_back']}` days (`min >= $500,000`, new contract awards)",
        f"- **Tracked Awards:** `{summary['returned_records']}` | **Mega-Awards ($10M+):** `{len(mega_rows)}` | **Active Recompete Window (30-540d):** `{len(recompete_rows)}`",
        f"- **Combined Obligation Value:** **{format_usd(summary['total_award_amount_usd'])}**",
        f"- **Hosted Apify Actor (128 MB, Pay-Per-Result, n8n/MCP/Clay ready):** [apify.com/zhengheee/us-govcon-awards-diff]({APIFY_ACTOR_URL})",
        f"- **Custom GovCon Capture & Teaming Watchlists:** [pastlight.dev]({PASTLIGHT_URL})",
        "",
        "## Top Newly Obligated Federal Tech & Engineering Awards",
        "",
        "| Priority | Prime Contractor | Award (USD) | Agency / Sub-Agency | NAICS | State | End Date (Days Left) | Signals | SHA-256 | Link |",
        "| --- | --- | ---: | --- | --- | --- | --- | --- | --- | --- |",
    ]

    for r in records:
        agency = r["awarding_agency"] or "--"
        if r["awarding_sub_agency"] and r["awarding_sub_agency"] != r["awarding_agency"]:
            agency = f"{agency} / {r['awarding_sub_agency']}"
        end_cell = (
            f"{r['end_date'] or '--'} ({r['days_until_expiration']}d)"
            if r["days_until_expiration"] is not None
            else (r["end_date"] or "--")
        )
        signals = ", ".join(r["signal_flags"]) if r["signal_flags"] else "-"
        sha_short = r["snapshot_sha256"][:12]
        lines.append(
            f"| **{r['priority']}** | {escape_md(r['recipient_name'])} | {format_usd(r['award_amount_usd'])} | "
            f"{escape_md(agency)} | `{escape_md(r['naics_code'] or '--')}` | {escape_md(r['performance_state'] or '--')} | "
            f"{escape_md(end_cell)} | `{escape_md(signals)}` | `{sha_short}` | [Award]({r['award_url']}) |"
        )

    lines.extend(
        [
            "",
            "## Highlighted Scope Summaries (Top 10 High-Priority Awards)",
            "",
        ]
    )

    for r in records[:10]:
        desc = escape_md(r["description"] or "No scope description provided.")
        if len(desc) > 220:
            desc = desc[:217] + "..."
        lines.append(
            f"- **{escape_md(r['recipient_name'])}** (`{r['award_id']}`, **{format_usd(r['award_amount_usd'])}**, "
            f"{escape_md(r['awarding_agency'] or '--')}, NAICS `{r['naics_code'] or '--'}`): {desc} "
            f"[USAspending]({r['award_url']})"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            f"Automate custom NAICS, agency, state, and recompete alerts via the hosted Apify Actor at [{APIFY_ACTOR_URL}]({APIFY_ACTOR_URL}) or import `n8n-govcon-award-alert.json` into n8n. For private GovCon capture intelligence, visit [{PASTLIGHT_URL}]({PASTLIGHT_URL}).",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="update_index.py")
    parser.add_argument("--output", default="LIVE-GOVCON-AWARDS.md")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--min-amount", type=int, default=500000)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--timeout", type=float, default=25.0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    try:
        records, summary = fetch_awards(
            days_back=args.days,
            min_amount=args.min_amount,
            naics_codes=TECH_NAICS,
            new_awards_only=True,
            limit=args.limit,
            timeout=args.timeout,
        )
    except Exception as exc:
        print(f"error: failed to fetch USAspending awards: {exc}", file=sys.stderr)
        return 1

    if not records:
        print("error: USAspending API returned zero matching awards", file=sys.stderr)
        return 1

    rendered = render_live_snapshot(records, summary)
    output_path = pathlib.Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    previous = output_path.read_text(encoding="utf-8") if output_path.exists() else ""
    if rendered != previous:
        output_path.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"updated {output_path} ({len(records)} awards, {format_usd(summary['total_award_amount_usd'])})")
    else:
        print(f"unchanged {output_path} ({len(records)} awards)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
