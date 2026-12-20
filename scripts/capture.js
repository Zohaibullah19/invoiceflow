// Drive the running InvoiceFlow app with headless Chrome (CDP) and capture step frames.
// usage: node capture.js <outDir> <baseUrl> <csvPath> <logoPath> [width height scale]
const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const WebSocket = require(process.env.WS_MODULE || 'ws');

const [outDir, base, csvPath, logoPath] = process.argv.slice(2);
const W = +(process.argv[6] || 1440), H = +(process.argv[7] || 810), S = +(process.argv[8] || 1.3333334);
const CH = process.env.CHROME;
fs.mkdirSync(outDir, { recursive: true });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const getJSON = url => new Promise((res, rej) => http.get(url, r => { let d = ''; r.on('data', c => d += c); r.on('end', () => { try { res(JSON.parse(d)); } catch (e) { rej(e); } }); }).on('error', rej));

(async () => {
  const chrome = spawn(CH, ['--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--remote-debugging-port=9339', '--user-data-dir=/tmp/ifw/chrome-prof', 'about:blank'], { stdio: 'ignore' });
  let targets;
  for (let i = 0; i < 60; i++) { try { targets = await getJSON('http://127.0.0.1:9339/json/list'); if (targets.length) break; } catch (e) {} await sleep(250); }
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl, { perMessageDeflate: false, maxPayload: 256 * 1024 * 1024 });
  await new Promise(r => ws.on('open', r));
  let id = 0; const pending = {}; const waiters = [];
  ws.on('message', m => { const msg = JSON.parse(m); if (msg.id && pending[msg.id]) { pending[msg.id](msg); delete pending[msg.id]; } else if (msg.method) { waiters.filter(w => w.ev === msg.method).forEach(w => { w.res(msg); waiters.splice(waiters.indexOf(w), 1); }); } });
  const send = (method, params = {}) => new Promise((res, rej) => { const i = ++id; pending[i] = m => m.error ? rej(new Error(method + ': ' + JSON.stringify(m.error))) : res(m.result); ws.send(JSON.stringify({ id: i, method, params })); });
  const once = ev => new Promise(res => waiters.push({ ev, res }));
  const evalJS = async expr => (await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })).result.value;
  let n = 0;
  const shot = async (label) => {
    const r = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    const f = path.join(outDir, `${String(++n).padStart(3, '0')}-${label}.png`);
    fs.writeFileSync(f, Buffer.from(r.data, 'base64')); console.log('shot', f);
  };
  const go = async url => { const l = once('Page.loadEventFired'); await send('Page.navigate', { url }); await l; await sleep(500); };
  const setFile = async (selector, file) => {
    const { root } = await send('DOM.getDocument', { depth: -1 });
    const { nodeId } = await send('DOM.querySelector', { nodeId: root.nodeId, selector });
    await send('DOM.setFileInputFiles', { nodeId, files: [path.resolve(file)] });
    await evalJS(`document.querySelector('${selector}').dispatchEvent(new Event('change',{bubbles:true}))`);
  };
  const type = async (selector, text, label, every = 4) => {
    await evalJS(`(()=>{const e=document.querySelector('${selector}');e.focus();e.value='';})()`);
    for (let i = 1; i <= text.length; i++) {
      await evalJS(`document.querySelector('${selector}').value=${JSON.stringify(text.slice(0, i))}`);
      if (i % every === 0 || i === text.length) await shot(label);
    }
  };
  const scrollTo = async y => { await evalJS(`window.scrollTo({top:${y},behavior:'instant'})`); await sleep(600); };

  await send('Page.enable'); await send('Runtime.enable'); await send('DOM.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: S, mobile: false });

  await go(base + '/');
  await shot('home');
  await scrollTo(250); await shot('form');
  await setFile('#sheet', csvPath); await sleep(500); await shot('file-chosen');
  await setFile('input[name=logo]', logoPath);
  await scrollTo(330);
  await type('input[name=business_name]', 'Acme Studio', 'type-name', 2);
  await type('input[name=business_email]', 'billing@acmestudio.example', 'type-email', 5);
  await evalJS(`document.querySelector('textarea[name=business_address]').value='45 Software Park\\nPeshawar, Pakistan'`);
  await evalJS(`document.querySelector('input[name=tax_rate]').value='5'`); await shot('settings');
  await evalJS(`document.querySelector('textarea[name=notes]').value='Thank you for your business! Payment due within 14 days. Bank transfer or PayPal accepted.'`);
  await shot('settings-done');
  await evalJS(`document.querySelector('#go').scrollIntoView({block:'center',behavior:'instant'})`); await sleep(700);
  await evalJS(`(()=>{const b=document.querySelector('#go');b.classList.add('loading');b.lastChild.textContent=' Generating…';})()`);
  await shot('generating');
  const l = once('Page.loadEventFired');
  await evalJS(`HTMLFormElement.prototype.submit.call(document.getElementById('gen'))`);
  await l; await sleep(1500);
  await shot('results');
  await scrollTo(260); await sleep(300); await shot('results-table');
  const img = await evalJS(`document.querySelector('.preview img').src`);
  const zip = await evalJS(`document.querySelector('a[href$=".zip"]').href`);
  fs.writeFileSync(path.join(outDir, 'links.json'), JSON.stringify({ img, zip }));
  await go(img); await shot('pdf-preview');
  ws.close(); chrome.kill('SIGKILL');
  process.exit(0);
})().catch(e => { console.error(e); process.exit(1); });
