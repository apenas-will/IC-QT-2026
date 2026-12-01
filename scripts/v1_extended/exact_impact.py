#!/usr/bin/env python3
"""Impacto exato (sem ruido de shots) dos trojans do V1 e da errata V1-E.

Para cada par, com todos os qubits medidos no fim (como o ``Evaluator`` do V1):

- ``tvd/bc/bd_exact``: distribuicoes exatas (statevector do Aer);
- ``tvd_sampled_mean/std``: o protocolo do V1 (512 shots x 15 repeticoes), reproduzido
  por amostragem das probabilidades exatas, que e o mesmo processo do Aer com medicao no
  fim;
- ``floor_mean``/``floor_p95``: TVD do proprio golden contra ele mesmo no mesmo protocolo
  (piso de ruido; 200 replicas da media de 15);
- ``fidelity`` e ``tvd_bound``: limite de Helstrom sqrt(1 - |Tr(rho_S G)|^2), com rho_S o
  estado reduzido do suporte do trojan no ponto de insercao. Vale para qualquer
  medicao posterior, porque o resto do circuito e unitario;
- ``visibility``: ``invisible`` (TVD exata = 0), ``masked`` (media amostrada ate o
  ``floor_p95``) ou ``visible``.

Para o V1 publicado, tambem guarda a TVD amostrada original (``tvd_published_mean``).
O limite so e calculado quando a posicao do trojan no V1 e exata
(``v1_position_method = exact``; as controladas do V1 foram intercaladas pela transpilacao).

Uma simulacao do golden salva rho_S em todos os pontos de insercao. Cada infectado e o
golden com o trojan inserido na lista expandida de portas (sem transpilar), exceto os
infectados do V1 com posicao aproximada, simulados a partir do proprio arquivo.

Uso:
  python scripts/v1_extended/exact_impact.py --workers 8
"""

from __future__ import annotations

import argparse
import bisect
import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "v1_extended"))

from qiskit import QuantumCircuit  # noqa: E402
from qiskit.quantum_info import Operator  # noqa: E402

from analyze_v1_limitations import _resolve, load_v1_qasm  # noqa: E402
from build_erratum import trojan_operation  # noqa: E402
from circuit_utils import final_measurement_mask, mps_expand  # noqa: E402

SHOTS, REPETITIONS, FLOOR_REPLICAS = 512, 15, 200
TOLERANCE = 1e-12
COLUMNS = [
    "version", "sample_id", "pair_id", "logical_group_id", "gate", "mode", "num_qubits", "tvd_exact",
    "bc_exact", "bd_exact", "tvd_sampled_mean", "tvd_sampled_std", "tvd_published_mean", "floor_mean",
    "floor_p95", "fidelity", "tvd_bound", "visibility", "rel_depth_mid", "position_method", "error",
]
_SIM: list = []


def simulator():
    from qiskit_aer import AerSimulator

    if not _SIM:
        _SIM.append(AerSimulator(method="statevector", max_parallel_threads=1))
    return _SIM[0]


def body(circuit: QuantumCircuit) -> tuple[list[tuple[Any, tuple[int, ...]]], list[int]]:
    """Corpo unitario como lista (operacao, qubits) e os indices de ``circuit.data`` de cada item."""
    data = list(circuit.data)  # no Qiskit 2.x cada acesso a circuit.data cria objetos novos
    final = final_measurement_mask(data)
    ops, indices = [], []
    for index, inst in enumerate(data):
        if final[index] or inst.operation.name in ("barrier", "delay"):
            continue
        if inst.operation.name in ("measure", "reset"):
            raise ValueError("non-unitary body")
        ops.append((inst.operation, tuple(circuit.find_bit(q).index for q in inst.qubits)))
        indices.append(index)
    return ops, indices


def run(num_qubits: int, ops, rho_saves: list[tuple[int, str, list[int]]]) -> dict[str, np.ndarray]:
    """Simula ``ops``; ``rho_saves`` = (posicao na lista, rotulo, qubits) antes da operacao."""
    from qiskit_aer.library import SaveDensityMatrix, SaveProbabilities

    circuit = QuantumCircuit(num_qubits)
    by_position: dict[int, list] = {}
    for position, label, qubits in rho_saves:
        by_position.setdefault(position, []).append((label, qubits))

    def emit(position: int) -> None:
        for label, qubits in by_position.get(position, []):
            circuit.append(SaveDensityMatrix(len(qubits), label=label), qubits)

    for position, (op, qargs) in enumerate(ops):
        emit(position)
        circuit.append(op, qargs, copy=False)
    emit(len(ops))
    circuit.append(SaveProbabilities(num_qubits, label="p"), range(num_qubits))
    result = simulator().run(circuit).result()
    if not result.success:
        raise RuntimeError(str(result.status)[:200])
    data = result.data(0)
    return {key: np.asarray(value) for key, value in data.items()}


def metrics(p: np.ndarray, q: np.ndarray) -> tuple[float, float, float]:
    tvd = 0.5 * float(np.abs(p - q).sum())
    bc = min(1.0, float(np.sqrt(np.clip(p, 0, None) * np.clip(q, 0, None)).sum()))
    tvd = 0.0 if tvd < TOLERANCE else tvd
    bc = 1.0 if bc > 1.0 - TOLERANCE else bc
    return tvd, bc, -float(np.log(max(bc, 1e-10)))


def empirical_tvd(a: np.ndarray, b: np.ndarray) -> float:
    """TVD entre duas amostras (indices de resultado) do mesmo tamanho."""
    values, inverse = np.unique(np.concatenate([a, b]), return_inverse=True)
    counts = np.zeros((2, len(values)))
    np.add.at(counts[0], inverse[: len(a)], 1)
    np.add.at(counts[1], inverse[len(a):], 1)
    return 0.5 * float(np.abs(counts[0] / len(a) - counts[1] / len(b)).sum())


def sample(cdf: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    return np.minimum(np.searchsorted(cdf, rng.random(SHOTS) * cdf[-1], side="right"), len(cdf) - 1)


def protocol(cdf_g: np.ndarray, cdf_i: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    values = [empirical_tvd(sample(cdf_g, rng), sample(cdf_i, rng)) for _ in range(REPETITIONS)]
    return float(np.mean(values)), float(np.std(values))


def fidelity_from_rho(rho: np.ndarray, gate: str, n_support: int) -> float:
    local = QuantumCircuit(n_support)
    local.append(trojan_operation(gate), range(n_support))  # suporte na ordem (controle, alvo)
    return min(1.0, abs(complex(np.trace(rho @ Operator(local).data))) ** 2)


def evaluate_pair(job: tuple[str, list[dict], dict[str, dict], str, str, int]) -> list[dict[str, Any]]:
    pair_id, erratum_rows, v1_by_sample, erratum_dir, v1_dir, seed = job
    rng = np.random.default_rng([seed, int(pair_id.split("_")[-1])])
    golden_row = next(r for r in erratum_rows if r["variant_type"] == "golden")
    golden = load_v1_qasm(Path(erratum_dir) / golden_row["original_path"])
    n = golden.num_qubits
    flat, indices = body(golden)
    ops, index_map = mps_expand(flat)

    def expanded_position(data_index: int) -> int:
        return index_map[bisect.bisect_left(indices, data_index)]

    infected_rows = [r for r in erratum_rows if r["variant_type"] == "infected" and not r["error"]]
    cases = []  # (versao, linha do erratum, indice no golden ou None, metodo)
    for row in infected_rows:
        cases.append(("v1e", row, int(row["insert_index"]), "exact"))
        method = row["v1_position_method"]
        v1_index = int(float(row["v1_insert_index"])) if method == "exact" else None
        cases.append(("v1", row, v1_index, method))

    saves = []
    for k, (version, row, index, _) in enumerate(cases):
        if index is None:
            continue
        support = [int(row["control_qubit"]), int(row["qubit"])] if row["mode"] == "controlled" else [int(row["qubit"])]
        saves.append((expanded_position(index), f"rho{k}", support))
    golden_result = run(n, ops, saves)
    p_g = golden_result["p"]
    cdf_g = np.cumsum(p_g)
    floor = [protocol(cdf_g, cdf_g, rng)[0] for _ in range(FLOOR_REPLICAS)]
    floor_mean, floor_p95 = float(np.mean(floor)), float(np.quantile(floor, 0.95))

    out = []
    for k, (version, row, index, method) in enumerate(cases):
        v1_row = v1_by_sample.get(row["sample_id"], {})
        record = {"version": version, "sample_id": row["sample_id"], "pair_id": pair_id,
                  "logical_group_id": golden_row["logical_group_id"], "gate": row["gate"], "mode": row["mode"],
                  "num_qubits": row["num_qubits"], "floor_mean": floor_mean, "floor_p95": floor_p95,
                  "rel_depth_mid": row["rel_depth_mid"] if version == "v1e" else row["v1_rel_depth_mid"],
                  "position_method": method,
                  "tvd_published_mean": v1_row.get("tvd_mean", "") if version == "v1" else ""}
        try:
            support = [int(row["control_qubit"]), int(row["qubit"])] if row["mode"] == "controlled" else [int(row["qubit"])]
            if index is not None:
                trojan_ops, _ = mps_expand([(trojan_operation(row["gate"]), tuple(support))])
                cut = expanded_position(index)
                p_i = run(n, ops[:cut] + trojan_ops + ops[cut:], [])["p"]
                fidelity = fidelity_from_rho(golden_result[f"rho{k}"], row["gate"], len(support))
            else:
                infected = load_v1_qasm(_resolve(Path(v1_dir), v1_row["infected_path"]))
                infected_ops, _ = mps_expand(body(infected)[0])
                p_i = run(n, infected_ops, [])["p"]
                fidelity = float("nan")
            tvd, bc, bd = metrics(p_g, p_i)
            mean, std = protocol(cdf_g, np.cumsum(p_i), rng)
            record.update(tvd_exact=tvd, bc_exact=bc, bd_exact=bd, tvd_sampled_mean=mean, tvd_sampled_std=std,
                          fidelity=fidelity,
                          tvd_bound=float(np.sqrt(max(0.0, 1.0 - fidelity))) if fidelity == fidelity else float("nan"),
                          visibility="invisible" if tvd == 0.0 else ("masked" if mean <= floor_p95 else "visible"),
                          error="")
        except Exception as exc:  # noqa: BLE001
            record["error"] = f"{type(exc).__name__}: {exc}"[:300]
        out.append(record)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--erratum-dir", type=Path, default=ROOT / "results/datasets/dataset_trojan_v1e/full")
    parser.add_argument("--v1-dir", type=Path, default=ROOT / "results/datasets/dataset_trojan_final/full")
    parser.add_argument("--output", type=Path, default=ROOT / "results/v1_extended/exact_impact.csv")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-pairs", type=int, default=None)
    args = parser.parse_args()

    def read(path: Path) -> list[dict[str, str]]:
        with path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    erratum = read(args.erratum_dir / "metadata_erratum.csv")
    v1 = {r["sample_id"]: r for r in read(args.v1_dir / "metadata.csv")}
    by_pair: dict[str, list[dict]] = {}
    for row in erratum:
        by_pair.setdefault(row["pair_id"], []).append(row)
    pairs = sorted(by_pair)[: args.max_pairs]
    jobs = [(p, by_pair[p], {r["sample_id"]: v1.get(r["sample_id"], {}) for r in by_pair[p]},
             str(args.erratum_dir), str(args.v1_dir), args.seed) for p in pairs]
    if args.workers > 1:
        with ProcessPoolExecutor(max_workers=args.workers) as executor:
            outputs = list(executor.map(evaluate_pair, jobs, chunksize=2))
    else:
        outputs = [evaluate_pair(job) for job in jobs]
    rows = [r for out in outputs for r in out]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    summary: dict[str, Any] = {}
    for version in ("v1", "v1e"):
        ok = [r for r in rows if r["version"] == version and not r["error"]]
        tvd = np.array([r["tvd_exact"] for r in ok])
        bound = np.array([r["tvd_bound"] for r in ok], dtype=float)
        has_bound = ~np.isnan(bound)
        summary[version] = {
            "pairs": len(ok), "errors": sum(1 for r in rows if r["version"] == version and r["error"]),
            "with_bound": int(has_bound.sum()),
            "bound_holds": int(np.sum(tvd[has_bound] <= bound[has_bound] + 1e-9)),
            "exact_zero": int(np.sum(tvd == 0.0)),
            "zero_explained_by_bound": int(np.sum((tvd == 0.0) & has_bound & (np.nan_to_num(bound, nan=1) < 1e-6))),
            "visibility": {k: sum(r["visibility"] == k for r in ok) for k in ("invisible", "masked", "visible")},
            "median_tvd_exact": float(np.median(tvd)) if len(tvd) else None,
        }
        if version == "v1":
            published = np.array([float(r["tvd_published_mean"]) for r in ok])
            summary[version]["published_minus_exact"] = {
                "mean": float(np.mean(published - tvd)), "p95_abs": float(np.quantile(np.abs(published - tvd), 0.95)),
            }
    summary_path = args.output.with_name("exact_impact_summary.json")
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
