import json
from typing import Any, Dict

def _extrair_json_llm(bruto: str) -> Dict[str, Any]:
    """Extrai o primeiro objeto JSON encontrado em ``bruto``.

    O LLM pode devolver texto antes ou depois do JSON ou até respostas vazias.
    Esta função:
    1. Verifica se a resposta está vazia e lança ``ValueError`` clara.
    2. Localiza o primeiro ``{`` e o último ``}`` para isolar o possível bloco JSON.
    3. Usa ``json.JSONDecoder().raw_decode`` para decodificar o fragmento.
    4. Detecta conteúdo extra após o JSON e também lança erro.
    5. Converte erros de ``JSONDecodeError`` em ``ValueError`` com mensagem amigável.
    """
    if not bruto:
        raise ValueError("Resposta vazia do LLM")

    inicio = bruto.find('{')
    fim = bruto.rfind('}')
    if inicio == -1 or fim == -1 or inicio > fim:
        raise ValueError("Nenhum objeto JSON encontrado na resposta")

    fragmento = bruto[inicio:fim + 1]
    try:
        decoder = json.JSONDecoder()
        obj, idx = decoder.raw_decode(fragmento)
        # Verifica se há lixo após o JSON decodificado
        resto = fragmento[idx:].strip()
        if resto:
            raise ValueError("Conteúdo extra após o JSON")
        return obj
    except json.JSONDecodeError as exc:
        raise ValueError(f"Erro ao decodificar JSON: {exc.msg}") from exc
