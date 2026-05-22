# IC-QT-2026

This repository provides a reproducible Python environment for running experiments involving quantum circuits.
It includes libraries for:

* quantum circuit creation and simulation
* benchmarking and compilation experiments
* scientific computing
* machine learning
* graph analysis of circuits
* visualization and experiment tracking

The environment can be created using **Conda**, with dependencies installed via `pip` using the provided `requirements.txt`.

## 1. Install Conda

If Conda is not installed, install one of the following:

* Miniconda (recommended for lightweight environments)
* Anaconda

After installation, ensure the `conda` command is available in your terminal.


## 2. Create the Conda Environment

Create a clean environment with a compatible Python version:

```bash
conda create -n ic-qt-2026 python=3.11 -y
```

Activate the environment:

```bash
conda activate ic-qt-2026
```

## 3. Install the Required Libraries

Install all dependencies using the provided requirements file:

```bash
sudo apt install graphviz
pip install -r requirements.txt
```

This will install:

Quantum frameworks:

* Qiskit
* Qiskit Aer
* Qiskit IBM Runtime
* PennyLane
* Cirq
* pytket

Scientific computing:

* NumPy
* SciPy
* Pandas
* SymPy

Machine learning:

* scikit-learn

Graph and circuit analysis:

* NetworkX
* rustworkx

Visualization:

* Matplotlib
* Seaborn

Experiment utilities:

* tqdm

Notebook tools:

* JupyterLab
* Notebook
* IPython kernel

## 4. Register the Environment as a Jupyter Kernel

To use this environment in Jupyter notebooks:

```bash
python -m ipykernel install --user --name quantum-exp
```

After this step, the kernel **quantum-exp** will appear as an option in Jupyter.

# 5. Launch Jupyter

To start working interactively:

```bash
jupyter lab
```

or

```bash
jupyter notebook
```

---

## 6. Verify Installation

You can test whether the environment works correctly by running:

```python
import qiskit
import pennylane

print("Environment ready for quantum circuit experiments.")
```

---

## 7. Recommended Usage

This environment is suitable for experiments involving:

* quantum circuit simulation
* benchmarking quantum algorithms
* transpilation and compilation studies
* machine learning applied to quantum circuits
* graph representations of circuits
* visualization and analysis of experiment results


# 8. Reproducibility

For research projects or papers, it is recommended to:

* commit `requirements.txt`
* document the Python version used
* export the environment when necessary

Example:

```bash
conda env export > environment.yml
```
## 9. Trojan Dataset Generation

A production-ready generator is available at:

`python scripts/trojan_dataset_builder.py`

It expands the previous notebook logic to process circuits recursively from `input_circuits/`, including both `.qasm` and `.real` files.

### What the script does

1. Discovers all candidate circuit files recursively.
2. Deduplicates `.qasm` files using normalized text hashing.
3. Loads circuits and filters eligibility by thresholds.
4. Exports golden and infected circuits in QASM format.
5. Writes CSV outputs for metadata, sensitivity, and full inventory traceability.

### Default eligibility policy

The default filtering policy is:

- `num_qubits <= 32`
- `depth <= 2000`

These values can be changed via CLI flags.

### Output structure

By default, results are saved to:

`output/dataset_all_trojan/full/`

with:

- `golden/`
- `infected/`
- `metadata.csv`
- `sensitivity.csv`
- `inventory.csv`
- `runtime_errors.csv`

### Example command

```bash
python scripts/trojan_dataset_builder.py \
  --input-dir input_circuits \
  --output-dir output/dataset_all_trojan \
  --split-name full \
  --n-infected-per-circuit 10 \
  --n-repetitions 15 \
  --shots 512 \
  --seed 42
```

### Useful debug run

`--max-circuits` limits the number of eligible circuits included in the dataset, so invalid or over-threshold inputs do not consume the limit.

```bash
python scripts/trojan_dataset_builder.py \
  --max-circuits 5 \
  --n-infected-per-circuit 1 \
  --n-repetitions 1 \
  --shots 64 \
  --output-dir output/dataset_all_trojan_smoke
```

### Runtime error handling

If a circuit causes runtime failures (for example memory-related failures), the builder skips that full circuit, records the failure stage, and continues with the next circuit:

```bash
python scripts/trojan_dataset_builder.py \
  --input-dir input_circuits \
  --output-dir output/dataset_all_trojan \
  --split-name full
```

Skipped failures are written to `runtime_errors.csv` in the split output folder. The legacy `--ignore-runtime-errors` flag is still accepted, but runtime errors are skipped by circuit regardless of the flag.

The default insertion modes are `normal,empty,controlled`. The `controlled` mode inserts one of `CX`, `CY`, `CZ`, `CH`, or `CT`, and records the target in `qubit` plus the control in `control_qubit`.

### Key metadata additions

Both `metadata.csv` and `sensitivity.csv` preserve the original columns and append additional fields describing circuit nature, including:

- source path and filename
- source dataset and topology
- inferred family/subfamily
- transpiled-variant flag
- deduplication hash
- threshold eligibility/exclusion status

`inventory.csv` includes one row per discovered input file (including skipped and dropped duplicates).


python scripts/trojan_dataset_builder.py     --input-dir input_circuits     --output-dir output/dataset_trojan_final     --split-name full     --max-qubits 18     --max-depth 1500     --n-infected-per-circuit 10     --n-repetitions 15     --shots 512     --seed 42