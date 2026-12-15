import json
import pathlib

def carregar_checklist(caminho: str) -> str:
    """Lê o markdown do checklist e devolve o conteúdo como string.
    """
    return pathlib.Path(caminho).read_text(encoding='utf-8')

def resumo_tarefas(conteudo_md: str) -> dict:
    """Extrai os títulos de nível 2 (##) e devolve um dicionário
    com a seção como chave e a lista de itens (linhas iniciadas por '-') como valor.
    """
    resumo = {}
    secao_atual = None
    for linha in conteudo_md.splitlines():
        linha = linha.strip()
        if linha.startswith('## '):
            secao_atual = linha[3:].strip()
            resumo[secao_atual] = []
        elif linha.startswith('- ') and secao_atual:
            resumo[secao_atual].append(linha[2:].strip())
    return resumo

def salvar_resumo(resumo: dict, destino: str):
    """Salva o resumo em JSON formatado.
    """
    pathlib.Path(destino).write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding='utf-8')

if __name__ == '__main__':
    md = carregar_checklist('docs/checklist.md')
    r = resumo_tarefas(md)
    salvar_resumo(r, 'resumo_checklist.json')
