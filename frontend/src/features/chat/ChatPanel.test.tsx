import test from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { ChatPanel, ChangeCard, SearchCards } from './ChatPanel.tsx';
import type { ChatGateway } from './chatApi.ts';
import { AcademicProfileForm } from './AcademicProfileForm.tsx';
import { createPreviewGateway } from './previewGateway.ts';
import { shouldResurfacePendingProposal } from './proposalPresentation.ts';
import { boundaryWheelDelta, canScrollInDirection } from './scrollBoundary.ts';

/* Rendered initial page has proper labels. Gateway tests exercise state transitions. */
test('has an accessible chat header, suggestions, explicit approval notice and mock disclaimer', () => {
  const html = renderToStaticMarkup(createElement(ChatPanel, {
    gateway: createPreviewGateway(), mode: 'preview',
  }));
  assert.match(html, /UI 시연 모드/);
  assert.match(html, /채팅/);
  assert.match(html, /승인/);
  assert.match(html, /현장실습 모집 공지를 관심 조건에 추가해줘/);
  assert.match(html, /저장한 조건만 표시해요/);
});
test('a proposed change alone never modifies confirmed preferences', async () => {
  const gateway = createPreviewGateway();
  const proposal = await gateway.send('현장실습 모집 조건을 추가해줘', []);
  assert.equal(proposal.decision, 'propose');
  assert.equal((await gateway.getPreferences()).conditions.length, 0);
  await gateway.approve(proposal.proposal_id!);
  const updated = await gateway.getPreferences();
  assert.equal(updated.conditions.length, 1);
  assert.equal(updated.preference_version, 1);
});
test('cancel has no confirmed-setting side effect', async () => {
  const gateway = createPreviewGateway();
  const proposal = await gateway.send('국가장학금 제외', []);
  await gateway.cancel(proposal.proposal_id!);
  assert.equal((await gateway.getPreferences()).conditions.length, 0);
});
test('old proposals cannot be applied against a new version', async () => {
  const gateway = createPreviewGateway();
  const oldProposal = await gateway.send('장학금 관련', []);
  const newProposal = await gateway.send('취업 관련', []);
  await gateway.approve(newProposal.proposal_id!);
  await assert.rejects(gateway.approve(oldProposal.proposal_id!), /만료/);
});
test('ordinary chat and short assent never auto-approve', async () => {
  const gateway = createPreviewGateway();
  assert.equal((await gateway.send('고마워', [])).decision, 'no_change');
  assert.equal((await gateway.send('좋아', [])).decision, 'ask');
  assert.equal((await gateway.getPreferences()).conditions.length, 0);
});

test('preview pending acknowledgement preserves the original proposal for explicit approval', async () => {
  const gateway = createPreviewGateway();
  const proposal = await gateway.send('현장실습 모집 조건을 추가해줘', []);
  const reply = await gateway.send('좋아.', [], undefined, { active_proposal_id: proposal.proposal_id });
  assert.equal(reply.decision, 'no_change');
  assert.equal((await gateway.getPreferences()).conditions.length, 0);
  await gateway.approve(proposal.proposal_id!);
  assert.equal((await gateway.getPreferences()).conditions.length, 1);
});

test('local HTTP mode labels the temporary database and Mock AI without claiming production connectivity', () => {
  const html=renderToStaticMarkup(createElement(ChatPanel,{gateway:createPreviewGateway(),mode:'local'}));
  assert.match(html,/로컬 서버 연결 모드/);
  assert.match(html,/테스트 DB/);
  assert.match(html,/개발용 Mock/);
  assert.doesNotMatch(html,/UI 시연 모드/);
});

test('change card explanation follows its actual approval, cancellation and verification status', async () => {
  const gateway = createPreviewGateway();
  const answer = await gateway.send('현장실습 모집 조건을 추가해줘', []);
  const snapshot = await gateway.getPreferences();
  const common = { answer, snapshot, busy: false, onApprove: () => {}, onCancel: () => {}, onEdit: () => {} };
  const cases = [
    ['pending', '아직 저장하지 않은 변경안이에요.'],
    ['approved', '변경안을 승인했어요.'],
    ['cancelled', '변경안을 취소했어요.'],
    ['verification-needed', '승인 결과를 아직 확인하지 못했어요.'],
  ] as const;
  for (const [status, expected] of cases) {
    const markup = renderToStaticMarkup(createElement(ChangeCard, { ...common, status }));
    assert.ok(markup.includes(expected), status);
    if (status !== 'pending') {
      assert.doesNotMatch(markup, /아직 확정된 설정에 반영되지 않은 제안입니다/);
      assert.doesNotMatch(markup, /승인하고 적용/);
    }
    if (status === 'verification-needed') {
      assert.doesNotMatch(markup, /서버에서 확정 조건을 다시 조회해 반영했습니다/);
    }
  }
});

test('notice lookup never changes preferences and confirms actual data is unavailable in preview', async () => {
  const gateway = createPreviewGateway();
  for (const message of ['정보 가져와줘', '현장실습 모집 공지를 알려줘', '현장실습 공지 찾아줘']) {
    const answer = await gateway.send(message, []);
    assert.equal(answer.decision, 'no_change');
    assert.match(answer.assistant_message, /실제 공지 데이터를 가져올 수 없어요/);
    assert.equal(answer.proposal_id, undefined);
  }
  const first = await gateway.send('현장실습 모집을 추가해줘', []);
  await gateway.approve(first.proposal_id!);
  for (const message of ['현장실습 모집 공지를 알려줘', '현장실습 모집을 추가해줘']) {
    const answer = await gateway.send(message, []);
    assert.equal(answer.decision, 'no_change');
    assert.equal(answer.proposal_id, undefined);
  }
  assert.equal((await gateway.getPreferences()).conditions.length, 1);
  assert.equal((await gateway.getPreferences()).preference_version, 1);
});

test('real notice cards render plain text and external source link',()=>{
  const html=renderToStaticMarkup(createElement(SearchCards,{busy:false,onDetails:()=>{},result:{status:'found',limited:true,items:[{notice_id:'12',title:'AI 인턴',site_id:'school',posted_at:'2026-11-26',source_url:'https://example.edu/12',excerpt:'<script>not HTML</script>'}]}}));
  assert.match(html,/https:\/\/example.edu\/12/);
  assert.match(html,/이 공지 자세히 보기/);
  assert.match(html,/&lt;script&gt;/);
  assert.doesNotMatch(html,/<script>/);
});
test('explicitly replaced preview proposal cannot be approved',async()=>{
  const gateway=createPreviewGateway();
  const old=await gateway.send('장학금 관련',[]);
  const next=await gateway.send('취업 관련',[],undefined,{active_proposal_id:old.proposal_id});
  assert.equal(next.replaced_proposal_id,old.proposal_id);
  await assert.rejects(gateway.approve(old.proposal_id!),/만료/);
  assert.equal((await gateway.getPreferences()).preference_version,0);
});

test('boundary wheel forwards only outward vertical movement', () => {
  const d = (y:number, top:number, max=771) => boundaryWheelDelta(0,y,0,20,400,top,max,false,false);
  assert.equal(d(80,40),0);
  assert.equal(d(180,771),180);
  assert.equal(d(-180,0),-180);
  assert.equal(d(-180,771),0);
  assert.equal(d(180,0),0);
  assert.equal(d(80,0,0),80);
  assert.equal(d(180,770.5),180);
});
test('boundary wheel respects delta units and ignores zoom or horizontal gestures', () => {
  assert.equal(boundaryWheelDelta(0,3,1,20,400,771,771,false,false),60);
  assert.equal(boundaryWheelDelta(0,-1,2,20,400,0,771,false,false),-400);
  assert.equal(boundaryWheelDelta(0,180,0,20,400,771,771,true,false),0);
  assert.equal(boundaryWheelDelta(0,180,0,20,400,771,771,false,true),0);
  assert.equal(boundaryWheelDelta(200,180,0,20,400,771,771,false,false),0);
  assert.equal(canScrollInDirection(0,0,180),false);
});

test('pending proposal stays in place for search, detail and unrelated conversation', () => {
  const reply = {decision:'no_change',assistant_message:'공지 원문을 확인했어요.'} as const;
  const search = {status:'found',limited:false,items:[]} as const;
  assert.equal(shouldResurfacePendingProposal('그중 대전만 보여줘', {...reply,search_result:{...search,items:[]}},true),false);
  assert.equal(shouldResurfacePendingProposal('공지 ID 900001의 원문을 자세히 보여줘.', {...reply,search_result:{...search,items:[]}},true),false);
  assert.equal(shouldResurfacePendingProposal('고마워',reply,true),false);
  assert.equal(shouldResurfacePendingProposal('앞으로도 이런 공지를 받고 싶어',{...reply,decision:'ask'},false),false);
});
test('explicit review or immediate acknowledgement reopens existing proposal only when relevant', () => {
  const reply = {decision:'no_change',assistant_message:'기존 변경안을 반영하려면 승인하고 적용(검색 제안은 앞으로도 받아보기) 버튼을 눌러 주세요.'} as const;
  assert.equal(shouldResurfacePendingProposal('앞으로도 이런 공지를 받고 싶어',reply,false),true);
  assert.equal(shouldResurfacePendingProposal('좋아',reply,true),true);
  assert.equal(shouldResurfacePendingProposal('좋아',reply,false),false);
  assert.equal(shouldResurfacePendingProposal('기존 변경안 다시 보여줘',reply,false),true);
  assert.equal(shouldResurfacePendingProposal('국가장학금 제외해줘',{...reply,decision:'propose'},true),false);
});

test('initial profile form offers optional facts and explicit skip; saved profile remains editable',()=>{
  const initial=renderToStaticMarkup(createElement(AcademicProfileForm,{profile:null,disabled:false,save:async()=>{}}));
  assert.match(initial,/기본 학적 정보/);
  assert.match(initial,/나중에 입력/);
  assert.match(initial,/학적 상태/);
  const existing=renderToStaticMarkup(createElement(AcademicProfileForm,{profile:{year:4},disabled:false,save:async()=>{}}));
  assert.match(existing,/4학년/);
  assert.match(existing,/<button type="submit"[^>]*>저장<\/button>/);
});

test('production chat renders explicit approval and no standalone header',()=>{
  const gateway:ChatGateway={
    getPreferences:async()=>({preference_version:0,conditions:[]}),
    send:async()=>({decision:'no_change',assistant_message:'안내',clarification:null,proposed_changes:[]}),
    approve:async()=>{},cancel:async()=>{},
  };
  const html=renderToStaticMarkup(createElement(ChatPanel,{gateway}));
  assert.match(html,/채팅/);
  assert.match(html,/승인한 조건만 저장/);
  assert.doesNotMatch(html,/시연 모드|개발용 Mock/);
});
test('profile is optional and can be edited',()=>{
  const html=renderToStaticMarkup(createElement(AcademicProfileForm,{profile:null,disabled:false,save:async()=>{},onDismiss:()=>{}}));
  assert.match(html,/나중에 입력/);
  assert.match(html,/학적 상태/);
});


test('approved deletion renders stored label, never internal UUID or scope',()=>{
  const id='hidden-condition-id';
  const html=renderToStaticMarkup(createElement(ChangeCard,{
    answer:{decision:'propose',assistant_message:'검토',clarification:null,proposal_id:'p',
      base_preference_version:1,proposed_changes:[{operation:'remove',target_condition_id:id}]},
    status:'approved',busy:false,snapshot:{preference_version:2,conditions:[]},targetLabels:{[id]:'성적 우수 장학금 신청 공지'},
    onApprove:()=>{},onCancel:()=>{},onEdit:()=>{},
  }));
  assert.match(html,/성적 우수 장학금 신청 공지/);
  assert.doesNotMatch(html,/hidden-condition-id|notices/);
});
