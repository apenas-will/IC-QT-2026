# IC-QT-2026: QTBench

Repositório do **QTBench** (*Quantum Trojan Benchmark*), um dataset de trojans em circuitos quânticos com pares golden/infectado, análises de sensibilidade e detectores textuais. O cenário de ameaça é um ataque à cadeia de suprimentos de software, em que um passe de compilação comprometido insere operações no circuito durante a transpilação.

## Versões do dataset

| Versão | Pasta | Conteúdo | Origem |
|---|---|---|---|
| QTBench V1 | `results/datasets/dataset_trojan_final/full/` | 535 goldens, 5.350 infectados | artigo do WTICG/SBSeg 2026 (não é alterado) |
| QTBench V1-E | `results/datasets/dataset_trojan_v1e/full/` | 484 goldens, 4.840 infectados | versão estendida: correção e expansão do V1 |

O V1-E preserva os sorteios do V1 (golden, porta, modo e qubits) e corrige a posição de inserção, o vocabulário do trojan, o agrupamento para validação e a presença de circuitos dinâmicos. Também acrescenta metadados de posição real, grupo lógico e nomes de porta novos. Detalhes em [results/datasets/dataset_trojan_v1e/README.md](results/datasets/dataset_trojan_v1e/README.md).

## Estrutura do repositório

```text
data/raw/                       Circuitos de entrada (fora do git; como obter: data/raw/README.md)
notebooks/                      Notebooks exploratórios e detectores textuais do V1
results/datasets/               Datasets (V1, V1-E e execuções auxiliares do gerador)
results/sensitivity_analysis/   Análise de sensibilidade do V1
results/detector_analysis/      Métricas dos detectores do V1
results/figures/                Figuras do V1
results/v1_limitations/         Auditoria do V1 (posição real, grupos lógicos, nomes de porta novos)
results/v1_extended/            Impacto exato, estatística, detecção e figuras da versão estendida
scripts/                        Gerador e análise do V1, auditoria e utilitários
scripts/v1_extended/            Construção do V1-E e análises da versão estendida
tests/                          Testes automatizados do gerador
requirements.txt                Ambiente do V1 (Qiskit 1.x)
requirements-v1e.txt            Ambiente da versão estendida (Qiskit 2.x)
script.sh                       Execução em background do gerador do V1
```

## QTBench V1

### Ambiente

```bash
conda create -n ic-qt-2026 python=3.11 -y
conda activate ic-qt-2026
python -m pip install -r requirements.txt
python -m pip check
```

`requirements.txt` usa `qiskit-aer-gpu==0.15.1`, porque o gerador mira execução com GPU. Em ambientes sem GPU, substitua por `qiskit-aer` e não instale os dois pacotes no mesmo ambiente. Para os notebooks:

```bash
python -m ipykernel install --user --name ic-qt-2026
jupyter lab
```

### Geração

Os circuitos de entrada vêm do RevLib, do QASMBench e do VeriQBench; veja em [data/raw/README.md](data/raw/README.md) as versões usadas e como obtê-las.

```bash
python scripts/trojan_dataset_builder.py \
  --input-dir data/raw/input_circuits \
  --output-dir results/datasets/dataset_trojan_final \
  --split-name full \
  --max-qubits 18 \
  --max-depth 1500 \
  --n-infected-per-circuit 10 \
  --n-repetitions 15 \
  --shots 512 \
  --seed 42
```

Execução curta para validação:

```bash
python scripts/trojan_dataset_builder.py \
  --input-dir data/raw/input_circuits \
  --output-dir results/datasets/dataset_all_trojan_smoke \
  --split-name full \
  --max-circuits 5 \
  --n-infected-per-circuit 1 \
  --n-repetitions 1 \
  --shots 64 \
  --seed 42
```

Também é possível iniciar o gerador em background com `./script.sh`.

### Análise de sensibilidade

```bash
python scripts/sensibility_analysis.py \
  --input-csv results/datasets/dataset_trojan_final/full/sensitivity.csv \
  --output-dir results/sensitivity_analysis/full \
  --min-group-size 10 \
  --shap-sample-size 2000 \
  --random-state 42
```

Principais saídas:

- `summary_metrics.csv`: estatísticas descritivas das métricas.
- `numeric_significance.csv`: correlações de Spearman para fatores numéricos.
- `categorical_significance.csv`: testes Mann-Whitney U ou Kruskal-Wallis.
- `pairwise_significance.csv`: comparações pareadas para o alvo primário.
- `shap_feature_importance.csv` e figuras SHAP: importância relativa dos fatores.

Os detectores textuais (BoW/TF-IDF) estão em `notebooks/trojan_detection_bow_tfidf.ipynb`.

## QTBench V1-E e versão estendida

Os scripts leem o V1 versionado e não precisam dos circuitos de entrada.

### Ambiente

```bash
conda create -n ic-qt-2026-v1e python=3.12 -y
conda activate ic-qt-2026-v1e
python -m pip install -r requirements-v1e.txt
```

### Execução

```bash
# auditoria do V1: posição real dos trojans, grupos lógicos e nomes de porta novos
python scripts/analyze_v1_limitations.py --dataset-dir results/datasets/dataset_trojan_final/full

# QTBench V1-E em results/datasets/dataset_trojan_v1e/full
python scripts/v1_extended/build_erratum.py --workers 8

# TVD exata (vetor de estado), protocolo amostrado do V1 (512 shots x 15), piso de ruído e limite de Helstrom
python scripts/v1_extended/exact_impact.py --workers 8

# bootstrap por grupo lógico, permutação dentro do golden, tamanhos de efeito, GEE, efeito pareado da posição, SHAP
python scripts/v1_extended/sensitivity_stats.py

# detecção textual: 8 pipelines em 4 cenários, GroupKFold 5x5, IC de Nadeau–Bengio, linhas de base
python scripts/v1_extended/detection.py --repeats 5

# comparação V1 x V1-E nos mesmos 4.840 pares (versão x medição) e figuras do artigo
python scripts/v1_extended/compare_versions.py
```

As saídas ficam em `results/v1_limitations/` e `results/v1_extended/`:

- `exact_impact.csv`: TVD, coeficiente e distância de Bhattacharyya exatos, TVD amostrada, piso de ruído, fidelidade e limite teórico de cada par, no V1 e no V1-E.
- `stats/`: testes, tamanhos de efeito, GEE e resumo em `stats_summary.json`.
- `detection/`: métricas por fold, predições fora da amostra, resumo e linhas de base.
- `comparison/`: análises do V1 recalculadas no desenho versão x medição e comparação pareada da detecção.
- `figures/`: figuras da versão estendida.

## Resultados versionados

- `results/datasets/dataset_trojan_final/full/`: QTBench V1, com circuitos, metadados, inventário e sensibilidade.
- `results/datasets/dataset_trojan_v1e/full/`: QTBench V1-E.
- `results/datasets/dataset_*`: execuções auxiliares do gerador (testes de robustez e smoke tests).
- `results/sensitivity_analysis/full/`, `results/detector_analysis/` e `results/figures/`: análises do V1.
- `results/v1_limitations/` e `results/v1_extended/`: auditoria e análises da versão estendida.

## Verificação

```bash
python -m pytest -q tests/test_trojan_dataset_builder.py
```

## English summary

This repository hosts **QTBench** (Quantum Trojan Benchmark), a dataset of trojans in quantum circuits built from RevLib, QASMBench and VeriQBench circuits, together with sensitivity analyses and textual detectors.

- **QTBench V1** (`results/datasets/dataset_trojan_final/full/`, 535 goldens, 5,350 infected) is the version published at WTICG/SBSeg 2026. It is reproduced with `scripts/trojan_dataset_builder.py` and `requirements.txt` (Qiskit 1.x).
- **QTBench V1-E** (`results/datasets/dataset_trojan_v1e/full/`, 484 goldens, 4,840 infected) is the corrected and expanded version from the extended paper. It keeps V1's random draws (golden, gate, mode, qubits) and fixes four issues:
  - insertion positions, redrawn uniformly over the qubit's timeline;
  - gate-name leakage, by writing the trojan in the golden's vocabulary;
  - logical-group leakage across folds;
  - out-of-scope dynamic circuits.

The extended analyses live in `scripts/v1_extended/` and use `requirements-v1e.txt` (Qiskit 2.x). They cover:
- exact TVD;
- the sampled protocol and its noise floor;
- a Helstrom bound;
- cluster-aware statistics;
- paired detection.

Raw input circuits are not versioned; see `data/raw/README.md`.
