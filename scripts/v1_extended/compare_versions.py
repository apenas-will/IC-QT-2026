#!/usr/bin/env python3
"""Comparacao direta entre o QTBench V1 e o QTBench V1-E (errata) e figuras da versao estendida.

As duas versoes compartilham os mesmos 484 goldens e os mesmos 4.840 sorteios de
porta, modo e qubits; mudam apenas a posicao do trojan e a forma de escreve-lo. Isso
permite um desenho 2 x 2 sobre os mesmos pares:

- dataset: V1 ou V1-E;
- medicao: TVD amostrada (protocolo do V1, 512 shots x 15, emulado a partir das
  probabilidades exatas) ou TVD exata (vetor de estado).

Cada analise do artigo do WTICG (TVD media por porta e por modo, Kruskal-Wallis,
correlacoes com a estrutura do circuito e SHAP) e recalculada nas quatro celulas. A
deteccao textual compara V1 e V1-E nos mesmos folds (GroupKFold por grupo logico), o
que permite um teste pareado com a correcao de Nadeau-Bengio.

Entradas: ``results/v1_extended/exact_impact.csv``, metadados do V1-E, posicoes do V1
(``results/v1_limitations``) e saidas de ``detection.py``.
Saidas: ``results/v1_extended/comparison/`` e ``results/v1_extended/figures/``.

Uso:
  python scripts/v1_extended/compare_versions.py
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402
from scipy import stats  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sensitivity_stats import group_bootstrap, within_pair_permutation  # noqa: E402

GATES = ["X", "Y", "H", "Z", "T", "CX", "CY", "CZ", "CH", "CT"]
CLASSES = ["inversão (X, Y)", "Hadamard (H)", "fase (Z, T)", "controladas"]
CLASS_OF = {"X": CLASSES[0], "Y": CLASSES[0], "H": CLASSES[1], "Z": CLASSES[2], "T": CLASSES[2]}
MODES = {"normal": "aleatório", "empty": "espaço ocioso", "controlled": "controlado"}
CELLS = [("v1", "sampled"), ("v1e", "sampled"), ("v1", "exact"), ("v1e", "exact")]
VALUE = {"sampled": "tvd_sampled_mean", "exact": "tvd_exact"}
FEATURES = ["gate", "mode", "rel_depth", "qubit", "num_clbits", "source_family", "num_qubits", "depth_before",
            "size_before"]
FEATURE_NAMES = {"gate": "porta", "mode": "modo", "rel_depth": "prof. relativa", "qubit": "qubit",
                 "num_clbits": "bits clássicos", "source_family": "família", "num_qubits": "nº de qubits",
                 "depth_before": "profundidade", "size_before": "nº de operações"}

# paleta plasma: a mesma cor identifica a mesma serie em todas as figuras
CMAP = matplotlib.colormaps["plasma"]
COLOR = {"v1": CMAP(0.10), "v1_sampled": CMAP(0.50), "v1e": CMAP(0.78)}
CLASS_COLOR = {c: CMAP(v) for c, v in zip(CLASSES, (0.05, 0.38, 0.62, 0.85))}
CLASS_MARKER = dict(zip(CLASSES, ("o", "s", "^", "D")))
INK = "#222222"
NAME = {"v1": "V1", "v1e": "V1-E"}  # versoes do QTBench; as legendas das figuras do artigo nomeiam o dataset


def class_of(gate: str) -> str:
    return CLASS_OF.get(str(gate), CLASSES[3])


def style() -> None:
    plt.rcParams.update({
        "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8, "legend.fontsize": 7, "xtick.labelsize": 7.5,
        "ytick.labelsize": 7.5, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#555555",
        "axes.linewidth": 0.6, "xtick.color": "#444444", "ytick.color": "#444444", "axes.grid": True,
        "grid.color": "#e6e6e6", "grid.linewidth": 0.5, "axes.axisbelow": True, "legend.frameon": False,
        "savefig.dpi": 300, "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
    })


# --------------------------------------------------------------------------- dados

def load(args) -> pd.DataFrame:
    impact = pd.read_csv(args.impact)
    impact = impact[impact.error.isna() | (impact.error == "")].copy()
    erratum = pd.read_csv(args.erratum_dir / "metadata_erratum.csv")
    erratum = erratum[erratum.variant_type == "infected"]
    structure = erratum[["sample_id", "qubit", "num_clbits", "source_family", "source_dataset", "depth_before",
                         "size_before", "novel_gate_names"]].rename(columns={"novel_gate_names": "novel_v1e"})
    v1_positions = pd.read_csv(args.v1_positions)[["sample_id", "novel_gate_names"]].rename(
        columns={"novel_gate_names": "novel_v1"})
    impact = impact.merge(structure, on="sample_id", how="left").merge(v1_positions, on="sample_id", how="left")
    novel = np.where(impact.version == "v1", impact.novel_v1, impact.novel_v1e)
    impact["novel"] = [bool(json.loads(v)) if isinstance(v, str) else False for v in novel]
    impact["rel_depth"] = impact.rel_depth_mid.astype(float)
    impact["gate_class"] = impact.gate.map(class_of)
    return impact


# --------------------------------------------------------------------------- desenho 2 x 2

def shap_cell(data: pd.DataFrame, target: str) -> dict:
    import shap
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.metrics import r2_score
    from sklearn.model_selection import GroupKFold

    data = data.dropna(subset=[target] + FEATURES).reset_index(drop=True)
    categorical = [f for f in FEATURES if not pd.api.types.is_numeric_dtype(data[f])]
    x = pd.get_dummies(data[FEATURES], columns=categorical, dtype=float)
    y = data[target].to_numpy(dtype=float)
    source = {col: next((f for f in categorical if col.startswith(f"{f}_")), col) for col in x.columns}
    preds, importances = np.zeros_like(y), []
    for fold, (train, test) in enumerate(GroupKFold(5).split(x, y, data.logical_group_id)):
        model = RandomForestRegressor(n_estimators=300, min_samples_leaf=5, random_state=fold, n_jobs=-1)
        model.fit(x.iloc[train], y[train])
        preds[test] = model.predict(x.iloc[test])
        rows = np.random.default_rng(fold).choice(test, size=min(400, len(test)), replace=False)
        values = shap.TreeExplainer(model).shap_values(x.iloc[rows])
        per_column = pd.Series(np.abs(values).mean(axis=0), index=x.columns)
        importances.append(per_column.groupby(per_column.index.map(source)).sum())
    imp = pd.concat(importances, axis=1)
    return {"r2_group_kfold": float(r2_score(y, preds)),
            "shap_mean": imp.mean(axis=1).sort_values(ascending=False).to_dict(),
            "shap_sd": imp.std(axis=1).to_dict()}


def two_by_two(impact: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    rows, extra = [], {}
    for version, measure in CELLS:
        cell = f"{version}_{measure}"
        sub = impact[impact.version == version].reset_index(drop=True)
        value = VALUE[measure]

        def add(metric, level, point, lo=np.nan, hi=np.nan, n=np.nan):
            rows.append({"cell": cell, "version": version, "measure": measure, "metric": metric, "level": level,
                         "value": point, "ci_low": lo, "ci_high": hi, "n": n})

        add("mean_tvd", "all", *group_bootstrap(sub, value), n=len(sub))
        add("share_zero", "all", float((sub[value] <= 1e-12).mean()), n=len(sub))
        for level, column in (("gate", "gate"), ("gate_class", "gate_class"), ("mode", "mode")):
            for key, part in sub.groupby(column):
                add(f"mean_tvd_by_{level}", key, *group_bootstrap(part, value, b=1000), n=len(part))
                add(f"share_zero_by_{level}", key, float((part[value] <= 1e-12).mean()), n=len(part))
        for factor in ("gate", "mode"):
            test = within_pair_permutation(sub, value, factor)
            add("epsilon2", factor, test["epsilon2"])
            add("p_within_pair_permutation", factor, test["p_within_pair_permutation"])
        for column in ("num_qubits", "depth_before", "size_before", "rel_depth"):
            add("spearman", column, float(stats.spearmanr(sub[column], sub[value]).statistic))
        shap_result = shap_cell(sub, value)
        add("rf_r2_group_kfold", "all", shap_result["r2_group_kfold"])
        for feature, mean in shap_result["shap_mean"].items():
            add("shap_mean", feature, mean, mean - shap_result["shap_sd"][feature],
                mean + shap_result["shap_sd"][feature])
        extra[cell] = shap_result
        print(f"cell {cell} done", flush=True)
    return pd.DataFrame(rows), extra


def decomposition(impact: pd.DataFrame) -> dict:
    """Separa a mudanca da TVD media em efeito da medicao e efeito da errata (posicao)."""
    wide = impact.pivot_table(index="sample_id", columns="version", values=["tvd_exact", "tvd_sampled_mean"])
    groups = impact[impact.version == "v1e"].set_index("sample_id").logical_group_id
    frame = pd.DataFrame({
        "measurement": wide[("tvd_exact", "v1")] - wide[("tvd_sampled_mean", "v1")],
        "erratum_exact": wide[("tvd_exact", "v1e")] - wide[("tvd_exact", "v1")],
        "erratum_sampled": wide[("tvd_sampled_mean", "v1e")] - wide[("tvd_sampled_mean", "v1")],
        "total": wide[("tvd_exact", "v1e")] - wide[("tvd_sampled_mean", "v1")],
    }).join(groups)
    published = impact[impact.version == "v1"]
    emulation = (published.tvd_sampled_mean - published.tvd_published_mean)
    out = {name: dict(zip(("mean", "ci_low", "ci_high"), group_bootstrap(frame, name)))
           for name in ("measurement", "erratum_exact", "erratum_sampled", "total")}
    out["emulation_minus_published"] = {"mean": float(emulation.mean()), "sd": float(emulation.std()),
                                        "max_abs": float(emulation.abs().max())}
    return out


def dataset_profile(impact: pd.DataFrame) -> dict:
    out = {}
    for version, sub in impact.groupby("version"):
        out[version] = {
            "median_rel_depth": float(sub.rel_depth.median()),
            "share_second_half": float((sub.rel_depth >= 0.5).mean()),
            "share_first_tenth": float((sub.rel_depth < 0.1).mean()),
            "share_novel_gate_names": float(sub.novel.mean()),
            "novel_by_gate": sub.groupby("gate").novel.mean().round(4).to_dict(),
        }
    v1, v1e = (impact[impact.version == v].rel_depth for v in ("v1", "v1e"))
    out["ks_v1_vs_v1e"] = float(stats.ks_2samp(v1, v1e).statistic)
    return out


# --------------------------------------------------------------------------- deteccao

def detection_paired(folds: pd.DataFrame) -> pd.DataFrame:
    """V1 x V1-E nos mesmos folds: diferenca pareada com t corrigido de Nadeau-Bengio."""
    rows = []
    a = folds[folds.scenario == "v1_logical"].set_index(["pipeline", "repeat", "fold"])
    b = folds[folds.scenario == "v1e"].set_index(["pipeline", "repeat", "fold"])
    assert (a.n_test == b.n_test).all(), "os folds do V1 e do V1-E deveriam coincidir"
    for pipeline in a.index.get_level_values(0).unique():
        fa, fb = a.loc[pipeline], b.loc[pipeline]
        n_train, n_test = fa.n_train.mean(), fa.n_test.mean()
        row = {"pipeline": pipeline, "k": len(fa)}
        for metric in ("balanced_accuracy", "recall", "f1", "precision", "roc_auc", "recall_at_fpr_05"):
            for name, frame in (("v1", fa), ("v1e", fb)):
                mean, lo, hi = v1e_nadeau_bengio(frame[metric].to_numpy(), n_train, n_test)
                row.update({f"{metric}_{name}": mean, f"{metric}_{name}_ci_low": lo, f"{metric}_{name}_ci_high": hi})
            diff = fb[metric].to_numpy() - fa[metric].to_numpy()
            mean, lo, hi = v1e_nadeau_bengio(diff, n_train, n_test)
            k = len(diff)
            se = np.sqrt((1 / k + n_test / n_train) * np.var(diff, ddof=1))
            row.update({f"{metric}_diff": mean, f"{metric}_diff_ci_low": lo, f"{metric}_diff_ci_high": hi,
                        f"{metric}_diff_p": float(2 * stats.t.sf(abs(mean) / se, k - 1)) if se > 0 else np.nan})
        rows.append(row)
    return pd.DataFrame(rows).sort_values("balanced_accuracy_v1", ascending=False)


def v1e_nadeau_bengio(values: np.ndarray, n_train: float, n_test: float) -> tuple[float, float, float]:
    k = len(values)
    mean, var = float(np.mean(values)), float(np.var(values, ddof=1))
    se = np.sqrt((1 / k + n_test / n_train) * var)
    t = stats.t.ppf(0.975, k - 1)
    return mean, mean - t * se, mean + t * se


def recall_table(oof: pd.DataFrame, impact: pd.DataFrame, pipeline: str) -> pd.DataFrame:
    rows = []
    for scenario, version in (("v1_logical", "v1"), ("v1e", "v1e")):
        pred = oof[(oof.scenario == scenario) & (oof.pipeline == pipeline) & (oof.y_true == 1)]
        meta = impact[impact.version == version].set_index("sample_id")[
            ["gate", "logical_group_id", "tvd_exact", "novel"]]
        data = pred.set_index("sample_id").join(meta, how="inner").reset_index()
        data["hit"] = (data.y_pred == 1).astype(float)
        data["tvd_band"] = pd.cut(data.tvd_exact, [-1e-12, 1e-12, 0.1, 0.5, 1 + 1e-9],
                                  labels=["0", "(0; 0,1]", "(0,1; 0,5]", "(0,5; 1]"])
        for column in ("gate", "tvd_band"):
            for level, sub in data.groupby(column, observed=True):
                point, lo, hi = group_bootstrap(sub, "hit", b=1000)
                rows.append({"version": version, "by": column, "level": str(level), "n": len(sub), "recall": point,
                             "ci_low": lo, "ci_high": hi, "share_novel": float(sub.novel.mean())})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- figuras

def commas(fig) -> None:
    """Virgula decimal e sinal de menos tipografico nos eixos numericos (texto em portugues)."""
    from matplotlib.ticker import FuncFormatter, ScalarFormatter

    for ax in fig.axes:
        for axis in (ax.xaxis, ax.yaxis):
            if isinstance(axis.get_major_formatter(), ScalarFormatter):
                axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}".replace(".", ",").replace("-", "−")))


def save(fig, path: Path) -> None:
    commas(fig)
    fig.savefig(path)
    plt.close(fig)


def fig_dataset(impact: pd.DataFrame, out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.3), gridspec_kw={"width_ratios": [1, 1.25]})
    ax = axes[0]
    bins = np.linspace(0, 1, 21)
    v1 = impact.loc[impact.version == "v1", "rel_depth"].clip(0, 1)
    v1e = impact.loc[impact.version == "v1e", "rel_depth"].clip(0, 1)
    ax.hist(v1, bins=bins, density=True, color=COLOR["v1"], alpha=0.85, edgecolor="white", lw=0.4, label=NAME["v1"])
    ax.hist(v1e, bins=bins, density=True, histtype="step", lw=1.6, color=COLOR["v1e"], label=NAME["v1e"])
    ax.axhline(1, color=INK, lw=0.7, ls=":", label="uniforme")
    ax.set_xlabel("profundidade relativa da inserção")
    ax.set_ylabel("densidade")
    ax.set_xlim(0, 1)
    ax.legend(loc="upper right")
    ax.set_title("(a) posição do trojan", loc="left")

    ax = axes[1]
    share = impact.groupby(["version", "gate"]).novel.mean().unstack(0).reindex(GATES)
    x = np.arange(len(GATES))
    for offset, version, label in ((-0.2, "v1", NAME["v1"]), (0.2, "v1e", NAME["v1e"])):
        ax.bar(x + offset, share[version], 0.38, color=COLOR[version], edgecolor="white", lw=0.5, label=label)
    ax.set_xticks(x, GATES)
    ax.set_ylim(0, 1.22)
    ax.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.set_ylabel("fração com nome de porta\nausente no golden")
    ax.legend(loc="upper right", ncol=2, borderaxespad=0.1)
    ax.set_title("(b) vocabulário do trojan", loc="left")
    fig.tight_layout(w_pad=1.5)
    save(fig, out / "fig_dataset_v1_v1e.png")


def _split_violin_row(ax, data: pd.DataFrame, left: tuple[str, str], right: tuple[str, str], title: str) -> None:
    """Violinos divididos por porta: as metades esquerda e direita sao duas celulas do desenho 2 x 2."""
    parts = []
    for (key, label) in (left, right):
        version, measure = key.split("|")
        sub = data[data.version == version][["gate", VALUE[measure]]].rename(columns={VALUE[measure]: "tvd"})
        parts.append(sub.assign(serie=label))
    long = pd.concat(parts, ignore_index=True)
    long["gate"] = pd.Categorical(long.gate, GATES, ordered=True)
    palette = {left[1]: _series_color(left[0]), right[1]: _series_color(right[0])}
    sns.violinplot(data=long, x="gate", y="tvd", hue="serie", hue_order=[left[1], right[1]], split=True, cut=0,
                   inner=None, density_norm="width", bw_adjust=0.6, gap=0.04, linewidth=0.5, palette=palette,
                   saturation=1, ax=ax, legend=True)
    for i, gate in enumerate(GATES):
        for offset, label in ((-0.11, left[1]), (0.11, right[1])):
            values = long[(long.gate == gate) & (long.serie == label)].tvd
            ax.plot(i + offset, values.mean(), marker="o", ms=3.2, mfc="white", mec=INK, mew=0.7, zorder=5)
            ax.text(i + offset * 2.1, 1.06, f"{100 * (values <= 1e-12).mean():.0f}", ha="center", va="bottom",
                    fontsize=6.2, color=INK)
    ax.text(-0.56, 1.06, "TVD = 0 (%)", ha="right", va="bottom", fontsize=6.2, color=INK)
    ax.set_ylim(-0.02, 1.15)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_xlabel("")
    ax.set_ylabel("TVD")
    ax.set_title(title, loc="left")
    handles, labels = ax.get_legend_handles_labels()
    ax.legend(handles, labels, loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2, borderaxespad=0.1)


def _series_color(key: str):
    return COLOR["v1_sampled"] if key == "v1|sampled" else COLOR[key.split("|")[0]]


def fig_violins(impact: pd.DataFrame, out: Path) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(7.0, 4.4), sharex=True)
    _split_violin_row(axes[0], impact, ("v1|sampled", "V1, TVD amostrada"), ("v1|exact", "V1, TVD exata"),
                      "(a) efeito da medição (mesmo dataset)")
    _split_violin_row(axes[1], impact, ("v1|exact", "V1, TVD exata"), ("v1e|exact", "V1-E, TVD exata"),
                      "(b) efeito da errata (mesma medição)")
    axes[1].set_xlabel("porta inserida")
    fig.tight_layout(h_pad=0.8)
    save(fig, out / "fig_violinos_porta.png")


def fig_bound(impact: pd.DataFrame, out: Path) -> dict:
    fig, ax = plt.subplots(figsize=(3.35, 2.9))
    sub = impact[impact.version == "v1e"]
    for cls in CLASSES:
        part = sub[sub.gate_class == cls]
        ax.scatter(part.tvd_bound, part.tvd_exact, s=5, alpha=0.45, color=CLASS_COLOR[cls],
                   marker=CLASS_MARKER[cls], lw=0, label=cls)
    ax.plot([0, 1], [0, 1], color=INK, lw=0.8)
    ax.fill_between([0, 1], [0, 1], [1.02, 1.02], color="#f2f2f2", zorder=0)
    zero = sub.tvd_exact == 0
    unit = sub.fidelity > 1 - 1e-9
    origin, phase_only = int((zero & unit).sum()), int((zero & ~unit).sum())
    ax.text(0.04, 0.62, "região excluída\npelo limite", fontsize=6.5, color="#666666", va="top")
    ax.annotate(f"{origin:,} pares em (0, 0)\ncom F = 1".replace(",", ".", 1), xy=(0.006, 0.006), xytext=(0.03, 0.36),
                fontsize=6.5, color=INK, arrowprops={"arrowstyle": "-", "lw": 0.6, "color": INK})
    ax.annotate(f"{phase_only} pares com TVD = 0\ne F < 1", xy=(0.99, 0.004), xytext=(0.55, 0.08),
                fontsize=6.5, color=INK, arrowprops={"arrowstyle": "-", "lw": 0.6, "color": INK})
    ax.set_xlim(-0.01, 1.01)
    ax.set_ylim(-0.01, 1.02)
    ax.set_xlabel(r"limite $\sqrt{1-|\mathrm{Tr}(\rho_S G)|^2}$")
    ax.set_ylabel("TVD exata")
    legend = ax.legend(loc="upper left", bbox_to_anchor=(0.0, 1.0), markerscale=2.2, handletextpad=0.2)
    for handle in legend.legend_handles:
        handle.set_alpha(1)
    fig.tight_layout()
    save(fig, out / "fig_limite_helstrom.png")
    return {"origin_unit_fidelity": origin, "zero_with_f_below_1": phase_only}


SHIFT_BINS = [-1.01, -0.25, -0.05, 0.05, 0.25, 0.5, 1.01]
SHIFT_LABELS = ["< −0,25", "−0,25 a\n−0,05", "±0,05", "0,05 a\n0,25", "0,25 a\n0,5", "> 0,5"]


def fig_position(impact: pd.DataFrame, out: Path) -> dict:
    wide = impact.pivot_table(index="sample_id", columns="version", values=["tvd_exact", "rel_depth"])
    wide.columns = [f"{a}_{b}" for a, b in wide.columns]
    meta = impact[impact.version == "v1e"].set_index("sample_id")[["gate", "gate_class", "logical_group_id"]]
    wide = wide.join(meta).reset_index()
    wide["delta"] = wide.tvd_exact_v1e - wide.tvd_exact_v1
    wide["shift"] = wide.rel_depth_v1e - wide.rel_depth_v1
    wide["shift_bin"] = pd.cut(wide["shift"], SHIFT_BINS, labels=False)
    forest = []
    for gate in GATES:
        point, lo, hi = group_bootstrap(wide[wide.gate == gate], "delta", b=2000)
        forest.append({"gate": gate, "mean": point, "ci_low": lo, "ci_high": hi})
    dose = []
    for (cls, b), part in wide.groupby(["gate_class", "shift_bin"]):
        point, lo, hi = group_bootstrap(part, "delta", b=1000)
        dose.append({"gate_class": cls, "bin": int(b), "n": len(part), "mean": point, "ci_low": lo, "ci_high": hi})
    dose = pd.DataFrame(dose)

    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.55), gridspec_kw={"width_ratios": [1, 1.5]})
    ax = axes[0]
    y = np.arange(len(GATES))[::-1]
    for yi, row in zip(y, forest):
        color = CLASS_COLOR[class_of(row["gate"])]
        ax.plot([row["ci_low"], row["ci_high"]], [yi, yi], color=color, lw=1.6, solid_capstyle="round")
        ax.plot(row["mean"], yi, marker=CLASS_MARKER[class_of(row["gate"])], ms=4.5, color=color, mec="white",
                mew=0.6)
    ax.axvline(0, color=INK, lw=0.7)
    ax.set_yticks(y, GATES)
    ax.set_xlabel("Δ TVD exata (V1-E − V1)")
    ax.grid(axis="y", visible=False)
    ax.set_title("(a) diferença pareada por porta", loc="left")

    ax = axes[1]
    width = 0.19
    for j, cls in enumerate(CLASSES):
        part = dose[dose.gate_class == cls].set_index("bin").reindex(range(len(SHIFT_LABELS)))
        x = np.arange(len(SHIFT_LABELS)) + (j - 1.5) * width
        ax.errorbar(x, part["mean"], yerr=[part["mean"] - part.ci_low, part.ci_high - part["mean"]], fmt="none",
                    ecolor=CLASS_COLOR[cls], elinewidth=1.0, capsize=0)
        ax.plot(x, part["mean"], ls="none", marker=CLASS_MARKER[cls], ms=4, color=CLASS_COLOR[cls], mec="white",
                mew=0.5, label=cls)
    ax.axhline(0, color=INK, lw=0.7)
    ax.set_xticks(range(len(SHIFT_LABELS)), SHIFT_LABELS, fontsize=6.5)
    ax.set_xlabel("Δ profundidade relativa da inserção (V1-E − V1)")
    ax.set_ylabel("Δ TVD exata")
    ax.grid(axis="x", visible=False)
    ax.set_title("(b) por deslocamento da inserção", loc="left")
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=4, bbox_to_anchor=(0.5, 1.07), handletextpad=0.2)
    fig.tight_layout(w_pad=1.2)
    save(fig, out / "fig_posicao.png")
    return {"forest": forest, "dose": dose.to_dict(orient="records")}


def fig_detection(paired: pd.DataFrame, recall: pd.DataFrame, token_rule_v1: float, out: Path) -> None:
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.5), gridspec_kw={"width_ratios": [1.3, 1.3, 0.8]})
    ax = axes[0]
    data = paired.reset_index(drop=True)
    y = np.arange(len(data))[::-1]
    for yi, (_, row) in zip(y, data.iterrows()):
        ax.plot([row.balanced_accuracy_v1, row.balanced_accuracy_v1e], [yi, yi], color="#c8c8c8", lw=1.0, zorder=1)
        for version, dy in (("v1", 0.13), ("v1e", -0.13)):
            point = row[f"balanced_accuracy_{version}"]
            ax.errorbar(point, yi + dy, xerr=[[point - row[f"balanced_accuracy_{version}_ci_low"]],
                                              [row[f"balanced_accuracy_{version}_ci_high"] - point]],
                        fmt="o", ms=3.6, color=COLOR[version], elinewidth=0.9, capsize=0, zorder=3)
    ax.axvline(0.5, color=INK, lw=0.7, ls=":")
    ax.axvline(token_rule_v1, color=COLOR["v1"], lw=0.8, ls="--")
    ax.text(token_rule_v1 - 0.01, y[-1] - 0.1, "regra trivial\n(V1)", fontsize=6, ha="right", va="center",
            color=INK)
    ax.text(0.505, y[0] + 0.45, "acaso", fontsize=6, ha="left", va="center", color=INK)
    names = {"LogisticRegression": "LR", "ComplementNB": "NB", "LinearSVC": "SVC", " + ": "+"}
    labels = []
    for p in data.pipeline:
        for a, b in names.items():
            p = p.replace(a, b)
        labels.append(p)
    ax.set_yticks(y, labels)
    ax.set_ylim(y[-1] - 0.6, y[0] + 0.8)
    ax.set_xlim(0.4, 0.9)
    ax.set_xlabel("acurácia balanceada")
    ax.grid(axis="y", visible=False)
    ax.set_title("(a) pipelines", loc="left")

    ax = axes[1]
    by_gate = recall[recall.by == "gate"].set_index(["version", "level"])
    x = np.arange(len(GATES))
    for offset, version in ((-0.2, "v1"), (0.2, "v1e")):
        values = by_gate.loc[version].reindex(GATES)
        ax.bar(x + offset, values.recall, 0.38, color=COLOR[version], edgecolor="white", lw=0.5,
               yerr=[values.recall - values.ci_low, values.ci_high - values.recall],
               error_kw={"elinewidth": 0.6, "ecolor": "#555555"})
    v1_novel = by_gate.loc["v1"].reindex(GATES).share_novel
    ax.plot(x - 0.2, v1_novel, ls="none", marker="_", ms=7, mew=1.4, color=INK)
    ax.set_xticks(x, GATES, fontsize=6.5)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("recall (BoW + LinearSVC)")
    ax.set_title("(b) por porta", loc="left")

    ax = axes[2]
    by_band = recall[recall.by == "tvd_band"]
    levels = ["0", "(0; 0,1]", "(0,1; 0,5]", "(0,5; 1]"]
    x = np.arange(len(levels))
    for offset, version in ((-0.2, "v1"), (0.2, "v1e")):
        values = by_band[by_band.version == version].set_index("level").reindex(levels)
        ax.bar(x + offset, values.recall, 0.38, color=COLOR[version], edgecolor="white", lw=0.5,
               yerr=[values.recall - values.ci_low, values.ci_high - values.recall],
               error_kw={"elinewidth": 0.6, "ecolor": "#555555"})
    ax.set_xticks(x, ["0", "até\n0,1", "0,1 a\n0,5", "0,5 a\n1"], fontsize=6.3)
    ax.set_xlabel("TVD exata do trojan")
    ax.set_ylim(0, 1.05)
    ax.set_title("(c) por impacto", loc="left")
    handles = [Patch(color=COLOR["v1"], label=NAME["v1"]), Patch(color=COLOR["v1e"], label=NAME["v1e"]),
               Line2D([], [], ls="none", marker="_", ms=7, mew=1.4, color=INK,
                      label="V1: fração de infectados com nome de porta novo")]
    fig.legend(handles=handles, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.07))
    fig.tight_layout(w_pad=1.0)
    save(fig, out / "fig_deteccao.png")


# --------------------------------------------------------------------------- principal

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--impact", type=Path, default=ROOT / "results/v1_extended/exact_impact.csv")
    parser.add_argument("--erratum-dir", type=Path, default=ROOT / "results/datasets/dataset_trojan_v1e/full")
    parser.add_argument("--v1-positions", type=Path, default=ROOT / "results/v1_limitations/v1_trojan_positions.csv")
    parser.add_argument("--detection-dir", type=Path, default=ROOT / "results/v1_extended/detection")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results/v1_extended")
    parser.add_argument("--skip-2x2", action="store_true", help="reaproveita comparison_2x2.csv (so refaz figuras)")
    args = parser.parse_args()
    out = args.output_dir / "comparison"
    figures = args.output_dir / "figures"
    out.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    style()

    impact = load(args)
    summary = {"dataset": dataset_profile(impact), "decomposition": decomposition(impact)}
    if args.skip_2x2 and (out / "comparison_2x2.csv").exists():
        table = pd.read_csv(out / "comparison_2x2.csv")
    else:
        table, _ = two_by_two(impact)
        table.to_csv(out / "comparison_2x2.csv", index=False)

    folds = pd.read_csv(args.detection_dir / "metrics_by_fold.csv")
    identical = folds[folds.pipeline.str.contains("MultinomialNB")].reset_index(drop=True)
    twin = folds[folds.pipeline.str.contains("ComplementNB")].reset_index(drop=True)
    summary["mnb_equals_cnb"] = bool(np.allclose(identical.balanced_accuracy, twin.balanced_accuracy))
    if summary["mnb_equals_cnb"]:  # em problemas binarios os dois Naive Bayes coincidem
        folds = folds[~folds.pipeline.str.contains("MultinomialNB")]
    paired = detection_paired(folds)
    paired.to_csv(out / "detection_paired.csv", index=False)
    oof = pd.read_csv(args.detection_dir / "oof_predictions_repeat0.csv")
    best = "BoW + LinearSVC"
    recall = recall_table(oof, impact, best)
    recall.to_csv(out / "recall_by_gate_and_tvd.csv", index=False)
    baselines = json.loads((args.detection_dir / "baselines.json").read_text())
    token_rule_v1 = baselines["scenarios"]["v1_logical"]["token_rule"]["balanced_accuracy"]

    fig_dataset(impact, figures)
    fig_violins(impact, figures)
    summary["bound_figure"] = fig_bound(impact, figures)
    summary["position"] = fig_position(impact, figures)
    fig_detection(paired, recall, token_rule_v1, figures)
    (out / "comparison_summary.json").write_text(json.dumps(summary, indent=2, default=float), encoding="utf-8")

    view = table[table.metric.isin(["mean_tvd", "share_zero", "epsilon2", "spearman", "rf_r2_group_kfold"])]
    print(view.pivot_table(index=["metric", "level"], columns="cell", values="value").round(3).to_string())
    print(paired[["pipeline", "balanced_accuracy_v1", "balanced_accuracy_v1e", "balanced_accuracy_diff",
                  "balanced_accuracy_diff_p"]].round(4).to_string(index=False))
    print(json.dumps({k: summary[k] for k in ("dataset", "decomposition")}, indent=1, default=float))


if __name__ == "__main__":
    main()
