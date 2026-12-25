import test from 'node:test';
import assert from 'node:assert/strict';
import { CHAT_BASE, createHttpChatGateway, parseChatResponse, parsePreferences } from './chatApi.ts';

const data = (value: unknown) => new Response(JSON.stringify({ data: value }), {
  status: 200, headers: { 'Content-Type': 'application/json' },
});
const proposal = {
  decision: 'propose', assistant_message: '이대로 변경할까요?', clarification: null,
  proposal_id: 'proposal-1', base_preference_version: 3,
  proposed_changes: [{ operation: 'add', condition: {
    scope: 'notices', polarity: 'exclude', strength: 'required', text: '국가장학금',
  } }],
};
const snapshot = { preference_version: 3, confirmed_preferences: { conditions: [] } };

test('requires Backend-generated ID and version before an approval is displayable', () => {
  assert.equal(parseChatResponse(proposal).proposal_id, 'proposal-1');
  assert.throws(() => parseChatResponse({ ...proposal, proposal_id: undefined }), /변경안 ID/);
  assert.throws(() => parseChatResponse({ ...proposal, base_preference_version: -1 }), /변경안 ID/);
});
test('rejects contradictory or malicious model responses', () => {
  assert.throws(() => parseChatResponse({ ...proposal, decision: 'ask', clarification: '어떤 걸?' }), /질문/);
  assert.throws(() => parseChatResponse({ ...proposal, decision: 'no_change' }), /일반 대화/);
  assert.throws(() => parseChatResponse({ ...proposal, proposed_changes: [{ operation: 'remove', target_condition_id: '' }] }), /형식/);
  assert.throws(() => parseChatResponse({ ...proposal, proposed_changes: [{ operation: 'inject', condition: {} }] }), /형식/);
});
test('a malformed saved preference response is never treated as empty successful state', () => {
  assert.deepEqual(parsePreferences(snapshot), { preference_version: 3, conditions: [] });
  assert.throws(() => parsePreferences({ preference_version: 0, confirmed_preferences: {} }), /형식/);
  assert.throws(() => parsePreferences({ preference_version: '0', confirmed_preferences: { conditions: [] } }), /형식/);
});
test('sends through authenticated Backend request adapter only', async () => {
  const calls: Array<{ url: string; options: RequestInit | undefined }> = [];
  const request = async (url: string, options?: RequestInit) => { calls.push({ url, options }); return data(proposal); };
  const gateway = createHttpChatGateway({
    requestApi: request, unwrap: body => (body as { data: unknown }).data,
  });
  assert.equal((await gateway.send('국가장학금 제외해줘', [{ role: 'user', content: '안녕' }])).decision, 'propose');
  assert.equal(calls[0].url, CHAT_BASE + '/chat');
  assert.equal(calls[0].options?.method, 'POST');
  assert.deepEqual(JSON.parse(String(calls[0].options?.body)), {
    message: '국가장학금 제외해줘', recent_history: [{ role: 'user', content: '안녕' }],
  });
});
test('forwards optional state hints without granting approval', async () => {
  let body: unknown;
  const gateway = createHttpChatGateway({
    requestApi: async (_url, options) => { body = JSON.parse(String(options?.body)); return data(proposal); },
    unwrap: value => (value as { data: unknown }).data,
  });
  await gateway.send('좋아', [], undefined, { active_proposal_id: 'proposal-1', unresolved_question: '해외도 포함할까요?' });
  assert.deepEqual(body, { message: '좋아', recent_history: [],
    active_proposal_id: 'proposal-1', unresolved_question: '해외도 포함할까요?' });
});
test('approve sends proposal ID only, without trusting client operations', async () => {
  const calls: Array<{ url: string; options: RequestInit | undefined }> = [];
  const request = async (url: string, options?: RequestInit) => { calls.push({ url, options }); return data({ ok: true }); };
  const gateway = createHttpChatGateway({ requestApi: request, unwrap: body => (body as { data: unknown }).data });
  await gateway.approve('abc/def');
  assert.equal(calls[0].url, CHAT_BASE + '/proposals/abc%2Fdef/approve');
  assert.equal(calls[0].options?.method, 'POST');
  assert.equal(calls[0].options?.body, undefined);
});
test('404/409 Backend errors cannot be represented as successful approvals', async () => {
  for (const [status, pattern] of [[404, /아직 연결/], [409, /설정이 바뀌었어요/]] as const) {
    const gateway = createHttpChatGateway({
      requestApi: async () => new Response(null, { status }), unwrap: body => body,
    });
    await assert.rejects(gateway.approve('proposal-1'), pattern);
  }
});
test('rejects oversized/empty input before any network request', async () => {
  let calls = 0;
  const gateway = createHttpChatGateway({
    requestApi: async () => { calls++; return data({}); }, unwrap: body => body,
  });
  await assert.rejects(gateway.send(' ', []), /메시지/);
  await assert.rejects(gateway.send('x'.repeat(2001), []), /메시지/);
  assert.equal(calls, 0);
});

const hit={notice_id:'12',title:'AI 인턴 공지',site_id:'school',posted_at:'2026-11-26',source_url:'https://example.edu/12',excerpt:'원문 일부'};
test('accepts a mixed grounded result and review card, rejects unsafe source URL',()=>{
  const response={...proposal,search_result:{status:'found',items:[hit],limited:false},replaced_proposal_id:'old'};
  assert.equal(parseChatResponse(response).search_result?.items[0].title,hit.title);
  assert.equal(parseChatResponse(response).replaced_proposal_id,'old');
  assert.throws(()=>parseChatResponse({...response,search_result:{status:'found',items:[{...hit,source_url:'javascript:alert(1)'}],limited:false}}),/검색 응답/);
  assert.throws(()=>parseChatResponse({...response,search_result:{status:'found',items:[],limited:false}}),/검색 응답/);
});
test('prior source references are sent as hints, never full notice text or identity',async()=>{
  let body: unknown;
  const gateway=createHttpChatGateway({requestApi:async(_url,options)=>{body=JSON.parse(String(options?.body));return data(proposal);},unwrap:value=>(value as {data:unknown}).data});
  await gateway.send('그중 AI만',[],undefined,{recent_notice_ids:['12']});
  assert.deepEqual(body,{message:'그중 AI만',recent_history:[],recent_notice_ids:['12']});
  await assert.rejects(gateway.send('그중 AI만',[],undefined,{recent_notice_ids:['bad']}),/문맥/);
});

test('profile form sends only owner-independent data and the base preference version',async()=>{
  let body: unknown; let path: string|undefined;
  const profile={year:4,enrollment_status:'enrolled' as const};
  const gateway=createHttpChatGateway({requestApi:async(url,options)=>{
    path=url;body=JSON.parse(String(options?.body));return data({...snapshot,preference_version:4,academic_profile:profile});
  },unwrap:value=>(value as {data:unknown}).data});
  const saved=await gateway.saveProfile!(3,profile);
  assert.equal(path,CHAT_BASE+'/preferences/profile');
  assert.deepEqual(body,{preference_version:3,academic_profile:profile});
  assert.deepEqual(saved.academic_profile,profile);
  assert.throws(()=>parsePreferences({...snapshot,academic_profile:{year:'4'}}),/학적 정보/);
  assert.throws(()=>parsePreferences({...snapshot,academic_profile:{previous_term_gpa:4.5,gpa_scale:4.0}}),/학적 정보/);
});

test('restores only a verified pending proposal from authenticated Backend',async()=>{
  const gateway=createHttpChatGateway({requestApi:async()=>data({proposal_id:'proposal-1',base_preference_version:3,operations:proposal.proposed_changes}),unwrap:b=>(b as {data:unknown}).data});
  const pending=await gateway.getPending!('proposal-1');
  assert.equal(pending?.proposal_id,'proposal-1');
  assert.equal(pending?.proposed_changes.length,1);
  await assert.rejects(gateway.getPending!('other-proposal'),/응답 형식/);
  const missing=createHttpChatGateway({requestApi:async()=>new Response(null,{status:404}),unwrap:b=>b});
  assert.equal(await missing.getPending!('missing'),null);
});
test('daily call, cost, and transient limits have distinct guidance',async()=>{
  for(const [reason,pattern] of [['user_daily_call_limit',/본인의 AI 이용 횟수/],['user_daily_cost_limit',/본인의 AI 이용 예산/],['daily_call_limit',/이용 횟수/],['daily_cost_limit',/이용 예산/],['core_capacity_limit',/잠시 후/]] as const){
    const gateway=createHttpChatGateway({requestApi:async()=>new Response(null,{status:429,headers:{'X-HaksaPick-Limit-Reason':reason}}),unwrap:b=>b});
    await assert.rejects(gateway.send('테스트',[]),pattern);
  }
});
