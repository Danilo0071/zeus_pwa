// Harness temporario para provar o player de voz do zeus-app-fix.js no Node.
const fs = require('fs');
const vm = require('vm');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const code = fs.readFileSync(path.join(ROOT, 'zeus-app-fix.js'), 'utf8');

const events = [];
const ttsRequests = [];
const warnings = [];
const audioInstances = [];
let fetchDelayFor = null; // function(text) -> ms

function now() { return Date.now(); }

class FakeElement {
  constructor(tag) {
    this.tagName = (tag || 'div').toUpperCase();
    this.style = {};
    this.dataset = {};
    this.textContent = '';
    this.innerHTML = '';
    this.value = '';
    this.children = [];
    this.classList = {
      _s: new Set(),
      add: (...c) => c.forEach(x => this.classList._s.add(x)),
      remove: (...c) => c.forEach(x => this.classList._s.delete(x)),
      toggle: (c, f) => { const on = f === undefined ? !this.classList._s.has(c) : !!f; on ? this.classList._s.add(c) : this.classList._s.delete(c); return on; },
      contains: (c) => this.classList._s.has(c),
    };
  }
  appendChild(c) { this.children.push(c); return c; }
  setAttribute() {}
  getAttribute() { return null; }
  removeAttribute() {}
  addEventListener() {}
  removeEventListener() {}
  querySelector() { return null; }
  querySelectorAll() { return []; }
  closest() { return null; }
  remove() {}
  focus() {}
  select() {}
  dispatchEvent() { return true; }
}

class FakeHTMLMediaElement extends FakeElement {}
FakeHTMLMediaElement.prototype.play = function () { return this._playImpl(); };

class FakeMediaElement extends FakeHTMLMediaElement {
  constructor(tag) {
    super(tag || 'audio');
    this._src = '';
    this._muted = false;
    this._volume = 1;
    this._playbackRate = 1;
    this.paused = true;
    this.ended = false;
    this.currentTime = 0;
    this.duration = 10;
    this.error = null;
    this.networkState = 1;
    this.readyState = 4;
    this._on = {};
    ['onplaying', 'onended', 'onerror', 'onloadedmetadata'].forEach(n => { this._on[n] = null; });
    audioInstances.push(this);
  }
  get src() { return this._src; }
  set src(v) {
    const antigo = this._src;
    this._src = String(v || '');
    if (windowPlaying === this) windowPlaying = null;
    this.paused = true;
    this.ended = false;
    this.currentTime = 0;
    events.push({ t: now(), ev: 'src', de: antigo, para: this._src });
  }
  get muted() { return this._muted; }
  set muted(v) { this._muted = !!v; }
  get volume() { return this._volume; }
  set volume(v) { this._volume = Number(v); }
  get playbackRate() { return this._playbackRate; }
  set playbackRate(v) { this._playbackRate = Number(v); }
  get onplaying() { return this._on.onplaying; }
  set onplaying(v) { this._on.onplaying = v; }
  get onended() { return this._on.onended; }
  set onended(v) { this._on.onended = v; }
  get onerror() { return this._on.onerror; }
  set onerror(v) { this._on.onerror = v; }
  get onloadedmetadata() { return this._on.onloadedmetadata; }
  set onloadedmetadata(v) { this._on.onloadedmetadata = v; }
  setAttribute(n, v) { if (n === 'src') this.src = v; }
  removeAttribute(n) { if (n === 'src') this.src = ''; }
  load() { events.push({ t: now(), ev: 'load', src: this._src }); }
  pause() {
    if (!this.paused) events.push({ t: now(), ev: 'pause', src: this._src });
    this.paused = true;
    if (windowPlaying === this) windowPlaying = null;
  }
  finish() {
    this.ended = true;
    this.paused = true;
    if (windowPlaying === this) windowPlaying = null;
    events.push({ t: now(), ev: 'ended', src: this._src });
    if (this.onended) this.onended();
  }
  _playImpl() {
    if (windowPlaying && windowPlaying !== this && !windowPlaying.paused) {
      events.push({ t: now(), ev: 'SOBREPOSICAO', src: this._src, outro: windowPlaying._src });
    }
    if (windowPlaying === this && !this.paused) {
      // replay do mesmo elemento enquanto ja tocava
    }
    windowPlaying = this;
    this.paused = false;
    this.ended = false;
    events.push({ t: now(), ev: 'play', src: this._src, volume: this._volume, muted: this._muted });
    const self = this;
    setTimeout(function () {
      if (self.paused) return;
      if (self.onplaying) self.onplaying();
    }, 0);
    return Promise.resolve();
  }
}

let windowPlaying = null;

const player = new FakeMediaElement('audio');
player.id = 'vozPlayer';

const documentMock = {
  hidden: false,
  head: new FakeElement('head'),
  body: new FakeElement('body'),
  documentElement: new FakeElement('html'),
  createElement: function (tag) { return tag === 'audio' ? new FakeMediaElement('audio') : new FakeElement(tag); },
  getElementById: function (id) {
    if (id === 'vozPlayer') return player;
    return null;
  },
  querySelector: function () { return null; },
  querySelectorAll: function () { return []; },
  addEventListener: function () {},
  removeEventListener: function () {},
};

const windowListeners = {};
const storage = { zeusAppToken: 'tok-v107', zeusAppUrl: 'https://servidor.teste' };

class FakeUtterance {
  constructor(text) { this.text = String(text || ''); this.volume = 1; }
}

const speechSynthesis = {
  speaking: false,
  pending: false,
  paused: false,
  onvoiceschanged: null,
  getVoices: function () { return []; },
  speak: function () {},
  cancel: function () {},
  resume: function () {},
};

function respostaJson(obj) {
  return Promise.resolve({
    ok: true, status: 200,
    json: function () { return Promise.resolve(obj); },
    text: function () { return Promise.resolve(JSON.stringify(obj)); },
  });
}

function fetchMock(url, opts) {
  opts = opts || {};
  const u = String(url || '');
  if (u.indexOf('/tts') >= 0) {
    let body = {};
    try { body = JSON.parse(opts.body || '{}'); } catch (e) {}
    const texto = String(body.texto || '');
    ttsRequests.push({ t: now(), texto: texto, prioridade: !!body.prioridade });
    const atraso = fetchDelayFor ? fetchDelayFor(texto) : 0;
    return new Promise(function (res) {
      setTimeout(function () {
        const bytes = Buffer.concat([Buffer.from('ID3'), Buffer.alloc(2048, 1)]);
        const blob = new Blob([bytes], { type: 'audio/mpeg' });
        res({
          ok: true, status: 200,
          blob: function () { return Promise.resolve(blob); },
          json: function () { return Promise.resolve({}); },
        });
      }, atraso);
    });
  }
  if (u.indexOf('/telemetria') >= 0) return respostaJson({ ok: true });
  return respostaJson({});
}

class FakeBlob {
  constructor(partes, opts) { this._b = new Blob(partes, opts); this.type = (opts && opts.type) || ''; this.size = this._b.size; }
  slice(a, b) { const s = this._b.slice(a, b); return { arrayBuffer: function () { return s.arrayBuffer(); }, size: s.size, type: s.type }; }
  arrayBuffer() { return this._b.arrayBuffer(); }
}

let blobSeq = 0;
const URLMock = {
  createObjectURL: function () { blobSeq++; return 'blob:teste-' + blobSeq; },
  revokeObjectURL: function () {},
};

const context = {
  window: null,
  document: documentMock,
  navigator: { userAgent: 'node', audioSession: { type: '' }, mediaDevices: {} },
  localStorage: {
    getItem: function (k) { return Object.prototype.hasOwnProperty.call(storage, k) ? storage[k] : null; },
    setItem: function (k, v) { storage[k] = String(v); },
    removeItem: function (k) { delete storage[k]; },
  },
  sessionStorage: { getItem: function () { return null; }, setItem: function () {}, removeItem: function () {} },
  location: { href: 'https://app.teste/', replace: function () {} },
  fetch: fetchMock,
  Blob: FakeBlob,
  URL: URLMock,
  HTMLMediaElement: FakeHTMLMediaElement,
  Audio: function () { return new FakeMediaElement('audio'); },
  SpeechSynthesisUtterance: FakeUtterance,
  speechSynthesis: speechSynthesis,
  console: { log: function () {}, warn: function () { warnings.push([].slice.call(arguments)); }, error: function () { warnings.push([].slice.call(arguments)); } },
  setTimeout: setTimeout,
  clearTimeout: clearTimeout,
  setInterval: function () { return 0; }, // timers eternos nao interessam ao teste
  clearInterval: function () {},
  AbortController: AbortController,
  AbortSignal: AbortSignal,
  Promise: Promise,
  Date: Date,
  Math: Math,
  JSON: JSON,
  String: String,
  Number: Number,
  Object: Object,
  Array: Array,
  Error: Error,
  Event: function (t) { this.type = t; },
  requestAnimationFrame: function () { return 0; },
  addEventListener: function (tipo, fn) { (windowListeners[tipo] = windowListeners[tipo] || []).push(fn); },
  removeEventListener: function () {},
  dispatchEvent: function () {},
};
context.window = context;
context.self = context;
context.globalThis = context;

vm.createContext(context);
vm.runInContext(code, context, { filename: 'zeus-app-fix.js' });

function fire(tipo, ev) {
  (windowListeners[tipo] || []).forEach(function (fn) { fn(ev || {}); });
}

function esperar(cond, ms) {
  ms = ms || 3000;
  const inicio = Date.now();
  return new Promise(function (res, rej) {
    (function tick() {
      let v = false;
      try { v = cond(); } catch (e) {}
      if (v) return res(v);
      if (Date.now() - inicio > ms) return rej(new Error('timeout esperando condicao'));
      setTimeout(tick, 5);
    })();
  });
}

function dormir(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

const FALA_A = 'um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove vinte vinte e um vinte e dois vinte e tres vinte e quatro vinte e cinco';
const FALA_B = 'resposta nova curta que chega depois';
const FALA_C = 'um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove vinte vinte e um vinte e dois vinte e tres vinte e quatro vinte e cinco vinte e seis';
const FALA_D = 'outra resposta nova que chega enquanto a antiga ainda baixa';
const FALA_E = 'alfa beta gama delta epsilon zeta eta teta iota kappa lambda mi nu xi omicron pi ro sigma tau upsilon fi chi psi omega alfa beta gama delta epsilon zeta eta teta';

async function cenario1_fila_em_ordem_sem_sobrepor() {
  events.length = 0; ttsRequests.length = 0; audioInstances.length = 0;
  fire('pointerdown', { target: { closest: function () { return null; } } });
  const u = new FakeUtterance(FALA_A);
  context.__zeusFixFalar(FALA_A);
  await esperar(function () { return events.filter(e => e.ev === 'play').length >= 1; });
  // termina cada pedaco em ordem; entre um e outro so pode existir UM tocando
  let tocados = 0;
  for (let i = 0; i < 12; i++) {
    await esperar(function () { return events.filter(e => e.ev === 'play').length > tocados; });
    const playAtual = events.filter(e => e.ev === 'play')[tocados];
    if (playAtual.volume !== 1 || playAtual.muted !== false) throw new Error('volume/mute errado ' + JSON.stringify(playAtual));
    tocados++;
    player.finish();
    await dormir(60);
    const playsAgora = events.filter(e => e.ev === 'play').length;
    if (playsAgora === tocados && tocados >= 2) {
      // pode estar esperando o proximo fetch: espera mais um pouco
      await dormir(120);
      if (events.filter(e => e.ev === 'play').length === tocados) break;
    }
  }
  const pedacos = ttsRequests.map(r => r.texto);
  if (pedacos.length < 3) throw new Error('esperava >=3 pedacos, veio ' + JSON.stringify(pedacos));
  await esperar(function () { return player.paused; });
  const sobre = events.filter(e => e.ev === 'SOBREPOSICAO');
  if (sobre.length) throw new Error('sobreposicao: ' + JSON.stringify(sobre));
  if (audioInstances.length !== 0) throw new Error('criou ' + audioInstances.length + ' elementos de audio novos');
  const plays = events.filter(e => e.ev === 'play');
  // cada pedaco pedido foi tocado uma vez, na mesma ordem (fila encadeada)
  if (plays.length !== pedacos.length) throw new Error('tocou ' + plays.length + ' de ' + pedacos.length + ' pedacos: ' + JSON.stringify(pedacos));
  const srcs = plays.map(p => p.src);
  if (new Set(srcs).size !== srcs.length) throw new Error('tocou o mesmo src 2x: ' + JSON.stringify(srcs));
  return { pedacos: pedacos.length, plays: plays.length, requests: pedacos };
}

async function cenario2_fala_nova_cancela_antiga() {
  try { context.__zeusFixInterromperFala(); } catch (e) {}
  events.length = 0; ttsRequests.length = 0; audioInstances.length = 0;
  fetchDelayFor = function (texto) { return texto.indexOf('um dois') === 0 ? 30 : 0; };
  context.__zeusFixFalar(FALA_C);
  await esperar(function () { return events.filter(e => e.ev === 'play').length >= 1; });
  const srcAntigo = player.src;
  // nova fala enquanto a antiga toca
  context.__zeusFixFalar(FALA_B);
  await esperar(function () { return events.some(e => e.ev === 'play' && e.src !== srcAntigo); });
  const idxPause = events.findIndex(e => e.ev === 'pause' || (e.ev === 'src' && e.para === ''));
  const idxNovoPlay = events.findIndex(e => e.ev === 'play' && e.src !== srcAntigo);
  if (idxPause < 0) throw new Error('antiga nao foi pausada/descartada');
  if (!(idxPause < idxNovoPlay)) throw new Error('tocou a nova antes de parar a antiga');
  const sobre = events.filter(e => e.ev === 'SOBREPOSICAO');
  if (sobre.length) throw new Error('sobreposicao na fala nova: ' + JSON.stringify(sobre));
  if (audioInstances.length !== 0) throw new Error('criou ' + audioInstances.length + ' elementos de audio novos');
  return { parouAntes: true, novoSrc: player.src };
}

async function cenario3_antiga_em_voo_nao_toca() {
  try { context.__zeusFixInterromperFala(); } catch (e) {}
  events.length = 0; ttsRequests.length = 0; audioInstances.length = 0;
  fetchDelayFor = function (texto) { return texto.indexOf('alfa') === 0 ? 120 : 0; };
  context.__zeusFixFalar(FALA_E); // texto novo: fica baixando de verdade
  await dormir(10);
  context.__zeusFixFalar(FALA_D);
  await esperar(function () { return events.filter(e => e.ev === 'play').length >= 1; });
  const srcB = player.src;
  await dormir(200); // deixa o fetch antigo resolver
  const plays = events.filter(e => e.ev === 'play');
  if (plays.length !== 1) throw new Error('fala antiga em voo tambem tocou: ' + JSON.stringify(plays));
  if (player.src !== srcB) throw new Error('src trocou pela fala antiga');
  const sobre = events.filter(e => e.ev === 'SOBREPOSICAO');
  if (sobre.length) throw new Error('sobreposicao');
  return { tocouSoNova: true };
}

(async function () {
  try {
    const r1 = await cenario1_fila_em_ordem_sem_sobrepor();
    const r2 = await cenario2_fala_nova_cancela_antiga();
    const r3 = await cenario3_antiga_em_voo_nao_toca();
    console.log(JSON.stringify({ ok: true, r1, r2, r3, warnings: warnings.slice(0, 5).map(w => w.join(' ')) }));
    process.exit(0);
  } catch (e) {
    console.error('FALHOU: ' + (e && e.stack || e));
    console.error('events=' + JSON.stringify(events));
    console.error('requests=' + JSON.stringify(ttsRequests));
    console.error('warnings=' + JSON.stringify(warnings.slice(0, 10)));
    process.exit(1);
  }
})();
