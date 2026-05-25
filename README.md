# IC-QT-2026

Repositório de experimentos para geração e análise de datasets de circuitos quânticos com inserção de trojans. A estrutura foi organizada para uso direto em uma seção de resultados de pesquisa científica: dados de entrada, scripts reprodutíveis, notebooks exploratórios, testes automatizados e resultados gerados ficam separados por finalidade.

## Visão Geral

O fluxo experimental implementado neste repositório:

1. Descobre circuitos `.qasm` e `.real` em bases de entrada.
2. Deduplica circuitos QASM por hash textual normalizado.
3. Filtra circuitos por elegibilidade experimental.
4. Gera pares golden/infected com inserções de portas trojan.
5. Mede sensibilidade por TVD, coeficiente de Bhattacharyya e distância de Bhattacharyya.
6. Produz análises estatísticas, gráficos e importância de fatores via SHAP.

## Estrutura do Repositório

```text
data/raw/input_circuits/        Bases originais de circuitos quantum/reversible
notebooks/                      Notebooks exploratórios e análises interativas
results/datasets/               Datasets trojan gerados e versionados
results/figures/                Figuras finais independentes
results/sensitivity_analysis/   Tabelas, métricas e gráficos da análise estatística
scripts/                        Pipelines executáveis
tests/                          Testes automatizados
requirements.txt                Dependências Python do projeto
script.sh                       Execução em background do gerador de dataset
```

## Resultados Versionados

Os resultados estão preservados no repositório para inspeção e reuso:

- `results/datasets/dataset_trojan_final/full/`: dataset principal com circuitos golden/infected, metadados, inventário e sensibilidade.
- `results/datasets/dataset_*`: execuções auxiliares, testes robustos e smoke tests.
- `results/sensitivity_analysis/full/`: métricas agregadas, testes de significância, gráficos e resultados SHAP.
- `results/figures/cv_metrics_summary.png`: figura final de apoio para resultados de classificação.

## Ambiente

Recomendado:

- Python 3.11
- Conda ou virtualenv
- Graphviz instalado no sistema quando necessário para visualizações

Criação de ambiente com Conda:

```bash
conda create -n ic-qt-2026 python=3.11 -y
conda activate ic-qt-2026
python -m pip install -r requirements.txt
python -m pip check
```

Para notebooks:

```bash
python -m ipykernel install --user --name ic-qt-2026
jupyter lab
```

Observação: `requirements.txt` usa `qiskit-aer-gpu==0.15.1` porque o gerador mira execução com GPU. Em ambientes sem GPU, substitua por `qiskit-aer` e não instale os dois pacotes no mesmo ambiente.

## Reprodução do Dataset

Execução principal:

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

Também é possível iniciar o gerador em background:

```bash
./script.sh
```

## Análise de Sensibilidade

Para regenerar as tabelas e figuras estatísticas a partir do dataset principal:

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

## Verificação

Testes automatizados:

```bash
python -m pytest -q
```

Smoke test de imports essenciais:

```bash
python - <<'PY'
import qiskit
import qiskit_aer
import numpy
import pandas
import sklearn
import shap
import matplotlib

print("Ambiente pronto para os experimentos IC-QT-2026.")
PY
```

No ambiente inspecionado durante esta organização, `python -m pytest -q` passou com 25 testes. O Python ativo era 3.13.5 e a maioria dos pacotes científicos/quantum ainda não estava instalada; por isso a reprodução completa deve usar o ambiente Python 3.11 descrito acima.

## English Summary

This repository contains reproducible experiments for generating and analyzing quantum circuit datasets with trojan gate insertions. Raw benchmark circuits are stored under `data/raw/input_circuits/`, generated datasets under `results/datasets/`, and statistical/SHAP outputs under `results/sensitivity_analysis/`.

Recommended setup:

```bash
conda create -n ic-qt-2026 python=3.11 -y
conda activate ic-qt-2026
python -m pip install -r requirements.txt
python -m pytest -q
```

Main reproduction commands:

```bash
python scripts/trojan_dataset_builder.py --input-dir data/raw/input_circuits --output-dir results/datasets/dataset_trojan_final --split-name full
python scripts/sensibility_analysis.py --input-csv results/datasets/dataset_trojan_final/full/sensitivity.csv --output-dir results/sensitivity_analysis/full
```
