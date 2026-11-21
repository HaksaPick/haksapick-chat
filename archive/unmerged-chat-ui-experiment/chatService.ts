import { developmentResponseAdapter, readResponse } from './responseAdapter.ts';
import type { RequestApi, ResponseAdapter } from './types.ts';

/** FE -> Spring Backend only. The route is provisional until B/C integration agrees. */
export const CHAT_API_URL = '/api/tools/haksapick/chat';

export interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
}

export interface ChatChange {
  operation: 'add' | 'update' | 'remove';
  target_condition_id?: string | null;
  condition?: {
    scope: string;
    polarity: 'include' | 'exclude';
    strength?: 'preferred' | 'required';
    text: string;
  } | null;
}

export interface ChatReply {
  decision: 'ask' | 'propose' | 'no_change';
  assistant_message: string;
  proposed_changes: ChatChange[];
  clarification?: string | null;
}

export interface ChatService {
  send(message: string, recentHistory: ChatTurn[], signal?: AbortSignal): Promise<ChatReply>;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

export function parseChatReply(value: unknown): ChatReply {
  if (!isObject(value)) throw Error('채팅 응답이 올바르지 않아요.');
  const { decision, assistant_message: message, proposed_changes: changes, clarification } = value;
  if (decision !== 'ask' && decision !== 'propose' && decision !== 'no_change') {
    throw Error('알 수 없는 채팅 응답입니다.');
  }
  if (typeof message !== 'string' || !message.trim()) throw Error('답변 내용이 비어 있어요.');
  if (!Array.isArray(changes) || changes.length > 8 || !changes.every(change => {
    if (!isObject(change)) return false;
    if (!['add', 'update', 'remove'].includes(String(change.operation))) return false;
    if (change.operation === 'add' && change.target_condition_id != null) return false;
    if (change.operation !== 'add' &&
      (typeof change.target_condition_id !== 'string' || !change.target_condition_id.trim())) return false;
    if (change.operation === 'remove') return change.condition == null;
    return isObject(change.condition)
      && typeof change.condition.text === 'string'
      && !!change.condition.text.trim()
      && (change.condition.polarity === 'include' || change.condition.polarity === 'exclude');
  })) throw Error('조건 변경안 형식이 올바르지 않아요.');
  if (decision === 'propose' && changes.length === 0) throw Error('변경안이 비어 있어요.');
  if (decision !== 'propose' && changes.length !== 0) throw Error('예상치 못한 변경안이 포함돼 있어요.');
  if (decision === 'ask' && (typeof clarification !== 'string' || !clarification.trim())) {
    throw Error('확인 질문이 비어 있어요.');
  }
  if (decision !== 'ask' && clarification != null) throw Error('예상치 못한 확인 질문이 포함돼 있어요.');
  return {
    decision,
    assistant_message: message,
    proposed_changes: changes as ChatChange[],
    clarification: typeof clarification === 'string' ? clarification : null,
  };
}

export function createChatService({
  requestApi,
  responseAdapter = developmentResponseAdapter,
  chatApiUrl = CHAT_API_URL,
}: {
  requestApi: RequestApi;
  responseAdapter?: ResponseAdapter;
  chatApiUrl?: string;
}): ChatService {
  return {
    async send(message, recentHistory, signal) {
      if (!message.trim() || message.length > 2000) throw Error('메시지를 확인해 주세요.');
      const response = await requestApi(chatApiUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, recent_history: recentHistory.slice(-10) }),
        signal,
      });
      if (response.status === 404 || response.status === 501) {
        await response.body?.cancel();
        throw Error('채팅 API가 아직 연결되지 않았어요.');
      }
      const result = await readResponse(response, responseAdapter, '채팅 응답을 가져오지 못했어요.');
      return parseChatReply(result);
    },
  };
}
