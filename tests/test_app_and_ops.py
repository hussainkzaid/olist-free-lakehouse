import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "src" / "ops"))

from notify_slack import build_message  # noqa: E402


def test_slack_message_all_good():
    m = build_message({"orders": 0.1, "order_items": 0.0}, {"high": 12, "medium": 30, "low": 200}, 5)
    text = m["blocks"][0]["text"]["text"]
    assert "All good" in text and "12 high" in text


def test_slack_message_flags_problems():
    text = build_message({"order_reviews": 3.5}, {}, 40)["blocks"][0]["text"]["text"]
    assert "Needs attention" in text and "order_reviews" in text and "40 hours" in text


def test_demo_tables_have_dashboard_shapes():
    import data
    t = data.demo_tables()
    assert {"monthly", "categories", "states", "risk", "dq"} <= set(t)
    assert t["risk"]["risk_score"].between(0, 1).all()
    assert (t["monthly"]["revenue"] > 0).all()
    assert set(t["dq"]["table_name"]) == {"orders", "order_items", "order_payments", "order_reviews"}
