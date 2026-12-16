# Patch de extração de JSON

Este patch introduz o módulo **agentes/json_extractor.py** contendo a função
`_extrair_json_llm`, responsável por extrair de forma segura o primeiro objeto
JSON presente na resposta textual de um LLM.

## Por que o patch é necessário?
- Respostas vazias ou sem JSON geravam `JSONDecodeError` não tratado.
- O código anterior não verificava conteúdo extra após o JSON, levando a
  falhas silenciosas.
- Mensagens de erro eram genéricas, dificultando o diagnóstico.

## Como funciona
1. Detecta se a string está vazia → ``ValueError``.
2. Busca o primeiro ``{`` e o último ``}`` → isola o provável bloco JSON.
3. Decodifica com ``json.JSONDecoder().raw_decode``.
4. Valida que não há lixo após o objeto JSON.
5. Converte erros de decodificação em ``ValueError`` com mensagem clara.

## Testes
O diretório **tests/** contém `test_json_extractor.py` que cobre:
- JSON válido dentro de texto.
- Resposta vazia.
- Texto sem nenhum JSON.
- JSON mal‑formado.

Execute os testes com:
```bash
python -m unittest discover -s tests
```

Todos os testes devem passar, garantindo a robustez da extração de JSON.
