import json
import pathlib
from typing import Dict, List

class RevisorPR:
    """Classe simples para analisar diffs e gerar veredictos.
    Usa apenas a biblioteca padrão.
    """

    def __init__(self, diff: str):
        self.diff = diff
        self.veredictos: List[Dict[str, str]] = []

    def analisar(self) -> List[Dict[str, str]]:
        linhas = self.diff.splitlines()
        for linha in linhas:
            if linha.startswith('+++') or linha.startswith('---'):
                continue
            if 'assinatura_inventada' in linha:
                self.veredictos.append({
                    'erro': 'assinatura_inventada_de_novo',
                    'causa': 'mock_sem_spec',
                    'regra': 'usar_spec_real',
                    'prova': 'linha_contém_assinatura_inventada'
                })
            if 'codificar' in linha or 'decodificar' in linha:
                self.veredictos.append({
                    'erro': 'remocao_codec_real',
                    'causa': 'alteracao_inadequada',
                    'regra': 'manter_interface_publica',
                    'prova': 'funcoes_removidas_do_main'
                })
        return self.veredictos

    def relatorio_json(self) -> str:
        return json.dumps({'veredictos': self.veredictos}, ensure_ascii=False, indent=2)

# Exemplo de uso (não executado aqui):
# diff_texto = pathlib.Path('diff.txt').read_text()
# revisor = RevisorPR(diff_texto)
# print(revisor.relatorio_json())
