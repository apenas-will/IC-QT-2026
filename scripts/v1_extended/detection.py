#!/usr/bin/env python3
"""Deteccao textual (BoW/TF-IDF) no V1 publicado e na errata V1-E, com estatistica robusta.

Reproduz os 8 pipelines do artigo (``notebooks/trojan_detection_bow_tfidf.ipynb``): mesmo
``token_pattern``, uni e bigramas, LR/MNB/CNB/LinearSVC e subamostragem so no treino.
Avalia quatro cenarios:

1. ``v1_paper``: V1 publicado, GroupKFold por ``base_circuit_id`` (como no artigo);
2. ``v1_logical``: V1 publicado nos mesmos 484 pares da errata, agrupado por grupo logico;
3. ``v1e``: errata (posicao corrigida e trojan no vocabulario do golden), grupo logico;
4. ``v1e_consistent``: V1-E so com infectados que nao introduzem nome de porta novo.

Validacao: GroupKFold 5 x ``--repeats`` (grupos embaralhados a cada repeticao). Intervalos
de 95% pelo t corrigido de Nadeau-Bengio. Linhas de base: regra trivial de tokens e
classificador estratificado. Tambem calcula recall a FPR fixa e recall por faixa de TVD
exata, porta e modo.

Uso:
  python scripts/v1_extended/detection.py --repeats 5
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import warnings
from pathlib import Path

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402
from sklearn.base import clone  # noqa: E402
from sklearn.exceptions import ConvergenceWarning  # noqa: E402
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import (  # noqa: E402
    accuracy_score, balanced_accuracy_score, f1_score, precision_score, recall_score, roc_auc_score,
)
from sklearn.model_selection import GroupKFold  # noqa: E402
from sklearn.naive_bayes import ComplementNB, MultinomialNB  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.svm import LinearSVC  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from analyze_v1_limitations import TRIVIAL_RULE_TOKENS, _resolve  # noqa: E402

warnings.filterwarnings("ignore", category=ConvergenceWarning)
TOKEN_PATTERN = r"(?u)\b[\w./()+,\-]+\b"
RANDOM_STATE = 42
N_SPLITS = 5
METRICS = ["accuracy", "balanced_accuracy", "f1_macro", "precision", "recall", "f1", "roc_auc",
           "recall_at_fpr_01", "recall_at_fpr_05"]


def pipelines() -> dict[str, Pipeline]:
    vectorizers = {
        "BoW": CountVectorizer(token_pattern=TOKEN_PATTERN, lowercase=True, ngram_range=(1, 2), min_df=1),
        "TF-IDF": TfidfVectorizer(token_pattern=TOKEN_PATTERN, lowercase=True, ngram_range=(1, 2), min_df=1),
    }
    classifiers = {
        "LogisticRegression": LogisticRegression(class_weight="balanced", max_iter=1000, random_state=RANDOM_STATE),
        "MultinomialNB": MultinomialNB(),
        "ComplementNB": ComplementNB(),
        "LinearSVC": LinearSVC(class_weight="balanced", random_state=RANDOM_STATE),
    }
    return {f"{v} + {c}": Pipeline([("vectorizer", vec), ("classifier", clf)])
            for v, vec in vectorizers.items() for c, clf in classifiers.items()}


def scores(model, x) -> np.ndarray:
    if hasattr(model, "predict_proba"):
        return model.predict_proba(x)[:, 1]
    return model.decision_function(x)


def recall_at_fpr(y: np.ndarray, s: np.ndarray, fpr: float) -> float:
    negatives = s[y == 0]
    if len(negatives) == 0:
        return float("nan")
    threshold = np.quantile(negatives, 1 - fpr)
    return float(np.mean(s[y == 1] > threshold))


def fold_metrics(y, pred, s) -> dict[str, float]:
    return {
        "accuracy": accuracy_score(y, pred), "balanced_accuracy": balanced_accuracy_score(y, pred),
        "f1_macro": f1_score(y, pred, average="macro", zero_division=0),
        "precision": precision_score(y, pred, zero_division=0), "recall": recall_score(y, pred, zero_division=0),
        "f1": f1_score(y, pred, zero_division=0),
        "roc_auc": roc_auc_score(y, s) if len(np.unique(y)) == 2 else float("nan"),
        "recall_at_fpr_01": recall_at_fpr(y, s, 0.01), "recall_at_fpr_05": recall_at_fpr(y, s, 0.05),
    }


def undersample(x: pd.Series, y: pd.Series, seed: int) -> tuple[pd.Series, pd.Series]:
    frame = pd.DataFrame({"text": x.to_numpy(), "label": y.to_numpy()})
    n = frame.label.value_counts().min()
    parts = [g.sample(n=n, random_state=seed) for _, g in frame.groupby("label")]
    balanced = pd.concat(parts, ignore_index=True).sample(frac=1, random_state=seed).reset_index(drop=True)
    return balanced.text, balanced.label


def load_scenarios(args) -> dict[str, pd.DataFrame]:
    v1 = pd.read_csv(args.v1_dir / "metadata.csv")
    v1["path"] = [_resolve(args.v1_dir, p) for p in np.where(v1.variant_type == "golden", v1.original_path, v1.infected_path)]
    erratum = pd.read_csv(args.erratum_dir / "metadata_erratum.csv")
    erratum["path"] = [args.erratum_dir / p for p in np.where(erratum.variant_type == "golden", erratum.original_path,
                                                             erratum.infected_path)]
    erratum["novel"] = erratum.novel_gate_names.fillna("[]").map(lambda s: bool(json.loads(s)))
    group_of_pair = erratum.drop_duplicates("pair_id").set_index("pair_id").logical_group_id
    v1["logical_group_id"] = v1.pair_id.map(group_of_pair)
    for frame in (v1, erratum):
        frame["text"] = [Path(p).read_text(encoding="utf-8", errors="ignore") for p in frame.path]
        frame["label"] = frame.label.astype(int)
    keep = set(erratum.pair_id)
    consistent_pairs = set(erratum[(erratum.variant_type == "infected") & ~erratum.novel].pair_id)
    consistent = erratum[((erratum.variant_type == "golden") & erratum.pair_id.isin(consistent_pairs))
                         | ((erratum.variant_type == "infected") & ~erratum.novel)]
    return {
        "v1_paper": v1.assign(group=v1.base_circuit_id.astype(str)),
        "v1_logical": v1[v1.pair_id.isin(keep)].assign(group=lambda d: d.logical_group_id),
        "v1e": erratum.assign(group=erratum.logical_group_id),
        "v1e_consistent": consistent.assign(group=consistent.logical_group_id),
    }


def token_rule(frame: pd.DataFrame) -> dict[str, float]:
    names = frame.text.map(lambda t: {m.group(1) for m in re.finditer(r"(?m)^\s*([a-z_][a-z0-9_]*)\b", t)})
    pred = names.map(lambda n: bool(n & TRIVIAL_RULE_TOKENS)).astype(int).to_numpy()
    y = frame.label.to_numpy()
    return {"balanced_accuracy": balanced_accuracy_score(y, pred), "recall": recall_score(y, pred),
            "specificity": recall_score(y, pred, pos_label=0)}


def _run_fold(x: pd.Series, y: pd.Series, sample_ids: np.ndarray, train: np.ndarray, test: np.ndarray,
              scenario: str, rep: int, fold: int) -> tuple[list[dict], list[pd.DataFrame]]:
    x_train, y_train = undersample(x.iloc[train], y.iloc[train], RANDOM_STATE + fold + 100 * rep)
    rows, oof = [], []
    for name, pipeline in pipelines().items():
        model = clone(pipeline).fit(x_train, y_train)
        s = scores(model, x.iloc[test])
        pred = model.predict(x.iloc[test])
        rows.append({"scenario": scenario, "pipeline": name, "repeat": rep, "fold": fold,
                     "n_train": len(x_train), "n_test": len(test), **fold_metrics(y.iloc[test].to_numpy(), pred, s)})
        if rep == 0:
            oof.append(pd.DataFrame({"scenario": scenario, "pipeline": name, "sample_id": sample_ids[test],
                                     "y_true": y.iloc[test].to_numpy(), "y_pred": pred, "y_score": s}))
    return rows, oof


def evaluate(frame: pd.DataFrame, scenario: str, repeats: int, jobs: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    from joblib import Parallel, delayed

    frame = frame.reset_index(drop=True)
    x, y, groups = frame.text, frame.label, frame.group.to_numpy()
    tasks = []
    for rep in range(repeats):
        # repeticao 0 = GroupKFold deterministico (o do artigo); as demais embaralham os grupos
        splitter = GroupKFold(n_splits=N_SPLITS, shuffle=rep > 0, random_state=rep if rep > 0 else None)
        for fold, (train, test) in enumerate(splitter.split(x, y, groups), start=1):
            tasks.append((train, test, rep, fold))
    results = Parallel(n_jobs=jobs)(
        delayed(_run_fold)(x, y, frame.sample_id.to_numpy(), train, test, scenario, rep, fold)
        for train, test, rep, fold in tasks
    )
    rows = [row for fold_rows, _ in results for row in fold_rows]
    oof = [part for _, parts in results for part in parts]
    return pd.DataFrame(rows), pd.concat(oof, ignore_index=True)


def nadeau_bengio(values: np.ndarray, n_train: float, n_test: float) -> tuple[float, float, float]:
    k = len(values)
    mean, var = float(np.mean(values)), float(np.var(values, ddof=1))
    se = np.sqrt((1 / k + n_test / n_train) * var)
    t = stats.t.ppf(0.975, k - 1)
    return mean, mean - t * se, mean + t * se


def summarize(folds: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (scenario, name), sub in folds.groupby(["scenario", "pipeline"]):
        row = {"scenario": scenario, "pipeline": name, "k": len(sub)}
        for metric in METRICS:
            mean, lo, hi = nadeau_bengio(sub[metric].to_numpy(), sub.n_train.mean(), sub.n_test.mean())
            row.update({metric: mean, f"{metric}_ci_low": lo, f"{metric}_ci_high": hi})
        rows.append(row)
    return pd.DataFrame(rows).sort_values(["scenario", "balanced_accuracy"], ascending=[True, False])


def compare_scenarios(folds: pd.DataFrame, metric: str = "balanced_accuracy") -> pd.DataFrame:
    """Diferenca original -> errata por pipeline (folds independentes: IC de Welch sobre as medias)."""
    rows = []
    for name, sub in folds.groupby("pipeline"):
        for a, b in (("v1_paper", "v1e"), ("v1_logical", "v1e"), ("v1e", "v1e_consistent")):
            xa = sub[sub.scenario == a][metric].to_numpy()
            xb = sub[sub.scenario == b][metric].to_numpy()
            if len(xa) and len(xb):
                test = stats.ttest_ind(xa, xb, equal_var=False)
                rows.append({"pipeline": name, "from": a, "to": b, "mean_from": xa.mean(), "mean_to": xb.mean(),
                             "difference": xb.mean() - xa.mean(), "p_welch": float(test.pvalue)})
    return pd.DataFrame(rows)


def recall_breakdown(oof: pd.DataFrame, impact: pd.DataFrame, erratum: pd.DataFrame, best: dict[str, str]) -> pd.DataFrame:
    rows = []
    meta = erratum[erratum.variant_type == "infected"].set_index("sample_id")[["gate", "mode", "logical_group_id"]]
    for scenario, version in (("v1_logical", "v1"), ("v1e", "v1e")):
        pred = oof[(oof.scenario == scenario) & (oof.pipeline == best[scenario]) & (oof.y_true == 1)]
        tvd = impact[impact.version == version].set_index("sample_id").tvd_exact
        data = pred.set_index("sample_id").join(tvd).join(meta, how="left").dropna(subset=["tvd_exact"])
        data["tvd_band"] = pd.cut(data.tvd_exact, [-1e-12, 1e-12, 0.1, 0.5, 1.0 + 1e-9],
                                  labels=["0 (invisível)", "(0; 0,1]", "(0,1; 0,5]", "(0,5; 1]"])
        for column in ("tvd_band", "gate", "mode"):
            for level, sub in data.groupby(column, observed=True):
                rows.append({"scenario": scenario, "pipeline": best[scenario], "by": column, "level": str(level),
                             "n": len(sub), "recall": float((sub.y_pred == 1).mean())})
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--v1-dir", type=Path, default=ROOT / "results/datasets/dataset_trojan_final/full")
    parser.add_argument("--erratum-dir", type=Path, default=ROOT / "results/datasets/dataset_trojan_v1e/full")
    parser.add_argument("--impact", type=Path, default=ROOT / "results/v1_extended/exact_impact.csv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results/v1_extended/detection")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)

    scenarios = load_scenarios(args)
    baselines = {name: {"n": len(frame), "infected": int(frame.label.sum()), "groups": int(frame.group.nunique()),
                        "token_rule": token_rule(frame)} for name, frame in scenarios.items()}
    fold_frames, oof_frames = [], []
    for name, frame in scenarios.items():
        print(f"scenario {name}: {len(frame)} samples, {frame.group.nunique()} groups", flush=True)
        folds, oof = evaluate(frame, name, args.repeats, args.jobs)
        fold_frames.append(folds)
        oof_frames.append(oof)
    folds = pd.concat(fold_frames, ignore_index=True)
    oof = pd.concat(oof_frames, ignore_index=True)
    folds.to_csv(out / "metrics_by_fold.csv", index=False)
    oof.to_csv(out / "oof_predictions_repeat0.csv", index=False)
    summary = summarize(folds)
    summary.to_csv(out / "summary.csv", index=False)
    comparisons = compare_scenarios(folds)
    comparisons.to_csv(out / "scenario_comparisons.csv", index=False)
    best = {s: summary[summary.scenario == s].iloc[0].pipeline for s in scenarios}
    impact = pd.read_csv(args.impact)
    erratum = pd.read_csv(args.erratum_dir / "metadata_erratum.csv")
    breakdown = recall_breakdown(oof, impact, erratum, best)
    breakdown.to_csv(out / "recall_breakdown.csv", index=False)
    (out / "baselines.json").write_text(json.dumps({"scenarios": baselines, "best_pipeline": best}, indent=2),
                                        encoding="utf-8")

    view = summary[["scenario", "pipeline", "balanced_accuracy", "balanced_accuracy_ci_low", "balanced_accuracy_ci_high",
                    "roc_auc", "recall", "recall_at_fpr_05"]]
    print(view.round(3).to_string(index=False))
    print(json.dumps(baselines, indent=1))


if __name__ == "__main__":
    main()
