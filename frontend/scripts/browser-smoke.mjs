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
  // Exercise the actual Vite entrypoint (React.StrictMode + real navigation) with CDP hit testing.
  const evaluate=async expression=>(await call('Runtime.evaluate',{expression,returnByValue:true})).result?.value;
  const mouse=async (x,y,type='mouseMoved')=>call('Input.dispatchMouseEvent',{type,x,y,button:type==='mouseMoved'?'none':'left',clickCount:type==='mouseMoved'?0:1});
  const expect=async (expression,label)=>{
    try{await retry(()=>evaluate(expression),10000);}catch{throw Error(label);}
    console.log(label);
  };
  for(const reduced of [false,true]){
    await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:reduced?'reduce':'no-preference'}]});
    await call('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});
    await call('Page.navigate',{url:'http://127.0.0.1:5179/tools/haksapick/'});
    await expect("!!document.querySelector('.hpc-nav-chat') && !document.querySelector('.hpc-chat-surface')",'actual preview opens on normal navigation');
    await expect("document.querySelector('.hpc-nav-chat')?.textContent.trim()==='채팅' && !document.querySelector('.hpc-nav-chat canvas,.hpc-nav-chat .hpc-sky-orb')",'chat navigation is text-only without orb');
    const button=await evaluate("(()=>{const b=document.querySelector('.hpc-nav-chat').getBoundingClientRect();return {x:b.x+b.width/2,y:b.y+b.height/2}})()");
    await mouse(button.x,button.y,'mousePressed');await mouse(button.x,button.y,'mouseReleased');
    await expect("document.querySelector('.hpc-cobalt-sprite--hero')?.dataset.renderState==='webgl' && !!document.querySelector('.hpc-cobalt-canvas[data-ready=true]')",'actual chat initializes GPU under StrictMode');
    await pause(650);
    const points=await evaluate("(()=>{const a=document.querySelector('.hpc-chat-surface').getBoundingClientRect(),s=document.querySelector('.hpc-cobalt-sprite--hero').getBoundingClientRect();return {left:a.left+18,right:a.right-18,y:s.top+s.height/2,down:Math.min(a.bottom-20,s.bottom+110),up:Math.max(a.top+8,s.top-70),cx:s.left+s.width/2}})()");
    const value=(key)=>"Number(document.querySelector('.hpc-cobalt-sprite--hero')?.dataset."+key+")";
    await mouse(points.left,points.y);
    await expect(value('gazeX')+"<-.5 && "+value('leanX')+"<-.3",'real pointer left turns face and glass ('+(reduced?'reduced':'normal')+')');
    await mouse(points.right,points.y);
    await expect(value('gazeX')+">.5 && "+value('leanX')+">.3",'real pointer right turns face and glass');
    await mouse(points.cx,points.down);
    await expect(value('gazeY')+"<-.3",'real pointer down turns face down');
    await mouse(points.cx,points.up);
    await expect(value('gazeY')+">.2",'real pointer up turns face up');
    await mouse(2,2);
    await expect("Math.abs("+value('gazeX')+")<.03 && Math.abs("+value('gazeY')+")<.03 && Math.abs("+value('leanX')+")<.03 && Math.abs("+value('leanY')+")<.03",'real pointer leaving chat restores neutral');
  }

} finally {
  socket?.close();
  if (proc && proc.exitCode === null) {
    proc.kill();
    await Promise.race([new Promise(resolve => proc.once('exit', resolve)), pause(3000)]);
  }
  await server?.close();
  await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 150 });
}
