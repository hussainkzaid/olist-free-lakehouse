"""Daily Slack summary: pipeline health + AI risk, posted with a free Slack incoming webhook.

Runs in GitHub Actions after the daily job (see .github/workflows/daily-summary.yml), so it does not
depend on Databricks Free Edition's limited outbound internet. Uses the same secrets as the deploy
workflow; SLACK_WEBHOOK_URL is optional (without it the summary is only printed in the run log). Create the webhook: api.slack.com/apps > Create app > Incoming Webhooks.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request

QUERIES = {
    "dq": "SELECT table_name, quarantine_pct FROM {c}.gold.v_dq_health WHERE run_ts = (SELECT MAX(run_ts) FROM {c}.gold.v_dq_health)",
    "risk": "SELECT risk_band, COUNT(*) AS n FROM {c}.gold.v_open_order_risk GROUP BY risk_band",
    "fresh": "SELECT TIMESTAMPDIFF(HOUR, MAX(source_ingested_at), CURRENT_TIMESTAMP()) AS hours FROM {c}.gold.fact_sales",
}


def build_message(dq: dict[str, float], risk: dict[str, int], hours_since_load: float,
                  max_quarantine_pct: float = 2.0, max_hours: float = 26.0) -> dict:
    """Slack message (Block Kit). Pure function so it can be unit-tested."""
    worst_table, worst = max(dq.items(), key=lambda kv: kv[1]) if dq else ("-", 0.0)
    problems = []
    if worst > max_quarantine_pct:
        problems.append(f"{worst_table}: {worst:.2f}% of rows quarantined")
    if hours_since_load > max_hours:
        problems.append(f"no new data for {hours_since_load:.0f} hours")
    status = ":red_circle: Needs attention" if problems else ":large_green_circle: All good"
    lines = [f"*Olist pipeline daily report* - {status}",
             f"- Data freshness: last load {hours_since_load:.0f} h ago",
             f"- Worst quarantine rate: {worst_table} {worst:.2f}%",
             f"- Open orders at risk: {risk.get('high', 0)} high, {risk.get('medium', 0)} medium, {risk.get('low', 0)} low"]
    lines += [f"- :warning: {p}" for p in problems]
    return {"text": lines[0], "blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}}]}


def fetch(catalog: str):
    from databricks import sql
    host = os.environ["DATABRICKS_HOST"].replace("https://", "")
    with sql.connect(server_hostname=host, http_path=os.environ["DATABRICKS_HTTP_PATH"],
                     access_token=os.environ["DATABRICKS_TOKEN"]) as conn, conn.cursor() as cur:
        cur.execute(QUERIES["dq"].format(c=catalog)); dq = {r[0]: float(r[1] or 0) for r in cur.fetchall()}  # noqa: E702
        cur.execute(QUERIES["risk"].format(c=catalog)); risk = {r[0]: int(r[1]) for r in cur.fetchall()}  # noqa: E702
        cur.execute(QUERIES["fresh"].format(c=catalog)); hours = float(cur.fetchone()[0] or 0)  # noqa: E702
    return dq, risk, hours


def post(webhook: str, message: dict) -> None:
    req = urllib.request.Request(webhook, data=json.dumps(message).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        if r.status != 200:
            sys.exit(f"Slack returned {r.status}")


if __name__ == "__main__":
    msg = build_message(*fetch(os.environ.get("OLIST_CATALOG", "olist")))
    print(msg["blocks"][0]["text"]["text"])
    if os.environ.get("SLACK_WEBHOOK_URL"):
        post(os.environ["SLACK_WEBHOOK_URL"], msg)
    else:
        print("SLACK_WEBHOOK_URL not set: message printed only")
