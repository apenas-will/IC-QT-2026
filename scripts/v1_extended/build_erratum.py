#!/usr/bin/env python3
"""Errata do dataset V1 (V1-E) para a versao estendida do artigo do WTICG/SBSeg 2026.

Nao altera o V1 publicado (``results/datasets/dataset_trojan_final/full``). Para cada
infectado do V1, mantem os sorteios de porta, modo, qubit e qubit de controle
registrados em ``metadata.csv`` e corrige a posicao, que passa a seguir o que o artigo
descreve.

O injetor do V1 sorteou o indice ``k`` sobre o circuito de origem, antes da transpilacao
para o Aer, e o usou como indice global em ``circuit.data``. Isso concentrou os trojans
no inicio. Como os arquivos publicados ja sao a versao transpilada, ``k`` nao tem
correspondente neles. Por isso a posicao e sorteada de novo, com semente fixa por
amostra, sobre o circuito exportado:

- ``normal``: antes da k-esima instrucao do qubit, com k uniforme em [0, n_q];
- ``empty``: numa camada da DAG em que o qubit esta ocioso, uniforme entre elas, logo
  depois da ultima porta do qubit antes da camada;
- ``controlled``: como ``normal``, na linha do tempo do qubit (controle ou alvo) com mais
  instrucoes.

O trojan e escrito no vocabulario do golden: mantem o nome nativo se o golden ja usa
essa porta; caso contrario, e decomposto em {u, cx}, a base que a transpilacao do V1
produziu nos goldens. Golden e infectado saem do mesmo exportador. Ficam de fora os
goldens com controle de fluxo ou com medicao/reset no meio do circuito.

A posicao real do trojan no V1 (``v1_rel_depth_mid``) e o bloco contiguo que leva o
golden publicado ao infectado publicado, conferido estruturalmente.

Uso:
  python scripts/v1_extended/build_erratum.py --workers 8
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from qiskit import QuantumCircuit, transpile  # noqa: E402
from qiskit.circuit import CircuitInstruction, ControlFlowOp  # noqa: E402
from qiskit.circuit.library import HGate, TGate, XGate, YGate, ZGate  # noqa: E402

from analyze_v1_limitations import _resolve, load_v1_qasm, signature, unitary_names  # noqa: E402
from circuit_utils import (  # noqa: E402
    asap_keys, circuit_to_text, derive_logical_group_id, final_measurement_mask, split_final_measurements,
    stable_hash_int,
)

SINGLE = {"H": HGate, "T": TGate, "X": XGate, "Y": YGate, "Z": ZGate}
FALLBACK_BASIS = ["u", "cx"]
STATE_TOLERANCE = 1e-9
COPY_COLUMNS = [
    "sample_id", "base_circuit_id", "pair_id", "label", "variant_type", "mode", "gate", "qubit",
    "control_qubit", "num_qubits", "depth_before", "size_before", "source_file_path", "source_filename",
    "source_extension", "source_dataset", "source_topology", "source_family", "source_subfamily",
    "is_transpiled_variant", "num_clbits",
]
COLUMNS = COPY_COLUMNS + [
    "logical_group_id", "original_path", "infected_path", "v1_position", "position_k", "timeline_qubit",
    "timeline_length", "empty_fallback", "insert_index", "n_trojan_instructions", "encoded_trojan",
    "novel_gate_names", "golden_n_layers", "layer_lo", "layer_hi", "rel_depth_lo", "rel_depth_hi", "rel_depth_mid",
    "v1_insert_index", "v1_n_trojan_instructions", "v1_rel_depth_mid", "v1_position_method", "depth_after", "size_after", "delta_depth",
    "delta_size", "error",
]


def trojan_operation(gate: str):
    gate = gate.upper()
    if gate in SINGLE:
        return SINGLE[gate]()
    if gate.startswith("C") and gate[1:] in SINGLE:
        return SINGLE[gate[1:]]().control(1)
    raise ValueError(f"unknown V1 gate {gate!r}")


def encode(operation, vocabulary: set[str], cache: dict) -> list[tuple[Any, tuple[int, ...]]]:
    """Trojan no vocabulario do golden: nativo se o golden usa a porta; senao, em {u, cx}."""
    if operation.name in vocabulary:
        return [(operation, tuple(range(operation.num_qubits)))]
    key = (operation.name, operation.num_qubits)
    if key not in cache:
        tiny = QuantumCircuit(operation.num_qubits)
        tiny.append(operation, range(operation.num_qubits))
        out = transpile(tiny, basis_gates=FALLBACK_BASIS, optimization_level=0)  # fase global nao afeta medicao
        cache[key] = [(inst.operation, tuple(out.find_bit(q).index for q in inst.qubits)) for inst in out.data]
    return cache[key]


def asap_layers(circuit: QuantumCircuit) -> list[int]:
    """Camada ASAP de cada instrucao (a mesma numeracao de ``circuit_to_dag(c).layers()``)."""
    last: dict[Any, int] = {}
    layers = []
    for inst in circuit.data:
        wires = list(inst.qubits) + list(inst.clbits)
        layer = max((last.get(w, -1) for w in wires), default=-1) + 1
        for w in wires:
            last[w] = layer
        layers.append(layer)
    return layers


def v1_count(circuit: QuantumCircuit, qubit: int) -> int:
    """Contagem usada pelo injetor do V1 (todas as instrucoes que tocam o qubit)."""
    return sum(1 for inst in circuit.data if any(circuit.find_bit(q).index == qubit for q in inst.qubits))


def insertion_index(golden: QuantumCircuit, row: dict[str, str], seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(stable_hash_int(seed, "v1e-position", row["sample_id"]))
    data = list(golden.data)
    final = final_measurement_mask(data)
    mode, qubit = row["mode"], int(row["qubit"])
    if mode == "controlled":
        control = int(row["control_qubit"])
        # o sorteio do V1 tambem usou a linha do tempo mais longa entre controle e alvo
        timeline_qubit = control if v1_count(golden, control) >= v1_count(golden, qubit) else qubit
    else:
        timeline_qubit = qubit
    timeline = [i for i, inst in enumerate(data) if not final[i] and any(
        golden.find_bit(q).index == timeline_qubit for q in inst.qubits)]
    info = {"timeline_qubit": timeline_qubit, "timeline_length": len(timeline), "v1_position": row["position"],
            "empty_fallback": False}
    if mode == "empty":
        layers = asap_layers(golden)
        body_layers = [layers[i] for i in range(len(data)) if not final[i]]
        n_layers = (max(body_layers) + 1) if body_layers else 0
        busy = {layers[i] for i in timeline}
        idle = [layer for layer in range(n_layers) if layer not in busy]
        if idle:
            layer = int(rng.choice(idle))
            before = [i for i in timeline if layers[i] < layer]
            index = (before[-1] + 1) if before else (timeline[0] if timeline else 0)
            info.update(position_k=layer, insert_index=index)
            return info
        info["empty_fallback"] = True  # qubit sem camada ociosa: posicao uniforme na linha do tempo
    k = int(rng.integers(0, len(timeline) + 1))
    index = timeline[k] if k < len(timeline) else ((timeline[-1] + 1) if timeline else 0)
    info.update(position_k=k, insert_index=index)
    return info


_AER: list = []


def state(circuit: QuantumCircuit) -> np.ndarray:
    """Statevector do corpo unitario pelo Aer (o ``Statevector`` do Qiskit e lento com 18 qubits)."""
    from qiskit_aer import AerSimulator

    if not _AER:
        _AER.append(AerSimulator(method="statevector", max_parallel_threads=1))
    body, _ = split_final_measurements(circuit)
    unitary = QuantumCircuit(circuit.num_qubits)
    for inst in body:
        if inst.operation.name in ("barrier", "delay"):
            continue
        unitary.append(inst.operation, [circuit.find_bit(q).index for q in inst.qubits], copy=False)
    compiled = transpile(unitary, _AER[0], optimization_level=0)
    compiled.save_statevector()
    vector = np.asarray(_AER[0].run(compiled).result().get_statevector())
    return vector * np.exp(-1j * float(unitary.global_phase - compiled.global_phase))


def signatures(circuit: QuantumCircuit) -> list[tuple]:
    return [signature(circuit, inst) for inst in circuit.data]


def trojan_layers(infected: QuantumCircuit, first: int, count: int) -> dict[str, Any]:
    """Camadas da DAG do golden que comportam o trojan (instrucoes ``first`` .. ``first+count-1``)."""
    data = list(infected.data)
    trojan = set(range(first, first + count))
    final = final_measurement_mask(data)
    body = [i for i in range(len(data)) if i not in trojan and not final[i]]
    keys = asap_keys([data[i] for i in body])
    layer_of = {i: key[0] for i, key in zip(body, keys) if data[i].operation.name != "barrier"}
    n_layers = (max(layer_of.values()) + 1) if layer_of else 0
    qubits = {q for i in trojan for q in data[i].qubits}
    lo, hi = 0, n_layers
    for i, layer in layer_of.items():
        if set(data[i].qubits) & qubits:
            if i < first:
                lo = max(lo, layer + 1)
            elif i >= first + count:
                hi = min(hi, layer)
    mid = (lo + hi) / (2 * n_layers) if n_layers else 0.0
    return {"golden_n_layers": n_layers, "layer_lo": lo, "layer_hi": hi,
            "rel_depth_lo": lo / n_layers if n_layers else 0.0, "rel_depth_hi": hi / n_layers if n_layers else 0.0,
            "rel_depth_mid": mid}


def v1_placement(golden: QuantumCircuit, golden_signatures: list[tuple], dataset: Path, row: dict,
                 fallback: dict) -> dict:
    """Posicao real do trojan no V1.

    Quando o trojan e um bloco contiguo (portas simples), a posicao e exata: o bloco que
    leva o golden ao infectado publicado. A transpilacao do V1 intercala com outras
    portas a decomposicao das controladas; nesse caso fica o alinhamento textual de
    ``results/v1_limitations`` (aproximado, marcado em ``v1_position_method``).
    """
    infected = load_v1_qasm(_resolve(dataset, row["infected_path"]))
    found = signatures(infected)
    count = len(found) - len(golden_signatures)
    prefix = 0
    while prefix < len(golden_signatures) and found[prefix] == golden_signatures[prefix]:
        prefix += 1
    if count >= 1 and found[prefix + count:] == golden_signatures[prefix:]:
        layers = trojan_layers(infected, prefix, count)
        return {"v1_insert_index": prefix, "v1_rel_depth_mid": layers["rel_depth_mid"],
                "v1_n_trojan_instructions": count, "v1_position_method": "exact"}
    return {"v1_insert_index": fallback.get("insert_index", ""), "v1_rel_depth_mid": fallback.get("rel_depth_mid", ""),
            "v1_n_trojan_instructions": count, "v1_position_method": "text_alignment"}


def build_pair(job: tuple[str, list[dict[str, str]], dict, str, str, int]) -> list[dict[str, Any]]:
    pair_id, rows, positions, dataset_dir, output_dir, seed = job
    dataset, out = Path(dataset_dir), Path(output_dir)
    golden_row = next(r for r in rows if r["variant_type"] == "golden")
    golden = load_v1_qasm(_resolve(dataset, golden_row["original_path"]))
    if any(isinstance(inst.operation, ControlFlowOp) for inst in golden.data):
        return [{"pair_id": pair_id, "variant_type": "excluded", "error": "control_flow"}]
    body, _ = split_final_measurements(golden)
    if any(inst.operation.name in ("measure", "reset") for inst in body):
        return [{"pair_id": pair_id, "variant_type": "excluded", "error": "midcircuit_measurement"}]
    vocabulary = unitary_names(golden)
    golden_text = circuit_to_text(golden, "qasm2")
    golden_path = out / "golden" / f"{pair_id}.qasm"
    golden_path.parent.mkdir(parents=True, exist_ok=True)
    golden_path.write_text(golden_text, encoding="utf-8")
    reloaded_golden = load_v1_qasm(golden_path)
    golden_state = state(golden)
    if np.abs(state(reloaded_golden) - golden_state).max() > STATE_TOLERANCE:
        raise RuntimeError(f"{pair_id}: golden changed on re-export")
    golden_signatures = signatures(reloaded_golden)
    golden_v1_signatures = signatures(golden)
    group = derive_logical_group_id(golden_row)
    results = [{
        **{c: golden_row.get(c, "") for c in COPY_COLUMNS},
        "logical_group_id": group,
        "original_path": str(golden_path.relative_to(out)),
        "infected_path": "",
    }]
    cache: dict = {}
    for row in rows:
        if row["variant_type"] != "infected":
            continue
        record = {**{c: row.get(c, "") for c in COPY_COLUMNS}, "logical_group_id": group,
                  "original_path": str(golden_path.relative_to(out))}
        try:
            record.update(v1_placement(golden, golden_v1_signatures, dataset, row, positions.get(row["sample_id"], {})))
            placement = insertion_index(golden, row, seed)
            operation = trojan_operation(row["gate"])
            if row["mode"] == "controlled":
                qargs = (int(row["control_qubit"]), int(row["qubit"]))
            else:
                qargs = (int(row["qubit"]),)
            sequence = encode(operation, vocabulary, cache)
            infected = golden.copy()
            for offset, (op, local) in enumerate(sequence):
                infected.data.insert(
                    placement["insert_index"] + offset,
                    CircuitInstruction(op, tuple(infected.qubits[qargs[i]] for i in local), ()),
                )
            infected_path = out / "infected" / f"{row['sample_id']}.qasm"
            infected_path.parent.mkdir(parents=True, exist_ok=True)
            infected_path.write_text(circuit_to_text(infected, "qasm2"), encoding="utf-8")
            reloaded = load_v1_qasm(infected_path)
            # o infectado recarregado tem de ser o golden recarregado com o trojan inserido
            # exatamente no indice pedido (identidade estrutural, sem simular)
            start, count = placement["insert_index"], len(sequence)
            infected_signatures = signatures(reloaded)
            if infected_signatures[:start] + infected_signatures[start + count:] != golden_signatures:
                raise RuntimeError("infected differs from golden outside the trojan")
            names = [s[0] for s in infected_signatures[start:start + count]]
            if names != [op.name for op, _ in sequence]:
                raise RuntimeError(f"trojan not at the requested index: {names}")
            located = trojan_layers(reloaded, start, count)
            record.update(placement)
            record.update({
                "infected_path": str(infected_path.relative_to(out)),
                "n_trojan_instructions": len(sequence),
                "encoded_trojan": json.dumps([op.name for op, _ in sequence]),
                "novel_gate_names": json.dumps(sorted(unitary_names(reloaded) - unitary_names(reloaded_golden))),
                **{k: located[k] for k in ("golden_n_layers", "layer_lo", "layer_hi", "rel_depth_lo",
                                           "rel_depth_hi", "rel_depth_mid")},
                "depth_after": reloaded.depth(), "size_after": reloaded.size(),
                "delta_depth": reloaded.depth() - reloaded_golden.depth(),
                "delta_size": reloaded.size() - reloaded_golden.size(),
                "error": "",
            })
        except Exception as exc:  # noqa: BLE001
            record["error"] = f"{type(exc).__name__}: {exc}"[:300]
        results.append(record)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset-dir", type=Path, default=ROOT / "results/datasets/dataset_trojan_final/full")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--positions", type=Path, default=ROOT / "results/v1_limitations/v1_trojan_positions.csv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results/datasets/dataset_trojan_v1e/full")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--max-pairs", type=int, default=None)
    args = parser.parse_args()

    with (args.dataset_dir / "metadata.csv").open(newline="", encoding="utf-8") as handle:
        metadata = list(csv.DictReader(handle))
    with args.positions.open(newline="", encoding="utf-8") as handle:
        positions = {r["sample_id"]: r for r in csv.DictReader(handle)}
    by_pair: dict[str, list[dict[str, str]]] = {}
    for row in metadata:
        by_pair.setdefault(row["pair_id"], []).append(row)
    pairs = sorted(by_pair)[: args.max_pairs]
    jobs = [(p, by_pair[p], {r["sample_id"]: positions.get(r["sample_id"], {}) for r in by_pair[p]},
             str(args.dataset_dir), str(args.output_dir), args.seed) for p in pairs]
    if args.workers > 1:
        with ProcessPoolExecutor(max_workers=args.workers) as executor:
            outputs = list(executor.map(build_pair, jobs, chunksize=2))
    else:
        outputs = [build_pair(job) for job in jobs]

    rows = [r for out in outputs for r in out if r.get("variant_type") != "excluded"]
    excluded = Counter(r["error"] for out in outputs for r in out if r.get("variant_type") == "excluded")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / "metadata_erratum.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    from scipy import stats

    infected = [r for r in rows if r["variant_type"] == "infected" and not r["error"]]
    mids = np.array([float(r["rel_depth_mid"]) for r in infected])
    v1_mids = np.array([float(r["v1_rel_depth_mid"]) for r in infected if r["v1_rel_depth_mid"] != ""])
    method = Counter(r["v1_position_method"] for r in infected)
    novel = sum(bool(json.loads(r["novel_gate_names"])) for r in infected)
    summary = {
        "goldens": sum(r["variant_type"] == "golden" for r in rows),
        "infected": len(infected),
        "errors": sum(bool(r["error"]) for r in rows if r["variant_type"] == "infected"),
        "excluded_goldens": dict(excluded),
        "empty_fallback": sum(r["empty_fallback"] is True for r in infected),
        "infected_with_novel_gate_names": novel,
        "v1_position_method": dict(method),
        "rel_depth_mid": {
            "v1_median": round(float(np.median(v1_mids)), 4), "v1e_median": round(float(np.median(mids)), 4),
            "v1_second_half": round(float(np.mean(v1_mids > 0.5)), 4),
            "v1e_second_half": round(float(np.mean(mids > 0.5)), 4),
            "v1_ks_uniform_p": float(stats.kstest(v1_mids, "uniform").pvalue),
            "v1e_ks_uniform_p": float(stats.kstest(mids, "uniform").pvalue),
        },
        "by_mode_median_rel_depth": {
            mode: round(float(np.median([float(r["rel_depth_mid"]) for r in infected if r["mode"] == mode])), 4)
            for mode in sorted({r["mode"] for r in infected})
        },
    }
    (args.output_dir / "erratum_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
