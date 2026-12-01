"""Utilitarios de circuito usados pela auditoria do QTBench V1 e pela construcao do V1-E.

Reune apenas o necessario para ``analyze_v1_limitations.py`` e ``scripts/v1_extended/``:

- ``stable_hash_int``: semente deterministica a partir de identificadores;
- ``derive_logical_group_id``: agrupa variantes do mesmo circuito logico (GroupKFold);
- ``final_measurement_mask``, ``split_final_measurements`` e ``asap_keys``: medicoes finais
  e camadas ASAP de uma lista de instrucoes;
- ``circuit_to_text``: exporta OpenQASM 2 com nomes de porta estaveis entre execucoes,
  para que golden e infectado so difiram pelas linhas do trojan;
- ``mps_expand``: reescreve portas que o simulador do Aer nao aceita, mantendo o mapa de
  posicoes (usado na simulacao exata).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Sequence

from qiskit import QuantumCircuit, qasm2
from qiskit.circuit import CircuitInstruction, Operation
from qiskit.circuit.library import get_standard_gate_name_mapping
from qiskit.quantum_info import Operator

Flat = list[tuple[Operation, tuple[int, ...]]]


# --------------------------------------------------------------------------- identificadores

def stable_hash_int(*parts: Any) -> int:
    payload = "\x1f".join(str(part) for part in parts).encode("utf-8")
    return int(hashlib.sha256(payload).hexdigest()[:16], 16)


def _strip_variant_suffixes(stem: str) -> str:
    stem = stem.lower()
    stem = re.sub(r"[_-]?transpiled.*$", "", stem)
    return stem


def derive_logical_group_id(nature: dict[str, Any]) -> str:
    """Agrupa variantes do mesmo circuito logico.

    - ``*_transpiled`` fica no grupo do circuito original;
    - RevLib: realizacoes diferentes da mesma funcao (``4gt11_82``, ``4gt11_83``,
      ``4gt11-v1_85``) compartilham grupo, pois implementam a mesma funcao.
    """
    dataset = str(nature.get("source_dataset", "other"))
    path = Path(str(nature.get("source_file_path", "")))
    stem = _strip_variant_suffixes(path.stem)
    if dataset == "revlib":
        function = re.sub(r"_\d+$", "", stem)
        function = re.sub(r"-v\d+$", "", function)
        return f"revlib:{function}"
    if dataset == "QASMBench":
        bucket = str(nature.get("source_subfamily") or stem)
        return f"QASMBench:{_strip_variant_suffixes(bucket)}"
    if dataset == "VeriQBench":
        parent = "/".join(path.parent.parts[1:])
        return f"VeriQBench:{parent}/{stem}"
    return f"{dataset}:{path.parent.as_posix()}/{stem}"


# --------------------------------------------------------------------------- camadas

DIRECTIVE_NAMES = frozenset({"barrier"})
FINAL_OP_NAMES = frozenset({"measure", "barrier"})


def _is_directive(instruction: CircuitInstruction) -> bool:
    return instruction.operation.name in DIRECTIVE_NAMES


def final_measurement_mask(data: Sequence[CircuitInstruction]) -> list[bool]:
    """Marca as medicoes (e barreiras) finais de uma lista de instrucoes.

    Uma medicao e final quando nenhuma operacao posterior atua no seu qubit ou
    no seu bit classico. Uma barreira e final quando nenhum dos seus qubits tem
    operacao nao final depois dela.
    """
    is_final = [False] * len(data)
    blocked_wires: set = set()
    for index in range(len(data) - 1, -1, -1):
        instruction = data[index]
        wires = set(instruction.qubits) | set(instruction.clbits)
        if instruction.operation.name in FINAL_OP_NAMES and not (wires & blocked_wires):
            is_final[index] = True
            continue
        blocked_wires |= wires
    return is_final


def split_final_measurements(
    circuit: QuantumCircuit,
) -> tuple[list[CircuitInstruction], list[CircuitInstruction]]:
    """Separa as medicoes (e barreiras) finais do restante do circuito."""
    data = list(circuit.data)
    is_final = final_measurement_mask(data)
    body = [inst for inst, final in zip(data, is_final) if not final]
    final_ops = [inst for inst, final in zip(data, is_final) if final]
    return body, final_ops


def asap_keys(instructions: Sequence[CircuitInstruction]) -> list[tuple[int, int]]:
    """Retorna a chave de ordenacao (camada, prioridade) de cada instrucao.

    Operacoes recebem ``(L, 1)``; barreiras recebem ``(L, 0)``, de modo que
    ficam antes das operacoes da camada ``L`` que sincronizam.
    """
    next_free: dict = {}
    keys: list[tuple[int, int]] = []
    for instruction in instructions:
        wires = list(instruction.qubits) + list(instruction.clbits)
        layer = max((next_free.get(wire, 0) for wire in wires), default=0)
        if _is_directive(instruction):
            for wire in wires:
                next_free[wire] = layer
            keys.append((layer, 0))
        else:
            for wire in wires:
                next_free[wire] = layer + 1
            keys.append((layer, 1))
    return keys


# --------------------------------------------------------------------------- exportacao

GENERATED_NAME_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9]*)_(\d{6,})\b")
GATE_DEFINITION_NAME_RE = re.compile(r"(?m)^\s*gate\s+([A-Za-z_]\w*)")
GENERATED_SUFFIX_RE = re.compile(r"_\d{3,}")
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_DEFINITION_HEAD_RE = re.compile(r"^gate\s+([A-Za-z_][A-Za-z0-9_]*)")


def canonicalize_definition_names(text: str) -> str:
    """Renomeia, em ordem de aparicao, definicoes de porta com sufixos numericos gerados.

    Os exportadores do Qiskit criam nomes como ``_circuit_299_58889`` ou
    ``mcx_140155738181152`` a partir de contadores e ``id()`` de objetos, que mudam
    entre execucoes. Viram ``<prefixo>_g<k>``, estaveis entre execucoes e entre
    golden e infectado.
    """
    mapping: dict[str, str] = {}
    for name in GATE_DEFINITION_NAME_RE.findall(text):
        if name not in mapping and GENERATED_SUFFIX_RE.search(name):
            prefix = GENERATED_SUFFIX_RE.split(name, maxsplit=1)[0] or "_gate"
            mapping[name] = f"{prefix}_g{len(mapping) + 1}"
    if not mapping:
        return text
    pattern = re.compile(
        r"(?<![\w])(" + "|".join(re.escape(name) for name in sorted(mapping, key=len, reverse=True)) + r")(?![\w])"
    )
    return pattern.sub(lambda match: mapping[match.group(1)], text)


def canonicalize_generated_gate_names(text: str) -> str:
    """Troca sufixos gerados a partir de ``id()`` (ex.: ``mcx_1350467``) por indices estaveis."""
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token not in mapping:
            base = match.group(1)
            counters[base] = counters.get(base, 0) + 1
            mapping[token] = f"{base}_g{counters[base]}"
        return mapping[token]

    return GENERATED_NAME_RE.sub(replace, text)


def deduplicate_gate_definitions(text: str) -> str:
    """Remove definicoes de porta repetidas (mesma assinatura e mesmo corpo).

    O exportador do Qiskit cria uma definicao nova para cada instancia de porta
    aninhada numa definicao, o que multiplica o tamanho de circuitos RevLib com MCX
    de muitas aridades. As definicoes sao processadas em ordem (uma porta so usa
    portas definidas antes), e cada copia passa a apontar para a primeira.
    """
    lines = text.split("\n")
    mapping: dict[str, str] = {}
    seen: dict[tuple[str, str], str] = {}
    output: list[str] = []

    def rename(fragment: str) -> str:
        if not mapping:
            return fragment
        return _IDENTIFIER_RE.sub(lambda match: mapping.get(match.group(0), match.group(0)), fragment)

    index = 0
    while index < len(lines):
        head = _DEFINITION_HEAD_RE.match(lines[index])
        if not head:
            output.append(rename(lines[index]))
            index += 1
            continue
        block = [lines[index]]
        depth = lines[index].count("{") - lines[index].count("}")
        while (depth > 0 or "{" not in "".join(block)) and index + 1 < len(lines):
            index += 1
            block.append(lines[index])
            depth += lines[index].count("{") - lines[index].count("}")
        index += 1
        name = head.group(1)
        definition = "\n".join(block)
        signature, _, body = definition[head.end() :].partition("{")
        key = (signature.strip(), rename(body).strip())
        if key in seen:
            mapping[name] = seen[key]
            continue
        seen[key] = name
        output.append(rename(definition))
    return "\n".join(output)


def circuit_to_text(circuit: QuantumCircuit, export_format: str = "qasm2") -> str:
    """Exporta o circuito em OpenQASM 2 com nomes de definicoes estaveis."""
    if export_format != "qasm2":
        raise ValueError(f"Unsupported export format {export_format!r}")
    text = qasm2.dumps(circuit)
    text = canonicalize_generated_gate_names(canonicalize_definition_names(deduplicate_gate_definitions(text)))
    return text + ("" if text.endswith("\n") else "\n")


# --------------------------------------------------------------------------- simulacao


class SimulationError(Exception):
    """A operacao nao pode ser reescrita para o simulador."""


DIRECTIVES = frozenset({"barrier", "delay"})
NON_UNITARY = frozenset({"measure", "reset"})
STANDARD_GATES = frozenset(get_standard_gate_name_mapping())
MPS_GATES = frozenset(
    {
        "ccx", "cp", "cswap", "csx", "cx", "cy", "cz", "ecr", "h", "id", "p", "r", "rx", "rxx", "ry", "ryy",
        "rz", "rzx", "rzz", "s", "sdg", "swap", "sx", "sxdg", "t", "tdg", "u", "u1", "u2", "u3", "unitary",
        "x", "y", "z",
    }
)
MPS_UNITARY_MAX_QUBITS = 3


def _param_key(operation: Operation) -> tuple:
    key = []
    for param in getattr(operation, "params", []):
        try:
            key.append(round(float(param), 12))
        except (TypeError, ValueError):
            key.append(repr(param))
    return tuple(key)


def mps_expand(ops: Flat) -> tuple[Flat, list[int]]:
    """Reescreve as portas que o simulador nao aceita; devolve as operacoes e o mapa de posicoes.

    ``index_map[i]`` e a posicao, na lista expandida, da operacao original ``i``
    (``index_map[len(ops)]`` e o fim). Portas pequenas viram ``unitary``; as
    maiores (MCX etc.) sao decompostas pela definicao.
    """
    from qiskit.circuit.library import UnitaryGate

    cache: dict[tuple, Any] = {}
    expanded: Flat = []
    index_map: list[int] = []

    def emit(operation: Operation, qargs: tuple[int, ...], depth: int = 0) -> None:
        name = operation.name
        if name in DIRECTIVES:
            return
        if name in NON_UNITARY:
            raise SimulationError(f"non-unitary operation: {name}")
        if name in MPS_GATES:
            expanded.append((operation, qargs))
            return
        if operation.num_qubits <= MPS_UNITARY_MAX_QUBITS:
            key = (name, operation.num_qubits, _param_key(operation)) if name in STANDARD_GATES else None
            gate = cache.get(key) if key else None
            if gate is None:
                gate = UnitaryGate(Operator(operation).data)
                if key:
                    cache[key] = gate
            expanded.append((gate, qargs))
            return
        definition = getattr(operation, "definition", None)
        if definition is None or depth > 20:
            raise SimulationError(f"cannot expand {name} for the simulator")
        for inst in definition.data:
            emit(inst.operation, tuple(qargs[definition.find_bit(q).index] for q in inst.qubits), depth + 1)

    for operation, qargs in ops:
        index_map.append(len(expanded))
        emit(operation, qargs)
    index_map.append(len(expanded))
    return expanded, index_map
