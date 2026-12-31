// Record 64: JS runtime smoke test for ZiMiL's own UI scripts.
// node --check only proves SYNTAX; this harness loads each script in a
// VM with a fake DOM and fires DOMContentLoaded/load + early timers,
// catching load-time ReferenceErrors (e.g. a helper used outside the
// scope that defined it — the /hub bug Claude found by clicking).
// Usage: node scripts/js_runtime_smoke.js ui/app.js ui/zimil-v2.js ...
// Prints "OK <file>" or "RUNTIME-ERROR <file> :: <message>" per file.
const fs = require('fs');
const vm = require('vm');

process.on('unhandledRejection', () => {});

function anyObj() {
  const f = function () { return anyObj(); };
  return new Proxy(f, {
    get(t, p) {
      if (p === Symbol.toPrimitive) return () => '';
      if (p === 'then') return undefined;
      if (p === 'length') return 0;
      return anyObj();
    },
    set() { return true; },
    apply() { return anyObj(); },
    has() { return true; },
  });
}

function fakeEl() {
  return {
    style: {}, dataset: {}, children: [], childNodes: [],
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    addEventListener() {}, removeEventListener() {},
    appendChild(c) { return c; }, prepend() {}, remove() {}, click() {}, focus() {}, blur() {},
    setAttribute() {}, getAttribute() { return null; }, removeAttribute() {},
    querySelector() { return null; }, querySelectorAll() { return []; },
    closest() { return null; },
    getBoundingClientRect() { return { width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0 }; },
    getContext() { return anyObj(); }, toDataURL() { return ''; },
    textContent: '', innerHTML: '', value: '', checked: false, disabled: false,
    scrollTop: 0, scrollLeft: 0, scrollHeight: 0, clientHeight: 0, offsetHeight: 0, offsetWidth: 0,
  };
}

let domReadyHandlers = [];
let loadHandlers = [];
let timers = [];

const documentFake = {
  getElementById: () => fakeEl(),
  querySelector: () => fakeEl(),
  querySelectorAll: () => [],
  getElementsByTagName: () => [],
  getElementsByClassName: () => [],
  createElement: () => fakeEl(),
  createElementNS: () => fakeEl(),
  addEventListener: (ev, fn) => {
    if (ev === 'DOMContentLoaded') domReadyHandlers.push(fn);
    else if (ev === 'load') loadHandlers.push(fn);
  },
  removeEventListener() {},
  body: fakeEl(), head: fakeEl(), documentElement: fakeEl(),
  readyState: 'complete',
  hidden: false, visibilityState: 'visible',
  cookie: '',
};

const sandbox = {
  console,
  document: documentFake,
  navigator: {
    userAgent: 'node-smoke', onLine: true, vibrate() {},
    mediaDevices: { getUserMedia: async () => anyObj(), enumerateDevices: async () => [] },
    clipboard: { writeText: async () => {} }, serviceWorker: undefined,
  },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  location: { href: 'http://localhost/', pathname: '/', search: '', hash: '', reload() {}, assign() {}, replace() {} },
  history: { pushState() {}, replaceState() {} },
  fetch: async () => ({ ok: true, status: 200, json: async () => ({}), text: async () => '', blob: async () => ({}) }),
  setTimeout: (fn) => { timers.push(fn); return timers.length; },
  clearTimeout() {}, setInterval: () => 0, clearInterval() {},
  requestAnimationFrame: () => 0, cancelAnimationFrame() {},
  URL: { createObjectURL: () => 'blob:smoke', revokeObjectURL() {} },
  Audio: function () { return anyObj(); },
  SpeechSynthesisUtterance: function () { return anyObj(); },
  speechSynthesis: { getVoices: () => [], speak() {}, cancel() {}, addEventListener() {} },
  alert() {}, confirm: () => true, prompt: () => null,
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
  matchMedia: () => ({ matches: false, addEventListener() {}, addListener() {} }),
  CustomEvent: function (t, o) { this.type = t; Object.assign(this, o || {}); },
  Event: function (t) { this.type = t; },
  MutationObserver: function () { return { observe() {}, disconnect() {} }; },
  IntersectionObserver: function () { return { observe() {}, disconnect() {} }; },
  ResizeObserver: function () { return { observe() {}, disconnect() {} }; },
  AbortController: class { constructor() { this.signal = {}; } abort() {} },
  Blob: class {}, FileReader: class { readAsText() {} },
  FormData: class { append() {} },
  XMLHttpRequest: function () { return anyObj(); },
  WebSocket: function () { return anyObj(); },
  Image: function () { return anyObj(); },
  HTMLElement: function () {},
  caches: {
    open: async () => ({ put() {}, match: async () => undefined, keys: async () => [] }),
    match: async () => undefined, keys: async () => [], delete: async () => true,
  },
  crypto: { randomUUID: () => 'smoke-id', getRandomValues: (a) => a },
  performance: { now: () => 0 },
  devicePixelRatio: 1, innerWidth: 390, innerHeight: 844,
  addEventListener: (ev, fn) => {
    if (ev === 'DOMContentLoaded') domReadyHandlers.push(fn);
    else if (ev === 'load') loadHandlers.push(fn);
  },
  removeEventListener() {},
  dispatchEvent() { return true; },
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
sandbox.self = sandbox;

function runFile(path) {
  domReadyHandlers = []; loadHandlers = []; timers = [];
  const errors = [];
  let code;
  try { code = fs.readFileSync(path, 'utf8'); } catch (e) { return ['cannot read file']; }
  const ctx = vm.createContext(sandbox);
  try {
    vm.runInContext(code, ctx, { filename: path, timeout: 4000 });
  } catch (e) {
    errors.push(String((e && e.message) || e).slice(0, 220));
    return errors;
  }
  const fns = domReadyHandlers.concat(loadHandlers);
  for (const fn of fns.slice(0, 40)) {
    try { fn({ type: 'smoke', target: documentFake, preventDefault() {} }); }
    catch (e) { errors.push(String((e && e.message) || e).slice(0, 220)); }
  }
  for (const fn of timers.slice(0, 25)) {
    try { fn(); }
    catch (e) { errors.push(String((e && e.message) || e).slice(0, 220)); }
  }
  return errors;
}

(async () => {
  for (const f of process.argv.slice(2)) {
    const errs = runFile(f);
    if (errs.length) console.log('RUNTIME-ERROR ' + f + ' :: ' + errs[0]);
    else console.log('OK ' + f);
  }
  await new Promise((r) => setTimeout(r, 60));
  process.exit(0);
})();
