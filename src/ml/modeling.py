"""Model building and evaluation (scikit-learn; LightGBM when it is installed)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve, recall_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler

from features import CATEGORICAL, FEATURES, LABEL, NUMERIC

try:  # LightGBM is used on Databricks (installed by the job); scikit-learn's equivalent otherwise
    from lightgbm import LGBMClassifier
except ImportError:  # pragma: no cover
    LGBMClassifier = None


def baseline_pipeline() -> Pipeline:
    pre = ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), NUMERIC),
        ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=50), CATEGORICAL),
    ])
    return Pipeline([("pre", pre), ("clf", LogisticRegression(max_iter=2000, class_weight="balanced"))])


def boosted_pipeline(seed: int = 42) -> Pipeline:
    pre = ColumnTransformer([
        ("num", "passthrough", NUMERIC),
        ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1,
                               encoded_missing_value=-1), CATEGORICAL),
    ], verbose_feature_names_out=False)
    n_num = len(NUMERIC)
    if LGBMClassifier is not None:
        clf = LGBMClassifier(n_estimators=600, learning_rate=0.03, num_leaves=31, min_child_samples=50,
                             subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                             class_weight="balanced", random_state=seed, verbose=-1)
    else:
        clf = HistGradientBoostingClassifier(max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
                                             min_samples_leaf=50, l2_regularization=1.0,
                                             categorical_features=list(range(n_num, n_num + len(CATEGORICAL))),
                                             class_weight="balanced", random_state=seed)
    return Pipeline([("pre", pre), ("clf", clf)])


def evaluate(model: Pipeline, X: pd.DataFrame, y: pd.Series, threshold: float | None = None) -> dict:
    p = model.predict_proba(X[FEATURES])[:, 1]
    top10 = p >= np.quantile(p, 0.90)
    m = {
        "roc_auc": roc_auc_score(y, p),
        "pr_auc": average_precision_score(y, p),
        "base_rate": float(y.mean()),
        "recall_top10pct": float(y[top10].sum() / max(y.sum(), 1)),
        "precision_top10pct": float(y[top10].mean()),
    }
    if threshold is not None:
        m["recall_at_threshold"] = recall_score(y, p >= threshold)
    return m


def best_threshold(model: Pipeline, X: pd.DataFrame, y: pd.Series) -> float:
    """Threshold that maximises F1 on validation data: above it an order is flagged 'high risk'."""
    p = model.predict_proba(X[FEATURES])[:, 1]
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec * rec / np.clip(prec + rec, 1e-9, None)
    return float(thr[np.argmax(f1[:-1])])


def time_split(df: pd.DataFrame, valid_start: str, test_start: str):
    """Train on older orders, validate on the next period, test on the newest. Never shuffle time."""
    ts = df["purchase_ts"]
    return (df[ts < valid_start], df[(ts >= valid_start) & (ts < test_start)], df[ts >= test_start])


def fit(model: Pipeline, df: pd.DataFrame) -> Pipeline:
    return model.fit(df[FEATURES], df[LABEL])


def feature_contributions(model: Pipeline, X: pd.DataFrame) -> pd.DataFrame:
    """Per-order contribution of each original feature to the risk score (log-odds scale).

    Logistic regression: coefficient x transformed value, one-hot columns summed back to their feature.
    Tree models: SHAP values when the shap package is installed.
    """
    pre, clf = model.named_steps["pre"], model.named_steps["clf"]
    Z = pre.transform(X[FEATURES])
    Z = Z.toarray() if hasattr(Z, "toarray") else np.asarray(Z, dtype=float)
    names = list(pre.get_feature_names_out())
    if isinstance(clf, LogisticRegression):
        contrib = Z * clf.coef_[0]
    else:
        import shap  # installed in the Databricks ML environment
        sv = shap.TreeExplainer(clf).shap_values(Z)
        contrib = sv[1] if isinstance(sv, list) else sv
    df = pd.DataFrame(contrib, columns=names, index=X.index)
    owner = {}
    for n in names:
        base = n.split("__", 1)[-1]
        owner[n] = next((f for f in FEATURES if base == f or base.startswith(f + "_")), base)
    return df.T.groupby(pd.Series(owner)).sum().T


def top_reasons(model: Pipeline, X: pd.DataFrame, k: int = 3) -> pd.Series:
    """Comma-separated names of the k features pushing each order's risk up the most."""
    c = feature_contributions(model, X)
    return c.apply(lambda r: ", ".join(r[r > 0].sort_values(ascending=False).index[:k]), axis=1)
