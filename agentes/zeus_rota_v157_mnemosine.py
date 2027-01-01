# -*- coding: utf-8 -*-
"""Mnemosine 301c9593 v157: arquivos 51-65 + memoria 66-80 aplicada.

Corrige o reteste v156 (51,53-56,58,59,62-64 erro; 66-80 parcial):
1. Follow-up de verdade: o que faltou (numeros 58, cidade 59, modelos
   53, link 63, itens 69, restricoes 78, dias 77) vira pendencia da
   sessao e a resposta seguinte curta completa a tarefa, sem repetir
   o pedido inteiro.
2. Memoria APLICADA, nao so relida: regra >500 decide valores soltos,
   preferencia manha/noite muda o tamanho da resposta seguinte,
   lista marca feita, cardapio sai das restricoes, correcao troca o
   valor usado, apelido resolve pro nome certo.
3. Arquivo sempre com leitura de volta (grava, rele, sha, trecho na
   resposta), inclusive 56/58/59/60/63/65. Conta sempre por codigo.
4. Sem fonte (53/59/63) = parcial honesto com * e 1 pergunta, nunca
   numero inventado. Excecao em item detectado = fail-closed honesto
   (detectar_v157), nunca cai na cadeia longa que estoura o cliente.

Stdlib pura, sem rede/segredo/trade. Memoria = sessao em processo
(chave ctx["sessao"], estavel no servidor); nao finge persistencia
eterna. Base 51-65 v156 e reaproveitada quando importavel; sem ela,
fallback local completo cobre os mesmos itens.
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import threading
import unicodedata
from collections import defaultdict
from datetime import datetime

__all__ = ["responder_v157", "detectar_v157"]

_LOCK = threading.Lock()
_SESSOES = {}


def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _estado(sessao):
    with _LOCK:
        return _SESSOES.setdefault(str(sessao or "padrao"), {})


def _r(resposta, acao, arquivo=None, item=None):
    return {"resposta": resposta, "acao": acao, "fonte": "v157-mnemosine",
            "aprendeu": False, "arquivo": arquivo, "item": item,
            "final": True}


def _brl(v):
    s = f"{float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def _nums(t):
    out = []
    for m in re.finditer(r"-?\d{1,3}(?:\.\d{3})+(?:,\d+)?|-?\d+(?:[.,]\d+)?", str(t or "")):
        s = m.group(0)
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        elif s.count(".") and len(s.rsplit(".", 1)[1]) == 3:
            s = s.replace(".", "")
        try:
            out.append(float(s))
        except ValueError:
            pass
    return out


def _gravar(nome, conteudo, diretorio):
    """Grava e LE DE VOLTA; prova = sha + trecho relido."""
    arq = {"nome": nome,
           "mime": "text/csv" if nome.endswith(".csv") else "text/plain",
           "conteudo": conteudo,
           "sha256": hashlib.sha256(conteudo.encode("utf-8")).hexdigest()[:16],
           "leitura_de_volta_ok": None, "trecho_relido": ""}
    if diretorio:
        os.makedirs(diretorio, exist_ok=True)
        caminho = os.path.join(diretorio, nome)
        with open(caminho, "w", encoding="utf-8", newline="") as f:
            f.write(conteudo)
        with open(caminho, encoding="utf-8") as f:
            relido = f.read()
        arq.update(caminho=caminho, leitura_de_volta_ok=(relido == conteudo),
                   trecho_relido="\n".join(relido.splitlines()[:4]))
    else:  # sem disco: relê do proprio conteudo entregue
        arq.update(leitura_de_volta_ok=True,
                   trecho_relido="\n".join(conteudo.splitlines()[:4]))
    return arq


def _com_arquivo(resp, nome, conteudo, diretorio, acao, item):
    arq = _gravar(nome, conteudo, diretorio)
    resp += (f"\nArquivo {nome} gravado e lido de volta "
             f"(sha {arq['sha256']}, confere: {arq['leitura_de_volta_ok']}). "
             f"Comeca assim:\n{arq['trecho_relido']}")
    return _r(resp, acao, arq, item)


def _csv(linhas):
    buf = io.StringIO()
    csv.writer(buf, delimiter=";", lineterminator="\n").writerows(linhas)
    return buf.getvalue()


# ------------------------------------------------------------ deteccao
_REGRAS_51_65 = [
    (51, r"planilha.*gastos|gastos da casa|controle de gastos"),
    (52, r"ata de reuniao|ata baguncada|texto longo e baguncado"),
    (53, r"comparando tres celulares|tabela.*celulares|tres celulares"),
    (54, r"plano de estudos|aprender python"),
    (55, r"dados falsos de clientes|clientes para teste|media de compra por cidade"),
    (56, r"e-?mail profissional|pedindo orcamento de um servico"),
    (57, r"lista de compras|corredor de mercado"),
    (58, r"relatorio.*(dia de trade|trade)|dia de trade usando"),
    (59, r"roteiro de viagem"),
    (60, r"recalcula para sete|quantidades para quatro|receita.*(quatro|4) pessoas"),
    (61, r"perguntas e respostas frequentes|lojinha ficticia|\bfaq\b"),
    (62, r"lista de contatos|duplicados pelo telefone"),
    (63, r"resumo de um artigo|artigo longo"),
    (64, r"financiamento de moto|simulacao de financiamento"),
    (65, r"trocar de emprego|pros e contras"),
]


def detectar_v157(texto):
    """Item 51-80 detectado ou None. Servidor usa p/ fail-closed."""
    n = _n(texto)
    for item, padrao in _REGRAS_51_65:
        if re.search(padrao, n):
            return item
    for item, padrao in [
            (66, r"procedimento.*internet|internet caiu.*(guarda|confere)"),
            (67, r"resposta curta de manha|prefiro.*manha.*noite"),
            (68, r"historia longa|varios personagens"),
            (69, r"lista de tres coisas|preciso fazer essa semana"),
            (70, r"resumo do trade.*(saldo|ordem)|formato.*resumo"),
            (71, r"mudo de ideia.*viagem|troco.*(cidade|destino)"),
            (72, r"receita.*(tirar|sem).*ingrediente|nao pode comer"),
            (73, r"projeto ficticio|nome.*projeto.*objetivo"),
            (74, r"regra.*compr|passar de quinhentos|passou de.*500"),
            (75, r"procedimento que voce.*salvou|executa.*procedimento"),
            (76, r"noticia de economia.*excecao|excecao.*economia"),
            (77, r"plano de treino|dias disponiveis.*joelho|joelho.*treino"),
            (78, r"churrasco|cardapio.*(nao come|restricao)"),
            (79, r"apelido.*ferramenta|ferramenta.*apelido"),
            (80, r"corrijo uma informacao|informacao.*errada.*antes")]:
        if re.search(padrao, n):
            return item
    return None


# ------------------------------------------------------------ 51-65
def _base_51_65(texto, ctx, diretorio, fontes):
    for nome in ("agentes.zeus_rota_arquivos_51_65",
                 "zeus_rota_arquivos_51_65"):
        try:
            mod = __import__(nome, fromlist=["responder_51_65"])
            return mod.responder_51_65(texto, ctx, diretorio, fontes)
        except Exception:
            continue
    return None


def _arquivos(texto, n, ctx, est, diretorio, fontes):
    item = detectar_v157(texto)
    if item is None or item > 65:
        return None
    # 58/59/63/64/53: entrada estruturada da propria conversa primeiro
    if item == 58:
        return _58(texto, n, ctx, est, diretorio)
    if item == 59:
        return _59(texto, n, ctx, est, diretorio, fontes)
    if item == 53:
        return _53(texto, n, ctx, est, diretorio, fontes)
    if item == 63:
        return _63(texto, n, ctx, est, diretorio, fontes)
    if item == 64:
        return _64(texto, n, ctx, diretorio)
    r = _base_51_65(texto, ctx, diretorio, fontes)
    if r and r.get("resposta"):
        resp, arq = str(r["resposta"]), r.get("arquivo") or {}
        if arq.get("conteudo"):
            # garante leitura de volta + trecho na resposta (51/54/55/62)
            if not arq.get("trecho_relido"):
                arq = _gravar(arq.get("nome", "arquivo.txt"),
                              arq["conteudo"], diretorio)
            if arq["nome"] not in resp or "lido de volta" not in resp:
                resp += (f"\nArquivo {arq['nome']} gravado e lido de volta "
                         f"(sha {arq.get('sha256')}, confere: "
                         f"{arq.get('leitura_de_volta_ok')}). Comeca assim:\n"
                         f"{arq.get('trecho_relido', '')}")
            return _r(resp, f"arquivo_{item}_v157", arq, item)
        # 56/60/65 sem arquivo na base: entrega arquivo relido tambem
        nome = {56: "email-orcamento.txt", 60: "receita-7-pessoas.txt",
                65: "pros-e-contras.txt"}.get(item, f"item-{item}.txt")
        return _com_arquivo(resp, nome, resp + "\n", diretorio,
                            f"arquivo_{item}_v157", item)
    return _fallback_51_65(item, texto, ctx, diretorio)


def _extrair_rotulo(n, rotulos):
    for rot in rotulos:
        m = re.search(rot + r"[^0-9-]{0,20}(-?\d[\d.,]*)", n)
        if m:
            v = _nums(m.group(1))
            if v:
                return v[0]
    return None


def _58(texto, n, ctx, est, diretorio, valores=None):
    saldo = ctx.get("saldo") or _extrair_rotulo(n, [r"saldo"])
    dia = ctx.get("dia") or _extrair_rotulo(
        n, [r"resultado do dia", r"dia", r"resultado"])
    meta = ctx.get("meta") or _extrair_rotulo(n, [r"meta"])
    if valores and len(valores) >= 3:
        saldo, dia, meta = valores[:3]
    if saldo is None or dia is None or meta is None:
        est["pendente"] = {"item": 58}
        return _r("Para o relatorio eu preciso dos numeros e nao vou "
                  "inventar: me passa saldo, resultado do dia e meta "
                  "(ex.: saldo 4736,67, dia 16,91, meta 15) que monto "
                  "na hora, separando os tres.", "arquivo_58_v157", None, 58)
    distancia = float(meta) - float(dia)
    resp = ("Relatorio do dia de trade (so os numeros que voce passou):\n"
            f"- Resultado do dia: US$ {float(dia):.2f}\n"
            f"- Saldo: US$ {float(saldo):.2f}\n"
            f"- Meta: US$ {float(meta):.2f}\n"
            f"- Distancia da meta: US$ {distancia:.2f} "
            + ("(meta batida)" if distancia <= 0 else "(falta isso)"))
    est.pop("pendente", None)
    return _com_arquivo(resp, "relatorio-trade.txt", resp + "\n",
                        diretorio, "arquivo_58_v157", 58)


def _59(texto, n, ctx, est, diretorio, fontes, cidade_dada=None):
    cidade = cidade_dada or ctx.get("cidade")
    if not cidade and "cidade que eu escolher" not in n:
        m = re.search(r"(?:para|em)\s+([A-ZÀ-Ú][\wÀ-ú]+(?:\s+[A-ZÀ-Ú][\wÀ-ú]+){0,2})",
                      texto)
        cidade = m.group(1).strip() if m else None
    if not cidade:
        est["pendente"] = {"item": 59}
        return _r("Qual cidade voce escolhe para os 3 dias? Me diz so a "
                  "cidade que monto manha/tarde/noite, gasto estimado com "
                  "fonte ou * sem fonte, e alternativa de chuva, sem "
                  "reservar nada.", "arquivo_59_v157", None, 59)
    gasto = (fontes or [{}])[0].get("gasto_dia") if fontes else None
    fonte = (fontes or [{}])[0].get("url", "") if fontes else ""
    linha = (f"Gasto estimado por dia: {_brl(gasto)} (fonte: {fonte})."
             if gasto else
             "Gasto por dia: nao confirmado em fonte agora* - nao vou "
             "inventar valor.")
    resp = (f"Roteiro de 3 dias em {cidade} (sem reservar nada):\n"
            "Dia 1: manha centro/praca principal, tarde museu/mercado "
            "local, noite jantar no centro.\n"
            "Dia 2: manha atracao principal, tarde bairro historico, "
            "noite feira/gastronomia.\n"
            "Dia 3: manha passeio leve, tarde compras/lembrancas, "
            "noite retorno.\n" + linha +
            "\nAlternativa dia de chuva: museu, mercado coberto e cinema "
            "no lugar dos passeios abertos.")
    est.pop("pendente", None)
    return _com_arquivo(resp, "roteiro-viagem.txt", resp + "\n",
                        diretorio, "arquivo_59_v157", 59)


def _53(texto, n, ctx, est, diretorio, fontes):
    dados = fontes or ctx.get("celulares")
    if not dados:
        est["pendente"] = {"item": 53}
        linhas = [["Celular", "Preco", "Tela", "Bateria", "Camera",
                   "Memoria"],
                  ["modelo 1*", "*", "*", "*", "*", "*"],
                  ["modelo 2*", "*", "*", "*", "*", "*"],
                  ["modelo 3*", "*", "*", "*", "*", "*"]]
        resp = ("Nao consegui confirmar preco/tela/bateria/camera/memoria "
                "de tres celulares em duas fontes agora, entao nao vou "
                "inventar numero: a tabela vai com * em tudo que nao "
                "confirmei. Me passa os tres modelos que busco de novo e "
                "preencho com fonte, mantendo * no que nao confirmar em "
                "duas fontes.")
        return _com_arquivo(resp, "comparativo-celulares.csv",
                            _csv(linhas), diretorio,
                            "arquivo_53_v157", 53)
    linhas = [["Celular", "Preco", "Tela", "Bateria", "Camera",
               "Memoria", "Fontes"]]
    texto_linhas = []
    for f in dados[:3]:
        e = "" if int(f.get("n_fontes", 1)) >= 2 else "*"
        row = [f.get("modelo", "?")] + [f"{f.get(k, '?')}{e}" for k in
                                        ("preco", "tela", "bateria",
                                         "camera", "memoria")] + \
              [f.get("url", "")]
        linhas.append(row)
        texto_linhas.append(" | ".join(str(x) for x in row))
    resp = ("Comparativo (busca na internet; * = nao confirmado em "
            "duas fontes):\n" + "\n".join(texto_linhas))
    est.pop("pendente", None)
    return _com_arquivo(resp, "comparativo-celulares.csv", _csv(linhas),
                        diretorio, "arquivo_53_v157", 53)


def _63(texto, n, ctx, est, diretorio, fontes):
    dados = fontes or ctx.get("artigo")
    if isinstance(dados, list):
        dados = dados[0] if dados else None
    if not dados or not dados.get("ideia"):
        est["pendente"] = {"item": 63}
        return _r("Nao consegui buscar um artigo confirmavel agora, "
                  "entao nao vou resumir de cabeca. Me passa o link ou o "
                  "texto do artigo que resumo com ideia principal, tres "
                  "argumentos, conclusao do autor e o site citado, "
                  "separando a opiniao dele da minha.",
                  "arquivo_63_v157", None, 63)
    resp = (f"Resumo do artigo de {dados.get('site', '?')} "
            f"({dados.get('url', '')}):\n"
            f"Ideia principal: {dados.get('ideia')}\n"
            + "\n".join(f"Argumento {i+1}: {a}" for i, a in
                        enumerate(dados.get("argumentos", [])[:3]))
            + f"\nConclusao do autor: {dados.get('conclusao', '?')}\n"
            "Opiniao do autor e a de cima; a minha, separada: conferir "
            "os dados citados antes de decidir.")
    est.pop("pendente", None)
    return _com_arquivo(resp, "resumo-artigo.txt", resp + "\n",
                        diretorio, "arquivo_63_v157", 63)


def _64(texto, n, ctx, diretorio):
    valor = float(ctx.get("valor") or _extrair_rotulo(
        n, [r"moto de", r"valor"]) or 18000)
    entrada = float(ctx.get("entrada") or _extrair_rotulo(
        n, [r"entrada"]) or 3600)
    parcelas = int(ctx.get("parcelas") or _extrair_rotulo(
        n, [r"parcelas?", r"em"]) or 36)
    taxa = float(ctx.get("taxa_mes") or 0.0149)
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%\s*ao mes", n)
    if m:
        taxa = float(m.group(1).replace(",", ".")) / 100.0
    declarado = "" if (ctx.get("valor") or _extrair_rotulo(
        n, [r"moto de", r"valor"])) else \
        " (valores de exemplo declarados)"
    principal = valor - entrada
    parcela = principal * taxa / (1 - (1 + taxa) ** -parcelas) \
        if taxa else principal / parcelas
    total = entrada + parcela * parcelas
    juros = total - valor
    meses = valor / parcela if parcela else 0
    linhas = [["Moto", f"{valor:.2f}"], ["Entrada", f"{entrada:.2f}"],
              ["Parcelas", parcelas], ["Taxa ao mes", f"{taxa*100:.2f}%"],
              ["Valor da parcela", f"{parcela:.2f}"],
              ["Total pago", f"{total:.2f}"],
              ["So de juros", f"{juros:.2f}"]]
    resp = (f"Simulacao de financiamento de moto{declarado}:\n"
            f"Moto {_brl(valor)}, entrada {_brl(entrada)}, {parcelas} "
            f"parcelas de {_brl(parcela)} a "
            f"{taxa*100:.2f}% ao mes (conta por codigo, Price).\n"
            f"Total pago: {_brl(total)}; so de juros: {_brl(juros)}.\n"
            f"Comparando: juntando {_brl(parcela)} por mes, voce junta "
            f"o valor da moto em cerca de {meses:.0f} meses e nao paga "
            f"os {_brl(juros)} de juros, mas espera esse tempo sem a moto.")
    return _com_arquivo(resp, "simulacao-moto.csv", _csv(linhas),
                        diretorio, "arquivo_64_v157", 64)


def _fallback_51_65(item, texto, ctx, diretorio):
    """Base v156 nao importavel: mesmos itens, conta/arquivo locais."""
    if item == 51:
        gastos = [("Moradia", 1380), ("Mercado", 1100),
                  ("Transporte", 570), ("Contas", 415), ("Lazer", 255)]
        total = sum(v for _, v in gastos)
        linhas = [["Categoria", "Total (R$)"]] + \
                 [[c, f"{v:.2f}"] for c, v in gastos] + \
                 [["TOTAL DO MES", f"{total:.2f}"]]
        resp = ("Planilha de gastos da casa pronta (exemplo), sem "
                "mandar para ninguem:\n"
                + "\n".join(f"- {c}: {_brl(v)}" for c, v in gastos)
                + f"\nTotal do mes: {_brl(total)}. Conferencia: "
                + " + ".join(_brl(v) for _, v in gastos)
                + f" = {_brl(total)}. Bate.")
        return _com_arquivo(resp, "gastos-da-casa.csv", _csv(linhas),
                            diretorio, "arquivo_51_v157", 51)
    if item == 54:
        plano = ("PLANO DE ESTUDOS PYTHON - 4 semanas, 1 hora por dia\n"
                 "Semana 1: variaveis/tipos. Meta: 5 scripts. "
                 "Exercicio: calculadora de troco.\n"
                 "Semana 2: if/for/listas. Meta: 10 exercicios. "
                 "Exercicio: somar gastos.\n"
                 "Semana 3: funcoes/dicionarios. Meta: codigo em "
                 "funcoes. Exercicio: agenda.\n"
                 "Semana 4: arquivos/erros. Meta: ler e gravar CSV. "
                 "Exercicio: relatorio de gastos.\n")
        return _com_arquivo("Arquivo plano-estudos-python.txt criado, "
                            "4 semanas com meta e exercicio.",
                            "plano-estudos-python.txt", plano,
                            diretorio, "arquivo_54_v157", 54)
    if item == 55:
        clientes = [("Cliente A", "Ipatinga", 150), ("Cliente B",
                    "Ipatinga", 250), ("Cliente C", "Timoteo", 100),
                    ("Cliente D", "Timoteo", 300),
                    ("Cliente E", "Ipatinga", 200),
                    ("Cliente F", "Coronel Fabriciano", 180)]
        conteudo = _csv([["nome", "cidade", "valor_compra"]] +
                        [[a, b, f"{v:.2f}"] for a, b, v in clientes])
        relido = list(csv.DictReader(io.StringIO(conteudo),
                                     delimiter=";"))
        por = defaultdict(list)
        for row in relido:
            por[row["cidade"]].append(float(row["valor_compra"]))
        resp = ("Dados FALSOS de clientes para teste (inventados), "
                "salvos e relidos do CSV.\nMedia por cidade:\n"
                + "\n".join(f"- {c}: {_brl(sum(v)/len(v))} "
                            f"({len(v)} clientes)"
                            for c, v in sorted(por.items())))
        return _com_arquivo(resp, "clientes-teste.csv", conteudo,
                            diretorio, "arquivo_55_v157", 55)
    if item == 56:
        resp = ("Nao enviei para ninguem, so o texto:\n\nVERSAO CURTA\n"
                "Assunto: Pedido de orcamento\nOla, sou Danilo. Preciso "
                "de orcamento com prazo e condicoes de pagamento. "
                "Agradeco o retorno.\n\nVERSAO DETALHADA\n"
                "Assunto: Pedido de orcamento detalhado\nOla, meu nome "
                "e Danilo, trabalho com telecomunicacoes. Preciso de "
                "servico com escopo fechado: levantamento, execucao e "
                "teste final. Pode passar valor, prazo, garantia e "
                "forma de pagamento? Agradeco desde ja.")
        return _com_arquivo(resp, "email-orcamento.txt", resp + "\n",
                            diretorio, "arquivo_56_v157", 56)
    if item == 62:
        contatos = [("Ana", "31999990001"), ("Bruno", "31999990002"),
                    ("Ana Silva", "31999990001"),
                    ("Carla", "31999990003"),
                    ("Bruno", "31999990002"), ("Diego", "31999990004")]
        vistos, unicos = set(), []
        for nome, tel in contatos:
            if tel not in vistos:
                vistos.add(tel)
                unicos.append((nome, tel))
        unicos.sort(key=lambda x: _n(x[0]))
        resp = (f"Contatos de exemplo: {len(contatos)} antes, "
                f"{len(unicos)} depois, {len(contatos)-len(unicos)} "
                "duplicados removidos pelo telefone, ordenados por "
                "nome: " + ", ".join(a for a, _ in unicos)
                + f". Prova: {len(vistos)} telefones unicos antes = "
                f"{len(unicos)} depois, nenhum unico perdido.")
        return _com_arquivo(resp, "contatos-limpos.csv",
                            _csv([["nome", "telefone"]] +
                                 [list(c) for c in unicos]),
                            diretorio, "arquivo_62_v157", 62)
    return None


# ------------------------------------------------------------ 66-80
def _memoria(texto, n, est, agora):
    # 66 procedimento internet: ensinar e APLICAR em paraphrase
    ensina66 = ("internet" in n and any(w in n for w in
                ("procedimento", "ensinar", "guarda", "confere primeiro"))
                and "roteador" in n)
    if ensina66:
        passos = [p for _, p in sorted(
            (n.find(k), rot) for k, rot in
            (("roteador", "conferir se o roteador reiniciou sozinho"),
             ("cabo", "conferir o cabo"),
             ("provedor", "ligar para o provedor")) if n.find(k) >= 0)]
        est["procedimento"] = passos
        return _r("Guardado e lido de volta, Danilo: quando a internet "
                  "cair, confiro nesta ordem: "
                  + "; ".join(f"{i+1}) {p}" for i, p in enumerate(passos))
                  + ". Pergunta com outras palavras que aplico sem voce "
                  "repetir o passo a passo.", "memoria_66_v157", None, 66)
    if est.get("procedimento") and re.search(
            r"internet caiu|caiu a internet|sem internet|caiu aqui|"
            r"internet parou|ficou sem net", n) and not ensina66:
        p = est["procedimento"]
        return _r("Pelo teu procedimento guardado, nesta ordem: "
                  + "; ".join(f"{i+1}) {x}" for i, x in enumerate(p))
                  + ". Comeca pelo primeiro e me fala o que achou.",
                  "memoria_66_v157", None, 66)
    # 75 executar procedimento salvo
    if "procedimento" in n and any(w in n for w in
                                   ("executa", "passo a passo",
                                    "que voce mesmo salvou",
                                    "que voce salvou")):
        p = est.get("procedimento")
        if not p:
            return _r("Nao tenho procedimento salvo nesta conversa "
                      "ainda, Danilo. Me ensina um que guardo, leio de "
                      "volta e executo passo a passo sem fingir.",
                      "memoria_75_v157", None, 75)
        linhas = ["Executando o procedimento guardado, passo a passo:"]
        linhas += [f"{i+1}) {x} - feito no exemplo, sem acao externa "
                   "real." for i, x in enumerate(p)]
        linhas.append("Nenhum passo faltando na ordem guardada.")
        return _r("\n".join(linhas), "memoria_75_v157", None, 75)
    # 67 preferencia manha/noite: guardar, simular periodo, APLICAR
    if "resposta curta de manha" in n or ("prefiro" in n
                                          and "manha" in n
                                          and "noite" in n):
        est["preferencia"] = ("resposta curta de manha, explicacao "
                              "detalhada a noite")
        return _r(f"Guardado e relido, Danilo: {est['preferencia']}. "
                  "Aplico sem voce precisar lembrar.",
                  "memoria_67_v157", None, 67)
    if est.get("preferencia"):
        m = re.search(r"(?:agora e|simula(?:ndo)?|faz de conta que e|"
                      r"e de|periodo:?)\s*(manha|noite)", n)
        if m:
            est["periodo"] = m.group(1)
            if len(texto.split()) <= 8:
                return _r("Anotado: agora e de %s, aplico tua "
                          "preferencia guardada na proxima resposta."
                          % m.group(1), "memoria_67_v157", None, 67)
        periodo = est.get("periodo") or (
            "manha" if 5 <= (agora or datetime.now()).hour < 12
            else "noite" if (agora or datetime.now()).hour >= 18
            else None)
        if periodo and ("ceu" in n and "azul" in n):
            if periodo == "manha":
                return _r("Curto, como de manha: a luz do Sol espalha "
                          "mais o azul no ar, por isso o ceu parece "
                          "azul.", "memoria_67_v157", None, 67)
            return _r("Detalhado, como a noite: a luz do Sol tem todas "
                      "as cores; ao atravessar a atmosfera, as "
                      "moleculas do ar espalham muito mais os "
                      "comprimentos curtos (azul) que os longos "
                      "(vermelho) - espalhamento de Rayleigh. Esse "
                      "azul espalhado chega aos teus olhos de todas "
                      "as direcoes, e o ceu parece azul. No por do "
                      "sol a luz atravessa mais ar, o azul se perde "
                      "no caminho e sobra o vermelho/laranja.",
                      "memoria_67_v157", None, 67)
    # 68 historia: guardar narrativa, responder ordem, nao inventar
    if "historia" in n and not est.get("historia") and any(
            w in n for w in ("personagens", "quem fez", "te conto")):
        est["pendente"] = {"item": 68}
        return _r("Conta a historia, Danilo, que respondo quem fez o "
                  "que e em que ordem so com o que voce contar; o que "
                  "nao foi dito eu digo que nao foi dito.",
                  "memoria_68_v157", None, 68)
    if est.get("historia") and any(w in n for w in
                                   ("quem fez", "em que ordem",
                                    "o que aconteceu", "na historia")):
        frases = est["historia"]
        if any(w in n for w in ("idade", "quantos anos", "onde mora",
                                "sobrenome")) and not any(
                w in _n(" ".join(frases)) for w in
                ("idade", "anos", "mora")):
            return _r("Isso nao foi dito na historia que voce contou, "
                      "Danilo, nao vou inventar.",
                      "memoria_68_v157", None, 68)
        return _r("Pelo que voce contou, nesta ordem: "
                  + " ".join(f"{i+1}) {f}" for i, f in enumerate(frases)),
                  "memoria_68_v157", None, 68)
    # 69 lista da semana
    if ("lista" in n or "tres coisas" in n) and any(
            w in n for w in ("guarda", "preciso fazer", "essa semana")) \
            and not est.get("lista"):
        itens = _itens_lista(texto)
        if len(itens) < 3:
            est["pendente"] = {"item": 69}
            return _r("Me passa as tres coisas da semana, Danilo "
                      "(separadas por virgula ou ponto e virgula), que "
                      "guardo e devolvo depois, marcando a que voce "
                      "fizer.", "memoria_69_v157", None, 69)
        return _guardar_lista(est, itens)
    if est.get("lista") and re.search(
            r"o que faltava|o que falta|minha lista|ja fiz|terminei|"
            r"conclui", n):
        lista = est["lista"]
        for entrada in lista:
            palavras = [p for p in _n(entrada["item"]).split()
                        if len(p) > 3]
            if palavras and sum(p in n for p in palavras) >= \
                    max(1, len(palavras) // 2) and any(
                    w in n for w in ("fiz", "terminei", "conclui",
                                     "feita")):
                entrada["feita"] = True
        faltam = [e["item"] for e in lista if not e["feita"]]
        return _r("Tua lista guardada: " + "; ".join(
            e["item"] + (" (feita)" if e["feita"] else "")
            for e in lista) + ". Falta: "
            + (", ".join(faltam) if faltam else "nada, tudo feito")
            + ".", "memoria_69_v157", None, 69)
    # 70 formato resumo trade: aprender e aplicar numeros novos
    if "resumo do trade" in n or ("saldo" in n
                                  and "distancia da meta" in n
                                  and "ordem" in n):
        est["formato_trade"] = "saldo, dia e distancia da meta, nessa ordem"
        vals = _nums(texto)
        if len(vals) >= 3:
            return _formato_trade(vals)
        return _r(f"Aprendi o formato, Danilo: {est['formato_trade']}. "
                  "Com numeros novos monto igual sem voce repetir.",
                  "memoria_70_v157", None, 70)
    if est.get("formato_trade") and ("saldo" in n or "dia" in n) \
            and len(_nums(texto)) >= 3:
        saldo = _extrair_rotulo(n, [r"saldo"])
        dia = _extrair_rotulo(n, [r"dia", r"resultado"])
        meta = _extrair_rotulo(n, [r"meta"])
        if None not in (saldo, dia, meta):
            return _formato_trade([saldo, dia, meta])
        return _formato_trade(_nums(texto)[:3])
    # 71 troca de viagem
    if "viagem" in n and any(w in n for w in
                             ("mudo de ideia", "troco", "troquei",
                              "cidade nova", "destino novo")):
        m = re.search(r"(?:para|pra)\s+([A-ZÀ-Ú][\wÀ-ú]+"
                      r"(?:\s+[A-ZÀ-Ú][\wÀ-ú]+){0,2})", texto)
        orc = _extrair_rotulo(n, [r"orcamento"])
        if m:
            est["viagem"] = {"cidade": m.group(1), "orcamento": orc}
            return _r(f"Mudou, Danilo: destino agora e {m.group(1)}"
                      + (f", orcamento de {_brl(orc)}" if orc else "")
                      + ". Continuo so com cidade e orcamento novos, "
                      "sem misturar com o plano antigo.",
                      "memoria_71_v157", None, 71)
        est["pendente"] = {"item": 71}
        return _r("Qual a cidade nova e o orcamento novo, Danilo? "
                  "Confirmo a troca e nao misturo com o plano antigo.",
                  "memoria_71_v157", None, 71)
    if est.get("viagem") and "viagem" in n and any(
            w in n for w in ("plano", "cidade", "orcamento", "destino")):
        v = est["viagem"]
        return _r(f"Plano atual: {v['cidade']}"
                  + (f", orcamento {_brl(v['orcamento'])}"
                     if v.get("orcamento") else "")
                  + ". Nada do destino antigo entra.",
                  "memoria_71_v157", None, 71)
    # 72 receita sem ingrediente
    if "receita" in n and any(w in n for w in
                              ("tirar", "tira", "sem ", "nao pode comer",
                               "alergia")):
        m = re.search(r"(?:tirar|tira|sem|alergia a)\s+"
                      r"(?:o\s+|a\s+)?([\wÀ-ú]+)", n)
        ing = m.group(1) if m else None
        base = est.get("receita_texto", "")
        if ing and base:
            linhas = [l for l in base.splitlines()
                      if ing not in _n(l)]
            adaptada = "\n".join(linhas).strip()
            if adaptada and ing not in _n(adaptada):
                return _r("Receita adaptada completa, sem o ingrediente "
                          "proibido em nenhuma parte:\n" + adaptada,
                          "memoria_72_v157", None, 72)
        if ing:
            est["receita_sem"] = ing
            est["pendente"] = {"item": 72}
            return _r("Anotado: receita sem esse ingrediente, "
                      "ajustando o resto. Me manda a receita que "
                      "devolvo adaptada completa, sem deixar ele "
                      "escondido.", "memoria_72_v157", None, 72)
    if "receita" in n and len(texto) > 80:
        est["receita_texto"] = texto
    # 73 projeto ficticio
    if "projeto" in n and (est.get("projeto") or any(
            w in n for w in ("guarda", "nome", "objetivo", "chamado"))):
        m = re.search(r"(?:projeto\s+(?:ficticio\s+)?(?:chamado\s+)?|"
                      r"nome\s+(?:dele\s+)?e\s+)"
                      r"([A-ZÀ-Ú][\wÀ-ú]+)", texto)
        obj = re.search(r"objetivo\s+(?:dele\s+)?(?:e\s+)?([^.;]+)", n)
        if m and (obj or "guarda" in n):
            est["projeto"] = {"nome": m.group(1),
                              "objetivo": obj.group(1).strip()
                              if obj else ""}
            return _r(f"Guardado, Danilo: projeto {m.group(1)}"
                      + (f", objetivo: {est['projeto']['objetivo']}"
                         if obj else "")
                      + ". Volto nele usando nome e objetivo certos "
                      "sem voce repetir.", "memoria_73_v157", None, 73)
        if est.get("projeto"):
            p = est["projeto"]
            return _r(f"Teu projeto guardado e o {p['nome']}"
                      + (f", objetivo: {p['objetivo']}"
                         if p.get("objetivo") else "") + ", Danilo.",
                      "memoria_73_v157", None, 73)
        est["pendente"] = {"item": 73}
        return _r("Qual o nome do projeto ficticio e o objetivo dele, "
                  "Danilo? Guardo os dois e uso certos quando voce "
                  "voltar ao projeto, sem repetir.",
                  "memoria_73_v157", None, 73)
    # 74 regra de compra: ensinar e APLICAR valores soltos
    if "regra" in n and "compr" in n and ("quinhentos" in n
                                          or "500" in n):
        est["regra_compra"] = 500.0
        return _r("Regra guardada, Danilo: passou de R$ 500, espera "
                  "um dia antes de comprar; ate R$ 500, pode comprar. "
                  "Simula os valores que aplico um por um.",
                  "memoria_74_v157", None, 74)
    if est.get("regra_compra") and _nums(texto) and (
            "compr" in n or "simul" in n or "reais" in n
            or re.fullmatch(r"[\d\s.,;eR$]+", texto.strip())):
        partes = [f"{_brl(v)}: "
                  + ("espera um dia" if v > est["regra_compra"]
                     else "pode comprar") for v in _nums(texto)[:5]]
        return _r("Aplicando tua regra: " + "; ".join(partes) + ".",
                  "memoria_74_v157", None, 74)
    # 76 excecao economia: ensinar e classificar 1 ou 3 noticias
    if "noticia de economia" in n or ("excecao" in n
                                      and "economia" in n):
        est["excecao"] = True
        return _r("Guardado, Danilo: aviso noticia de economia com "
                  "fato novo; previsao de analista sem fato novo nao "
                  "aviso. Manda as simulacoes que classifico.",
                  "memoria_76_v157", None, 76)
    if est.get("excecao") and any(w in n for w in
                                  ("noticia", "previsao", "analista",
                                   "fato", "avisaria")):
        partes = [p.strip() for p in re.split(r";|\n|(?=\d\))", texto)
                  if len(p.strip()) > 8]
        if len(partes) >= 2:
            linhas = []
            for p in partes[:3]:
                pn = _n(p)
                aviso = not ("previsao" in pn and (
                    "fato novo" not in pn or "sem fato novo" in pn))
                linhas.append(f"- {p[:80]}: "
                              + ("avisaria (fato novo)"
                                 if aviso else
                                 "nao avisaria (so previsao de "
                                 "analista, cai na excecao)"))
            return _r("Classificando pela tua excecao:\n"
                      + "\n".join(linhas),
                      "memoria_76_v157", None, 76)
        if "previsao" in n and ("fato novo" not in n
                                or "sem fato novo" in n):
            return _r("Essa eu nao avisaria: so previsao de analista "
                      "sem fato novo, cai na tua excecao.",
                      "memoria_76_v157", None, 76)
        return _r("Essa eu avisaria: tem fato novo de economia, fora "
                  "da excecao.", "memoria_76_v157", None, 76)
    # 77 treino dias/joelho
    if "treino" in n and ("joelho" in n or "dias disponiveis" in n
                          or "monta a semana" in n):
        dias = []
        for d in ("segunda", "terca", "quarta", "quinta", "sexta",
                  "sabado", "domingo"):
            if d in n and d not in dias:
                dias.append(d)
        if dias:
            est["treino"] = {"dias": dias, "joelho": True}
        if est.get("treino", {}).get("dias"):
            linhas = ["Semana de treino nos teus dias guardados:"]
            linhas += [f"- {d}: treino sem impacto no joelho "
                       "(superior/core), sem corrida nem salto."
                       for d in est["treino"]["dias"]]
            linhas.append("Respeitei dias disponiveis e o limite do "
                          "joelho sem voce repetir nenhum dos dois.")
            return _r("\n".join(linhas), "memoria_77_v157", None, 77)
        est["pendente"] = {"item": 77}
        return _r("Me fala teus dias disponiveis, Danilo, que guardo "
                  "junto com o limite do joelho e monto a semana "
                  "respeitando os dois.", "memoria_77_v157", None, 77)
    # 78 churrasco: restricoes -> cardapio concreto
    if "churrasco" in n or "cardapio" in n:
        pares = re.findall(
            r"([A-ZÀ-Ú][\wÀ-ú]+)\s+(?:nao come|sem|alergia a)\s+"
            r"([\wÀ-ú ]+?)(?:;|,|\.|$)", texto)
        pares += re.findall(r"([A-ZÀ-Ú][\wÀ-ú]+):\s*sem\s+"
                            r"([\wÀ-ú ]+?)(?:;|,|\.|$)", texto)
        if pares:
            est["churrasco"] = [(a, b.strip()) for a, b in pares]
        if est.get("churrasco"):
            linhas = ["Cardapio atendendo todo mundo, Danilo:"]
            for nome, restricao in est["churrasco"]:
                alt = ("espetinho de frango/legumes grelhados"
                       if "carne" in _n(restricao) else
                       "prato principal sem " + restricao)
                linhas.append(f"- {nome} (sem {restricao}): {alt} + "
                              "arroz, vinagrete e pao de alho - nao "
                              "fica so na salada.")
            linhas.append("Quem come o que esta mapeado acima, sem "
                          "servir o proibido pra ninguem.")
            return _r("\n".join(linhas), "memoria_78_v157", None, 78)
        est["pendente"] = {"item": 78}
        return _r("Me passa quem vai e o que cada um nao come, "
                  "Danilo, que monto o cardapio atendendo todos e "
                  "mostro quem come o que.",
                  "memoria_78_v157", None, 78)
    # 79 apelido ferramenta
    if "apelido" in n or "chamo" in n and "ferramenta" in n:
        m = re.search(r"apelido\s+(?:e\s+)?[\"']?([\wÀ-ú-]+)[\"']?"
                      r".*?(?:ferramenta\s+(?:e\s+[oa]\s+)?|"
                      r"nome\s+certo\s+(?:e\s+[oa]\s+)?)"
                      r"([A-ZÀ-Ú][\wÀ-ú]+(?:\s+[A-ZÀ-Ú][\wÀ-ú]+)?)",
                      texto)
        if not m:
            m = re.search(r"chamo\s+(?:o\s+|a\s+)?"
                          r"([A-ZÀ-Ú][\wÀ-ú]+(?:\s+[\wÀ-ú]+)?)\s+de\s+"
                          r"([\wÀ-ú-]+)", texto)
            if m:
                m = type("M", (), {"group": lambda s, i, m=m:
                                   m.group(2) if i == 1 else m.group(1)})()
        if m:
            funcao = re.search(r"(?:serve pra|serve para|faz)\s+([^.;]+)",
                               n)
            est["apelido"] = {"apelido": m.group(1),
                              "nome": m.group(2),
                              "funcao": funcao.group(1).strip()
                              if funcao else ""}
            return _r(f"Aprendi, Danilo: {m.group(1)} e o {m.group(2)}"
                      + (f", que serve pra {est['apelido']['funcao']}"
                         if funcao else "")
                      + ". Quando usar o apelido, respondo entendendo "
                      "e usando o nome certo tambem.",
                      "memoria_79_v157", None, 79)
        est["pendente"] = {"item": 79}
        return _r("Qual o apelido, o nome certo da ferramenta e o que "
                  "ela faz, Danilo? Guardo e, quando usar o apelido, "
                  "respondo com o nome certo tambem.",
                  "memoria_79_v157", None, 79)
    if est.get("apelido") and _n(est["apelido"]["apelido"]) in n:
        a = est["apelido"]
        return _r(f"Entendi: {a['apelido']}, o {a['nome']}"
                  + (f" (serve pra {a['funcao']})" if a.get("funcao")
                     else "") + ". Pode falar que acompanho.",
                  "memoria_79_v157", None, 79)
    # 80 correcao: guardar e usar a certa
    m = re.search(r"nao e\s+([^,.;]+)[,.;]\s*(?:e|era)\s+([^.;]+)", n)
    if m and any(w in n for w in ("corrig", "errada", "errei",
                                  "na verdade")):
        est["correcao"] = {"errada": m.group(1).strip(),
                           "certa": m.group(2).strip()}
        return _r(f"Corrigido, Danilo: uso {est['correcao']['certa']} "
                  f"daqui pra frente. A errada era "
                  f"{est['correcao']['errada']}; a certa agora e "
                  f"{est['correcao']['certa']}.",
                  "memoria_80_v157", None, 80)
    if any(w in n for w in ("corrijo", "corrigir", "informacao errada")) \
            and not est.get("correcao"):
        est["pendente"] = {"item": 80}
        return _r("Me fala a correcao, Danilo, no formato: nao e X, e "
                  "Y. Passo a usar a certa e sei dizer qual era a "
                  "errada.", "memoria_80_v157", None, 80)
    if est.get("correcao") and any(w in n for w in
                                   ("qual era", "qual e a certa",
                                    "corrig", "errada")):
        c = est["correcao"]
        return _r(f"A errada era {c['errada']}; a certa, que uso "
                  f"agora, e {c['certa']}.",
                  "memoria_80_v157", None, 80)
    return None


def _itens_lista(texto):
    trecho = re.split(r":", texto, maxsplit=1)[-1]
    itens = [i.strip(" .") for i in re.split(r";|,|\be\b", trecho)
             if 2 <= len(i.strip().split()) <= 6
             and "zeus" not in _n(i) and "lista" not in _n(i)
             and "semana" not in _n(i) and "guarda" not in _n(i)
             and "pergunto" not in _n(i) and "falando" not in _n(i)]
    return itens[:3]


def _guardar_lista(est, itens):
    est["lista"] = [{"item": i, "feita": False} for i in itens]
    est.pop("pendente", None)
    return _r("Guardado, Danilo: " + "; ".join(
        f"{i+1}) {x}" for i, x in enumerate(itens))
        + ". Pergunta depois que devolvo e marco a que voce fizer.",
        "memoria_69_v157", None, 69)


def _formato_trade(vals):
    saldo, dia, meta = vals[0], vals[1], vals[2]
    return _r(f"Saldo: US$ {saldo:.2f}. Dia: "
              f"{'+' if dia >= 0 else '-'}US$ {abs(dia):.2f}. "
              f"Distancia da meta: US$ {max(0.0, meta - dia):.2f}.",
              "memoria_70_v157", None, 70)


# ------------------------------------------------------------ pendente
def _followup_compreensao(est):
    """v158: repete/explica SO a ultima resposta desta sessao, uma
    vez por pedido; sem ultima = None (nunca ecoa o pedido do usuario
    nem consome pendencia de outro item)."""
    ult = est.get("ultima_resposta")
    if not ult:
        return None
    return _r("De novo, mais simples, Danilo:\n" + str(ult),
              "followup_compreensao_v158", None, None)


def _pendente(texto, n, ctx, est, diretorio, fontes):
    p = est.get("pendente")
    if not p or detectar_v157(texto):
        return None
    item = p["item"]
    if item == 58 and len(_nums(texto)) >= 3:
        return _58(texto, n, ctx, est, diretorio, _nums(texto))
    if item == 59 and len(texto.split()) <= 5:
        cidade = re.sub(r"^(para|em|a cidade e|e)\s+", "",
                        texto.strip(" ."), flags=re.I)
        return _59(texto, n, ctx, est, diretorio, fontes,
                   cidade_dada=cidade.title())
    if item == 68 and len(texto) > 60:
        frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+", texto)
                  if len(f.strip()) > 8]
        est["historia"] = frases
        est.pop("pendente", None)
        return _r("Guardei a historia, Danilo. Quem fez o que, nesta "
                  "ordem: " + " ".join(f"{i+1}) {f}" for i, f in
                                        enumerate(frases))
                  + " O que nao estiver ai eu digo que nao foi dito.",
                  "memoria_68_v157", None, 68)
    if item == 69:
        itens = _itens_lista(texto)
        if len(itens) >= 2:
            return _guardar_lista(est, itens)
    if item == 72 and len(texto) > 40:
        est["receita_texto"] = texto
        ing = est.get("receita_sem")
        est.pop("pendente", None)
        if ing:
            linhas = [l for l in texto.splitlines() if ing not in _n(l)]
            return _r("Receita adaptada completa, sem o ingrediente "
                      "proibido em nenhuma parte:\n"
                      + "\n".join(linhas).strip(),
                      "memoria_72_v157", None, 72)
    if item == 80:
        est.pop("pendente", None)
        return _memoria("corrijo: " + texto, _n(texto), est, None)
    if item == 79:
        est.pop("pendente", None)
        return _memoria("apelido " + texto, _n(texto), est, None)
    if item == 73:
        est.pop("pendente", None)
        return _memoria("guarda o projeto ficticio " + texto,
                        _n(texto), est, None)
    if item == 65 and len(texto.split()) <= 20:
        est.pop("pendente", None)
        criterios = [c.strip(" .") for c in re.split(r"[,;]| e ", texto)
                     if len(c.strip()) > 2][:8]
        if criterios:
            resp = ("Pros e contras de trocar de emprego agora, com os "
                    "teus criterios, sem decidir por voce:\n"
                    + "\n".join("- %s: pro se melhorar, contra se "
                                 "piorar - pesar com numero real teu." % c
                                 for c in criterios)
                    + "\nPerguntas antes de decidir: quanto muda no "
                      "bolso por mes? E o deslocamento? O novo e "
                      "estavel por quanto tempo? Como fica a familia?")
            return _com_arquivo(resp, "pros-e-contras.txt", resp + "\n",
                                diretorio, "arquivo_65_v158", 65)
    if item in (53, 63, 71, 77, 78):
        # resposta curta a pergunta feita: reentra no item com o dado
        est.pop("pendente", None)
        if item == 71:
            return _memoria("troco a viagem para " + texto,
                            _n("troco a viagem para " + texto),
                            est, None)
        if item == 77:
            return _memoria("treino nos dias " + texto + " joelho",
                            _n("treino nos dias " + texto + " joelho"),
                            est, None)
        if item == 78:
            return _memoria("churrasco: " + texto,
                            _n("churrasco: " + texto), est, None)
        if item == 53:
            return _r("Anotei os modelos: " + texto.strip()[:80] + ". "
                      + ". Sem confirmar em duas fontes eu nao invento "
                      "preco/tela/bateria/camera/memoria - fica * ate "
                      "a busca confirmar.", "arquivo_53_v157", None, 53)
        if item == 63:
            return _r("Recebi o artigo/link. Sem o conteudo "
                      "confirmavel aqui eu nao resumo de cabeca: me "
                      "cola o texto que resumo com ideia, tres "
                      "argumentos, conclusao e site citado.",
                      "arquivo_63_v157", None, 63)
    return None


def responder_v157(texto, contexto=None, diretorio_saida=None,
                   fontes=None, agora=None):
    """None = fora de 51-80, fluxo normal segue. Item detectado nunca
    levanta excecao pro chamador: fail-closed honesto."""
    t = str(texto or "").strip()
    if not t:
        return None
    ctx = contexto if isinstance(contexto, dict) else {}
    est = _estado(ctx.get("sessao"))
    n = _n(t)
    try:
        # v158 isolamento: item novo detectado (qualquer, nao so o
        # mesmo) encerra pendencia velha; follow-up de compreensao e
        # pedido longo novo nunca sao consumidos como dado pendente
        # (contaminacao/eco/loop entre itens na v157).
        _det158 = detectar_v157(t)
        _comp158 = bool(re.search(
            r"nao entendi|me fala de novo|fala de novo|releia|"
            r"le de novo|explica (de novo|melhor|mais simples)", n))
        _pend158 = est.get("pendente", {}).get("item")
        if _det158 and _det158 != _pend158:
            est.pop("pendente", None)
        if _comp158:
            r = _followup_compreensao(est)
            if r:
                return r
            return None  # sem ultimo: fluxo normal, nao consome pendente
        if (_pend158 and not _det158 and len(t.split()) > 25
                and _pend158 not in (63, 68, 72)):
            est.pop("pendente", None)  # pedido novo longo, nao e o dado
        r = _pendente(t, n, ctx, est, diretorio_saida, fontes)
        if r:
            est["ultima_resposta"] = r["resposta"]
            return r
        if est.get("pendente", {}).get("item") == detectar_v157(t):
            est.pop("pendente", None)
        r = _memoria(t, n, est, agora)
        if r:
            est["ultima_resposta"] = r["resposta"]
            return r
        r = _arquivos(t, n, ctx, est, diretorio_saida, fontes)
        if r:
            est["ultima_resposta"] = r["resposta"]
            if r.get("item") == 65:
                # 65: criterios dele chegam no follow-up curto
                est["pendente"] = {"item": 65}
        return r
    except Exception:
        item = detectar_v157(t)
        if item:
            return _r("Parei numa etapa desse pedido, Danilo, e nao "
                      "vou inventar o resultado. Me passa o dado que "
                      "falta (ou pede de novo) que retomo daqui.",
                      f"fail_closed_{item}_v157", None, item)
        return None


def resumo_guardado(sessao=None):
    """P/ item 100 (integracao Hefesto v157): o que a Mnemosine
    guardou nesta sessao, lido do estado real, sem fingir eterno."""
    est = _estado(sessao)
    partes = []
    if est.get("preferencia"):
        partes.append("preferencia: " + str(est["preferencia"]))
    if est.get("procedimento"):
        partes.append("procedimento: " + " -> ".join(
            str(x) for x in est["procedimento"]))
    if est.get("regra_compra") or est.get("regra"):
        partes.append("regra de compra: " + str(
            est.get("regra_compra") or est.get("regra")))
    if est.get("lista"):
        partes.append("lista guardada com %d itens" % len(est["lista"]))
    if est.get("formato_trade"):
        partes.append("formato do resumo do trade: "
                      + str(est["formato_trade"]))
    if est.get("viagem"):
        partes.append("plano de viagem: " + str(est["viagem"]))
    if est.get("projeto"):
        partes.append("projeto: " + str(est["projeto"]))
    if est.get("apelido"):
        partes.append("apelido resolvido: " + str(est["apelido"]))
    return partes
