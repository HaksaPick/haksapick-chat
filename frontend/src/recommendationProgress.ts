export type RecommendationState = 'idle' | 'queued' | 'processing' | 'retrying' | 'completed' | 'blocked' | 'failed';
export interface RecommendationProgress {
  state: RecommendationState;
  reason: string | null;
  processedCount: number;
  failedCount: number;
  preferenceVersion: number;
  updatedAt: string | null;
}
const states = new Set(['idle', 'queued', 'processing', 'retrying', 'completed', 'blocked', 'failed']);
export function parseRecommendationProgress(value: unknown): RecommendationProgress {
  const p = value as RecommendationProgress | null;
  if (!p || !states.has(p.state) || ![p.processedCount, p.failedCount, p.preferenceVersion].every(n => Number.isSafeInteger(n) && n >= 0)
    || p.failedCount > p.processedCount || (p.reason !== null && typeof p.reason !== 'string')
    || (p.updatedAt !== null && (typeof p.updatedAt !== 'string' || !Number.isFinite(Date.parse(p.updatedAt))))) {
    throw Error('추천 처리 상태를 확인하지 못했어요.');
  }
  return p;
}
export const recommendationActive = (p: RecommendationProgress | null) => !!p && ['queued', 'processing', 'retrying'].includes(p.state);

/** Observe only: no refresh POST or model execution. Stop on terminal state, failure or identity change. */
export function watchRecommendationProgress({ read, onUpdate, onResults, onError, delay = 3000, maxWait = 300000,
  schedule = setTimeout, unschedule = clearTimeout, now = Date.now }: {
  read: (signal: AbortSignal) => Promise<RecommendationProgress>;
  onUpdate: (value: RecommendationProgress) => void;
  onResults: () => Promise<unknown>;
  onError: (message: string) => void;
  delay?: number; maxWait?: number;
  schedule?: typeof setTimeout; unschedule?: typeof clearTimeout; now?: () => number;
}) {
  const controller = new AbortController();
  const started = now();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let previous: RecommendationProgress | undefined;
  async function tick() {
    try {
      const next = await read(controller.signal);
      if (controller.signal.aborted) return;
      onUpdate(next);
      const changed = !previous || previous.preferenceVersion !== next.preferenceVersion || previous.processedCount !== next.processedCount;
      const completed = next.state === 'completed' && previous?.state !== 'completed';
      previous = next;
      if ((changed && next.processedCount > 0) || completed) await onResults();
      if (controller.signal.aborted || !recommendationActive(next)) return;
      if (now() - started >= maxWait) { onError('처리 상태 확인이 오래 걸리고 있어요. 목록 새로고침으로 다시 확인해 주세요.'); return; }
      timer = schedule(() => { void tick(); }, delay);
    } catch {
      if (!controller.signal.aborted) onError('추천 처리 상태를 불러오지 못했어요. 목록 새로고침으로 다시 확인해 주세요.');
    }
  }
  void tick();
  return () => { controller.abort(); if (timer !== undefined) unschedule(timer); };
}

export function recommendationMessage(p: RecommendationProgress): { title: string; detail: string; animated: boolean } {
  const count = p.processedCount > 0 ? `현재 관심 조건으로 공지 ${p.processedCount}건을 확인했어요.` : '';
  if (p.state === 'queued') return { title: '추천 요청을 접수했어요', detail: `${count} 분석을 기다리고 있어요.`.trim(), animated: true };
  if (p.state === 'processing') return { title: '관심 조건에 맞는 공지를 확인하고 있어요', detail: count || '지원 대상과 마감일, 관심 분야를 비교하고 있어요.', animated: true };
  if (p.state === 'retrying') return { title: '일부 공지를 다시 확인할 예정이에요', detail: `${count} 잠시 후 자동으로 다시 시도해요.`.trim(), animated: false };
  if (p.state === 'completed') return { title: p.failedCount ? '일부 공지의 확인을 마쳤어요' : '공지 확인을 마쳤어요',
    detail: p.failedCount ? `${count} ${p.failedCount}건은 분석하지 못했어요.` : count || '이번 처리에서 새로 분석할 공지가 없어요.', animated: false };
  if (p.state === 'idle') return { title: '관심 조건에 맞는 공지를 찾아드릴게요', detail: p.reason === 'no_conditions' ? '먼저 채팅에서 관심 조건을 추가하고 승인해 주세요.' : '새 추천 요청을 누르면 공지를 확인해요.', animated: false };
  const reasons: Record<string, [string, string]> = {
    worker_scope_mismatch: ['추천 처리가 시작되지 않았어요', '현재 사용자가 시연 서버의 추천 처리 대상으로 설정되어 있지 않아요. 서버의 처리 대상을 확인해 주세요.'],
    worker_unavailable: ['추천 서비스가 준비되지 않았어요', '추천 처리 연결을 확인한 후 다시 시도해 주세요.'],
    launch_attempt_limit: ['이번 실행의 분석 한도에 도달했어요', `${count} 시연 실행 한도를 확인한 후 다시 진행해 주세요.`.trim()],
    daily_budget_exhausted: ['오늘의 추천 분석 한도에 도달했어요', '이미 확인한 결과는 유지돼요. 다음 날 다시 요청해 주세요.'],
    user_daily_call_limit: ['오늘 본인의 AI 이용 한도에 도달했어요', '이미 확인한 결과는 유지돼요. 내일 자동으로 이어서 확인해요.'],
    user_daily_cost_limit: ['오늘 본인의 AI 이용 한도에 도달했어요', '이미 확인한 결과는 유지돼요. 내일 자동으로 이어서 확인해요.'],
  };
  const [title, detail] = reasons[p.reason ?? ''] ?? ['공지 분석을 마치지 못했어요', `${count} 연결 상태를 확인하고 다시 요청해 주세요.`.trim()];
  return { title, detail, animated: false };
}
