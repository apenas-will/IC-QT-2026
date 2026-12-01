# QTBench V1-E

Versão corrigida e expandida do QTBench V1 (`results/datasets/dataset_trojan_final/full/`), descrita na versão estendida do artigo do WTICG/SBSeg 2026. O V1 não foi alterado.

## O que muda em relação ao V1

Cada infectado do V1-E é o correspondente direto de um infectado do V1: mesmo golden, mesma porta, mesmo modo, mesmo qubit e mesmo qubit de controle. Só o que estava incorreto foi refeito.

- **Posição.** O injetor do V1 sorteava um índice entre as portas do qubit, mas o aplicava como índice global no circuito de origem, antes da transpilação, e concentrava os trojans no início. No V1-E a posição é sorteada de novo, com semente derivada de `sample_id`, de maneira uniforme na linha do tempo do qubit no circuito exportado. No modo `empty`, o sorteio é feito entre as camadas em que o qubit está ocioso.
- **Vocabulário.** O trojan é escrito com o nome nativo quando o golden já usa aquela porta e, caso contrário, decomposto em `u`/`cx`. Golden e infectado saem do mesmo exportador. Em circuitos puramente reversíveis do RevLib (só `x`, `cx`, `ccx`, `mcx`), `H`, `T`, `Y` e `Z` não podem ser escritas sem um nome novo; esses casos ficam marcados em `novel_gate_names`.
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

A TVD exata, a fidelidade e o limite teórico de cada par, no V1 e no V1-E, ficam em `results/v1_extended/exact_impact.csv`.

## Reprodução

```bash
python scripts/v1_extended/build_erratum.py --workers 8
```

O script lê o V1 e `results/v1_limitations/v1_trojan_positions.csv`. Com a semente padrão (42), a saída é idêntica arquivo a arquivo.
