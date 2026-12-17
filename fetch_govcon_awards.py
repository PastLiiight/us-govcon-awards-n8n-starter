from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

USASPENDING_SEARCH_URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
USASPENDING_WEB_BASE = "https://www.usaspending.gov/award"
USER_AGENT = "PastLight-GovConAwardsStarter/1.0 (+https://pastlight.dev/)"
APIFY_ACTOR_URL = "https://apify.com/zhengheee/us-govcon-awards-diff"
PASTLIGHT_URL = "https://pastlight.dev/"

SEARCH_FIELDS = [
    "Award ID",
    "Recipient Name",
    "Recipient UEI",
    "Start Date",
    "End Date",
    "Award Amount",
    "Awarding Agency",
    "Awarding Sub Agency",
    "Contract Award Type",
    "Description",
    "naics_code",
    "psc_code",
    "Place of Performance State Code",
    "Place of Performance Country Code",
    "Last Modified Date",
    "Base Obligation Date",
    "generated_internal_id",
]

NAICS_LABELS = {
    "541511": "Custom Computer Programming Services",
    "541512": "Computer Systems Design Services",
    "541513": "Computer Facilities Management Services",
    "541519": "Other Computer Related Services",
    "541330": "Engineering Services",
    "541611": "Administrative & Management Consulting",
    "541715": "R&D in Physical, Engineering & Life Sciences",
    "518210": "Computing Infrastructure & Cloud Hosting",
    "336411": "Aircraft Manufacturing",
    "336414": "Guided Missile & Space Vehicle Manufacturing",
    "334511": "Navigation & Guidance Systems",
    "236220": "Commercial & Institutional Building Construction",
    "561210": "Facilities Support Services",
}

PRIORITY_RANK = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}


def clean_text(val: object) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val)).strip()


def parse_number(val: object) -> float | None:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = clean_text(val).replace("$", "").replace(",", "")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def normalize_date(raw: object) -> str | None:
    text = clean_text(raw)
    if not text:
        return None
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    return m.group(1) if m else text


def days_until_expiration(end_date_str: str | None, today: datetime.date) -> int | None:
    if not end_date_str or not re.match(r"^\d{4}-\d{2}-\d{2}$", end_date_str):
        return None
    try:
        end_dt = datetime.date.fromisoformat(end_date_str)
    except ValueError:
        return None
    return (end_dt - today).days


def compute_snapshot_sha256(record: dict) -> str:
    canonical = {
        "award_id": record["award_id"],
        "generated_internal_id": record["generated_internal_id"],
        "recipient_name": record["recipient_name"],
        "recipient_uei": record["recipient_uei"],
        "award_amount_usd": record["award_amount_usd"],
        "start_date": record["start_date"],
        "end_date": record["end_date"],
        "awarding_agency": record["awarding_agency"],
        "awarding_sub_agency": record["awarding_sub_agency"],
        "naics_code": record["naics_code"],
        "psc_code": record["psc_code"],
        "last_modified_date": record["last_modified_date"],
    }
    payload = json.dumps(canonical, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def classify_signals(record: dict, days_back: int, today: datetime.date) -> tuple[str, list[str]]:
    flags: list[str] = []
    amt = record["award_amount_usd"]
    days_left = record["days_until_expiration"]
    desc = clean_text(record["description"])
    naics = clean_text(record["naics_code"])

    if amt is not None and amt >= 10_000_000:
        flags.append("MEGA_AWARD")
    elif amt is not None and amt >= 1_000_000:
        flags.append("LARGE_AWARD")

    if days_left is not None and 30 <= days_left <= 540:
        flags.append("RECOMPETE_WINDOW")
    if days_left is not None and 0 <= days_left <= 180:
        flags.append("URGENT_RECOMPETE")

    if re.search(r"\b(bridge|extension|option|follow[- ]?on)\b", desc, flags=re.IGNORECASE):
        flags.append("BRIDGE_OR_MOD")

    if re.match(r"^(5415|5182|5417|54133)", naics) or re.search(
        r"\b(cyber|cloud|software|artificial intelligence|zero trust|devsecops|data platform|mainframe|network)\b",
        desc,
        flags=re.IGNORECASE,
    ):
        flags.append("TECH_CYBER_IT")

    ob_date = record.get("base_obligation_date")
    if ob_date and re.match(r"^\d{4}-\d{2}-\d{2}$", ob_date):
        try:
            ob_dt = datetime.date.fromisoformat(ob_date)
            if (today - ob_dt).days <= days_back + 2:
                flags.append("NEW_AWARD")
        except ValueError:
            pass

    priority = "LOW"
    if "MEGA_AWARD" in flags or (
        amt is not None
        and amt >= 1_000_000
        and any(f in flags for f in ("RECOMPETE_WINDOW", "URGENT_RECOMPETE", "BRIDGE_OR_MOD"))
    ):
        priority = "HIGH"
    elif any(f in flags for f in ("LARGE_AWARD", "RECOMPETE_WINDOW", "TECH_CYBER_IT")):
        priority = "MEDIUM"

    return priority, flags


def normalize_row(row: dict, days_back: int, today: datetime.date) -> dict | None:
    generated_id = clean_text(row.get("generated_internal_id"))
    award_id = clean_text(row.get("Award ID") or generated_id)
    if not award_id or not generated_id:
        return None

    naics_code = clean_text(row.get("naics_code") or row.get("NAICS Code")) or None
    naics_desc = clean_text(row.get("NAICS Description")) or (NAICS_LABELS.get(naics_code) if naics_code else None)
    psc_code = clean_text(row.get("psc_code") or row.get("PSC Code")) or None

    start_date = normalize_date(row.get("Start Date"))
    end_date = normalize_date(row.get("End Date"))
    base_ob = normalize_date(row.get("Base Obligation Date"))
    last_mod = clean_text(row.get("Last Modified Date")) or None
    days_left = days_until_expiration(end_date, today)

    record = {
        "award_id": award_id,
        "generated_internal_id": generated_id,
        "recipient_name": clean_text(row.get("Recipient Name")) or "UNKNOWN RECIPIENT",
        "recipient_uei": clean_text(row.get("Recipient UEI")) or None,
        "award_amount_usd": parse_number(row.get("Award Amount")),
        "award_type": clean_text(row.get("Contract Award Type")) or None,
        "awarding_agency": clean_text(row.get("Awarding Agency")) or None,
        "awarding_sub_agency": clean_text(row.get("Awarding Sub Agency")) or None,
        "naics_code": naics_code,
        "naics_description": naics_desc,
        "psc_code": psc_code,
        "description": clean_text(row.get("Description")) or None,
        "start_date": start_date,
        "end_date": end_date,
        "base_obligation_date": base_ob,
        "last_modified_date": last_mod,
        "days_until_expiration": days_left,
        "performance_state": clean_text(row.get("Place of Performance State Code")).upper() or None,
        "performance_country": clean_text(row.get("Place of Performance Country Code")).upper() or None,
        "priority": "LOW",
        "signal_flags": [],
        "award_url": f"{USASPENDING_WEB_BASE}/{urllib.parse.quote(generated_id, safe='')}",
    }
    priority, flags = classify_signals(record, days_back, today)
    record["priority"] = priority
    record["signal_flags"] = flags
    record["snapshot_sha256"] = compute_snapshot_sha256(record)
    return record


def post_json_with_retry(url: str, payload: dict, timeout: float = 25.0, attempts: int = 3) -> dict:
    body = json.dumps(payload).encode("utf-8")
    last_err: Exception | None = None
    for attempt in range(1, attempts + 1):
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code in {429, 500, 502, 503, 504} and attempt < attempts:
                time.sleep(0.9 * attempt)
                continue
            raise
        except urllib.error.URLError as exc:
            last_err = exc
            if attempt < attempts:
                time.sleep(0.9 * attempt)
                continue
            raise
    raise RuntimeError(f"USAspending request failed: {last_err}")


def fetch_awards(
    days_back: int = 30,
    min_amount: int = 250_000,
    naics_codes: list[str] | None = None,
    keywords: list[str] | None = None,
    states: list[str] | None = None,
    new_awards_only: bool = True,
    recompete_only: bool = False,
    limit: int = 30,
    timeout: float = 25.0,
) -> tuple[list[dict], dict]:
    days_back = max(1, min(365, int(days_back)))
    min_amount = max(0, int(min_amount))
    limit = max(1, min(200, int(limit)))
    today = datetime.datetime.now(datetime.timezone.utc).date()
    start_date = (today - datetime.timedelta(days=days_back)).isoformat()
    end_date = today.isoformat()

    time_entry: dict[str, object] = {"start_date": start_date, "end_date": end_date}
    if new_awards_only:
        time_entry["date_type"] = "new_awards_only"

    filters: dict[str, object] = {
        "time_period": [time_entry],
        "award_type_codes": ["A", "B", "C", "D"],
    }
    if min_amount > 0:
        filters["award_amounts"] = [{"lower_bound": min_amount}]
    if naics_codes:
        filters["naics_codes"] = {"require": naics_codes}
    if keywords:
        filters["keywords"] = keywords
    if states:
        filters["place_of_performance_locations"] = [{"country": "USA", "state": s} for s in states]

    page_size = 100 if recompete_only else min(100, max(25, limit))
    max_pages = 4 if recompete_only else min(4, (limit + page_size - 1) // page_size + 1)

    collected: list[dict] = []
    seen: set[str] = set()

    for page in range(1, max_pages + 1):
        if len(collected) >= limit:
            break
        payload = {
            "fields": SEARCH_FIELDS,
            "filters": filters,
            "page": page,
            "limit": page_size,
            "sort": "Award Amount",
            "order": "desc",
        }
        data = post_json_with_retry(USASPENDING_SEARCH_URL, payload, timeout=timeout)
        rows = data.get("results") or []
        if not rows:
            break
        for row in rows:
            rec = normalize_row(row, days_back, today)
            if not rec or rec["generated_internal_id"] in seen:
                continue
            seen.add(rec["generated_internal_id"])
            if recompete_only and "RECOMPETE_WINDOW" not in rec["signal_flags"]:
                continue
            collected.append(rec)
            if len(collected) >= limit:
                break
        if not (data.get("page_metadata") or {}).get("hasNext") or len(rows) < page_size:
            break

    collected.sort(
        key=lambda r: (
            PRIORITY_RANK.get(r["priority"], 0),
            r["award_amount_usd"] or 0.0,
            r["award_id"],
        ),
        reverse=True,
    )

    total_usd = round(sum((r["award_amount_usd"] or 0.0) for r in collected), 2)
    summary = {
        "returned_records": len(collected),
        "mega_award_count": sum(1 for r in collected if "MEGA_AWARD" in r["signal_flags"]),
        "recompete_window_count": sum(1 for r in collected if "RECOMPETE_WINDOW" in r["signal_flags"]),
        "high_priority_count": sum(1 for r in collected if r["priority"] == "HIGH"),
        "total_award_amount_usd": total_usd,
        "days_back": days_back,
        "min_amount_usd": min_amount,
        "new_awards_only": new_awards_only,
        "queried_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return collected, summary


def format_usd(amount: float | None) -> str:
    if amount is None:
        return "n/a"
    return f"${amount:,.0f}"


def escape_md(text: object) -> str:
    return clean_text(text).replace("|", "\\|")


def render_markdown(records: list[dict], summary: dict) -> str:
    lines = [
        "# US Federal Contract Awards & Recompete Brief",
        "",
        f"- Generated (UTC): `{summary['queried_at_utc']}`",
        f"- Lookback window: `{summary['days_back']}` days | Min award: `{format_usd(summary['min_amount_usd'])}` | New awards only: `{summary['new_awards_only']}`",
        f"- Returned awards: **{summary['returned_records']}** (`{summary['mega_award_count']}` MEGA $10M+, `{summary['recompete_window_count']}` in Recompete Window, `{summary['high_priority_count']}` HIGH priority)",
        f"- Combined obligation value: **{format_usd(summary['total_award_amount_usd'])}**",
        "",
    ]

    if records:
        lines.extend(
            [
                "| Priority | Prime Contractor | Award (USD) | Agency | NAICS | State | End Date (Days Left) | Signals | Award |",
                "| --- | --- | ---: | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for r in records:
            end_str = f"{r['end_date'] or '--'} ({r['days_until_expiration']}d)" if r["days_until_expiration"] is not None else (r["end_date"] or "--")
            signals = ", ".join(r["signal_flags"]) if r["signal_flags"] else "-"
            lines.append(
                f"| **{r['priority']}** | {escape_md(r['recipient_name'])} | {format_usd(r['award_amount_usd'])} | "
                f"{escape_md(r['awarding_agency'] or '--')} | `{escape_md(r['naics_code'] or '--')}` | "
                f"{escape_md(r['performance_state'] or '--')} | {escape_md(end_str)} | `{escape_md(signals)}` | [View]({r['award_url']}) |"
            )
        lines.append("")
    else:
        lines.extend(["No matching federal contract awards found for the selected filters.", ""])

    lines.extend(
        [
            "---",
            f"Run automated daily federal contract & recompete feeds in the cloud (128 MB, n8n/MCP/Clay ready) with the hosted Apify Actor: {APIFY_ACTOR_URL}",
            f"Need custom NAICS/agency capture watchlists or private GovCon BD briefings? Visit {PASTLIGHT_URL}",
        ]
    )
    return "\n".join(lines) + "\n"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fetch_govcon_awards.py",
        description="Fetch live US federal contract awards and recompete windows from the official USAspending.gov API v2.",
    )
    parser.add_argument("--days", type=int, default=30, help="Lookback window in calendar days (1-365).")
    parser.add_argument("--min-amount", type=int, default=250000, help="Minimum USD contract award amount.")
    parser.add_argument("--naics", default="", help="Comma-separated NAICS codes (e.g. 541511,541512,541330).")
    parser.add_argument("--keyword", default="", help="Comma-separated server-side keywords (e.g. cybersecurity,cloud).")
    parser.add_argument("--state", default="", help="Comma-separated 2-letter US state codes (e.g. VA,MD,CA).")
    parser.add_argument("--all-modifications", action="store_true", help="Include older active awards with recent modifications.")
    parser.add_argument("--recompete-only", action="store_true", help="Keep only contracts expiring in 30-540 days.")
    parser.add_argument("--limit", type=int, default=25, help="Maximum deduplicated awards (1-200).")
    parser.add_argument("--json", action="store_true", help="Output structured JSON instead of Markdown.")
    parser.add_argument("--out", default="", help="Optional output file path.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    naics = [re.sub(r"\D", "", p)[:6] for p in args.naics.split(",") if len(re.sub(r"\D", "", p)) >= 2]
    keywords = [clean_text(k) for k in args.keyword.split(",") if clean_text(k)]
    states = [clean_text(s).upper() for s in args.state.split(",") if re.match(r"^[A-Za-z]{2}$", clean_text(s))]

    records, summary = fetch_awards(
        days_back=args.days,
        min_amount=args.min_amount,
        naics_codes=naics or None,
        keywords=keywords or None,
        states=states or None,
        new_awards_only=not args.all_modifications,
        recompete_only=bool(args.recompete_only),
        limit=args.limit,
    )

    if args.json:
        output = json.dumps({"summary": summary, "records": records}, indent=2, ensure_ascii=False) + "\n"
    else:
        output = render_markdown(records, summary)

    if args.out:
        pathlib.Path(args.out).write_text(output, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
