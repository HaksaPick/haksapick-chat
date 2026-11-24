// Node 22 + preinstalled Chromium/Chrome; no new npm dependencies.
import { spawn, spawnSync } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'vite';

const browser = process.env.CHROME_BIN || ['google-chrome', 'chromium', 'chromium-browser'].find(name =>
  spawnSync(name, ['--version'], { stdio: 'ignore' }).status === 0);
if (!browser) throw Error('Chrome/Chromium required; set CHROME_BIN to its executable path');
const profile = await mkdtemp(join(tmpdir(), 'haksapick-smoke-'));
let server, proc, socket;
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
async function retry(fn, timeout = 20000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    try { const value = await fn(); if (value) return value; } catch { /* service not ready */ }
    await pause(100);
  }
  throw Error('Timed out waiting for browser smoke test');
}
try {
  server = await createServer({ server: { host: '127.0.0.1', port: 5179, strictPort: true }, logLevel: 'error' });
  await server.listen();
  proc = spawn(browser, [
    '--headless=new', '--disable-dev-shm-usage', '--no-first-run', '--no-default-browser-check',
    '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
    '--remote-debugging-port=0', '--user-data-dir=' + profile,
    ...(process.getuid?.() === 0 ? ['--no-sandbox'] : []),
    'http://127.0.0.1:5179/tools/haksapick/tests/browser-smoke.html',
  ], { stdio: 'ignore' });
  const port = await retry(async () => (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]);
  const target = await retry(async () => {
    const tabs = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
    return tabs.find(tab => tab.type === 'page' && tab.url.includes('browser-smoke.html'));
  });
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(Error('CDP connection timeout')), 5000);
    socket.addEventListener('open', () => { clearTimeout(timer); resolve(); }, { once: true });
    socket.addEventListener('error', () => { clearTimeout(timer); reject(Error('CDP connection failed')); }, { once: true });
  });
  let id = 0;
  function call(method, params) {
    const requestId = ++id;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { socket.removeEventListener('message', receive); reject(Error('CDP timeout')); }, 5000);
      function receive(event) {
        const message = JSON.parse(event.data);
        if (message.id !== requestId) return;
        clearTimeout(timer); socket.removeEventListener('message', receive);
        if (message.error) reject(Error(message.error.message)); else resolve(message.result);
      }
      socket.addEventListener('message', receive);
      socket.send(JSON.stringify({ id: requestId, method, params }));
    });
  }
  const outcome = await retry(async () => {
    const response = await call('Runtime.evaluate', {
      expression: '({status:document.documentElement.dataset.smoke, report:document.getElementById("result")?.textContent})',
      returnByValue: true,
    });
    const result = response.result?.value;
    return result?.status ? result : null;
  }, 35000);
  console.log(outcome.report);
  if (outcome.status !== 'pass') throw Error('Browser technical smoke test failed');
} finally {
  socket?.close();
  if (proc && proc.exitCode === null) {
    proc.kill();
    await Promise.race([new Promise(resolve => proc.once('exit', resolve)), pause(3000)]);
  }
  await server?.close();
  await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 150 });
}
