# US Federal Contract Awards & Recompete Radar (CLI + Daily Index + n8n)

Zero-dependency Python 3 CLI, daily auto-updating federal contract leaderboard ([`LIVE-GOVCON-AWARDS.md`](LIVE-GOVCON-AWARDS.md)), and ready-to-import 5-node **n8n** workflow template for tracking multi-million-dollar US federal contract awards, prime-subcontractor teaming opportunities, and upcoming recompete windows directly from the official **USAspending.gov API v2**.

## What Is Included
- **[`LIVE-GOVCON-AWARDS.md`](LIVE-GOVCON-AWARDS.md)**: Refreshed automatically every day at `07:25 UTC` via GitHub Actions with newly obligated `$500K+` federal IT, cybersecurity, software, R&D, and engineering awards (`NAICS 541511–541519, 541330, 541715, 518210`), expiration countdowns, signal tags, and SHA-256 hashes.
- **`fetch_govcon_awards.py`**: Pure Python 3 standard-library CLI (zero `pip install`) querying `api.usaspending.gov/api/v2/search/spending_by_award/` with priority scoring (`MEGA_AWARD`, `RECOMPETE_WINDOW`, `URGENT_RECOMPETE`, `BRIDGE_OR_MOD`, `TECH_CYBER_IT`).
- **`update_index.py`**: Reproducible daily snapshot builder powering `LIVE-GOVCON-AWARDS.md`.
- **`n8n-govcon-award-alert.json`**: 5-node n8n template (`Daily Trigger -> Apify US GovCon Awards Diff -> IF priority == "HIGH" -> Format Alert -> Slack / Webhook POST`).
- **Hosted Cloud Actor (128 MB, zero proxy cost, Clay/n8n/MCP ready)**: [apify.com/zhengheee/us-govcon-awards-diff](https://apify.com/zhengheee/us-govcon-awards-diff)

## Quickstart (CLI)

Requires Python 3.10+ with zero external packages:

```bash
python fetch_govcon_awards.py --days 30 --min-amount 1000000 --naics 541511,541512,541519,541330 --limit 25
```

Export active recompete windows (expiring in 30–540 days) as JSON for Clay, CRM, or database ingestion:

```bash
python fetch_govcon_awards.py --days 60 --min-amount 500000 --recompete-only --limit 30 --json
```

### CLI Options
| Flag | Default | Description |
| --- | --- | --- |
| `--days` | `30` | Lookback window in calendar days (`1` to `365`). |
| `--min-amount` | `250000` | Minimum federal contract award value in USD. |
| `--naics` | `""` | Comma-separated NAICS codes (e.g. `541511,541512,541330`). |
| `--keyword` | `""` | Comma-separated USAspending server-side keywords (e.g. `cybersecurity,cloud`). |
| `--state` | `""` | Comma-separated 2-letter US place-of-performance states (e.g. `VA,MD,CA`). |
| `--all-modifications` | `false` | Include older active awards with recent modifications instead of new awards only. |
| `--recompete-only` | `false` | Return only contracts expiring within `30` to `540` days. |
| `--limit` | `25` | Maximum deduplicated awards (`1` to `200`). |
| `--json` | `false` | Emit structured JSON instead of a Markdown brief. |
| `--out` | `""` | Write output to a file path instead of stdout. |

## Sample JSON Output

```json
{
  "award_id": "205AE927F00010",
  "generated_internal_id": "CONT_AWD_205AE927F00010_2050_2032H523D00007_2050",
  "recipient_name": "INTERNATIONAL BUSINESS MACHINES CORPORATION",
  "recipient_uei": "VV9KH3L99VE3",
  "award_amount_usd": 38888456.71,
  "award_type": "DELIVERY ORDER",
  "awarding_agency": "Department of the Treasury",
  "awarding_sub_agency": "Internal Revenue Service",
  "naics_code": "541519",
  "naics_description": "Other Computer Related Services",
  "psc_code": "DA01",
  "start_date": "2026-12-01",
  "end_date": "2027-06-30",
  "days_until_expiration": 195,
  "performance_state": "WV",
  "priority": "HIGH",
  "signal_flags": ["MEGA_AWARD", "RECOMPETE_WINDOW", "TECH_CYBER_IT", "NEW_AWARD"],
  "award_url": "https://www.usaspending.gov/award/CONT_AWD_205AE927F00010_2050_2032H523D00007_2050",
  "snapshot_sha256": "eb65a27b8a43e559c3ee5fb753e5ad78087e8c5ebd1efd6ca4d0be5c54a8a991"
}
```

## n8n Workflow Import Guide

1. In n8n, open **Workflows -> Import from File** and upload `n8n-govcon-award-alert.json`.
2. Add two n8n environment variables:
   - `APIFY_API_TOKEN`: Your Apify token for calling [apify.com/zhengheee/us-govcon-awards-diff](https://apify.com/zhengheee/us-govcon-awards-diff).
   - `ALERT_WEBHOOK_URL`: Your Slack Incoming Webhook, Discord, Microsoft Teams, or CRM webhook URL.
3. Optional: adjust `naicsCodes`, `agencies`, `states`, or `minAwardAmount` inside the **Run Apify US GovCon Awards Diff** HTTP Request node.
4. Click **Test Workflow** to verify `HIGH` priority federal awards deliver cleanly, then enable **Active** for automated daily GovCon BD alerts.

## Data Source & Compliance
- Queries exclusively official public U.S. Treasury USAspending.gov API v2 endpoints (`api.usaspending.gov`, open government data under 31 U.S.C. § 1122). No API key, login, or proxy needed.
- Not affiliated with or endorsed by the U.S. Department of the Treasury or USAspending.gov.

## Hosted Cloud Monitor & Custom GovCon Briefings
- **Hosted Apify Actor**: [apify.com/zhengheee/us-govcon-awards-diff](https://apify.com/zhengheee/us-govcon-awards-diff)
- **Custom GovCon Capture & Teaming Watchlists**: [pastlight.dev](https://pastlight.dev/)
