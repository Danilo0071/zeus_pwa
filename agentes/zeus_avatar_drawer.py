"""Item 33 — avatar persistente na aba lateral (drawer) do app Zeus.

Danilo 17/12: igual a Muse na aba lateral — fecha a conversa e o
bonequinho continua la, mexendo: boca sincronizada ao falar, corpo/
cabelo balancando, bracos/dedos digitando no computadorzinho quando
trabalhando, pulso de escuta quando ouvindo.

Modulo puro: estado_de() decide o estado a partir da fase REAL da
voz; html_drawer() devolve HTML/SVG/CSS auto-contido (sem rede, sem
LLM). Quem renderiza e o app.py, no TOPO da sidebar, em todo rerun —
independente do historico/conversa estar aberto ou fechado.
"""

ESTADOS = ("ocioso", "ouvindo", "falando", "trabalhando")

_ROTULOS = {
    "ocioso": "⚡ Zeus aqui",
    "ouvindo": "👂 Ouvindo você…",
    "falando": "🗣️ Falando",
    "trabalhando": "💻 Trabalhando…",
}


def estado_de(fase_voz=None, ativo=False, tem_audio=False, trabalhando=False):
    """Fase real da voz -> estado do drawer. Puro, fail-safe."""
    fase = str(fase_voz or "").strip().lower()
    if fase in ("falando",) or tem_audio:
        return "falando"
    if fase in ("pensando", "transcrevendo", "trabalhando") or trabalhando:
        return "trabalhando"
    if fase in ("ouvindo", "escutando") or ativo:
        return "ouvindo"
    return "ocioso"


def html_drawer(estado="ocioso"):
    """SVG animado do Zeus mini. Boca mexe so em 'falando' (ritmo de
    fala, pausa entre frases); bracos/dedos digitam so em
    'trabalhando'; cabelo/corpo balancam sempre (vivo, nao estatico)."""
    if estado not in ESTADOS:
        estado = "ocioso"
    rotulo = _ROTULOS[estado]
    return f"""
<div class="zd zd-{estado}" role="img" aria-label="Avatar do Zeus: {rotulo}">
<style>
.zd{{font-family:system-ui,sans-serif;text-align:center;color:#e8e6ff;
 background:linear-gradient(160deg,#141428,#1d1b3a);border:1px solid #3a3670;
 border-radius:16px;padding:8px 4px 6px}}
.zd svg{{width:150px;height:150px;overflow:visible}}
.zd .rotulo{{font-size:13px;font-weight:600;margin-top:2px}}
.zd .corpo{{animation:zd-bob 2.6s ease-in-out infinite;transform-origin:75px 120px}}
.zd .cabelo{{animation:zd-hair 2.6s ease-in-out infinite;transform-origin:75px 38px}}
.zd .boca{{transform-origin:75px 78px}}
.zd-falando .boca{{animation:zd-talk .42s ease-in-out infinite}}
.zd .braco-e,.zd .braco-d{{transform-origin:75px 96px}}
.zd-trabalhando .braco-e{{animation:zd-type .28s ease-in-out infinite alternate}}
.zd-trabalhando .braco-d{{animation:zd-type .28s .14s ease-in-out infinite alternate}}
.zd .dedos{{opacity:0}}
.zd-trabalhando .dedos{{opacity:1;animation:zd-fingers .18s steps(2) infinite}}
.zd .laptop{{opacity:.35}}
.zd-trabalhando .laptop{{opacity:1}}
.zd .onda{{opacity:0}}
.zd-ouvindo .onda{{opacity:1;animation:zd-listen 1.2s ease-out infinite}}
.zd .olho{{animation:zd-blink 4.4s infinite;transform-origin:center}}
@keyframes zd-bob{{0%,100%{{transform:translateY(0) rotate(-.6deg)}}50%{{transform:translateY(-3px) rotate(.6deg)}}}}
@keyframes zd-hair{{0%,100%{{transform:rotate(-1.6deg)}}50%{{transform:rotate(1.6deg)}}}}
@keyframes zd-talk{{0%,100%{{transform:scaleY(.25)}}35%{{transform:scaleY(1)}}70%{{transform:scaleY(.45)}}}}
@keyframes zd-type{{from{{transform:rotate(-2.4deg)}}to{{transform:rotate(2.4deg)}}}}
@keyframes zd-fingers{{from{{transform:translateY(0)}}to{{transform:translateY(1.6px)}}}}
@keyframes zd-listen{{0%{{transform:scale(.7);opacity:.9}}100%{{transform:scale(1.25);opacity:0}}}}
@keyframes zd-blink{{0%,92%,100%{{transform:scaleY(1)}}95%{{transform:scaleY(.1)}}}}
</style>
<svg viewBox="0 0 150 150">
 <circle class="onda" cx="75" cy="62" r="46" fill="none" stroke="#8b7cff" stroke-width="3"/>
 <g class="corpo">
  <path d="M45 148 L52 104 Q75 92 98 104 L105 148 Z" fill="#2b2766"/>
  <path d="M62 102 L75 122 L88 102 L82 100 L75 112 L68 100 Z" fill="#f5c542"/>
  <g class="braco-e"><path d="M54 108 Q38 124 52 134" stroke="#e8b48c" stroke-width="9" fill="none" stroke-linecap="round"/></g>
  <g class="braco-d"><path d="M96 108 Q112 124 98 134" stroke="#e8b48c" stroke-width="9" fill="none" stroke-linecap="round"/></g>
  <g class="dedos" fill="#e8b48c"><circle cx="50" cy="136" r="2.4"/><circle cx="56" cy="137" r="2.4"/><circle cx="94" cy="137" r="2.4"/><circle cx="100" cy="136" r="2.4"/></g>
  <circle cx="75" cy="62" r="34" fill="#f0c39a"/>
  <path d="M48 78 Q52 104 75 106 Q98 104 102 78 Q92 92 75 92 Q58 92 48 78Z" fill="#d9d9e6"/>
  <g class="cabelo"><path d="M40 58 Q38 24 75 22 Q112 24 110 58 Q100 34 84 40 Q88 28 75 30 Q60 28 64 42 Q48 36 40 58Z" fill="#e6e6f2"/></g>
  <circle class="olho" cx="62" cy="62" r="3.4" fill="#1b1b2e"/>
  <circle class="olho" cx="88" cy="62" r="3.4" fill="#1b1b2e"/>
  <ellipse class="boca" cx="75" cy="80" rx="7" ry="5" fill="#7a3b2e"/>
 </g>
 <g class="laptop"><rect x="48" y="128" width="54" height="34" rx="4" fill="#23234a" stroke="#8b7cff"/>
 <path d="M68 138 L60 150 L72 150 L64 160 L86 146 L74 146 L82 138Z" fill="#f5c542"/></g>
</svg>
<div class="rotulo">{rotulo}</div>
</div>
"""
