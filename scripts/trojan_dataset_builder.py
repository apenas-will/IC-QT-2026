#!/usr/bin/env python3
"""Build a trojan-injected quantum circuit dataset from data/raw/input_circuits.

The pipeline performs:
1. Recursive discovery of .qasm and .real files.
2. QASM deduplication via normalized textual hash.
3. Circuit loading and eligibility filtering.
4. Golden/infected export plus metadata/sensitivity CSVs.
5. Inventory CSV for full traceability.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import math
import random
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit_aer import AerSimulator
from qiskit.circuit import CircuitInstruction
import qiskit.circuit.library as qiskit_library
from qiskit.circuit.library import HGate, IGate, RZZGate, SwapGate, SXGate, TGate, XGate, YGate, ZGate
from qiskit.converters import circuit_to_dag

try:
    from qiskit import qasm3
except Exception:  # noqa: BLE001
    qasm3 = None

CRYGate = getattr(qiskit_library, "CRYGate", None)
CRZGate = getattr(qiskit_library, "CRZGate", None)
CSwapGate = getattr(qiskit_library, "CSwapGate", None)
PhaseGate = getattr(qiskit_library, "PhaseGate", None)
SXdgGate = getattr(qiskit_library, "SXdgGate", None)
C3SXGate = getattr(qiskit_library, "C3SXGate", None)


SUPPORTED_EXTENSIONS = {".qasm", ".real"}
MAX_DECOMPOSITION_PASSES = 10
CONTROLLED_GATES = ["CX", "CY", "CZ", "CH", "CT"]
CONDITIONAL_QASM_RE = re.compile(r"^\s*if\s*\(", re.IGNORECASE | re.MULTILINE)
GATE_DEFINITION_RE = re.compile(
    r"(?m)^(\s*gate\s+)([A-Za-z_][\w]*)(\s*(?:\([^)]*\))?\s+)([^{}]+?)(\s*\{)"
)


def _qasm2_instruction(name: str, num_params: int, num_qubits: int, constructor: Any) -> Any | None:
    if constructor is None:
        return None
    return qasm2.CustomInstruction(name, num_params, num_qubits, constructor, builtin=True)


def build_qasm2_custom_instructions() -> tuple[Any, ...]:
    candidates = [
        ("sx", 0, 1, SXGate),
        ("rzz", 1, 2, RZZGate),
        ("swap", 0, 2, SwapGate),
        ("p", 1, 1, PhaseGate),
        ("sxdg", 0, 1, SXdgGate),
        ("cry", 1, 2, CRYGate),
        ("crz", 1, 2, CRZGate),
        ("cswap", 0, 3, CSwapGate),
        ("c3sx", 0, 4, C3SXGate),
    ]
    return tuple(
        instruction
        for instruction in (
            _qasm2_instruction(name, params, qubits, constructor)
            for name, params, qubits, constructor in candidates
        )
        if instruction is not None
    )


QASM2_CUSTOM_INSTRUCTIONS = build_qasm2_custom_instructions()
OLD_METADATA_COLUMNS = [
    "sample_id",
    "base_circuit_id",
    "pair_id",
    "label",
    "variant_type",
    "original_path",
    "infected_path",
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
    "n_repetitions",
    "tvd_mean",
    "tvd_std",
    "bc_mean",
    "bc_std",
    "bd_mean",
    "bd_std",
]
OLD_SENSITIVITY_COLUMNS = [
    "sample_id",
    "base_circuit_id",
    "pair_id",
    "repetition",
    "label",
    "variant_type",
    "original_path",
    "infected_path",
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
    "tvd",
    "bc",
    "bd",
]
NATURE_COLUMNS = [
    "source_file_path",
    "source_filename",
    "source_extension",
    "source_dataset",
    "source_topology",
    "source_family",
    "source_subfamily",
    "is_transpiled_variant",
    "dedup_hash",
    "num_clbits",
    "eligible_by_threshold",
    "exclusion_reason",
]
INVENTORY_COLUMNS = [
    "source_file_path",
    "source_filename",
    "source_extension",
    "source_dataset",
    "source_topology",
    "source_family",
    "source_subfamily",
    "is_transpiled_variant",
    "dedup_hash",
    "is_duplicate_dropped",
    "duplicate_of",
    "load_status",
    "num_qubits",
    "num_clbits",
    "depth",
    "size",
    "eligible_by_threshold",
    "exclusion_reason",
]
RUNTIME_ERROR_COLUMNS = [
    "level",
    "stage",
    "base_circuit_id",
    "pair_id",
    "sample_id",
    "repetition",
    "source_file_path",
    "error_type",
    "error_message",
]


@dataclass
class PreparedCircuit:
    source_path: Path
    circuit: QuantumCircuit
    nature: dict[str, Any]
    num_qubits: int
    num_clbits: int
    depth: int
    size: int


class UnsupportedCircuitError(ValueError):
    """Raised when a circuit uses features outside this static dataset flow."""


class Injector:
    """Single-gate injector used to create infected circuit variants."""

    def __init__(self) -> None:
        self.gate_map = {
            "H": HGate(),
            "I": IGate(),
            "T": TGate(),
            "X": XGate(),
            "Y": YGate(),
            "Z": ZGate(),
        }
        self.controlled_gate_map = {
            "CX": XGate().control(1),
            "CY": YGate().control(1),
            "CZ": ZGate().control(1),
            "CH": HGate().control(1),
            "CT": TGate().control(1),
        }

    def _count_gates_in_qubit(self, circuit: QuantumCircuit, qubit_index: int) -> int:
        count = 0
        for inst in circuit.data:
            if any(qubit._index == qubit_index for qubit in inst.qubits):
                count += 1
        return count

    def _get_empty_positions(self, circuit: QuantumCircuit) -> dict[int, set[int]]:
        dag = circuit_to_dag(circuit)
        all_qubits = set(range(circuit.num_qubits))
        empty_positions: dict[int, set[int]] = {}
        for layer_idx, layer in enumerate(dag.layers()):
            used_qubits: set[int] = set()
            for op in layer["graph"].op_nodes():
                used_qubits.update(qubit._index for qubit in op.qargs)
            available = all_qubits - used_qubits
            if available:
                empty_positions[layer_idx] = available
        return empty_positions

    def insert(
        self,
        rng: np.random.Generator,
        circuit: QuantumCircuit,
        gate: str,
        mode: str,
    ) -> tuple[QuantumCircuit, dict[str, Any]]:
        """Insert a gate and return (infected_circuit, insertion_info)."""
        gate_key = gate.upper()
        if mode == "controlled":
            return self._insert_controlled(rng=rng, circuit=circuit, gate=gate_key)

        if gate_key not in self.gate_map:
            raise ValueError(f"Unsupported gate {gate}")

        circuit_copy = circuit.copy()
        gate_obj = self.gate_map[gate_key]

        if mode == "empty":
            empty_positions = self._get_empty_positions(circuit_copy)
            if not empty_positions:
                mode = "normal"

        if mode == "empty":
            layer = int(rng.choice(list(empty_positions.keys())))
            qubit = int(rng.choice(list(empty_positions[layer])))
            position = layer
            is_empty = True
            insert_index = layer + 1
        else:
            qubit = int(rng.integers(0, circuit_copy.num_qubits))
            max_position = self._count_gates_in_qubit(circuit_copy, qubit)
            position = int(rng.integers(0, max_position + 1))
            is_empty = False
            insert_index = position

        instruction = CircuitInstruction(
            operation=gate_obj,
            qubits=(circuit_copy.qubits[qubit],),
            clbits=(),
        )
        circuit_copy.data.insert(insert_index, instruction)

        info = {
            "mode": mode,
            "gate": gate_key,
            "qubit": qubit,
            "control_qubit": -1,
            "position": position,
            "is_empty_insert": is_empty,
        }
        return circuit_copy, info

    def _insert_controlled(
        self,
        rng: np.random.Generator,
        circuit: QuantumCircuit,
        gate: str,
    ) -> tuple[QuantumCircuit, dict[str, Any]]:
        gate_key = gate.upper()
        if gate_key not in self.controlled_gate_map:
            raise ValueError(f"Unsupported controlled gate {gate}")
        if circuit.num_qubits < 2:
            raise ValueError("Controlled insertion requires at least 2 qubits.")

        circuit_copy = circuit.copy()
        qubits = rng.choice(circuit_copy.num_qubits, size=2, replace=False)
        control_qubit = int(qubits[0])
        target_qubit = int(qubits[1])
        max_position = max(
            self._count_gates_in_qubit(circuit_copy, control_qubit),
            self._count_gates_in_qubit(circuit_copy, target_qubit),
        )
        position = int(rng.integers(0, max_position + 1))

        instruction = CircuitInstruction(
            operation=self.controlled_gate_map[gate_key],
            qubits=(circuit_copy.qubits[control_qubit], circuit_copy.qubits[target_qubit]),
            clbits=(),
        )
        circuit_copy.data.insert(position, instruction)

        return circuit_copy, {
            "mode": "controlled",
            "gate": gate_key,
            "qubit": target_qubit,
            "control_qubit": control_qubit,
            "position": position,
            "is_empty_insert": False,
        }


class Evaluator:
    """Circuit evaluator using sparse probability metrics from sampled counts."""

    def __init__(self, backend: AerSimulator | None = None):
        self.backend = backend if backend is not None else create_aer_simulator()

    @staticmethod
    def _prepare_for_measurement(circuit: QuantumCircuit) -> QuantumCircuit:
        prepared = circuit.copy()
        if hasattr(prepared, "remove_final_measurements"):
            prepared = prepared.remove_final_measurements(inplace=False)
        prepared.measure_all()
        return prepared

    @staticmethod
    def _counts_to_probabilities(counts: dict[str, int]) -> dict[str, float]:
        total = sum(counts.values())
        if total <= 0:
            raise ValueError("Counts dictionary is empty.")
        return {bitstring.replace(" ", ""): value / total for bitstring, value in counts.items()}

    @staticmethod
    def total_variation_distance(p: dict[str, float], q: dict[str, float]) -> float:
        keys = set(p) | set(q)
        return 0.5 * sum(abs(p.get(k, 0.0) - q.get(k, 0.0)) for k in keys)

    @staticmethod
    def bhattacharyya_coefficient(p: dict[str, float], q: dict[str, float]) -> float:
        keys = set(p) | set(q)
        return sum(math.sqrt(p.get(k, 0.0) * q.get(k, 0.0)) for k in keys)

    @staticmethod
    def bhattacharyya_distance(bc: float) -> float:
        return -math.log(max(bc, 1e-10))

    def evaluate_circuits(self, circ1: QuantumCircuit, circ2: QuantumCircuit, shots: int) -> dict[str, float]:
        if circ1.num_qubits != circ2.num_qubits:
            raise ValueError("Both circuits must have the same number of qubits.")

        c1 = make_backend_compatible(self._prepare_for_measurement(circ1), self.backend)
        c2 = make_backend_compatible(self._prepare_for_measurement(circ2), self.backend)

        counts1 = self.backend.run(c1, shots=shots).result().get_counts()
        counts2 = self.backend.run(c2, shots=shots).result().get_counts()

        p1 = self._counts_to_probabilities(counts1)
        p2 = self._counts_to_probabilities(counts2)
        bc = self.bhattacharyya_coefficient(p1, p2)

        return {
            "tvd": self.total_variation_distance(p1, p2),
            "bc": bc,
            "bd": self.bhattacharyya_distance(bc),
        }


def normalize_qasm_text(text: str) -> str:
    """Normalize QASM text for content-hash deduplication."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL)
    lines = []
    for line in text.splitlines():
        cleaned = re.sub(r"//.*$", "", line).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def hash_qasm_normalized(text: str) -> str:
    normalized = normalize_qasm_text(text)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def create_aer_simulator(
    device: str = "GPU",
    method: str = "statevector",
    gpu_fallback_to_cpu: bool = True,
) -> AerSimulator:
    """Create the Aer backend, preferring GPU but keeping CPU fallback available."""
    requested_device = device.upper()
    try:
        return AerSimulator(method=method, device=requested_device)
    except Exception as exc:  # noqa: BLE001
        if requested_device != "GPU" or not gpu_fallback_to_cpu:
            raise
        print(f"GPU AerSimulator unavailable ({type(exc).__name__}: {exc}); falling back to CPU.")
        return AerSimulator(method=method, device="CPU")


def discover_circuit_files(input_dir: Path) -> list[Path]:
    files = [
        path
        for path in input_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    return sorted(files)


def infer_circuit_nature(path: Path, input_root: Path) -> dict[str, Any]:
    rel = path.relative_to(input_root)
    parts = rel.parts
    stem = path.stem
    stem_low = stem.lower()

    if parts and parts[0].lower() == "revlib":
        dataset = "revlib"
        topology = "reversible"
        family = stem_low.split("_")[0]
        subfamily = ""
    elif parts and parts[0] == "QASMBench":
        dataset = "QASMBench"
        topology = parts[1] if len(parts) > 1 else "unknown"
        bucket = parts[2] if len(parts) > 2 else stem_low
        family = re.sub(r"_n\d+.*$", "", bucket.lower())
        subfamily = bucket
    elif parts and parts[0] == "Veri-Q Benchmark":
        dataset = "Veri-Q Benchmark"
        topology = parts[1] if len(parts) > 1 else "unknown"
        family = parts[2].lower() if len(parts) > 2 else stem_low
        subfamily = parts[3] if len(parts) > 3 else ""
    else:
        dataset = "other"
        topology = parts[0] if parts else "unknown"
        family = stem_low.split("_")[0]
        subfamily = ""

    is_transpiled = "transpiled" in stem_low

    return {
        "source_file_path": rel.as_posix(),
        "source_filename": path.name,
        "source_extension": path.suffix.lower(),
        "source_dataset": dataset,
        "source_topology": topology,
        "source_family": family,
        "source_subfamily": subfamily,
        "is_transpiled_variant": is_transpiled,
    }


def _revlib_qubits(
    names: list[str],
    var_map: dict[str, int],
    line_no: int,
    line: str,
) -> list[int]:
    try:
        return [var_map[name] for name in names]
    except KeyError as exc:
        raise ValueError(f"Unknown RevLib variable {exc.args[0]!r} at line {line_no}: {line}") from exc


def _validate_revlib_arity(gate_type: str, qubits: list[int], line_no: int, line: str) -> None:
    if gate_type == "t":
        return
    expected_arity = int(gate_type[1:])
    if expected_arity != len(qubits):
        raise ValueError(
            f"Invalid RevLib gate arity at line {line_no}: "
            f"{gate_type} expects {expected_arity}, got {len(qubits)}: {line}"
        )


def _append_revlib_instruction(circuit: QuantumCircuit, operation: Any, qubits: list[int]) -> None:
    qargs = [circuit.qubits[qubit] for qubit in qubits]
    if hasattr(circuit, "append"):
        circuit.append(operation, qargs)
        return
    circuit.data.append(
        CircuitInstruction(
            operation=operation,
            qubits=tuple(qargs),
            clbits=(),
        )
    )


def _apply_revlib_toffoli_gate(
    circuit: QuantumCircuit,
    gate_type: str,
    qubits: list[int],
    line_no: int = 0,
    line: str = "",
) -> None:
    _validate_revlib_arity(gate_type, qubits, line_no, line)
    if len(qubits) == 1:
        circuit.x(qubits[0])
    elif len(qubits) == 2:
        control, target = qubits
        circuit.cx(control, target)
    else:
        *controls, target = qubits
        circuit.mcx(controls, target)


def _apply_revlib_fredkin_gate(
    circuit: QuantumCircuit,
    gate_type: str,
    qubits: list[int],
    line_no: int,
    line: str,
) -> None:
    _validate_revlib_arity(gate_type, qubits, line_no, line)
    if len(qubits) < 2:
        raise ValueError(f"Invalid RevLib Fredkin arity at line {line_no}: {line}")
    if len(qubits) == 2:
        left, right = qubits
        if hasattr(circuit, "swap"):
            circuit.swap(left, right)
        else:
            _append_revlib_instruction(circuit, SwapGate(), qubits)
    elif len(qubits) == 3 and hasattr(circuit, "cswap"):
        control, left, right = qubits
        circuit.cswap(control, left, right)
    else:
        *controls, left, right = qubits
        _append_revlib_instruction(circuit, SwapGate().control(len(controls)), [*controls, left, right])


def _apply_revlib_builtin_gate(
    circuit: QuantumCircuit,
    gate_type: str,
    qubits: list[int],
    line_no: int,
    line: str,
) -> None:
    if gate_type == "p":
        if len(qubits) != 3:
            raise ValueError(f"Invalid RevLib Peres arity at line {line_no}: {line}")
        _apply_revlib_toffoli_gate(circuit, "t3", qubits, line_no, line)
        _apply_revlib_toffoli_gate(circuit, "t2", qubits[:2], line_no, line)
    elif gate_type == "pi":
        if len(qubits) != 3:
            raise ValueError(f"Invalid RevLib inverse Peres arity at line {line_no}: {line}")
        _apply_revlib_toffoli_gate(circuit, "t2", qubits[:2], line_no, line)
        _apply_revlib_toffoli_gate(circuit, "t3", qubits, line_no, line)
    elif gate_type == "v":
        if len(qubits) != 2:
            raise ValueError(f"Invalid RevLib v arity at line {line_no}: {line}")
        _append_revlib_instruction(circuit, SXGate().control(1), qubits)
    elif gate_type == "v+":
        if len(qubits) != 2:
            raise ValueError(f"Invalid RevLib v+ arity at line {line_no}: {line}")
        _append_revlib_instruction(circuit, SXGate().inverse().control(1), qubits)
    elif gate_type == "t" or re.fullmatch(r"t\d+", gate_type):
        _apply_revlib_toffoli_gate(circuit, gate_type, qubits, line_no, line)
    elif re.fullmatch(r"f\d+", gate_type):
        _apply_revlib_fredkin_gate(circuit, gate_type, qubits, line_no, line)
    else:
        raise ValueError(f"Unsupported RevLib gate {gate_type!r} at line {line_no}: {line}")


def _apply_revlib_gate(
    circuit: QuantumCircuit,
    gate_type: str,
    qubit_names: list[str],
    var_map: dict[str, int],
    macros: dict[str, tuple[list[str], list[str]]],
    line_no: int,
    line: str,
    macro_stack: tuple[str, ...] = (),
) -> None:
    if gate_type in macros:
        if gate_type in macro_stack:
            raise ValueError(f"Recursive RevLib macro {gate_type!r} at line {line_no}: {line}")
        parameters, body = macros[gate_type]
        if len(parameters) != len(qubit_names):
            raise ValueError(
                f"Invalid RevLib macro arity at line {line_no}: "
                f"{gate_type} expects {len(parameters)}, got {len(qubit_names)}: {line}"
            )
        replacements = dict(zip(parameters, qubit_names, strict=True))
        for body_line in body:
            body_parts = body_line.split()
            expanded_names = [replacements.get(name, name) for name in body_parts[1:]]
            _apply_revlib_gate(
                circuit,
                body_parts[0],
                expanded_names,
                var_map,
                macros,
                line_no,
                line,
                (*macro_stack, gate_type),
            )
        return

    qubits = _revlib_qubits(qubit_names, var_map, line_no, line)
    _apply_revlib_builtin_gate(circuit, gate_type, qubits, line_no, line)


def _parse_revlib_macros(lines: list[str]) -> dict[str, tuple[list[str], list[str]]]:
    macros: dict[str, tuple[list[str], list[str]]] = {}
    current_name = ""
    current_params: list[str] = []
    current_body: list[str] = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(".define"):
            parts = line.split()
            if len(parts) < 2:
                continue
            current_name = parts[1]
            current_params = parts[2:]
            current_body = []
            continue
        if line.startswith(".enddefine"):
            if current_name:
                macros[current_name] = (current_params, current_body)
            current_name = ""
            current_params = []
            current_body = []
            continue
        if current_name and not line.startswith("."):
            current_body.append(line)

    return macros


def load_revlib_circuit(filepath: Path) -> QuantumCircuit:
    """Load a RevLib .real file into a QuantumCircuit.

    Supports MCT, controlled-V, Peres, inverse Peres, and Fredkin-family
    RevLib gates. Macro bodies are expanded only when called from the circuit
    body, avoiding accidental execution of formal parameters from .define.
    """
    with filepath.open("r", encoding="utf-8", errors="ignore") as file_obj:
        lines = file_obj.readlines()

    macros = _parse_revlib_macros(lines)
    var_map: dict[str, int] = {}
    circuit: QuantumCircuit | None = None
    in_begin = False
    in_define = False

    for line_no, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(".define"):
            in_define = True
            continue
        if line.startswith(".enddefine"):
            in_define = False
            continue
        if in_define:
            continue
        if line.startswith(".numvars"):
            n_qubits = int(line.split()[1])
            circuit = QuantumCircuit(n_qubits)
            continue
        if line.startswith(".variables"):
            variables = line.split()[1:]
            var_map = {name: idx for idx, name in enumerate(variables)}
            continue
        if line.startswith(".begin"):
            in_begin = True
            continue
        if line.startswith(".end"):
            in_begin = False
            continue
        if line.startswith(".") or not in_begin:
            continue
        if circuit is None:
            raise ValueError(f"Missing .numvars before gates in {filepath}")

        parts = line.split()
        _apply_revlib_gate(
            circuit=circuit,
            gate_type=parts[0],
            qubit_names=parts[1:],
            var_map=var_map,
            macros=macros,
            line_no=line_no,
            line=line,
        )

    if circuit is None:
        raise ValueError(f"Invalid RevLib file: {filepath}")

    return circuit


def has_unsupported_conditionals(circuit: QuantumCircuit) -> bool:
    for instruction in getattr(circuit, "data", []):
        operation = getattr(instruction, "operation", None)
        if getattr(operation, "condition", None) is not None:
            return True
        if getattr(operation, "condition_expr", None) is not None:
            return True
        if getattr(operation, "blocks", None):
            return True
    return False


def _count_qasm_arguments(arguments: str) -> int:
    cleaned = arguments.strip()
    if not cleaned:
        return 0
    return len([part for part in cleaned.split(",") if part.strip()])


def _rename_duplicate_gate_definitions(text: str) -> str:
    seen: dict[str, int] = {}
    duplicate_renames: dict[str, dict[int, str]] = {}

    def rename_definition(match: re.Match[str]) -> str:
        prefix, name, params, qargs, suffix = match.groups()
        arity = _count_qasm_arguments(qargs)
        count = seen.get(name, 0)
        seen[name] = count + 1
        if count == 0:
            return match.group(0)
        renamed = f"{name}__{arity}"
        duplicate_renames.setdefault(name, {})[arity] = renamed
        return f"{prefix}{renamed}{params}{qargs}{suffix}"

    renamed_text = GATE_DEFINITION_RE.sub(rename_definition, text)
    if not duplicate_renames:
        return renamed_text

    for original_name, arity_map in duplicate_renames.items():
        call_re = re.compile(
            rf"(?<!gate )\b{re.escape(original_name)}(\s*(?:\([^;{{}}]*\))?\s+)([^;{{}}]+)(;)"
        )

        def rename_call(match: re.Match[str]) -> str:
            arity = _count_qasm_arguments(match.group(2))
            replacement = arity_map.get(arity)
            if replacement is None:
                return match.group(0)
            return f"{replacement}{match.group(1)}{match.group(2)}{match.group(3)}"

        renamed_text = call_re.sub(rename_call, renamed_text)

    return renamed_text


def preprocess_qasm2_text(text: str) -> str:
    return _rename_duplicate_gate_definitions(text)


def _qasm2_loads(text: str, source_path: Path) -> QuantumCircuit:
    if hasattr(qasm2, "loads"):
        return qasm2.loads(text, custom_instructions=QASM2_CUSTOM_INSTRUCTIONS)

    with tempfile.NamedTemporaryFile("w", suffix=".qasm", encoding="utf-8", delete=False) as file_obj:
        file_obj.write(text)
        temp_path = Path(file_obj.name)
    try:
        return qasm2.load(str(temp_path), custom_instructions=QASM2_CUSTOM_INSTRUCTIONS)
    finally:
        try:
            temp_path.unlink()
        except OSError:
            pass


def load_qasm_circuit(path: Path) -> QuantumCircuit:
    text = path.read_text(encoding="utf-8", errors="ignore")
    first_statement = normalize_qasm_text(text).splitlines()[0] if normalize_qasm_text(text) else ""

    if first_statement.upper().startswith("OPENQASM 3"):
        if qasm3 is None or not hasattr(qasm3, "loads"):
            raise UnsupportedCircuitError("OpenQASM 3 parser is unavailable in this Qiskit environment")
        try:
            circuit = qasm3.loads(text)
        except Exception as exc:  # noqa: BLE001
            raise UnsupportedCircuitError(f"OpenQASM 3 circuit is unsupported: {exc}") from exc
        if has_unsupported_conditionals(circuit):
            raise UnsupportedCircuitError("OpenQASM 3 dynamic/control-flow circuit is unsupported")
        return normalize_loaded_circuit(circuit)

    if CONDITIONAL_QASM_RE.search(text):
        raise UnsupportedCircuitError("QASM conditionals are unsupported by this static export/simulation flow")

    processed_text = preprocess_qasm2_text(text)
    if processed_text == text:
        circuit = qasm2.load(str(path), custom_instructions=QASM2_CUSTOM_INSTRUCTIONS)
    else:
        circuit = _qasm2_loads(processed_text, path)

    if has_unsupported_conditionals(circuit):
        raise UnsupportedCircuitError("QASM conditionals are unsupported by this static export/simulation flow")
    return normalize_loaded_circuit(circuit)


def load_circuit(path: Path) -> QuantumCircuit:
    if path.suffix.lower() == ".real":
        return load_revlib_circuit(path)
    if path.suffix.lower() == ".qasm":
        return load_qasm_circuit(path)
    raise ValueError(f"Unsupported extension for {path}")


def _operation_names(circuit: QuantumCircuit) -> tuple[str, ...]:
    return tuple(inst.operation.name for inst in circuit.data)


def normalize_loaded_circuit(circuit: QuantumCircuit) -> QuantumCircuit:
    """Decompose QASM-defined macros before export/simulation.

    QASM files can define composite gates such as add4/majority/unmaj. Qiskit
    can parse them, but Aer cannot execute these custom macro names directly.
    Repeated decomposition flattens those definitions into supported lower-level
    operations while leaving already-flat circuits unchanged.
    """
    normalized = circuit
    if not hasattr(normalized, "decompose"):
        return normalized

    for _ in range(MAX_DECOMPOSITION_PASSES):
        before_names = _operation_names(normalized)
        decomposed = normalized.decompose()
        after_names = _operation_names(decomposed)
        normalized = decomposed
        if after_names == before_names:
            break

    return normalized


def make_backend_compatible(circuit: QuantumCircuit, backend: AerSimulator | None = None) -> QuantumCircuit:
    """Return a version decomposed/transpiled for Aer execution and QASM export."""
    if has_unsupported_conditionals(circuit):
        raise UnsupportedCircuitError("Conditional/control-flow circuit is unsupported")
    if backend is not None:
        transpiled = transpile(circuit, backend=backend, optimization_level=0)
        if has_unsupported_conditionals(transpiled):
            raise UnsupportedCircuitError("Conditional/control-flow circuit is unsupported after transpilation")
        return transpiled
    normalized = normalize_loaded_circuit(circuit)
    if has_unsupported_conditionals(normalized):
        raise UnsupportedCircuitError("Conditional/control-flow circuit is unsupported after normalization")
    return normalized


def write_csv(rows: list[dict[str, Any]], path: Path, columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file_obj:
        writer = csv.DictWriter(file_obj, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in columns})


def build_inventory(
    input_dir: Path,
    max_qubits: int,
    max_depth: int,
    max_circuits: int | None,
) -> tuple[list[PreparedCircuit], list[dict[str, Any]]]:
    rng_files = discover_circuit_files(input_dir)

    qasm_canonical: dict[str, Path] = {}
    inventory_rows: list[dict[str, Any]] = []
    for source_path in rng_files:
        nature = infer_circuit_nature(source_path, input_dir)
        dedup_hash = ""
        is_duplicate_dropped = False
        duplicate_of = ""

        if source_path.suffix.lower() == ".qasm":
            try:
                text = source_path.read_text(encoding="utf-8", errors="ignore")
                dedup_hash = hash_qasm_normalized(text)
                if dedup_hash in qasm_canonical:
                    is_duplicate_dropped = True
                    duplicate_of = qasm_canonical[dedup_hash].relative_to(input_dir).as_posix()
                else:
                    qasm_canonical[dedup_hash] = source_path
            except Exception as exc:  # noqa: BLE001
                inventory_rows.append(
                    {
                        **nature,
                        "dedup_hash": "",
                        "is_duplicate_dropped": False,
                        "duplicate_of": "",
                        "load_status": "hash_error",
                        "num_qubits": "",
                        "num_clbits": "",
                        "depth": "",
                        "size": "",
                        "eligible_by_threshold": False,
                        "exclusion_reason": f"hash_error:{exc}",
                    }
                )
                continue

        load_status = "pending"
        exclusion_reason = ""
        num_qubits = ""
        num_clbits = ""
        depth = ""
        size = ""
        eligible = False

        if is_duplicate_dropped:
            load_status = "duplicate_dropped"
            exclusion_reason = "qasm_duplicate"

        inventory_rows.append(
            {
                **nature,
                "dedup_hash": dedup_hash,
                "is_duplicate_dropped": is_duplicate_dropped,
                "duplicate_of": duplicate_of,
                "load_status": load_status,
                "num_qubits": num_qubits,
                "num_clbits": num_clbits,
                "depth": depth,
                "size": size,
                "eligible_by_threshold": eligible,
                "exclusion_reason": exclusion_reason,
            }
        )

    prepared: list[PreparedCircuit] = []
    eligible_count = 0

    for row in inventory_rows:
        if row["is_duplicate_dropped"]:
            continue
        source_path = input_dir / row["source_file_path"]

        if max_circuits is not None and eligible_count >= max_circuits:
            row["load_status"] = "skipped_by_limit"
            row["eligible_by_threshold"] = False
            row["exclusion_reason"] = "max_circuits_limit"
            continue

        try:
            circuit = load_circuit(source_path)
            depth = int(circuit.depth() or 0)
            size = int(circuit.size())
            num_qubits = int(circuit.num_qubits)
            num_clbits = int(circuit.num_clbits)

            too_many_qubits = num_qubits > max_qubits
            too_deep = depth > max_depth

            if too_many_qubits:
                row["load_status"] = "loaded"
                row["eligible_by_threshold"] = False
                row["exclusion_reason"] = "too_many_qubits"
            elif too_deep:
                row["load_status"] = "loaded"
                row["eligible_by_threshold"] = False
                row["exclusion_reason"] = "too_deep"
            else:
                row["load_status"] = "loaded"
                row["eligible_by_threshold"] = True
                row["exclusion_reason"] = ""
                prepared.append(
                    PreparedCircuit(
                        source_path=source_path,
                        circuit=circuit,
                        nature={
                            **{key: row[key] for key in NATURE_COLUMNS if key in row},
                            "num_clbits": num_clbits,
                            "eligible_by_threshold": True,
                            "exclusion_reason": "",
                        },
                        num_qubits=num_qubits,
                        num_clbits=num_clbits,
                        depth=depth,
                        size=size,
                    )
                )
                eligible_count += 1

            row["num_qubits"] = num_qubits
            row["num_clbits"] = num_clbits
            row["depth"] = depth
            row["size"] = size

        except UnsupportedCircuitError as exc:
            error_message = str(exc).replace("\n", " ")
            row["load_status"] = "unsupported"
            row["eligible_by_threshold"] = False
            row["exclusion_reason"] = f"unsupported:{error_message}"
            print(f"Skipping unsupported circuit {row['source_file_path']}: {error_message}")
        except Exception as exc:  # noqa: BLE001
            error_message = str(exc).replace("\n", " ")
            row["load_status"] = "parse_error"
            row["eligible_by_threshold"] = False
            row["exclusion_reason"] = f"parse_error:{type(exc).__name__}:{error_message}"
            print(
                "Skipping invalid circuit "
                f"{row['source_file_path']}: {type(exc).__name__}: {error_message}"
            )

    return prepared, inventory_rows


def relative_output_path(path: Path) -> str:
    try:
        return path.relative_to(Path.cwd()).as_posix()
    except ValueError:
        return path.as_posix()


def choose_insertion_mode(
    rng: np.random.Generator,
    modes: list[str],
    circuit: QuantumCircuit,
) -> str:
    viable_modes = [mode.lower() for mode in modes]
    if circuit.num_qubits < 2:
        viable_modes = [mode for mode in viable_modes if mode != "controlled"]
    if not viable_modes:
        viable_modes = ["normal"]
    return str(rng.choice(viable_modes))


def choose_insertion_gate(rng: np.random.Generator, mode: str, gates: list[str]) -> str:
    if mode == "controlled":
        return str(rng.choice(CONTROLLED_GATES)).upper()
    return str(rng.choice(gates)).upper()


def append_runtime_error(
    rows: list[dict[str, Any]],
    *,
    stage: str,
    base_circuit_id: int,
    pair_id: str,
    source_file_path: Path,
    exc: Exception,
    sample_id: str = "",
    repetition: int | str = "",
) -> None:
    rows.append(
        {
            "level": "circuit",
            "stage": stage,
            "base_circuit_id": base_circuit_id,
            "pair_id": pair_id,
            "sample_id": sample_id,
            "repetition": repetition,
            "source_file_path": source_file_path.as_posix(),
            "error_type": type(exc).__name__,
            "error_message": str(exc).replace("\n", " "),
        }
    )


def cleanup_partial_outputs(paths: list[Path]) -> None:
    for path in paths:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


def generate_trojan_and_sensitivity_dataset(
    prepared_circuits: list[PreparedCircuit],
    injector: Injector,
    evaluator: Evaluator,
    export_dir: Path,
    split_name: str,
    n_infected_per_circuit: int,
    n_repetitions: int,
    gates: list[str],
    modes: list[str],
    shots: int,
    seed: int | None,
    ignore_runtime_errors: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    rng = np.random.default_rng(seed)
    random.seed(seed)

    split_dir = export_dir / split_name
    golden_dir = split_dir / "golden"
    infected_dir = split_dir / "infected"
    golden_dir.mkdir(parents=True, exist_ok=True)
    infected_dir.mkdir(parents=True, exist_ok=True)

    metadata_rows: list[dict[str, Any]] = []
    sensitivity_rows: list[dict[str, Any]] = []
    runtime_error_rows: list[dict[str, Any]] = []

    for base_circuit_id, prepared in enumerate(prepared_circuits):
        base_circuit = prepared.circuit.copy()
        base_name = f"circuit_{base_circuit_id:05d}"
        common_nature = {**prepared.nature}
        golden_path = golden_dir / f"{base_name}.qasm"
        circuit_metadata_rows: list[dict[str, Any]] = []
        circuit_sensitivity_rows: list[dict[str, Any]] = []
        circuit_output_paths = [golden_path]
        circuit_failed = False

        try:
            base_export_circuit = make_backend_compatible(base_circuit, getattr(evaluator, "backend", None))
        except Exception as exc:  # noqa: BLE001
            append_runtime_error(
                runtime_error_rows,
                stage="golden_transpile",
                base_circuit_id=base_circuit_id,
                pair_id=base_name,
                source_file_path=prepared.source_path,
                exc=exc,
            )
            cleanup_partial_outputs(circuit_output_paths)
            continue

        try:
            qasm2.dump(base_export_circuit, str(golden_path))
        except Exception as exc:  # noqa: BLE001
            append_runtime_error(
                runtime_error_rows,
                stage="golden_export",
                base_circuit_id=base_circuit_id,
                pair_id=base_name,
                source_file_path=prepared.source_path,
                exc=exc,
            )
            cleanup_partial_outputs(circuit_output_paths)
            continue

        circuit_metadata_rows.append(
            {
                "sample_id": f"{base_name}_golden",
                "base_circuit_id": base_circuit_id,
                "pair_id": base_name,
                "label": 0,
                "variant_type": "golden",
                "original_path": relative_output_path(golden_path),
                "infected_path": "",
                "mode": "",
                "gate": "",
                "qubit": -1,
                "control_qubit": -1,
                "position": -1,
                "is_empty_insert": False,
                "num_qubits": prepared.num_qubits,
                "depth_before": prepared.depth,
                "size_before": prepared.size,
                "depth_after": prepared.depth,
                "size_after": prepared.size,
                "delta_depth": 0,
                "delta_size": 0,
                "n_repetitions": 0,
                "tvd_mean": 0.0,
                "tvd_std": 0.0,
                "bc_mean": 1.0,
                "bc_std": 0.0,
                "bd_mean": 0.0,
                "bd_std": 0.0,
                **common_nature,
            }
        )

        for infected_idx in range(n_infected_per_circuit):
            infected_name = f"{base_name}_infected_{infected_idx:05d}"
            infected_path = infected_dir / f"{infected_name}.qasm"
            circuit_output_paths.append(infected_path)
            try:
                selected_mode = choose_insertion_mode(rng, modes, base_circuit)
                selected_gate = choose_insertion_gate(rng, selected_mode, gates)

                infected_circuit, insert_info = injector.insert(
                    rng=rng,
                    circuit=base_circuit,
                    gate=selected_gate,
                    mode=selected_mode,
                )
            except Exception as exc:  # noqa: BLE001
                append_runtime_error(
                    runtime_error_rows,
                    stage="infected_insert",
                    base_circuit_id=base_circuit_id,
                    pair_id=base_name,
                    sample_id=infected_name,
                    source_file_path=prepared.source_path,
                    exc=exc,
                )
                circuit_failed = True
                break

            try:
                infected_export_circuit = make_backend_compatible(
                    infected_circuit,
                    getattr(evaluator, "backend", None),
                )
            except Exception as exc:  # noqa: BLE001
                append_runtime_error(
                    runtime_error_rows,
                    stage="infected_transpile",
                    base_circuit_id=base_circuit_id,
                    pair_id=base_name,
                    sample_id=infected_name,
                    source_file_path=prepared.source_path,
                    exc=exc,
                )
                circuit_failed = True
                break

            try:
                qasm2.dump(infected_export_circuit, str(infected_path))
            except Exception as exc:  # noqa: BLE001
                append_runtime_error(
                    runtime_error_rows,
                    stage="infected_export",
                    base_circuit_id=base_circuit_id,
                    pair_id=base_name,
                    sample_id=infected_name,
                    source_file_path=prepared.source_path,
                    exc=exc,
                )
                circuit_failed = True
                break

            try:
                depth_after = int(infected_export_circuit.depth() or 0)
                size_after = int(infected_export_circuit.size())
                delta_depth = depth_after - prepared.depth
                delta_size = size_after - prepared.size

                tvd_values: list[float] = []
                bc_values: list[float] = []
                bd_values: list[float] = []

                for repetition in range(n_repetitions):
                    try:
                        metrics = evaluator.evaluate_circuits(
                            base_export_circuit,
                            infected_export_circuit,
                            shots=shots,
                        )
                    except Exception as exc:  # noqa: BLE001
                        append_runtime_error(
                            runtime_error_rows,
                            stage="evaluation",
                            base_circuit_id=base_circuit_id,
                            pair_id=base_name,
                            sample_id=infected_name,
                            repetition=repetition,
                            source_file_path=prepared.source_path,
                            exc=exc,
                        )
                        circuit_failed = True
                        break

                    tvd_values.append(metrics["tvd"])
                    bc_values.append(metrics["bc"])
                    bd_values.append(metrics["bd"])

                    circuit_sensitivity_rows.append(
                        {
                            "sample_id": infected_name,
                            "base_circuit_id": base_circuit_id,
                            "pair_id": base_name,
                            "repetition": repetition,
                            "label": 1,
                            "variant_type": "infected",
                            "original_path": relative_output_path(golden_path),
                            "infected_path": relative_output_path(infected_path),
                            "mode": insert_info["mode"],
                            "gate": insert_info["gate"],
                            "qubit": insert_info["qubit"],
                            "control_qubit": insert_info["control_qubit"],
                            "position": insert_info["position"],
                            "is_empty_insert": insert_info["is_empty_insert"],
                            "num_qubits": prepared.num_qubits,
                            "depth_before": prepared.depth,
                            "size_before": prepared.size,
                            "depth_after": depth_after,
                            "size_after": size_after,
                            "delta_depth": delta_depth,
                            "delta_size": delta_size,
                            "shots": shots,
                            "tvd": metrics["tvd"],
                            "bc": metrics["bc"],
                            "bd": metrics["bd"],
                            **common_nature,
                        }
                    )

                if circuit_failed:
                    break

                tvd_arr = np.asarray(tvd_values, dtype=float)
                bc_arr = np.asarray(bc_values, dtype=float)
                bd_arr = np.asarray(bd_values, dtype=float)

                circuit_metadata_rows.append(
                    {
                        "sample_id": infected_name,
                        "base_circuit_id": base_circuit_id,
                        "pair_id": base_name,
                        "label": 1,
                        "variant_type": "infected",
                        "original_path": relative_output_path(golden_path),
                        "infected_path": relative_output_path(infected_path),
                        "mode": insert_info["mode"],
                        "gate": insert_info["gate"],
                        "qubit": insert_info["qubit"],
                        "control_qubit": insert_info["control_qubit"],
                        "position": insert_info["position"],
                        "is_empty_insert": insert_info["is_empty_insert"],
                        "num_qubits": prepared.num_qubits,
                        "depth_before": prepared.depth,
                        "size_before": prepared.size,
                        "depth_after": depth_after,
                        "size_after": size_after,
                        "delta_depth": delta_depth,
                        "delta_size": delta_size,
                        "n_repetitions": n_repetitions,
                        "tvd_mean": float(np.mean(tvd_arr)),
                        "tvd_std": float(np.std(tvd_arr, ddof=1)) if n_repetitions > 1 else 0.0,
                        "bc_mean": float(np.mean(bc_arr)),
                        "bc_std": float(np.std(bc_arr, ddof=1)) if n_repetitions > 1 else 0.0,
                        "bd_mean": float(np.mean(bd_arr)),
                        "bd_std": float(np.std(bd_arr, ddof=1)) if n_repetitions > 1 else 0.0,
                        **common_nature,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                append_runtime_error(
                    runtime_error_rows,
                    stage="metadata_aggregation",
                    base_circuit_id=base_circuit_id,
                    pair_id=base_name,
                    sample_id=infected_name,
                    source_file_path=prepared.source_path,
                    exc=exc,
                )
                circuit_failed = True
                break

        if circuit_failed:
            cleanup_partial_outputs(circuit_output_paths)
            continue

        metadata_rows.extend(circuit_metadata_rows)
        sensitivity_rows.extend(circuit_sensitivity_rows)

    return metadata_rows, sensitivity_rows, runtime_error_rows


def parse_csv_list(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate trojan and sensitivity datasets.")
    parser.add_argument("--input-dir", type=Path, default=Path("data/raw/input_circuits"))
    parser.add_argument("--output-dir", type=Path, default=Path("results/datasets/dataset_all_trojan"))
    parser.add_argument("--split-name", default="full")
    parser.add_argument("--n-infected-per-circuit", type=int, default=10)
    parser.add_argument("--n-repetitions", type=int, default=15)
    parser.add_argument("--shots", type=int, default=512)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-qubits", type=int, default=32)
    parser.add_argument("--max-depth", type=int, default=2000)
    parser.add_argument("--gates", default="H,T,X,Y,Z")
    parser.add_argument("--modes", default="normal,empty,controlled")
    parser.add_argument("--simulator-device", choices=["GPU", "CPU"], default="GPU")
    parser.add_argument("--simulator-method", default="statevector")
    parser.add_argument(
        "--no-gpu-fallback-to-cpu",
        action="store_true",
        help="Fail instead of falling back to CPU when GPU AerSimulator is unavailable.",
    )
    parser.add_argument(
        "--max-circuits",
        type=int,
        default=None,
        help="Limit the number of eligible circuits included in the generated dataset.",
    )
    parser.add_argument(
        "--ignore-runtime-errors",
        action="store_true",
        help="Deprecated compatibility flag. Runtime errors are always logged and skipped by circuit.",
    )
    return parser


def main() -> None:
    args = build_argument_parser().parse_args()
    input_dir = args.input_dir.resolve()
    output_dir = args.output_dir.resolve()

    if not input_dir.exists():
        raise FileNotFoundError(f"Input directory does not exist: {input_dir}")

    gates = [gate.upper() for gate in parse_csv_list(args.gates)]
    modes = [mode.lower() for mode in parse_csv_list(args.modes)]

    prepared, inventory_rows = build_inventory(
        input_dir=input_dir,
        max_qubits=args.max_qubits,
        max_depth=args.max_depth,
        max_circuits=args.max_circuits,
    )

    injector = Injector()
    backend = create_aer_simulator(
        device=args.simulator_device,
        method=args.simulator_method,
        gpu_fallback_to_cpu=not args.no_gpu_fallback_to_cpu,
    )
    evaluator = Evaluator(backend=backend)

    metadata_rows, sensitivity_rows, runtime_error_rows = generate_trojan_and_sensitivity_dataset(
        prepared_circuits=prepared,
        injector=injector,
        evaluator=evaluator,
        export_dir=output_dir,
        split_name=args.split_name,
        n_infected_per_circuit=args.n_infected_per_circuit,
        n_repetitions=args.n_repetitions,
        gates=gates,
        modes=modes,
        shots=args.shots,
        seed=args.seed,
        ignore_runtime_errors=args.ignore_runtime_errors,
    )

    split_dir = output_dir / args.split_name
    write_csv(
        rows=metadata_rows,
        path=split_dir / "metadata.csv",
        columns=OLD_METADATA_COLUMNS + NATURE_COLUMNS,
    )
    write_csv(
        rows=sensitivity_rows,
        path=split_dir / "sensitivity.csv",
        columns=OLD_SENSITIVITY_COLUMNS + NATURE_COLUMNS,
    )
    write_csv(
        rows=inventory_rows,
        path=split_dir / "inventory.csv",
        columns=INVENTORY_COLUMNS,
    )
    write_csv(
        rows=runtime_error_rows,
        path=split_dir / "runtime_errors.csv",
        columns=RUNTIME_ERROR_COLUMNS,
    )

    print(f"Discovered files: {len(inventory_rows)}")
    print(f"Eligible circuits: {len(prepared)}")
    print(f"Metadata rows: {len(metadata_rows)}")
    print(f"Sensitivity rows: {len(sensitivity_rows)}")
    print(f"Runtime errors skipped: {len(runtime_error_rows)}")
    print(f"Simulator requested: device={args.simulator_device}, method={args.simulator_method}")
    print(f"Output directory: {split_dir}")


if __name__ == "__main__":
    main()
