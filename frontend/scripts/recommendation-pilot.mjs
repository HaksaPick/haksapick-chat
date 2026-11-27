// Local, explicitly authorized paid recommendation test. No UI, no worker, no delivery.
import {spawn,spawnSync} from 'node:child_process';
import {createServer} from 'node:net';
import {randomBytes} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {resolve} from 'node:path';
import {readFileSync} from 'node:fs';
const root=fileURLToPath(new URL('../../',import.meta.url)), core=resolve(root,'core'), backend=resolve(root,'backend');
if(process.env.CI || process.env.B_RUN_REAL_RECOMMENDATION_PILOT!=='1')throw Error('Explicit local paid pilot opt-in required');
for(const k of ['B_JDBC_URL','B_DB_USER','B_DB_PASSWORD','ANTHROPIC_API_KEY'])if(!process.env[k]?.trim())throw Error('Missing '+k);
if(!/^jdbc:postgresql:\/\//.test(process.env.B_JDBC_URL)||!/[?&]sslmode=(require|verify-ca|verify-full)(&|$)/.test(process.env.B_JDBC_URL)||!/^haksapick_b(?:\.[a-z0-9]+)?$/.test(process.env.B_DB_USER))throw Error('Approved limited TLS JDBC role required');
const token=randomBytes(32).toString('base64url');
const base={...process.env};
for(const key of Object.keys(base))if(/^(ANTHROPIC_|LANGSMITH_|LANGCHAIN_)/.test(key))delete base[key];
base.LANGSMITH_TRACING='false';base.LANGCHAIN_TRACING_V2='false';
const pyenv={...base};for(const k of ['B_JDBC_URL','B_DB_USER','B_DB_PASSWORD','PGPASSWORD'])delete pyenv[k];
Object.assign(pyenv,{ANTHROPIC_API_KEY:process.env.ANTHROPIC_API_KEY,ANTHROPIC_BASE_URL:'https://api.anthropic.com',
  HAKSAPICK_CLAUDE_MODEL:'claude-haiku-4-5-20251001',HAKSAPICK_LOCAL_MAX_CALLS:process.env.B_RETRY_LAST_RECOMMENDATION_PILOT==='1'?'2':'6',HAKSAPICK_LOCAL_BUDGET_USD:'1',
  HAKSAPICK_ENABLE_DEV_CLAUDE:'1',HAKSAPICK_ENABLE_DEV_RECOMMENDATION:'1',HAKSAPICK_RECOMMENDATION_ENABLED:'0',
  HAKSAPICK_CORE_INTERNAL_TOKEN:token});
const python=spawnSync('poetry',['env','info','--executable'],{cwd:core,env:pyenv,encoding:'utf8',timeout:15000});
if(python.status!==0||!python.stdout.trim())throw Error('Poetry environment unavailable');
const server=createServer();await new Promise((ok,bad)=>{server.once('error',bad);server.listen(0,'127.0.0.1',ok);});
const port=server.address().port;await new Promise(ok=>server.close(ok));
const child=spawn(python.stdout.trim(),['-m','uvicorn','app.dev_claude:create_dev_claude_app','--factory','--host','127.0.0.1','--port',String(port)],{cwd:core,env:pyenv,stdio:'inherit'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
try{
  let ready=false;
  for(let i=0;i<120;i++){
    if(child.exitCode!==null||child.signalCode)throw Error('Core exited');
    try {const r=await fetch('http://127.0.0.1:'+port+'/openapi.json',{signal:AbortSignal.timeout(1000)});if(r.ok&&(await r.json()).info.title==='HaksaPick B Core - LOCAL CLAUDE ONLY'){ready=true;break;}}catch{/* Core startup in progress */}
    await sleep(250);
  }
  if(!ready)throw Error('Core readiness failed');
  console.log('PAID PILOT: '+(process.env.B_RETRY_LAST_RECOMMENDATION_PILOT==='1'?'one failed notice, max two Claude attempts':'reviewed public notices, max six Claude attempts')+', internal budget USD 1, persist dev owner only.');
  const args=['--no-daemon','test','--tests','com.haksapick.chat.SupabaseRecommendationPilotTest','--rerun-tasks','--console=plain'];
  const test=spawnSync(process.platform==='win32'?'cmd.exe':'./gradlew',process.platform==='win32'?['/d','/c','gradlew.bat '+args.join(' ')]:args,{cwd:backend,env:{...base,HAKSAPICK_CORE_INTERNAL_TOKEN:token,B_CORE_RECOMMEND_URL:'http://127.0.0.1:'+port+'/internal/haksapick/recommend',B_RECOMMENDATION_WORKER_ENABLED:'false'},stdio:'inherit',timeout:360000});
  try{
    const xml=readFileSync(resolve(backend,'build/test-results/test/TEST-com.haksapick.chat.SupabaseRecommendationPilotTest.xml'),'utf8');
    for(const line of xml.split(/\r?\n/))if(line.startsWith('PILOT '))console.log(line);
    if(!/<testsuite[^>]*tests="1"[^>]*skipped="0"/.test(xml))throw Error('Pilot was not executed');
  }catch(e){if(test.status===0)throw e;}
  if(test.error||test.status!==0)throw Error('Pilot failed; inspect saved results before any retry');
}finally{
  if(child.exitCode===null&&!child.signalCode){child.kill();await Promise.race([new Promise(r=>child.once('exit',r)),sleep(3000)]);}
}
