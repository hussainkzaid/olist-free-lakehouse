import numpy as np
import pandas as pd

from br_holidays import add_holiday_features, black_friday, easter
from monitor_drift import build_windows, drift_table, psi_categorical, psi_numeric


def test_easter_and_black_friday_dates():
    assert str(easter(2018)) == "2018-04-01"
    assert str(black_friday(2017)) == "2017-11-24"


def test_holiday_window_counts_christmas():
    o = pd.DataFrame({"purchase_ts": pd.to_datetime(["2017-12-20", "2017-06-05"]),
                      "estimated_delivery_date": pd.to_datetime(["2018-01-05", "2017-06-10"])})
    f = add_holiday_features(o)
    assert f.loc[0, "holidays_in_window"] == 2          # Christmas + New Year
    assert f.loc[1, "holidays_in_window"] == 0
    assert f.loc[0, "black_friday_window"] == 0


def test_psi_is_zero_for_same_data_and_large_for_shift():
    rng = np.random.default_rng(0)
    a = pd.Series(rng.normal(0, 1, 5000))
    assert psi_numeric(a, a) < 0.01
    assert psi_numeric(a, pd.Series(rng.normal(2, 1, 5000))) > 0.25
    assert psi_categorical(pd.Series(list("aaab") * 100), pd.Series(list("bbba") * 100)) > 0.25


def test_drift_table_covers_every_feature(gold):
    ref, cur = build_windows(gold, "2018-01-01", "2018-05-01")
    t = drift_table(ref, cur)
    assert len(t) == t["feature"].nunique() and set(t["status"]) <= {"stable", "moderate", "large", "nan"}
