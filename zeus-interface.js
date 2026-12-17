/* Zeus — interface cópia Muse (Danilo 17/12): botõezinhos embaixo,
 * lateral com dois pontinhos (..), comando de voz. Apaga o monte de
 * interface antiga da casca: só ficam avatar lateral persistente,
 * barra inferior e, nos dois pontinhos, Spotify + teste de chave. */
(function () {
  "use strict";
  var css = [
    "#cel-open,#voz-bg-open,#voz-bg-status{display:none!important}",
    "#zi-bar{position:fixed;z-index:50;left:10px;right:10px;bottom:calc(env(safe-area-inset-bottom) + 10px);display:flex;align-items:center;gap:8px;background:rgba(20,24,38,.92);backdrop-filter:blur(14px);border:1px solid rgba(255,255,255,.14);border-radius:999px;padding:7px 8px;box-shadow:0 12px 34px rgba(0,0,0,.5)}",
    ".zi-btn{flex:0 0 auto;width:42px;height:42px;border:0;border-radius:50%;background:rgba(255,255,255,.10);color:#fff;font-size:19px;display:flex;align-items:center;justify-content:center}",
    ".zi-btn.on{background:#ffd84d;color:#141414}",
    "#zi-input{flex:1;min-width:0;height:42px;border:0;border-radius:999px;background:rgba(255,255,255,.08);color:#fff;font-size:16px;padding:0 16px;outline:none}",
    "#zi-input::placeholder{color:#9fb0e8}",
    "#zi-send{background:#ffd84d;color:#141414;font-weight:800}",
    "#zi-dots{font-size:22px;font-weight:900;letter-spacing:1px}",
    "#zi-drawer{position:fixed;z-index:60;top:0;left:0;bottom:0;width:min(78vw,300px);transform:translateX(-105%);transition:transform .28s ease;background:rgba(13,18,36,.97);backdrop-filter:blur(16px);border-right:1px solid rgba(255,255,255,.14);padding:calc(env(safe-area-inset-top) + 18px) 16px calc(env(safe-area-inset-bottom) + 18px);color:#f5f7ff;display:flex;flex-direction:column;gap:14px}",
    "#zi-drawer.open{transform:none;box-shadow:24px 0 60px rgba(0,0,0,.55)}",
    "#zi-avatar{width:92px;height:92px;border-radius:26px;object-fit:cover;box-shadow:0 12px 34px rgba(0,0,0,.5)}",
    "#zi-drawer h2{font-size:24px;margin:0}",
    "#zi-estado{color:#c3cdf5;font-size:14px;line-height:1.4}",
    ".zi-menu{display:flex;flex-direction:column;gap:8px;margin-top:6px}",
    ".zi-item{border:0;border-radius:16px;padding:15px 16px;background:rgba(255,255,255,.09);color:#fff;font-size:16px;font-weight:700;text-align:left}",
    "#zi-scrim{position:fixed;inset:0;z-index:55;background:rgba(0,0,0,.45);display:none}",
    "#zi-scrim.open{display:block}",
    ".zi-painel{display:none;background:rgba(255,255,255,.07);border-radius:16px;padding:12px;font-size:14px;line-height:1.45;color:#dbe4ff;white-space:pre-wrap;word-break:break-word}",
    ".zi-painel.open{display:block}",
    ".zi-painel button{border:0;border-radius:999px;padding:10px 14px;background:#ffd84d;color:#141414;font-weight:800;margin:8px 6px 0 0}",
    ".zi-painel input{width:100%;box-sizing:border-box;margin-top:8px;border:0;border-radius:10px;padding:10px;font-size:15px}",
    "#zi-mini{position:fixed;z-index:49;left:10px;bottom:calc(env(safe-area-inset-bottom) + 70px);width:52px;height:52px;border-radius:16px;object-fit:cover;border:2px solid rgba(255,216,77,.8);box-shadow:0 10px 26px rgba(0,0,0,.5)}"
  ].join("\n");

  function el(tag, id, text, label) {
    var e = document.createElement(tag);
    if (id) e.id = id;
    if (text) e.textContent = text;
    if (label) e.setAttribute("aria-label", label);
    return e;
  }
  function dispatch(text) {
    if (window.ZeusVozBackground && window.ZeusVozBackground.dispatch) {
      window.ZeusVozBackground.dispatch(text);
    } else {
      window.dispatchEvent(new CustomEvent("zeus:voice-transcript",
        { detail: { id: Date.now(), text: text, source: "interface" } }));
    }
  }

  /* --- Anteninha Wi-Fi (item 32): funções puras testáveis --- */
  function classificarLatencia(ms) {
    if (ms == null || !isFinite(ms)) return "sem resposta";
    if (ms < 150) return "boa";
    if (ms < 400) return "ok";
    return "lenta";
  }
  function validarAlvo(url) {
    try {
      var u = new URL(String(url || "").trim());
      if (u.protocol !== "https:") return null;
      return u.href;
    } catch (e) { return null; }
  }
  function resumoRede() {
    var linhas = ["Rede: " + (navigator.onLine ? "online" : "offline")];
    var c = navigator.connection || navigator.mozConnection ||
      navigator.webkitConnection;
    if (c) {
      if (c.effectiveType) linhas.push("Tipo estimado: " + c.effectiveType);
      if (c.downlink) linhas.push("Download estimado: " + c.downlink + " Mb/s");
      if (c.rtt != null) linhas.push("RTT estimado: " + c.rtt + " ms");
      if (c.saveData) linhas.push("Economia de dados: ligada");
    } else {
      linhas.push("Tipo/velocidade: o iPhone não informa ao PWA.");
    }
    return linhas.join("\n");
  }
  function medirUmaVez() {
    var t0 = performance.now();
    return fetch("./zeus-app.webmanifest?wifi=" + Date.now(),
      { cache: "no-store" }).then(function () {
        return performance.now() - t0;
      });
  }
  function varrerRede(saida) {
    if (!navigator.onLine) {
      saida.textContent = "Offline agora. Confira o Wi-Fi do iPhone.";
      return Promise.resolve(null);
    }
    saida.textContent = "Varrendo a conexão deste aparelho…";
    var tempos = [];
    var cadeia = Promise.resolve();
    [1, 2, 3].forEach(function () {
      cadeia = cadeia.then(medirUmaVez).then(function (ms) {
        tempos.push(ms);
      }).catch(function () {});
    });
    return cadeia.then(function () {
      if (!tempos.length) {
        saida.textContent = resumoRede() +
          "\nSonda: sem resposta (rede caiu ou bloqueou).";
        return null;
      }
      tempos.sort(function (a, b) { return a - b; });
      var med = Math.round(tempos[Math.floor(tempos.length / 2)]);
      saida.textContent = resumoRede() + "\nLatência mediana: " + med +
        " ms (" + classificarLatencia(med) + ", " + tempos.length +
        " sondas)." +
        "\nLimite honesto iPhone/PWA: não lista SSIDs nem aparelhos " +
        "da rede local.";
      return med;
    });
  }
  function testarAlvo(url, saida) {
    var alvo = validarAlvo(url);
    if (!alvo) {
      saida.textContent = "Alvo inválido: use https:// do seu aparelho/" +
        "roteador (http é bloqueado pelo iPhone numa página https).";
      return Promise.resolve(false);
    }
    var ctrl = ("AbortController" in window) ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, 4000) : null;
    var t0 = performance.now();
    return fetch(alvo, { mode: "no-cors", cache: "no-store",
      signal: ctrl ? ctrl.signal : undefined }).then(function () {
        if (timer) clearTimeout(timer);
        saida.textContent = "Alvo respondeu em " +
          Math.round(performance.now() - t0) + " ms: " + alvo;
        return true;
      }).catch(function () {
        if (timer) clearTimeout(timer);
        saida.textContent = "Alvo sem resposta em 4s (fora do ar, " +
          "bloqueado ou certificado): " + alvo;
        return false;
      });
  }
  window.ZeusWifi = { classificarLatencia: classificarLatencia,
    validarAlvo: validarAlvo, resumoRede: resumoRede,
    varrerRede: varrerRede, testarAlvo: testarAlvo };
  function build() {
    var style = el("style"); style.textContent = css; document.head.appendChild(style);

    /* Avatar mini persistente na lateral (não some ao fechar conversa). */
    var mini = el("img", "zi-mini", null, "Zeus");
    mini.src = "./zeus-icon-192.png"; mini.alt = "Zeus";
    document.body.appendChild(mini);

    /* Lateral dois pontinhos: só Spotify + teste de chave. */
    var scrim = el("div", "zi-scrim");
    var drawer = el("aside", "zi-drawer");
    var avatar = el("img", "zi-avatar"); avatar.src = "./zeus-icon-512.png"; avatar.alt = "Zeus";
    var titulo = el("h2", null, "Zeus");
    var estado = el("div", "zi-estado", "Seu agente, Danilo. Toque no telefone e fale comigo.");
    var menu = el("nav"); menu.className = "zi-menu";
    var spotify = el("button", "zi-spotify", "🎵 Spotify", "Abrir Spotify");
    spotify.className = "zi-item"; spotify.type = "button";
    spotify.addEventListener("click", function () {
      dispatch("abrir Spotify");
      window.open("https://open.spotify.com/", "_blank", "noopener");
    });
    var chave = el("button", "zi-chave", "🔑 Teste de chave", "Teste de chave");
    chave.className = "zi-item"; chave.type = "button";
    chave.addEventListener("click", function () {
      fechar(); dispatch("teste de chave");
    });
    /* Item 31/32 (Danilo 17/12): Conectores e Wi-Fi dentro do menu (=),
       nunca soltos na interface. Sem segredo: só nomes/status de rede. */
    var conectores = el("button", "zi-conectores", "🔌 Conectores", "Conectores");
    conectores.className = "zi-item"; conectores.type = "button";
    var painelCon = el("div", "zi-painel-conectores");
    painelCon.className = "zi-painel";
    painelCon.textContent = "Spotify · GitHub · Slack (#zeus) · Telegram · " +
      "Google · Tavily (busca) · Clima · Memória B2/R2\n" +
      "Status real (conectado ou não, sem mostrar segredo) fica na aba " +
      "Conectores do app e no Telegram falando: conectores. " +
      "Já conectado não pede login de novo.";
    conectores.addEventListener("click", function () {
      painelCon.classList.toggle("open"); dispatch("conectores");
    });
    var wifi = el("button", "zi-wifi", "📶 Wi-Fi", "Wi-Fi");
    wifi.className = "zi-item"; wifi.type = "button";
    var painelWifi = el("div", "zi-painel-wifi");
    painelWifi.className = "zi-painel";
    var wifiStatus = el("div", "zi-wifi-status", "Anteninha pronta. Toque em Varrer rede.");
    var wifiBtn = el("button", "zi-wifi-varrer", "Varrer rede", "Varrer rede");
    wifiBtn.type = "button";
    var wifiAlvo = el("input", "zi-wifi-alvo", null, "Alvo na sua rede (https)");
    wifiAlvo.placeholder = "Alvo seu (opcional): https://192.168.0.1";
    var wifiAlvoBtn = el("button", "zi-wifi-testar", "Testar alvo", "Testar alvo");
    wifiAlvoBtn.type = "button";
    painelWifi.appendChild(wifiStatus); painelWifi.appendChild(wifiBtn);
    painelWifi.appendChild(wifiAlvo); painelWifi.appendChild(wifiAlvoBtn);
    wifi.addEventListener("click", function () {
      painelWifi.classList.toggle("open"); atualizarWifi();
    });
    wifiBtn.addEventListener("click", function () { varrerRede(wifiStatus); });
    wifiAlvoBtn.addEventListener("click", function () {
      testarAlvo(wifiAlvo.value, wifiStatus);
    });
    window.addEventListener("online", atualizarWifi);
    window.addEventListener("offline", atualizarWifi);
    function atualizarWifi() {
      wifiStatus.textContent = resumoRede() +
        "\nLimite honesto iPhone/PWA: não lista SSIDs nem aparelhos da " +
        "rede local — isso o iOS só libera p/ app nativo/roteador/Tailscale. " +
        "Aqui varre a conexão deste aparelho e testa alvo seu em https.";
    }
    menu.appendChild(spotify); menu.appendChild(conectores);
    menu.appendChild(painelCon); menu.appendChild(wifi);
    menu.appendChild(painelWifi); menu.appendChild(chave);
    drawer.appendChild(avatar); drawer.appendChild(titulo);
    drawer.appendChild(estado); drawer.appendChild(menu);
    document.body.appendChild(scrim); document.body.appendChild(drawer);

    function abrir() { drawer.classList.add("open"); scrim.classList.add("open"); }
    function fechar() { drawer.classList.remove("open"); scrim.classList.remove("open"); }
    scrim.addEventListener("click", fechar);
    mini.addEventListener("click", abrir);

    /* Barra inferior igual Muse: .. | texto | mic | telefone voz | enviar */
    var bar = el("div", "zi-bar");
    var dots = el("button", "zi-dots", "⋮", "Menu lateral");
    dots.className = "zi-btn"; dots.type = "button";
    dots.addEventListener("click", abrir);
    var input = el("input", "zi-input", null, "Mensagem para o Zeus");
    input.placeholder = "Fale com o Zeus…"; input.autocomplete = "off";
    var mic = el("button", "zi-mic", "🎙️", "Comando de voz");
    mic.className = "zi-btn"; mic.type = "button";
    var fone = el("button", "zi-voz", "📞", "Conversar por voz");
    fone.className = "zi-btn"; fone.type = "button";
    var send = el("button", "zi-send", "↑", "Enviar");
    send.className = "zi-btn"; send.type = "button";

    function enviar() {
      var t = input.value.trim(); if (!t) return;
      input.value = ""; dispatch(t);
    }
    send.addEventListener("click", enviar);
    input.addEventListener("keydown", function (e) { if (e.key === "Enter") enviar(); });

    function alternarVoz() {
      var v = window.ZeusVozBackground;
      if (!v) { estado.textContent = "Voz carregando… toque de novo."; return; }
      if (v.isArmed()) { v.disarm(); fone.classList.remove("on"); mic.classList.remove("on"); }
      else { v.arm(); fone.classList.add("on"); mic.classList.add("on"); }
    }
    mic.addEventListener("click", alternarVoz);
    fone.addEventListener("click", alternarVoz);

    [dots, input, mic, fone, send].forEach(function (n) { bar.appendChild(n); });
    document.body.appendChild(bar);
    window.ZeusInterface = { abrirMenu: abrir, fecharMenu: fechar, enviar: dispatch };
  }
  if (document.body) build();
  else document.addEventListener("DOMContentLoaded", build);
})();
/* Avatar: só Zeus principal aparece; outros avatares ocultos/ociosos.
 * Movimentos fluidos (cabelo/braço/dedos via balanço CSS), bravo em
 * pergunta tosca repetida, sentar tomar cervejinha com braço real. */
(function(){var s=document.createElement("style");s.textContent=
"[class*=avatar]:not(#zi-mini):not(#zi-avatar),img[alt*=avatar i]:not(#zi-mini):not(#zi-avatar){display:none!important}"+
"@keyframes zi-balanco{0%,100%{transform:rotate(-2deg) translateY(0)}50%{transform:rotate(2deg) translateY(-3px)}}"+
"#zi-mini,#zi-avatar{animation:zi-balanco 3.2s ease-in-out infinite;transform-origin:50% 85%}"+
"#zi-mini.bravo,#zi-avatar.bravo{filter:saturate(1.6) hue-rotate(-18deg);animation-duration:.7s}"+
"#zi-mini.cerveja{transform:rotate(-7deg) translateY(4px)}";
document.head.appendChild(s);
var tosca=0;
window.addEventListener("zeus:voice-transcript",function(e){
 var t=((e.detail&&e.detail.text)||"").toLowerCase();
 var mini=document.getElementById("zi-mini");
 if(!mini)return;
 if(/cervej|sentar|descans/.test(t)){mini.classList.add("cerveja");mini.title="Zeus sentado tomando cervejinha 🍺";}
 if(/^(oi|quem e voce|quem é você)\??$/.test(t.trim())){tosca++;if(tosca>=3){mini.classList.add("bravo");setTimeout(function(){mini.classList.remove("bravo");tosca=0;},4000);}}
});})();
