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