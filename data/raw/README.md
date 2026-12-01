# Dados brutos

Os circuitos de entrada não ficam no repositório. Para regenerar o QTBench V1, obtenha cada fonte e coloque-a em `data/raw/input_circuits/` com **exatamente** os nomes de pasta abaixo. O caminho relativo de cada arquivo entra em `source_file_path`, `pair_id` e `logical_group_id`, então nomes diferentes mudam os identificadores e as sementes por circuito.

| Pasta | Fonte | Versão usada no V1 | Como obter |
|---|---|---|---|
| `QASMBench/` | <https://github.com/pnnl/QASMBench> | commit `357b942396d5c2b7cbc1c229c585a6ef5ccaebac` | `git clone` + `checkout` |
| `Veri-Q Benchmark/` | <https://github.com/Veri-Q/Benchmark> | commit `dc2651cacf01367ae8ffa54e4e81c0afdcc11c71` | `git clone` + `checkout` |
| `revlib/` | RevLib, <http://www.revlib.org> | 317 arquivos `.real` | download individual no site |

```bash
cd data/raw/input_circuits
git clone https://github.com/pnnl/QASMBench.git QASMBench
git -C QASMBench checkout 357b942396d5c2b7cbc1c229c585a6ef5ccaebac
git clone https://github.com/Veri-Q/Benchmark.git "Veri-Q Benchmark"
git -C "Veri-Q Benchmark" checkout dc2651cacf01367ae8ffa54e4e81c0afdcc11c71
```

RevLib: baixe, no site, o arquivo `.real` de cada realização listada em `source_file_path` (linhas que começam com `revlib/`) no `inventory.csv` do V1 (`results/datasets/dataset_trojan_final/full/`). Os mesmos arquivos estão no histórico deste repositório, no commit `48ec00d`:

```bash
git restore --source 48ec00d -- data/raw/input_circuits/revlib
```

O V1-E não precisa dos dados brutos: ele é construído a partir dos arquivos do V1 já versionados.
