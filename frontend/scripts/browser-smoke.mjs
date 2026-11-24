// Node 22 + preinstalled Chromium/Chrome; no new npm dependencies.
import { spawn, spawnSync } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'vite';

const browser = process.env.CHROME_BIN || ['google-chrome', 'chromium', 'chromium-browser'].find(name =>
  spawnSync(name, ['--version'], { stdio: 'ignore' }).status === 0);
if (!browser) throw Error('Chrome/Chromium required; set CHROME_BIN to its executable path');
const connected = process.env.B_CONNECTED_TEST_URL;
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
  if (!connected) {
    server = await createServer({ server: { host: '127.0.0.1', port: 5179, strictPort: true }, logLevel: 'error' });
    await server.listen();
  }
  proc = spawn(browser, [
    '--headless=new', '--disable-dev-shm-usage', '--no-first-run', '--no-default-browser-check',
    '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
    '--remote-debugging-port=0', '--user-data-dir=' + profile,
    ...(process.getuid?.() === 0 ? ['--no-sandbox'] : []),
    connected ? connected+'/tools/haksapick/' : 'http://127.0.0.1:5179/tools/haksapick/tests/browser-smoke.html',
  ], { stdio: 'ignore' });
  const port = await retry(async () => (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]);
  const target = await retry(async () => {
    const tabs = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
    return tabs.find(tab => tab.type === 'page' && tab.url.includes(connected ? '/tools/haksapick/' : 'browser-smoke.html'));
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
  if (connected) {
    const evaluate=async expression=>(await call('Runtime.evaluate',{expression,returnByValue:true})).result?.value;
    // Record only synthetic test navigation and API status, never request headers or payloads.
    const network=[];
    const requests=new Map();
    socket.addEventListener('message',event=>{
      const m=JSON.parse(event.data);
      if(m.method==='Network.requestWillBeSent'){
        const path=new URL(m.params.request.url).pathname;
        if(path.startsWith('/api/tools/haksapick/'))requests.set(m.params.requestId,path);
      }
      if(m.method==='Network.responseReceived'&&requests.has(m.params.requestId)){
        const headers=m.params.response.headers;
        const trace=Object.entries(headers).find(([name])=>name.toLowerCase()==='x-haksapick-trace-id')?.[1];
        network.push({path:requests.get(m.params.requestId),status:m.params.response.status,
          trace:typeof trace==='string'&&/^[0-9a-f-]{36}$/.test(trace)?trace:null});
      }
      if(m.method==='Network.loadingFailed'&&requests.has(m.params.requestId)){
        network.push({path:requests.get(m.params.requestId),failed:true,canceled:!!m.params.canceled});
      }
    });
    await call('Network.enable');
    await call('Page.enable');
    await call('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});
    const diagnose=async label=>{
        const state=await evaluate(`({ready:document.readyState,chatSelected:document.querySelector('.hpc-nav-chat')?.getAttribute('aria-current'),chatMounted:!!document.querySelector('.hpc-chat-surface'),banner:document.querySelector('.hpc-preview-banner')?.textContent,version:document.querySelector('.hpc-count-line')?.textContent,alerts:[...document.querySelectorAll('[role="alert"]')].map(e=>e.textContent),scrollY:window.scrollY,viewport:{width:innerWidth,height:innerHeight},navRect:document.querySelector('.hpc-nav-chat')?.getBoundingClientRect().toJSON(),hit:(()=>{const b=document.querySelector('.hpc-nav-chat');if(!b)return null;const r=b.getBoundingClientRect();return document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)?.tagName})()})`).catch(()=>null);
        console.error('CONNECTED_SMOKE_DIAGNOSTIC '+JSON.stringify({label,state,network}));
    };
    const expect=async (expression,label)=>{
      try{await retry(()=>evaluate(expression),15000);}catch{await diagnose(label);throw Error(label);}
      console.log('PASS: '+label);
    };
    const click=async selector=>evaluate('document.querySelector('+JSON.stringify(selector)+')?.click()');
    // CDP may see a DOM button during React's initial commit before its event
    // handling is ready. Confirm navigation, using real pointer hit-testing.
    // Do not retry chat submissions, approvals or API reads.
    const openChat=async()=>{
      await expect("document.readyState==='complete' && !!document.querySelector('.hpc-nav-chat')",'navigation ready');
      try{
        await retry(async()=>{
          if(await evaluate("document.querySelector('.hpc-nav-chat')?.getAttribute('aria-current')==='page'"))return true;
          // Chat auto-scroll and browser scroll restoration can put the header
          // outside the viewport after a reload. A real user scrolls it into view.
          const point=await evaluate("(()=>{const b=document.querySelector('.hpc-nav-chat');if(!b)return null;b.scrollIntoView({block:'center',inline:'center',behavior:'instant'});const r=b.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;return b.contains(document.elementFromPoint(x,y))?{x,y}:null})()");
          if(!point)return false;
          await call('Input.dispatchMouseEvent',{type:'mousePressed',...point,button:'left',clickCount:1});
          await call('Input.dispatchMouseEvent',{type:'mouseReleased',...point,button:'left',clickCount:1});
          return false;
        },15000);
      }catch{await diagnose('chat navigation hit test');throw Error('chat navigation hit test');}
      await expect("!!document.querySelector('.hpc-chat-surface')",'chat route mounted');
      await expect("document.querySelector('.hpc-preview-banner')?.textContent.includes('로컬 서버 연결 모드') && document.querySelector('.hpc-preview-banner')?.textContent.includes('Mock')",'connected Mock mode confirmed');
    };
    const send=async message=>{
      await expect("!document.querySelector('#hpc-message-input')?.disabled && !!document.querySelector('#hpc-message-input')",'chat input available');
      await evaluate("document.querySelector('#hpc-message-input').focus({preventScroll:true})");
      await call('Input.insertText',{text:message});
      await expect("!document.querySelector('.hpc-composer button')?.disabled",'message input captured');
      await click('.hpc-composer button');
    };
    await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
    await expect("!!document.querySelector('.hpc-nav-chat')",'connected preview booted');
    await openChat();
    await expect("document.querySelector('.hpc-count-line')?.textContent.includes('설정 버전 0')",'initial preferences loaded from Spring');
    await send('현장실습 모집은 포함하고 국가장학금 신청 안내는 제외해줘');
    await expect("document.querySelectorAll('.hpc-proposal-rows li').length===2 && document.querySelector('.hpc-count-line')?.textContent.includes('설정 버전 0')",'FastAPI proposal returned; before approval confirmed DB remains unchanged');
    if(!network.some(r=>r.path==='/api/tools/haksapick/chat'&&r.status===200&&r.trace)){
      await diagnose('trace header missing');throw Error('trace header missing');
    }
    console.log('PASS: server trace header reaches browser');
    await click('.hpc-proposal .hpc-btn-primary');
    await expect("document.querySelector('.hpc-proposal-status')?.textContent.includes('승인 확인') && document.querySelectorAll('.hpc-confirmed-list li').length===2 && document.querySelector('.hpc-count-line')?.textContent.includes('설정 버전 1')",'approval persisted in H2 and frontend reloaded confirmed snapshot');
    // Keep the outer document at the top while the inner conversation grows.
    await call('Emulation.setDeviceMetricsOverride',{width:1280,height:600,deviceScaleFactor:1,mobile:false});
    await evaluate("window.scrollTo(0,0)");
    await expect("window.scrollY===0 && document.scrollingElement.scrollHeight>innerHeight+20",'outer page can scroll before sending');
    await send('인턴 모집을 포함해줘');
    await expect("document.querySelectorAll('.hpc-proposal').length===2 && !!document.querySelector('.hpc-proposal-actions .hpc-btn-subtle')",'second proposal available');
    await expect("window.scrollY===0 && (()=>{const s=document.querySelector('.hpc-chat-scroll');return Math.abs(s.scrollHeight-s.clientHeight-s.scrollTop)<2})()",'reply scrolls conversation bottom without moving outer page');
    await click('.hpc-proposal-actions .hpc-btn-subtle');
    await expect("Array.from(document.querySelectorAll('.hpc-proposal-status')).some(x=>x.textContent.includes('취소됨')) && document.querySelectorAll('.hpc-confirmed-list li').length===2",'cancel leaves approved conditions unchanged');
    // Exercise native wheel scrolling on the actual nested chat and page.
    // A new gesture at a boundary must chain to the outer page.
    await call('Emulation.setDeviceMetricsOverride',{width:1280,height:600,deviceScaleFactor:1,mobile:false});
    await expect("document.scrollingElement.scrollHeight>innerHeight+20 && document.querySelector('.hpc-chat-scroll').scrollHeight>document.querySelector('.hpc-chat-scroll').clientHeight+200",'inner and outer scroll ranges exist');
    const wheel=async deltaY=>{
      const point=await evaluate("(()=>{const r=document.querySelector('.hpc-chat-scroll').getBoundingClientRect();return {x:r.left+r.width/2,y:(Math.max(0,r.top)+Math.min(innerHeight,r.bottom))/2}})()");
      await call('Input.dispatchMouseEvent',{type:'mouseWheel',...point,deltaX:0,deltaY});
      await pause(350);
    };
    await evaluate("(()=>{window.scrollTo(0,0);document.querySelector('.hpc-chat-scroll').scrollTop=40})()");
    await expect("window.scrollY===0 && document.querySelector('.hpc-chat-scroll').scrollTop>=39",'inner scroll positioned away from boundary');
    await wheel(80);
    await expect("window.scrollY===0 && document.querySelector('.hpc-chat-scroll').scrollTop>40",'wheel scrolls chat first while content remains');
    await evaluate("(()=>{const s=document.querySelector('.hpc-chat-scroll');s.scrollTop=s.scrollHeight;window.scrollTo(0,0)})()");
    await pause(400);
    await wheel(180);
    await expect("window.scrollY>0 && Math.abs(document.querySelector('.hpc-chat-scroll').scrollHeight-document.querySelector('.hpc-chat-scroll').clientHeight-document.querySelector('.hpc-chat-scroll').scrollTop)<2",'wheel at chat bottom chains to outer page');
    await evaluate("(()=>{window.scrollTo(0,document.scrollingElement.scrollHeight);document.querySelector('.hpc-chat-scroll').scrollTop=0})()");
    await pause(400);
    const outerBottom=await evaluate('window.scrollY');
    await wheel(-180);
    await expect("window.scrollY<"+outerBottom+" && document.querySelector('.hpc-chat-scroll').scrollTop<2",'wheel at chat top chains to outer page');
    await call('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});
    const oldTimeOrigin=await evaluate('performance.timeOrigin');
    await call('Page.reload',{ignoreCache:true});
    await expect('performance.timeOrigin !== '+JSON.stringify(oldTimeOrigin)+" && document.readyState==='complete' && !!document.querySelector('.hpc-nav-chat') && !document.querySelector('.hpc-chat-surface')",'new document reloaded');
    await openChat();
    await expect("document.querySelectorAll('.hpc-confirmed-list li').length===2 && document.querySelector('.hpc-count-line')?.textContent.includes('설정 버전 1')",'fresh browser page reads persisted server conditions');
  } else {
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
    // Observe the real preview's short waiting lifecycle before sending, rather
    // than racing separate CDP round trips against its 1400ms response timer.
    await expect("!!document.querySelector('.hpc-prompt-list button') && !document.querySelector('.hpc-prompt-list button').disabled",'preview prompt available');
    await evaluate(`(()=>{
      const target=document.querySelector('.hpc-composer-light');
      window.__hpcSmokeSawWaiting=false;
      const observer=new MutationObserver(records=>{
        if(target.dataset.composerWaiting==='true'||records.some(r=>r.oldValue==='true')){
          window.__hpcSmokeSawWaiting=true;observer.disconnect();
        }
      });
      observer.observe(target,{attributes:true,attributeFilter:['data-composer-waiting'],attributeOldValue:true});
      document.querySelector('.hpc-prompt-list button').click();
      return true;
    })()`);
    await expect("window.__hpcSmokeSawWaiting===true && !!document.querySelector('.hpc-proposal') && !!document.querySelector('[data-composer-waiting=false]')",'real preview enters waiting and receives proposal ('+(reduced?'reduced':'normal')+')');
    await expect("Number(getComputedStyle(document.querySelector('.hpc-composer-rim')).opacity)<.01",'reply clears waiting outline');
  }
  // Measure real position changes with controlled responses in both media modes.
  // No change to the application delay or production/runtime code.
  for(const mode of ['normal','reduced']){
    await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:mode==='reduced'?'reduce':'no-preference'}]});
    const query='?composer-motion='+mode;
    await call('Page.navigate',{url:'http://127.0.0.1:5179/tools/haksapick/tests/browser-smoke.html'+query});
    const checkpoint=await retry(async()=>{
      const state=await evaluate("({query:location.search,status:document.documentElement.dataset.smoke,capture:document.documentElement.dataset.rimCapture,report:document.getElementById('result')?.textContent})");
      return state?.query===query&&(state.status||state.capture==='ready')?state:null;
    },35000);
    if(checkpoint.status)throw Error('Composer fixture failed before pixel capture: '+checkpoint.report);
    const bounds=await evaluate("(()=>{const r=document.querySelector('.hpc-composer-rim').getBoundingClientRect();return {x:Math.floor(r.left+scrollX)-5,y:Math.floor(r.top+scrollY)-5,width:Math.ceil(r.width)+10,height:Math.ceil(r.height)+10,scale:1}})()");
    const capture=async()=>(await call('Page.captureScreenshot',{format:'png',clip:bounds,captureBeyondViewport:true})).data;
    const a=await capture();
    await pause(650);
    const b=await capture();
    // Decode only in the test browser; compare blue-highlight pixels near the rim,
    // not CSS values or screenshot bytes. No screenshot of real user data.
    const pixels=(await call('Runtime.evaluate',{awaitPromise:true,returnByValue:true,expression:`(async()=>{
      const read=async data=>{const image=new Image();image.src='data:image/png;base64,'+data;await image.decode();
        const canvas=document.createElement('canvas');canvas.width=image.width;canvas.height=image.height;
        const ctx=canvas.getContext('2d');ctx.drawImage(image,0,0);return ctx.getImageData(0,0,canvas.width,canvas.height)};
      const a=await read(${JSON.stringify(a)}),b=await read(${JSON.stringify(b)});
      let changed=0,gained=0,lost=0;
      const blue=(data,i)=>data[i+2]-data[i]>24&&data[i+2]-data[i+1]>8;
      for(let y=0;y<a.height;y++)for(let x=0;x<a.width;x++){
        if(Math.min(x,y,a.width-1-x,a.height-1-y)>15)continue;
        const i=(y*a.width+x)*4,p=blue(a.data,i),q=blue(b.data,i);
        if(p!==q){changed++;if(q)gained++;else lost++}
      }return {changed,gained,lost};
    })()`})).result?.value;
    if(!pixels||pixels.gained<20||pixels.lost<20)throw Error('Rendered rim pixels did not travel ('+mode+'): '+JSON.stringify(pixels));
    console.log('PASS: real rim highlight pixels move ('+mode+') '+JSON.stringify(pixels));
    await evaluate("document.documentElement.dataset.rimCapture='done'");
    const report=await retry(async()=>{
      const state=await evaluate("({query:location.search,status:document.documentElement.dataset.smoke,report:document.getElementById('result')?.textContent})");
      return state?.query===query&&state.status?state:null;
    },35000);
    console.log(report.report);
    if(report.status!=='pass')throw Error('Controlled composer motion failed: '+mode);
  }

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
