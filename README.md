# zeus_neuralese

Implementação de codificação/decodificação determinística para lições aprendidas.

- **codificar_licao(erro, causa, regra, prova) → str**
  - Escapa `\` e `|` e concatena com `|`.
- **decodificar_licao(texto) → dict**
  - Reverte a codificação, valida presença de todos os campos e lança `ValueError` em caso de erro.

Os testes em `tests/test_zeus_neuralese.py` cobrem:
- round‑trip básico;
- suporte a acentos;
- campos contendo o separador `|`;
- validação de campos vazios e texto corrompido.
