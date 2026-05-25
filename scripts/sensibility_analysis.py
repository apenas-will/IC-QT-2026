#!/usr/bin/env python3
"""Run statistical and SHAP sensitivity analysis for trojan insertion results."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from scipy import stats
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from statsmodels.stats.multitest import multipletests


REQUIRED_COLUMNS = {
    "sample_id",
    "mode",
    "gate",
    "qubit",
    "control_qubit",
    "position",
    "is_empty_insert",
    "num_qubits",
    "depth_before",
    "size_before",
    "depth_after",
    "size_after",
    "delta_depth",
    "delta_size",
    "tvd",
    "bc",
    "bd",
}
METRIC_COLUMNS = ["tvd_mean", "bc_mean", "bd_mean"]
PRIMARY_TARGET = "tvd_mean"
NUMERIC_FACTORS = [
    "qubit",
    "control_qubit",
    "position",
    "num_qubits",
    "depth_before",
    "size_before",
    "depth_after",
    "size_after",
    "delta_depth",
    "delta_size",
    "num_clbits",
]
CATEGORICAL_FACTORS = [
    "mode",
    "gate",
    "is_empty_insert",
    "source_dataset",
    "source_topology",
    "source_family",
    "source_subfamily",
    "is_transpiled_variant",
]


@dataclass(frozen=True)
class AnalysisResult:
    output_dir: Path
    n_repetitions: int
    n_samples: int
    model_r2: float
    model_mae: float


def _existing_columns(df: pd.DataFrame, columns: list[str]) -> list[str]:
    return [column for column in columns if column in df.columns]


def _bh_adjust(df: pd.DataFrame, p_col: str = "p_value") -> pd.DataFrame:
    if df.empty or p_col not in df:
        return df
    adjusted = df.copy()
    valid = adjusted[p_col].notna()
    adjusted["p_adjusted_bh"] = np.nan
    adjusted["significant_bh_0_05"] = False
    if valid.any():
        rejected, pvals, _, _ = multipletests(adjusted.loc[valid, p_col], alpha=0.05, method="fdr_bh")
        adjusted.loc[valid, "p_adjusted_bh"] = pvals
        adjusted.loc[valid, "significant_bh_0_05"] = rejected
    return adjusted


def _coerce_bool_like(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series.astype(str)
    return series.fillna("missing").astype(str)


def load_and_aggregate(input_csv: Path) -> pd.DataFrame:
    raw = pd.read_csv(input_csv, low_memory=False)
    missing = sorted(REQUIRED_COLUMNS - set(raw.columns))
    if missing:
        raise ValueError(f"Missing required columns in {input_csv}: {missing}")

    first_columns = [
        column
        for column in [
            "base_circuit_id",
            "pair_id",
            "mode",
            "gate",
            "qubit",
            "control_qubit",
            "position",
            "is_empty_insert",
            "num_qubits",
            "depth_before",
            "size_before",
            "depth_after",
            "size_after",
            "delta_depth",
            "delta_size",
            "shots",
            "source_file_path",
            "source_dataset",
            "source_topology",
            "source_family",
            "source_subfamily",
            "is_transpiled_variant",
            "num_clbits",
        ]
        if column in raw.columns
    ]
    aggregations: dict[str, str | list[str]] = {column: "first" for column in first_columns}
    aggregations.update(
        {
            "tvd": ["mean", "std", "median", "min", "max"],
            "bc": ["mean", "std", "median", "min", "max"],
            "bd": ["mean", "std", "median", "min", "max"],
            "repetition": "count",
        }
    )

    grouped = raw.groupby("sample_id", dropna=False).agg(aggregations)
    grouped.columns = [
        "_".join(part for part in column if part) if isinstance(column, tuple) else column
        for column in grouped.columns
    ]
    grouped = grouped.reset_index()
    grouped = grouped.rename(
        columns={
            "tvd_mean": "tvd_mean",
            "tvd_std": "tvd_std",
            "bc_mean": "bc_mean",
            "bc_std": "bc_std",
            "bd_mean": "bd_mean",
            "bd_std": "bd_std",
            "repetition_count": "n_repetitions",
        }
    )
    grouped.columns = [column.removesuffix("_first") for column in grouped.columns]

    for column in _existing_columns(grouped, CATEGORICAL_FACTORS):
        grouped[column] = _coerce_bool_like(grouped[column])
    for column in _existing_columns(grouped, NUMERIC_FACTORS + METRIC_COLUMNS):
        grouped[column] = pd.to_numeric(grouped[column], errors="coerce")

    return grouped


def descriptive_summary(df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for metric in METRIC_COLUMNS:
        values = df[metric].dropna()
        rows.append(
            {
                "metric": metric,
                "count": int(values.count()),
                "mean": float(values.mean()),
                "std": float(values.std(ddof=1)),
                "median": float(values.median()),
                "min": float(values.min()),
                "q25": float(values.quantile(0.25)),
                "q75": float(values.quantile(0.75)),
                "max": float(values.max()),
            }
        )
    return pd.DataFrame(rows)


def numeric_significance(df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for factor in _existing_columns(df, NUMERIC_FACTORS):
        x = df[factor]
        for metric in METRIC_COLUMNS:
            pair = df[[factor, metric]].dropna()
            if len(pair) < 3 or pair[factor].nunique() < 2:
                continue
            statistic, p_value = stats.spearmanr(pair[factor], pair[metric])
            rows.append(
                {
                    "factor": factor,
                    "metric": metric,
                    "test": "spearman",
                    "n": len(pair),
                    "n_unique_factor": int(x.nunique(dropna=True)),
                    "statistic": statistic,
                    "p_value": p_value,
                }
            )
    return _bh_adjust(pd.DataFrame(rows))


def categorical_significance(df: pd.DataFrame, min_group_size: int) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for factor in _existing_columns(df, CATEGORICAL_FACTORS):
        for metric in METRIC_COLUMNS:
            valid = df[[factor, metric]].dropna()
            groups = [
                group[metric].to_numpy(dtype=float)
                for _, group in valid.groupby(factor, dropna=False)
                if len(group) >= min_group_size
            ]
            if len(groups) < 2:
                continue
            if len(groups) == 2:
                statistic, p_value = stats.mannwhitneyu(groups[0], groups[1], alternative="two-sided")
                test = "mann_whitney_u"
            else:
                statistic, p_value = stats.kruskal(*groups)
                test = "kruskal_wallis"
            rows.append(
                {
                    "factor": factor,
                    "metric": metric,
                    "test": test,
                    "n": len(valid),
                    "n_groups": len(groups),
                    "statistic": statistic,
                    "p_value": p_value,
                }
            )
    return _bh_adjust(pd.DataFrame(rows))


def pairwise_significance(df: pd.DataFrame, min_group_size: int) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for factor in _existing_columns(df, CATEGORICAL_FACTORS):
        valid = df[[factor, PRIMARY_TARGET]].dropna()
        grouped = {
            str(name): group[PRIMARY_TARGET].to_numpy(dtype=float)
            for name, group in valid.groupby(factor, dropna=False)
            if len(group) >= min_group_size
        }
        names = sorted(grouped)
        for left_index, left in enumerate(names):
            for right in names[left_index + 1 :]:
                statistic, p_value = stats.mannwhitneyu(grouped[left], grouped[right], alternative="two-sided")
                rows.append(
                    {
                        "factor": factor,
                        "metric": PRIMARY_TARGET,
                        "group_a": left,
                        "group_b": right,
                        "n_a": len(grouped[left]),
                        "n_b": len(grouped[right]),
                        "median_a": float(np.median(grouped[left])),
                        "median_b": float(np.median(grouped[right])),
                        "test": "mann_whitney_u",
                        "statistic": statistic,
                        "p_value": p_value,
                    }
                )
    return _bh_adjust(pd.DataFrame(rows))


def _save_distribution_plots(df: pd.DataFrame, output_dir: Path) -> None:
    for metric in METRIC_COLUMNS:
        fig, ax = plt.subplots(figsize=(8, 5))
        sns.histplot(df[metric].dropna(), kde=True, ax=ax)
        ax.set_title(f"Distribution of {metric}")
        fig.tight_layout()
        fig.savefig(output_dir / f"distribution_{metric}.png", dpi=160)
        plt.close(fig)


def _save_boxplots(df: pd.DataFrame, output_dir: Path) -> None:
    for factor in ["mode", "gate", "source_dataset"]:
        if factor not in df.columns:
            continue
        order = df.groupby(factor)[PRIMARY_TARGET].median().sort_values(ascending=False).index
        fig, ax = plt.subplots(figsize=(10, 5))
        sns.boxplot(data=df, x=factor, y=PRIMARY_TARGET, order=order, ax=ax)
        ax.set_title(f"{PRIMARY_TARGET} by {factor}")
        ax.tick_params(axis="x", rotation=35)
        fig.tight_layout()
        fig.savefig(output_dir / f"boxplot_{PRIMARY_TARGET}_by_{factor}.png", dpi=160)
        plt.close(fig)


def _save_scatterplots(df: pd.DataFrame, output_dir: Path) -> None:
    for factor in ["num_qubits", "depth_before", "position", "delta_depth", "delta_size"]:
        if factor not in df.columns:
            continue
        fig, ax = plt.subplots(figsize=(8, 5))
        sns.scatterplot(data=df, x=factor, y=PRIMARY_TARGET, hue="mode" if "mode" in df.columns else None, alpha=0.55, ax=ax)
        ax.set_title(f"{PRIMARY_TARGET} vs {factor}")
        fig.tight_layout()
        fig.savefig(output_dir / f"scatter_{PRIMARY_TARGET}_vs_{factor}.png", dpi=160)
        plt.close(fig)


def _save_correlation_heatmap(df: pd.DataFrame, output_dir: Path) -> None:
    numeric = df[_existing_columns(df, NUMERIC_FACTORS + METRIC_COLUMNS)].dropna(axis=1, how="all")
    corr = numeric.corr(method="spearman")
    fig, ax = plt.subplots(figsize=(11, 9))
    sns.heatmap(corr, cmap="vlag", center=0, ax=ax)
    ax.set_title("Spearman correlation heatmap")
    fig.tight_layout()
    fig.savefig(output_dir / "spearman_correlation_heatmap.png", dpi=160)
    plt.close(fig)
    corr.to_csv(output_dir / "spearman_correlation_matrix.csv")


def save_plots(df: pd.DataFrame, output_dir: Path) -> None:
    sns.set_theme(style="whitegrid")
    _save_distribution_plots(df, output_dir)
    _save_boxplots(df, output_dir)
    _save_scatterplots(df, output_dir)
    _save_correlation_heatmap(df, output_dir)


def _one_hot_encoder() -> OneHotEncoder:
    try:
        return OneHotEncoder(handle_unknown="ignore", sparse_output=False)
    except TypeError:
        return OneHotEncoder(handle_unknown="ignore", sparse=False)


def _feature_group(feature_name: str, categorical_features: list[str], numeric_features: list[str]) -> str:
    if feature_name.startswith("cat__"):
        clean = feature_name.removeprefix("cat__")
        for factor in sorted(categorical_features, key=len, reverse=True):
            if clean == factor or clean.startswith(f"{factor}_"):
                return factor
        return clean
    if feature_name.startswith("num__"):
        return feature_name.removeprefix("num__")
    return feature_name


def run_shap_analysis(
    df: pd.DataFrame,
    output_dir: Path,
    shap_sample_size: int,
    random_state: int,
) -> tuple[pd.DataFrame, float, float]:
    try:
        import shap
    except ImportError as exc:
        raise ImportError("Install shap to run SHAP analysis: python -m pip install shap") from exc

    feature_candidates = _existing_columns(df, NUMERIC_FACTORS + CATEGORICAL_FACTORS)
    model_df = df[feature_candidates + [PRIMARY_TARGET]].dropna(subset=[PRIMARY_TARGET]).copy()
    for column in _existing_columns(model_df, NUMERIC_FACTORS):
        model_df[column] = pd.to_numeric(model_df[column], errors="coerce").fillna(model_df[column].median())
    for column in _existing_columns(model_df, CATEGORICAL_FACTORS):
        model_df[column] = model_df[column].fillna("missing").astype(str)

    numeric_features = _existing_columns(model_df, NUMERIC_FACTORS)
    categorical_features = _existing_columns(model_df, CATEGORICAL_FACTORS)
    x = model_df[numeric_features + categorical_features]
    y = model_df[PRIMARY_TARGET]

    x_train, x_test, y_train, y_test = train_test_split(x, y, test_size=0.2, random_state=random_state)
    preprocessor = ColumnTransformer(
        transformers=[
            ("num", "passthrough", numeric_features),
            ("cat", _one_hot_encoder(), categorical_features),
        ]
    )
    model = RandomForestRegressor(
        n_estimators=250,
        min_samples_leaf=3,
        n_jobs=-1,
        random_state=random_state,
    )
    pipeline = Pipeline([("preprocess", preprocessor), ("model", model)])
    pipeline.fit(x_train, y_train)

    predictions = pipeline.predict(x_test)
    model_r2 = float(r2_score(y_test, predictions))
    model_mae = float(mean_absolute_error(y_test, predictions))

    transformed = pipeline.named_steps["preprocess"].transform(x)
    feature_names = pipeline.named_steps["preprocess"].get_feature_names_out()
    sample_size = min(shap_sample_size, transformed.shape[0])
    rng = np.random.default_rng(random_state)
    sample_indices = rng.choice(transformed.shape[0], size=sample_size, replace=False)
    shap_x = transformed[sample_indices]

    explainer = shap.TreeExplainer(pipeline.named_steps["model"])
    shap_values = explainer.shap_values(shap_x)
    if isinstance(shap_values, list):
        shap_values = shap_values[0]

    mean_abs = np.abs(shap_values).mean(axis=0)
    raw_importance = pd.DataFrame(
        {
            "encoded_feature": feature_names,
            "feature_group": [
                _feature_group(name, categorical_features, numeric_features) for name in feature_names
            ],
            "mean_abs_shap": mean_abs,
        }
    ).sort_values("mean_abs_shap", ascending=False)
    grouped_importance = (
        raw_importance.groupby("feature_group", as_index=False)["mean_abs_shap"]
        .sum()
        .sort_values("mean_abs_shap", ascending=False)
    )
    raw_importance.to_csv(output_dir / "shap_encoded_feature_importance.csv", index=False)
    grouped_importance.to_csv(output_dir / "shap_feature_importance.csv", index=False)

    fig, ax = plt.subplots(figsize=(9, 6))
    sns.barplot(data=grouped_importance.head(20), x="mean_abs_shap", y="feature_group", ax=ax)
    ax.set_title(f"SHAP feature importance for {PRIMARY_TARGET}")
    fig.tight_layout()
    fig.savefig(output_dir / "shap_feature_importance_bar.png", dpi=160)
    plt.close(fig)

    shap.summary_plot(shap_values, shap_x, feature_names=feature_names, show=False, max_display=25)
    plt.tight_layout()
    plt.savefig(output_dir / "shap_beeswarm_tvd_mean.png", dpi=160, bbox_inches="tight")
    plt.close()

    pd.DataFrame({"metric": ["r2", "mae"], "value": [model_r2, model_mae]}).to_csv(
        output_dir / "shap_model_metrics.csv",
        index=False,
    )
    return grouped_importance, model_r2, model_mae


def run_analysis(
    input_csv: Path | str = Path("results/datasets/dataset_trojan_final/full/sensitivity.csv"),
    output_dir: Path | str = Path("results/sensitivity_analysis/full"),
    min_group_size: int = 10,
    shap_sample_size: int = 2000,
    random_state: int = 42,
) -> AnalysisResult:
    input_path = Path(input_csv)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    aggregated = load_and_aggregate(input_path)
    aggregated.to_csv(output_path / "aggregated_sensitivity.csv", index=False)

    summary = descriptive_summary(aggregated)
    numeric = numeric_significance(aggregated)
    categorical = categorical_significance(aggregated, min_group_size=min_group_size)
    pairwise = pairwise_significance(aggregated, min_group_size=min_group_size)

    summary.to_csv(output_path / "summary_metrics.csv", index=False)
    numeric.to_csv(output_path / "numeric_significance.csv", index=False)
    categorical.to_csv(output_path / "categorical_significance.csv", index=False)
    pairwise.to_csv(output_path / "pairwise_significance.csv", index=False)
    save_plots(aggregated, output_path)

    _, model_r2, model_mae = run_shap_analysis(
        aggregated,
        output_path,
        shap_sample_size=shap_sample_size,
        random_state=random_state,
    )

    result = AnalysisResult(
        output_dir=output_path,
        n_repetitions=int(aggregated["n_repetitions"].median()),
        n_samples=len(aggregated),
        model_r2=model_r2,
        model_mae=model_mae,
    )
    with (output_path / "analysis_run_summary.json").open("w", encoding="utf-8") as file_obj:
        json.dump(
            {
                "input_csv": input_path.as_posix(),
                "output_dir": output_path.as_posix(),
                "n_samples": result.n_samples,
                "median_repetitions_per_sample": result.n_repetitions,
                "shap_model_r2": result.model_r2,
                "shap_model_mae": result.model_mae,
                "primary_target": PRIMARY_TARGET,
            },
            file_obj,
            indent=2,
        )
    return result


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Analyze sensitivity of trojan insertion factors.")
    parser.add_argument(
        "--input-csv",
        type=Path,
        default=Path("results/datasets/dataset_trojan_final/full/sensitivity.csv"),
    )
    parser.add_argument("--output-dir", type=Path, default=Path("results/sensitivity_analysis/full"))
    parser.add_argument("--min-group-size", type=int, default=10)
    parser.add_argument("--shap-sample-size", type=int, default=2000)
    parser.add_argument("--random-state", type=int, default=42)
    return parser


def main() -> None:
    args = build_argument_parser().parse_args()
    result = run_analysis(
        input_csv=args.input_csv,
        output_dir=args.output_dir,
        min_group_size=args.min_group_size,
        shap_sample_size=args.shap_sample_size,
        random_state=args.random_state,
    )
    print(f"Aggregated samples: {result.n_samples}")
    print(f"Median repetitions per sample: {result.n_repetitions}")
    print(f"SHAP model R2: {result.model_r2:.4f}")
    print(f"SHAP model MAE: {result.model_mae:.4f}")
    print(f"Output directory: {result.output_dir}")


if __name__ == "__main__":
    main()
