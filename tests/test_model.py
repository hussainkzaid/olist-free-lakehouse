import train
from score import score_frame


def test_training_picks_a_champion_and_beats_random(gold):
    model, summary, test = train.run(gold, valid_start="2018-03-01", test_start="2018-05-01")
    champ = summary["results"][summary["champion"]]
    assert summary["champion"] in train.CANDIDATES
    assert champ["valid"]["roc_auc"] > 0.5           # better than a coin flip, even on the 3,000-order sample
    assert 0 < summary["threshold"] < 1


def test_scoring_open_orders(gold):
    model, summary, _ = train.run(gold, valid_start="2018-03-01", test_start="2018-05-01")
    out = score_frame(model, gold, summary["threshold"])
    assert out["risk_score"].between(0, 1).all()
    assert set(out["risk_band"]) <= {"low", "medium", "high"}
    assert out["order_id"].is_unique


def test_bundled_ml_job_is_up_to_date():
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, str(root / "scripts" / "bundle_ml.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
