import type { ChatResponse } from './chatApi.ts';

// Presentation only: moving a card never creates, approves or cancels a proposal.
// Read-only searches and clarification replies cannot pull an old card forward.
export function shouldResurfacePendingProposal(message: string,
  answer: Pick<ChatResponse, 'decision' | 'assistant_message' | 'search_result'>,
  pendingOnPreviousReply: boolean): boolean {
  if (answer.decision !== 'no_change' || answer.search_result) return false;
  const text = message.normalize('NFKC').trim().replace(/[.!?。！？~…]+$/u, '').trim().replace(/\s+/gu, '');
  // Explicit review/apply/cancel intent; a generic acknowledgement after
  // unrelated search should not reopen the old proposal.
  if (/^(?:앞으로도(?:이런공지를)?(?:받고싶어(?:요)?|받아보고싶어(?:요)?|받아볼래(?:요)?)|(?:기존|이전)?(?:조건)?변경안(?:을)?(?:보여줘|보여주세요|다시보여줘|확인할래|확인해줘|승인해줘|취소해줘)|승인(?:해줘|해주세요)?|확정(?:해줘|해주세요)?|취소(?:해줘|해주세요)?)$/u.test(text)) return true;
  if (answer.assistant_message === '같은 변경안이 검토 중이에요. 기존 변경안의 승인 또는 취소 버튼을 눌러 주세요.') return true;
  // A short acknowledgement can reopen controls only in the immediate
  // context of the existing card, not after subsequent notice exploration.
  return pendingOnPreviousReply && [
    '기존 변경안을 반영하려면 승인하고 적용(검색 제안은 앞으로도 받아보기) 버튼을 눌러 주세요.',
    '기존 변경안을 취소하려면 취소(검색 제안은 이번에만 보기) 버튼을 눌러 주세요.',
    '기존 변경안의 승인 또는 취소 버튼을 눌러 주세요.',
  ].includes(answer.assistant_message);
}
