// Development-only loopback harness. Never copy into the host or ship as a server.
import { spawn, spawnSync } from 'node:child_process';
import { createServer as httpServer } from 'node:http';
import { generateKeyPairSync, randomUUID, randomBytes, sign } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';
import { createServer as viteServer } from 'vite';

const root=fileURLToPath(new URL('../../',import.meta.url));
const frontend=resolve(root,'frontend'), backend=resolve(root,'backend'), core=resolve(root,'core');
const test=process.argv.includes('--test');
const claude=process.argv.includes('--claude');
const searchFixture=process.argv.includes('--search-fixture');
const supabase=process.argv.includes('--supabase-search');
if(supabase&&(searchFixture||process.env.CI||
  (test?(claude||process.env.B_RUN_REAL_SEARCH_TEST!=='1'):(!claude||process.env.B_RUN_REAL_CLAUDE_DEV!=='1'))))
  throw Error('Real Supabase mode requires explicit local opt-in: mock test or manual Claude dev, no fixture');
const dbEnv={};
if(supabase){for(const key of ['B_JDBC_URL','B_DB_USER','B_DB_PASSWORD']){if(!process.env[key]?.trim())throw Error('Missing '+key);dbEnv[key]=process.env[key];}
if(!/^jdbc:postgresql:\/\//.test(dbEnv.B_JDBC_URL)||!/[?&]sslmode=(require|verify-ca|verify-full)(&|$)/.test(dbEnv.B_JDBC_URL)||!/^haksapick_b(?:\.[a-z0-9]+)?$/.test(dbEnv.B_DB_USER))throw Error('Approved limited TLS JDBC role required');}
const model='claude-haiku-4-5-20251001';
if(claude&&(test||process.env.CI))throw Error('Paid Claude mode is not allowed in CI/test');
if(claude&&!process.env.ANTHROPIC_API_KEY?.trim())throw Error('Set ANTHROPIC_API_KEY in this terminal before starting Claude mode');
if(claude&&process.env.HAKSAPICK_CLAUDE_MODEL&&process.env.HAKSAPICK_CLAUDE_MODEL!==model)throw Error('Local budget supports pinned Haiku 4.5 only');
const children=[];
let vite,keys;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const env={...process.env};
delete env.ANTHROPIC_API_KEY;
if(supabase)for(const key of Object.keys(dbEnv))delete env[key];
if(supabase)env.HAKSAPICK_RECOMMENDATION_ENABLED='0';
delete env.HAKSAPICK_CLAUDE_MODEL;
for(const name of Object.keys(env))if(/^(LANGSMITH_|LANGCHAIN_|ANTHROPIC_)/.test(name))delete env[name];
env.LANGSMITH_TRACING='false';
env.LANGCHAIN_TRACING_V2='false';
function command(bin,args,cwd,extra={}){
  const r=spawnSync(bin,args,{cwd,env,stdio:'inherit',timeout:360000,...extra});
  if(r.error||r.status!==0)throw Error('Command failed: '+bin);
}
function child(bin,args,cwd,extra={}){
  const p=spawn(bin,args,{cwd,env:{...env,...extra},stdio:'inherit'});
  p.on('error',()=>{console.error('Could not start '+bin);});
  children.push(p);
  return p;
}
async function listen(server){
  await new Promise((ok,bad)=>{server.once('error',bad);server.listen(0,'127.0.0.1',ok);});
  return server.address().port;
}
async function freePort(){
  const s=httpServer(),port=await listen(s);
  await new Promise(ok=>s.close(ok));
  return port;
}
async function waitFor(fn,p,label,timeout=90000){
  const end=Date.now()+timeout;
  while(Date.now()<end){
    if(p.exitCode!==null||p.signalCode)throw Error(label+' exited');
    try{if(await fn())return;}catch{/* startup in progress */}
    await sleep(350);
  }
  throw Error(label+' readiness timeout');
}
function check(value,label){if(!value)throw Error(label);console.log('PASS: '+label);}
const b64=value=>Buffer.from(JSON.stringify(value)).toString('base64url');
const {privateKey,publicKey}=generateKeyPairSync('rsa',{modulusLength:2048});
const kid=randomUUID(),issuer='urn:haksapick:local:'+randomUUID(),subject=supabase?'b-dev-supabase-20261127':'local-dev-'+randomUUID();
const jwk={...publicKey.export({format:'jwk'}),kid,use:'sig',alg:'RS256'};
function jwt(owner=subject,aud='haksapick'){
  const now=Math.floor(Date.now()/1000);
  const data=b64({alg:'RS256',typ:'JWT',kid})+'.'+b64({iss:issuer,sub:owner,aud:[aud],iat:now,exp:now+120});
  return data+'.'+sign('RSA-SHA256',Buffer.from(data),privateKey).toString('base64url');
}
async function cleanup(){
  await vite?.close();
  for(const p of children.reverse()){
    if(p.exitCode===null&&!p.signalCode){p.kill();await Promise.race([new Promise(r=>p.once('exit',r)),sleep(3000)]);}
  }
  if(keys)await new Promise(r=>keys.close(r));
}
const api='/api/tools/haksapick';
try{
  command('poetry',['install','--no-interaction'],core);
  const python=spawnSync('poetry',['env','info','--executable'],{cwd:core,env,encoding:'utf8',timeout:15000});
  if(python.status!==0||!python.stdout.trim())throw Error('Poetry Python executable unavailable');
  command(process.platform==='win32'?'gradlew.bat':'./gradlew',['--no-daemon','bootJar'],backend,{shell:process.platform==='win32'});
  keys=httpServer((req,res)=>{
    if(req.method!=='GET'||req.url!=='/jwks'){res.writeHead(404).end();return;}
    res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify({keys:[jwk]}));
  });
  const jwksPort=await listen(keys),corePort=await freePort(),backPort=await freePort();
  const token=randomBytes(32).toString('base64url');
  const coreUrl='http://127.0.0.1:'+corePort+'/internal/haksapick/interpret';
  const cp=child(python.stdout.trim(),['-m','uvicorn',claude?'app.dev_claude:create_dev_claude_app':'app.dev_mock:create_dev_app','--factory','--host','127.0.0.1','--port',String(corePort)],core,{
    HAKSAPICK_ENABLE_DEV_MOCK:claude?'0':'1',HAKSAPICK_CORE_INTERNAL_TOKEN:token,
    ...(claude?{HAKSAPICK_ENABLE_DEV_CLAUDE:'1',ANTHROPIC_API_KEY:process.env.ANTHROPIC_API_KEY,HAKSAPICK_CLAUDE_MODEL:model,ANTHROPIC_BASE_URL:'https://api.anthropic.com'}:{}),
  });
  await waitFor(async()=>{
    // Readiness in paid mode must never issue a model request.
    if(claude){const r=await fetch('http://127.0.0.1:'+corePort+'/openapi.json',{signal:AbortSignal.timeout(2000)});return r.ok&&(await r.json()).info.title==='HaksaPick B Core - LOCAL CLAUDE ONLY';}
    const r=await fetch(coreUrl,{method:'POST',headers:{'Content-Type':'application/json','X-HaksaPick-Internal-Token':token},body:JSON.stringify({message:'응',preference_version:0,trace_id:'local-ready'}),signal:AbortSignal.timeout(2000)});
    return r.ok&&(await r.json()).decision==='no_change';
  },cp,'FastAPI');
  const bp=child('java',['-jar','build/libs/haksapick-b-chat-backend-0.1.0.jar','--server.address=127.0.0.1','--server.port='+backPort,
    ...(supabase?['--spring.profiles.active=supabase','--spring.jpa.hibernate.ddl-auto=validate','--spring.sql.init.mode=never','--spring.datasource.hikari.maximum-pool-size=4','--haksapick.chat.notice-search-enabled=true','--haksapick.recommendation.worker-enabled=false','--haksapick.core.rank-url=http://127.0.0.1:'+corePort+'/internal/haksapick/rank']:['--spring.datasource.url=jdbc:h2:mem:local-'+randomUUID()+';DB_CLOSE_DELAY=-1','--spring.datasource.username=sa','--spring.datasource.password=','--spring.jpa.hibernate.ddl-auto=create-drop','--spring.profiles.active='+(searchFixture?'local,chat-search-fixture':'local')]),
    '--haksapick.chat.fixture-enabled='+searchFixture,'--haksapick.jwt.issuer='+issuer,'--haksapick.jwt.audience=haksapick',
    '--haksapick.jwt.jwks-uri=http://127.0.0.1:'+jwksPort+'/jwks','--haksapick.core.url='+coreUrl],
    backend,{...dbEnv,HAKSAPICK_CORE_INTERNAL_TOKEN:token});
  const backendUrl='http://127.0.0.1:'+backPort;
  await waitFor(async()=>{
    const r=await fetch(backendUrl+api+'/preferences',{headers:{Authorization:'Bearer '+jwt()},signal:AbortSignal.timeout(2000)});
    return r.ok&&Number.isInteger((await r.json()).preference_version);
  },bp,'Spring');
  check((await fetch(backendUrl+api+'/preferences')).status===401,'Spring rejects missing JWT');
  check((await fetch(backendUrl+api+'/preferences',{headers:{Authorization:'Bearer '+jwt(subject,'wrong-audience')}})).status===401,'Spring rejects wrong audience');
  const port=test?await freePort():5173,origin='http://127.0.0.1:'+port;
  // Only same-origin loopback B endpoints can use the ephemeral local identity.
  // No token is sent to the browser; no client-supplied Authorization is forwarded.
  const plugin={name:'local-chat-only',configureServer(server){
    server.middlewares.use((req,res,next)=>{
      const path=req.url||'';
      if(!path.startsWith('/api/'))return next();
      const valid=(req.method==='GET'&&path===api+'/preferences')||
        (req.method==='POST'&&(path===api+'/chat'||((!test||!supabase)&&path===api+'/preferences/profile')||new RegExp('^'+api+'/proposals/[a-f0-9-]{36}/(approve|cancel)$').test(path)));
      if(req.headers.host!=='127.0.0.1:'+port||
        (req.headers.origin&&req.headers.origin!==origin)||
        (req.headers['sec-fetch-site']&&!['same-origin','none'].includes(req.headers['sec-fetch-site']))||
        (req.method==='POST'&&req.headers.origin!==origin)){
        res.writeHead(403).end();return;
      }
      if(!valid){res.writeHead(404).end();return;}
      void (async()=>{
        const chunks=[];let length=0;
        for await(const chunk of req){
          length+=chunk.length;
          if(length>65536){res.writeHead(413).end();return;}
          chunks.push(chunk);
        }
        const body=Buffer.concat(chunks);
        const upstream=await fetch(backendUrl+path,{
          method:req.method,headers:{Authorization:'Bearer '+jwt(),...(body.length?{'Content-Type':'application/json'}:{})},
          ...(body.length?{body}:{}),redirect:'error',signal:AbortSignal.timeout(50000),
        });
        const trace=upstream.headers.get('x-haksapick-trace-id');
        // Only forward the server-generated UUID, never a client-supplied trace or other headers.
        const safeTrace=trace&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(trace)?trace:null;
        if(path===api+'/chat')console.log('[Proxy] '+JSON.stringify({trace_id:safeTrace,stage:'browser_response',http_status:upstream.status}));
        res.writeHead(upstream.status,{'Content-Type':upstream.headers.get('content-type')||'application/json','Cache-Control':'no-store',...(safeTrace?{'X-HaksaPick-Trace-Id':safeTrace}:{})});
        res.end(Buffer.from(await upstream.arrayBuffer()));
      })().catch(()=>{if(!res.headersSent)res.writeHead(503,{'Content-Type':'application/json'});res.end('{"error":"local_backend_unavailable"}');});
    });
  }};
  vite=await viteServer({root:frontend,mode:claude?'connected-claude':'connected',plugins:[plugin],
    server:{host:'127.0.0.1',port,strictPort:true,cors:false},logLevel:'error'});
  await vite.listen();
  // Ensure the same public proxy path used by the browser can read the real initial snapshot.
  const proxySnapshot=await fetch(origin+api+'/preferences');
  const before=await proxySnapshot.json();
  check(proxySnapshot.ok&&Number.isInteger(before.preference_version)&&(!supabase?before.preference_version===0:true),'local proxy returns initial Spring snapshot');
  check((await fetch(origin+api+'/preferences',{headers:{Origin:'https://outside.invalid'}})).status===403,'local proxy rejects cross-origin request');
  check((await fetch(origin+api+'/chat',{method:'POST',body:'{}'})).status===403,'local proxy rejects POST without same-origin origin');
  check((await fetch(origin+'/api/other')).status===404,'local proxy denies non-chat API');
  console.log('Local connected chat: '+origin+'/tools/haksapick/ ('+(claude?'Claude Haiku 4.5, paid session budget':'Mock Core')+(supabase?(test?', real Supabase read-only search test':', real Supabase DEVELOPMENT owner; preferences can persist; worker disabled'):', temporary database')+(searchFixture?', SYNTHETIC NOTICE FIXTURE':'')+')');
  if(supabase&&test){
    const send=async(message,extra={},owner=subject)=>{
      const r=await fetch(backendUrl+api+'/chat',{method:'POST',headers:{Authorization:'Bearer '+jwt(owner),'Content-Type':'application/json'},body:JSON.stringify({message,...extra})});
      check(r.ok,'real search HTTP '+r.status);
      const result=await r.json();
      check(result.decision==='no_change'&&result.search_result?.synthetic===false,'real source and no proposal');
      return result.search_result;
    };
    const hits=await send('최근 장학금 공지 찾아줘');
    check(hits.status==='found'&&hits.items.length>0&&hits.items.every(x=>/^https?:\/\//.test(x.url??x.source_url??'')&&x.title),'real notice titles and source links');
    const ids=hits.items.map(x=>x.notice_id);
    const detail=await send('공지 ID '+ids[0]+'의 내용을 자세히 보여줘',{recent_notice_ids:ids});
    check(detail.status==='found'&&detail.items.length===1&&detail.items[0].notice_id===ids[0],'real notice detail preserves identity');
    check(hits.items.every(x=>x.title.includes('장학금')),'direct scholarship titles prioritized across all active boards');
    const other=await send('최근 장학금 공지 찾아줘',{},'other-'+randomUUID());
    check(other.status==='not_linked'&&other.items.length===0,'unmapped JWT subject cannot read notices');
    const after=await (await fetch(origin+api+'/preferences')).json();
    check(JSON.stringify(after)===JSON.stringify(before),'read-only search preserves preference snapshot');
  }else if(test){
    if(searchFixture){
      const send=async(message,extra={})=>{
        const r=await fetch(origin+api+'/chat',{method:'POST',headers:{Origin:origin,'Content-Type':'application/json'},body:JSON.stringify({message,...extra})});
        check(r.ok,'synthetic search HTTP '+r.status);
        return r.json();
      };
      const first=await send('AI 인턴이랑 현장실습 공지를 받고 싶어');
      check(first.decision==='propose' && first.search_result?.synthetic===true && first.search_result.items.length===3,'mixed search and optional proposal');
      const narrowed=await send('그중 대전만 보여줘',{active_proposal_id:first.proposal_id,recent_notice_ids:first.search_result.items.map(i=>i.notice_id)});
      check(narrowed.decision==='no_change' && narrowed.search_result.items.length===2,'follow-up scope');
      check((await (await fetch(origin+api+'/preferences')).json()).preference_version===0,'search did not approve preferences');
      const cancel=await fetch(origin+api+'/proposals/'+first.proposal_id+'/cancel',{method:'POST',headers:{Origin:origin}});
      check(cancel.ok,'optional search subscription cancelled');
    }
    // Keep the event loop available to the JWKS server and Vite proxy while Chromium runs.
    const browser=child(process.execPath,['scripts/browser-smoke.mjs'],frontend,{B_CONNECTED_TEST_URL:origin,B_CONNECTED_SEARCH_FIXTURE:searchFixture?'1':'0'});
    await new Promise((ok,bad)=>{
      const timer=setTimeout(()=>{browser.kill();bad(Error('Connected browser timed out'));},180000);
      browser.once('error',err=>{clearTimeout(timer);bad(err);});
      browser.once('exit',code=>{clearTimeout(timer);if(code===0)ok();else bad(Error('Connected browser failed'));});
    });
    // The browser approved exactly one change. An independently authenticated user must still see an empty DB view.
    const other=await fetch(backendUrl+api+'/preferences',{headers:{Authorization:'Bearer '+jwt('other-'+randomUUID())}});
    check(other.ok&&(await other.json()).preference_version===0,'independent JWT subject remains isolated');
  }else{
    await new Promise((ok,bad)=>{
      process.once('SIGINT',ok);process.once('SIGTERM',ok);
      for(const p of [cp,bp])p.once('exit',()=>bad(Error('Local service exited')));
    });
  }
}finally{await cleanup();}
