import test from 'node:test';
import assert from 'node:assert/strict';
import { createChatService, parseChatReply, CHAT_API_URL } from './chatService.ts';

const valid = {
  decision: 'propose',
  assistant_message: '이렇게 설정할까요?',
  proposed_changes: [{
    operation: 'add',
    condition: { scope: 'notices', polarity: 'include', text: '현장실습' },
  }],
};

test('조건 변경은 확정 저장이 아니라 제안만 표시한다', () => {
  const result = parseChatReply(valid);
  assert.equal(result.decision, 'propose');
  assert.equal(result.proposed_changes.length, 1);
});

test('변경안 없는 propose, 잘못된 대상, 모호한 ask 응답을 거부한다', () => {
  assert.throws(() => parseChatReply({ ...valid, proposed_changes: [] }), /비어/);
  assert.throws(() => parseChatReply({ ...valid, proposed_changes: [
    { operation: 'remove', target_condition_id: null },
  ] }), /형식/);
  assert.throws(() => parseChatReply({
    decision: 'ask', assistant_message: '어떤 조건?', proposed_changes: [],
  }), /질문/);
});

test('일반 대화는 변경안을 포함할 수 없다', () => {
  assert.throws(() => parseChatReply({ ...valid, decision: 'no_change' }), /예상치 못한/);
  assert.equal(parseChatReply({
    decision: 'no_change', assistant_message: '안녕하세요!', proposed_changes: [],
  }).proposed_changes.length, 0);
});

test('Backend 경유로 메시지를 보내고 서버 응답만 표시한다', async () => {
  let requestedUrl;
  let options;
  const service = createChatService({
    requestApi: async (url, init) => {
      requestedUrl = url; options = init;
      return new Response(JSON.stringify({ data: valid }), {
        status: 200, headers: { 'Content-Type': 'application/json' },
      });
    },
  });
  const result = await service.send('현장실습 알려줘', [{ role: 'user', content: '안녕' }]);
  assert.equal(requestedUrl, CHAT_API_URL);
  assert.equal(options.method, 'POST');
  assert.equal(JSON.parse(options.body).recent_history.length, 1);
  assert.equal(JSON.parse(options.body).message, '현장실습 알려줘');
  assert.equal(result.assistant_message, '이렇게 설정할까요?');
});

test('미구현된 채팅 API는 가짜 성공 응답을 만들지 않는다', async () => {
  const service = createChatService({
    requestApi: async () => new Response('not found', { status: 404 }),
  });
  await assert.rejects(service.send('안녕', []), /아직 연결되지/);
});

test('API 에러 응답은 저장 성공으로 표시하지 않는다', async () => {
  const service = createChatService({
    requestApi: async () => new Response(JSON.stringify({ payload: { code: 'FAILED', message: '거부됨' } }), {
      status: 503,
      headers: { 'Content-Type': 'application/json' },
    }),
  });
  await assert.rejects(service.send('취업 공지', []), /FAILED/);
});
