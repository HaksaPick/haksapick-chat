/** Explicitly local-only UI fixture. It never reaches a server, Core, or user DB. */
import type { ChatGateway, ChangeOperation, ChatResponse, Condition, ConfirmedSnapshot } from './chatApi.ts';

const lookupUnavailable = '공지를 조회하려는 요청으로 이해했어요. 현재는 UI 시연 모드라 실제 공지 데이터를 가져올 수 없어요. 관심 조건은 변경하지 않았어요.';
const duplicateGuidance = '이미 같은 관심 조건이 있거나 변경안 안에 중복 조건이 있어요. 기존 조건은 유지됩니다.';
const conditionKey = (c: Omit<Condition, 'condition_id'>) =>
  JSON.stringify([c.scope, c.polarity, c.strength, c.text.normalize('NFKC').trim().toLowerCase().replace(/\s+/gu, ' ')]);

function introducesDuplicate(conditions: Condition[], changes: ChangeOperation[]): boolean {
  const before = new Map<string, number>();
  for (const c of conditions) before.set(conditionKey(c), (before.get(conditionKey(c)) ?? 0) + 1);
  const after = new Map(before);
  for (const change of changes) {
    if (change.operation !== 'add') {
      const c = conditions.find(item => item.condition_id === change.target_condition_id);
      if (c) after.set(conditionKey(c), (after.get(conditionKey(c)) ?? 0) - 1);
    }
    if (change.operation !== 'remove') {
      const key = conditionKey(change.condition);
      after.set(key, (after.get(key) ?? 0) + 1);
    }
  }
  return [...after].some(([key, count]) => count > Math.max(1, before.get(key) ?? 0));
}

export function createPreviewGateway(): ChatGateway {
  let conditions: Condition[] = [];
  let version = 0;
  let serial = 0;
  const pending = new Map<string, { version: number; changes: ChangeOperation[] }>();
  const snapshot = (): ConfirmedSnapshot => ({
    preference_version: version, conditions: conditions.map(condition => ({ ...condition })),
  });
  return {
    async getPreferences() { return snapshot(); },
    async send(message, _history, _signal, context): Promise<ChatResponse> {
      const active = context?.active_proposal_id ? pending.get(context.active_proposal_id) : undefined;
      const short = message.normalize('NFKC').trim().toLowerCase().replace(/[.!?。！？~…]+$/u, '').trim();
      if (active?.version === version && !context?.unresolved_question &&
        ['응', '네', '예', '좋아', '좋아요', '맞아', '맞아요', '그래', '그래요', '알겠어', '알겠습니다',
          '확인', '확인했어', '동의해', '동의합니다', '승인', '승인해줘', '승인해 줘', '확정',
          '확정해줘', '확정해 줘', 'yes', 'ok', 'okay', 'ㅇㅇ',
          '아니', '아니요', '아니야', '싫어', '취소', '취소해줘', '취소해 줘', 'no', 'ㄴㄴ'].includes(short)) {
        return { decision: 'no_change', assistant_message: '기존 변경안의 승인 또는 취소 버튼을 눌러 주세요.',
          clarification: null, proposed_changes: [] };
      }
      if (message.includes('고마워') || message.includes('안녕')) return {
        decision: 'no_change', assistant_message: '네, 필요한 학교 소식이 떠오르면 언제든 이야기해 주세요.',
        clarification: null, proposed_changes: [],
      };
      if (!context?.unresolved_question &&
          !/추가|포함|제외|삭제|수정|변경|지워|빼줘|빼 줘|설정|조건|받고 싶|받고싶|앞으로|계속|알림|알려주면|알려 주면/u.test(short) &&
          /공지|정보|소식|목록|현장실습|장학금|인턴|취업/u.test(short) &&
          /(?:가져\s*와|찾아|검색해|조회해|보여\s*줘|알려\s*줘)(?:\s*주세요|\s*줘|\s*줘요|요|주세요)?$/u.test(short)) {
        return { decision: 'no_change', assistant_message: lookupUnavailable, clarification: null, proposed_changes: [] };
      }
      const changes: ChangeOperation[] = [];
      if (message.includes('현장실습')) changes.push({ operation: 'add', condition: { scope: 'notices', polarity: 'include', strength: 'preferred', text: '현장실습 모집' } });
      if (message.includes('국가장학금')) changes.push({ operation: 'add', condition: { scope: 'notices', polarity: 'exclude', strength: 'required', text: '국가장학금 신청' } });
      else if (message.includes('장학금')) changes.push({ operation: 'add', condition: { scope: 'notices', polarity: 'include', strength: 'preferred', text: '장학금 모집' } });
      if (message.includes('인턴') || message.includes('취업')) changes.push({ operation: 'add', condition: { scope: 'notices', polarity: 'include', strength: 'preferred', text: '취업·인턴십' } });
      if (message.includes('삭제') && conditions.length) {
        changes.length = 0;
        changes.push({ operation: 'remove', target_condition_id: conditions[0].condition_id });
      }
      if (!changes.length) return {
        decision: 'ask', assistant_message: '어떤 유형의 공지를 원하시나요? 관심 분야나 제외할 주제를 구체적으로 알려 주세요.',
        clarification: '관심 분야 또는 제외할 주제를 알려 주세요.', proposed_changes: [],
      };
      if (introducesDuplicate(conditions, changes)) return {
        decision: 'no_change', assistant_message: duplicateGuidance, clarification: null, proposed_changes: [],
      };
      const proposalId = 'sample-proposal-' + (++serial);
      const replaced=context?.active_proposal_id && active?.version===version ? context.active_proposal_id : undefined;
      if(replaced) pending.delete(replaced);
      pending.set(proposalId, { version, changes });
      return {
        decision: 'propose', assistant_message: '말씀하신 내용을 정리했어요. 적용 전에 변경 사항을 확인해 주세요.',
        clarification: null, proposed_changes: changes,
        proposal_id: proposalId, base_preference_version: version,
        ...(replaced ? {replaced_proposal_id:replaced} : {}),
      };
    },
    async approve(proposalId) {
      const item = pending.get(proposalId);
      if (!item || item.version !== version) throw Error('시연 변경안이 만료됐습니다. 다시 제안해 주세요.');
      if (introducesDuplicate(conditions, item.changes)) throw Error('중복 관심 조건은 적용할 수 없습니다.');
      for (const change of item.changes) {
        if (change.operation === 'add') conditions.push({ ...change.condition, condition_id: 'sample-' + (++serial) });
        if (change.operation === 'update') conditions = conditions.map(c => c.condition_id === change.target_condition_id ? { ...change.condition, condition_id: c.condition_id } : c);
        if (change.operation === 'remove') conditions = conditions.filter(c => c.condition_id !== change.target_condition_id);
      }
      version += 1;
      pending.delete(proposalId);
    },
    async cancel(proposalId) {
      if (!pending.has(proposalId)) throw Error('취소할 변경안을 찾지 못했습니다.');
      pending.delete(proposalId);
    },
  };
}
