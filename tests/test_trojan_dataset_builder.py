import importlib
import sys
import types
from pathlib import Path


class DummyCircuit:
    def __init__(self, num_qubits, depth, size=1, num_clbits=0):
        self.num_qubits = num_qubits
        self.num_clbits = num_clbits
        self._depth = depth
        self._size = size
        self.qubits = [types.SimpleNamespace(_index=index) for index in range(num_qubits)]
        self.data = []

    def depth(self):
        return self._depth

    def size(self):
        return self._size

    def copy(self):
        copied = DummyCircuit(self.num_qubits, self._depth, self._size, self.num_clbits)
        copied.data = list(self.data)
        return copied

    def measure_all(self):
        self.measured = True


class DummyQuantumCircuit(DummyCircuit):
    def __init__(self, num_qubits):
        super().__init__(num_qubits=num_qubits, depth=0, size=0)
        self.operations = []

    def x(self, qubit):
        self.operations.append(("x", qubit))

    def cx(self, control, target):
        self.operations.append(("cx", control, target))

    def mcx(self, controls, target):
        self.operations.append(("mcx", tuple(controls), target))

    def depth(self):
        return len(self.operations)

    def size(self):
        return len(self.operations)


class DummyInstruction:
    def __init__(self, name):
        self.operation = types.SimpleNamespace(name=name)


class DummyDecomposableCircuit(DummyCircuit):
    def __init__(self, operation_names_by_pass):
        self.operation_names_by_pass = operation_names_by_pass
        self.pass_index = 0
        super().__init__(num_qubits=2, depth=1, size=1)
        self.data = [DummyInstruction(name) for name in operation_names_by_pass[0]]

    def decompose(self):
        next_index = min(self.pass_index + 1, len(self.operation_names_by_pass) - 1)
        decomposed = DummyDecomposableCircuit(self.operation_names_by_pass)
        decomposed.pass_index = next_index
        decomposed.data = [DummyInstruction(name) for name in self.operation_names_by_pass[next_index]]
        return decomposed


def import_builder_with_dependency_stubs(monkeypatch):
    monkeypatch.delitem(sys.modules, "scripts.trojan_dataset_builder", raising=False)
    repo_root = Path(__file__).resolve().parents[1]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    numpy_module = types.ModuleType("numpy")

    class FakeArray(list):
        pass

    class FakeRng:
        def __init__(self):
            self.choice_values = []
            self.integer_values = []

        def choice(self, values, size=None, replace=True):
            if self.choice_values:
                return self.choice_values.pop(0)
            if isinstance(values, int):
                if size == 2:
                    return [0, 1]
                return 0
            values = list(values)
            if size == 2:
                return values[:2]
            return values[0]

        def integers(self, low, high=None):
            if self.integer_values:
                return self.integer_values.pop(0)
            return low

    numpy_module.FakeRng = FakeRng
    numpy_module.random = types.SimpleNamespace(default_rng=lambda seed=None: FakeRng())
    numpy_module.asarray = lambda values, dtype=float: FakeArray(values)
    numpy_module.mean = lambda values: sum(values) / len(values)
    numpy_module.std = lambda values, ddof=0: 0.0
    monkeypatch.setitem(sys.modules, "numpy", numpy_module)

    class CustomInstruction:
        def __init__(self, name, num_params, num_qubits, constructor, builtin=False):
            self.name = name
            self.num_params = num_params
            self.num_qubits = num_qubits
            self.constructor = constructor
            self.builtin = builtin

    qiskit_module = types.ModuleType("qiskit")
    qiskit_module.QuantumCircuit = object
    qiskit_module.transpile = lambda circuit, **kwargs: circuit
    qiskit_module.qasm2 = types.SimpleNamespace(
        CustomInstruction=CustomInstruction,
        load=lambda path, **kwargs: None,
        loads=lambda text, **kwargs: None,
        dump=lambda circuit, path: None,
    )
    monkeypatch.setitem(sys.modules, "qiskit", qiskit_module)

    qiskit_aer_module = types.ModuleType("qiskit_aer")

    class AerSimulator:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    qiskit_aer_module.AerSimulator = AerSimulator
    monkeypatch.setitem(sys.modules, "qiskit_aer", qiskit_aer_module)

    circuit_module = types.ModuleType("qiskit.circuit")

    class CircuitInstruction:
        def __init__(self, operation, qubits, clbits):
            self.operation = operation
            self.qubits = qubits
            self.clbits = clbits

    circuit_module.CircuitInstruction = CircuitInstruction
    monkeypatch.setitem(sys.modules, "qiskit.circuit", circuit_module)

    library_module = types.ModuleType("qiskit.circuit.library")

    class FakeGate:
        def __init__(self):
            self.name = self.__class__.__name__.replace("Gate", "").lower()

        def control(self, num_ctrl_qubits):
            return types.SimpleNamespace(name=f"c{self.name}", num_ctrl_qubits=num_ctrl_qubits)

        def inverse(self):
            return types.SimpleNamespace(
                name=f"{self.name}dg",
                control=lambda num_ctrl_qubits: types.SimpleNamespace(
                    name=f"c{self.name}dg",
                    num_ctrl_qubits=num_ctrl_qubits,
                ),
            )

    for gate_name in (
        "CRYGate",
        "CRZGate",
        "CSwapGate",
        "C3SXGate",
        "HGate",
        "IGate",
        "PhaseGate",
        "RZZGate",
        "SwapGate",
        "SXGate",
        "SXdgGate",
        "TGate",
        "XGate",
        "YGate",
        "ZGate",
    ):
        setattr(library_module, gate_name, type(gate_name, (FakeGate,), {}))
    monkeypatch.setitem(sys.modules, "qiskit.circuit.library", library_module)

    converters_module = types.ModuleType("qiskit.converters")
    converters_module.circuit_to_dag = lambda circuit: None
    monkeypatch.setitem(sys.modules, "qiskit.converters", converters_module)

    return importlib.import_module("scripts.trojan_dataset_builder")


def write_candidates(input_dir: Path, relative_paths: list[str]) -> list[Path]:
    files = []
    for index, relative_path in enumerate(relative_paths):
        path = input_dir / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"OPENQASM 2.0;\nqreg q[{index + 1}];\n", encoding="utf-8")
        files.append(path)
    return files


def prepared_circuit(builder, path: Path, num_qubits=2):
    return builder.PreparedCircuit(
        source_path=path,
        circuit=DummyCircuit(num_qubits=num_qubits, depth=1, size=1),
        nature={
            "source_file_path": path.as_posix(),
            "source_filename": path.name,
            "source_extension": path.suffix,
            "source_dataset": "test",
            "source_topology": "test",
            "source_family": "test",
            "source_subfamily": "",
            "is_transpiled_variant": False,
            "dedup_hash": "",
            "num_clbits": 0,
            "eligible_by_threshold": True,
            "exclusion_reason": "",
        },
        num_qubits=num_qubits,
        num_clbits=0,
        depth=1,
        size=1,
    )


class ConstantEvaluator:
    def evaluate_circuits(self, circ1, circ2, shots):
        return {"tvd": 0.25, "bc": 0.75, "bd": 0.5}


class FailingOnceEvaluator:
    def __init__(self):
        self.calls = 0

    def evaluate_circuits(self, circ1, circ2, shots):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("sim failed")
        return {"tvd": 0.25, "bc": 0.75, "bd": 0.5}


class BackendResult:
    def get_counts(self):
        return {"0": 1}


class BackendJob:
    def result(self):
        return BackendResult()


class RecordingBackend:
    def __init__(self):
        self.run_circuits = []

    def run(self, circuit, shots):
        self.run_circuits.append(circuit)
        return BackendJob()


def test_max_circuits_counts_eligible_circuits_not_attempted_files(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    input_dir = tmp_path / "input_circuits"
    files = write_candidates(
        input_dir,
        [
            "QASMBench/large/parse_error.qasm",
            "QASMBench/large/too_many_qubits.qasm",
            "QASMBench/large/too_deep.qasm",
            "QASMBench/small/eligible.qasm",
        ],
    )

    circuits_by_path = {
        files[1]: DummyCircuit(num_qubits=99, depth=5),
        files[2]: DummyCircuit(num_qubits=2, depth=999),
        files[3]: DummyCircuit(num_qubits=2, depth=3),
    }

    def load_circuit(path):
        if path == files[0]:
            raise ValueError("cannot parse")
        return circuits_by_path[path]

    monkeypatch.setattr(builder, "discover_circuit_files", lambda _: files)
    monkeypatch.setattr(builder, "load_circuit", load_circuit)

    prepared, rows = builder.build_inventory(input_dir, max_qubits=8, max_depth=100, max_circuits=1)

    assert len(prepared) == 1
    assert prepared[0].source_path == files[3]
    assert [row["exclusion_reason"] for row in rows] == [
        "parse_error:ValueError:cannot parse",
        "too_many_qubits",
        "too_deep",
        "",
    ]


def test_max_circuits_skips_remaining_after_enough_eligible_circuits(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    input_dir = tmp_path / "input_circuits"
    files = write_candidates(
        input_dir,
        [
            "QASMBench/small/eligible_1.qasm",
            "QASMBench/small/eligible_2.qasm",
            "QASMBench/small/not_needed.qasm",
        ],
    )

    monkeypatch.setattr(builder, "discover_circuit_files", lambda _: files)
    monkeypatch.setattr(builder, "load_circuit", lambda path: DummyCircuit(num_qubits=2, depth=3))

    prepared, rows = builder.build_inventory(input_dir, max_qubits=8, max_depth=100, max_circuits=2)

    assert len(prepared) == 2
    assert [prepared_circuit.source_path for prepared_circuit in prepared] == files[:2]
    assert rows[2]["load_status"] == "skipped_by_limit"
    assert rows[2]["exclusion_reason"] == "max_circuits_limit"


def test_build_inventory_prints_and_skips_invalid_circuit(tmp_path, monkeypatch, capsys):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    input_dir = tmp_path / "input_circuits"
    files = write_candidates(input_dir, ["QASMBench/small/invalid_gate.qasm"])

    monkeypatch.setattr(builder, "discover_circuit_files", lambda _: files)
    monkeypatch.setattr(builder, "load_circuit", lambda path: (_ for _ in ()).throw(ValueError("bad gate")))

    prepared, rows = builder.build_inventory(input_dir, max_qubits=8, max_depth=100, max_circuits=1)

    captured = capsys.readouterr()
    assert prepared == []
    assert rows[0]["load_status"] == "parse_error"
    assert "Skipping invalid circuit QASMBench/small/invalid_gate.qasm: ValueError: bad gate" in captured.out


def test_revlib_loader_expands_builtin_peres_gate(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    monkeypatch.setattr(builder, "QuantumCircuit", DummyQuantumCircuit)
    real_path = tmp_path / "peres.real"
    real_path.write_text(
        "\n".join(
            [
                ".numvars 3",
                ".variables a b c",
                ".begin",
                "p a b c",
                ".end",
            ]
        ),
        encoding="utf-8",
    )

    circuit = builder.load_revlib_circuit(real_path)

    assert circuit.operations == [("mcx", (0, 1), 2), ("cx", 0, 1)]


def test_revlib_loader_expands_defined_macro_only_when_called(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    monkeypatch.setattr(builder, "QuantumCircuit", DummyQuantumCircuit)
    real_path = tmp_path / "macro_peres.real"
    real_path.write_text(
        "\n".join(
            [
                ".numvars 3",
                ".variables x y z",
                ".define p a b c",
                "t a b c",
                "t a b",
                ".enddefine",
                ".begin",
                "p x y z",
                ".end",
            ]
        ),
        encoding="utf-8",
    )

    circuit = builder.load_revlib_circuit(real_path)

    assert circuit.operations == [("mcx", (0, 1), 2), ("cx", 0, 1)]


def test_revlib_loader_expands_inverse_peres_macro(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    monkeypatch.setattr(builder, "QuantumCircuit", DummyQuantumCircuit)
    real_path = tmp_path / "macro_inverse_peres.real"
    real_path.write_text(
        "\n".join(
            [
                ".numvars 3",
                ".variables x y z",
                ".define pi a b c",
                "t a b",
                "t a b c",
                ".enddefine",
                ".begin",
                "pi x y z",
                ".end",
            ]
        ),
        encoding="utf-8",
    )

    circuit = builder.load_revlib_circuit(real_path)

    assert circuit.operations == [("cx", 0, 1), ("mcx", (0, 1), 2)]


def test_revlib_loader_supports_v_and_v_dagger(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    monkeypatch.setattr(builder, "QuantumCircuit", DummyQuantumCircuit)
    real_path = tmp_path / "v_gates.real"
    real_path.write_text(
        "\n".join(
            [
                ".numvars 2",
                ".variables a b",
                ".begin",
                "v a b",
                "v+ b a",
                ".end",
            ]
        ),
        encoding="utf-8",
    )

    circuit = builder.load_revlib_circuit(real_path)

    assert [inst.operation.name for inst in circuit.data] == ["csx", "csxdg"]
    assert [[qubit._index for qubit in inst.qubits] for inst in circuit.data] == [[0, 1], [1, 0]]


def test_revlib_loader_supports_fredkin_family(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    monkeypatch.setattr(builder, "QuantumCircuit", DummyQuantumCircuit)
    real_path = tmp_path / "fredkin.real"
    real_path.write_text(
        "\n".join(
            [
                ".numvars 4",
                ".variables a b c d",
                ".begin",
                "f2 a b",
                "f3 a b c",
                "f4 a b c d",
                ".end",
            ]
        ),
        encoding="utf-8",
    )

    circuit = builder.load_revlib_circuit(real_path)

    assert [inst.operation.name for inst in circuit.data] == ["swap", "cswap", "cswap"]
    assert [inst.operation.num_ctrl_qubits for inst in circuit.data[1:]] == [1, 2]


def test_revlib_loader_accepts_generic_t_gate(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    monkeypatch.setattr(builder, "QuantumCircuit", DummyQuantumCircuit)
    real_path = tmp_path / "generic_t.real"
    real_path.write_text(
        "\n".join(
            [
                ".numvars 3",
                ".variables a b c",
                ".begin",
                "t a b c",
                ".end",
            ]
        ),
        encoding="utf-8",
    )

    circuit = builder.load_revlib_circuit(real_path)

    assert circuit.operations == [("mcx", (0, 1), 2)]


def test_qasm_loader_registers_common_custom_instructions(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    qasm_path = tmp_path / "valid_builtin_extensions.qasm"
    qasm_path.write_text(
        "\n".join(
            [
                "OPENQASM 2.0;",
                'include "qelib1.inc";',
                "qreg q[2];",
                "sx q[0];",
                "rzz(pi/2) q[0],q[1];",
            ]
        ),
        encoding="utf-8",
    )
    loaded_circuit = DummyDecomposableCircuit([("sx", "rzz")])
    observed_kwargs = {}

    def load(path, **kwargs):
        observed_kwargs.update(kwargs)
        return loaded_circuit

    monkeypatch.setattr(builder.qasm2, "load", load)

    circuit = builder.load_circuit(qasm_path)

    assert circuit is not None
    custom_instructions = observed_kwargs["custom_instructions"]
    assert [(item.name, item.num_params, item.num_qubits, item.builtin) for item in custom_instructions] == [
        ("sx", 0, 1, True),
        ("rzz", 1, 2, True),
        ("swap", 0, 2, True),
        ("p", 1, 1, True),
        ("sxdg", 0, 1, True),
        ("cry", 1, 2, True),
        ("crz", 1, 2, True),
        ("cswap", 0, 3, True),
        ("c3sx", 0, 4, True),
    ]


def test_qasm_loader_preprocesses_duplicate_mcu1_definitions(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    qasm_path = tmp_path / "duplicate_mcu1.qasm"
    qasm_path.write_text(
        "\n".join(
            [
                "OPENQASM 2.0;",
                'include "qelib1.inc";',
                "gate mcu1(theta) a,b,c { cx a,c; }",
                "gate mcu1(theta) a,b { cx a,b; }",
                "gate wrapper a,b { mcu1(pi) a,b; }",
                "qreg q[3];",
                "mcu1(pi) q[0],q[1],q[2];",
                "mcu1(pi) q[0],q[1];",
            ]
        ),
        encoding="utf-8",
    )
    observed = {}

    def loads(text, **kwargs):
        observed["text"] = text
        return DummyDecomposableCircuit([("cx",)])

    monkeypatch.setattr(builder.qasm2, "loads", loads)

    circuit = builder.load_circuit(qasm_path)

    assert circuit is not None
    assert "gate mcu1(theta) a,b,c" in observed["text"]
    assert "gate mcu1__2(theta) a,b" in observed["text"]
    assert "wrapper a,b { mcu1__2(pi) a,b; }" in observed["text"]
    assert "mcu1(pi) q[0],q[1],q[2];" in observed["text"]
    assert "mcu1__2(pi) q[0],q[1];" in observed["text"]


def test_qasm_conditionals_are_classified_as_unsupported(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    input_dir = tmp_path / "input_circuits"
    files = write_candidates(input_dir, ["QASMBench/small/conditional.qasm"])
    files[0].write_text(
        "\n".join(
            [
                "OPENQASM 2.0;",
                'include "qelib1.inc";',
                "qreg q[1];",
                "creg c[1];",
                "if(c==0) x q[0];",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(builder, "discover_circuit_files", lambda _: files)

    prepared, rows = builder.build_inventory(input_dir, max_qubits=8, max_depth=100, max_circuits=None)

    assert prepared == []
    assert rows[0]["load_status"] == "unsupported"
    assert rows[0]["exclusion_reason"].startswith("unsupported:QASM conditionals")


def test_qasm_loader_decomposes_custom_macros_before_return(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    qasm_path = tmp_path / "macro.qasm"
    qasm_path.write_text(
        "\n".join(
            [
                "OPENQASM 2.0;",
                'include "qelib1.inc";',
                "gate add4 q0,q1 { cx q0,q1; }",
                "qreg q[2];",
                "add4 q[0],q[1];",
            ]
        ),
        encoding="utf-8",
    )
    loaded_circuit = DummyDecomposableCircuit(
        [
            ("add4",),
            ("majority", "unmaj"),
            ("cx", "ccx", "cx"),
            ("cx", "ccx", "cx"),
        ]
    )
    monkeypatch.setattr(builder.qasm2, "load", lambda path, **kwargs: loaded_circuit)

    circuit = builder.load_circuit(qasm_path)

    assert [inst.operation.name for inst in circuit.data] == ["cx", "ccx", "cx"]


def test_controlled_insertion_uses_distinct_control_and_target(monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    rng = builder.np.FakeRng()
    circuit = DummyCircuit(num_qubits=3, depth=1, size=1)

    infected, info = builder.Injector().insert(rng=rng, circuit=circuit, gate="CX", mode="controlled")

    assert info["mode"] == "controlled"
    assert info["gate"] == "CX"
    assert info["control_qubit"] != info["qubit"]
    assert info["control_qubit"] == 0
    assert info["qubit"] == 1
    assert infected.data[0].qubits[0]._index == 0
    assert infected.data[0].qubits[1]._index == 1


def test_controlled_mode_falls_back_for_single_qubit_circuit(monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    rng = builder.np.FakeRng()

    mode = builder.choose_insertion_mode(rng, ["controlled"], DummyCircuit(num_qubits=1, depth=0))

    assert mode == "normal"


def test_runtime_error_on_golden_export_skips_circuit_and_records_stage(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    source_path = tmp_path / "source.qasm"

    def dump(circuit, path):
        raise OSError("cannot write golden")

    monkeypatch.setattr(builder.qasm2, "dump", dump)

    metadata_rows, sensitivity_rows, runtime_errors = builder.generate_trojan_and_sensitivity_dataset(
        prepared_circuits=[prepared_circuit(builder, source_path)],
        injector=builder.Injector(),
        evaluator=ConstantEvaluator(),
        export_dir=tmp_path / "out",
        split_name="full",
        n_infected_per_circuit=1,
        n_repetitions=1,
        gates=["H"],
        modes=["normal"],
        shots=16,
        seed=1,
        ignore_runtime_errors=False,
    )

    assert metadata_rows == []
    assert sensitivity_rows == []
    assert runtime_errors[0]["stage"] == "golden_export"
    assert runtime_errors[0]["source_file_path"] == source_path.as_posix()


def test_runtime_error_on_infected_insert_discards_partial_circuit_rows(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    source_path = tmp_path / "source.qasm"

    class FailingInjector:
        def insert(self, **kwargs):
            raise ValueError("bad insert")

    metadata_rows, sensitivity_rows, runtime_errors = builder.generate_trojan_and_sensitivity_dataset(
        prepared_circuits=[prepared_circuit(builder, source_path)],
        injector=FailingInjector(),
        evaluator=ConstantEvaluator(),
        export_dir=tmp_path / "out",
        split_name="full",
        n_infected_per_circuit=1,
        n_repetitions=1,
        gates=["H"],
        modes=["normal"],
        shots=16,
        seed=1,
        ignore_runtime_errors=False,
    )

    assert metadata_rows == []
    assert sensitivity_rows == []
    assert runtime_errors[0]["stage"] == "infected_insert"
    assert runtime_errors[0]["sample_id"] == "circuit_00000_infected_00000"


def test_runtime_error_on_evaluation_skips_failed_circuit_and_continues(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    first_source = tmp_path / "first.qasm"
    second_source = tmp_path / "second.qasm"

    metadata_rows, sensitivity_rows, runtime_errors = builder.generate_trojan_and_sensitivity_dataset(
        prepared_circuits=[
            prepared_circuit(builder, first_source),
            prepared_circuit(builder, second_source),
        ],
        injector=builder.Injector(),
        evaluator=FailingOnceEvaluator(),
        export_dir=tmp_path / "out",
        split_name="full",
        n_infected_per_circuit=1,
        n_repetitions=1,
        gates=["H"],
        modes=["normal"],
        shots=16,
        seed=1,
        ignore_runtime_errors=False,
    )

    assert runtime_errors[0]["stage"] == "evaluation"
    assert runtime_errors[0]["base_circuit_id"] == 0
    assert {row["base_circuit_id"] for row in metadata_rows} == {1}
    assert {row["base_circuit_id"] for row in sensitivity_rows} == {1}
    assert metadata_rows[1]["control_qubit"] == -1
    assert sensitivity_rows[0]["control_qubit"] == -1


def test_default_modes_include_controlled(monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)

    args = builder.build_argument_parser().parse_args([])

    assert args.modes == "normal,empty,controlled"


def test_evaluator_transpiles_before_backend_run(monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    backend = RecordingBackend()

    def make_backend_compatible(circuit, backend_arg=None):
        circuit.compatible = True
        assert backend_arg is backend
        return circuit

    monkeypatch.setattr(builder, "make_backend_compatible", make_backend_compatible)

    builder.Evaluator(backend=backend).evaluate_circuits(
        DummyCircuit(num_qubits=1, depth=0),
        DummyCircuit(num_qubits=1, depth=0),
        shots=8,
    )

    assert len(backend.run_circuits) == 2
    assert all(circuit.compatible for circuit in backend.run_circuits)


def test_create_aer_simulator_uses_gpu_by_default(monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)

    backend = builder.create_aer_simulator()

    assert backend.kwargs == {"method": "statevector", "device": "GPU"}


def test_create_aer_simulator_falls_back_to_cpu(monkeypatch, capsys):
    builder = import_builder_with_dependency_stubs(monkeypatch)

    class FailingGpuAerSimulator:
        def __init__(self, **kwargs):
            if kwargs.get("device") == "GPU":
                raise RuntimeError("no cuda")
            self.kwargs = kwargs

    monkeypatch.setattr(builder, "AerSimulator", FailingGpuAerSimulator)

    backend = builder.create_aer_simulator()

    assert backend.kwargs == {"method": "statevector", "device": "CPU"}
    assert "falling back to CPU" in capsys.readouterr().out


def test_golden_transpile_error_skips_circuit(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    source_path = tmp_path / "source.qasm"

    def fail_transpile(circuit, backend=None):
        raise RuntimeError("cannot transpile")

    monkeypatch.setattr(builder, "make_backend_compatible", fail_transpile)

    metadata_rows, sensitivity_rows, runtime_errors = builder.generate_trojan_and_sensitivity_dataset(
        prepared_circuits=[prepared_circuit(builder, source_path)],
        injector=builder.Injector(),
        evaluator=ConstantEvaluator(),
        export_dir=tmp_path / "out",
        split_name="full",
        n_infected_per_circuit=1,
        n_repetitions=1,
        gates=["H"],
        modes=["normal"],
        shots=16,
        seed=1,
        ignore_runtime_errors=False,
    )

    assert metadata_rows == []
    assert sensitivity_rows == []
    assert runtime_errors[0]["stage"] == "golden_transpile"


def test_infected_transpile_error_discards_partial_circuit_rows(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    source_path = tmp_path / "source.qasm"
    calls = {"count": 0}

    def fail_second_transpile(circuit, backend=None):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("bad infected")
        return circuit

    monkeypatch.setattr(builder, "make_backend_compatible", fail_second_transpile)

    metadata_rows, sensitivity_rows, runtime_errors = builder.generate_trojan_and_sensitivity_dataset(
        prepared_circuits=[prepared_circuit(builder, source_path)],
        injector=builder.Injector(),
        evaluator=ConstantEvaluator(),
        export_dir=tmp_path / "out",
        split_name="full",
        n_infected_per_circuit=1,
        n_repetitions=1,
        gates=["H"],
        modes=["normal"],
        shots=16,
        seed=1,
        ignore_runtime_errors=False,
    )

    assert metadata_rows == []
    assert sensitivity_rows == []
    assert runtime_errors[0]["stage"] == "infected_transpile"


def test_export_uses_compatible_circuit_but_metadata_preserves_inserted_gate(tmp_path, monkeypatch):
    builder = import_builder_with_dependency_stubs(monkeypatch)
    source_path = tmp_path / "source.qasm"
    dumped_circuits = []

    def make_backend_compatible(circuit, backend=None):
        compatible = circuit.copy()
        compatible.compatible_export = True
        compatible._depth = 7
        compatible._size = 9
        return compatible

    def dump(circuit, path):
        dumped_circuits.append(circuit)

    class ControlledInjector:
        def insert(self, **kwargs):
            return DummyCircuit(num_qubits=2, depth=2, size=2), {
                "mode": "controlled",
                "gate": "CH",
                "qubit": 1,
                "control_qubit": 0,
                "position": 0,
                "is_empty_insert": False,
            }

    monkeypatch.setattr(builder, "make_backend_compatible", make_backend_compatible)
    monkeypatch.setattr(builder.qasm2, "dump", dump)

    metadata_rows, sensitivity_rows, runtime_errors = builder.generate_trojan_and_sensitivity_dataset(
        prepared_circuits=[prepared_circuit(builder, source_path)],
        injector=ControlledInjector(),
        evaluator=ConstantEvaluator(),
        export_dir=tmp_path / "out",
        split_name="full",
        n_infected_per_circuit=1,
        n_repetitions=1,
        gates=["H"],
        modes=["controlled"],
        shots=16,
        seed=1,
        ignore_runtime_errors=False,
    )

    assert runtime_errors == []
    assert all(circuit.compatible_export for circuit in dumped_circuits)
    assert metadata_rows[1]["gate"] == "CH"
    assert sensitivity_rows[0]["gate"] == "CH"
    assert metadata_rows[1]["depth_after"] == 7
    assert metadata_rows[1]["size_after"] == 9
