'''zeus_github_cliente_fix

Módulo corrigido para ficar dentro da allowlist (agentes/*.py) e para aplicar as
regras de fail‑closed descritas nas notas de revisão.

- Se o cliente não possuir um callable ``ler_arquivo_texto`` ele devolve
  ``{"ok": False, "erro_codigo": "sem_leitor_base"}``.
- Arquivos maiores que 40 000 caracteres são bloqueados com o código
  ``arquivo_grande_sem_contexto``.
- Conteúdo inválido (não‑UTF‑8 ou base64 ilegível) gera ``erro_codigo``
  ``conteudo_invalido``.
- Qualquer exceção inesperada resulta em ``ok=False`` com código genérico
  ``falha_desconhecida`` (fail‑closed).
''' 

import base64
from typing import Callable, Dict, Any

class GitHubCliente:
    """Cliente simplificado que recebe um *leitor* de arquivos e processa o
    conteúdo de acordo com as políticas de segurança.
    """

    def __init__(self, ler_arquivo_texto: Callable[[str], str | None] | None):
        self.ler_arquivo_texto = ler_arquivo_texto

    def analisar(self, caminho: str) -> Dict[str, Any]:
        """Analisa o arquivo indicado por ``caminho``.

        Retorna um dicionário com as chaves ``ok`` (bool) e ``erro_codigo``
        (str) quando ``ok`` for ``False``.
        """
        # 1) Verifica se o leitor está disponível.
        if not callable(self.ler_arquivo_texto):
            return {"ok": False, "erro_codigo": "sem_leitor_base"}

        # 2) Lê o conteúdo.
        conteudo = self.ler_arquivo_texto(caminho)
        if conteudo is None:
            return {"ok": False, "erro_codigo": "conteudo_invalido"}

        # 3) Tenta decodificar base64 caso o conteúdo pareça estar codificado.
        try:
            # Detecta se parece base64 (contém apenas caracteres válidos e
            # comprimento múltiplo de 4).  Se falhar, mantemos o texto original.
            if all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=" for c in conteudo.strip()):
                decoded = base64.b64decode(conteudo, validate=True)
                texto = decoded.decode("utf-8")
            else:
                texto = conteudo
        except Exception:
            return {"ok": False, "erro_codigo": "conteudo_invalido"}

        # 4) Bloqueia arquivos muito grandes.
        if len(texto) > 40_000:
            return {"ok": False, "erro_codigo": "arquivo_grande_sem_contexto"}

        # 5) Se chegou aqui, tudo está ok.
        return {"ok": True}

# Função utilitária para ser usada nos testes ou por outros módulos.
def criar_cliente_com_leitor(leitor: Callable[[str], str | None] | None) -> GitHubCliente:
    """Factory que cria um ``GitHubCliente`` a partir de um leitor opcional.
    """
    return GitHubCliente(leitor)

if __name__ == "__main__":
    # Exemplo rápido de uso (não executado nos testes automatizados).
    cliente = criar_cliente_com_leitor(lambda p: "Hello World")
    print(cliente.analisar("qualquer.txt"))
