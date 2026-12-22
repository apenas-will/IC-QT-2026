# Dados brutos

Os circuitos de entrada não ficam no repositório. Para regenerar o QTBench V1, obtenha cada fonte e coloque-a em `data/raw/input_circuits/` com **exatamente** os nomes de pasta abaixo. O caminho relativo de cada arquivo entra em `source_file_path`, `pair_id` e `logical_group_id`, então nomes diferentes mudam os identificadores e as sementes por circuito.

| Pasta | Fonte | Versão usada no V1 | Como obter |
|---|---|---|---|
| `QASMBench/` | <https://github.com/pnnl/QASMBench> | commit `357b942396d5c2b7cbc1c229c585a6ef5ccaebac` | `git clone` + `checkout` |
| `Benchmark/` | VeriQBench, <https://github.com/Veri-Q/Benchmark> | commit `dc2651cacf01367ae8ffa54e4e81c0afdcc11c71` | `git clone` + `checkout` |
| `revlib/` | RevLib, <http://www.revlib.org> | 317 arquivos `.real` | download individual no site |

O VeriQBench precisa ficar em `Benchmark/`, o nome padrão do `git clone`: é o prefixo registrado em `source_file_path` no V1 e no V1-E. Com outro nome, o gerador classifica a fonte de outro jeito e os identificadores mudam.

```bash
cd data/raw/input_circuits
git clone https://github.com/pnnl/QASMBench.git QASMBench
git -C QASMBench checkout 357b942396d5c2b7cbc1c229c585a6ef5ccaebac
git clone https://github.com/Veri-Q/Benchmark.git Benchmark
git -C Benchmark checkout dc2651cacf01367ae8ffa54e4e81c0afdcc11c71
```

RevLib: baixe, no site, o arquivo `.real` de cada realização listada em `source_file_path` (linhas que começam com `revlib/`) no `inventory.csv` do V1 (`results/datasets/dataset_trojan_final/full/`). Os mesmos arquivos estão no histórico deste repositório, no commit `48ec00d`, e continuam sob os termos do RevLib descritos abaixo:

```bash
git restore --source 48ec00d -- data/raw/input_circuits/revlib
```

O V1-E não precisa dos dados brutos: ele é construído a partir dos arquivos do V1 já versionados.

## Licenças e termos das fontes

Cada golden do QTBench, e a parte não modificada de cada infectado, deriva de uma destas fontes e continua sob os termos dela. A licença CC BY 4.0 do QTBench ([LICENSE-DATA](../../LICENSE-DATA)) cobre apenas o que pertence aos autores do QTBench (inserções, rótulos, metadados, pareamento e organização) e não concede direitos sobre o material das fontes. A origem de cada arquivo está, arquivo a arquivo, nas colunas `source_dataset` e `source_file_path` dos metadados (`metadata.csv` no V1, `metadata_erratum.csv` no V1-E).

Termos consultados em 21/12/2026.

| | QASMBench | VeriQBench | RevLib |
|---|---|---|---|
| `source_dataset` | `QASMBench` | `other` | `revlib` |
| Prefixo de `source_file_path` | `QASMBench/` | `Benchmark/` | `revlib/` |
| Versão usada | commit `357b942` | commit `dc2651c` | 317 arquivos `.real` do site |
| Goldens no V1 / V1-E | 95 / 82 | 214 / 176 | 226 / 226 |
| Infectados no V1 / V1-E | 950 / 820 | 2.140 / 1.760 | 2.260 / 2.260 |
| Licença ou termos | licença BSD, Copyright © 2020 Battelle Memorial Institute, com aviso (NOTICE) do Departamento de Energia dos EUA | MIT, Copyright (c) 2026 Veri-Q | nenhuma licença aberta; aviso legal do site, "All rights reserved", Group of Computer Architecture, Universidade de Bremen |
| Uso | permitido, para qualquer fim | permitido, para qualquer fim | cópia apenas para fins privados, científicos e não comerciais |
| Modificação | permitida | permitida | não tratada explicitamente |
| Redistribuição | permitida, em código-fonte ou binário, mantendo o aviso de copyright, as condições e a isenção de garantia | permitida, mantendo o aviso de copyright e de permissão | proibido reproduzir, arquivar ou salvar em outro servidor sem consentimento escrito prévio |
| Atribuição | obrigatório manter o aviso de copyright; o nome Battelle não pode ser usado sem consentimento escrito; o README pede citar Li et al., ACM TQC 2023, [doi:10.1145/3550488](https://doi.org/10.1145/3550488) | obrigatório manter o aviso de copyright; o README cita Chen et al., [arXiv:2206.10880](https://arxiv.org/abs/2206.10880) | obrigatória a referência ao copyright; o site pede citar Wille et al., ISMVL 2008, [doi:10.1109/ISMVL.2008.43](https://doi.org/10.1109/ISMVL.2008.43) |
| Onde estão os termos | [LICENSE](https://github.com/pnnl/QASMBench/blob/master/LICENSE) e [NOTICE](https://github.com/pnnl/QASMBench/blob/master/NOTICE) | [LICENSE](https://github.com/Veri-Q/Benchmark/blob/main/LICENSE) | [impressum.php](http://www.revlib.org/impressum.php) e [cite.php](http://www.revlib.org/cite.php) |

O que não está claro:

- **RevLib.** O RevLib não distribui licença com os circuitos. O único texto de termos no site é o aviso legal (impressum), genérico para o site inteiro, e ele não diz se vale para os arquivos de benchmark. Por outro lado, o próprio site apresenta os circuitos como benchmarks para avaliação empírica e pede citação. Este repositório adota a leitura conservadora: usar os circuitos derivados do RevLib só para fins científicos e não comerciais, citar o RevLib e consultar os mantenedores antes de qualquer outro uso.
- **VeriQBench.** O commit usado no V1 (`dc2651c`) é anterior ao LICENSE, que entrou no commit `1c03e45`. Entre `dc2651c` e `9be108313844e30c5df5780989a68cac4d966cfe` mudam só o `LICENSE` e o `README.md`, então os circuitos usados são idênticos aos que hoje estão sob MIT.
- **QASMBench.** O README do QASMBench credita também "os autores originais" de algumas rotinas, mas o único texto de licença do repositório é o da Battelle, que é o considerado aqui.

Os textos completos das licenças do QASMBench e do VeriQBench e o trecho citado dos termos do RevLib estão em [LICENSE-DATA](../../LICENSE-DATA).
