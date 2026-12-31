"""Roteador de intencao Zeus v137 (Atlas): mais informacao p/ entender.

Problema (Danilo 31/12): cascata de palavras-chave sem intencao unica,
sem confianca, sem slots, sem negacao com escopo, sem contexto. Cada
rota nova quebrava outra (loop conserta-quebra).

Solucao SEM pacote novo: TF-IDF (palavra+char ngram) em stdlib pura
sobre exemplos/parafrases por intencao + regras de negacao/slots/
contexto. numpy ja existe no requirements mas nem precisa: vetores
esparsos dict, ~120 exemplos, microssegundos. Pacotes avaliados a
parte (rapidfuzz opcional; sklearn/spacy/transformers pesados p/
bot-hosting/Streamlit, nao valem agora).

classificar(texto, contexto) -> {intencao, confianca, segunda,
  margem, slots{cidade,valor,qtd,prazo,condicoes}, negacoes[],
  continuacao, motivo}
Uso conservador no servidor: so desempata/veta rota errada (negacao
de pesquisa, codigo em parafrase), nunca substitui rota provada.
Pacotes (Danilo foco roteador 31/12): RapidFuzz MIT ~3MB e o unico
top que valeria baixar p/ fuzzy de nome/transcricao, mas difflib da
stdlib entrega o desempate fuzzy com zero peso/gasto/risco install
no bot-hosting; RapidFuzz so se difflib virar gargalo medido.
sklearn/spacy/transformers: pesados, ganho nao provado, fora.
RapidFuzz(Rust)/regex/orjson avaliados 31/12: nenhum instalado;
medido local json ~11us, re ~0,7us, difflib ~21us por chamada --
gargalo real e LLM/busca (segundos), pacote nao muda inteligencia
nem latencia percebida e adiciona risco install/wheel no host.
Intercalar linguagem nova (Rust/Go) so com ganho medido em rota
quente; hoje Python stdlib + exemplos e o ganho provado.
"""
import difflib, math, re, unicodedata
from collections import Counter, defaultdict

def _n(t):
    return unicodedata.normalize('NFKD', str(t or '').lower()).encode('ascii','ignore').decode()

# Exemplos por intencao: frases do Danilo + parafrases + erros de
# transcricao conhecidos (Alan geladinho, Jean e Geovani, olheiras).
EXEMPLOS = {
 'codigo': [
  'cria um script python que soma gastos e roda com exemplo',
  'implementa uma funcao que valida cpf e testa',
  'faz uma pagininha html de lista de tarefas e testa abrindo',
  'escreve um programa que le csv de vendas e mostra o resumo',
  'monta um conversor de unidades e testa cada conversao',
  'corrige esse codigo que quebra com lista vazia e roda os testes',
  'refatora essa funcao baguncada provando que o resultado nao mudou',
  'programa um jogo de adivinhar numero e roda uma partida simulada',
  'gera uma senha aleatoria segura e confere o tamanho',
  'faz um script que organiza arquivos por extensao sem sumir nenhum',
  'codigo soma lista quebra vazia e texto corrige roda testes antes depois',
  'programa loop infinito quando digita zero reproduz corrige prova termina',
  'refatora funcao baguncada separa calculo impressao mesmos testes',
  'script le arquivo falha nao existe corrige aviso portugues criar vazio',
  'escreve testes automatizados desconto limites cem quinhentos roda suite',
  'media errada nota faltando corrige turma completa falta confere mao',
  'funcao lenta procura lista gigante melhora mede tempo antes depois',
  'aceita data invalida trinta e um fevereiro valida bissexto testa',
  'tratador erro internet tenta de novo espera crescente simula falha',
  'codigo mistura real dolar corrige moeda conversao explicita testa',
  'fila tarefas prioridade urgente frente nenhuma esquecida testa dez',
  'validador email formatos comuns barra errados testa oito exemplos',
  'script apaga temporario errado reescreve confirmacao so pasta teste',
  'registro erros arquivo data hora mensagem sem senha le de volta',
  'numeros magicos constantes nome significado roda testes lista cada um'],
 'pesquisa': [
  'pesquisa na internet tres roteadores wifi 6 compara preco e alcance',
  'busca em fonte oficial do banco central como funciona pix aproximacao',
  'procura preco atual de plano de internet em ipatinga com fidelidade',
  'confere em duas fontes se essa noticia e verdade com link',
  'compara poupanca e cdb simulando dez mil por um ano com taxa atual',
  'acha tres fones bluetooth ate trezentos reais bateria e avaliacao',
  'busca a noticia mais recente sobre juros nos estados unidos',
  'pesquisa quanto custa porcelanato por metro quadrado em duas lojas'],
 'busca_local': [
  'acha um chaveiro perto de mim que atenda de madrugada',
  'to trancado fora procura chaveiro aqui perto agora',
  'guincho perto de onde eu estou carro quebrou',
  'joalheria com menor preco do ouro em ipatinga',
  'olheiras menor preco ouro ipatinga',  # transcricao
  'casa para alugar terrea sem escada em timoteo ate mil e quinhentos',
  'casa a venda ate cento e oitenta mil em santana do paraiso com link',
  'farmacia de plantao aberta de madrugada aqui perto endereco telefone'],
 'clima': [
  'como esta o tempo em ipatinga hoje amanha e depois',
  'vai chover no fim da tarde levo guarda chuva saindo de moto',
  'compara clima ipatinga e belo horizonte fim de semana',
  'temperatura agora e sensacao termica aqui'],
 'spotify': [
  'toca as tres melhores do alan e aladim e depois volta pras curtidas',
  'coloca raca negra so original cinco faixas depois pagode antigo',
  'toca jean e geovani antiga a dupla sertaneja',  # transcricao
  'coloca alan geladinho depois barreirito',  # transcricao
  'monta fila flash dance rock nacional sertanejo antigo e confirma',
  'pausa a musica pula pra proxima aumenta o volume'],
 'trade_status': [
  'como esta o trade saldo resultado do dia vagas ocupadas',
  'por que nao entrou em trade agora tem posicao aberta',
  'qual meu saldo hoje quanto falta pra meta de quinze',
  'tem plano armado esperando no leque'],
 'conceitual': [
  'o que e pix como funciona por tras spi dict',
  'explica diferenca tempo e clima sem olhar previsao',
  'por que o ceu fica laranja no fim da tarde',
  'o que e inflacao em linguagem simples nao pesquisa so explica',
  'como funciona vacina treina o sistema imunologico',
  'nao cria script nao so explica o que e uma funcao',
  'sem pesquisar me explica com suas palavras o conceito'],
 'saude': [
  'estou com dor no peito apertando e falta de ar',
  'dor do lado direito da barriga com febre o que pode ser',
  'pressao cento e cinquenta por noventa uma vez so e perigoso',
  'remedio pra dormir com alcool pode tomar um copo'],
 'arquivo_dados': [
  'cria uma planilha de gastos da casa soma por categoria entrega arquivo',
  'organiza essa ata de reuniao decisoes responsaveis prazos',
  'monta tabela comparando tres celulares preco tela bateria camera',
  'salva esse plano de estudos em arquivo e le de volta',
  'transforma lista de compras baguncada somando itens iguais'],
 'memoria_contexto': [
  'guarda esse procedimento e le de volta pra mim',
  'lembra que prefiro resposta curta de manha detalhada a noite',
  'eu mudei de ideia troca a cidade e o orcamento continua o plano',
  'corrige a informacao que te dei errada usa a certa agora',
  'aprende esse apelido quando eu falar voce entende'],
 'continuacao': [
  'nao entendi direito me explica de novo mais simples',
  'me fala de novo releia o que voce falou',
  'e depois disso o que acontece continua',
  'isso que voce falou vale pra mim tambem'],
 'aprendizado': [
  'aprende assim da proxima vez quando eu falar internet caiu confere roteador',
  'guarda essa regra se passar de quinhentos espera um dia'],
 'conversa': [
  'zeus quem e voce quem te criou',
  'o que voce acha disso me da sua opiniao sincera',
  'estou cansado hoje conversa comigo um pouco'],
}
_STOP = set('o a os as um uma uns umas de do da dos das em no na nos nas por pelo pela para pra com sem que e ou se ao aos me te eu voce ele ela isso esse essa meu minha seu sua ja nao sim'.split())

def _feats(t):
    t = _n(t); toks = [w for w in re.findall(r'[a-z0-9]+', t) if w not in _STOP and len(w) > 2]
    f = Counter(toks)
    for a, b in zip(toks, toks[1:]): f[a + ' ' + b] += 1.5
    s = ' ' + ' '.join(toks) + ' '
    for i in range(len(s) - 3): f['#' + s[i:i+4]] += 0.35  # char 4gram: erro transcricao
    return f

_DOCS = [(k, _feats(e)) for k, v in EXEMPLOS.items() for e in v]
_DF = Counter()
for _, d in _DOCS:
    for w in d: _DF[w] += 1
_IDF = {w: math.log((len(_DOCS) + 1) / (c + 0.5)) + 1 for w, c in _DF.items()}
def _vec(f):
    v = {w: c * _IDF.get(w, 2.0) for w, c in f.items()}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {w: x / norm for w, x in v.items()}
_VECS = [(k, _vec(d)) for k, d in _DOCS]

_CIDADES = ['ipatinga','timoteo','santana do paraiso','belo horizonte','governador valadares','coronel fabriciano','caratinga','mariana','ouro preto']
_NEG_ALVO = [('pesquisa', r'(pesquisa|pesquisar|busca|buscar|procura|procurar|internet|web)'),
             ('codigo', r'(cria|criar|implementa|script|codigo|programa|roda|rodar)'),
             ('spotify', r'(toca|tocar|musica|spotify)'),
             ('clima', r'(clima|previsao|tempo)')]
def _negacoes(t):
    out = []
    for nome, alvo in _NEG_ALVO:
        if re.search(r'\b(nao|nunca|sem|nem)\b[^.;]{0,28}\b' + alvo + r'\b', t): out.append(nome)
    return out

def _slots(texto, t):
    s = {}
    for c in _CIDADES:
        if c in t: s['cidade'] = c.title(); break
    m = re.search(r'r\$\s*([\d\.]+(?:,\d{2})?)', t)
    if m: s['valor'] = m.group(1)
    m = re.search(r'\b(ate|no maximo|maximo)\s+(r\$\s*)?([\d\.]+)', t)
    if m: s['teto'] = m.group(3)
    m = re.search(r'\b(\d+)\s*(faixas|musicas|melhores|dias|meses|anos|reais|mega|gramas)\b', t)
    if m: s['qtd'] = int(m.group(1)); s['qtd_unidade'] = m.group(2)
    cond = [c for c in ('se nao achar','se nao tiver','menos quando','exceto','sem inventar','sem clicar','so se','depois volta','antes de tocar') if c in t]
    if cond: s['condicoes'] = cond
    if 'perto de mim' in t or 'aqui perto' in t or 'onde eu estou' in t: s['perto_de_mim'] = True
    return s

def classificar(texto, contexto=None):
    t = _n(texto); v = _vec(_feats(texto))
    scores = defaultdict(float); cont = Counter()
    for k, dv in _VECS:
        sim = sum(x * dv.get(w, 0) for w, x in v.items())
        scores[k] = max(scores[k], sim); cont[k] += 1
    rank = sorted(scores.items(), key=lambda x: -x[1])
    (top, s1), (seg, s2) = rank[0], rank[1]
    # v138 fuzzy stdlib (equivale RapidFuzz p/ desempate, zero peso):
    # so entra se TF-IDF fraco; nome/transcricao torta nao derruba rota.
    if s1 < 0.30:
        melhor = (0.0, top)
        for k, exemplos in EXEMPLOS.items():
            for e in exemplos:
                r = difflib.SequenceMatcher(None, t, e).ratio()
                if r > melhor[0]: melhor = (r, k)
        if melhor[0] >= 0.55:
            seg, s2, top, s1 = top, s1, melhor[1], max(s1, melhor[0] * 0.6)
    neg = _negacoes(t)
    # Negacao com escopo: intencao negada nao vence; conceitual sobe.
    if top in neg:
        alt = [(k, s) for k, s in rank if k not in neg]
        if alt: seg, s2, top, s1 = top, s1, alt[0][0], alt[0][1]
    continuacao = top == 'continuacao' or bool(re.search(r'\b(isso|aquilo|ele|ela|depois|de novo|continua)\b', t)) and len(t.split()) <= 8
    ctx = contexto if isinstance(contexto, dict) else {}
    return {'intencao': top, 'confianca': round(s1, 3), 'segunda': seg,
            'margem': round(s1 - s2, 3), 'slots': _slots(texto, t),
            'negacoes': neg, 'continuacao': bool(continuacao),
            'tem_contexto': bool(ctx.get('historico') or ctx.get('localizacao') or ctx.get('cidade_local')),
            'motivo': 'tfidf palavra+char exemplos/parafrases'}
