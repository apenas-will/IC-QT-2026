# QTBench V1-E

Versão corrigida e expandida do QTBench V1 (`results/datasets/dataset_trojan_final/full/`), descrita na versão estendida do artigo do WTICG/SBSeg 2026. O V1 não foi alterado.

## O que muda em relação ao V1

Cada infectado do V1-E é o correspondente direto de um infectado do V1: mesmo golden, mesma porta, mesmo modo, mesmo qubit e mesmo qubit de controle. Só o que estava incorreto foi refeito.

- **Posição.** O injetor do V1 sorteava um índice entre as portas do qubit, mas o aplicava como índice global no circuito de origem, antes da transpilação, e concentrava os trojans no início. No V1-E a posição é sorteada de novo, com semente derivada de `sample_id`, de maneira uniforme na linha do tempo do qubit no circuito exportado. No modo `empty`, o sorteio é feito entre as camadas em que o qubit está ocioso.
- **Vocabulário.** O trojan é escrito com o nome nativo quando o golden já usa aquela porta e, caso contrário, decomposto em `u`/`cx`. Golden e infectado saem do mesmo exportador. Em circuitos puramente reversíveis do RevLib (só `x`, `cx`, `ccx`, `mcx`), `H`, `T`, `Y` e `Z` não podem ser escritas sem um nome novo; esses casos ficam marcados em `novel_gate_names`. São 2.105 dos 4.840 infectados (43,5%), dos quais 1.961 vêm de goldens do RevLib.
- **Grupos.** `logical_group_id` reúne variantes do mesmo circuito lógico (realizações RevLib da mesma função, variantes `*_transpiled`) e deve ser usado no GroupKFold.
- **Escopo.** Ficam de fora os 46 goldens com controle de fluxo clássico e os 5 com medição ou `reset` no meio do circuito. Restam 484 goldens e 4.840 infectados.

## Arquivos

- `full/golden/`, `full/infected/`: circuitos em OpenQASM 2. Recarregue com `qasm2.load(path, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)`.
- `full/metadata_erratum.csv`: uma linha por arquivo (golden ou infectado). Além das colunas do V1, registra:
  - `position_k`, `timeline_qubit`, `timeline_length`, `empty_fallback` e `insert_index`: o sorteio da posição;
  - `layer_lo`, `layer_hi`, `rel_depth_lo`, `rel_depth_hi` e `rel_depth_mid`: a posição real em camadas e em profundidade relativa;
  - `encoded_trojan`, `n_trojan_instructions` e `novel_gate_names`: como o trojan foi escrito;
  - `v1_insert_index`, `v1_rel_depth_mid` e `v1_position_method`: a posição do mesmo trojan no V1, para a comparação pareada.
- `full/erratum_summary.json`: contagens da construção.
- `MANIFEST.sha256`: SHA-256 de cada um dos 5.326 arquivos de `full/`, com caminhos relativos a esta pasta, em ordem byte a byte.

A TVD exata, a fidelidade e o limite teórico de cada par, no V1 e no V1-E, ficam em `results/v1_extended/exact_impact.csv`.

## Reprodução

```bash
python scripts/v1_extended/build_erratum.py --workers 8
```

O script lê o V1 e `results/v1_limitations/v1_trojan_positions.csv`. Com a semente padrão (42), a saída é idêntica arquivo a arquivo.

## Versão e integridade

Use a tag `qtbench-v1-e-r1`. Os arquivos de `full/` são idênticos aos da tag `qtbench-v1-e`, que não traz as licenças nem o manifesto. Para conferir uma cópia, a partir desta pasta:

```bash
shasum -a 256 -c MANIFEST.sha256
```

Cada arquivo que confere aparece com `OK`, e o comando termina com código 0 se todos conferem; `--quiet` mostra só as falhas. No Linux, `sha256sum -c MANIFEST.sha256` faz o mesmo. Este README não entra no manifesto, porque é documentação e pode mudar sem que os dados mudem.

## Licença e termos das fontes

Os dados do V1-E estão sob a licença CC BY 4.0 ([LICENSE-DATA](../../../LICENSE-DATA)), que cobre o que pertence aos autores do QTBench: as inserções dos trojans, os rótulos, os metadados, o pareamento e a organização do dataset. Cada golden, e a parte não modificada de cada infectado, deriva de uma das três fontes abaixo e continua sob os termos dela, que prevalecem quando são mais restritivos. A fonte de cada arquivo está em `source_dataset` e `source_file_path` de `metadata_erratum.csv`.

| Fonte | `source_dataset` | Goldens | Infectados | Termos |
|---|---|---|---|---|
| QASMBench | `QASMBench` | 82 | 820 | licença BSD da Battelle Memorial Institute: uso, modificação e redistribuição permitidos, mantendo o aviso de copyright, as condições e a isenção de garantia |
| VeriQBench | `other` | 176 | 1.760 | MIT: uso, modificação e redistribuição permitidos, mantendo o aviso de copyright e de permissão |
| RevLib | `revlib` | 226 | 2.260 | sem licença aberta; o aviso legal do site permite cópia apenas para fins privados, científicos e não comerciais, com referência ao copyright |

Os textos completos das licenças e o trecho citado dos termos do RevLib estão em [LICENSE-DATA](../../../LICENSE-DATA); a tabela detalhada por fonte, em [data/raw/README.md](../../../data/raw/README.md). Para citar, veja [CITATION.cff](../../../CITATION.cff) e cite também as fontes cujos circuitos você usar.
