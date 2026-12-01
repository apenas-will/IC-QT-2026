#!/usr/bin/env python3
"""Analise estatistica da versao estendida (V1 publicado x errata V1-E).

Toda inferencia respeita a dependencia entre amostras: os 10 infectados de um golden e
os goldens de um mesmo grupo logico nao sao independentes. Por isso:

- intervalos de confianca por bootstrap que reamostra grupos logicos inteiros;
- testes de permutacao que trocam rotulos so dentro do mesmo par;
- GEE com correlacao intercambiavel dentro do grupo logico;
- validacao do modelo do SHAP fora do grupo (GroupKFold).

Entradas: ``results/v1_extended/exact_impact.csv`` e os metadados do V1 e da V1-E.
Saidas: ``results/v1_extended/stats/`` (tabelas e ``stats_summary.json``). As figuras do
artigo ficam em ``compare_versions.py``.

Uso:
  python scripts/v1_extended/sensitivity_stats.py
"""

from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
GATE_ORDER = ["X", "Y", "H", "Z", "T", "CX", "CY", "CZ", "CH", "CT"]
B_BOOT = 2000
N_PERM = 999
warnings.filterwarnings("ignore", category=FutureWarning)


# --------------------------------------------------------------------------- utilidades

def group_bootstrap(df: pd.DataFrame, values, groups: str = "logical_group_id", b: int = B_BOOT, seed: int = 0):
    """Media de ``values`` (coluna ou serie alinhada a ``df``) com IC de 95% reamostrando grupos inteiros.

    Cada replica sorteia grupos logicos com reposicao; a media e a razao entre a soma e a
    contagem dos grupos sorteados (estimador de razao do bootstrap por conglomerado).
    """
    y = (df[values] if isinstance(values, str) else values).to_numpy(dtype=float)
    codes, _ = pd.factorize(df[groups])
    if len(y) == 0:
        return float("nan"), float("nan"), float("nan")
    sums = np.bincount(codes, weights=y)
    counts = np.bincount(codes).astype(float)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(sums), size=(b, len(sums)))
    boot = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    return float(y.mean()), float(np.quantile(boot, 0.025)), float(np.quantile(boot, 0.975))


def cliffs_delta(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) == 0 or len(b) == 0:
        return float("nan")
    u = stats.mannwhitneyu(a, b, alternative="two-sided").statistic
    return float(2 * u / (len(a) * len(b)) - 1)


def epsilon_squared(h: float, n: int) -> float:
    return float(h * (n + 1) / (n * n - 1))


def within_pair_permutation(df: pd.DataFrame, value: str, factor: str, strata: str = "pair_id", seed: int = 0) -> dict:
    """Kruskal-Wallis com permutacao dos rotulos dentro de cada par (controla o circuito)."""
    rng = np.random.default_rng(seed)
    labels = df[factor].to_numpy()
    y = df[value].to_numpy(dtype=float)
    levels = sorted(set(labels))

    def h_stat(lab: np.ndarray) -> float:
        groups = [y[lab == level] for level in levels if np.any(lab == level)]
        return float(stats.kruskal(*groups).statistic)

    observed = h_stat(labels)
    index_by_stratum = [np.flatnonzero(df[strata].to_numpy() == s) for s in df[strata].unique()]
    exceed = 0
    for _ in range(N_PERM):
        permuted = labels.copy()
        for idx in index_by_stratum:
            permuted[idx] = rng.permutation(labels[idx])
        exceed += h_stat(permuted) >= observed
    naive_p = float(stats.kruskal(*[y[labels == level] for level in levels]).pvalue)
    return {"H": observed, "epsilon2": epsilon_squared(observed, len(y)), "p_naive": naive_p,
            "p_within_pair_permutation": (1 + exceed) / (1 + N_PERM), "n": int(len(y))}


def load(args) -> tuple[pd.DataFrame, pd.DataFrame]:
    impact = pd.read_csv(args.impact)
    impact = impact[impact.error.isna() | (impact.error == "")]
    erratum = pd.read_csv(args.erratum_dir / "metadata_erratum.csv")
    erratum = erratum[erratum.variant_type == "infected"]
    v1 = pd.read_csv(args.v1_dir / "metadata.csv")
    v1 = v1[v1.variant_type == "infected"]
    structure = erratum[["sample_id", "depth_before", "size_before", "num_clbits", "source_dataset",
                         "source_family", "rel_depth_mid", "control_qubit", "qubit"]].rename(
        columns={"rel_depth_mid": "rel_depth_v1e"})
    v1_extra = v1[["sample_id", "position", "num_clbits"]].rename(columns={"num_clbits": "num_clbits_v1"})
    impact = impact.merge(structure, on="sample_id", how="left").merge(v1_extra, on="sample_id", how="left")
    impact["gate"] = pd.Categorical(impact.gate, GATE_ORDER, ordered=True)
    return impact, v1


# --------------------------------------------------------------------------- analises

def measurement_agreement(impact: pd.DataFrame) -> dict:
    v1 = impact[impact.version == "v1"].copy()
    diff = v1.tvd_published_mean - v1.tvd_exact
    floor = impact.drop_duplicates("pair_id")
    by_visibility = {k: {"n": int(len(s)), "mean_diff": float((s.tvd_published_mean - s.tvd_exact).mean())}
                     for k, s in v1.groupby("visibility")}
    return {
        "published_vs_exact": {
            "n": int(len(v1)), "mean_diff": float(diff.mean()), "sd_diff": float(diff.std()),
            "loa_low": float(diff.mean() - 1.96 * diff.std()), "loa_high": float(diff.mean() + 1.96 * diff.std()),
            "spearman": float(stats.spearmanr(v1.tvd_published_mean, v1.tvd_exact).statistic),
            "share_abs_diff_gt_0_05": float((diff.abs() > 0.05).mean()),
            "by_visibility": by_visibility,
        },
        "floor": {
            "goldens": int(len(floor)),
            "floor_p95_median": float(floor.floor_p95.median()),
            "floor_p95_p90": float(floor.floor_p95.quantile(0.9)),
            "share_goldens_deterministic": float((floor.floor_p95 == 0).mean()),
        },
    }


def visibility_table(impact: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (version, gate), sub in impact.groupby(["version", "gate"], observed=True):
        for cls in ("invisible", "masked", "visible"):
            point, lo, hi = group_bootstrap(sub, (sub.visibility == cls).astype(float), b=500)
            rows.append({"version": version, "gate": gate, "class": cls, "share": point, "ci_low": lo, "ci_high": hi,
                         "n": len(sub)})
    return pd.DataFrame(rows)


def theory_check(impact: pd.DataFrame) -> dict:
    out = {}
    for version, sub in impact.groupby("version"):
        sub = sub[sub.tvd_bound.notna()]  # no V1, so onde a posicao do trojan e exata
        zero = sub.tvd_exact == 0
        out[version] = {
            "n": int(len(sub)),
            "bound_holds": int((sub.tvd_exact <= sub.tvd_bound + 1e-9).sum()),
            "exact_zero": int(zero.sum()),
            "zero_with_unit_fidelity": int((zero & (sub.fidelity > 1 - 1e-9)).sum()),
            # com F = 1 a TVD tem de ser nula; acima de 1e-9 seria contradicao (abaixo e ruido numerico)
            "unit_fidelity_but_tvd_above_1e9": int(((sub.tvd_exact > 1e-9) & (sub.fidelity > 1 - 1e-9)).sum()),
            "max_tvd_with_unit_fidelity": float(sub.loc[sub.fidelity > 1 - 1e-9, "tvd_exact"].max()),
            "spearman_tvd_bound": float(stats.spearmanr(sub.tvd_exact, sub.tvd_bound).statistic),
            "median_gap_bound_minus_tvd": float((sub.tvd_bound - sub.tvd_exact).median()),
        }
    return out


def gate_effects(impact: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    tests, pairs = {}, []
    for version, sub in impact.groupby("version"):
        sub = sub.reset_index(drop=True)
        tests[version] = {"gate": within_pair_permutation(sub, "tvd_exact", "gate"),
                          "mode": within_pair_permutation(sub, "tvd_exact", "mode")}
        means = {}
        for gate, g in sub.groupby("gate", observed=True):
            means[gate] = group_bootstrap(g, "tvd_exact", b=1000)
        for gate, (point, lo, hi) in means.items():
            pairs.append({"version": version, "kind": "mean_tvd", "a": gate, "b": "", "value": point,
                          "ci_low": lo, "ci_high": hi})
        for i, a in enumerate(GATE_ORDER):
            for b_gate in GATE_ORDER[i + 1:]:
                xa = sub.loc[sub.gate == a, "tvd_exact"].to_numpy()
                xb = sub.loc[sub.gate == b_gate, "tvd_exact"].to_numpy()
                if len(xa) and len(xb):
                    pairs.append({"version": version, "kind": "cliffs_delta", "a": a, "b": b_gate,
                                  "value": cliffs_delta(xa, xb), "ci_low": "", "ci_high": "",
                                  "p_naive": float(stats.mannwhitneyu(xa, xb).pvalue)})
    table = pd.DataFrame(pairs)
    mask = table.kind == "cliffs_delta"
    if mask.any():
        from statsmodels.stats.multitest import multipletests

        table.loc[mask, "p_bh"] = multipletests(table.loc[mask, "p_naive"], method="fdr_bh")[1]
    return tests, table


def gee_models(impact: pd.DataFrame) -> pd.DataFrame:
    import statsmodels.api as sm
    import statsmodels.formula.api as smf

    data = impact[impact.version == "v1e"].copy()
    data["is_empty"] = (data["mode"] == "empty").astype(int)
    data["log_qubits"] = np.log2(data.num_qubits.astype(float))
    data["log_depth"] = np.log2(data.depth_before.astype(float).clip(lower=1))
    data["visible"] = (data.visibility == "visible").astype(int)
    data["gate"] = data.gate.astype(str)
    formula = "C(gate, Treatment('X')) + is_empty + rel_depth_v1e + log_qubits + log_depth + C(source_dataset)"
    rows = []
    for name, response in (("fractional_logit_tvd", "tvd_exact"),):
        model = smf.gee(f"{response} ~ {formula}", groups="logical_group_id", data=data,
                        family=sm.families.Binomial(), cov_struct=sm.cov_struct.Exchangeable())
        fit = model.fit()
        ci = fit.conf_int()
        for term in fit.params.index:
            rows.append({"model": name, "term": term, "coef": fit.params[term], "odds_ratio": np.exp(fit.params[term]),
                         "or_ci_low": np.exp(ci.loc[term, 0]), "or_ci_high": np.exp(ci.loc[term, 1]),
                         "p_value": fit.pvalues[term]})
    return pd.DataFrame(rows)


def position_effect(impact: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    wide = impact.pivot_table(index="sample_id", columns="version", values="tvd_exact", aggfunc="first").dropna()
    meta = impact[impact.version == "v1e"].set_index("sample_id")[["gate", "mode", "logical_group_id", "rel_depth_v1e"]]
    wide = wide.join(meta, how="inner")
    v1_rel = impact[impact.version == "v1"].set_index("sample_id").rel_depth_mid
    wide["rel_depth_v1"] = v1_rel.reindex(wide.index).astype(float)
    wide["delta"] = wide["v1e"] - wide["v1"]
    moved = wide[(wide.rel_depth_v1e - wide.rel_depth_v1).abs() > 1e-9]
    overall = group_bootstrap(wide.reset_index(), "delta")
    result = {
        "pairs": int(len(wide)), "pairs_moved": int(len(moved)),
        "mean_delta": overall[0], "mean_delta_ci": [overall[1], overall[2]],
        "wilcoxon_p": float(stats.wilcoxon(moved.delta, zero_method="wilcox").pvalue) if len(moved) else None,
        "unchanged_when_not_moved_max_abs_delta": float(wide.loc[~wide.index.isin(moved.index), "delta"].abs().max()),
        "invisible_share_v1": float((wide.v1 == 0).mean()), "invisible_share_v1e": float((wide.v1e == 0).mean()),
    }
    by_gate = []
    for gate, sub in wide.reset_index().groupby("gate", observed=True):
        point, lo, hi = group_bootstrap(sub, "delta", b=1000)
        by_gate.append({"gate": gate, "n": len(sub), "mean_delta": point, "ci_low": lo, "ci_high": hi,
                        "invisible_v1": float((sub.v1 == 0).mean()), "invisible_v1e": float((sub.v1e == 0).mean())})
    v1e = impact[impact.version == "v1e"].copy()
    v1e["bin"] = pd.cut(v1e.rel_depth_v1e, [0, 0.2, 0.4, 0.6, 0.8, 1.0001], include_lowest=True, right=False)
    bins = []
    for (gate_class, b), sub in v1e.assign(gate_class=v1e.gate.map(gate_class_of)).groupby(["gate_class", "bin"],
                                                                                           observed=True):
        point, lo, hi = group_bootstrap(sub, "tvd_exact", b=500)
        bins.append({"gate_class": gate_class, "bin": str(b), "n": len(sub), "mean_tvd": point, "ci_low": lo,
                     "ci_high": hi})
    result["by_gate"] = by_gate
    original = impact[impact.version == "v1"].dropna(subset=["position"])
    result["paper_spearman_position_vs_published_tvd"] = float(
        stats.spearmanr(original.position, original.tvd_published_mean).statistic)
    result["spearman_true_rel_depth_vs_exact_tvd_v1e"] = float(
        stats.spearmanr(v1e.rel_depth_v1e, v1e.tvd_exact).statistic)
    return result, pd.DataFrame(bins)


def gate_class_of(gate: str) -> str:
    return {"X": "inversão (X, Y)", "Y": "inversão (X, Y)", "H": "Hadamard", "Z": "fase (Z, T)",
            "T": "fase (Z, T)"}.get(str(gate), "controladas")


def shap_revisited(impact: pd.DataFrame) -> dict:
    import shap
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.metrics import mean_absolute_error, r2_score
    from sklearn.model_selection import GroupKFold, KFold

    out = {}
    setups = {
        "v1_paper_features": (impact[impact.version == "v1"], "tvd_published_mean",
                              ["gate", "mode", "position", "qubit", "num_clbits_v1", "source_family", "num_qubits",
                               "depth_before", "size_before"]),
        "v1e_true_position": (impact[impact.version == "v1e"], "tvd_exact",
                              ["gate", "mode", "rel_depth_v1e", "qubit", "num_clbits", "source_family", "num_qubits",
                               "depth_before", "size_before"]),
    }
    for name, (data, target, features) in setups.items():
        data = data.dropna(subset=[target] + features).reset_index(drop=True)
        categorical = [f for f in features if not pd.api.types.is_numeric_dtype(data[f])]
        x = pd.get_dummies(data[features], columns=categorical, dtype=float)
        y = data[target].to_numpy(dtype=float)
        groups = data.logical_group_id.to_numpy()
        source = {col: next((f for f in categorical if col.startswith(f"{f}_")), col) for col in x.columns}
        result = {}
        for cv_name, splitter in (("random_kfold", KFold(5, shuffle=True, random_state=42)),
                                  ("group_kfold", GroupKFold(5))):
            preds = np.zeros_like(y)
            importances = []
            split = splitter.split(x, y, groups) if cv_name == "group_kfold" else splitter.split(x, y)
            for fold, (train, test) in enumerate(split):
                model = RandomForestRegressor(n_estimators=300, min_samples_leaf=5, random_state=fold, n_jobs=-1)
                model.fit(x.iloc[train], y[train])
                preds[test] = model.predict(x.iloc[test])
                rows = np.random.default_rng(fold).choice(test, size=min(400, len(test)), replace=False)
                values = shap.TreeExplainer(model).shap_values(x.iloc[rows])
                per_column = pd.Series(np.abs(values).mean(axis=0), index=x.columns)
                importances.append(per_column.groupby(per_column.index.map(source)).sum())
            imp = pd.concat(importances, axis=1)
            result[cv_name] = {
                "r2": float(r2_score(y, preds)), "mae": float(mean_absolute_error(y, preds)),
                "shap_mean": imp.mean(axis=1).sort_values(ascending=False).round(4).to_dict(),
                "shap_sd": imp.std(axis=1).round(4).to_dict(),
            }
        out[name] = result
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--impact", type=Path, default=ROOT / "results/v1_extended/exact_impact.csv")
    parser.add_argument("--erratum-dir", type=Path, default=ROOT / "results/datasets/dataset_trojan_v1e/full")
    parser.add_argument("--v1-dir", type=Path, default=ROOT / "results/datasets/dataset_trojan_final/full")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results/v1_extended")
    args = parser.parse_args()
    impact, _ = load(args)
    out = args.output_dir / "stats"
    out.mkdir(parents=True, exist_ok=True)

    summary = {"measurement": measurement_agreement(impact), "theory": theory_check(impact)}
    visibility = visibility_table(impact)
    visibility.to_csv(out / "visibility_by_gate.csv", index=False)
    tests, effects = gate_effects(impact)
    summary["factor_tests"] = tests
    effects.to_csv(out / "gate_effects.csv", index=False)
    gee = gee_models(impact)
    gee.to_csv(out / "gee_models.csv", index=False)
    position, bins = position_effect(impact)
    summary["position"] = position
    bins.to_csv(out / "tvd_by_rel_depth.csv", index=False)
    summary["shap"] = shap_revisited(impact)
    (out / "stats_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
