/* algoreel engine — canvas-first algorithm-replay renderer.
 *
 * Everything visible is drawn on ONE <canvas> (text included), so canvas-only
 * recorders capture the full frame. Honors the web_animation harness contract:
 *   ?autostart=1  ?seed=N  ?hud=0  ?fixedstep=1  ?loop=0  ?music=0  ?t=SEC
 *   window.__start()  window.__READY__  window.__FATAL__
 *   window.__tick(dt)  window.__seek(t)  window.__DURATION__
 *
 * No algorithm runs here. Python ran it at generate time and shipped an event
 * tape plus keyframe snapshots; this file maps frame time to an event index,
 * rebuilds display state from the nearest snapshot, and eases only the CURRENT
 * event by its phase. Motion is therefore a pure function of t — seeks are
 * exact and ?fixedstep=1 is deterministic.
 *
 * applyEvent / initialState / decodeState below mirror algoreel/algos/events.py
 * opcode for opcode. Keep the two in lockstep (tests/test_engine_parity.py runs
 * this file's reducer under node against the Python one).
 *
 * Structure: title card → replay (sort | pathfind | search | nqueens |
 * traverse, one panel per track) → takeaway + statistics outro.
 */
(() => {
'use strict';

const PARAMS = new URLSearchParams(location.search);
const SPEC = window.SPEC;

function showFatal(title, msg) {
  window.__FATAL__ = title;
  const d = document.createElement('div');
  d.style.cssText = 'position:fixed;inset:0;z-index:99;display:flex;flex-direction:column;' +
    'align-items:center;justify-content:center;gap:14px;text-align:center;padding:32px;' +
    'background:#0a0a12;color:#e8ecff;font-family:system-ui,sans-serif';
  d.innerHTML = '<div style="font-size:13px;letter-spacing:.22em;opacity:.7">' + title + '</div>' +
    '<div style="max-width:520px;line-height:1.8;font-size:13px;opacity:.55">' + (msg || '') + '</div>';
  document.body.appendChild(d);
}

if (!SPEC || !SPEC.run || !SPEC.scene) {
  showFatal('NO SPEC', 'window.SPEC is missing or has no run.');
  return;
}

const FIXED = PARAMS.get('fixedstep') === '1';
const HUD_OFF = PARAMS.get('hud') === '0';
const AUTOSTART = PARAMS.get('autostart') === '1';
const NO_MUSIC = PARAMS.get('music') === '0' || !(SPEC.music && SPEC.music.enabled);
const SEED = PARAMS.get('seed') !== null ? (parseInt(PARAMS.get('seed'), 10) >>> 0) : (SPEC.seed >>> 0);
let LOOP = (HUD_OFF || FIXED) ? false : PARAMS.get('loop') !== '0';

/* ---------------------------------------------------------------- rng */
function mulberry32(a) {
  a >>>= 0;
  return function () {
    a |= 0; a = a + 0x6D2B79F5 | 0;
    let t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}
function rngFor(label) {
  let h = 0x811C9DC5;
  for (let i = 0; i < label.length; i++) { h ^= label.charCodeAt(i); h = Math.imul(h, 0x01000193); }
  const f = mulberry32((SEED ^ h) >>> 0);
  return {
    f, u: (a, b) => a + (b - a) * f(), i: (a, b) => a + Math.floor(f() * (b - a + 1)),
    pick: (arr) => arr[(f() * arr.length) | 0], chance: (p) => f() < p,
  };
}

/* ---------------------------------------------------------------- utils */
const TAU = Math.PI * 2;
const clamp = (v, a = 0, b = 1) => v < a ? a : v > b ? b : v;
const lerp = (a, b, t) => a + (b - a) * t;
const eQuint = (t) => 1 - Math.pow(1 - t, 5);
const eCubic = (t) => 1 - Math.pow(1 - t, 3);
const smooth = (t) => t * t * (3 - 2 * t);
const fmtInt = (v) => Math.round(v).toLocaleString('en-US');

function hexRgb(hx) {
  hx = hx.replace('#', '');
  return [parseInt(hx.slice(0, 2), 16), parseInt(hx.slice(2, 4), 16), parseInt(hx.slice(4, 6), 16)];
}
const rgba = (hx, a) => { const c = hexRgb(hx); return `rgba(${c[0]},${c[1]},${c[2]},${a})`; };
function mixHex(a, b, t) {
  const x = hexRgb(a), y = hexRgb(b);
  const c = x.map((v, i) => Math.round(v + (y[i] - v) * t));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

/* ---------------------------------------------------------------- canvas */
const canvas = document.getElementById('stage');
const ctx = canvas.getContext('2d', { alpha: false });
if (!ctx) { showFatal('NO 2D CONTEXT', 'This browser refused a 2d canvas context.'); return; }

let W = 0, H = 0, DPR = 1, BASE = 0;
const L = (() => { const c = document.createElement('canvas'); return { c, x: c.getContext('2d') }; })();

function sizeAll() {
  W = window.innerWidth; H = window.innerHeight;
  DPR = FIXED ? 1 : Math.min(window.devicePixelRatio || 1, 2);
  BASE = Math.min(W, H);
  for (const [c, x] of [[canvas, ctx], [L.c, L.x]]) {
    c.width = Math.round(W * DPR); c.height = Math.round(H * DPR);
    x.setTransform(DPR, 0, 0, DPR, 0, 0);
  }
  canvas.style.width = W + 'px'; canvas.style.height = H + 'px';
}

const P = SPEC.palette;
const R = P.roles;
const F = SPEC.fonts;
const RUN = SPEC.run;
const KIND = SPEC.scene;
const SETUP = RUN.setup;
const TL = SPEC.timeline;
const TM = SPEC.timing;
const BG = SPEC.bg;
const SNAP_EVERY = RUN.snap_every || 200;

function fontStr(role, px, o = {}) {
  const fam = role === 'display' ? F.display : F.body;
  const fb = role === 'display' ? (F.display_fallback || 'serif') : (F.body_fallback || 'sans-serif');
  const w = o.w || (role === 'display' ? (F.display_weight || 600) : (F.body_weight || 400));
  return (o.i ? 'italic ' : '') + w + ' ' + px + 'px "' + fam + '", ' + fb;
}
/* Type sizes are written for a 1080-wide design. The absolute floors and caps
 * below them were sanity bounds for odd window shapes, but they also capped a
 * 1440p or 4K render at 1080p type — the layout shrank as the resolution grew.
 * clampPx scales those bounds with the frame, so a bigger render is the same
 * picture with more pixels in it. */
const DESIGN = 1080;
const clampPx = (v, lo, hi) => {
  const s = BASE / DESIGN;
  return clamp(v, lo * s, hi * s);
};

const margins = () => ({ x: Math.max(34, W * 0.075), top: H * 0.10, bot: H * 0.12 });
const upperIf = (s) => F.title_case === 'upper' ? String(s).toUpperCase() : String(s);
const trackCol = (i) => P.series[i % P.series.length];

/* ---------------------------------------------------------------- timeline */
const DUR = SPEC.duration;
window.__DURATION__ = DUR;
const T1 = TL.title_dur, T2 = TL.title_dur + TL.viz_dur;
const XF = 0.7; // section crossfade

/* ================================================================ replay core
 * Mirrors algoreel/algos/events.py. Opcode numbers are the contract.
 */
const CMP = 0, SWAP = 1, SET = 2, DONE = 3, PIVOT = 4, RANGE = 5, PROBE = 6,
      FRONTIER = 7, VISIT = 8, RELAX = 9, PATH = 10, FOUND = 11, PLACE = 12,
      REMOVE = 13, CONFLICT = 14, PUSH = 15, POP = 16, EDGE = 17, MISS = 18;

const arg = (ev, i) => (ev.length > i ? ev[i] : 0);

function initialState(kind, setup) {
  if (kind === 'sort') {
    const n = setup.values.length;
    return { a: setup.values.slice(), done: new Array(n).fill(0),
             cmps: 0, swaps: 0, writes: 0, lo: 0, hi: n - 1, pivot: -1 };
  }
  if (kind === 'pathfind') {
    const cells = setup.rows * setup.cols;
    return { st: new Array(cells).fill(0), visited: 0, frontier: 0, relax: 0,
             pathlen: 0, cur: setup.start, found: -1 };
  }
  if (kind === 'search') {
    const n = setup.values.length;
    return { lo: 0, hi: n - 1, probes: 0, probe: -1, dir: 0, found: -1, miss: 0 };
  }
  if (kind === 'nqueens') {
    return { q: new Array(setup.n).fill(-1), placed: 0, conflicts: 0,
             backtracks: 0, solved: 0, cur: -1 };
  }
  if (kind === 'traverse') {
    return { st: new Array(setup.nodes.length).fill(0), cont: [], visited: 0,
             edges: [], cur: -1 };
  }
  throw new Error('unknown run kind ' + kind);
}

function applyEvent(kind, st, ev, setup) {
  const op = ev[0], a = arg(ev, 1), b = arg(ev, 2);

  if (kind === 'sort') {
    if (op === CMP) st.cmps++;
    else if (op === SWAP) { const t = st.a[a]; st.a[a] = st.a[b]; st.a[b] = t; st.swaps++; }
    else if (op === SET) { st.a[a] = b; st.writes++; }
    else if (op === DONE) st.done[a] = 1;
    else if (op === PIVOT) st.pivot = a;
    else if (op === RANGE) { st.lo = a; st.hi = b; }
    return;
  }
  if (kind === 'pathfind') {
    const stt = st.st;
    if (op === FRONTIER) { if (stt[a] === 0) { stt[a] = 1; st.frontier++; } }
    else if (op === VISIT) { if (stt[a] === 1) st.frontier--; stt[a] = 2; st.visited++; st.cur = a; }
    else if (op === RELAX) st.relax++;
    else if (op === PATH) { stt[a] = 3; st.pathlen++; }
    else if (op === FOUND) st.found = a;
    return;
  }
  if (kind === 'search') {
    if (op === RANGE) { st.lo = a; st.hi = b; }
    else if (op === PROBE) { st.probe = a; st.probes++; }
    else if (op === CMP) { st.probe = a; st.dir = b; }
    else if (op === FOUND) st.found = a;
    else if (op === MISS) st.miss = 1;
    return;
  }
  if (kind === 'nqueens') {
    const n = setup.n;
    if (op === PLACE) { st.q[a] = b; st.placed++; st.cur = a * n + b; }
    else if (op === REMOVE) { st.q[a] = -1; st.backtracks++; st.cur = a * n + b; }
    else if (op === CONFLICT) { st.conflicts++; st.cur = a * n + b; }
    else if (op === FOUND) st.solved = 1;
    return;
  }
  if (kind === 'traverse') {
    if (op === PUSH) { st.cont.push(a); if (st.st[a] === 0) st.st[a] = 1; }
    else if (op === POP) {
      if (st.cont.length) { if (setup.container === 'stack') st.cont.pop(); else st.cont.shift(); }
      st.cur = a;
    } else if (op === VISIT) { st.st[a] = 2; st.visited++; st.cur = a; }
    else if (op === EDGE) st.edges.push([a, b]);
    return;
  }
  throw new Error('unknown run kind ' + kind);
}

function decodeState(kind, enc) {
  const digits = (s) => { const o = new Array(s.length); for (let i = 0; i < s.length; i++) o[i] = s.charCodeAt(i) - 48; return o; };
  if (kind === 'sort') {
    return { a: enc.a.slice(), done: digits(enc.d), cmps: enc.c[0], swaps: enc.c[1],
             writes: enc.c[2], lo: enc.r[0], hi: enc.r[1], pivot: enc.p };
  }
  if (kind === 'pathfind') {
    return { st: digits(enc.s), visited: enc.c[0], frontier: enc.c[1], relax: enc.c[2],
             pathlen: enc.c[3], cur: enc.u, found: enc.f };
  }
  if (kind === 'search') {
    return { lo: enc.r[0], hi: enc.r[1], probes: enc.c[0], probe: enc.c[1],
             dir: enc.c[2], found: enc.f, miss: enc.m };
  }
  if (kind === 'nqueens') {
    return { q: enc.q.slice(), placed: enc.c[0], conflicts: enc.c[1],
             backtracks: enc.c[2], solved: enc.s, cur: enc.u };
  }
  if (kind === 'traverse') {
    return { st: digits(enc.s), cont: enc.q.slice(), visited: enc.v,
             edges: enc.e.map((e) => e.slice()), cur: enc.u };
  }
  throw new Error('unknown run kind ' + kind);
}

/* Tracks: one per algorithm racing on the shared input. */
const TRACKS = RUN.tracks.map((def, i) => ({
  def, i,
  setup: Object.assign({}, SETUP, def.ctx || {}),
  cache: null, cacheIdx: 0,
}));

/* State after events[:idx]. Forward-only from a cache, rebuilt from the nearest
 * keyframe on a backward seek — a pure function of idx either way. */
function stateAt(T, idx) {
  const evs = T.def.events;
  idx = Math.max(0, Math.min(idx | 0, evs.length));
  if (!T.cache || T.cacheIdx > idx || idx - T.cacheIdx > SNAP_EVERY) {
    let best = null;
    for (const sn of (T.def.snapshots || [])) {
      if (sn.i <= idx && (best === null || sn.i > best.i)) best = sn;
    }
    T.cache = best ? decodeState(KIND, best.s) : initialState(KIND, T.setup);
    T.cacheIdx = best ? best.i : 0;
  }
  while (T.cacheIdx < idx) { applyEvent(KIND, T.cache, evs[T.cacheIdx], T.setup); T.cacheIdx++; }
  return T.cache;
}

/* Frame time (seconds into the viz section) → replay cursor. */
function cursorAt(tv) {
  const x = (tv - TM.intro) * TM.rate;
  const idx = Math.max(0, Math.floor(x));
  return { idx, ph: x <= 0 ? 0 : clamp(x - idx) };
}

/* ---------------------------------------------------------------- text layout */
function wrapText(x2, text, maxW) {
  const words = String(text).split(/\s+/).filter(Boolean);
  const lines = []; let cur = [], curW = 0;
  const spaceW = x2.measureText(' ').width;
  for (const w of words) {
    const ww = x2.measureText(w).width;
    if (cur.length && curW + spaceW + ww > maxW) { lines.push({ words: cur, width: curW }); cur = []; curW = 0; }
    if (cur.length) curW += spaceW;
    cur.push({ t: w, w: ww, x: curW });
    curW += ww;
  }
  if (cur.length) lines.push({ words: cur, width: curW });
  return lines;
}

function fitBlock(x2, text, o) {
  const lh = o.lh || 1.16, tracking = o.tracking || 0;
  let lo = o.minPx || 13, hi = Math.max(lo, Math.round(o.maxPx));
  const test = (px) => {
    x2.letterSpacing = (tracking * px) + 'px';
    x2.font = o.font(px);
    const lines = wrapText(x2, text, o.maxW);
    const fitsW = lines.every(Ln => Ln.width <= o.maxW + 0.5);
    const fitsH = lines.length * px * lh <= o.maxH;
    return fitsW && fitsH ? lines : null;
  };
  let best = test(lo) || [{ words: [{ t: String(text), w: o.maxW, x: 0 }], width: o.maxW }];
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    const r = test(mid);
    if (r) { lo = mid; best = r; } else hi = mid - 1;
  }
  x2.letterSpacing = (tracking * lo) + 'px';
  x2.font = o.font(lo);
  best = test(lo) || best;
  return { px: lo, lines: best, h: best.length * lo * lh, lh, tracking };
}

function toTokens(fit, cx, y0) {
  const out = [];
  fit.lines.forEach((Ln, li) => {
    const lx = cx - Ln.width / 2;
    const y = y0 + li * fit.px * fit.lh + fit.px * 0.82;
    for (const w of Ln.words) out.push({ t: w.t, x: lx + w.x, y });
  });
  return out;
}

function drawGlowText(x2, text, x, y, px, col) {
  x2.save();
  x2.shadowColor = col || P.accent; x2.shadowBlur = px * 0.45;
  x2.globalAlpha *= 0.85; x2.fillText(text, x, y);
  x2.shadowBlur = px * 0.16; x2.fillText(text, x, y);
  x2.restore();
}

function drawWordReveal(x2, b, base) {
  x2.save();
  x2.textBaseline = 'alphabetic';
  x2.letterSpacing = ((b.tracking || 0) * b.px) + 'px';
  x2.font = b.font;
  b.tokens.forEach((tok, k) => {
    const p = clamp((base - k * 0.07) / 0.6);
    if (p <= 0) return;
    const e = eQuint(p);
    x2.globalAlpha = e;
    x2.fillStyle = b.color;
    const yy = tok.y + (1 - e) * b.px * 0.45;
    if (b.glow) drawGlowText(x2, tok.t, tok.x, yy, b.px);
    x2.fillText(tok.t, tok.x, yy);
  });
  x2.restore();
}

function drawTracking(x2, o, base) {
  const p = clamp(base / 0.8);
  if (p <= 0) return;
  const e = eQuint(p);
  x2.save();
  x2.textBaseline = 'alphabetic';
  const spacing = (o.tracking || 0.3) * o.px + (1 - e) * o.px * 0.22;
  x2.letterSpacing = spacing + 'px';
  x2.font = fontStr(o.role || 'body', o.px, { w: o.weight || 600 });
  const w = x2.measureText(o.text).width;
  x2.globalAlpha = e * (o.alpha === undefined ? 1 : o.alpha);
  x2.fillStyle = o.color;
  x2.fillText(o.text, (o.cx === undefined ? W / 2 : o.cx) - w / 2, o.y);
  x2.restore();
}

/* Append a rounded rect to the path in progress (batched cell fills). */
function rrectSub(x2, x, y, w, h, r) {
  if (x2.roundRect) x2.roundRect(x, y, w, h, r);
  else x2.rect(x, y, w, h);
}

function rrectPath(x2, x, y, w, h, r) {
  x2.beginPath();
  if (x2.roundRect) x2.roundRect(x, y, w, h, r);
  else x2.rect(x, y, w, h);
}

/* A small pill: used for big-O chips, DONE badges, container cells. */
function drawChip(x2, o) {
  const px = o.px, padX = px * 0.62, padY = px * 0.42;
  x2.save();
  x2.textBaseline = 'alphabetic';
  x2.letterSpacing = ((o.tracking === undefined ? 0.06 : o.tracking) * px) + 'px';
  x2.font = fontStr('body', px, { w: o.weight || 600 });
  const tw = x2.measureText(o.text).width;
  const w = tw + padX * 2, h = px + padY * 2;
  const x = o.align === 'right' ? o.x - w : (o.align === 'center' ? o.x - w / 2 : o.x);
  const y = o.y;
  if (o.alpha !== undefined) x2.globalAlpha = o.alpha;
  if (o.fill) { x2.fillStyle = o.fill; rrectPath(x2, x, y, w, h, h * 0.34); x2.fill(); }
  if (o.stroke) {
    x2.strokeStyle = o.stroke; x2.lineWidth = Math.max(1, px * 0.07);
    rrectPath(x2, x, y, w, h, h * 0.34); x2.stroke();
  }
  x2.fillStyle = o.color;
  x2.fillText(o.text, x + padX, y + padY + px * 0.80);
  x2.restore();
  return { x, y, w, h };
}

/* ---------------------------------------------------------------- panels */
/* One panel per track. Portrait stacks them; the geometry is recomputed on
 * resize so a landscape window still gets sane rows. */
function panelsFor() {
  const m = margins();
  const n = TRACKS.length;
  const top = H * (n > 1 ? 0.150 : 0.165);
  const bot = H * 0.855;
  const gap = n > 1 ? H * 0.026 : 0;
  const ph = (bot - top - gap * (n - 1)) / n;
  return TRACKS.map((T, i) => ({
    T, i, x: m.x, y: top + i * (ph + gap), w: W - m.x * 2, h: ph,
  }));
}

/* ---------------------------------------------------------------- layouts */
let LAY = null;

function buildLayouts() {
  const m = margins();
  const maxW = W - m.x * 2;
  const x2 = L.x;
  x2.save();
  const lay = {};

  // Title card
  {
    const kick = String(SPEC.kicker || KIND).toUpperCase();
    const tFit = fitBlock(x2, upperIf(SPEC.title), {
      maxW: maxW, maxH: H * 0.32, maxPx: BASE * (F.title_case === 'upper' ? 0.100 : 0.125),
      font: (px) => fontStr('display', px), lh: 1.10,
      tracking: F.title_case === 'upper' ? 0.015 : 0,
    });
    const y0 = H * 0.42 - tFit.h / 2;
    lay.title = {
      kick, kickPx: clampPx(BASE * 0.026, 13, 30),
      fit: tFit, y0,
      tokens: toTokens(tFit, W / 2, y0),
      font: fontStr('display', tFit.px),
      barY: y0 + tFit.h + BASE * 0.045,
      subPx: clampPx(BASE * 0.024, 12, 28),
    };
    // Sub-line under the rule: what is actually going to run.
    const sub = TRACKS.map((T) => T.def.label).join('   vs   ');
    x2.letterSpacing = (lay.title.subPx * 0.10) + 'px';
    x2.font = fontStr('body', lay.title.subPx, { w: 600 });
    lay.title.sub = { text: sub, w: x2.measureText(sub).width };
    const note = TRACKS.length === 1 ? (TRACKS[0].def.info || '') : '';
    if (note) {
      lay.title.note = fitBlock(x2, note, {
        maxW: maxW * 0.86, maxH: H * 0.10, maxPx: clampPx(BASE * 0.022, 12, 24),
        font: (px) => fontStr('body', px, { w: 400 }), lh: 1.45,
      });
    }
    if (SPEC.source) {
      const sPx = clampPx(BASE * 0.017, 11, 20);
      x2.letterSpacing = (sPx * 0.08) + 'px'; x2.font = fontStr('body', sPx, { w: 500 });
      lay.title.source = { text: SPEC.source, px: sPx, w: x2.measureText(SPEC.source).width };
    }
  }

  // Viz header (persistent small title)
  {
    const hPx = clampPx(BASE * 0.023, 12, 28);
    x2.letterSpacing = (hPx * 0.14) + 'px';
    x2.font = fontStr('body', hPx, { w: 600 });
    let ht = upperIf(SPEC.title);
    while (ht.length > 8 && x2.measureText(ht).width > maxW) ht = ht.slice(0, -2);
    if (ht !== upperIf(SPEC.title)) ht = ht.trimEnd() + '…';
    lay.header = { text: ht, px: hPx, w: x2.measureText(ht).width, y: H * 0.088 };
    if (SPEC.source) {
      const sPx = clampPx(BASE * 0.0150, 10, 18);
      x2.letterSpacing = (sPx * 0.06) + 'px'; x2.font = fontStr('body', sPx, { w: 500 });
      lay.srcLine = { text: SPEC.source, px: sPx, w: x2.measureText(SPEC.source).width };
    }
  }

  // Outro: takeaway + one stat row per track + the honest comparison note.
  {
    const rows = (SPEC.stats && SPEC.stats.rows) || [];
    const rowPx = clampPx(BASE * 0.026, 12, 30);
    const rowH = rowPx * 3.5;
    const tFit = fitBlock(x2, SPEC.takeaway, {
      maxW: maxW * 0.94, maxH: H * 0.22, maxPx: BASE * 0.062,
      font: (px) => fontStr('display', px), lh: 1.24,
    });
    const notePx = clampPx(BASE * 0.022, 11, 24);
    let noteFit = null;
    if (SPEC.stats && SPEC.stats.note) {
      noteFit = fitBlock(x2, SPEC.stats.note, {
        maxW: maxW * 0.90, maxH: H * 0.09, maxPx: notePx,
        font: (px) => fontStr('body', px, { w: 500 }), lh: 1.42,
      });
    }
    const ctaPx = clampPx(BASE * 0.026, 13, 30);
    const statsH = rows.length * rowH;
    const noteH = noteFit ? noteFit.h + BASE * 0.022 : 0;
    const ctaH = SPEC.cta ? ctaPx * 3.2 : BASE * 0.03;
    const total = tFit.h + BASE * 0.055 + statsH + noteH + ctaH;
    const y0 = clamp(H * 0.46 - total / 2, H * 0.13, H * 0.30);
    const statsY = y0 + tFit.h + BASE * 0.055;
    lay.outro = {
      fit: tFit, y0, tokens: toTokens(tFit, W / 2, y0),
      font: fontStr('display', tFit.px),
      barY: y0 + tFit.h + BASE * 0.028,
      rowPx, rowH, statsY, rows,
      blockW: Math.min(maxW, BASE * 0.94),
      noteFit, noteY: statsY + statsH + BASE * 0.012,
      ctaPx, ctaY: statsY + statsH + noteH + BASE * 0.030,
    };
  }

  lay.panels = panelsFor();
  x2.restore();
  LAY = lay;
}

/* ---------------------------------------------------------------- cards */
function drawTitleCard(x2, t) {
  const c = LAY.title;
  drawTracking(x2, {
    text: c.kick, px: c.kickPx, y: c.y0 - c.kickPx * 2.3,
    color: P.accent, tracking: 0.32, weight: 600,
  }, t - 0.1);
  drawWordReveal(x2, {
    tokens: c.tokens, px: c.fit.px, tracking: c.fit.tracking,
    font: c.font, color: P.ink, glow: !!BG.glow,
  }, t - 0.3);

  const e = eQuint(clamp((t - 0.7) / 0.6));
  if (e > 0) {
    x2.save();
    x2.fillStyle = P.accent; x2.globalAlpha = 0.95;
    const w = BASE * 0.14 * e;
    x2.fillRect(W / 2 - w / 2, c.barY, w, Math.max(3, BASE * 0.006));
    x2.restore();
  }

  const sp = clamp((t - 1.0) / 0.7);
  if (sp > 0) {
    x2.save();
    x2.globalAlpha = eQuint(sp);
    x2.textBaseline = 'alphabetic';
    x2.letterSpacing = (c.subPx * 0.10) + 'px';
    x2.font = fontStr('body', c.subPx, { w: 600 });
    x2.fillStyle = P.ink;
    x2.fillText(c.sub.text, W / 2 - c.sub.w / 2, c.barY + BASE * 0.062);
    x2.restore();
  }

  if (c.note) {
    const np = clamp((t - 1.35) / 0.7);
    if (np > 0) {
      x2.save();
      x2.globalAlpha = eQuint(np) * 0.85;
      x2.textBaseline = 'alphabetic';
      x2.letterSpacing = '0px';
      x2.font = fontStr('body', c.note.px, { w: 400 });
      x2.fillStyle = P.dim;
      const ny = c.barY + BASE * 0.062 + c.subPx * 1.9;
      c.note.lines.forEach((Ln, li) => {
        x2.fillText(Ln.words.map(w => w.t).join(' '),
          W / 2 - Ln.width / 2, ny + li * c.note.px * c.note.lh + c.note.px * 0.82);
      });
      x2.restore();
    }
  }

  if (c.source) {
    const p = clamp((t - 1.6) / 0.7);
    if (p > 0) {
      x2.save();
      x2.globalAlpha = eQuint(p) * 0.8;
      x2.fillStyle = P.dim;
      x2.letterSpacing = (c.source.px * 0.08) + 'px';
      x2.font = fontStr('body', c.source.px, { w: 500 });
      x2.fillText(c.source.text, W / 2 - c.source.w / 2, H * 0.90);
      x2.restore();
    }
  }
}

function drawOutro(x2, t) {
  const c = LAY.outro;
  drawWordReveal(x2, {
    tokens: c.tokens, px: c.fit.px, tracking: c.fit.tracking,
    font: c.font, color: P.ink, glow: !!BG.glow,
  }, t - 0.1);

  const e = eQuint(clamp((t - 0.55) / 0.6));
  if (e > 0) {
    x2.save();
    x2.fillStyle = P.accent; x2.globalAlpha = 0.95;
    const w = BASE * 0.10 * e;
    x2.fillRect(W / 2 - w / 2, c.barY, w, Math.max(3, BASE * 0.005));
    x2.restore();
  }

  // Statistic rows — the numbers the run actually produced.
  const bx = W / 2 - c.blockW / 2;
  x2.save();
  x2.textBaseline = 'alphabetic';
  c.rows.forEach((row, i) => {
    const a = eQuint(clamp((t - 0.85 - i * 0.28) / 0.65));
    if (a <= 0) return;
    const y = c.statsY + i * c.rowH;
    const col = trackCol(row.ci);
    x2.globalAlpha = a;
    // colour key + algorithm name
    x2.fillStyle = col;
    const dot = c.rowPx * 0.42;
    x2.fillRect(bx, y + c.rowPx * 0.30, dot, dot * 2.1);
    x2.letterSpacing = (c.rowPx * 0.03) + 'px';
    x2.font = fontStr('body', c.rowPx, { w: 600 });
    x2.fillStyle = P.ink;
    x2.fillText(row.label, bx + dot * 2.2, y + c.rowPx);
    drawChip(x2, {
      text: row.big_o, px: c.rowPx * 0.80, x: bx + c.blockW, y: y + c.rowPx * 0.02,
      align: 'right', color: P.dim, stroke: rgba(P.dim, 0.45), alpha: a * 0.9,
    });
    // headline number + supporting detail
    x2.globalAlpha = a;
    x2.letterSpacing = '0px';
    x2.font = fontStr('display', c.rowPx * 1.30, { w: F.display_weight });
    x2.fillStyle = col;
    x2.fillText(row.value, bx + dot * 2.2, y + c.rowPx * 2.55);
    if (row.detail) {
      x2.globalAlpha = a * 0.85;
      x2.font = fontStr('body', c.rowPx * 0.82, { w: 500 });
      x2.fillStyle = P.dim;
      const vw = (() => {
        x2.save(); x2.font = fontStr('display', c.rowPx * 1.30, { w: F.display_weight });
        const w = x2.measureText(row.value).width; x2.restore(); return w;
      })();
      const dx = bx + dot * 2.2 + vw + c.rowPx * 0.7;
      const dw = x2.measureText(row.detail).width;
      // Long details wrap to their own line instead of running off the card.
      if (dx + dw <= bx + c.blockW) x2.fillText(row.detail, dx, y + c.rowPx * 2.55);
      else x2.fillText(row.detail, bx + dot * 2.2, y + c.rowPx * 3.35);
    }
  });
  x2.restore();

  if (c.noteFit) {
    const a = eQuint(clamp((t - 0.85 - c.rows.length * 0.28) / 0.7));
    if (a > 0) {
      x2.save();
      x2.globalAlpha = a;
      x2.textBaseline = 'alphabetic';
      x2.letterSpacing = '0px';
      x2.font = fontStr('body', c.noteFit.px, { w: 500 });
      x2.fillStyle = P.accent;
      c.noteFit.lines.forEach((Ln, li) => {
        x2.fillText(Ln.words.map(w => w.t).join(' '),
          W / 2 - Ln.width / 2, c.noteY + li * c.noteFit.px * c.noteFit.lh + c.noteFit.px * 0.82);
      });
      x2.restore();
    }
  }

  if (SPEC.cta) {
    drawTracking(x2, {
      text: SPEC.cta.toUpperCase(), px: c.ctaPx, y: c.ctaY + c.ctaPx,
      color: P.accent, tracking: 0.3, weight: 600,
    }, t - 1.5);
  }
}

/* ---------------------------------------------------------------- viz chrome */
function drawVizChrome(x2, t) {
  const hd = LAY.header;
  const p = eQuint(clamp(t / 0.6));
  x2.save();
  x2.globalAlpha = p;
  x2.textBaseline = 'alphabetic';
  x2.fillStyle = P.ink;
  x2.letterSpacing = (hd.px * 0.14) + 'px';
  x2.font = fontStr('body', hd.px, { w: 600 });
  x2.fillText(hd.text, W / 2 - hd.w / 2, hd.y);
  x2.fillStyle = P.accent;
  const bw = BASE * 0.06 * p;
  x2.fillRect(W / 2 - bw / 2, hd.y + hd.px * 0.85, bw, Math.max(2, BASE * 0.0035));
  if (LAY.srcLine) {
    x2.globalAlpha = p * 0.7;
    x2.fillStyle = P.dim;
    x2.letterSpacing = (LAY.srcLine.px * 0.06) + 'px';
    x2.font = fontStr('body', LAY.srcLine.px, { w: 500 });
    x2.fillText(LAY.srcLine.text, W / 2 - LAY.srcLine.w / 2, H * 0.965);
  }
  x2.restore();
}

/* Panel header: algorithm, complexity, done badge. Returns the y the scene
 * body may start at. */
function drawPanelHead(x2, pan, idx, tv) {
  const T = pan.T, px = clampPx(BASE * 0.0245, 12, 30);
  const col = trackCol(T.i);
  const y = pan.y;
  x2.save();
  x2.textBaseline = 'alphabetic';
  x2.letterSpacing = (px * 0.05) + 'px';
  x2.font = fontStr('body', px, { w: 600 });
  x2.fillStyle = col;
  const dot = px * 0.42;
  x2.fillRect(pan.x, y + px * 0.22, dot, dot * 2.0);
  x2.fillStyle = P.ink;
  x2.fillText(T.def.label, pan.x + dot * 2.2, y + px);

  const done = idx >= T.def.n;
  if (done) {
    const badge = '✓ ' + T.def.end.toFixed(1) + 's';
    const pulse = 0.75 + 0.25 * Math.sin((tv - TM.intro - T.def.end) * 3.0);
    drawChip(x2, {
      text: badge, px: px * 0.86, x: pan.x + pan.w, y: y - px * 0.08, align: 'right',
      color: R.good, stroke: rgba(R.good, 0.55 * pulse + 0.25), alpha: 1,
    });
  } else {
    drawChip(x2, {
      text: T.def.big_o, px: px * 0.86, x: pan.x + pan.w, y: y - px * 0.08, align: 'right',
      color: P.dim, stroke: rgba(P.dim, 0.4),
    });
  }

  // Replay progress for this track.
  const barY = y + px * 1.78;
  const prog = clamp(idx / Math.max(1, T.def.n));
  x2.globalAlpha = 0.30;
  x2.fillStyle = P.dim;
  x2.fillRect(pan.x, barY, pan.w, Math.max(1.5, BASE * 0.0018));
  x2.globalAlpha = 1;
  x2.fillStyle = done ? R.good : col;
  x2.fillRect(pan.x, barY, pan.w * prog, Math.max(1.5, BASE * 0.0018));
  x2.restore();
  return barY + Math.max(6, BASE * 0.014);
}

/* Counter strip under a panel: "COMPARES 214 · SWAPS 88". */
const COUNT_PX = () => clampPx(BASE * 0.0215, 11, 26);
const countersTop = (pan) => pan.y + pan.h - COUNT_PX() * 1.65;

function drawCounters(x2, pan, items) {
  const px = COUNT_PX();
  const gapW = px * 1.1;
  x2.save();
  x2.textBaseline = 'alphabetic';
  x2.letterSpacing = (px * 0.10) + 'px';
  const parts = items.map((it) => {
    x2.font = fontStr('body', px, { w: 500 });
    const lw = x2.measureText(it.k).width;
    x2.font = fontStr('body', px, { w: 700 });
    const vw = x2.measureText(it.v).width;
    return { it, lw, vw, w: lw + px * 0.5 + vw };
  });
  const total = parts.reduce((s, p) => s + p.w, 0) + gapW * (parts.length - 1);
  let x = pan.x + (pan.w - total) / 2;
  const y = pan.y + pan.h - px * 0.15;
  for (const p of parts) {
    x2.font = fontStr('body', px, { w: 500 });
    x2.fillStyle = P.dim;
    x2.fillText(p.it.k, x, y);
    x2.font = fontStr('body', px, { w: 700 });
    x2.fillStyle = p.it.c || P.ink;
    x2.fillText(p.it.v, x + p.lw + px * 0.5, y);
    x += p.w + gapW;
  }
  x2.restore();
}

/* ---------------------------------------------------------------- sort */
function drawSort(x2, pan, T, st, ev, ph, intro) {
  // The window/comparison brackets live in a reserved band BELOW the bars, so
  // they can never land on top of the counter strip.
  const band = Math.max(10, BASE * 0.030);
  const bodyTop = pan.bodyTop, bodyBot = pan.bodyBot - band;
  const n = st.a.length;
  const vmax = SETUP.vmax || Math.max.apply(null, st.a) || 1;
  const slot = pan.w / n;
  const barW = Math.max(2, slot * 0.82);
  const h = bodyBot - bodyTop;
  const xAt = (i) => pan.x + i * slot + (slot - barW) / 2;
  const hAt = (v) => Math.max(2, (v / vmax) * h * 0.96 * intro);

  const pe = smooth(ph);
  let swapA = -1, swapB = -1, setI = -1, setV = 0, cmpA = -1, cmpB = -1, doneI = -1, pivI = -1;
  if (ev) {
    if (ev[0] === SWAP) { swapA = ev[1]; swapB = ev[2]; }
    else if (ev[0] === SET) { setI = ev[1]; setV = ev[2]; }
    else if (ev[0] === CMP) { cmpA = ev[1]; cmpB = ev[2]; }
    else if (ev[0] === DONE) doneI = ev[1];
    else if (ev[0] === PIVOT) pivI = ev[1];
  }

  x2.save();
  // Active window bracket (quicksort partitions / merge runs).
  if ((st.lo > 0 || st.hi < n - 1) && st.hi >= st.lo) {
    x2.globalAlpha = 0.75 * intro;
    x2.fillStyle = R.cool;
    const bx = xAt(st.lo) - (slot - barW) / 2;
    const bw = (st.hi - st.lo + 1) * slot;
    const by = bodyBot + band * 0.62;
    x2.fillRect(bx, by, bw, Math.max(2, BASE * 0.0032));
  }

  for (let i = 0; i < n; i++) {
    let v = st.a[i];
    if (i === setI) v = lerp(st.a[i], setV, pe);
    let x = xAt(i), lift = 0;
    if (i === swapA) { x = lerp(xAt(swapA), xAt(swapB), pe); lift = Math.sin(pe * Math.PI); }
    else if (i === swapB) { x = lerp(xAt(swapB), xAt(swapA), pe); lift = Math.sin(pe * Math.PI); }
    const bh = hAt(v);
    const y = bodyBot - bh - lift * Math.min(h * 0.10, barW * 2.4);

    let col = R.idle, a = 1;
    const inWin = i >= st.lo && i <= st.hi;
    if (st.done[i]) col = R.good;
    else if (i === swapA || i === swapB) col = R.hot;
    else if (i === setI) col = R.hot;
    else if (i === cmpA || i === cmpB) col = R.active;
    else if (i === st.pivot || i === pivI) col = R.cool;
    else if (!inWin) { col = R.idle; a = 0.42; }
    if (i === doneI) col = mixHex(R.idle, R.good, eQuint(ph));

    x2.globalAlpha = a * intro;
    if (BG.glow && (col === R.hot || col === R.active)) { x2.shadowColor = col; x2.shadowBlur = barW * 0.9; }
    x2.fillStyle = col;
    const rad = Math.min(barW * 0.30, bh * 0.5, 6);
    rrectPath(x2, x, y, barW, bh, rad);
    x2.fill();
    x2.shadowBlur = 0;
  }

  // Comparison bracket: makes "these two are being compared" unmistakable.
  if (cmpA >= 0 && cmpB >= 0 && cmpA !== cmpB) {
    const a = 0.35 + 0.65 * Math.sin(clamp(ph) * Math.PI);
    x2.globalAlpha = a * intro;
    x2.strokeStyle = R.active;
    x2.lineWidth = Math.max(1.5, BASE * 0.0026);
    const x1 = xAt(cmpA) + barW / 2, x2p = xAt(cmpB) + barW / 2;
    const by = bodyBot + band * 0.10;
    x2.beginPath();
    x2.moveTo(x1, by); x2.lineTo(x1, by + band * 0.40);
    x2.lineTo(x2p, by + band * 0.40); x2.lineTo(x2p, by);
    x2.stroke();
  }
  x2.restore();

  // Only show the counters this algorithm actually moves: bubble/quick never
  // write, merge never swaps, and a permanent 0 is just noise.
  const res = T.def.result;
  const items = [{ k: 'CMP', v: fmtInt(st.cmps), c: R.active }];
  if (res.swaps > 0) items.push({ k: 'SWAP', v: fmtInt(st.swaps), c: R.hot });
  if (res.writes > 0) items.push({ k: 'WRITE', v: fmtInt(st.writes), c: P.ink });
  drawCounters(x2, pan, items);
}

/* ---------------------------------------------------------------- pathfind */
/* Maze tones. The palette's `wall` role is a mid tint, which reads as a LIGHT
 * mass on a dark theme — backwards, since a viewer expects walls solid and
 * corridors open. So the two structural tones are derived per mode instead. */
const WALL_COL = () => P.mode === 'light' ? mixHex(P.bg, P.ink, 0.34) : mixHex(P.bg, '#000000', 0.55);
const FLOOR_COL = () => P.mode === 'light' ? mixHex(P.bg, P.ink, 0.04) : mixHex(P.bg, P.ink, 0.14);

function drawPathfind(x2, pan, T, st, ev, ph, intro) {
  const rows = SETUP.rows, cols = SETUP.cols;
  const bodyTop = pan.bodyTop, bodyH = pan.bodyBot - bodyTop;
  const cell = Math.min(pan.w / cols, bodyH / rows);
  const gw = cell * cols, gh = cell * rows;
  const gx = pan.x + (pan.w - gw) / 2, gy = bodyTop + (bodyH - gh) / 2;
  const walls = SETUP.walls;
  const wallCol = WALL_COL(), floorCol = FLOOR_COL();
  const weights = SETUP.weights;
  const wmax = SETUP.wmax || 1;
  const pe = eCubic(ph);

  let evCell = -1, evOp = -1;
  if (ev) { evOp = ev[0]; if (ev[0] === FRONTIER || ev[0] === VISIT || ev[0] === PATH || ev[0] === FOUND) evCell = ev[1]; }

  x2.save();
  x2.globalAlpha = intro;
  // Cells are batched by state into one path each: 425 cells x 2 panels drawn
  // individually cost ~55 ms a frame, and the picture is identical.
  const paths = { wall: [], floor: [], f1: [], f2: [], f3: [] };
  const wbuckets = weights && wmax > 1 ? [[], [], [], []] : null;
  let evCellDraw = null;
  for (let i = 0; i < rows * cols; i++) {
    const cx = gx + (i % cols) * cell, cy = gy + Math.floor(i / cols) * cell;
    if (walls.charAt(i) === '1') { paths.wall.push([cx, cy]); continue; }
    const st_ = st.st[i];
    if (i === evCell && (evOp === FRONTIER || evOp === PATH || evOp === VISIT)) {
      evCellDraw = [cx, cy, evOp, st_];
      continue;
    }
    if (st_ === 1) paths.f1.push([cx, cy]);
    else if (st_ === 2) paths.f2.push([cx, cy]);
    else if (st_ === 3) paths.f3.push([cx, cy]);
    else {
      paths.floor.push([cx, cy]);
      if (wbuckets) {
        const b = Math.min(3, Math.floor((weights[i] / wmax) * 4));
        wbuckets[b].push([cx, cy]);
      }
    }
  }
  const fillRects = (list, col) => {
    if (!list.length) return;
    x2.fillStyle = col;
    x2.beginPath();
    for (const [cx, cy] of list) x2.rect(cx, cy, cell + 0.6, cell + 0.6);
    x2.fill();
  };
  const fillCells = (list, col) => {
    if (!list.length) return;
    const inset = cell * 0.08;
    x2.fillStyle = col;
    x2.beginPath();
    for (const [cx, cy] of list) {
      rrectSub(x2, cx + inset, cy + inset, cell - inset * 2, cell - inset * 2, cell * 0.22);
    }
    x2.fill();
  };
  fillRects(paths.wall, wallCol);
  fillRects(paths.floor, floorCol);
  if (wbuckets) {
    for (let b = 0; b < 4; b++) {
      if (!wbuckets[b].length) continue;
      x2.globalAlpha = intro * (0.05 + 0.26 * ((b + 1) / 4));
      x2.fillStyle = P.ink;
      x2.beginPath();
      for (const [cx, cy] of wbuckets[b]) {
        x2.rect(cx + cell * 0.14, cy + cell * 0.14, cell * 0.72, cell * 0.72);
      }
      x2.fill();
    }
    x2.globalAlpha = intro;
  }
  fillCells(paths.f1, R.cool);
  fillCells(paths.f2, R.deep);
  fillCells(paths.f3, R.good);
  if (evCellDraw) {                      // the one animating cell, drawn alone
    const [cx, cy, op, st_] = evCellDraw;
    let col = op === PATH ? R.good : (op === VISIT ? mixHex(R.cool, R.deep, pe) : R.cool);
    const scale = op === VISIT ? 1 : pe;
    const inset = cell * 0.08 + cell * 0.42 * (1 - scale);
    x2.fillStyle = col;
    x2.globalAlpha = intro * (scale < 1 ? 0.35 + 0.65 * scale : 1);
    rrectPath(x2, cx + inset, cy + inset, cell - inset * 2, cell - inset * 2, cell * 0.22);
    x2.fill();
    x2.globalAlpha = intro;
  }

  // Start / goal markers ride on top of everything.
  const mark = (idx, col, ring, solid) => {
    const cx = gx + (idx % cols) * cell + cell / 2, cy = gy + Math.floor(idx / cols) * cell + cell / 2;
    if (solid) {
      x2.fillStyle = col;
      x2.beginPath(); x2.arc(cx, cy, cell * 0.20, 0, TAU); x2.fill();
    }
    x2.strokeStyle = col;
    x2.lineWidth = Math.max(1.8, cell * 0.15);
    x2.beginPath(); x2.arc(cx, cy, cell * 0.40 * ring, 0, TAU); x2.stroke();
  };
  const found = st.found >= 0;
  mark(SETUP.start, P.accent, 1, true);
  mark(SETUP.goal, found ? R.good : P.accent2,
       found ? 1 + 0.16 * Math.sin((pan.tv || 0) * 4.2) : 1, true);
  x2.restore();

  const items = [
    { k: 'VISITED', v: fmtInt(st.visited), c: R.deep },
    { k: 'FRONTIER', v: fmtInt(st.frontier), c: R.cool },
  ];
  if (SETUP.weighted) items.push({ k: 'RELAX', v: fmtInt(st.relax), c: P.ink });
  items.push({ k: 'PATH', v: st.pathlen ? fmtInt(st.pathlen) : '—', c: R.good });
  drawCounters(x2, pan, items);
}

/* ---------------------------------------------------------------- search */
function drawSearch(x2, pan, T, st, ev, ph, intro) {
  const vals = SETUP.values, n = vals.length, target = SETUP.target;
  const bodyTop = pan.bodyTop;
  const labelH = clampPx(BASE * 0.030, 16, 40) * 2.0;
  const top = bodyTop + labelH;
  // Reserve a band under the bars so the target line and its label can never
  // sit on the axis or under the counter strip.
  const band = Math.max(12, BASE * 0.034);
  const bot = pan.bodyBot - band;
  const h = bot - top;
  const slot = pan.w / n;
  const barW = Math.max(1.5, slot * 0.78);
  const vmax = vals[n - 1] || 1;
  const xAt = (i) => pan.x + i * slot + (slot - barW) / 2;
  const yFor = (v) => bot - Math.max(2, (v / vmax) * h * 0.94 * intro);

  let probeI = st.probe, ease = 1;
  if (ev && ev[0] === PROBE) { probeI = ev[1]; ease = eCubic(ph); }
  const prevProbe = st.probe >= 0 ? st.probe : Math.floor(n / 2);
  const probeX = (ev && ev[0] === PROBE)
    ? lerp(xAt(prevProbe) + barW / 2, xAt(probeI) + barW / 2, ease)
    : (probeI >= 0 ? xAt(probeI) + barW / 2 : -1);

  x2.save();
  // The live window as a band: a shrinking box is the whole idea of halving.
  // A full-width window (linear scan) is not information, so it is not drawn.
  if (st.hi >= st.lo && (st.hi - st.lo + 1) < n) {
    const wx = xAt(st.lo) - (slot - barW) / 2;
    const ww = (st.hi - st.lo + 1) * slot;
    x2.globalAlpha = intro * 0.055;
    x2.fillStyle = R.cool;
    x2.fillRect(wx, top - labelH * 0.15, ww, bot - top + labelH * 0.15);
    x2.globalAlpha = intro * 0.65;
    x2.strokeStyle = R.cool;
    x2.lineWidth = Math.max(1.2, BASE * 0.0018);
    x2.beginPath();
    x2.moveTo(wx, top - labelH * 0.15); x2.lineTo(wx, bot);
    x2.moveTo(wx + ww, top - labelH * 0.15); x2.lineTo(wx + ww, bot);
    x2.stroke();
  }
  // Eliminated regions next, so the live window reads as the bright part.
  for (let i = 0; i < n; i++) {
    const inWin = i >= st.lo && i <= st.hi;
    const y = yFor(vals[i]);
    let col = R.idle, a = inWin ? 1 : 0.13;
    if (st.found === i) { col = R.good; a = 1; }
    else if (i === probeI) { col = R.active; a = 1; }
    x2.globalAlpha = a * intro;
    x2.fillStyle = col;
    if (BG.glow && (i === probeI || st.found === i)) { x2.shadowColor = col; x2.shadowBlur = barW * 1.2; }
    x2.fillRect(xAt(i), y, barW, bot - y);
    x2.shadowBlur = 0;
  }

  // Target line: the thing the probes are converging on.
  const ty = yFor(target);
  x2.globalAlpha = 0.9 * intro;
  x2.strokeStyle = st.found >= 0 ? R.good : P.accent;
  x2.lineWidth = Math.max(1.5, BASE * 0.0024);
  x2.setLineDash([BASE * 0.012, BASE * 0.010]);
  x2.beginPath(); x2.moveTo(pan.x, ty); x2.lineTo(pan.x + pan.w, ty); x2.stroke();
  x2.setLineDash([]);

  const tPx = clampPx(BASE * 0.024, 12, 28);
  x2.textBaseline = 'alphabetic';
  x2.letterSpacing = (tPx * 0.10) + 'px';
  x2.font = fontStr('body', tPx, { w: 700 });
  const tTxt = 'TARGET ' + fmtInt(target);
  const tw = x2.measureText(tTxt).width;
  x2.fillStyle = st.found >= 0 ? R.good : P.accent;
  // Label sits above the line, or below it when the line is near the top edge.
  const tly = clamp(ty - tPx * 0.7 < top + tPx ? ty + tPx * 1.5 : ty - tPx * 0.7,
                    top + tPx, bot + band * 0.9);
  x2.fillText(tTxt, pan.x + pan.w - tw, tly);

  // Probe pointer.
  if (probeX >= 0) {
    const pv = vals[clamp(probeI, 0, n - 1)];
    x2.globalAlpha = intro;
    x2.strokeStyle = st.found >= 0 ? R.good : R.active;
    x2.lineWidth = Math.max(1.5, BASE * 0.0026);
    x2.beginPath();
    x2.moveTo(probeX, top - labelH * 0.20); x2.lineTo(probeX, bot);
    x2.stroke();
    const pPx = clampPx(BASE * 0.026, 13, 32);
    x2.letterSpacing = '0px';
    x2.font = fontStr('display', pPx, { w: F.display_weight });
    const ptxt = fmtInt(pv);
    const pw = x2.measureText(ptxt).width;
    x2.fillStyle = st.found >= 0 ? R.good : R.active;
    x2.fillText(ptxt, clamp(probeX - pw / 2, pan.x, pan.x + pan.w - pw), bodyTop + pPx);
    // st.dir belongs to the LAST comparison: between a fresh PROBE and its CMP
    // it is stale, and showing it there labels the new probe with the old verdict.
    if (st.dir !== 0 && st.found < 0 && !(ev && ev[0] === PROBE)) {
      const arrow = st.dir > 0 ? '◀ too high' : 'too low ▶';
      const aPx = pPx * 0.62;
      x2.font = fontStr('body', aPx, { w: 600 });
      const aw = x2.measureText(arrow).width;
      x2.globalAlpha = intro * 0.9;
      x2.fillStyle = P.dim;
      x2.fillText(arrow, clamp(probeX - aw / 2, pan.x, pan.x + pan.w - aw), bodyTop + pPx + aPx * 1.35);
    }
  }
  if (st.miss) {
    const mPx = clampPx(BASE * 0.030, 14, 34);
    x2.globalAlpha = intro;
    x2.letterSpacing = (mPx * 0.12) + 'px';
    x2.font = fontStr('body', mPx, { w: 700 });
    const mt = 'NOT IN THE ARRAY';
    const mw = x2.measureText(mt).width;
    x2.fillStyle = R.hot;
    x2.fillText(mt, pan.x + (pan.w - mw) / 2, bodyTop + mPx);
  }
  x2.restore();

  drawCounters(x2, pan, [
    { k: 'PROBES', v: fmtInt(st.probes), c: R.active },
    { k: 'WINDOW', v: fmtInt(Math.max(0, st.hi - st.lo + 1)), c: R.cool },
    { k: 'OF', v: fmtInt(n), c: P.ink },
  ]);
}

/* ---------------------------------------------------------------- nqueens */
function drawQueen(x2, cx, cy, s, col) {
  x2.save();
  x2.fillStyle = col;
  x2.beginPath();
  // Crown: three spikes over a trapezoid body, then a base bar.
  const w = s, hh = s * 0.92;
  x2.moveTo(cx - w * 0.46, cy - hh * 0.10);
  x2.lineTo(cx - w * 0.50, cy - hh * 0.52);
  x2.lineTo(cx - w * 0.24, cy - hh * 0.22);
  x2.lineTo(cx, cy - hh * 0.58);
  x2.lineTo(cx + w * 0.24, cy - hh * 0.22);
  x2.lineTo(cx + w * 0.50, cy - hh * 0.52);
  x2.lineTo(cx + w * 0.46, cy - hh * 0.10);
  x2.closePath();
  x2.fill();
  rrectPath(x2, cx - w * 0.40, cy - hh * 0.06, w * 0.80, hh * 0.30, s * 0.10);
  x2.fill();
  rrectPath(x2, cx - w * 0.50, cy + hh * 0.28, w * 1.00, hh * 0.20, s * 0.08);
  x2.fill();
  x2.restore();
}

function drawNQueens(x2, pan, T, st, ev, ph, intro) {
  const n = SETUP.n;
  const bodyTop = pan.bodyTop, bodyH = pan.bodyBot - bodyTop;
  const cell = Math.min(pan.w, bodyH) / n;
  const bw = cell * n;
  const bx = pan.x + (pan.w - bw) / 2, by = bodyTop + (bodyH - bw) / 2;
  const pe = eCubic(ph);

  let placeR = -1, placeC = -1, remR = -1, remC = -1, conR = -1, conC = -1;
  if (ev) {
    if (ev[0] === PLACE) { placeR = ev[1]; placeC = ev[2]; }
    else if (ev[0] === REMOVE) { remR = ev[1]; remC = ev[2]; }
    else if (ev[0] === CONFLICT) { conR = ev[1]; conC = ev[2]; }
  }
  const activeRow = placeR >= 0 ? placeR : (conR >= 0 ? conR : (remR >= 0 ? remR : -1));

  x2.save();
  x2.globalAlpha = intro;
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      const cx = bx + c * cell, cy = by + r * cell;
      x2.fillStyle = (r + c) % 2 === 0 ? mixHex(P.bg, P.ink, 0.17) : mixHex(P.bg, P.ink, 0.06);
      x2.fillRect(cx, cy, cell + 0.5, cell + 0.5);
    }
  }
  if (activeRow >= 0) {
    x2.globalAlpha = intro * 0.22;
    x2.fillStyle = P.accent;
    x2.fillRect(bx, by + activeRow * cell, bw, cell);
    x2.globalAlpha = intro;
  }
  // Board frame keeps the checker from bleeding into the background field.
  x2.strokeStyle = rgba(P.ink, 0.28);
  x2.lineWidth = Math.max(1, BASE * 0.0018);
  x2.strokeRect(bx, by, bw, bw);

  for (let r = 0; r < n; r++) {
    const c = st.q[r];
    if (c < 0) continue;
    let s = cell * 0.66, col = st.solved ? R.good : R.cool;
    if (r === remR && c === remC) { s *= (1 - pe * 0.75); col = R.hot; }
    x2.globalAlpha = intro * (r === remR && c === remC ? 1 - pe * 0.4 : 1);
    drawQueen(x2, bx + c * cell + cell / 2, by + r * cell + cell / 2, s, col);
  }
  if (placeR >= 0) {
    x2.globalAlpha = intro * pe;
    drawQueen(x2, bx + placeC * cell + cell / 2, by + placeR * cell + cell / 2,
              cell * 0.66 * (0.55 + 0.45 * pe), R.good);
  }
  if (conR >= 0) {
    const a = Math.sin(clamp(ph) * Math.PI);
    x2.globalAlpha = intro * (0.35 + 0.65 * a);
    x2.strokeStyle = R.hot;
    x2.lineWidth = Math.max(2, cell * 0.09);
    const cx = bx + conC * cell, cy = by + conR * cell, m = cell * 0.28;
    x2.beginPath();
    x2.moveTo(cx + m, cy + m); x2.lineTo(cx + cell - m, cy + cell - m);
    x2.moveTo(cx + cell - m, cy + m); x2.lineTo(cx + m, cy + cell - m);
    x2.stroke();
  }
  if (st.solved) {
    const sPx = clampPx(BASE * 0.028, 13, 32);
    x2.globalAlpha = intro;
    x2.textBaseline = 'alphabetic';
    x2.letterSpacing = (sPx * 0.16) + 'px';
    x2.font = fontStr('body', sPx, { w: 700 });
    const txt = n + ' QUEENS, NO ATTACKS';
    const tw = x2.measureText(txt).width;
    x2.fillStyle = R.good;
    x2.fillText(txt, pan.x + (pan.w - tw) / 2, by - sPx * 0.55);
  }
  x2.restore();

  drawCounters(x2, pan, [
    { k: 'PLACED', v: fmtInt(st.placed), c: R.good },
    { k: 'REJECTED', v: fmtInt(st.conflicts), c: R.hot },
    { k: 'BACKTRACKS', v: fmtInt(st.backtracks), c: R.active },
  ]);
}

/* ---------------------------------------------------------------- traverse */
function drawTraverse(x2, pan, T, st, ev, ph, intro) {
  const nodes = SETUP.nodes, edges = SETUP.edges;
  const isStack = T.setup.container === 'stack';
  const chipPx = clampPx(BASE * 0.024, 12, 28);
  const contH = chipPx * 3.4;
  const bodyTop = pan.bodyTop;
  const bodyBot = pan.bodyBot - contH;
  const bodyH = bodyBot - bodyTop;
  const rad = Math.max(9, Math.min(bodyH, pan.w) * 0.052);
  const gx = pan.x + rad * 1.25, gy = bodyTop + rad * 1.25;
  const gw = pan.w - rad * 2.5, gh = bodyH - rad * 2.5;
  const px_ = (i) => gx + (nodes[i].x - NODEBOX.x0) * NODEBOX.sx * gw;
  const py_ = (i) => gy + (nodes[i].y - NODEBOX.y0) * NODEBOX.sy * gh;
  const pe = eCubic(ph);

  let evNode = -1, evOp = -1, edgeU = -1, edgeV = -1;
  if (ev) {
    evOp = ev[0];
    if (evOp === PUSH || evOp === POP || evOp === VISIT) evNode = ev[1];
    else if (evOp === EDGE) { edgeU = ev[1]; edgeV = ev[2]; }
  }
  const treeKey = new Set(st.edges.map((e) => e[0] + ':' + e[1]));

  x2.save();
  x2.globalAlpha = intro;
  // Plain edges, then the traversal tree on top.
  x2.strokeStyle = rgba(P.ink, 0.16);
  x2.lineWidth = Math.max(1, BASE * 0.0018);
  for (const [u, v] of edges) {
    x2.beginPath(); x2.moveTo(px_(u), py_(u)); x2.lineTo(px_(v), py_(v)); x2.stroke();
  }
  x2.lineWidth = Math.max(2, BASE * 0.0034);
  x2.strokeStyle = R.good;
  for (const [u, v] of st.edges) {
    x2.beginPath(); x2.moveTo(px_(u), py_(u)); x2.lineTo(px_(v), py_(v)); x2.stroke();
  }
  if (edgeU >= 0 && !treeKey.has(edgeU + ':' + edgeV)) {
    x2.globalAlpha = intro * pe;
    x2.beginPath();
    x2.moveTo(px_(edgeU), py_(edgeU));
    x2.lineTo(lerp(px_(edgeU), px_(edgeV), pe), lerp(py_(edgeU), py_(edgeV), pe));
    x2.stroke();
    x2.globalAlpha = intro;
  }

  const nPx = Math.max(10, rad * 0.86);
  x2.textBaseline = 'middle';
  x2.letterSpacing = '0px';
  for (let i = 0; i < nodes.length; i++) {
    const s = st.st[i];
    let col = s === 2 ? R.good : (s === 1 ? R.cool : R.idle);
    let r2 = rad;
    if (i === evNode && evOp === VISIT) { col = mixHex(R.cool, R.good, pe); r2 = rad * (1 + 0.18 * Math.sin(pe * Math.PI)); }
    if (i === evNode && evOp === PUSH && s === 0) { col = R.cool; r2 = rad * (0.55 + 0.45 * pe); }
    x2.fillStyle = col;
    if (BG.glow && s === 2) { x2.shadowColor = col; x2.shadowBlur = rad * 0.7; }
    x2.beginPath(); x2.arc(px_(i), py_(i), r2, 0, TAU); x2.fill();
    x2.shadowBlur = 0;
    if (i === st.cur) {
      x2.strokeStyle = P.accent;
      x2.lineWidth = Math.max(2, rad * 0.16);
      x2.beginPath(); x2.arc(px_(i), py_(i), r2 * 1.34, 0, TAU); x2.stroke();
    }
    if (i === SETUP.start) {
      x2.strokeStyle = rgba(P.accent2, 0.85);
      x2.lineWidth = Math.max(1.5, rad * 0.11);
      x2.beginPath(); x2.arc(px_(i), py_(i), r2 * 1.60, 0, TAU); x2.stroke();
    }
    x2.font = fontStr('body', nPx, { w: 700 });
    const lab = String(i);
    const lw = x2.measureText(lab).width;
    x2.fillStyle = P.bg;
    x2.fillText(lab, px_(i) - lw / 2, py_(i) + 1);
  }
  x2.textBaseline = 'alphabetic';

  // Container strip — the actual reason BFS and DFS differ.
  const label = (isStack ? 'STACK · TOP FIRST' : 'QUEUE · FRONT FIRST');
  const lPx = chipPx * 0.72;
  const cy = pan.bodyBot - contH + chipPx * 0.2;
  x2.letterSpacing = (lPx * 0.14) + 'px';
  x2.font = fontStr('body', lPx, { w: 600 });
  x2.fillStyle = P.dim;
  x2.fillText(label, pan.x, cy + lPx);

  const cont = st.cont;
  const chipW = chipPx * 1.85, chipGap = chipPx * 0.34;
  const maxChips = Math.max(1, Math.floor((pan.w + chipGap) / (chipW + chipGap)));
  // The end that pops is drawn leftmost in BOTH modes — that cell is the next
  // node out, and the pop animation always fades the same slot.
  const ordered = isStack ? cont.slice().reverse() : cont;
  const shown = ordered.slice(0, maxChips);
  const hidden = cont.length - shown.length;
  const cyy = cy + lPx * 1.5;
  shown.forEach((node, k) => {
    let a = 1, sc = 1;
    const newSlot = isStack ? 0 : cont.length - 1;
    const isNew = ev && ev[0] === PUSH && k === newSlot && shown.length === cont.length;
    const isGoing = ev && ev[0] === POP && k === 0;
    if (isNew) { a = pe; sc = 0.6 + 0.4 * pe; }
    if (isGoing) { a = 1 - pe * 0.85; sc = 1 - pe * 0.25; }
    const w = chipW * sc, h = chipPx * 1.5 * sc;
    const x = pan.x + k * (chipW + chipGap) + (chipW - w) / 2;
    x2.globalAlpha = intro * a;
    x2.fillStyle = st.st[node] === 2 ? R.good : R.cool;
    rrectPath(x2, x, cyy + (chipPx * 1.5 - h) / 2, w, h, h * 0.28);
    x2.fill();
    x2.font = fontStr('body', chipPx * 0.78 * sc, { w: 700 });
    const lab = String(node);
    const lw = x2.measureText(lab).width;
    x2.fillStyle = P.bg;
    x2.fillText(lab, x + w / 2 - lw / 2, cyy + chipPx * 1.5 / 2 + chipPx * 0.28 * sc);
  });
  x2.globalAlpha = intro;
  if (hidden > 0) {
    x2.font = fontStr('body', chipPx * 0.7, { w: 600 });
    x2.fillStyle = P.dim;
    const more = '+' + hidden;
    x2.fillText(more, pan.x + shown.length * (chipW + chipGap), cyy + chipPx * 1.05);
  }
  if (!cont.length) {
    x2.font = fontStr('body', chipPx * 0.7, { w: 500 });
    x2.fillStyle = P.dim;
    x2.globalAlpha = intro * 0.7;
    x2.fillText('empty', pan.x, cyy + chipPx * 1.05);
  }
  x2.restore();

  drawCounters(x2, pan, [
    { k: 'VISITED', v: fmtInt(st.visited) + '/' + nodes.length, c: R.good },
    { k: isStack ? 'ON STACK' : 'IN QUEUE', v: fmtInt(st.cont.length), c: R.cool },
  ]);
}

/* The seeded ring layout does not span [0,1]; stretch its bounding box over the
 * panel so a 5-node graph is as big as a 14-node one. */
const NODEBOX = KIND === 'traverse' ? (() => {
  let x0 = 1, x1 = 0, y0 = 1, y1 = 0;
  for (const nd of SETUP.nodes) {
    x0 = Math.min(x0, nd.x); x1 = Math.max(x1, nd.x);
    y0 = Math.min(y0, nd.y); y1 = Math.max(y1, nd.y);
  }
  return { x0, y0, sx: 1 / Math.max(1e-6, x1 - x0), sy: 1 / Math.max(1e-6, y1 - y0) };
})() : null;

const SCENE_DRAW = {
  sort: drawSort, pathfind: drawPathfind, search: drawSearch,
  nqueens: drawNQueens, traverse: drawTraverse,
};

/* ---------------------------------------------------------------- viz */
function drawViz(x2, tv) {
  drawVizChrome(x2, tv);
  const intro = eQuint(clamp(tv / TM.intro));
  const cur = cursorAt(tv);
  const panels = LAY.panels;
  for (const pan of panels) {
    const T = pan.T;
    const idx = Math.min(cur.idx, T.def.n);
    const st = stateAt(T, idx);
    const ev = idx < T.def.n ? T.def.events[idx] : null;
    const ph = idx < T.def.n ? cur.ph : 1;
    pan.tv = tv;
    pan.bodyTop = drawPanelHead(x2, pan, idx, tv);
    pan.bodyBot = countersTop(pan);
    SCENE_DRAW[KIND](x2, pan, T, st, ev, ph, intro);
  }
}

/* ---------------------------------------------------------------- background */
let bgState = null;

function initBg() {
  const r = rngFor('bg');
  const st = { style: BG.style };
  if (BG.style === 'grid') {
    st.cells = r.i(10, 14);
    st.drift = r.u(0.004, 0.012);
  } else if (BG.style === 'dots') {
    st.gap = r.u(0.038, 0.052);
    st.drift = r.u(0.002, 0.008);
  }
  if (BG.glow) {
    st.glowX = r.u(0.3, 0.7);
    st.glowY = r.u(0.1, 0.3);
  }
  bgState = st;
}

function drawBg(t) {
  ctx.save();
  if (P.mode === 'light') {
    ctx.fillStyle = P.bg; ctx.fillRect(0, 0, W, H);
    const g = ctx.createRadialGradient(W / 2, H * 0.4, 0, W / 2, H * 0.4, Math.max(W, H) * 0.8);
    g.addColorStop(0, rgba(P.bg2, 0)); g.addColorStop(1, rgba(P.bg2, 0.55));
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  } else {
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, P.bg); g.addColorStop(0.55, P.bg); g.addColorStop(1, mixHex(P.bg, P.bg2, 0.6));
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  }

  if (bgState.style === 'grid') {
    const cell = W / bgState.cells;
    const off = (t * cell * bgState.drift) % cell;
    ctx.strokeStyle = rgba(P.ink, 0.05);
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x = -cell + off; x < W + cell; x += cell) { ctx.moveTo(x, 0); ctx.lineTo(x, H); }
    for (let y = -cell + off; y < H + cell; y += cell) { ctx.moveTo(0, y); ctx.lineTo(W, y); }
    ctx.stroke();
  } else if (bgState.style === 'dots') {
    const gap = BASE * bgState.gap;
    const off = (t * gap * bgState.drift) % gap;
    ctx.fillStyle = rgba(P.ink, 0.07);
    for (let y = -gap + off; y < H + gap; y += gap) {
      for (let x = -gap + off; x < W + gap; x += gap) ctx.fillRect(x, y, 1.6, 1.6);
    }
  }

  if (BG.glow && bgState.glowX !== undefined) {
    const gx = W * bgState.glowX, gy = H * bgState.glowY;
    const g = ctx.createRadialGradient(gx, gy, 0, gx, gy, BASE * 0.75);
    g.addColorStop(0, rgba(P.accent, 0.07 + 0.02 * Math.sin(t * 0.4)));
    g.addColorStop(1, rgba(P.accent, 0));
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  }
  ctx.restore();
}

/* ---------------------------------------------------------------- post fx
 * Post-processing used to cost 30-55 ms of every frame: ~60 tiled drawImages
 * for the grain (in `overlay` mode, i.e. a full-frame per-pixel blend each),
 * a pattern fill for the scanlines and a fresh radial gradient for the
 * vignette. All of it is static except the grain's offset, so it is baked once
 * per resize into two device-resolution layers and blitted twice per frame.
 */
let grainLayers = [], grainSeq = [], staticOverlay = null;
const GRAIN_PAD = 256;

function initPost() {
  const dw = Math.max(1, Math.round(W * DPR)), dh = Math.max(1, Math.round(H * DPR));
  grainLayers = []; grainSeq = [];
  const r = rngFor('grain');
  if ((BG.grain || 0) > 0.001) {
    // One 256px noise tile per layer, pre-tiled into a frame-sized canvas with
    // a margin, so the per-frame offset still animates it with ONE drawImage.
    for (let k = 0; k < 3; k++) {
      const tile = document.createElement('canvas');
      tile.width = 256; tile.height = 256;
      const tx = tile.getContext('2d');
      const id = tx.createImageData(256, 256);
      for (let i = 0; i < id.data.length; i += 4) {
        const v = (r.f() * 255) | 0;
        id.data[i] = v; id.data[i + 1] = v; id.data[i + 2] = v; id.data[i + 3] = 255;
      }
      tx.putImageData(id, 0, 0);
      const layer = document.createElement('canvas');
      layer.width = dw + GRAIN_PAD; layer.height = dh + GRAIN_PAD;
      const lx = layer.getContext('2d');
      for (let y = 0; y < layer.height; y += 256) {
        for (let x = 0; x < layer.width; x += 256) lx.drawImage(tile, x, y);
      }
      grainLayers.push(layer);
    }
    for (let i = 0; i < 64; i++) grainSeq.push([r.i(0, GRAIN_PAD - 1), r.i(0, GRAIN_PAD - 1), r.i(0, 2)]);
  }

  // Scanlines + vignette never change: bake both into one layer, alpha included.
  staticOverlay = null;
  const vig = BG.vignette || 0;
  if (BG.scanlines || vig > 0.005) {
    const c = document.createElement('canvas');
    c.width = dw; c.height = dh;
    const x2 = c.getContext('2d');
    if (BG.scanlines) {
      const pat = document.createElement('canvas');
      pat.width = 4; pat.height = 3;
      const px = pat.getContext('2d');
      px.fillStyle = 'rgba(0,0,0,1)';
      px.fillRect(0, 2, 4, 1);
      x2.globalAlpha = BG.scanlines;
      x2.fillStyle = x2.createPattern(pat, 'repeat');
      x2.fillRect(0, 0, dw, dh);
      x2.globalAlpha = 1;
    }
    if (vig > 0.005) {
      const dark = P.mode !== 'light';
      const base = Math.min(dw, dh);
      const g = x2.createRadialGradient(dw / 2, dh / 2, base * 0.35,
                                        dw / 2, dh / 2, Math.max(dw, dh) * 0.75);
      g.addColorStop(0, 'rgba(0,0,0,0)');
      g.addColorStop(1, dark ? `rgba(0,0,6,${vig})` : `rgba(46,32,14,${vig})`);
      x2.fillStyle = g; x2.fillRect(0, 0, dw, dh);
    }
    staticOverlay = c;
  }
}

function drawPost(t) {
  const grain = BG.grain || 0;
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);          // layers are device-resolution
  if (grain > 0.001 && grainLayers.length) {
    const [ox, oy, ti] = grainSeq[Math.floor(t * 24) % grainSeq.length];
    ctx.globalAlpha = grain;
    ctx.globalCompositeOperation = 'overlay';
    ctx.drawImage(grainLayers[ti], -ox, -oy);
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
  }
  if (staticOverlay) ctx.drawImage(staticOverlay, 0, 0);
  ctx.restore();
}

/* ---------------------------------------------------------------- audio */
let ac = null, master = null, schedTimer = null;
let plan = null;

const MOODS = {
  ambient:   { padType: 'sawtooth', padGain: 0.050, filter: 900,  pluck: 'triangle', pDecay: 0.55, pGain: 0.15, bass: 'held',  hat: 0 },
  warm:      { padType: 'triangle', padGain: 0.075, filter: 1400, pluck: 'marimba',  pDecay: 0.45, pGain: 0.17, bass: 'held',  hat: 0.30 },
  soft:      { padType: 'triangle', padGain: 0.045, filter: 1100, pluck: 'felt',     pDecay: 0.65, pGain: 0.15, bass: 'held',  hat: 0 },
  darksynth: { padType: 'sawtooth', padGain: 0.055, filter: 650,  pluck: 'square',   pDecay: 0.16, pGain: 0.07, bass: 'pulse', hat: 0.75 },
  playful:   { padType: 'triangle', padGain: 0.045, filter: 1600, pluck: 'marimba',  pDecay: 0.30, pGain: 0.17, bass: 'held',  hat: 0.45 },
  spacey:    { padType: 'sawtooth', padGain: 0.060, filter: 600,  pluck: 'sine',     pDecay: 1.1,  pGain: 0.12, bass: 'drone', hat: 0 },
  techy:     { padType: 'triangle', padGain: 0.030, filter: 1000, pluck: 'square',   pDecay: 0.11, pGain: 0.08, bass: 'drone', hat: 0.35 },
};

function midiF(m) { return 440 * Math.pow(2, (m - 69) / 12); }

function buildPlan() {
  const M = SPEC.music;
  if (!M || !M.enabled || NO_MUSIC) return null;
  const r = rngFor('music' + (M.seed || 0));
  const mood = MOODS[M.mood] || MOODS.ambient;
  const stepDur = 60 / M.tempo / 2;
  const totalSteps = Math.ceil(DUR / stepDur) + 8;
  const bars = Math.ceil(totalSteps / 8);
  const mode = M.mode, Lm = mode.length;
  const degAt = (i) => M.root + mode[((i % Lm) + Lm) % Lm] + 12 * Math.floor(i / Lm);
  const progPool = [0, 1, 2, 3, 4].slice(0, Lm);
  const prog = [0];
  for (let i = 1; i < 4; i++) {
    const opts = progPool.filter(d => d !== prog[i - 1]);
    prog.push(opts[r.i(0, opts.length - 1)]);
  }
  const chords = [];
  for (let b = 0; b < bars; b++) {
    const d = prog[b % 4];
    chords.push([degAt(d), degAt(d + 2), degAt(d + 4)]);
  }
  const steps = [];
  for (let k = 0; k < totalSteps; k++) {
    const bar = Math.floor(k / 8);
    const chord = chords[Math.min(bar, chords.length - 1)];
    let pluck = null;
    if (r.chance(M.density)) {
      const oct = r.chance(0.35) ? 24 : 12;
      pluck = (r.chance(0.7) ? chord[r.i(0, 2)] : degAt(prog[bar % 4] + r.i(0, Lm - 1))) + oct;
    }
    steps.push({
      pluck,
      hat: mood.hat > 0 && (M.mood === 'darksynth' ? k % 2 === 1 : r.chance(mood.hat * 0.5)),
      hatV: r.u(0.5, 1),
    });
  }
  return { stepDur, steps, chords, mood, M };
}

function initAudio() {
  if (!plan || ac) return;
  try {
    ac = new (window.AudioContext || window.webkitAudioContext)();
  } catch (e) { return; }
  const mood = plan.mood;
  master = ac.createGain(); master.gain.value = 0.8;
  const comp = ac.createDynamicsCompressor();
  comp.threshold.value = -20; comp.knee.value = 18; comp.ratio.value = 3;
  comp.attack.value = 0.01; comp.release.value = 0.24;
  master.connect(comp); comp.connect(ac.destination);

  const bus = ac.createGain(); bus.gain.value = 1; bus.connect(master);
  const echo = ac.createDelay(2.0);
  echo.delayTime.value = plan.stepDur * 3;
  const fb = ac.createGain(); fb.gain.value = 0.30;
  const elp = ac.createBiquadFilter(); elp.type = 'lowpass'; elp.frequency.value = 3200;
  echo.connect(fb); fb.connect(elp); elp.connect(echo);
  const wet = ac.createGain(); wet.gain.value = 0.18;
  echo.connect(wet); wet.connect(master);

  const padFilter = ac.createBiquadFilter();
  padFilter.type = 'lowpass'; padFilter.frequency.value = mood.filter; padFilter.Q.value = 0.6;
  const lfo = ac.createOscillator(); lfo.frequency.value = 0.07;
  const lfoG = ac.createGain(); lfoG.gain.value = mood.filter * 0.4;
  lfo.connect(lfoG); lfoG.connect(padFilter.frequency); lfo.start();
  padFilter.connect(bus);

  const noiseBuf = ac.createBuffer(1, ac.sampleRate * 0.2, ac.sampleRate);
  { const d = noiseBuf.getChannelData(0); const nr = rngFor('noise'); for (let i = 0; i < d.length; i++) d[i] = nr.f() * 2 - 1; }

  const t0 = ac.currentTime + 0.12;
  const stepDur = plan.stepDur;
  const barDur = stepDur * 8;
  const endT = t0 + DUR;

  const padVoice = (freq, at, dur) => {
    const g = ac.createGain(); g.gain.value = 0;
    g.gain.setValueAtTime(0, at);
    g.gain.linearRampToValueAtTime(plan.mood.padGain, at + Math.min(1.2, dur * 0.4));
    g.gain.setValueAtTime(plan.mood.padGain, Math.max(at, at + dur - 0.4));
    g.gain.linearRampToValueAtTime(0.0001, at + dur + 0.3);
    for (const det of [-6, 6]) {
      const o = ac.createOscillator();
      o.type = plan.mood.padType; o.frequency.value = freq; o.detune.value = det;
      o.connect(g); o.start(at); o.stop(at + dur + 0.5);
    }
    g.connect(padFilter);
  };
  const pluckAt = (midi, at, vel) => {
    const f = midiF(midi);
    const g = ac.createGain();
    const peak = plan.mood.pGain * vel;
    g.gain.setValueAtTime(0, at);
    g.gain.linearRampToValueAtTime(peak, at + 0.010);
    g.gain.exponentialRampToValueAtTime(0.0001, at + plan.mood.pDecay);
    const mk = (type, freq, mult) => {
      const o = ac.createOscillator(); o.type = type; o.frequency.value = freq;
      const og = ac.createGain(); og.gain.value = mult;
      o.connect(og); og.connect(g); o.start(at); o.stop(at + plan.mood.pDecay + 0.1);
    };
    if (plan.mood.pluck === 'marimba') { mk('sine', f, 0.8); mk('sine', f * 3.02, 0.15); }
    else if (plan.mood.pluck === 'felt') { mk('triangle', f, 0.75); mk('sine', f * 2, 0.12); }
    else mk(plan.mood.pluck, f, 0.85);
    g.connect(bus); g.connect(echo);
  };
  const bassAt = (midi, at, dur, gain) => {
    const o = ac.createOscillator(); o.type = 'sine'; o.frequency.value = midiF(midi - 12);
    const g = ac.createGain();
    g.gain.setValueAtTime(0, at);
    g.gain.linearRampToValueAtTime(gain, at + 0.06);
    g.gain.setValueAtTime(gain, Math.max(at, at + dur - 0.15));
    g.gain.linearRampToValueAtTime(0.0001, at + dur);
    o.connect(g); g.connect(bus); o.start(at); o.stop(at + dur + 0.1);
  };
  const hatAt = (at, vel) => {
    const src = ac.createBufferSource(); src.buffer = noiseBuf;
    const hp = ac.createBiquadFilter(); hp.type = 'highpass'; hp.frequency.value = 6500;
    const g = ac.createGain();
    g.gain.setValueAtTime(0.045 * vel, at);
    g.gain.exponentialRampToValueAtTime(0.0001, at + 0.045);
    src.connect(hp); hp.connect(g); g.connect(bus);
    src.start(at); src.stop(at + 0.06);
  };

  let bar = 0, step = 0;
  const nBars = Math.ceil(DUR / barDur);
  const schedule = () => {
    const horizon = ac.currentTime + 0.45;
    while (bar < nBars && t0 + bar * barDur < horizon) {
      const at = t0 + bar * barDur;
      if (at < endT - 0.5) {
        const chord = plan.chords[Math.min(bar, plan.chords.length - 1)];
        for (const m of chord) padVoice(midiF(m), at, barDur);
        if (plan.mood.bass === 'held') bassAt(chord[0], at, barDur, 0.13);
        else if (plan.mood.bass === 'drone') bassAt(chord[0], at, barDur + 0.2, 0.11);
      }
      bar++;
    }
    while (step < plan.steps.length && t0 + step * stepDur < horizon) {
      const at = t0 + step * stepDur;
      if (at < endT - 0.6) {
        const st = plan.steps[step];
        if (st.pluck !== null) pluckAt(st.pluck, at, 1);
        if (st.hat) hatAt(at, st.hatV);
        if (plan.mood.bass === 'pulse' && step % 2 === 0) {
          const chord = plan.chords[Math.min(Math.floor(step / 8), plan.chords.length - 1)];
          bassAt(chord[0], at, stepDur * 0.85, 0.12);
        }
      }
      step++;
    }
    if (ac.currentTime > endT + 0.5 && schedTimer) { clearInterval(schedTimer); schedTimer = null; }
  };
  master.gain.setValueAtTime(0.8, endT - 1.0);
  master.gain.linearRampToValueAtTime(0.0001, endT - 0.05);
  schedule();
  schedTimer = setInterval(schedule, 110);
}

function stopAudio() {
  if (schedTimer) { clearInterval(schedTimer); schedTimer = null; }
  if (ac) { try { ac.close(); } catch (e) {} ac = null; master = null; }
}

/* ---------------------------------------------------------------- frame */
function renderSection(fn, tLocal, alpha) {
  // Opaque section: draw straight to the stage. The offscreen layer only earns
  // its full-frame clear + composite during the two crossfades.
  if (alpha >= 0.999) {
    ctx.save();
    fn(ctx, tLocal);
    ctx.restore();
    return;
  }
  const x2 = L.x;
  x2.save();
  x2.setTransform(DPR, 0, 0, DPR, 0, 0);
  x2.clearRect(0, 0, W, H);
  fn(x2, tLocal);
  x2.restore();
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.drawImage(L.c, 0, 0, W, H);
  ctx.restore();
}

const xfp = (t, b) => smooth(clamp((t - (b - XF / 2)) / XF));

function renderFrame(t) {
  t = clamp(t, 0, DUR);
  drawBg(t);
  const p1 = xfp(t, T1), p2 = xfp(t, T2);
  if (p1 < 1) renderSection(drawTitleCard, t, 1 - p1);
  const vizA = p1 * (1 - p2);
  if (vizA > 0.001) renderSection(drawViz, t - T1, vizA);
  if (p2 > 0.001) renderSection(drawOutro, t - T2, p2);
  drawPost(t);
  updateHud(t);
}

/* ---------------------------------------------------------------- playback */
let started = false, paused = false, tPlay = 0, lastNow = 0, elapsed = 0;

const $ = (id) => document.getElementById(id);

function updateHud(t) {
  if (HUD_OFF) return;
  const bar = $('barfill');
  if (bar) bar.style.width = (clamp(t / DUR) * 100).toFixed(2) + '%';
}

function start() {
  if (started) return;
  started = true;
  const boot = $('boot');
  if (boot) boot.classList.add('gone');
  const hud = $('hud');
  if (hud && !HUD_OFF) {
    hud.classList.add('on');
    setTimeout(() => { const k = $('keys'); if (k) k.classList.add('ghost'); }, 4200);
  }
  if (!FIXED && !NO_MUSIC) { try { initAudio(); if (ac && ac.state === 'suspended') ac.resume(); } catch (e) {} }
  lastNow = performance.now();
}

function restart() {
  tPlay = 0;
  stopAudio();
  if (started && !FIXED && !NO_MUSIC) { try { initAudio(); } catch (e) {} }
}

function animate() {
  requestAnimationFrame(animate);
  const now = performance.now();
  let dt = (now - lastNow) / 1000;
  lastNow = now;
  if (dt > 0.1) dt = 0.1;
  if (started && !paused) {
    tPlay += dt;
    if (tPlay >= DUR) {
      if (LOOP) restart();
      else tPlay = DUR;
    }
  }
  renderFrame(started ? tPlay : Math.min(0.0, tPlay));
}

/* controls */
window.addEventListener('pointerdown', start);
window.addEventListener('keydown', (e) => {
  if (e.code === 'Space') { if (!started) start(); else { paused = !paused; if (ac) (paused ? ac.suspend() : ac.resume()); const pi = $('paused'); if (pi) pi.style.opacity = paused ? 1 : 0; } e.preventDefault(); }
  else if (e.key === 'ArrowRight') { tPlay = clamp(tPlay + 5, 0, DUR); }
  else if (e.key === 'ArrowLeft') { tPlay = clamp(tPlay - 5, 0, DUR); }
  else if (e.key === 'r' || e.key === 'R') restart();
  else if (e.key === 'l' || e.key === 'L') { LOOP = !LOOP; }
  else if (e.key === 'h' || e.key === 'H') { const hud = $('hud'); if (hud) hud.classList.toggle('on'); }
});

let resizeT = null;
window.addEventListener('resize', () => {
  clearTimeout(resizeT);
  resizeT = setTimeout(() => { sizeAll(); initBg(); initPost(); buildLayouts(); renderFrame(started ? tPlay : 0); }, 140);
});

/* ---------------------------------------------------------------- harness */
window.__start = start;
window.__tick = (dt) => { elapsed = clamp(elapsed + dt, 0, DUR); tPlay = elapsed; if (!started) started = true; renderFrame(elapsed); };
window.__seek = (t) => { elapsed = clamp(t, 0, DUR); tPlay = elapsed; if (!started) started = true; renderFrame(elapsed); };

/* ---------------------------------------------------------------- boot */
async function preloadFonts() {
  const wants = [
    fontStr('display', 64),
    fontStr('body', 32),
    fontStr('body', 32, { w: 500 }),
    fontStr('body', 32, { w: 600 }),
    fontStr('body', 32, { w: 700 }),
  ];
  try {
    await Promise.race([
      Promise.allSettled(wants.map(f => document.fonts.load(f, 'AaBb019'))).then(() => document.fonts.ready),
      new Promise(res => setTimeout(res, 2500)),
    ]);
  } catch (e) { /* fallback stacks are fine */ }
}

(async function init() {
  try {
    sizeAll();
    await preloadFonts();
    plan = buildPlan();
    initBg();
    initPost();
    buildLayouts();
    const t0 = parseFloat(PARAMS.get('t') || '0') || 0;
    if (t0 > 0) tPlay = elapsed = clamp(t0, 0, DUR);
    renderFrame(tPlay);
    if (!FIXED) animate();
    window.__READY__ = true;
    if (AUTOSTART) setTimeout(start, 120);
  } catch (err) {
    showFatal('ENGINE INIT FAILED', String(err && err.stack || err));
  }
})();

})();
