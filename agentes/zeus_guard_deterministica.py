'''zeus_guard_deterministica

Módulo que encapsula a lógica de registro de lições com a "guarda determinística"
exigida nas revisões #257. A guarda garante que:

1. O registro é feito usando o handler real `handler_registrar_licao` que
   reside em `agentes.zeus_handler_persistencia`.
2. Após o registro, o mesmo ID retornado é relido novamente da camada de
   persistência (B2) para confirmar que a lição foi realmente gravada.
3. O teste de integração verifica que a guarda falha quando o código tenta
   registrar usando a assinatura equivocada ou quando a releitura não
   corresponde ao que foi escrito.

A implementação usa apenas a biblioteca padrão do Python e não faz uso de
`eval`, `exec`, `subprocess`, `socket`, `os.system` ou acesso a segredos de
ambiente.
''' 

from __future__ import annotations

from typing import Any, Callable, Dict

# Importa o handler real. Caso o caminho mude, basta ajustar aqui.
from agentes.zeus_handler_persistencia import handler_registrar_licao


def registrar_licao_com_guarda(
    texto: str,
    fonte: str,
    b2_baixar: Callable[[str], Dict[str, Any]],
    b2_salvar: Callable[[Dict[str, Any]], None],
    *,
    b2_listar: Callable[[], list] | None = None,
    problema: str | None = None,
    causa_raiz: str | None = None,
    solucao_aplicada: str | None = None,
    regra_preventiva: str | None = None,
) -> Dict[str, Any]:
    """Registra uma lição usando o handler real e verifica a gravação.

    Parameters
    ----------
    texto: str
        Texto da lição a ser registrada.
    fonte: str
        Identificador da fonte (ex.: "Muse").
    b2_baixar: Callable[[str], dict]
        Função que, dado um ``id`` de lição, devolve o registro armazenado.
    b2_salvar: Callable[[dict], None]
        Função que persiste um dicionário de lição.
    b2_listar, problema, causa_raiz, solucao_aplicada, regra_preventiva:
        Parâmetros repassados ao ``handler_registrar_licao`` para manter a
        assinatura original.

    Returns
    -------
    dict
        O dicionário retornado pelo handler, contendo ao menos ``ok``, ``id``
        e ``fonte``.
    """
    # 1. Chama o handler real – esta é a única forma aceita.
    resultado = handler_registrar_licao(
        b2_baixar=b2_baixar,
        b2_salvar=b2_salvar,
        b2_listar=b2_listar,
        problema=problema,
        causa_raiz=causa_raiz,
        solucao_aplicada=solucao_aplicada,
        regra_preventiva=regra_preventiva,
        texto=texto,
        fonte=fonte,
    )

    # 2. Verifica se o handler informou sucesso.
    if not resultado.get("ok"):
        raise RuntimeError(f"Handler falhou ao registrar lição: {resultado.get('erro')}")

    # 3. Releitura determinística pelo ID retornado.
    licao_id = resultado.get("id")
    if not licao_id:
        raise RuntimeError("Handler não retornou um ID de lição.")

    registro = b2_baixar(licao_id)
    # 4. Confirma que a fonte e o texto coincidem com o que foi enviado.
    if registro.get("fonte") != fonte or registro.get("texto") != texto:
        raise RuntimeError(
            "Guarda determinística falhou: registro relido não corresponde ao enviado."
        )

    # Se tudo estiver ok, devolve o resultado original.
    return resultado


# Exemplo de uso (não executado aqui, apenas para documentação):
#
# def b2_baixar_mock(id_: str) -> dict:
#     with open(f"memoria/{id_}.json", "r", encoding="utf-8") as f:
#         return json.load(f)
#
# def b2_salvar_mock(data: dict) -> None:
#     path = Path("memoria") / f"{data['id']}.json"
#     path.parent.mkdir(parents=True, exist_ok=True)
#     with open(path, "w", encoding="utf-8") as f:
#         json.dump(data, f, ensure_ascii=False, indent=2)
#
# registrar_licao_com_guarda(
#     "Exemplo de lição",
#     "Muse",
#     b2_baixar=b2_baixar_mock,
#     b2_salvar=b2_salvar_mock,
# )
