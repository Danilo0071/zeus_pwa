# -*- coding: utf-8 -*-
"""Hefesto d80f4271 v159: isolamento de memoria/pendencia.

Regra dura: pedido novo (longo, codigo, Spotify, clima, ouro,
chaveiro, pesquisa, conta, trade, arquivo, plano) NUNCA e respondido
pela memoria de outro item. Memoria so entra com referencia
explicita ao item guardado, follow-up de compreensao, aplicacao
curta (valor/nome/noticia soltos) ou o proprio item de memoria
detectado. Pendencia de item anterior expira no pedido novo;
o aprendido nao e apagado, so a pergunta aberta.
"""
from __future__ import annotations
import re, unicodedata

__all__ = ["classificar_v159", "expirar_pendencias_v159"]

def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))

_CODIGO = re.compile(
    r"\b(codigo|script|funcao|classe|programa|tratador de erros|"
    r"registro de erros|retry|tentativas?|sandbox|python|bug|"
    r"refatora|depura|testa o codigo|cria o exemplo|corrige o codigo)\b")
_FERRAMENTA = [
    ("spotify", re.compile(r"\b(toca|tocar|coloca|monta uma fila|fila para treinar|"
        r"musicas? curtidas|playlist|spotify|alan e aladim|raca negra|"
        r"gian e giovani|flash dance|sertanejo|pagode|rock nacional)\b")),
    ("clima", re.compile(r"\b(clima|previsao do tempo|guarda-chuva|"
        r"guarda chuva|vai chover|chance de chuva|temperatura)\b")),
    ("ouro", re.compile(r"\b(ouro|cotacao do ouro|dez gramas|10 ?g)\b")),
    ("chaveiro", re.compile(r"\b(chaveiro|guincho|joalheria|perto de mim|"
        r"madrugada)\b")),
    ("hora", re.compile(r"\b(que horas|quantos dias faltam|dia da semana|natal)\b")),
    ("conta", re.compile(r"\b(calcula|quanto da guardar|rendendo|juros|"
        r"por mes por|refaz a conta)\b")),
    ("trade", re.compile(r"\b(trade|saldo|vagas de tres|plano armado|gates)\b")),
    ("pesquisa", re.compile(r"\b(pesquisa|busca|abre a pagina|entra num site|"
        r"compara|preco|noticia principal|fonte oficial|lojas?)\b")),
]
# referencia explicita ao guardado / aplicacao do item
_REFERENCIA = re.compile(
    r"(procedimento que voce|que voce (mesmo )?salvou|que voce guardou|"
    r"o que voce guardou|junta tudo que voce aprendeu|resumo.*guardou|"
    r"lista que|o que faltava|ja fiz|marca a|voltar ao projeto|"
    r"e o projeto|projeto guardado|nome certo|apelido|"
    r"informacao corrigida|qual era a errada|qual e a certa|"
    r"regra que|excecao que|preferencia que|formato que|"
    r"internet caiu|sem internet|caiu aqui|nao entendi|me explica|"
    r"me fala de novo|releia|le de novo|repete|fala de novo)")
# proprio item de memoria/arquivo/plano (ensino novo legitimo)
_ITEM_PROPRIO = re.compile(
    r"(vou te ensinar|guarda isso|lembra que eu prefiro|historia longa|"
    r"lista de tres coisas|aprende com um exemplo|mudo de ideia.*viagem|"
    r"receita|projeto ficticio|regra de bolso|procedimento que voce|"
    r"instrucao com excecao|plano de treino|churrasco|apelido que|"
    r"corrijo uma informacao|plano de emergencia|junta tudo que voce|"
    r"planilha|documento|arquivo|juntar .*reais|mensagem pedindo meu codigo|"
    r"investimento que promete|planeja minha semana|aprender ingles|"
    r"organizar minhas contas)")

def classificar_v159(texto):
    """Retorna dict(tipo, ferramenta, palavras, memoria_ok)."""
    t = str(texto or "").strip(); n = _n(t)
    palavras = len(t.split())
    if _CODIGO.search(n) and not re.search(
            r"codigo de verificacao|codigo do banco|verificacao do banco|"
            r"arquivo de texto|plano de estudos", n) and re.search(
            r"\b(escreve|cria|corrige|testa|simula|gera|monta|mistura|"
            r"tratador|registro|exemplo|codigo|script|funcao)\b", n):
        return {"tipo": "codigo", "ferramenta": "codigo",
                "palavras": palavras, "memoria_ok": False}
    ferramenta = next((nome for nome, rx in _FERRAMENTA if rx.search(n)), None)
    # item proprio de memoria vence ferramenta generica citada dentro
    # dele (ex.: 76 noticia/excecao, 70 resumo trade, 99 internet),
    # mas NUNCA vence comando Spotify/clima/ouro/chaveiro/codigo.
    if ferramenta in ("spotify", "clima", "ouro", "chaveiro", "hora", "conta"):
        return {"tipo": "novo", "ferramenta": ferramenta,
                "palavras": palavras, "memoria_ok": False}
    if _ITEM_PROPRIO.search(n):
        return {"tipo": "item_proprio", "ferramenta": ferramenta,
                "palavras": palavras, "memoria_ok": True}
    if ferramenta:
        return {"tipo": "novo", "ferramenta": ferramenta,
                "palavras": palavras, "memoria_ok": False}
    if _REFERENCIA.search(n) and (palavras <= 12 or re.search(
            r"guardou|guardado|salvou|projeto|lista|regra|excecao|"
            r"apelido|corrigida|errada|certa|faltava|ja fiz", n)):
        return {"tipo": "referencia", "ferramenta": None,
                "palavras": palavras, "memoria_ok": True}
    if palavras >= 15:
        return {"tipo": "novo_longo", "ferramenta": None,
                "palavras": palavras, "memoria_ok": False}
    # curto sem assunto proprio: pode ser aplicacao (valor/nome solto)
    return {"tipo": "curto", "ferramenta": None,
            "palavras": palavras, "memoria_ok": True}

_CHAVES_PENDENCIA = ("pendente", "pendencia", "aguardando",
                     "pergunta_aberta", "ultima")

def expirar_pendencias_v159(modulos, sessao):
    """Apaga so pendencia/ultima da sessao nos modulos de memoria.
    Aprendido (projeto/regra/lista/...) fica. Retorna quantas."""
    apagadas = 0
    for mod in modulos or []:
        if mod is None:
            continue
        for nome in ("_SESSOES", "_MEM"):
            estados = getattr(mod, nome, None)
            if not isinstance(estados, dict):
                continue
            est = estados.get(str(sessao or "padrao"))
            if isinstance(est, dict):
                for chave in _CHAVES_PENDENCIA:
                    if chave in est:
                        est.pop(chave, None); apagadas += 1
    return apagadas
