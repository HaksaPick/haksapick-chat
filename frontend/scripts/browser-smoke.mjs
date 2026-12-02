// Node 22 + preinstalled Chromium/Chrome; no new npm dependencies.
import { spawn, spawnSync } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'vite';

const windowsChrome = process.platform === 'win32'
  ? [process.env.LOCALAPPDATA, process.env.ProgramFiles, process.env['ProgramFiles(x86)']]
      .filter(Boolean).map(root => join(root, 'Google', 'Chrome', 'Application', 'chrome.exe'))
      .find(existsSync)
  : undefined;
const browser = process.env.CHROME_BIN || windowsChrome || ['google-chrome', 'chromium', 'chromium-browser'].find(name =>
  spawnSync(name, ['--version'], { stdio: 'ignore' }).status === 0);
if (!browser) throw Error('Chrome/Chromium required; set CHROME_BIN to its executable path');
const connected = process.env.B_CONNECTED_TEST_URL;
const searchFixture = process.env.B_CONNECTED_SEARCH_FIXTURE === '1';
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
      // Real users scroll the composer into view before typing. CDP insertText
      // can scroll a focused off-screen textarea even with preventScroll.
      await evaluate("document.querySelector('.hpc-composer').scrollIntoView({block:'center',behavior:'instant'})");
      await evaluate("document.querySelector('#hpc-message-input').focus({preventScroll:true})");
      await call('Input.insertText',{text:message});
      await expect("!document.querySelector('.hpc-composer button')?.disabled",'message input captured');
      const beforeSubmit = await evaluate('window.scrollY');
      await click('.hpc-composer button');
      return beforeSubmit;
    };
    await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
    await expect("!!document.querySelector('.hpc-nav-chat')",'connected preview booted');
    await expect("!!document.querySelector('[aria-label=\"초기 학적 정보 설정\"] button[type=submit]')",'initial academic profile form is displayed');
    await evaluate("document.querySelector('[aria-label=\"초기 학적 정보 설정\"] button[type=submit]').click()");
    await expect("!document.querySelector('[aria-label=\"초기 학적 정보 설정\"]')",'optional empty profile saved through Spring');
    await openChat();
    await expect("document.querySelector('.hpc-count-line')?.getAttribute('data-preference-version')==='1'",'initial preferences loaded from Spring');
    await send('현장실습 모집은 포함하고 국가장학금 신청 안내는 제외해줘');
    await expect("document.querySelectorAll('.hpc-proposal-rows li').length===2 && document.querySelector('.hpc-count-line')?.getAttribute('data-preference-version')==='1'",'FastAPI proposal returned; before approval confirmed DB remains unchanged');
    if(!network.some(r=>r.path==='/api/tools/haksapick/chat'&&r.status===200&&r.trace)){
      await diagnose('trace header missing');throw Error('trace header missing');
    }
    console.log('PASS: server trace header reaches browser');
    await click('.hpc-proposal .hpc-btn-primary');
    await expect("document.querySelector('.hpc-proposal-status')?.textContent.includes('승인 확인') && document.querySelectorAll('.hpc-confirmed-list li').length===2 && document.querySelector('.hpc-count-line')?.getAttribute('data-preference-version')==='2'",'approval persisted in H2 and frontend reloaded confirmed snapshot');
    // Verify that submitting from a visible composer preserves the user's page position.
    await call('Emulation.setDeviceMetricsOverride',{width:1280,height:600,deviceScaleFactor:1,mobile:false});
    await evaluate("window.scrollTo(0,0)");
    await expect("window.scrollY===0 && document.scrollingElement.scrollHeight>innerHeight+20",'outer page can scroll before sending');
    const beforeSubmit = await send('인턴 모집을 포함해줘');
    await expect("document.querySelectorAll('.hpc-proposal').length===2 && !!document.querySelector('.hpc-proposal-actions .hpc-btn-subtle')",'second proposal available');
    await expect("Math.abs(window.scrollY-"+JSON.stringify(beforeSubmit)+")<2 && (()=>{const s=document.querySelector('.hpc-chat-scroll');return Math.abs(s.scrollHeight-s.clientHeight-s.scrollTop)<2})()",'reply scrolls conversation bottom without moving outer page');
    await click('.hpc-proposal-actions .hpc-btn-subtle');
    await expect("Array.from(document.querySelectorAll('.hpc-proposal-status')).some(x=>x.textContent.includes('취소됨')) && document.querySelectorAll('.hpc-confirmed-list li').length===2 && !document.querySelector('.hpc-pending-strip')",'cancel leaves approved conditions unchanged and clears pending strip');
    // Exercise native wheel scrolling on the actual nested chat and page.
    // A new gesture at a boundary must chain to the outer page.
    await call('Emulation.setDeviceMetricsOverride',{width:1280,height:600,deviceScaleFactor:1,mobile:false});
    await expect("document.scrollingElement.scrollHeight>innerHeight+20 && document.querySelector('.hpc-chat-scroll').scrollHeight>document.querySelector('.hpc-chat-scroll').clientHeight+200",'inner and outer scroll ranges exist');
    const wheel=async (deltaY, freshGesture=false)=>{
      // CDP wheel events can be latched to a previous scroll target. Move the
      // pointer away and allow the prior gesture to expire before a boundary test.
      if(freshGesture){
        await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:1,y:1});
        await pause(1500);
      }
      const point=await evaluate("(()=>{const s=document.querySelector('.hpc-chat-scroll'),r=s.getBoundingClientRect(),x=(Math.max(0,r.left)+Math.min(innerWidth,r.right))/2,y=(Math.max(0,r.top)+Math.min(innerHeight,r.bottom))/2;return s.contains(document.elementFromPoint(x,y))?{x,y}:null})()");
      if(!point){await diagnose('wheel target not visible');throw Error('wheel target not visible');}
      await call('Input.dispatchMouseEvent',{type:'mouseMoved',...point});
      const scrollState=()=>evaluate("(()=>{const s=document.querySelector('.hpc-chat-scroll');return {outer:window.scrollY,outerMax:document.scrollingElement.scrollHeight-innerHeight,inner:s.scrollTop,innerMax:s.scrollHeight-s.clientHeight,overscroll:getComputedStyle(s).overscrollBehaviorY}})()");
      console.log('WHEEL_BEFORE '+JSON.stringify({deltaY,point,state:await scrollState()}));
      await call('Input.dispatchMouseEvent',{type:'mouseWheel',...point,deltaX:0,deltaY});
      await pause(350);
      console.log('WHEEL_AFTER '+JSON.stringify({deltaY,state:await scrollState()}));
    };
    await evaluate("(()=>{window.scrollTo(0,0);document.querySelector('.hpc-chat-scroll').scrollTop=40})()");
    await expect("window.scrollY===0 && document.querySelector('.hpc-chat-scroll').scrollTop>=39",'inner scroll positioned away from boundary');
    await wheel(80);
    await expect("window.scrollY===0 && document.querySelector('.hpc-chat-scroll').scrollTop>40",'wheel scrolls chat first while content remains');
    await evaluate("(()=>{const s=document.querySelector('.hpc-chat-scroll');s.scrollTop=s.scrollHeight;window.scrollTo(0,0)})()");
    await expect("window.scrollY===0 && (()=>{const s=document.querySelector('.hpc-chat-scroll');return Math.abs(s.scrollHeight-s.clientHeight-s.scrollTop)<2})()",'chat bottom positioned before fresh wheel');
    await wheel(180,true);
    await expect("window.scrollY>0 && Math.abs(document.querySelector('.hpc-chat-scroll').scrollHeight-document.querySelector('.hpc-chat-scroll').clientHeight-document.querySelector('.hpc-chat-scroll').scrollTop)<2",'wheel at chat bottom chains to outer page');
    await evaluate("(()=>{window.scrollTo(0,document.scrollingElement.scrollHeight);document.querySelector('.hpc-chat-scroll').scrollTop=0})()");
    await expect("window.scrollY>0 && document.querySelector('.hpc-chat-scroll').scrollTop<2",'chat top positioned before fresh wheel');
    const outerBottom=await evaluate('window.scrollY');
    await wheel(-180,true);
    await expect("window.scrollY<"+outerBottom+" && document.querySelector('.hpc-chat-scroll').scrollTop<2",'wheel at chat top chains to outer page');
    await call('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});
    const oldTimeOrigin=await evaluate('performance.timeOrigin');
    await call('Page.reload',{ignoreCache:true});
    await expect('performance.timeOrigin !== '+JSON.stringify(oldTimeOrigin)+" && document.readyState==='complete' && !!document.querySelector('.hpc-nav-chat') && !document.querySelector('.hpc-chat-surface')",'new document reloaded');
    await openChat();
    await expect("document.querySelectorAll('.hpc-confirmed-list li').length===2 && document.querySelector('.hpc-count-line')?.getAttribute('data-preference-version')==='2'",'fresh browser page reads persisted server conditions');
    if (searchFixture) {
      await send('AI 인턴이랑 현장실습 공지 찾아줘');
      await expect("document.querySelectorAll('.hpc-search-results:last-of-type .hpc-source-card').length===3 && document.querySelector('.hpc-search-heading').textContent.includes('가상 공지')",'synthetic search cards visible');
      await send('그중 대전만 보여줘');
      await expect("document.querySelectorAll('.hpc-search-results').length===2 && [...document.querySelectorAll('.hpc-search-results')].at(-1).querySelectorAll('.hpc-source-card').length===2",'browser follow-up narrows prior sources');
      await expect("document.querySelector('.hpc-count-line')?.getAttribute('data-preference-version')==='2'",'browser search leaves approved conditions unchanged');
      await evaluate("([...document.querySelectorAll('.hpc-search-results')].at(-1).querySelector('.hpc-source-actions button')).click()");
      await expect("document.querySelectorAll('.hpc-search-results').length===3 && [...document.querySelectorAll('.hpc-search-results')].at(-1).querySelectorAll('.hpc-source-card').length===1",'detail button retrieves one referenced notice card');
      await send('최근 장학금 공지도 찾아줘');
      await expect("document.querySelectorAll('.hpc-message-assistant').length===4 && ![...document.querySelectorAll('.hpc-message-assistant')].at(-1).querySelector('.hpc-message-hint')",'broad scholarship lookup does not demand clarification');
      await send('인턴 모집을 포함해줘');
      await expect("!![...document.querySelectorAll('.hpc-message-assistant')].at(-1).querySelector('.hpc-proposal .hpc-btn-primary')",'new pending proposal visible');
      await send('최근 장학금 공지도 찾아줘');
      await expect("!![...document.querySelectorAll('.hpc-message-assistant')].at(-1).querySelector('.hpc-search-results') && ![...document.querySelectorAll('.hpc-message-assistant')].at(-1).querySelector('.hpc-proposal') && document.querySelectorAll('.hpc-proposal .hpc-btn-primary').length===1 && !!document.querySelector('.hpc-composer-wrap .hpc-review-pending')",'pending card stays in original reply during unrelated search');
      await expect("!!document.querySelector('.hpc-pending-strip') && !document.querySelector('.hpc-review-pending')?.disabled && !document.querySelector('.hpc-aside .hpc-review-pending')",'compact pending review action next to composer');
      const beforeReviewNetwork=network.length;
      await click('.hpc-review-pending');
      await expect("!![...document.querySelectorAll('.hpc-message-assistant')].at(-1).querySelector('.hpc-proposal .hpc-btn-primary') && document.querySelectorAll('.hpc-proposal .hpc-btn-primary').length===1 && document.querySelector('.hpc-count-line')?.getAttribute('data-preference-version')==='2'",'composer review action reveals same proposal without approval');
      if(network.length!==beforeReviewNetwork){await diagnose('review action unexpectedly made a network request');throw Error('review action unexpectedly made a network request');}
      // The harness has already made two HTTP chat calls plus eight browser
      // calls for this owner. Let the real 60-second admission window expire.
      // Keep production/local rate limits unchanged; never retry a submission.
      console.log('Waiting for chat admission window to reset (61 seconds)');
      await pause(61000);
      const freshChatReply=async (action,label)=>{
        const previous=await evaluate("document.querySelectorAll('.hpc-message-assistant').length");
        const previousResponses=network.filter(r=>r.path==='/api/tools/haksapick/chat'&&typeof r.status==='number').length;
        await action();
        try {
          await retry(()=>network.filter(r=>r.path==='/api/tools/haksapick/chat'&&typeof r.status==='number').length>previousResponses,15000);
        } catch {await diagnose(label+' response missing');throw Error(label+' response missing');}
        const received=network.filter(r=>r.path==='/api/tools/haksapick/chat'&&typeof r.status==='number').slice(previousResponses);
        if(received.length!==1 || received[0].status!==200){await diagnose(label+' HTTP result');throw Error(label+' HTTP result');}
        await expect("document.querySelectorAll('.hpc-message-assistant').length==="+(previous+1)+" && !document.querySelector('#hpc-message-input')?.disabled",label+' fresh successful reply');
      };
      await expect("!([...document.querySelectorAll('.hpc-search-results')].at(-1).querySelector('.hpc-source-actions button'))?.disabled",'latest detail action ready');
      await freshChatReply(()=>evaluate("([...document.querySelectorAll('.hpc-search-results')].at(-1).querySelector('.hpc-source-actions button')).click()"),'pending detail lookup');
      await expect("!![...document.querySelectorAll('.hpc-message-assistant')].at(-1).querySelector('.hpc-search-results') && ![...document.querySelectorAll('.hpc-message-assistant')].at(-1).querySelector('.hpc-proposal') && document.querySelectorAll('.hpc-proposal .hpc-btn-primary').length===1",'pending card stays in place during detail lookup');
      await freshChatReply(()=>send('앞으로도 이런 공지를 받고 싶어'),'explicit pending review');
      await expect("document.querySelectorAll('.hpc-proposal .hpc-btn-primary').length===1 && !![...document.querySelectorAll('.hpc-message-assistant')].at(-1).querySelector('.hpc-proposal .hpc-btn-primary') && document.querySelector('.hpc-count-line')?.getAttribute('data-preference-version')==='2'",'existing approval controls move to latest reply without automatic approval');
      // The card can render before submit() clears its busy state. Do not
      // click a disabled button, retry an approval, or target an older card.
      const latestApprovalButton="(()=>[...document.querySelectorAll('.hpc-message-assistant')].at(-1)?.querySelector('.hpc-proposal .hpc-btn-primary'))()";
      await expect("(()=>{const b="+latestApprovalButton+";return !!b && !b.disabled && !document.querySelector('#hpc-message-input')?.disabled})()",'latest approval button enabled after reply');
      const priorApprovals=network.filter(r=>r.path.endsWith('/approve')).length;
      const clicked=await evaluate("(()=>{const b="+latestApprovalButton+";if(!b||b.disabled)return false;b.click();return true})()");
      if(!clicked){await diagnose('latest approval button not actionable');throw Error('latest approval button not actionable');}
      try{await retry(()=>network.filter(r=>r.path.endsWith('/approve')).length>priorApprovals,15000);}
      catch{await diagnose('latest approval request missing');throw Error('latest approval request missing');}
      if(network.filter(r=>r.path.endsWith('/approve')).length!==priorApprovals+1 ||
          network.filter(r=>r.path.endsWith('/approve')).at(-1)?.status!==200){
        await diagnose('latest approval HTTP result');throw Error('latest approval HTTP result');
      }
      await expect("document.querySelector('.hpc-count-line')?.getAttribute('data-preference-version')==='3' && [...document.querySelectorAll('.hpc-message-assistant')].at(-1).querySelector('.hpc-proposal-status')?.textContent.includes('승인 확인') && !document.querySelector('.hpc-pending-strip')",'latest approval action persists same pending proposal and clears pending strip');
    }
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
  {
    await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
    await call('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});
    await call('Page.navigate',{url:'http://127.0.0.1:5179/tools/haksapick/'});
    await expect("!!document.querySelector('.hpc-nav-chat') && !document.querySelector('.hpc-chat-surface')",'actual preview opens on normal navigation');
    await expect("document.querySelector('.hpc-nav-chat')?.textContent.trim()==='채팅' && !document.querySelector('.hpc-nav-chat canvas,.hpc-nav-chat .hpc-sky-orb')",'chat navigation is text-only without orb');
    const button=await evaluate("(()=>{const b=document.querySelector('.hpc-nav-chat').getBoundingClientRect();return {x:b.x+b.width/2,y:b.y+b.height/2}})()");
    await mouse(button.x,button.y,'mousePressed');await mouse(button.x,button.y,'mouseReleased');
    await expect("document.querySelector('.hpc-cobalt-sprite--hero')?.dataset.renderState==='webgl' && !!document.querySelector('.hpc-cobalt-canvas[data-ready=true]')",'actual chat initializes GPU under StrictMode');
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
    await expect("window.__hpcSmokeSawWaiting===true && !!document.querySelector('.hpc-proposal') && !!document.querySelector('[data-composer-waiting=false]')",'real preview enters waiting and receives proposal');
    await expect("document.querySelector('.hpc-composer-rim').dataset.rimRunning==='false' && Number(getComputedStyle(document.querySelector('.hpc-composer-rim')).opacity)<.01",'reply stops and clears waiting outline');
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
