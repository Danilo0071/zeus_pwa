/* Zeus — voz em segundo plano (máximo possível num PWA iPhone).
 *
 * O que isto faz de verdade:
 *  - Wake word "Zeus": escuta contínua (SpeechRecognition pt-BR) e só
 *    despacha o comando depois da palavra de ativação.
 *  - MediaSession: metadados + play/pause/stop na tela bloqueada.
 *  - Áudio keepalive em loop (silêncio) p/ manter a sessão de áudio viva.
 *  - Wake Lock enquanto visível + retomada em visibilitychange/pageshow/focus.
 *  - Service worker (zeus-sw.js): cache da casca + notificação do comando.
 *  - Fila local + postMessage p/ o iframe do app (transcrição não se perde).
 *
 * Limite honesto do iOS: PWA não tem microfone em segundo plano como app
 * nativo. Com tela bloqueada/app minimizado o iOS pode suspender o JS e o
 * reconhecimento; o keepalive + MediaSession seguram o áudio e os controles,
 * e a escuta retoma sozinha ao voltar. Não é o mesmo que o app nativo.
 */
(function () {
  "use strict";
  var WAKE = /\bzeus\b[,:]?\s*/i;
  var SILENCE_MS = 1600;
  var armed = false, rec = null, wakeLock = null, buffer = "", silenceTimer = null;
  var restartTimer = null, backoff = 300, keepalive = null, statusEl = null, btn = null;


  /* Danilo 30/12: interim do iPhone vinha somado (snapshot sobre
     snapshot) e a frase repetia os pedacos. Limpa: fica so a ultima
     versao completa da frase, sem repetir prefixo nem palavra. */
  function limparTranscricao(t) {
    var s = String(t || "").replace(/\s+/g, " ").trim();
    if (!s) return s;
    var palavras = s.split(" ");
    /* snapshots acumulados: a frase final e o maior sufixo do qual
       tudo antes e feito de prefixos dele */
    for (var i = palavras.length - 2; i >= 1; i--) {
      var sufixo = palavras.slice(i), resto = palavras.slice(0, i), ok = true;
      while (resto.length && ok) {
        var k = 0;
        while (k < resto.length && k < sufixo.length &&
               resto[k].toLowerCase() === sufixo[k].toLowerCase()) k++;
        if (!k) { ok = false; break; }
        resto = resto.slice(k);
      }
      if (ok && !resto.length) { s = sufixo.join(" "); break; }
    }
    return s.replace(/\b(\w+)( \1\b)+/gi, "$1").trim();
  }
  function logStatus(t) { if (statusEl) statusEl.textContent = t; }
  function queue(item) {
    try {
      var q = JSON.parse(localStorage.getItem("zeusVozFila") || "[]");
      q.push(item); localStorage.setItem("zeusVozFila", JSON.stringify(q.slice(-20)));
    } catch (e) {}
  }
  function dispatch(text) {
    text = (text || "").trim();
    if (!text) return;
    var item = { id: Date.now(), text: text, source: "voz-background" };
    queue(item);
    var frame = document.getElementById("zeus-frame");
    if (frame && frame.contentWindow) {
      frame.contentWindow.postMessage({ type: "zeus:voice-transcript", value: item }, "*");
    }
    window.dispatchEvent(new CustomEvent("zeus:voice-transcript", { detail: item }));
    var resposta = respostaLocal(text);
    mostrarNoChat(text, resposta);
    /* sem speak da casca: quem fala e a previa, uma voz so */
    logStatus("🟢 Zeus respondeu.");
  }
  function respostaLocal(texto) {
    var t = texto.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim();
    if (/(quem e voce|quem e vc|seu nome|como voce se chama)/.test(t))
      return "Sou o Zeus, seu agente, Danilo. Estou te ouvindo.";
    if (/(que dia|qual dia|qual e o dia|data de hoje|que data|dia e hoje|dia da semana)/.test(t))
      return "Hoje é " + new Date().toLocaleDateString("pt-BR",
        {weekday:"long", day:"numeric", month:"long", year:"numeric"}) + ", Danilo.";
    if (/^(oi|ola|e ai|opa|fala zeus|oi zeus)[.! ]*$/.test(t))
      return "Oi, Danilo! Estou aqui, pode falar.";
    if (/tudo bem|como voce esta/.test(t)) return "Tudo bem, Danilo! E você?";
    if (/que horas|horas sao/.test(t))
      return "Agora são " + new Date().toLocaleTimeString("pt-BR", {hour:"2-digit",minute:"2-digit"}) + ".";
    if (/obrigado|valeu/.test(t)) return "De nada, Danilo!";
    return "Entendi, Danilo: " + texto + ". Já coloquei no chat.";
  }
  function mostrarNoChat(pergunta, resposta) {
    /* Danilo 30/12: conversa DENTRO do quadradinho do chat dele,
       nunca bolha flutuante por cima do painel/botoes. A casca manda
       pra previa (iframe) e ela poe no #chat dela. */
    var msg = { type: "zeus:chat", pergunta: pergunta, resposta: resposta };
    var frame = document.getElementById("zeus-frame");
    if (frame && frame.contentWindow) frame.contentWindow.postMessage(msg, "*");
    window.dispatchEvent(new CustomEvent("zeus:chat", { detail: msg }));
  }
  function speak(t) {
    try {
      if (!("speechSynthesis" in window)) return;
      var u = new SpeechSynthesisUtterance(t);
      u.lang = "pt-BR"; u.rate = 1.05; u.pitch = 0.8;
      window.speechSynthesis.speak(u);
    } catch (e) {}
  }

  /* ---- keepalive: loop de silêncio p/ segurar a sessão de áudio ---- */
  function silentWavUrl() {
    var rate = 8000, secs = 2, n = rate * secs;
    var buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
    function ws(o, s) { for (var i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); }
    ws(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); ws(8, "WAVEfmt ");
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true); ws(36, "data");
    v.setUint32(40, n * 2, true);
    // amostras zeradas = silêncio (volume mínimo, inaudível)
    return URL.createObjectURL(new Blob([buf], { type: "audio/wav" }));
  }
  function startKeepalive() {
    if (!keepalive) {
      keepalive = new Audio(silentWavUrl());
      keepalive.loop = true; keepalive.volume = 0.01;
      keepalive.setAttribute("playsinline", "");
    }
    var p = keepalive.play();
    if (p && p.catch) p.catch(function () {});
    setupMediaSession();
  }
  function stopKeepalive() { if (keepalive) keepalive.pause(); }

  /* ---- MediaSession: controles na tela bloqueada ---- */
  function setupMediaSession() {
    if (!("mediaSession" in navigator)) return;
    try {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: "Zeus — ouvindo você", artist: "Zeus",
        album: "Diga “Zeus” e o comando",
        artwork: [{ src: "./zeus-icon-512.png", sizes: "512x512", type: "image/png" }]
      });
      navigator.mediaSession.playbackState = armed ? "playing" : "paused";
      navigator.mediaSession.setActionHandler("play", function () { arm(); });
      navigator.mediaSession.setActionHandler("pause", function () { disarm(); });
      navigator.mediaSession.setActionHandler("stop", function () { disarm(); });
    } catch (e) {}
  }

  /* ---- Wake Lock (só vale com a tela visível no iOS) ---- */
  function requestWakeLock() {
    if (!("wakeLock" in navigator) || document.visibilityState !== "visible") return;
    navigator.wakeLock.request("screen").then(function (lock) {
      wakeLock = lock;
      lock.addEventListener("release", function () { wakeLock = null; });
    }).catch(function () {});
  }

  /* ---- Reconhecimento com wake word ---- */
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  function armSilence() {
    clearTimeout(silenceTimer);
    silenceTimer = setTimeout(function () {
      var cmd = limparTranscricao(buffer.replace(WAKE, "").trim());
      buffer = "";
      if (cmd) dispatch(cmd);
      else logStatus("🟢 Zeus ouvindo — diga “Zeus” e o comando.");
    }, SILENCE_MS);
  }
  function startRec() {
    if (!armed || !SR) return;
    if (!rec) {
      rec = new SR();
      rec.lang = "pt-BR"; rec.continuous = true; rec.interimResults = true;
      rec.onresult = function (e) {
        backoff = 300;
        var finais = {}, interim = "";
        for (var i = 0; i < e.results.length; i++) {
          var r = e.results[i], t = r[0].transcript;
          if (r.isFinal) finais[i] = t; else interim = t; /* substitui */
        }
        var finalTxt = Object.keys(finais).sort().map(function (k) {
          return finais[k]; }).join(" ");
        var heard = limparTranscricao((finalTxt + " " + interim).trim());
        if (WAKE.test(heard)) {
          buffer = heard; // comando = tudo depois de "Zeus"
          logStatus("🎙️ Zeus acordou — pode falar…");
          armSilence();
        }
      };
      rec.onend = function () { scheduleRestart(); };
      rec.onerror = function (e) {
        if (e.error === "not-allowed" || e.error === "service-not-allowed") {
          logStatus("🔴 Microfone bloqueado. Permita o microfone para o Zeus.");
          disarm(); return;
        }
        scheduleRestart();
      };
    }
    try { rec.start(); } catch (e) { scheduleRestart(); }
  }
  function scheduleRestart() {
    if (!armed) return;
    clearTimeout(restartTimer);
    restartTimer = setTimeout(startRec, backoff);
    backoff = Math.min(5000, backoff * 2);
  }

  function arm() {
    if (!SR) {
      logStatus("🔴 Este aparelho não oferece reconhecimento de voz no navegador. " +
        "No iPhone, abra pelo app instalado e permita o microfone.");
      return;
    }
    armed = true;
    if (btn) { btn.textContent = "⏹️ Parar voz"; btn.classList.add("on"); }
    try { if (navigator.audioSession) navigator.audioSession.type = "play-and-record"; } catch (e) {}
    startKeepalive(); requestWakeLock(); startRec(); setupMediaSession();
    logStatus("🟢 Zeus ouvindo — diga “Zeus” e o comando. " +
      "No iPhone o microfone em segundo plano é limitado pelo iOS: " +
      "minimizado ele pode pausar e retoma sozinho ao voltar.");
  }
  function disarm() {
    armed = false; buffer = "";
    clearTimeout(silenceTimer); clearTimeout(restartTimer);
    try { rec && rec.stop(); } catch (e) {}
    stopKeepalive();
    if (wakeLock) { wakeLock.release().catch(function () {}); wakeLock = null; }
    if (btn) { btn.textContent = "📞 Voz 2º plano"; btn.classList.remove("on"); }
    setupMediaSession();
    logStatus("Voz em segundo plano desligada.");
  }

  /* Retomada: voltar ao app rearma escuta + wake lock + keepalive. */
  function resume() {
    if (!armed) return;
    startKeepalive(); requestWakeLock(); startRec();
  }
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") resume();
    else if (armed) logStatus("🟡 Zeus em segundo plano — áudio segurado; " +
      "o iOS pode pausar o microfone até você voltar.");
  });
  window.addEventListener("pageshow", resume);
  window.addEventListener("focus", resume);

  /* ---- Service worker ---- */
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("./zeus-sw.js").catch(function () {});
  }

  /* ---- UI mínima (não mexe no resto da casca) ---- */
  function buildUi() {
    /* Tela limpa (Danilo 30/12): nenhum botao/status da casca por
       cima. Telefone, mudo e tela secundaria sao os da previa. */
    btn = null; statusEl = null;
  }
  if (document.body) buildUi();
  else document.addEventListener("DOMContentLoaded", buildUi);

  window.ZeusVozBackground = { arm: arm, disarm: disarm, dispatch: dispatch, respostaLocal: respostaLocal,
    isArmed: function () { return armed; }, limparTranscricao: limparTranscricao };
})();
