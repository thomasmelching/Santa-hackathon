#!/usr/bin/env node
/* Independent check of the sleigh cockpit page (web/cockpit.html) against a real server.

   /opt/homebrew/bin/node tests/k_t_cockpit_check.mjs [pagePath] [--only=A|B] [--speed=2] [--tag=name]

   pagePath defaults to /web/cockpit.html. Use "/" to prove the harness on the current dashboard
   (cockpit-only checks are then skipped).

   What it does, by itself:
     - starts its OWN server on port 8792 with SLEIGH_DATA=tests/k_t_data (test mode, later replay mode)
     - drives headless Chrome over the DevTools protocol at 1920x1080
     - runs change_wish.py against tests/k_t_data only
     - prints PASS / FAIL / WARN / SKIP per check, saves screenshots and a JSON report to
       /private/tmp/claude-501/s/562180533489/scratchpad/cockpit-test/
     - stops the server and Chrome (by pid) whatever happens
   It never talks to port 8080 or 8791 and never uses live mode. */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const DATA = path.join(HERE, 'k_t_data');
const PORT = 8792;
const ORIGIN = `http://127.0.0.1:${PORT}`;
const SHOTS = '/private/tmp/claude-501/s/562180533489/scratchpad/cockpit-test';
const CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const PY = path.join(ROOT, '.venv', 'bin', 'python');

const argv = process.argv.slice(2);
const flags = Object.fromEntries(argv.filter(a => a.startsWith('--')).map(a => { const [k, v = '1'] = a.slice(2).split('='); return [k, v]; }));
const PAGE = argv.find(a => !a.startsWith('--')) || '/web/cockpit.html';
const ONLY = String(flags.only || '').toUpperCase();
const SPEED = Number(flags.speed || 2);
const TAG = flags.tag || (PAGE === '/' ? 'selftest' : path.basename(PAGE).replace(/\.html?$/, ''));

const SEED = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'kids.seed.json'), 'utf8'));
const KIDS = SEED.stops.map(s => s.kid);
const WISHES = [['Mila', 'Barbie doll'], ['Sam', 'toy dog'], ['Hana', 'LEGO set']];
const AREAS = ['North', 'Middle', 'West and south'];
const FORBIDDEN = ['Aiko', 'Noor', 'Mateo', 'Zuri', 'Pinecrest', 'Hollow Creek', 'mph', 'Reindeer power',
  'Change one wish', 'Change three', 'Everything on this page is simulated'];
const REQUIRED_IDS = ['stops', 'stopsNote', 'lanes', 'flowNote', 'gauges', 'pad', 'authTxt', 'callout', 'term',
  'pipWatcher', 'pipAuth', 'mAuth', 'pipWriter', 'writerTxt'];
const SECRET_NAMES = ['XAI_API_KEY', 'FAKESTORE_USERNAME', 'FAKESTORE_PASSWORD', 'CARD_NUMBER', 'CARD_EXPIRY', 'CARD_CVV', 'SHIP_ADDRESS'];
const RAW_TOKENS = /pickup_today|in_stock|no_store|run_finished|search_started|search_result|route_updated|followup_sent|checks_done|lead_plan|change_detected|auth_ok|undefined|\[object Object\]|NaN/;

const sleep = ms => new Promise(r => setTimeout(r, ms));
const lower = s => String(s == null ? '' : s).toLowerCase().replace(/\s+/g, ' ').trim();
const has = (text, needle) => !!lower(needle) && lower(text).includes(lower(needle));
const cut = (s, n = 160) => { s = String(s == null ? '' : s); return s.length > n ? s.slice(0, n - 1) + '…' : s; };
const escRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const kidRe = Object.fromEntries(KIDS.map(k => [k, new RegExp(`(^|[^\\p{L}])${escRe(k)}($|[^\\p{L}])`, 'iu')]));
const kidIn = (text, kid) => kidRe[kid].test(String(text || ''));
const firstKid = text => {
  let best = null, at = Infinity;
  for (const k of KIDS) { const m = kidRe[k].exec(String(text || '')); if (m && m.index < at) { at = m.index; best = k; } }
  return best;
};

/* ---------------------------------------------------------------- results */
const results = [];
const shots = [];
const notes = {};      // extra evidence for the JSON report
function check(id, ok, detail = '') {
  const status = ok === true ? 'PASS' : ok === false ? 'FAIL' : String(ok);
  results.push({ id, status, detail });
  console.log(`${status.padEnd(4)} ${id}${detail ? '  ::  ' + detail : ''}`);
}
const say = msg => console.log(`---- ${msg}`);

/* ---------------------------------------------------------------- own server */
let server = null;
function portBusy(port) {
  return new Promise(resolve => {
    const s = net.connect({ host: '127.0.0.1', port });
    s.once('connect', () => { s.destroy(); resolve(true); });
    s.once('error', () => resolve(false));
    s.setTimeout(1000, () => { s.destroy(); resolve(false); });
  });
}
function prepareData() {
  fs.mkdirSync(path.join(DATA, 'saved_runs'), { recursive: true });
  const src = path.join(ROOT, 'data', 'saved_runs');
  for (const f of fs.readdirSync(src)) if (f.endsWith('.json')) fs.copyFileSync(path.join(src, f), path.join(DATA, 'saved_runs', f));
  const geo = path.join(ROOT, 'data', 'geocode_cache.json');      // so a replay never has to ask a map service
  if (fs.existsSync(geo)) fs.copyFileSync(geo, path.join(DATA, 'geocode_cache.json'));
  if (!fs.existsSync(path.join(DATA, '.gitignore'))) fs.writeFileSync(path.join(DATA, '.gitignore'), '*\n');
  for (const f of ['kids.json', 'state.json']) fs.rmSync(path.join(DATA, f), { force: true });
}
async function startServer(mode) {
  if (mode !== 'test' && mode !== 'replay') throw new Error('this harness never starts live mode');
  if (await portBusy(PORT)) throw new Error(`port ${PORT} is already in use by something else; not touching it`);
  prepareData();
  const env = { ...process.env, SLEIGH_DATA: DATA, ELF_MODE: mode, SLEIGH_SPEED: String(SPEED) };
  for (const k of ['OP_ENV_ID', 'ELF_RUN_MODULE', 'ELF_UNLOCK_MODULE', 'OP_BIN', 'ELF_PAUSE_SCALE', ...SECRET_NAMES]) delete env[k];
  const logPath = path.join(DATA, `k_t_server_${mode}.log`);
  const fd = fs.openSync(logPath, 'w');
  const proc = spawn(PY, ['-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', String(PORT)],
    { cwd: ROOT, env, stdio: ['ignore', fd, fd] });
  fs.closeSync(fd);
  const me = server = { proc, mode, logPath, exited: false };
  proc.on('exit', () => { me.exited = true; });
  const t0 = Date.now();
  for (;;) {
    if (me.exited) throw new Error(`own server exited at start, see ${logPath}`);
    try {
      const r = await fetch(`${ORIGIN}/api/state`);
      if (r.ok) {
        const s = await r.json();
        if (s.mode !== mode) throw Object.assign(new Error(`own server came up in mode ${s.mode}, wanted ${mode}`), { fatal: true });
        break;
      }
    } catch (e) { if (e.fatal) throw e; }
    if (Date.now() - t0 > 25000) throw new Error(`own server did not answer within 25 s, see ${logPath}`);
    await sleep(200);
  }
  say(`own server up: pid ${proc.pid}, port ${PORT}, mode ${mode}, speed ${SPEED}, data ${DATA}`);
}
async function stopServer() {
  const me = server; server = null;
  if (!me || me.exited) return;
  try { me.proc.kill('SIGTERM'); } catch {}
  for (let i = 0; i < 60 && !me.exited; i++) await sleep(100);
  if (!me.exited) { try { me.proc.kill('SIGKILL'); } catch {} for (let i = 0; i < 20 && !me.exited; i++) await sleep(100); }
  say(`own server stopped (pid ${me.proc.pid})`);
}
async function control(action) {     // only ever sent to the harness's own server
  const r = await fetch(`${ORIGIN}/api/control`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action }) });
  return r.ok ? r.json() : null;
}
const serverState = async () => (await fetch(`${ORIGIN}/api/state`)).json();

function changeWish(pairs) {
  return new Promise((resolve, reject) => {
    const env = { ...process.env, SLEIGH_DATA: DATA };
    if (env.SLEIGH_DATA !== DATA || !DATA.includes(`${path.sep}tests${path.sep}k_t_data`)) return reject(new Error('refusing to run change_wish.py without the harness data folder'));
    const p = spawn(PY, ['change_wish.py', ...pairs.flat()], { cwd: ROOT, env, stdio: ['ignore', 'pipe', 'pipe'] });
    let out = '';
    p.stdout.on('data', d => { out += d; }); p.stderr.on('data', d => { out += d; });
    p.on('exit', code => code === 0 ? resolve(out.trim()) : reject(new Error(`change_wish.py failed (${code}): ${out.trim()}`)));
  });
}

/* ---------------------------------------------------------------- server truth over SSE (own server only) */
let sse = null;
function connectSSE() {
  const ctl = new AbortController();
  const me = { events: [], states: [], ctl };
  me.done = (async () => {
    try {
      const res = await fetch(`${ORIGIN}/api/events`, { signal: ctl.signal });
      const dec = new TextDecoder();
      let buf = '';
      for await (const chunk of res.body) {
        buf += dec.decode(chunk, { stream: true });
        let i;
        while ((i = buf.indexOf('\n\n')) >= 0) {
          const block = buf.slice(0, i); buf = buf.slice(i + 2);
          for (const line of block.split('\n')) {
            if (!line.startsWith('data: ')) continue;
            try { const ev = JSON.parse(line.slice(6)); ev._rt = Date.now(); (ev.type === 'state' ? me.states : me.events).push(ev); } catch {}
          }
        }
      }
    } catch { /* aborted, or the server went away */ }
  })();
  return me;
}
const evs = (type, since = 0) => sse.events.filter(e => e.type === type && e._rt >= since);
const stateAt = t => { let s = null; for (const x of sse.states) { if (x._rt <= t) s = x; else break; } return s; };

/* ---------------------------------------------------------------- Chrome over the DevTools protocol */
let chrome = null, cdp = null;
const consoleErrors = [], consoleWarnings = [], pageExceptions = [], requests = [], failedRequests = [], badStatus = [];
class Cdp {
  constructor(ws) {
    this.ws = ws; this.id = 0; this.waiters = new Map(); this.handlers = new Map();
    ws.addEventListener('message', m => {
      const d = JSON.parse(m.data);
      if (d.id) {
        const w = this.waiters.get(d.id);
        if (w) { this.waiters.delete(d.id); clearTimeout(w.timer); d.error ? w.reject(new Error(`${w.method}: ${d.error.message}`)) : w.resolve(d.result); }
      } else if (d.method) for (const fn of this.handlers.get(d.method) || []) { try { fn(d.params); } catch {} }
    });
  }
  send(method, params = {}, timeout = 20000) {
    return new Promise((resolve, reject) => {
      const id = ++this.id;
      const timer = setTimeout(() => { this.waiters.delete(id); reject(new Error(`${method}: no answer from Chrome in ${timeout} ms`)); }, timeout);
      this.waiters.set(id, { resolve, reject, timer, method });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  on(method, fn) { if (!this.handlers.has(method)) this.handlers.set(method, []); this.handlers.get(method).push(fn); }
}
async function startChrome() {
  fs.mkdirSync(SHOTS, { recursive: true });
  const prof = path.join(SHOTS, `k_t_profile_${process.pid}`);
  fs.rmSync(prof, { recursive: true, force: true });
  const proc = spawn(CHROME, ['--headless=new', '--disable-gpu', '--remote-debugging-port=0', `--user-data-dir=${prof}`,
    '--window-size=1920,1080', '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--mute-audio',
    '--disable-background-networking', '--disable-component-update', '--disable-sync', '--no-pings',
    '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows',
    'about:blank'], { stdio: 'ignore' });
  chrome = { proc, prof, exited: false };
  proc.on('exit', () => { chrome && (chrome.exited = true); });
  let port = null;
  for (let i = 0; i < 100 && !port; i++) {
    try { port = Number(fs.readFileSync(path.join(prof, 'DevToolsActivePort'), 'utf8').split('\n')[0]) || null; } catch {}
    if (!port) await sleep(150);
  }
  if (!port) throw new Error('Chrome did not open its DevTools port');
  let targets = null;
  for (let i = 0; i < 40 && !targets; i++) { try { targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); } catch { await sleep(150); } }
  const page = (targets || []).find(t => t.type === 'page');
  if (!page) throw new Error('Chrome has no page target');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.addEventListener('open', res); ws.addEventListener('error', () => rej(new Error('DevTools socket failed'))); });
  cdp = new Cdp(ws);
  const urls = new Map();
  cdp.on('Runtime.consoleAPICalled', p => {
    const text = (p.args || []).map(a => a.value ?? a.description ?? '').join(' ');
    if (p.type === 'error' || p.type === 'assert') consoleErrors.push(cut(text, 400));
    else if (p.type === 'warning') consoleWarnings.push(cut(text, 400));
  });
  cdp.on('Runtime.exceptionThrown', p => pageExceptions.push(cut(`${p.exceptionDetails.text} ${p.exceptionDetails.exception?.description || ''} (line ${p.exceptionDetails.lineNumber})`, 500)));
  cdp.on('Log.entryAdded', p => { if (p.entry.level === 'error') consoleErrors.push(cut(`[${p.entry.source}] ${p.entry.text} ${p.entry.url || ''}`, 400)); });
  cdp.on('Network.requestWillBeSent', p => { urls.set(p.requestId, p.request.url); requests.push({ url: p.request.url, type: p.type || '', method: p.request.method }); });
  cdp.on('Network.webSocketCreated', p => requests.push({ url: p.url, type: 'WebSocket', method: 'GET' }));
  cdp.on('Network.responseReceived', p => { if (p.response.status >= 400) badStatus.push(`${p.response.status} ${p.response.url}`); if (p.type === 'Document') notes.documentStatus = p.response.status; });
  cdp.on('Network.loadingFailed', p => { if (!p.canceled) failedRequests.push(`${p.errorText} ${urls.get(p.requestId) || ''}`); });
  for (const d of ['Runtime', 'Page', 'Network', 'Log']) await cdp.send(`${d}.enable`);
  await setViewport(1920, 1080);
  await cdp.send('Page.addScriptToEvaluateOnNewDocument', { source: `(${pageAgent.toString()})(${JSON.stringify(KIDS)}, ${JSON.stringify(FORBIDDEN)});` });
  say(`Chrome up: pid ${proc.pid}, DevTools port ${port}`);
}
async function stopChrome() {
  const me = chrome; chrome = null;
  if (!me) return;
  try { cdp && cdp.ws.close(); } catch {}
  if (!me.exited) { try { me.proc.kill('SIGTERM'); } catch {} for (let i = 0; i < 30 && !me.exited; i++) await sleep(100); }
  if (!me.exited) { try { me.proc.kill('SIGKILL'); } catch {} }
  await sleep(200);
  fs.rmSync(me.prof, { recursive: true, force: true });
  say(`Chrome stopped (pid ${me.proc.pid})`);
}
const setViewport = (w, h) => cdp.send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false });
async function evalPage(expression) {
  const r = await cdp.send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
  if (r.exceptionDetails) throw new Error('page eval failed: ' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
  return r.result.value;
}
async function shot(name, w = 1920) {
  const file = path.join(SHOTS, `${TAG}-${name}-${w}.png`);
  try {
    const r = await cdp.send('Page.captureScreenshot', { format: 'png' });
    fs.writeFileSync(file, Buffer.from(r.data, 'base64'));
    shots.push(file);
    console.log(`SHOT ${file}`);
  } catch (e) { console.log(`SHOT FAILED ${name}: ${e.message}`); }
  return file;
}
async function press(key) {
  const code = /^[a-z]$/i.test(key) ? 'Key' + key.toUpperCase() : key === '-' ? 'Minus' : key === '+' ? 'Equal' : '';
  const vk = /^[a-z]$/i.test(key) ? key.toUpperCase().charCodeAt(0) : key === '-' ? 189 : key === '+' ? 187 : 0;
  await cdp.send('Page.bringToFront').catch(() => {});
  const base = { key, code, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk };
  await cdp.send('Input.dispatchKeyEvent', { type: 'keyDown', ...base, text: key, unmodifiedText: key });
  await cdp.send('Input.dispatchKeyEvent', { type: 'keyUp', ...base });
}

/* ---------------------------------------------------------------- the part that runs inside the page */
function pageAgent(KIDS, FORB) {
  if (window.__kt) return;
  const norm = s => String(s == null ? '' : s).replace(/\s+/g, ' ').trim();
  const $ = s => document.querySelector(s);
  const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const kidRes = KIDS.map(k => new RegExp('(^|[^\\p{L}])' + esc(k) + '($|[^\\p{L}])', 'iu'));
  const forbRes = FORB.map(f => f === 'mph' ? /(^|[^a-z])mph($|[^a-z])/i : new RegExp(esc(f), 'i'));
  const clsOf = el => !el ? '' : typeof el.className === 'string' ? el.className : (el.className && el.className.baseVal) || '';
  const ctx = (text, i) => norm(text.slice(Math.max(0, i - 30), i + 50));
  const shown = el => { try { return el.checkVisibility({ opacityProperty: true, visibilityProperty: true }); } catch (e) { return true; } };
  const visible = el => {
    if (!el || !el.isConnected || !shown(el)) return false;
    const r = el.getBoundingClientRect();
    return r.width >= 1 && r.height >= 1 && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight;
  };
  const txt = sel => { const el = $(sel); return el ? norm(el.innerText) : null; };
  const desc = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (clsOf(el) ? '.' + clsOf(el).trim().split(/\s+/).slice(0, 3).join('.') : '');
  const where = el => { const parts = []; for (let p = el; p && p !== document.body && parts.length < 4; p = p.parentElement) { parts.unshift(desc(p)); if (p.id) break; } return parts.join(' > '); };

  function listItems(box, classes) {
    if (!box) return { how: 'missing', items: [] };
    for (const c of classes) {
      const found = [...box.querySelectorAll('.' + c)].filter(e => { const up = e.parentElement.closest('.' + c); return !up || !box.contains(up); });
      if (found.length) return { how: '.' + c, items: found };
    }
    let items = [...box.children].filter(e => !/^(SCRIPT|STYLE|TEMPLATE)$/.test(e.tagName));
    if (items.length === 1) {
      const inner = [...items[0].children];
      if (inner.filter(e => kidRes.some(r => r.test(e.textContent))).length >= 2) items = inner;
    }
    return { how: 'children', items };
  }
  function colorsOf(row) {
    const set = new Set(); let red = false;
    const add = c => {
      const m = /rgba?\(([\d.]+)[, ]+([\d.]+)[, ]+([\d.]+)(?:[,/ ]+([\d.]+))?\)/.exec(c || '');
      if (!m) return;
      const r = +m[1], g = +m[2], b = +m[3], a = m[4] === undefined ? 1 : +m[4];
      if (a < 0.15) return;
      set.add(Math.round(r / 8) + '.' + Math.round(g / 8) + '.' + Math.round(b / 8));
      if (r >= 150 && r > 1.45 * g && r > 1.45 * b) red = true;
    };
    for (const el of [row, ...row.querySelectorAll('*')].slice(0, 40)) {
      const cs = getComputedStyle(el);
      add(cs.color); add(cs.backgroundColor);
      if (parseFloat(cs.borderLeftWidth) > 0) add(cs.borderLeftColor);
      if (parseFloat(cs.borderTopWidth) > 0) add(cs.borderTopColor);
      for (const ps of ['::before', '::after']) { const p = getComputedStyle(el, ps); if (p.content && p.content !== 'none') { add(p.backgroundColor); add(p.color); } }
    }
    return { colors: [...set].sort().join(' '), red };
  }
  const boxes = () => ({ stopsEl: $('#stops'), lanesEl: $('#lanes') || $('#runs'), termEl: $('#term'), calloutEl: $('#callout') || $('#band'), padEl: $('#pad'), authEl: $('#authTxt') || $('#padTxt') });

  function snap() {
    const out = { t: Date.now() };
    if (!document.body) return out;
    const { stopsEl, lanesEl, termEl, calloutEl, padEl, authEl } = boxes();
    out.ids = { lanes: lanesEl ? lanesEl.id : null, callout: calloutEl ? calloutEl.id : null, authTxt: authEl ? authEl.id : null };
    const inBox = (el, box) => { if (!box) return false; const r = el.getBoundingClientRect(), b = box.getBoundingClientRect(); return r.height > 0 && r.top >= b.top - 2 && r.bottom <= b.bottom + 2 && r.bottom <= innerHeight + 1 && r.right <= innerWidth + 1; };

    const st = listItems(stopsEl, ['row', 'stop']);
    out.stopsHow = st.how;
    out.stops = st.items.map(el => { const c = colorsOf(el); return { txt: norm(el.innerText), cls: clsOf(el), colors: c.colors, red: c.red, vis: visible(el), inView: inBox(el, stopsEl) }; });
    out.stopsNote = txt('#stopsNote');

    const ln = listItems(lanesEl, ['lane', 'run']);
    out.lanesHow = ln.how;
    out.lanes = ln.items.map(el => ({ txt: norm(el.innerText), cls: clsOf(el), vis: visible(el), inView: inBox(el, lanesEl), h: Math.round(el.getBoundingClientRect().height) }));
    out.flowNote = txt('#flowNote');

    const g = $('#gauges');
    const gi = g ? ([...g.querySelectorAll('.gauge')].length ? [...g.querySelectorAll('.gauge')] : [...g.children]) : [];
    out.gauges = gi.map(el => norm(el.innerText));
    out.needles = g ? [...g.querySelectorAll('[id^="needle"], .needle')].slice(0, 3).map(n => n.style.transform || '') : [];

    out.callout = calloutEl ? { vis: visible(calloutEl), txt: norm(calloutEl.innerText) } : null;
    if (calloutEl && out.callout.vis) {
      const cr = calloutEl.getBoundingClientRect();
      out.callout.covers = ['#stops', '#lanes', '#gauges', '#pad', '#term'].filter(s => { const e = $(s); if (!e || !visible(e)) return false; const r = e.getBoundingClientRect(); return Math.min(cr.right, r.right) - Math.max(cr.left, r.left) > 4 && Math.min(cr.bottom, r.bottom) - Math.max(cr.top, r.top) > 4; });
    }
    out.pad = padEl ? { cls: clsOf(padEl), vis: visible(padEl) } : null;
    out.authTxt = authEl ? norm(authEl.innerText) : null;
    out.agents = { pipWatcher: $('#pipWatcher') ? clsOf($('#pipWatcher')).replace(/\bbeat\b/, '').trim() : null, pipAuth: $('#pipAuth') ? clsOf($('#pipAuth')) : null, mAuth: txt('#mAuth'),
      pipWriter: $('#pipWriter') ? clsOf($('#pipWriter')) : null, writerTxt: txt('#writerTxt') };
    out.term = termEl ? { n: termEl.children.length, len: termEl.textContent.length, vis: visible(termEl), tail: termEl.lastElementChild ? norm(termEl.lastElementChild.textContent).slice(0, 200) : '' } : null;

    /* every visible piece of text that is not in the stop list, the lanes or the log */
    const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const other = [], all = [], seen = new Map();
    let n;
    while ((n = tw.nextNode())) {
      const v = norm(n.data); if (!v) continue;
      const p = n.parentElement; if (!p || p.closest('script,style,noscript,template')) continue;
      all.push(v);
      if ((stopsEl && stopsEl.contains(p)) || (lanesEl && lanesEl.contains(p)) || (termEl && termEl.contains(p))) continue;
      let ok = seen.get(p); if (ok === undefined) { ok = visible(p); seen.set(p, ok); }
      if (ok) other.push(v);
    }
    out.other = other;

    const visText = document.body.innerText || '', allText = all.join(' ');
    const attrText = [...document.querySelectorAll('body [title], body [aria-label], body [alt], body [placeholder]')]
      .map(e => ['title', 'aria-label', 'alt', 'placeholder'].map(a => e.getAttribute(a) || '').join(' ')).join(' ');
    out.forbVis = []; out.forbHid = [];
    FORB.forEach((f, i) => {
      let m = forbRes[i].exec(visText);
      if (m) out.forbVis.push([f, ctx(visText, m.index)]);
      else if ((m = forbRes[i].exec(allText))) out.forbHid.push([f, 'hidden text: ' + ctx(allText, m.index)]);
      else if ((m = forbRes[i].exec(attrText))) out.forbHid.push([f, 'attribute: ' + ctx(attrText, m.index)]);
    });
    out.rawVis = (/pickup_today|in_stock|no_store|\[object Object\]|\bundefined\b|\bNaN\b/.exec(visText) || [''])[0];
    out.finale = [...document.querySelectorAll('[id*="finale" i],[class*="finale" i],[id*="plaque" i],[class*="plaque" i],[id*="nightover" i],[class*="night-over" i],[class*="nightover" i]')]
      .filter(visible).map(e => norm(e.innerText)).filter(Boolean).slice(0, 3);
    out.scroll = { docW: document.documentElement.scrollWidth, docH: document.documentElement.scrollHeight, vw: innerWidth, vh: innerHeight };
    return out;
  }

  /* layout: text that spills out of its box, is cut off, is off-screen, is tiny, or sits on other text */
  function layout() {
    const { stopsEl, lanesEl, termEl, padEl } = boxes();
    const R = { vw: innerWidth, vh: innerHeight, docW: document.documentElement.scrollWidth, docH: document.documentElement.scrollHeight,
      bodyW: document.body.scrollWidth, issues: [], small: [], overlaps: [], lanes: [], rows: null, missing: [] };
    for (const id of ['stops', 'lanes', 'gauges', 'pad']) if (!document.getElementById(id)) R.missing.push(id);
    const members = [stopsEl, lanesEl, $('#gauges'), padEl].filter(Boolean);
    let strip = $('.dash');
    if (!strip && members.length) { strip = members[0]; while (strip && !members.every(m => strip.contains(m))) strip = strip.parentElement; }
    if (!strip) strip = document.body;
    const sr = strip.getBoundingClientRect();
    R.strip = { el: desc(strip), top: Math.round(sr.top), bottom: Math.round(sr.bottom), left: Math.round(sr.left), right: Math.round(sr.right) };
    const found = [];
    for (const el of strip.querySelectorAll('*')) {
      if (el.closest('svg') || (termEl && termEl.contains(el))) continue;
      let own = ''; for (const c of el.childNodes) if (c.nodeType === 3) own += c.data;
      own = norm(own); if (!own || !shown(el)) continue;
      const r = el.getBoundingClientRect(); if (r.width < 1 || r.height < 1) continue;
      const cs = getComputedStyle(el), full = norm(el.innerText).slice(0, 140);
      const range = document.createRange(); range.selectNodeContents(el);
      const tr = range.getBoundingClientRect();
      let bad = false;
      if (cs.display !== 'inline' && el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1) {
        bad = true;
        R.issues.push({ kind: cs.overflowX === 'visible' ? 'spills-x' : /auto|scroll/.test(cs.overflowX) ? 'scrolls-x' : 'cut-x', el: where(el), text: full, need: el.scrollWidth, have: el.clientWidth });
      }
      if (cs.display !== 'inline' && el.clientHeight > 0 && el.scrollHeight > el.clientHeight + 2) {
        bad = true;
        R.issues.push({ kind: cs.overflowY === 'visible' ? 'spills-y' : /auto|scroll/.test(cs.overflowY) ? 'scrolls-y' : 'cut-y', el: where(el), text: full, need: el.scrollHeight, have: el.clientHeight });
      }
      for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
        const pcs = getComputedStyle(p), clipX = pcs.overflowX !== 'visible', clipY = pcs.overflowY !== 'visible';
        if (!clipX && !clipY) continue;
        const pr = p.getBoundingClientRect();
        const outX = clipX && (tr.left < pr.left - 2 || tr.right > pr.right + 2), outY = clipY && (tr.top < pr.top - 2 || tr.bottom > pr.bottom + 2);
        if (outX || outY) {
          const scroll = (outX && /auto|scroll/.test(pcs.overflowX)) || (outY && /auto|scroll/.test(pcs.overflowY));
          R.issues.push({ kind: scroll ? 'needs-scroll' : 'cut-by-ancestor', el: where(el), by: desc(p), text: full, axis: (outX ? 'x' : '') + (outY ? 'y' : '') });
          bad = true; break;
        }
      }
      if (tr.right > innerWidth + 1 || tr.bottom > innerHeight + 1 || tr.left < -1 || tr.top < -1) { bad = true; R.issues.push({ kind: 'off-screen', el: where(el), text: full, at: [Math.round(tr.left), Math.round(tr.top), Math.round(tr.right), Math.round(tr.bottom)] }); }
      const fs = parseFloat(cs.fontSize);
      if (fs < 12) R.small.push({ el: where(el), px: Math.round(fs * 10) / 10, text: own.slice(0, 50) });
      if (!bad) found.push({ el, tr, own });
    }
    for (let i = 0; i < found.length && R.overlaps.length < 25; i++) for (let j = i + 1; j < found.length; j++) {
      const a = found[i], b = found[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const w = Math.min(a.tr.right, b.tr.right) - Math.max(a.tr.left, b.tr.left), h = Math.min(a.tr.bottom, b.tr.bottom) - Math.max(a.tr.top, b.tr.top);
      if (w <= 2 || h <= 2) continue;
      const small = Math.min(a.tr.width * a.tr.height, b.tr.width * b.tr.height);
      if (small > 20 && w * h > 0.25 * small) R.overlaps.push({ a: where(a.el), aText: a.own.slice(0, 60), b: where(b.el), bText: b.own.slice(0, 60) });
    }
    if (lanesEl) {
      const lr = lanesEl.getBoundingClientRect();
      R.lanesBox = { top: Math.round(lr.top), bottom: Math.round(lr.bottom), sh: lanesEl.scrollHeight, ch: lanesEl.clientHeight, sw: lanesEl.scrollWidth, cw: lanesEl.clientWidth, overflowY: getComputedStyle(lanesEl).overflowY };
      R.lanes = listItems(lanesEl, ['lane', 'run']).items.map(el => { const r = el.getBoundingClientRect(); return { head: norm(el.innerText).slice(0, 40), top: Math.round(r.top), bottom: Math.round(r.bottom), h: Math.round(r.height),
        inBox: r.top >= lr.top - 2 && r.bottom <= lr.bottom + 2, onScreen: r.bottom <= innerHeight + 1 && r.right <= innerWidth + 1 && r.top >= -1, sh: el.scrollHeight, ch: el.clientHeight }; });
    }
    if (stopsEl) {
      const br = stopsEl.getBoundingClientRect(), items = listItems(stopsEl, ['row', 'stop']).items;
      R.rows = { total: items.length, inView: items.filter(el => { const r = el.getBoundingClientRect(); return r.top >= br.top - 2 && r.bottom <= br.bottom + 2 && r.bottom <= innerHeight + 1; }).length, sh: stopsEl.scrollHeight, ch: stopsEl.clientHeight, overflowY: getComputedStyle(stopsEl).overflowY };
    }
    return R;
  }

  const K = window.__kt = { samples: [], last: '', cur: null, snap, layout };
  K.tick = () => {
    let s;
    try { s = snap(); } catch (e) { s = { t: Date.now(), err: String((e && e.stack) || e).slice(0, 400) }; }
    const { t, ...rest } = s;
    const sig = JSON.stringify(rest);
    K.cur = s;
    if (sig !== K.last) { K.last = sig; if (K.samples.length < 4000) K.samples.push(s); }
  };
  K.drain = () => { K.tick(); return { samples: K.samples.splice(0), cur: K.cur, now: Date.now() }; };
  setInterval(K.tick, 120);
  let pending = false;
  new MutationObserver(() => { if (pending) return; pending = true; setTimeout(() => { pending = false; K.tick(); }, 40); })
    .observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
}

/* ---------------------------------------------------------------- timeline of the page */
let TL = [], CUR = null, CUR_T = 0, PHASE = '';
let pumping = false;
async function pump() {
  if (pumping) return;
  pumping = true;
  try {
    const d = await evalPage('window.__kt ? window.__kt.drain() : null');
    if (d) {
      for (const s of d.samples) { if (s.err) { notes.agentErrors = (notes.agentErrors || []).concat(s.err).slice(0, 5); continue; } if (!s.stops) continue; s.phase = PHASE; TL.push(s); }
      if (d.cur && d.cur.stops) { CUR = d.cur; CUR_T = d.now; }
    }
  } catch { /* the page is navigating */ } finally { pumping = false; }
}
async function settle(ms) { const t0 = Date.now(); while (Date.now() - t0 < ms) { await pump(); await sleep(Math.min(120, Math.max(10, ms - (Date.now() - t0)))); } await pump(); }
async function waitPage(pred, timeout) {
  const t0 = Date.now();
  for (;;) {
    await pump();
    if (CUR && CUR_T >= t0 - 100) { try { if (pred(CUR)) return CUR; } catch {} }
    if (Date.now() - t0 > timeout) return null;
    await sleep(80);
  }
}
async function waitSse(pred, timeout) {
  const t0 = Date.now();
  for (;;) {
    if (pred()) return true;
    if (Date.now() - t0 > timeout) return false;
    await pump();
    await sleep(80);
  }
}
const win = (a, b = Infinity) => TL.filter(s => s.t >= a && s.t <= b);
const before = t => { let x = null; for (const s of TL) { if (s.t <= t) x = s; else break; } return x; };

/* ---------------------------------------------------------------- reading a snapshot */
const knownStores = new Set();
function rowKind(row) {
  const tokens = String(row.cls || '').toLowerCase().split(/\s+/);
  if (tokens.some(t => /^(is-)?pick-?up$/.test(t))) return 'pickup';
  const kid = firstKid(row.txt);
  const kidAt = kid ? kidRe[kid].exec(row.txt).index : -1;
  const pk = row.txt.search(/\bpick(ed)?[ -]?up\b|\bstore\b/i);
  if (kidAt < 0) return (pk >= 0 || [...knownStores].some(s => has(row.txt, s))) ? 'pickup' : 'other';
  return pk >= 0 && pk < kidAt ? 'pickup' : 'kid';
}
const kidRows = s => s.stops.filter(r => rowKind(r) === 'kid');
const pickupRows = s => s.stops.filter(r => rowKind(r) === 'pickup');
const kidRow = (s, kid) => s.stops.find(r => rowKind(r) === 'kid' && firstKid(r.txt) === kid);
const realLanes = s => (s.lanes || []).map(l => ({ ...l, owner: firstKid(l.txt) })).filter(l => l.owner);
const laneOf = (s, kid) => realLanes(s).find(l => l.owner === kid);
const DONE_RE = /deliver|\bdone\b|collected|visited|complete|picked up|\bpicked\b|loaded|finished|✓|✔/i;
const rowDone = r => DONE_RE.test(`${r.cls} ${r.txt}`);
const otherText = s => (s.other || []).join(' ');
const modeShown = s => {
  const exact = (s.other || []).filter(p => /^(mode:?\s*)?(live|test|replay)(\s+mode)?$/i.test(p)).map(p => /live|test|replay/i.exec(p)[0].toUpperCase());
  const near = /\bmode\b\W{0,8}(live|test|replay)\b/i.exec(otherText(s));
  return [...new Set([...exact, ...(near ? [near[1].toUpperCase()] : [])])];
};
const secretsShown = s => { const m = /secrets seen by the model\W*(\d+)/i.exec(otherText(s)); return m ? Number(m[1]) : null; };
const padState = s => `${s.authTxt ?? '?'} [${s.pad ? s.pad.cls : 'no pad'}]${s.callout && s.callout.vis ? ' +callout' : ''}`;
function sequence(samples, fn) {      // distinct consecutive values with how long each lasted
  const out = [];
  for (const s of samples) { const v = fn(s); if (!out.length || out[out.length - 1].v !== v) out.push({ v, t: s.t }); }
  return out.map((x, i) => `${x.v}${i + 1 < out.length ? ` (${((out[i + 1].t - x.t) / 1000).toFixed(1)}s)` : ''}`);
}
const firstNum = text => { const m = /-?\d+(\.\d+)?/.exec(String(text || '').replace(/,/g, '')); return m ? Number(m[0]) : null; };

/* what the server did for the kids of one batch (or two), from its own event stream */
function truthSince(t0) {
  const runs = {};
  for (const e of evs('run_started', t0)) runs[e.run_id] = { run_id: e.run_id, kid: e.kid, kid_id: e.kid_id, wanted: e.wanted, mode: e.mode, followups: [], pick: null, route: null, outcome: null };
  for (const e of sse.events) {
    const r = runs[e.run_id]; if (!r || e._rt < t0) continue;
    if (e.type === 'followup_sent') r.followups.push({ area: e.area, kind: e.kind, rt: e._rt });
    else if (e.type === 'pick') r.pick = { store: e.store, product: e.product, price: e.price, stock: e.stock, rt: e._rt };
    else if (e.type === 'route_updated') r.route = { store: e.store, product: e.product, price: e.price, added_min: e.added_min, before: e.insert_before_stop_id, rt: e._rt };
    else if (e.type === 'run_finished') { r.outcome = e.outcome; r.endRt = e._rt; }
    else if (e.type === 'search_started' && e.round === 1 && !r.searchRt) r.searchRt = e._rt;
  }
  const byKid = {};
  for (const r of Object.values(runs)) { byKid[r.kid] = r; if (r.pick) knownStores.add(r.pick.store); if (r.route) knownStores.add(r.route.store); }
  return byKid;
}

/* ---------------------------------------------------------------- checks shared by the rounds */
function checkLanes(p, pairs, t0, t1, truth, { needTimeline = true } = {}) {
  const samples = win(t0, t1), last = samples[samples.length - 1] || CUR;
  const kids = pairs.map(x => x[0]);
  if (!last) { check(`${p}.lanes`, false, 'no page samples in this window'); return; }
  const finalLanes = realLanes(last);
  let maxCount = 0, dupes = null, strangers = new Set();
  for (const s of samples) {
    const ls = realLanes(s); maxCount = Math.max(maxCount, ls.length);
    const owners = ls.map(l => l.owner);
    const d = owners.filter((o, i) => owners.indexOf(o) !== i);
    if (d.length && !dupes) dupes = `${d.join(', ')} twice at +${((s.t - t0) / 1000).toFixed(1)}s`;
    owners.filter(o => !kids.includes(o)).forEach(o => strangers.add(o));
  }
  const ghosts = (last.lanes || []).filter(l => !firstKid(l.txt) && l.vis && l.txt);
  check(`${p}.lanes.count`, finalLanes.length === kids.length && kids.every(k => finalLanes.filter(l => l.owner === k).length === 1) && !dupes && maxCount <= kids.length && !strangers.size,
    `final ${finalLanes.length} lane(s) for [${finalLanes.map(l => l.owner).join(', ')}], want [${kids.join(', ')}]; most at once ${maxCount}; duplicates: ${dupes || 'none'}`
    + (strangers.size ? `; lanes for other kids: ${[...strangers].join(', ')}` : '') + (ghosts.length ? `; ${ghosts.length} placeholder lane(s) still shown: "${cut(ghosts[0].txt, 60)}"` : '') + ` (lanes found by ${last.lanesHow})`);

  const miss = { wish: [], areas: [], follow: [], pick: [], route: [], outcome: [], view: [] }, info = { follow: [], pick: [], outcome: [], route: [] };
  notes[`${p}.laneTexts`] = {};
  for (const [kid, wish] of pairs) {
    const hist = samples.map(s => ({ t: s.t, l: laneOf(s, kid) })).filter(x => x.l);
    const fin = laneOf(last, kid), tr = truth[kid];
    if (!fin) { for (const k of Object.keys(miss)) miss[k].push(`${kid}: no lane`); continue; }
    notes[`${p}.laneTexts`][kid] = fin.txt;
    const everything = hist.map(x => x.l.txt).join(' \n ') + ' ' + fin.txt;
    if (!has(fin.txt, wish)) miss.wish.push(`${kid}: wish "${wish}" not in the lane`);
    const noArea = AREAS.filter(a => !has(everything, a)), noAreaEnd = AREAS.filter(a => !has(fin.txt, a));
    if (noArea.length) miss.areas.push(`${kid}: never shows ${noArea.join(', ')}`);
    else if (noAreaEnd.length) miss.areas.push(`${kid}: ${noAreaEnd.join(', ')} gone from the finished lane`);
    /* follow-ups */
    const kindsTruth = tr ? [...new Set(tr.followups.map(f => f.kind))] : [];
    const kindRe = { confirm: /\bconfirm\w*/i, retry: /\bretr(y|ied|ies|ying)\b/i };
    const shownKinds = Object.keys(kindRe).filter(k => kindRe[k].test(everything));
    const firstFollow = hist.find(x => kindRe.confirm.test(x.l.txt) || kindRe.retry.test(x.l.txt));
    const fromStart = needTimeline && firstFollow && hist.length > 1 && firstFollow === hist[0] && tr && tr.followups.length && hist[0].t < tr.followups[0].rt - 500;
    if (!shownKinds.length) miss.follow.push(`${kid}: neither "confirm" nor "retry" ever shown (server sent: ${tr ? tr.followups.map(f => `${f.kind} ${f.area}`).join(', ') || 'none' : '?'})`);
    else {
      const lacking = kindsTruth.filter(k => !shownKinds.includes(k));
      info.follow.push(`${kid}: shows ${shownKinds.join('+')}` + (lacking.length ? ` but NOT ${lacking.join('+')} (server sent ${tr.followups.map(f => `${f.kind} ${f.area}`).join(', ')})` : '')
        + (fromStart ? ' — WORD PRESENT BEFORE ANY FOLLOW-UP WAS SENT (static label?)' : '') + (shownKinds.some(k => !kindRe[k].test(fin.txt)) ? ' — gone from the finished lane' : ''));
    }
    /* pick */
    if (!tr || !tr.pick) { miss.pick.push(`${kid}: the server made no pick (outcome ${tr ? tr.outcome : 'unknown'})`); continue; }
    const pk = tr.pick, problems = [];
    if (!has(fin.txt, pk.store)) problems.push(`store "${pk.store}" missing`);
    if (!has(fin.txt, pk.product)) {
      let k = pk.product.length; while (k > 0 && !has(fin.txt, pk.product.slice(0, k))) k--;
      problems.push(k >= Math.min(20, pk.product.length) ? `product shortened to ${k} of ${pk.product.length} characters ("${cut(pk.product, 90)}")` : `product "${cut(pk.product, 90)}" missing`);
    }
    if (pk.price && !has(fin.txt, pk.price)) problems.push(`price ${pk.price} missing`);
    const stockRe = { pickup_today: /pick[ -]?up today|ready today|today/i, in_stock: /in stock/i, listed: /listed|not stated|no stock/i, unknown: /unknown|not stated|unclear|no stock/i }[pk.stock] || /stock/i;
    if (!stockRe.test(fin.txt)) problems.push(`stock "${pk.stock}" not shown in plain words`);
    const raw = RAW_TOKENS.exec(fin.txt); if (raw) problems.push(`raw token "${raw[0]}" in the lane`);
    if (problems.length) miss.pick.push(`${kid}: ${problems.join('; ')}`); else info.pick.push(`${kid}: ${pk.store} / ${cut(pk.product, 50)} / ${pk.price || 'no price'} / ${pk.stock}`);
    /* route + outcome */
    const rt = /\broute\b|pick-?up stop|\bpickup\b|added|\bstop\b/i.exec(fin.txt);
    if (!rt) miss.route.push(`${kid}: no route update wording`); else info.route.push(`${kid}: "…${cut(fin.txt.slice(Math.max(0, rt.index - 30), rt.index + 60), 90)}…"`);
    const oc = /resolved|\bdone\b|finished|complete|sorted|rescued|ready|fixed|saved|success|on the route|✓|✔/i.exec(`${fin.cls} ${fin.txt}`);
    if (!oc) miss.outcome.push(`${kid}: no final outcome wording (class "${fin.cls}")`); else info.outcome.push(`${kid}: "${oc[0]}" (class "${fin.cls}")`);
    if (!fin.vis || !fin.inView) miss.view.push(`${kid}: lane ${fin.vis ? 'not fully inside the lanes box / screen' : 'not visible'} (height ${fin.h}px)`);
  }
  check(`${p}.lanes.kid-and-wish`, !miss.wish.length, miss.wish.join(' | ') || 'each lane names its kid and the new wish');
  check(`${p}.lanes.three-areas`, !miss.areas.length, miss.areas.join(' | ') || 'North, Middle, West and south in every lane');
  check(`${p}.lanes.follow-up`, miss.follow.length ? false : info.follow.some(x => /NOT|STATIC|gone/i.test(x)) ? 'WARN' : true, [...miss.follow, ...info.follow].join(' | '));
  check(`${p}.lanes.pick`, !miss.pick.length, [...miss.pick, ...info.pick].join(' | '));
  check(`${p}.lanes.route-update`, !miss.route.length, [...miss.route, ...info.route].join(' | '));
  check(`${p}.lanes.outcome`, !miss.outcome.length, [...miss.outcome, ...info.outcome].join(' | '));
  check(`${p}.lanes.all-in-view`, !miss.view.length, miss.view.join(' | ') || `all ${kids.length} lanes fully inside the lanes box and on screen`);
}

async function checkStopsFinal(p, pairs, truth) {
  await pump();
  const s = CUR, st = await serverState();
  const want = st.stops.map(x => x.kind);
  const rows = s.stops.filter(r => rowKind(r) !== 'other'), got = rows.map(rowKind);
  const nK = got.filter(k => k === 'kid').length, nP = got.filter(k => k === 'pickup').length;
  const sameSeq = got.length === want.length && got.every((k, i) => k === want[i]);
  const problems = [];
  if (!sameSeq) problems.push(`order on the page [${got.map(k => k[0]).join('')}] differs from the server [${want.map(k => k[0]).join('')}] (k = kid, p = pickup)`);
  else st.stops.forEach((x, i) => {
    if (x.kind === 'kid' && !kidIn(rows[i].txt, x.kid)) problems.push(`row ${i + 1} should be ${x.kid}: "${cut(rows[i].txt, 70)}"`);
    if (x.kind === 'pickup' && !has(rows[i].txt, x.store)) problems.push(`pickup row ${i + 1} does not name the store "${x.store}": "${cut(rows[i].txt, 70)}"`);
    if (x.kind === 'pickup' && st.stops.findIndex(y => y.kind === 'kid' && y.id === x.for_kid_id) < i) problems.push(`server put the pickup for ${x.for_kid} after the kid`);
  });
  check(`${p}.stops.final-list`, nK === 10 && nP === pairs.length && !problems.length,
    `${nK} kid rows, ${nP} pickup rows (want 10 and ${pairs.length}); ${problems.join(' | ') || 'each pickup sits before its kid, same order as the server'} (rows found by ${s.stopsHow})`);
  const bad = [], good = [];
  for (const [kid] of pairs) {
    const row = kidRow(s, kid), tr = truth[kid], sk = st.stops.find(x => x.kind === 'kid' && x.kid === kid);
    if (!row) { bad.push(`${kid}: no row`); continue; }
    const product = sk ? sk.packed : tr && tr.pick ? tr.pick.product : '', store = tr && tr.route ? tr.route.store : '';
    const pb = [];
    if (!has(row.txt, product)) { let k = product.length; while (k > 0 && !has(row.txt, product.slice(0, k))) k--; pb.push(k >= Math.min(20, product.length) ? `product shortened to ${k} of ${product.length} characters` : `new product "${cut(product, 60)}" missing`); }
    if (!has(row.txt, store)) pb.push(/pick[ -]?up/i.test(row.txt) ? `says "pick up" but not where ("${store}")` : `pickup place "${store}" missing`);
    if (RAW_TOKENS.test(row.txt)) pb.push(`raw token "${RAW_TOKENS.exec(row.txt)[0]}"`);
    (pb.length ? bad : good).push(`${kid}: ${pb.join('; ') || 'ok'} — "${cut(row.txt, 110)}"`);
  }
  check(`${p}.stops.kids-show-new-toy-and-pickup`, !bad.length, [...bad, ...good].join(' | '));
  notes[`${p}.rowTexts`] = s.stops.map(r => `[${rowKind(r)}] ${r.txt}  {${r.cls}}`);
  return st;
}

const picture = s => ({
  lanes: realLanes(s).map(l => l.owner),
  laneTexts: Object.fromEntries(realLanes(s).map(l => [l.owner, l.txt])),
  rows: s.stops.filter(r => rowKind(r) !== 'other').map(r => ({ kind: rowKind(r), kid: firstKid(r.txt), txt: r.txt, done: rowDone(r) })),
});
const loose = t => lower(t).replace(/[\d.,:]+/g, '#');
function comparePictures(id, a, b, truth) {
  const problems = [], infos = [];
  if (a.lanes.slice().sort().join() !== b.lanes.slice().sort().join()) problems.push(`lanes before [${a.lanes.join(', ')}] after [${b.lanes.join(', ')}]`);
  else if (a.lanes.join() !== b.lanes.join()) infos.push(`lane order changed: [${a.lanes.join(', ')}] to [${b.lanes.join(', ')}]`);
  if (a.rows.length !== b.rows.length) problems.push(`stop rows before ${a.rows.length}, after ${b.rows.length}`);
  else a.rows.forEach((r, i) => { const q = b.rows[i]; if (r.kind !== q.kind || r.kid !== q.kid) problems.push(`row ${i + 1} was ${r.kind} ${r.kid || ''}, now ${q.kind} ${q.kid || ''}`); else if (r.done !== q.done) problems.push(`row ${i + 1} (${r.kid || r.kind}) done-state changed`); else if (loose(r.txt) !== loose(q.txt)) infos.push(`row ${i + 1} text differs: "${cut(r.txt, 60)}" vs "${cut(q.txt, 60)}"`); });
  for (const kid of a.lanes) {
    const x = a.laneTexts[kid], y = b.laneTexts[kid]; if (!y) continue;
    const need = [...AREAS, 'confirm', 'retry', ...(truth && truth[kid] && truth[kid].pick ? [truth[kid].pick.store, truth[kid].pick.product, truth[kid].pick.price] : [])].filter(Boolean);
    const lost = need.filter(w => has(x, w) && !has(y, w));
    if (lost.length) problems.push(`${kid}'s lane lost: ${lost.map(w => cut(w, 40)).join(', ')}`);
    else if (loose(x) !== loose(y)) { const wa = new Set(loose(x).split(' ')), wb = new Set(loose(y).split(' ')); infos.push(`${kid}'s lane wording differs (only before: ${cut([...wa].filter(w => !wb.has(w)).join(' '), 80) || '-'}; only after: ${cut([...wb].filter(w => !wa.has(w)).join(' '), 80) || '-'})`); }
  }
  check(id, !problems.length, problems.join(' | ') || `same ${a.lanes.length} lanes and ${a.rows.length} rows` + (infos.length ? `; small differences: ${infos.slice(0, 4).join(' | ')}` : ', text identical apart from numbers'));
}

async function layoutCheck(p, w) {
  let L;
  try { L = await evalPage('window.__kt.layout()'); } catch (e) { check(`${p}.layout-${w}`, false, `layout probe failed: ${e.message}`); return; }
  notes[`${p}.layout-${w}`] = L;
  const by = kind => L.issues.filter(i => kind.includes(i.kind));
  const list = (items, n = 4) => items.slice(0, n).map(i => `${i.el}${i.by ? ' (clipped by ' + i.by + ')' : ''}: "${cut(i.text, 70)}"${i.need ? ` needs ${i.need}px, has ${i.have}px` : ''}`).join(' | ') + (items.length > n ? ` | and ${items.length - n} more` : '');
  check(`${p}.layout-${w}.no-horizontal-scroll`, L.docW <= L.vw + 1 && L.bodyW <= L.vw + 1, `page is ${Math.max(L.docW, L.bodyW)}px wide in a ${L.vw}px window` + (L.docH > L.vh + 1 ? `; the page also scrolls vertically (${L.docH}px tall in ${L.vh}px)` : ''));
  if (L.docH > L.vh + 1) check(`${p}.layout-${w}.fits-one-screen`, 'WARN', `page is ${L.docH}px tall in a ${L.vh}px window`);
  const spills = by(['spills-x', 'spills-y', 'off-screen']);
  check(`${p}.layout-${w}.no-text-spilling`, !spills.length, spills.length ? `${spills.length} element(s) with text outside their box or off-screen: ${list(spills)}` : `nothing spills in ${L.strip.el}`);
  const cutOff = by(['cut-x', 'cut-y', 'cut-by-ancestor']);
  check(`${p}.layout-${w}.no-text-cut-off`, cutOff.length ? 'WARN' : true, cutOff.length ? `${cutOff.length} element(s) with clipped / ellipsised text: ${list(cutOff, 6)}` : 'no clipped text');
  const scrolls = by(['needs-scroll', 'scrolls-x', 'scrolls-y']);
  if (scrolls.length) { const groups = {}; scrolls.forEach(i => { const k = i.by || i.el; (groups[k] = groups[k] || []).push(i); }); check(`${p}.layout-${w}.needs-scrolling`, 'WARN', Object.entries(groups).map(([k, v]) => `${v.length} text element(s) out of view inside ${k}, e.g. "${cut(v[0].text, 50)}"`).join(' | ')); }
  if (L.lanesBox) {
    const out = L.lanes.filter(l => !l.inBox || !l.onScreen);
    check(`${p}.layout-${w}.lanes-fit`, !out.length && L.lanesBox.sh <= L.lanesBox.ch + 2, `${L.lanes.length} lane(s), heights ${L.lanes.map(l => l.h).join('/')}px, lanes box ${L.lanesBox.ch}px tall with ${L.lanesBox.sh}px of content` + (out.length ? `; not fully visible: ${out.map(l => `"${l.head}"`).join(', ')}` : ''));
  }
  if (L.rows) check(`${p}.layout-${w}.stops-in-view`, L.rows.inView === L.rows.total ? true : 'WARN', `${L.rows.inView} of ${L.rows.total} stop rows visible without scrolling (list ${L.rows.ch}px, content ${L.rows.sh}px)`);
  if (L.overlaps.length) check(`${p}.layout-${w}.text-overlap`, 'WARN', `${L.overlaps.length} pair(s) of texts on top of each other: ` + L.overlaps.slice(0, 4).map(o => `"${o.aText}" (${o.a}) over "${o.bText}" (${o.b})`).join(' | '));
  if (L.small.length) { const min = Math.min(...L.small.map(x => x.px)); check(`${p}.layout-${w}.small-text`, 'WARN', `${L.small.length} text element(s) under 12px (smallest ${min}px): ` + L.small.sort((a, b) => a.px - b.px).slice(0, 5).map(x => `${x.px}px "${x.text}" (${x.el})`).join(' | ')); }
}

function forbiddenCheck(p, t0) {
  const vis = new Map(), hid = new Map();
  for (const s of win(t0)) {
    for (const [f, c] of s.forbVis || []) if (!vis.has(f)) vis.set(f, `"${f}" at ${s.phase}: …${c}…`);
    for (const [f, c] of s.forbHid || []) if (!hid.has(f)) hid.set(f, `"${f}" at ${s.phase}: ${c}`);
  }
  check(`${p}.no-old-simulation-text`, !vis.size, vis.size ? [...vis.values()].join(' | ') : `none of the ${FORBIDDEN.length} old strings was ever visible (${win(t0).length} snapshots)`);
  if (hid.size) check(`${p}.no-old-simulation-text.hidden`, 'WARN', `in the page but not visible: ${[...hid.values()].join(' | ')}`);
  const raw = win(t0).find(s => s.rawVis);
  if (raw) check(`${p}.no-raw-values-visible`, 'WARN', `"${raw.rawVis}" was visible at ${raw.phase}`);
}
function browserChecks(p) {
  const errs = [...new Set([...consoleErrors, ...pageExceptions])];
  check(`${p}.console`, !errs.length, errs.length ? `${consoleErrors.length} console error(s), ${pageExceptions.length} exception(s): ${errs.slice(0, 5).join(' | ')}` : `no console errors, no exceptions (${consoleWarnings.length} warnings)`);
  if (consoleWarnings.length) notes[`${p}.consoleWarnings`] = [...new Set(consoleWarnings)].slice(0, 20);
  const foreign = [...new Set(requests.map(r => r.url).filter(u => !u.startsWith(ORIGIN + '/') && !/^(data|blob|about):/.test(u)))];
  const failed = [...new Set([...badStatus, ...failedRequests])];
  check(`${p}.network`, !foreign.length && !failed.length, `${requests.length} requests` + (foreign.length ? `; NOT same-origin: ${foreign.slice(0, 6).join(' , ')}` : ', all same-origin') + (failed.length ? `; failed: ${failed.slice(0, 6).join(' , ')}` : ''));
  consoleErrors.length = consoleWarnings.length = pageExceptions.length = requests.length = failedRequests.length = badStatus.length = 0;
}

async function openPage() {
  notes.documentStatus = null;
  await cdp.send('Page.navigate', { url: ORIGIN + PAGE });
  const s = await waitPage(x => kidRows(x).length >= 10, 12000);
  return s;
}
async function reloadPage() {
  await pump();
  await cdp.send('Page.reload', { ignoreCache: true });
  await sleep(150);
}
async function resetNight(p, viaKey) {
  const t0 = Date.now();
  if (viaKey) await press('r'); else await control('reset');
  const got = await waitSse(() => evs('reset', t0).length > 0, 4000);
  if (viaKey) check(`${p}.R-reaches-server`, got, got ? 'the server reset after R' : 'pressing R did not reset the server (the harness then reset it itself)');
  if (!got) { await control('reset'); await waitSse(() => evs('reset', t0).length > 0, 4000); }
  const clean = await waitPage(s => kidRows(s).length === 10 && pickupRows(s).length === 0 && realLanes(s).length === 0 && !(s.callout && s.callout.vis) && !kidRows(s).some(rowDone), 6000);
  await settle(700);
  return clean;
}

/* trigger one batch and follow it to the end; returns the times and the server's truth */
async function runBatch(p, pairs, { shotPrefix = null, midReload = false } = {}) {
  const t0 = Date.now();
  PHASE = `${p} trigger`;
  console.log(await changeWish(pairs));
  const kids = pairs.map(x => x[0]);
  const seen = await waitSse(() => evs('change_detected', t0).length >= pairs.length, 6000);
  if (!seen) check(`${p}.server-noticed`, false, `the harness's own server did not report ${pairs.length} change(s) within 6 s (server problem, not the page)`);
  /* red rows and the fingerprint request: catch them the moment they show */
  const changed = await waitPage(s => (s.callout && s.callout.vis) || kids.some(k => { const r = kidRow(s, k); return r && /chang/i.test(r.cls + r.txt); }), 3000);
  if (shotPrefix) {
    if (!(changed && changed.callout && changed.callout.vis)) await waitPage(s => s.callout && s.callout.vis, 1300);
    await shot(`${shotPrefix}-changed-callout`);
  }
  PHASE = `${p} runs`;
  await waitSse(() => { const t = truthSince(t0); return kids.every(k => t[k] && t[k].searchRt); }, 15000);
  await waitPage(s => kids.every(k => { const l = laneOf(s, k); return l && AREAS.every(a => has(l.txt, a)); }), 4000);
  let mid = null;
  if (midReload) {
    await settle(500);
    mid = { before: picture(CUR), t: Date.now() };
    PHASE = `${p} mid-run reload`;
    await reloadPage();
    mid.afterSample = await waitPage(s => realLanes(s).length >= kids.length && kidRows(s).length >= 10, 6000);
    await settle(400);
    mid.after = CUR_T > mid.t ? picture(CUR) : null;
    mid.afterCur = CUR;
    if (shotPrefix) await shot(`${shotPrefix}-mid-run-after-reload`);
    PHASE = `${p} runs after reload`;
  } else if (shotPrefix) { await settle(300); await shot(`${shotPrefix}-mid-run`); }
  /* follow-ups going out */
  await waitSse(() => { const t = truthSince(t0); return kids.every(k => t[k] && (t[k].followups.length || t[k].outcome)); }, 30000);
  if (shotPrefix) { await settle(450); await shot(`${shotPrefix}-followups-out`); }
  const done = await waitSse(() => { const t = truthSince(t0); return kids.every(k => t[k] && t[k].outcome) && evs('batch_finished', t0).length >= 1; }, 100000);
  const truth = truthSince(t0);
  if (!done) check(`${p}.server-finished`, false, `the harness's own server did not finish the runs in time: ${kids.map(k => `${k}=${truth[k] ? truth[k].outcome || 'running' : 'no run'}`).join(', ')}`);
  const unresolved = kids.filter(k => !truth[k] || truth[k].outcome !== 'resolved');
  if (done && unresolved.length) check(`${p}.server-resolved`, 'WARN', `server outcome not "resolved" for ${unresolved.map(k => `${k} (${truth[k] ? truth[k].outcome : '?'})`).join(', ')}; lane checks for them will fail for that reason`);
  PHASE = `${p} finished`;
  await waitPage(s => kids.every(k => { const l = laneOf(s, k); return l && truth[k] && truth[k].pick && has(l.txt, truth[k].pick.store); }) && pickupRows(s).length >= kids.filter(k => truth[k] && truth[k].route).length, 5000);
  await settle(1800);
  return { t0, t1: Date.now(), truth, mid };
}

function authChecks(p, t0, t1, idleSample) {
  const samples = win(t0, t1), last = samples[samples.length - 1] || CUR;
  const withCallout = samples.filter(s => s.callout && s.callout.vis);
  const req = evs('auth_requested', t0)[0], okEv = evs('auth_ok', t0)[0], det = evs('change_detected', t0)[0];
  const timing = req && okEv ? ` (server: change seen at +${((det ? det._rt : t0) - t0) / 1000}s, fingerprint asked at +${(req._rt - t0) / 1000}s, answered ${okEv._rt - req._rt} ms later${okEv.simulated ? ', simulated' : ''})` : '';
  if (!CUR.callout) check(`${p}.callout-shows`, false, 'no #callout element');
  else if (withCallout.length) {
    const first = withCallout[0], lastC = withCallout[withCallout.length - 1], after = samples.find(s => s.t > lastC.t);
    const dur = ((after ? after.t : lastC.t) - first.t) / 1000;
    check(`${p}.callout-shows`, true, `visible from +${((first.t - t0) / 1000).toFixed(1)}s for about ${dur.toFixed(1)}s: "${cut(first.txt, 110)}"` + (first.callout.covers && first.callout.covers.length ? `; it sits on top of ${first.callout.covers.join(', ')}` : '') + timing);
    if (dur < 0.8) check(`${p}.callout-long-enough`, 'WARN', `the callout was on screen for only about ${dur.toFixed(2)}s`);
  } else check(`${p}.callout-shows`, false, `#callout never became visible after the change${timing}`);
  const seq = sequence([...(idleSample ? [idleSample] : []), ...samples], padState);
  const idleState = idleSample ? padState(idleSample) : null;
  check(`${p}.pad-shows-request`, new Set(samples.map(padState)).size > 1 || (idleState && samples.some(s => padState(s) !== idleState)), `pad states in order: ${seq.join('  →  ')}`);
  const endLocked = stateAt(Date.now()) ? stateAt(Date.now()).keys.locked : true;
  check(`${p}.auth-clears`, !(last.callout && last.callout.vis) && (!idleState || !endLocked || padState(last) === idleState),
    `at the end: callout ${last.callout && last.callout.vis ? 'STILL VISIBLE' : 'hidden'}, pad "${padState(last)}"` + (idleState ? `, idle was "${idleState}"` : '') + ` (server keys ${endLocked ? 'locked' : 'unlocked'})`);
  if (CUR.agents && CUR.agents.mAuth != null) {
    const mA = sequence([...(idleSample ? [idleSample] : []), ...samples], s => `${s.agents.mAuth} [${s.agents.pipAuth}]`), wr = sequence([...(idleSample ? [idleSample] : []), ...samples], s => `${s.agents.writerTxt} [${s.agents.pipWriter}]`);
    check(`${p}.agents-box.1password`, mA.length > 1 && (!idleSample || `${last.agents.mAuth}` === `${idleSample.agents.mAuth}` || !endLocked), `#mAuth: ${mA.join('  →  ')}`);
    check(`${p}.agents-box.route-writer`, wr.length > 1 ? true : 'WARN', `#writerTxt: ${wr.join('  →  ')}` + (wr.length > 1 ? '' : ' (never changed while three pickups were added)'));
    const fl = sequence(samples, s => s.flowNote), sn = sequence(samples, s => s.stopsNote);
    check(`${p}.notes`, fl.length > 1 && sn.length > 1 && !!last.flowNote && !!last.stopsNote ? true : 'WARN', `#flowNote: ${cut(fl.join(' → '), 200)}  ||  #stopsNote: ${cut(sn.join(' → '), 200)}`);
  }
}
function changedRowsCheck(p, pairs, t0, t1, idleSample) {
  const samples = win(t0, t1), bad = [], good = [];
  for (const [kid, wish] of pairs) {
    const idle = idleSample && kidRow(idleSample, kid);
    const hit = samples.find(s => {
      const r = kidRow(s, kid); if (!r || !idle) return false;
      if (r.cls === idle.cls && r.colors === idle.colors) return false;
      const others = kidRows(s).filter(x => !pairs.some(q => q[0] === firstKid(x.txt)));
      return others.filter(o => o.cls !== r.cls || o.colors !== r.colors).length >= Math.max(1, others.length - 2);
    });
    if (!hit) { bad.push(`${kid}: row never looked different from the unchanged rows`); continue; }
    const r = kidRow(hit, kid), pb = [];
    const anyWish = samples.some(s => { const x = kidRow(s, kid); return x && has(x.txt, wish) && !(truthSince(t0)[kid] || {}).endRt; }) || has(r.txt, wish);
    if (!anyWish) pb.push(`new wish "${wish}" not in the row`);
    if (!r.red && !samples.some(s => { const x = kidRow(s, kid); return x && x.red && x.cls === r.cls; })) pb.push('no red colour found in the row styles (check the screenshot)');
    if (!r.inView) pb.push('row is NOT in view in the stop list (needs scrolling)');
    (pb.some(x => /not in the row/.test(x)) ? bad : good).push(`${kid}: class "${r.cls}"${r.red ? ', red' : ''}${r.inView ? ', in view' : ''}${pb.length ? ' — ' + pb.join('; ') : ''} — "${cut(r.txt, 80)}"`);
  }
  check(`${p}.rows-turn-changed`, bad.length ? false : good.some(x => /NOT in view|no red/.test(x)) ? 'WARN' : true, [...bad, ...good].join(' | '));
}
function marksCheck(p, t0, mode) {
  const samples = win(t0), last = samples[samples.length - 1] || CUR;
  const modes = new Set(samples.flatMap(modeShown)), want = mode.toUpperCase();
  check(`${p}.mode-shown`, modeShown(last).includes(want) && [...modes].every(m => m === want), `mode on the page: ${[...modes].join(', ') || 'none found'} (want ${want})`);
  const secrets = new Set(samples.map(secretsShown));
  check(`${p}.secrets-zero`, secrets.size === 1 && secrets.has(0), `"Secrets seen by the model" showed: ${[...secrets].map(x => x === null ? 'not found' : x).join(', ')}`);
  const word = mode === 'test' ? /test data/i : /replay/i;
  const outside = samples.filter(s => (s.other || []).some(x => word.test(x) && !/^(mode:?\s*)?(test|replay)$/i.test(x)));
  const inLanes = samples.filter(s => (s.lanes || []).some(l => l.vis && word.test(l.txt)));
  const lastOutside = (last.other || []).filter(x => word.test(x) && !/^(mode:?\s*)?(test|replay)$/i.test(x));
  const lastLanes = (last.lanes || []).filter(l => l.vis && word.test(l.txt)).length;
  check(`${p}.${mode === 'test' ? 'test-data-mark' : 'replay-label'}`, lastOutside.length > 0 || lastLanes > 0 || (mode === 'replay' && modeShown(last).includes('REPLAY')),
    `outside the lanes: ${lastOutside.length ? `"${cut(lastOutside[0], 70)}"` : 'none'}; in ${lastLanes} lane(s); seen in ${outside.length + inLanes.length} snapshots` + (mode === 'replay' && !lastOutside.length && !lastLanes ? '; only the mode tag says REPLAY' : '') + (samples.length && !(samples[0].other || []).some(x => word.test(x)) && outside.length ? ' (not there before the first run)' : ''));
}
function termCheck(p) {
  const s = CUR;
  if (!s.term) { check(`${p}.log`, false, 'no #term element'); return; }
  const raw = RAW_TOKENS.exec(s.term.tail || '');
  check(`${p}.log`, s.term.n >= 5 && !raw, `${s.term.n} lines, ${s.term.vis ? 'visible' : 'hidden right now'}; last line: "${cut(s.term.tail, 120)}"` + (raw ? `; raw token "${raw[0]}"` : ''));
}

/* ---------------------------------------------------------------- scenario A: test mode */
async function scenarioA() {
  say('SCENARIO A: test mode');
  await startServer('test');
  sse = connectSSE();
  const tA = Date.now();
  PHASE = 'A idle';
  let s = await openPage();
  const legacy = !!(CUR && CUR.ids.lanes !== 'lanes');
  check('A.load', !!s && notes.documentStatus === 200, s ? `HTTP ${notes.documentStatus}, 10 kid rows in #stops${legacy ? ' (no #lanes: treating this as the old dashboard, cockpit-only checks skipped)' : ''}` : `HTTP ${notes.documentStatus}; the stop list never showed 10 kids` + (notes.agentErrors ? ` (probe errors: ${notes.agentErrors[0]})` : ''));
  if (!s) { await shot('A-00-did-not-load'); browserChecks('A'); return; }
  const missing = await evalPage(`${JSON.stringify(REQUIRED_IDS)}.filter(id => !document.getElementById(id))`);
  check('A.ids-kept', legacy ? 'SKIP' : !missing.length, legacy ? `old dashboard; missing cockpit ids: ${missing.join(', ')}` : missing.length ? `missing: ${missing.map(i => '#' + i).join(', ')}` : `all ${REQUIRED_IDS.length} ids present`);

  /* idle picture, watched for 7 s so jittering placeholder gauges are caught */
  const tIdle = Date.now();
  await settle(7000);
  s = CUR;
  const idleSample = s;
  const order = kidRows(s).map(r => firstKid(r.txt));
  const wrongToy = SEED.stops.filter(k => { const r = kidRow(s, k.kid); return !r || !has(r.txt, k.packed); }).map(k => `${k.kid} (${k.packed})`);
  check('A.idle.stops', order.join() === KIDS.join() && !wrongToy.length && pickupRows(s).length === 0 && !kidRows(s).some(rowDone),
    `${order.length} kid rows: ${order.join(', ')}` + (order.join() === KIDS.join() ? '' : ` (want ${KIDS.join(', ')})`) + (wrongToy.length ? `; packed toy not shown for ${wrongToy.join(', ')}` : '') + `; ${s.stops.filter(r => r.inView).length} of ${s.stops.length} rows in view; note "${s.stopsNote}"`);
  check('A.idle.no-lanes', realLanes(s).length === 0, `${realLanes(s).length} lane(s) with a kid` + ((s.lanes || []).length ? `; placeholder: "${cut(s.lanes[0].txt, 80)}"` : '') + `; note "${s.flowNote}"`);
  check('A.idle.auth-quiet', !(s.callout && s.callout.vis) && !!s.pad, `callout ${s.callout ? (s.callout.vis ? 'VISIBLE: ' + cut(s.callout.txt, 60) : 'hidden') : 'missing'}; pad "${padState(s)}"`);
  const idleG = win(tIdle).map(x => x.gauges.join(' / '));
  const gaugeText = s.gauges.join(' / ');
  const placeholder = /mph|\bft\b|reindeer|altitude|\bspeed\b/i.exec(gaugeText);
  check('A.idle.gauges', s.gauges.length === 3 && !placeholder && new Set(idleG).size === 1 && s.gauges.every(g => /\d/.test(g)),
    `${s.gauges.length} gauges: ${gaugeText}` + (placeholder ? `; design placeholder "${placeholder[0]}"` : '') + (new Set(idleG).size > 1 ? `; values CHANGE while the sleigh is parked (${new Set(idleG).size} different readings in 7 s, e.g. ${[...new Set(idleG)].slice(0, 3).join('  ~  ')})` : '; steady while parked'));
  await shot('A-01-idle');

  /* round 1: three wishes at once */
  say('A round 1: three wishes at once');
  const r1 = await runBatch('A.r1', WISHES, { shotPrefix: 'A-02' });
  await shot('A-05-finished');
  changedRowsCheck('A.r1', WISHES, r1.t0, r1.t1, idleSample);
  authChecks('A.r1', r1.t0, r1.t1, idleSample);
  checkLanes('A.r1', WISHES, r1.t0, r1.t1, r1.truth);
  await checkStopsFinal('A.r1', WISHES, r1.truth);
  marksCheck('A.r1', tA, 'test');
  termCheck('A.r1');
  await layoutCheck('A.r1', 1920);
  await press('l'); await settle(600); await shot('A-05-finished-after-L-key'); await press('l'); await settle(400);
  await setViewport(1440, 900); await settle(900);
  await shot('A-05-finished', 1440);
  await layoutCheck('A.r1', 1440);
  await setViewport(1920, 1080); await settle(700);

  /* reload at the end of the runs */
  PHASE = 'A.r1 reload at end';
  const pic1 = picture(CUR), tRe = Date.now();
  await reloadPage();
  const back = await waitPage(x => realLanes(x).length >= 3 && x.stops.length >= 13, 8000);
  await settle(1500);
  if (!back || CUR_T < tRe) check('A.r1.reload-at-end', false, `after reload: ${CUR ? realLanes(CUR).length : 0} lanes, ${CUR ? CUR.stops.length : 0} rows (before: ${pic1.lanes.length} lanes, ${pic1.rows.length} rows)`);
  else comparePictures('A.r1.reload-at-end', pic1, picture(CUR), r1.truth);
  await shot('A-06-after-reload');

  /* the night: S, deliveries in order, pickups, finale */
  say('A night: press S and let it run');
  PHASE = 'A night';
  const gBefore = CUR.gauges.slice(), preNight = CUR, tN = Date.now();
  const falseDone = preNight.stops.filter(rowDone).length;
  await press('s');
  let running = await waitSse(() => sse.states.some(x => x._rt >= tN && x.running), 3000);
  check('A.night.S-starts', running, running ? 'the sleigh started after pressing S' : 'pressing S did not start the sleigh (the harness then started it itself)');
  if (!running) { await control('start'); running = await waitSse(() => sse.states.some(x => x._rt >= tN && x.running), 3000); }
  await waitSse(() => evs('delivered', tN).length >= 3, 60000);
  await settle(300); await shot('A-07-night-under-way');
  const over = await waitSse(() => evs('night_over', tN).length > 0, 170000);
  const tOver = over ? evs('night_over', tN)[0]._rt : Date.now();
  if (!over) check('A.night.server-finished', false, 'the harness\'s own server did not finish the night within 170 s');
  else say(`night took ${((tOver - tN) / 1000).toFixed(0)} s at speed ${SPEED}`);
  await settle(2500);
  await shot('A-08-finale');
  const night = win(tN), endS = CUR;
  /* gauges */
  const gSeq = [0, 1, 2].map(i => sequence(night, x => x.gauges[i] || ''));
  const gNums = [0, 1, 2].map(i => night.map(x => firstNum((x.gauges[i] || '').replace(/^[^\d]*?(?=\d)/, ''))).filter(v => v != null));
  const mono = gNums.map(a => a.every((v, i) => i === 0 || v >= a[i - 1] - 1e-9));
  const moved = gSeq.map(q => q.length > 1);
  const nOver = evs('night_over', tN)[0];
  check('A.night.gauges-move', endS.gauges.length === 3 && moved.every(Boolean) && mono.every(Boolean),
    [0, 1, 2].map(i => `gauge ${i + 1}: "${gBefore[i] || ''}" → "${endS.gauges[i] || ''}" (${gSeq[i].length} readings${moved[i] ? '' : ', NEVER CHANGED'}${mono[i] ? '' : ', went DOWN at some point'})`).join(' | ') + (nOver ? `; server: ${nOver.right_toys} of ${nOver.total} right toys, ${endS.stops.length} stops` : ''));
  if (nOver) check('A.night.gauges-final-values', endS.gauges.some(g => new RegExp(`\\b${nOver.right_toys}\\b`).test(g)) ? true : 'WARN', `final gauges: ${endS.gauges.join(' / ')}; server says ${nOver.right_toys} of ${nOver.total} right toys and 13 stops done`);
  /* order */
  const n0 = preNight.stops.length;
  let orderBad = null, shrink = false, lastCount = falseDone, wentBack = null;
  for (const x of night) {
    if (x.stops.length !== n0) { shrink = x.stops.length < n0; continue; }
    const flags = x.stops.map(rowDone), firstOpen = flags.indexOf(false);
    if (firstOpen >= 0 && flags.slice(firstOpen).some(Boolean) && !orderBad) orderBad = `at +${((x.t - tN) / 1000).toFixed(0)}s row ${flags.lastIndexOf(true) + 1} was done while row ${firstOpen + 1} ("${cut(x.stops[firstOpen].txt, 40)}") was not`;
    const c = flags.filter(Boolean).length; if (c < lastCount && !wentBack) wentBack = `done rows went from ${lastCount} to ${c}`; lastCount = c;
  }
  const endFlags = endS.stops.map(rowDone);
  check('A.night.delivered-in-order', falseDone === 0 && !orderBad && !wentBack && endS.stops.length === n0 && endFlags.every(Boolean),
    falseDone ? `${falseDone} row(s) already looked done before the night started: "${cut(preNight.stops.find(rowDone).txt, 70)}"` :
      `${endFlags.filter(Boolean).length} of ${endS.stops.length} rows done at the end` + (endS.stops.length !== n0 ? ` (the list had ${n0} rows before the night${shrink ? '; rows disappear when done' : ''})` : '') + (orderBad ? `; out of order: ${orderBad}` : '; always a done block at the top') + (wentBack ? `; ${wentBack}` : '')
      + `; a delivered row reads "${cut((endS.stops.find(r => rowKind(r) === 'kid') || {}).txt, 70)}"`);
  const pEnd = endS.stops.filter(r => rowKind(r) === 'pickup');
  check('A.night.pickups-collected', pEnd.length === 3 && pEnd.every(rowDone), `${pEnd.filter(rowDone).length} of ${pEnd.length} pickup rows done; one reads "${cut((pEnd[0] || {}).txt, 80)}" {${(pEnd[0] || {}).cls}}`);
  /* finale */
  const preOver = before(tOver - 200) || preNight, known = new Set(preNight.other.concat(preOver.other));
  const fresh = endS.other.filter(x => !known.has(x) && !/^\d+(\.\d+)?( ?(min|of \d+))?$/.test(x));
  const finaleWords = fresh.filter(x => /over|deliver|complete|\bdone\b|home|christmas|night|every|all /i.test(x));
  check('A.night.finale', endS.finale.length > 0 || finaleWords.length > 0, endS.finale.length ? `finale element: "${cut(endS.finale[0], 120)}"` : finaleWords.length ? `new text after the last stop: "${cut(finaleWords.join(' / '), 140)}"` : `nothing new appeared after the last stop (new texts: ${cut(fresh.join(' / '), 120) || 'none'})`);
  const picN = picture(endS), finaleBefore = endS.finale.concat(finaleWords), tRe2 = Date.now();
  PHASE = 'A night reload';
  await reloadPage();
  await waitPage(x => x.stops.length >= 13, 8000); await settle(1500);
  if (CUR_T >= tRe2) {
    comparePictures('A.night.reload-after-finale', picN, picture(CUR), r1.truth);
    const still = CUR.finale.length > 0 || finaleWords.some(w => CUR.other.includes(w));
    check('A.night.finale-after-reload', finaleBefore.length ? (still ? true : 'WARN') : 'SKIP', still ? 'the finale is shown again after a reload' : 'the finale is NOT shown after a reload at the end of the night');
  }
  await shot('A-09-finale-after-reload');
  forbiddenCheck('A.until-finale', tA);

  /* R */
  say('A reset with R');
  PHASE = 'A reset';
  let clean = await resetNight('A.reset', true);
  s = CUR;
  const backToIdle = s.gauges.join(' / ') === idleSample.gauges.join(' / ');
  check('A.reset.clears', !!clean && s.finale.length === 0 && !finaleWords.some(w => s.other.includes(w)),
    `${kidRows(s).length} kid rows, ${pickupRows(s).length} pickup rows, ${realLanes(s).length} lanes, ${kidRows(s).filter(rowDone).length} done, callout ${s.callout && s.callout.vis ? 'visible' : 'hidden'}, finale ${s.finale.length || finaleWords.some(w => s.other.includes(w)) ? 'STILL SHOWN' : 'gone'}`);
  check('A.reset.gauges-back', backToIdle, `gauges after reset: ${s.gauges.join(' / ')} (idle was ${idleSample.gauges.join(' / ')})`);
  check('A.reset.rows-planned', KIDS.every(k => { const a = kidRow(s, k), b = kidRow(idleSample, k); return a && b && a.cls.replace(/\b(fresh|next)\b/g, '').trim() === b.cls.replace(/\b(fresh|next)\b/g, '').trim() && loose(a.txt) === loose(b.txt); }) ? true : 'WARN',
    KIDS.filter(k => { const a = kidRow(s, k), b = kidRow(idleSample, k); return !(a && b && loose(a.txt) === loose(b.txt)); }).map(k => `${k}: "${cut((kidRow(s, k) || {}).txt, 50)}" vs idle "${cut((kidRow(idleSample, k) || {}).txt, 50)}"`).join(' | ') || 'every kid row reads as it did at the start');
  await shot('A-10-after-reset');

  /* round 2: reload in the middle of a run */
  say('A round 2: reload in the middle of a run');
  const idle2 = CUR;
  const r2 = await runBatch('A.r2', WISHES, { shotPrefix: 'A-11', midReload: true });
  const m = r2.mid;
  if (!m || !m.after) check('A.r2.reload-mid-run', false, 'the page did not come back with three lanes within 6 s of the reload');
  else {
    const pb = [];
    if (m.after.lanes.slice().sort().join() !== WISHES.map(x => x[0]).sort().join()) pb.push(`lanes after reload: [${m.after.lanes.join(', ')}] (before: [${m.before.lanes.join(', ')}])`);
    for (const [kid, wish] of WISHES) {
      const t = m.after.laneTexts[kid]; if (!t) continue;
      const lost = [...AREAS, wish].filter(a => has(m.before.laneTexts[kid] || '', a) && !has(t, a));
      if (lost.length) pb.push(`${kid}'s lane lost ${lost.join(', ')}`);
    }
    if (m.after.rows.filter(r => r.kind === 'kid').length !== 10) pb.push(`${m.after.rows.filter(r => r.kind === 'kid').length} kid rows after reload`);
    const post = win(m.t, r2.t1);
    const dup = post.find(x => { const o = realLanes(x).map(l => l.owner); return o.some((k, i) => o.indexOf(k) !== i) || o.length > 3; });
    if (dup) pb.push(`duplicate lanes after reload: [${realLanes(dup).map(l => l.owner).join(', ')}]`);
    check('A.r2.reload-mid-run', !pb.length, pb.join(' | ') || `three lanes rebuilt with their areas, 10 kid rows, no duplicates (reload at +${((m.t - r2.t0) / 1000).toFixed(1)}s into the batch)`);
  }
  checkLanes('A.r2.after-mid-reload', WISHES, m ? m.t : r2.t0, r2.t1, r2.truth, { needTimeline: false });
  await checkStopsFinal('A.r2.after-mid-reload', WISHES, r2.truth);
  authChecks('A.r2', r2.t0, r2.t1, idle2);
  await shot('A-12-finished-after-mid-run-reload');
  await resetNight('A.r2.reset', false);

  /* round 3: one kid alone, then a second batch while the first is still running, sleigh in the air */
  say('A round 3: one kid alone, then a second batch while the first runs (sleigh flying slowly)');
  PHASE = 'A.r3 single';
  let sp = SPEED; while (sp > 0.3) { const r = await control('slower'); sp = r ? r.speed : 0; }
  await control('start');
  const idle3 = CUR, t3 = Date.now();
  console.log(await changeWish([WISHES[0]]));
  await waitSse(() => { const t = truthSince(t3); return t.Mila && t.Mila.searchRt; }, 12000);
  const one = await waitPage(x => !!laneOf(x, 'Mila'), 4000);
  await settle(400);
  const singleSamples = win(t3);
  const maxSingle = Math.max(0, ...singleSamples.map(x => realLanes(x).length));
  const redSingle = singleSamples.filter(x => { const a = kidRow(x, 'Mila'), b = kidRow(idle3, 'Mila'); return a && b && a.cls !== b.cls; }).length > 0;
  const othersTouched = ['Sam', 'Hana'].filter(k => singleSamples.some(x => { const a = kidRow(x, k), b = kidRow(idle3, k); return a && b && a.cls.replace(/\b(fresh|next)\b/g, '').trim() !== b.cls.replace(/\b(fresh|next)\b/g, '').trim(); }));
  check('A.r3.single-change', !!one && maxSingle === 1 && redSingle && !othersTouched.length, `${maxSingle} lane(s) for [${realLanes(CUR).map(l => l.owner).join(', ')}]; Mila's row ${redSingle ? 'changed' : 'did NOT change'}` + (othersTouched.length ? `; rows of ${othersTouched.join(', ')} changed too` : '') + `; callout shown: ${singleSamples.some(x => x.callout && x.callout.vis) ? 'yes' : 'no'}`);
  await shot('A-13-single-change');
  PHASE = 'A.r3 second batch';
  const t3b = Date.now();
  const milaRunning = !truthSince(t3).Mila.outcome;
  console.log(await changeWish([WISHES[1], WISHES[2]]));
  await waitSse(() => { const t = truthSince(t3); return ['Sam', 'Hana'].every(k => t[k] && t[k].searchRt); }, 12000);
  await waitPage(x => realLanes(x).length >= 3, 4000);
  await settle(300); await shot('A-14-second-batch-while-first-runs');
  const done3 = await waitSse(() => { const t = truthSince(t3); return WISHES.every(([k]) => t[k] && t[k].outcome) && evs('batch_finished', t3).length >= 2; }, 100000);
  const truth3 = truthSince(t3);
  await waitPage(x => WISHES.every(([k]) => { const l = laneOf(x, k); return l && truth3[k].pick && has(l.txt, truth3[k].pick.store); }), 5000);
  await settle(1800);
  const t3e = Date.now();
  if (!done3) check('A.r3.server-finished', false, 'the harness\'s own server did not finish both batches in time');
  check('A.r3.second-batch-started-while-first-ran', milaRunning && truth3.Sam && truth3.Mila.endRt > truth3.Sam.searchRt ? true : 'WARN', milaRunning ? `second batch sent ${((t3b - t3) / 1000).toFixed(1)}s after the first; Mila's run ended ${((truth3.Mila.endRt - t3b) / 1000).toFixed(1)}s after that` : 'Mila\'s run had already ended, so this was not a real overlap');
  checkLanes('A.r3.two-batches', WISHES, t3, t3e, truth3);
  await checkStopsFinal('A.r3.two-batches', WISHES, truth3);
  const callouts3 = sequence(win(t3, t3e), x => (x.callout && x.callout.vis ? 'shown' : 'hidden')).filter(x => x.startsWith('shown')).length;
  check('A.r3.callout-per-batch', callouts3 >= 2 ? true : 'WARN', `the callout appeared ${callouts3} time(s) for 2 batches; pad: ${cut(sequence(win(t3, t3e), padState).join(' → '), 260)}`);
  const clock3 = sequence(win(t3, t3e), x => x.gauges[0] || '').length;
  check('A.r3.clock-runs-during-search', clock3 > 2 ? true : 'WARN', `first gauge showed ${clock3} different readings while the sleigh flew and the elves searched: now "${CUR.gauges.join(' / ')}"`);
  await shot('A-15-two-batches-finished');
  await layoutCheck('A.r3', 1920);

  forbiddenCheck('A', tA);
  browserChecks('A');
  sse.ctl.abort();
}

/* ---------------------------------------------------------------- scenario B: replay of real saved searches */
async function scenarioB() {
  say('SCENARIO B: replay mode (real saved searches)');
  await startServer('replay');
  sse = connectSSE();
  const tB = Date.now();
  PHASE = 'B idle';
  const s = await openPage();
  check('B.load', !!s && notes.documentStatus === 200, s ? `HTTP ${notes.documentStatus}, 10 kid rows` : `HTTP ${notes.documentStatus}; the stop list never showed 10 kids`);
  if (!s) { await shot('B-00-did-not-load'); browserChecks('B'); return; }
  await settle(1500);
  const idle = CUR;
  await shot('B-01-idle');
  const r = await runBatch('B', WISHES, { shotPrefix: 'B-02' });
  await shot('B-05-finished');
  changedRowsCheck('B', WISHES, r.t0, r.t1, idle);
  authChecks('B', r.t0, r.t1, idle);
  checkLanes('B', WISHES, r.t0, r.t1, r.truth);
  const real = WISHES.map(([k]) => r.truth[k] && r.truth[k].pick ? `${k}: ${r.truth[k].pick.store} — ${r.truth[k].pick.product} (${r.truth[k].pick.price || 'no price'}, ${r.truth[k].pick.stock})` : `${k}: ${r.truth[k] ? r.truth[k].outcome : 'no run'}`);
  check('B.real-picks', WISHES.every(([k]) => r.truth[k] && r.truth[k].pick && !/TEST/.test(r.truth[k].pick.store)) ? 'INFO' : 'WARN', real.join(' | '));
  await checkStopsFinal('B', WISHES, r.truth);
  marksCheck('B', tB, 'replay');
  const rawLane = realLanes(CUR).map(l => RAW_TOKENS.exec(l.txt)).filter(Boolean);
  const stockWords = realLanes(CUR).map(l => `${l.owner}: ${(/[^.|·]{0,25}\b(in stock|listed|pick[ -]?up today|not stated|unknown)\b[^.|·]{0,25}/i.exec(l.txt) || ['NO STOCK WORDS'])[0].trim()}`);
  check('B.stock-in-plain-words', !rawLane.length && !stockWords.some(x => /NO STOCK WORDS/.test(x)), stockWords.join(' | ') + (rawLane.length ? `; raw value "${rawLane[0][0]}" shown` : ''));
  termCheck('B');
  await layoutCheck('B', 1920);
  await setViewport(1440, 900); await settle(900);
  await shot('B-05-finished', 1440);
  await layoutCheck('B', 1440);
  await setViewport(1920, 1080); await settle(700);
  PHASE = 'B reload at end';
  const pic = picture(CUR), tRe = Date.now();
  await reloadPage();
  const back = await waitPage(x => realLanes(x).length >= 3 && x.stops.length >= 13, 8000);
  await settle(1500);
  if (!back || CUR_T < tRe) check('B.reload-at-end', false, `after reload: ${CUR ? realLanes(CUR).length : 0} lanes, ${CUR ? CUR.stops.length : 0} rows`);
  else comparePictures('B.reload-at-end', pic, picture(CUR), r.truth);
  await shot('B-06-after-reload');
  forbiddenCheck('B', tB);
  browserChecks('B');
  sse.ctl.abort();
}

/* ---------------------------------------------------------------- run */
let cleaning = false;
async function cleanup() {
  if (cleaning) return; cleaning = true;
  try { sse && sse.ctl.abort(); } catch {}
  await stopChrome().catch(() => {});
  await stopServer().catch(() => {});
}
process.on('SIGINT', () => cleanup().then(() => process.exit(130)));
process.on('SIGTERM', () => cleanup().then(() => process.exit(143)));
process.on('exit', () => { try { server && !server.exited && server.proc.kill('SIGKILL'); } catch {} try { chrome && !chrome.exited && chrome.proc.kill('SIGKILL'); } catch {} });

const started = Date.now();
let crashed = null;
try {
  say(`page under test: ${ORIGIN}${PAGE}   (tag "${TAG}")`);
  await startChrome();
  if (ONLY !== 'B') { try { await scenarioA(); } catch (e) { crashed = e; check('A.harness', false, `scenario A stopped early: ${e.message}`); await shot('A-99-where-it-stopped').catch(() => {}); } await pump().catch(() => {}); try { sse && sse.ctl.abort(); } catch {} await cdp.send('Page.navigate', { url: 'about:blank' }).catch(() => {}); await stopServer(); TL = []; CUR = null; }
  if (ONLY !== 'A') { try { await scenarioB(); } catch (e) { crashed = e; check('B.harness', false, `scenario B stopped early: ${e.message}`); await shot('B-99-where-it-stopped').catch(() => {}); } }
} catch (e) {
  crashed = e;
  check('harness', false, e.message);
} finally {
  await cleanup();
}
const count = k => results.filter(r => r.status === k).length;
console.log(`\n==== ${TAG}: ${count('PASS')} PASS, ${count('FAIL')} FAIL, ${count('WARN')} WARN, ${count('SKIP')} SKIP   (${((Date.now() - started) / 1000).toFixed(0)} s)`);
for (const r of results.filter(x => x.status === 'FAIL')) console.log(`FAIL ${r.id}  ::  ${r.detail}`);
for (const r of results.filter(x => x.status === 'WARN')) console.log(`WARN ${r.id}  ::  ${r.detail}`);
const report = path.join(SHOTS, `${TAG}-report.json`);
fs.mkdirSync(SHOTS, { recursive: true });
fs.writeFileSync(report, JSON.stringify({ page: PAGE, tag: TAG, when: new Date().toISOString(), results, shots, notes }, null, 1));
console.log(`report: ${report}`);
console.log(`screenshots: ${shots.length} in ${SHOTS}`);
if (crashed && crashed.stack) console.log(crashed.stack);
process.exit(count('FAIL') ? 1 : 0);
