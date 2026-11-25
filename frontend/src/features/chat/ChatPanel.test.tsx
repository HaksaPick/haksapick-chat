import test from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { ChatPanel, ChangeCard } from './ChatPanel.tsx';
import { createPreviewGateway } from './previewGateway.ts';

/* Rendered initial page has proper labels. Gateway tests exercise state transitions. */
test('has an accessible chat header, suggestions, explicit approval notice and mock disclaimer', () => {
  const html = renderToStaticMarkup(createElement(ChatPanel, {
    gateway: createPreviewGateway(), mode: 'preview',
  }));
  assert.match(html, /UI 시연 모드/);
  assert.match(html, /채팅/);
  assert.match(html, /승인/);
  assert.match(html, /현장실습 모집 공지를 알려줘/);
  assert.match(html, /확정된 설정만 표시합니다/);
});
test('a proposed change alone never modifies confirmed preferences', async () => {
  const gateway = createPreviewGateway();
  const proposal = await gateway.send('현장실습 모집 알려줘', []);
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
  const proposal = await gateway.send('현장실습 모집 알려줘', []);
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
  const answer = await gateway.send('현장실습 모집 알려줘', []);
  const snapshot = await gateway.getPreferences();
  const common = { answer, snapshot, busy: false, onApprove: () => {}, onCancel: () => {}, onEdit: () => {} };
  const cases = [
    ['pending', '아직 확정된 설정에 반영되지 않은 제안입니다.'],
    ['approved', '승인한 변경안입니다.'],
    ['cancelled', '취소한 변경안입니다.'],
    ['verification-needed', '승인 후 서버 상태를 확인하지 못한 변경안입니다.'],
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
