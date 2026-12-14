import json
import os

class Persistencia:
    """Persistência simples usando um arquivo JSON na raiz do projeto.
    
    Métodos:
        get(chave: str) -> any
        put(chave: str, valor: any) -> None
    """

    _arquivo = os.path.join(os.path.dirname(__file__), "persistencia.json")
    _dados = None

    @classmethod
    def _carregar(cls):
        if cls._dados is None:
            if os.path.exists(cls._arquivo):
                with open(cls._arquivo, "r", encoding="utf-8") as f:
                    cls._dados = json.load(f)
            else:
                cls._dados = {}
        return cls._dados

    @classmethod
    def get(cls, chave):
        dados = cls._carregar()
        return dados.get(chave)

    @classmethod
    def put(cls, chave, valor):
        dados = cls._carregar()
        dados[chave] = valor
        with open(cls._arquivo, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
