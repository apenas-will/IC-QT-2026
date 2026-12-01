#!/usr/bin/env python3
"""Mede limitacoes do dataset V1 (material de motivacao para a versao estendida).

Nao altera o dataset V1: apenas le os arquivos publicados e grava a analise em
``results/v1_limitations/``. Para cada infectado do V1, localiza o trojan comparando com o golden e calcula:
- ``rel_depth_lo``/``rel_depth_hi``/``rel_depth_mid``: posicao real do trojan na
  profundidade do golden (intervalo de fronteiras de camada que geram a mesma DAG);
- ``index_fraction``: indice global da insercao / tamanho do golden (grandeza que o
  injetor do V1 efetivamente sorteava);
- ``logical_group_id``: agrupa variantes do mesmo circuito logico (GroupKFold);
- ``novel_gate_names``: nomes de porta presentes no infectado e ausentes no golden.

Tambem grava um ``summary.json`` com o vies de posicao, os grupos logicos, os
goldens com controle de fluxo e uma regra textual trivial usada como baseline.

Uso:
  python scripts/analyze_v1_limitations.py --dataset-dir results/datasets/dataset_trojan_final/full
"""

from __future__ import annotations

import argparse
import collections
import csv
import difflib
import json
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qiskit import QuantumCircuit, qasm2  # noqa: E402
from qiskit.circuit import ControlFlowOp  # noqa: E402

from circuit_utils import asap_keys, derive_logical_group_id, final_measurement_mask  # noqa: E402

NON_UNITARY = {"measure", "reset", "barrier", "delay"}
TRIVIAL_RULE_TOKENS = {"t", "y", "z", "ch", "cy", "cz", "cp", "h", "tdg", "s"}
OUTPUT_COLUMNS = [
    "sample_id",
    "pair_id",
    "logical_group_id",
    "gate",
    "mode",
    "num_qubits",
    "golden_n_layers",
    "trojan_found",
    "n_trojan_instructions",
    "insert_index",
    "index_fraction",
    "layer_lo",
    "layer_hi",
    "rel_depth_lo",
    "rel_depth_hi",
    "rel_depth_mid",
    "novel_gate_names",
    "golden_has_control_flow",
    "error",
]


def load_v1_qasm(path: Path) -> QuantumCircuit:
    return qasm2.load(str(path), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)


def _param_key(param: Any) -> Any:
    try:
        return round(float(param), 10)
    except (TypeError, ValueError):
        return str(param)


def signature(circuit: QuantumCircuit, instruction) -> tuple:
    return (
        instruction.operation.name,
        tuple(circuit.find_bit(q).index for q in instruction.qubits),
        tuple(circuit.find_bit(c).index for c in instruction.clbits),
        tuple(_param_key(p) for p in instruction.operation.params),
    )


def unitary_names(circuit: QuantumCircuit) -> set[str]:
    return {inst.operation.name for inst in circuit.data if inst.operation.name not in NON_UNITARY}


def find_trojan_indices(golden: QuantumCircuit, infected: QuantumCircuit) -> list[int]:
    """Indices (em ``infected.data``) das instrucoes que nao estao no golden."""
    golden_sig = [signature(golden, inst) for inst in golden.data]
    infected_sig = [signature(infected, inst) for inst in infected.data]
    matcher = difflib.SequenceMatcher(a=golden_sig, b=infected_sig, autojunk=False)
    opcodes = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    if opcodes and all(tag == "insert" for tag, *_ in opcodes):
        return [index for _, _, _, j1, j2 in opcodes for index in range(j1, j2)]
    remaining = collections.Counter(golden_sig)
    extra = []
    for index, sig in enumerate(infected_sig):
        if remaining[sig] > 0:
            remaining[sig] -= 1
        else:
            extra.append(index)
    return extra


def locate_trojan(golden: QuantumCircuit, infected: QuantumCircuit) -> dict[str, Any]:
    trojan = find_trojan_indices(golden, infected)
    if not trojan:
        return {"trojan_found": False}
    trojan_set = set(trojan)
    data = list(infected.data)
    is_final = final_measurement_mask(data)
    golden_body_indices = [i for i in range(len(data)) if i not in trojan_set and not is_final[i]]
    keys = asap_keys([data[i] for i in golden_body_indices])
    layer_of = {
        index: key[0] for index, key in zip(golden_body_indices, keys) if data[index].operation.name != "barrier"
    }
    n_layers = (max(layer_of.values()) + 1) if layer_of else 0

    first = trojan[0]
    trojan_qubits = {q for index in trojan for q in data[index].qubits}
    layer_lo, layer_hi = 0, n_layers
    for index, layer in layer_of.items():
        if not (set(data[index].qubits) & trojan_qubits):
            continue
        if index < first:
            layer_lo = max(layer_lo, layer + 1)
        elif index > trojan[-1]:
            layer_hi = min(layer_hi, layer)
    golden_size = max(1, len(golden.data))
    return {
        "trojan_found": True,
        "n_trojan_instructions": len(trojan),
        "insert_index": first,
        "index_fraction": first / golden_size,
        "golden_n_layers": n_layers,
        "layer_lo": layer_lo,
        "layer_hi": layer_hi,
        "rel_depth_lo": layer_lo / n_layers if n_layers else 0.0,
        "rel_depth_hi": layer_hi / n_layers if n_layers else 0.0,
        "rel_depth_mid": (layer_lo + layer_hi) / (2 * n_layers) if n_layers else 0.0,
    }


def _resolve(dataset_dir: Path, recorded: str) -> Path:
    marker = f"{dataset_dir.name}/"
    tail = recorded.split(marker, 1)[-1] if marker in recorded else recorded
    return dataset_dir / tail


def _quantiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {}
    array = np.asarray(values, dtype=float)
    return {f"p{int(q * 100)}": round(float(np.quantile(array, q)), 4) for q in (0.1, 0.25, 0.5, 0.75, 0.9)}


def build_summary(rows: list[dict[str, Any]], metadata: list[dict[str, str]], dataset_dir: Path) -> dict[str, Any]:
    from scipy import stats

    found = [row for row in rows if row.get("trojan_found") is True]
    mids = [row["rel_depth_mid"] for row in found]
    by_size: dict[str, list[float]] = collections.defaultdict(list)
    for row in found:
        n = int(row["num_qubits"])
        bucket = "2-4" if n <= 4 else "5-8" if n <= 8 else "9-18" if n <= 18 else ">18"
        by_size[bucket].append(row["rel_depth_mid"])

    goldens = [row for row in metadata if row["variant_type"] == "golden"]
    group_of_pair = {row["pair_id"]: row["logical_group_id"] for row in rows}
    groups = collections.Counter(group_of_pair.values())
    shared = {group: count for group, count in groups.items() if count > 1}

    novel_by_gate: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    for row in found:
        novel_by_gate[row["gate"]][0] += bool(json.loads(row["novel_gate_names"]))
        novel_by_gate[row["gate"]][1] += 1

    tp = fn = fp = tn = 0
    for row in metadata:
        recorded = row["infected_path"] or row["original_path"]
        circuit_names = set()
        with _resolve(dataset_dir, recorded).open(encoding="utf-8") as handle:
            for line in handle:
                match = re.match(r"\s*([a-z_][a-z0-9_]*)\b", line)
                if match:
                    circuit_names.add(match.group(1))
        predicted = bool(circuit_names & TRIVIAL_RULE_TOKENS)
        if row["label"] == "1":
            tp += predicted
            fn += not predicted
        else:
            fp += predicted
            tn += not predicted
    recall, specificity = tp / max(1, tp + fn), tn / max(1, tn + fp)

    control_flow_pairs = {row["pair_id"] for row in rows if row.get("golden_has_control_flow")}
    return {
        "n_infected": len(rows),
        "n_trojan_located": len(found),
        "position_bias": {
            "rel_depth_mid_quantiles": _quantiles(mids),
            "fraction_in_second_half": round(float(np.mean(np.asarray(mids) > 0.5)), 4) if mids else None,
            "ks_vs_uniform_pvalue": float(stats.kstest(mids, "uniform").pvalue) if mids else None,
            "index_fraction_quantiles": _quantiles([row["index_fraction"] for row in found]),
            "rel_depth_mid_median_by_num_qubits": {k: round(float(np.median(v)), 4) for k, v in sorted(by_size.items())},
        },
        "logical_groups": {
            "n_golden_circuits": len(goldens),
            "n_logical_groups": len(groups),
            "n_groups_with_multiple_goldens": len(shared),
            "n_goldens_in_shared_groups": sum(shared.values()),
            "examples": dict(sorted(shared.items(), key=lambda item: -item[1])[:10]),
        },
        "novel_gate_names_fraction_by_gate": {
            gate: round(count / total, 4) for gate, (count, total) in sorted(novel_by_gate.items())
        },
        "trivial_token_rule": {
            "tokens": sorted(TRIVIAL_RULE_TOKENS),
            "recall": round(recall, 4),
            "specificity": round(specificity, 4),
            "balanced_accuracy": round((recall + specificity) / 2, 4),
            "accuracy": round((tp + tn) / max(1, tp + tn + fp + fn), 4),
        },
        "goldens_with_control_flow": len(control_flow_pairs),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset-dir", type=Path, default=Path("results/datasets/dataset_trojan_final/full"))
    parser.add_argument("--output-dir", type=Path, default=Path("results/v1_limitations"))
    args = parser.parse_args()
    dataset_dir = args.dataset_dir.resolve()
    output_dir = args.output_dir.resolve()

    with (dataset_dir / "metadata.csv").open(newline="", encoding="utf-8") as handle:
        metadata = list(csv.DictReader(handle))

    golden_cache: dict[str, tuple[QuantumCircuit | None, str, bool, set[str]]] = {}
    rows: list[dict[str, Any]] = []
    for row in metadata:
        if row["variant_type"] != "infected":
            continue
        pair_id = row["pair_id"]
        if pair_id not in golden_cache:
            try:
                golden = load_v1_qasm(_resolve(dataset_dir, row["original_path"]))
                has_cf = any(isinstance(inst.operation, ControlFlowOp) for inst in golden.data)
                golden_cache[pair_id] = (golden, "", has_cf, unitary_names(golden))
            except Exception as exc:  # noqa: BLE001
                golden_cache[pair_id] = (None, f"golden:{type(exc).__name__}:{exc}", False, set())
        golden, golden_error, has_cf, golden_names = golden_cache[pair_id]
        out = {
            "sample_id": row["sample_id"],
            "pair_id": pair_id,
            "logical_group_id": derive_logical_group_id(row),
            "gate": row["gate"],
            "mode": row["mode"],
            "num_qubits": row["num_qubits"],
            "golden_has_control_flow": has_cf,
            "trojan_found": False,
            "error": golden_error,
        }
        if golden is not None:
            try:
                infected = load_v1_qasm(_resolve(dataset_dir, row["infected_path"]))
                out.update(locate_trojan(golden, infected))
                out["novel_gate_names"] = json.dumps(sorted(unitary_names(infected) - golden_names))
            except Exception as exc:  # noqa: BLE001
                out["error"] = f"infected:{type(exc).__name__}:{exc}"[:500]
        rows.append(out)

    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "v1_trojan_positions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in OUTPUT_COLUMNS})
    summary = build_summary(rows, metadata, dataset_dir)
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
