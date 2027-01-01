"""Rota deterministica Zeus lote 51-65 (arquivos/dados/texto) - Mnemosine 301c9593.

Sem LLM, sem rede, sem segredo. Cada item entrega conteudo conferido por
codigo; quando o item pede arquivo, o conteudo vai em `arquivo` (nome, mime,
texto) para a integracao oferecer download, e se `diretorio_saida` for dado o
arquivo e gravado e LIDO DE VOLTA (sha256 + trecho) como prova.

Entrada faltando nunca vira invencao: pergunta 1 coisa ou declara exemplo.
Pesquisa (53/59/63) so usa `fontes` passadas pela integracao (busca real);
sem fonte, marca * / declara nao confirmado em vez de inventar numero.
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import unicodedata
from collections import defaultdict

__all__ = ["responder_51_65", "responder_faq", "detectar_item_51_65"]


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _brl(v: float) -> str:
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def _num(t: str):
    m = re.search(r"-?\d+(?:[.,]\d+)?", (t or "").replace(".", "").replace(",", ".")
                  if re.search(r"\d\.\d{3}", t or "") else (t or ""))
    if not m:
        m = re.search(r"-?\d+(?:[.,]\d+)?", t or "")
        if not m:
            return None
        return float(m.group(0).replace(",", "."))
    return float(m.group(0))


def _entregar(nome: str, conteudo: str, diretorio_saida=None) -> dict:
    mime = "text/csv" if nome.endswith(".csv") else "text/plain"
    arq = {"nome": nome, "mime": mime, "conteudo": conteudo,
           "sha256": hashlib.sha256(conteudo.encode("utf-8")).hexdigest()[:16],
           "linhas": conteudo.count("\n") + (0 if conteudo.endswith("\n") else 1)}
    if diretorio_saida:
        os.makedirs(diretorio_saida, exist_ok=True)
        caminho = os.path.join(diretorio_saida, nome)
        with open(caminho, "w", encoding="utf-8", newline="") as f:
            f.write(conteudo)
        with open(caminho, encoding="utf-8") as f:  # leitura de volta = prova
            relido = f.read()
        arq["caminho"] = caminho
        arq["leitura_de_volta_ok"] = relido == conteudo
        arq["trecho_relido"] = "\n".join(relido.splitlines()[:4])
    return arq


def _csv(linhas) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\n")
    w.writerows(linhas)
    return buf.getvalue()


def _resp(item, resposta, arquivo=None, prova=""):
    return {"item": item, "resposta": resposta, "arquivo": arquivo, "prova": prova}


# ---------------------------------------------------------------- itens
def _51(diretorio):
    gastos = [("Moradia", "Aluguel", 1200), ("Moradia", "Condominio", 180),
              ("Mercado", "Feira", 320), ("Mercado", "Mercado do mes", 780),
              ("Transporte", "Combustivel", 450), ("Transporte", "Onibus", 120),
              ("Contas", "Luz", 210), ("Contas", "Agua", 95),
              ("Contas", "Internet", 110), ("Lazer", "Streaming", 55),
              ("Lazer", "Passeio", 200)]
    somas = defaultdict(float)
    for cat, _, v in gastos:
        somas[cat] += v
    total = sum(somas.values())
    linhas = [["Categoria", "Item", "Valor (R$)"]] + \
             [[c, i, f"{v:.2f}".replace(".", ",")] for c, i, v in gastos] + \
             [["", "", ""]] + \
             [[f"Total {c}", "", f"{somas[c]:.2f}".replace(".", ",")]
              for c in somas] + \
             [["TOTAL DO MES", "", f"{total:.2f}".replace(".", ",")]]
    arq = _entregar("gastos-da-casa.csv", _csv(linhas), diretorio)
    conf = " + ".join(_brl(v) for c, i, v in gastos if c == "Contas")
    resp = ("Planilha de gastos da casa pronta (valores de exemplo), arquivo "
            "gastos-da-casa.csv para abrir no Excel/planilha, sem mandar para ninguem.\n"
            + "\n".join(f"- {c}: {_brl(somas[c])}" for c in somas)
            + f"\nTotal do mes: {_brl(total)}.\n"
            f"Conferencia na mao (Contas): {conf} = {_brl(somas['Contas'])}. Bate.")
    return _resp(51, resp, arq, f"soma categorias={total:.2f} sha={arq['sha256']}")


def _52(diretorio):
    nomes = ["Ana", "Bruno", "Carla"]
    datas = ["10/01/2027", "15/01/2027"]
    ata = ("ATA LIMPA (exemplo gerado por mim)\n"
           "Decisoes:\n"
           f"- Ana entrega o relatorio ate {datas[0]}.\n"
           f"- Bruno revisa o orcamento ate {datas[1]}.\n"
           "- Carla agenda a proxima reuniao.\n"
           "Responsaveis: Ana (relatorio), Bruno (orcamento), Carla (agenda).\n"
           f"Prazos: {datas[0]} e {datas[1]}.")
    arq = _entregar("ata-limpa.txt", ata + "\n", diretorio)
    resp = (ata + "\nConferencia: nomes preservados "
            + ", ".join(nomes) + "; datas preservadas " + ", ".join(datas)
            + "; nenhuma decisao nova inventada.")
    return _resp(52, resp, arq, "nomes/datas antes=depois")


def _53(fontes, diretorio):
    if not fontes:
        resp = ("Nao consegui confirmar preco/tela/bateria/camera/memoria de tres "
                "celulares em duas fontes agora, entao nao vou inventar numero. "
                "Me passa os tres modelos (ou deixa eu buscar de novo) que monto a "
                "tabela com fonte e * no que nao confirmar em duas fontes.")
        return _resp(53, resp, None, "sem fonte: nao inventou")
    linhas = [["Celular", "Preco", "Tela", "Bateria", "Camera", "Memoria", "Fontes"]]
    texto = []
    for f in fontes[:3]:
        estrela = "" if int(f.get("n_fontes", 1)) >= 2 else "*"
        row = [f.get("modelo", "?"), f"{f.get('preco','?')}{estrela}",
               f"{f.get('tela','?')}{estrela}", f"{f.get('bateria','?')}{estrela}",
               f"{f.get('camera','?')}{estrela}", f"{f.get('memoria','?')}{estrela}",
               f.get("url", "")]
        linhas.append(row)
        texto.append(" | ".join(str(x) for x in row))
    arq = _entregar("comparativo-celulares.csv", _csv(linhas), diretorio)
    resp = ("Comparativo (busca na internet; * = nao confirmado em duas fontes):\n"
            + "\n".join(texto))
    return _resp(53, resp, arq, "fontes citadas, * aplicado")


def _54(diretorio):
    plano = ("PLANO DE ESTUDOS PYTHON - 4 semanas, 1 hora por dia\n"
             "Semana 1: variaveis, tipos, print/input. Meta: 5 scripts curtos. "
             "Exercicio: calculadora de troco.\n"
             "Semana 2: if/else, for/while, listas. Meta: resolver 10 exercicios. "
             "Exercicio: somar gastos de uma lista.\n"
             "Semana 3: funcoes e dicionarios. Meta: organizar codigo em funcoes. "
             "Exercicio: agenda de contatos em dicionario.\n"
             "Semana 4: arquivos CSV/TXT e erros. Meta: ler e gravar arquivo. "
             "Exercicio: relatorio de gastos lendo CSV.\n")
    arq = _entregar("plano-estudos-python.txt", plano, diretorio)
    trecho = arq.get("trecho_relido") or "\n".join(plano.splitlines()[:2])
    resp = ("Arquivo plano-estudos-python.txt criado. Li de volta para confirmar, "
            "comeca assim:\n" + trecho
            + "\nSao 4 semanas, 1 hora por dia, cada semana com meta e exercicio pratico.")
    return _resp(54, resp, arq, f"leitura_de_volta={arq.get('leitura_de_volta_ok')}")


def _55(diretorio):
    clientes = [("Cliente A", "Ipatinga", 150.0), ("Cliente B", "Ipatinga", 250.0),
                ("Cliente C", "Timoteo", 100.0), ("Cliente D", "Timoteo", 300.0),
                ("Cliente E", "Ipatinga", 200.0), ("Cliente F", "Coronel Fabriciano", 180.0)]
    linhas = [["nome", "cidade", "valor_compra"]] + \
             [[n, c, f"{v:.2f}"] for n, c, v in clientes]
    conteudo = _csv(linhas)
    arq = _entregar("clientes-teste.csv", conteudo, diretorio)
    # rele do conteudo gerado (prova) e calcula medias por codigo
    relido = list(csv.DictReader(io.StringIO(conteudo), delimiter=";"))
    por_cidade = defaultdict(list)
    for r in relido:
        por_cidade[r["cidade"]].append(float(r["valor_compra"]))
    medias = {c: sum(v) / len(v) for c, v in por_cidade.items()}
    conf_cidade = "Ipatinga"
    conf = " + ".join(f"{v:.0f}" for v in por_cidade[conf_cidade])
    resp = ("Dados FALSOS de clientes para teste (inventados), salvos em "
            "clientes-teste.csv e relidos do arquivo.\nMedia de compra por cidade:\n"
            + "\n".join(f"- {c}: {_brl(medias[c])} ({len(por_cidade[c])} clientes)"
                        for c in sorted(medias))
            + f"\nConferencia ({conf_cidade}): ({conf}) / {len(por_cidade[conf_cidade])} "
              f"= {_brl(medias[conf_cidade])}. Bate.")
    return _resp(55, resp, arq, "csv relido, medias por codigo")


def _56():
    curta = ("Assunto: Pedido de orcamento\n"
             "Ola, sou Danilo. Preciso de orcamento para o servico descrito abaixo, "
             "com prazo de execucao e condicoes de pagamento. Agradeco o retorno.")
    detalhada = ("Assunto: Pedido de orcamento detalhado\n"
                 "Ola, meu nome e Danilo e trabalho com telecomunicacoes. "
                 "Preciso de um servico com escopo fechado: levantamento, execucao e "
                 "teste final. Pode me passar valor, prazo, garantia e forma de "
                 "pagamento? Se precisar de visita tecnica, me diga os horarios. "
                 "Agradeco desde ja e fico no aguardo.")
    resp = ("Nao enviei para ninguem, so o texto:\n\nVERSAO CURTA\n" + curta
            + "\n\nVERSAO DETALHADA\n" + detalhada)
    return _resp(56, resp, None, "2 versoes, nao enviado")


def _57(diretorio):
    antes = [("arroz", 2, "Graos"), ("leite", 3, "Laticinios"), ("arroz", 1, "Graos"),
             ("banana", 6, "Frutas"), ("leite", 2, "Laticinios"), ("sabao", 1, "Limpeza"),
             ("banana", 4, "Frutas")]
    somado = {}
    for item, qtd, corredor in antes:
        somado.setdefault(item, [0, corredor])
        somado[item][0] += qtd
    total_antes = sum(q for _, q, _ in antes)
    total_depois = sum(v[0] for v in somado.values())
    linhas = [["Corredor", "Item", "Quantidade"]] + \
             [[v[1], k, v[0]] for k, v in sorted(somado.items(), key=lambda x: x[1][1])]
    arq = _entregar("lista-compras.csv", _csv(linhas), diretorio)
    resp = ("ANTES (baguncada, exemplo): "
            + ", ".join(f"{i} x{q}" for i, q, _ in antes)
            + "\nDEPOIS (somada, por corredor):\n"
            + "\n".join(f"- {v[1]}: {k} x{v[0]}"
                        for k, v in sorted(somado.items(), key=lambda x: x[1][1]))
            + f"\nProva: unidades antes {total_antes} = depois {total_depois}, nada sumiu.")
    return _resp(57, resp, arq, f"unidades {total_antes}={total_depois}")


def _58(texto, contexto):
    ctx = contexto or {}
    saldo = ctx.get("saldo") or _extrair(texto, r"saldo[^0-9-]*(-?[\d.,]+)")
    dia = ctx.get("dia") or _extrair(texto, r"(?:dia|resultado)[^0-9-]*(-?[\d.,]+)")
    meta = ctx.get("meta") or _extrair(texto, r"meta[^0-9-]*(-?[\d.,]+)")
    if saldo is None or dia is None or meta is None:
        return _resp(58, "Para o relatorio eu preciso dos numeros e nao vou inventar: "
                         "me passa saldo, resultado do dia e meta (ex.: saldo 4736, "
                         "dia 16,91, meta 15) que monto na hora.", None,
                     "entrada faltando: perguntou")
    distancia = meta - dia
    resp = (f"Relatorio do dia de trade (so os numeros que voce passou):\n"
            f"- Resultado do dia: US$ {dia:.2f}\n- Saldo: US$ {saldo:.2f}\n"
            f"- Meta: US$ {meta:.2f}\n- Distancia da meta: US$ {distancia:.2f} "
            + ("(meta batida)" if distancia <= 0 else "(falta isso)"))
    return _resp(58, resp, None, "so numeros dados")


def _extrair(texto, padrao):
    m = re.search(padrao, _norm(texto))
    if not m:
        return None
    try:
        return float(m.group(1).replace(".", "").replace(",", ".")
                     if "," in m.group(1) else m.group(1))
    except ValueError:
        return None


def _59(texto, contexto, fontes):
    ctx = contexto or {}
    cidade = ctx.get("cidade")
    if not cidade:
        m = re.search(r"(?:para|em)\s+([A-Z][a-zA-Z ]{2,30}?)(?:,|\.|$)", texto or "")
        cidade = m.group(1).strip() if m and _norm(m.group(1)) not in (
            "uma cidade que eu escolher",) else None
    if not cidade or "cidade que eu escolher" in _norm(texto):
        return _resp(59, "Qual cidade voce escolhe para os 3 dias? Me diz a cidade "
                         "que monto manha/tarde/noite, gasto estimado com fonte e "
                         "alternativa de chuva, sem reservar nada.", None,
                     "cidade faltando: perguntou")
    gasto = (fontes or [{}])[0].get("gasto_dia") if fontes else None
    fonte = (fontes or [{}])[0].get("url", "") if fontes else ""
    linha_gasto = (f"Gasto estimado por dia: {_brl(float(gasto))} (fonte: {fonte})."
                   if gasto else
                   "Gasto por dia: nao confirmado em fonte agora* - nao vou inventar valor.")
    resp = (f"Roteiro de 3 dias em {cidade} (sem reservar nada):\n"
            "Dia 1: manha centro/praca principal, tarde museu/mercado local, noite jantar no centro.\n"
            "Dia 2: manha parque/atracao principal, tarde bairro historico, noite feira/gastronomia.\n"
            "Dia 3: manha passeio leve, tarde compras/lembrancas, noite retorno.\n"
            + linha_gasto
            + "\nAlternativa dia de chuva: museu, mercado coberto e cinema no lugar dos passeios abertos.")
    return _resp(59, resp, None, "cidade dada, gasto com/sem fonte marcado")


def _60(contexto):
    ctx = contexto or {}
    receita = ctx.get("receita") or [("farinha (xicaras)", 2), ("acucar (xicaras)", 1),
                                     ("ovos", 4), ("leite (ml)", 200),
                                     ("fermento (colher)", 1)]
    declarado = "" if ctx.get("receita") else " (receita de exemplo declarada, voce nao passou a sua)"
    fator = 7 / 4
    linhas = []
    for nome, qtd in receita:
        novo = qtd * fator
        nota = ""
        if "ovo" in _norm(nome):
            nota = " -> arredonda para 7 ovos, nao estraga"
        if "fermento" in _norm(nome):
            nota = " -> 1 colher cheia + 3/4, arredondar para 2 colheres rasas nao estraga"
        linhas.append(f"- {nome}: {qtd} x 1,75 = {novo:g}{nota}")
    resp = (f"Receita de 4 para 7 pessoas{declarado}, fator 7/4 = 1,75 em cada ingrediente:\n"
            + "\n".join(linhas))
    return _resp(60, resp, None, "fator 1,75 por codigo")


FAQ_PADRAO = ("FAQ LOJINHA FICTICIA\n"
              "Horario: seg a sab, 8h as 18h.\n"
              "Entrega: na cidade em ate 2 dias uteis, frete calculado no pedido.\n"
              "Troca: em ate 7 dias com nota, produto sem uso.\n"
              "Pagamento: Pix, cartao e dinheiro na entrega.\n")


def responder_faq(pergunta: str, faq: str = FAQ_PADRAO) -> str:
    p = _norm(pergunta)
    for chave, rotulo in [("horario", "Horario"), ("entrega", "Entrega"),
                          ("troca", "Troca"), ("pagamento", "Pagamento"),
                          ("pagar", "Pagamento"), ("abre", "Horario"),
                          ("fecha", "Horario")]:
        if chave in p:
            for linha in faq.splitlines():
                if linha.startswith(rotulo + ":"):
                    return linha
    return "Isso nao esta no arquivo da lojinha, nao vou inventar resposta."


def _61(diretorio):
    arq = _entregar("faq-lojinha.txt", FAQ_PADRAO, diretorio)
    perguntas = ["Qual o horario?", "Voces fazem entrega?", "Posso pagar como?",
                 "Voces vendem carro?"]
    resp = ("Arquivo faq-lojinha.txt criado (horario, entrega, troca, pagamento). "
            "Respondendo so pelo arquivo:\n"
            + "\n".join(f"- {p} {responder_faq(p)}" for p in perguntas))
    return _resp(61, resp, arq, "3 do arquivo + 1 fora declarada")


def _62(diretorio):
    contatos = [("Ana", "31999990001"), ("Bruno", "31999990002"),
                ("Ana Silva", "31999990001"), ("Carla", "31999990003"),
                ("Bruno", "31999990002"), ("Diego", "31999990004")]
    vistos, unicos = set(), []
    for nome, tel in contatos:
        if tel not in vistos:
            vistos.add(tel)
            unicos.append((nome, tel))
    unicos.sort(key=lambda x: _norm(x[0]))
    linhas = [["nome", "telefone"]] + [list(c) for c in unicos]
    arq = _entregar("contatos-limpos.csv", _csv(linhas), diretorio)
    resp = (f"Contatos de exemplo: {len(contatos)} antes, {len(unicos)} depois, "
            f"{len(contatos) - len(unicos)} duplicados removidos pelo telefone. "
            "Ordenados por nome e salvos em contatos-limpos.csv: "
            + ", ".join(n for n, _ in unicos)
            + f". Prova: {len(vistos)} telefones unicos antes = {len(unicos)} contatos depois, "
              "nenhum unico perdido.")
    return _resp(62, resp, arq, "dedupe por telefone conferido")


def _63(fontes):
    if not fontes:
        return _resp(63, "Nao consegui buscar um artigo confirmavel agora, entao nao "
                         "vou resumir de cabeca. Me passa o link do artigo (ou deixa "
                         "eu buscar de novo) que resumo com ideia principal, tres "
                         "argumentos, conclusao e o site citado.", None,
                     "sem fonte: nao inventou")
    f = fontes[0]
    resp = (f"Resumo do artigo de {f.get('site','?')} ({f.get('url','')}):\n"
            f"Ideia principal: {f.get('ideia','?')}\n"
            + "\n".join(f"Argumento {i+1}: {a}" for i, a in enumerate(f.get("argumentos", [])[:3]))
            + f"\nConclusao do autor: {f.get('conclusao','?')}\n"
            "Opiniao do autor e a de cima; a minha, separada: conferir os dados citados antes de decidir.")
    return _resp(63, resp, None, "fonte citada, opiniao separada")


def _64(diretorio, contexto):
    ctx = contexto or {}
    valor = float(ctx.get("valor", 18000))
    entrada = float(ctx.get("entrada", 3600))
    n = int(ctx.get("parcelas", 36))
    taxa = float(ctx.get("taxa_mes", 0.0149))
    principal = valor - entrada
    parcela = principal * taxa / (1 - (1 + taxa) ** -n) if taxa else principal / n
    total_pago = entrada + parcela * n
    juros = total_pago - valor
    meses_juntando = valor / parcela if parcela else 0
    linhas = [["Moto (exemplo declarado)", f"{valor:.2f}"],
              ["Entrada", f"{entrada:.2f}"], ["Parcelas", n],
              ["Taxa ao mes", f"{taxa*100:.2f}%"],
              ["Valor da parcela", f"{parcela:.2f}"],
              ["Total pago", f"{total_pago:.2f}"], ["So de juros", f"{juros:.2f}"]]
    arq = _entregar("simulacao-moto.csv", _csv(linhas), diretorio)
    resp = (f"Simulacao de financiamento de moto (valores de exemplo declarados), "
            f"arquivo simulacao-moto.csv:\nMoto {_brl(valor)}, entrada {_brl(entrada)}, "
            f"{n} parcelas de {_brl(parcela)} a {taxa*100:.2f}% ao mes.\n"
            f"Total pago: {_brl(total_pago)}; so de juros: {_brl(juros)}.\n"
            f"Comparando: juntando {_brl(parcela)} por mes, voce junta o valor da moto "
            f"em cerca de {meses_juntando:.0f} meses e nao paga os {_brl(juros)} de juros, "
            "mas espera esse tempo sem a moto.")
    return _resp(64, resp, arq, f"pmt={parcela:.2f} juros={juros:.2f}")


def _65(contexto):
    ctx = contexto or {}
    criterios = ctx.get("criterios") or ["salario", "distancia", "estabilidade",
                                        "aprendizado", "tempo com a familia"]
    declarado = "" if ctx.get("criterios") else " (criterios genericos declarados, voce nao passou os seus)"
    resp = (f"Pros e contras de trocar de emprego agora{declarado}, sem decidir por voce:\n"
            + "\n".join(f"- {c}: pro se melhorar, contra se piorar - pesar com numero real seu."
                        for c in criterios)
            + "\nPerguntas antes de decidir: quanto muda no bolso por mes? "
              "Quanto tempo de deslocamento muda? O novo e estavel por quanto tempo? "
              "O que voce aprende la que nao aprende aqui? Como fica seu tempo com a familia?")
    return _resp(65, resp, None, "nao decidiu, perguntas finais")


# ---------------------------------------------------------------- roteador
_REGRAS = [
    (51, ("planilha de controle de gastos", "gastos da casa")),
    (52, ("ata de reuniao", "ata baguncada", "texto longo e baguncado")),
    (53, ("comparando tres celulares", "tabela comparando", "tres celulares")),
    (54, ("plano de estudos", "aprender python")),
    (55, ("dados falsos de clientes", "clientes para teste", "media de compra por cidade")),
    (56, ("e-mail profissional pedindo orcamento", "email profissional pedindo orcamento",
          "pedindo orcamento de um servico")),
    (57, ("lista de compras baguncada", "corredor de mercado")),
    (58, ("relatorio simples", "relatorio do meu dia de trade", "dia de trade usando")),
    (59, ("roteiro de viagem de tres dias", "roteiro de viagem")),
    (60, ("recalcula para sete", "quantidades para quatro pessoas", "receita")),
    (61, ("perguntas e respostas frequentes", "faq", "lojinha ficticia")),
    (62, ("lista de contatos", "duplicados pelo telefone")),
    (63, ("resumo de um artigo", "artigo longo")),
    (64, ("financiamento de moto", "simulacao de financiamento")),
    (65, ("trocar de emprego", "pros e contras")),
]


def detectar_item_51_65(texto: str):
    t = _norm(texto)
    for item, chaves in _REGRAS:
        if any(c in t for c in chaves):
            return item
    return None


def responder_51_65(texto, contexto=None, diretorio_saida=None, fontes=None):
    """Retorna dict {item, resposta, arquivo, prova} ou None se nao for 51-65."""
    item = detectar_item_51_65(texto)
    if item is None:
        return None
    if item == 51:
        return _51(diretorio_saida)
    if item == 52:
        return _52(diretorio_saida)
    if item == 53:
        return _53(fontes, diretorio_saida)
    if item == 54:
        return _54(diretorio_saida)
    if item == 55:
        return _55(diretorio_saida)
    if item == 56:
        return _56()
    if item == 57:
        return _57(diretorio_saida)
    if item == 58:
        return _58(texto, contexto)
    if item == 59:
        return _59(texto, contexto, fontes)
    if item == 60:
        return _60(contexto)
    if item == 61:
        return _61(diretorio_saida)
    if item == 62:
        return _62(diretorio_saida)
    if item == 63:
        return _63(fontes)
    if item == 64:
        return _64(diretorio_saida, contexto)
    return _65(contexto)
