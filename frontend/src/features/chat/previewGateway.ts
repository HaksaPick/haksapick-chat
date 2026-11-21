/** Explicitly local-only UI fixture. It never reaches a server, Core, or user DB. */
import type { ChatGateway, ChangeOperation, ChatResponse, Condition, ConfirmedSnapshot } from './chatApi.ts';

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
    async send(message): Promise<ChatResponse> {
      if (message.includes('고마워') || message.includes('안녕')) return {
        decision: 'no_change', assistant_message: '네, 필요한 학교 소식이 떠오르면 언제든 이야기해 주세요.',
        clarification: null, proposed_changes: [],
      };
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
      const proposalId = 'sample-proposal-' + (++serial);
      pending.set(proposalId, { version, changes });
      return {
        decision: 'propose', assistant_message: '말씀하신 내용을 정리했어요. 적용 전에 변경 사항을 확인해 주세요.',
        clarification: null, proposed_changes: changes,
        proposal_id: proposalId, base_preference_version: version,
      };
    },
    async approve(proposalId) {
      const item = pending.get(proposalId);
      if (!item || item.version !== version) throw Error('시연 변경안이 만료됐습니다. 다시 제안해 주세요.');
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
