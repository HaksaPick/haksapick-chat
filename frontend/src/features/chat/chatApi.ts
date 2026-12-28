/** B-owned provisional FE/Backend contract. Browser never directly invokes Core or Claude. */
export type RequestApi = (url: string, options?: RequestInit) => Promise<Response>;
export type ResponseUnwrapper = (body: unknown) => unknown;

export type Condition = {
  condition_id: string; scope: string; polarity: 'include' | 'exclude';
  strength: 'preferred' | 'required'; text: string;
};
export type ConditionDraft = Omit<Condition, 'condition_id'>;
export type ChangeOperation =
  | { operation: 'add'; target_condition_id?: null; condition: ConditionDraft }
  | { operation: 'update'; target_condition_id: string; condition: ConditionDraft }
  | { operation: 'remove'; target_condition_id: string; condition?: null };
export type AcademicProfile = {department?: string|null; year?: number|null; enrollment_status?: 'enrolled'|'on_leave'|'graduated'|'other'|null; completed_credits?: number|null; previous_term_gpa?: number|null; gpa_scale?: number|null};
export type ConfirmedSnapshot = { preference_version: number; conditions: Condition[]; academic_profile?: AcademicProfile|null };
export type ChatTurn = { role: 'user' | 'assistant'; content: string };
/** Optional UI context hints. Backend independently verifies proposal ownership, state and version. */
export type DialogueContext = { active_proposal_id?: string; unresolved_question?: string; recent_notice_ids?: string[] };
export type NoticeHit = {notice_id:string;title:string;site_id:string;posted_at:string;source_url:string;excerpt:string;site_name?:string|null;alternate_sources?:{site_name:string;source_url:string}[]};
export type SearchResult = {status:'found'|'empty'|'not_linked'|'no_sites'|'unavailable';items:NoticeHit[];limited:boolean;synthetic?:boolean;kind?:'search'|'refine'|'details'|'current'|'history'|'reason'};
export type ChatResponse = {
  decision: 'ask' | 'propose' | 'no_change';
  assistant_message: string;
  clarification: string | null;
  proposed_changes: ChangeOperation[];
  proposal_id?: string;
  base_preference_version?: number;
  search_result?: SearchResult;
  replaced_proposal_id?: string;
};
export interface ChatGateway {
  getPreferences(signal?: AbortSignal): Promise<ConfirmedSnapshot>;
  saveProfile?(version: number, profile: AcademicProfile, signal?: AbortSignal): Promise<ConfirmedSnapshot>;
  send(message: string, history: ChatTurn[], signal?: AbortSignal, context?: DialogueContext): Promise<ChatResponse>;
  getPending?(proposalId:string, signal?:AbortSignal):Promise<ChatResponse|null>;
  approve(proposalId: string, signal?: AbortSignal): Promise<void>;
  cancel(proposalId: string, signal?: AbortSignal): Promise<void>;
}
export const CHAT_BASE = '/api/tools/haksapick'; // provisional until B/C integration

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
function nonempty(value: unknown, max = 2000): value is string {
  return typeof value === 'string' && value.trim().length > 0 && value.length <= max;
}
function version(value: unknown): value is number {
  return Number.isSafeInteger(value) && typeof value === 'number' && value >= 0;
}
function conditionDraft(value: unknown): value is ConditionDraft {
  return record(value) && nonempty(value.text, 300) && nonempty(value.scope, 80)
    && (value.polarity === 'include' || value.polarity === 'exclude')
    && (value.strength === 'preferred' || value.strength === 'required');
}
function changeOperation(value: unknown): value is ChangeOperation {
  if (!record(value)) return false;
  if (value.operation === 'add') return value.target_condition_id == null && conditionDraft(value.condition);
  if (value.operation === 'update') return nonempty(value.target_condition_id, 128) && conditionDraft(value.condition);
  if (value.operation === 'remove') return nonempty(value.target_condition_id, 128) && value.condition == null;
  return false;
}
export function parsePreferences(value: unknown): ConfirmedSnapshot {
  if (!record(value) || !version(value.preference_version) || !record(value.confirmed_preferences)
    || !Array.isArray(value.confirmed_preferences.conditions) || value.confirmed_preferences.conditions.length > 100
    || !value.confirmed_preferences.conditions.every(c => record(c) && nonempty(c.condition_id, 128) && conditionDraft(c))) {
    throw Error('확정 조건 응답 형식이 올바르지 않습니다.');
  }
  return { preference_version: value.preference_version,
    conditions: value.confirmed_preferences.conditions as Condition[],
    ...('academic_profile' in value ? {academic_profile: parseProfile(value.academic_profile)} : {}) };
}
export function parseProfile(value: unknown): AcademicProfile|null {
  if (value===null) return null;
  if (!record(value)) throw Error('학적 정보 응답 형식이 올바르지 않습니다.');
  const allowed=['department','year','enrollment_status','completed_credits','previous_term_gpa','gpa_scale'];
  const number=(v:unknown,min:number,max:number,integer=false)=>v==null || typeof v==='number' && Number.isFinite(v) && v>=min && v<=max && (!integer || Number.isInteger(v));
  if(Object.keys(value).some(k=>!allowed.includes(k)) || (value.department!=null && !nonempty(value.department,120))
    || (value.enrollment_status!=null && !['enrolled','on_leave','graduated','other'].includes(String(value.enrollment_status)))
    || !number(value.year,1,10,true) || !number(value.completed_credits,0,500,true)
    || !number(value.previous_term_gpa,0,5) || !number(value.gpa_scale,0.000001,5)
    || (typeof value.previous_term_gpa==='number' && typeof value.gpa_scale==='number' && value.previous_term_gpa>value.gpa_scale))
    throw Error('학적 정보 응답 형식이 올바르지 않습니다.');
  return value as AcademicProfile;
}
function validNoticeId(id: unknown): id is string {
  return typeof id === 'string' && /^[0-9]{1,19}$/.test(id) && BigInt(id) > 0n && BigInt(id) <= 9223372036854775807n;
}
function safeSourceUrl(value: unknown): value is string {
  if (!nonempty(value, 2000)) return false;
  try {
    const url = new URL(value);
    return ['http:', 'https:'].includes(url.protocol) && Boolean(url.hostname) && !url.username && !url.password;
  } catch { return false; }
}
function noticeHit(value: unknown): value is NoticeHit {
  return record(value) && validNoticeId(value.notice_id) && nonempty(value.title,500)
    && nonempty(value.site_id,128) && typeof value.posted_at === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value.posted_at)
    && safeSourceUrl(value.source_url) && typeof value.excerpt === 'string' && value.excerpt.length <= 902
    && (value.site_name == null || nonempty(value.site_name,128))
    && (value.alternate_sources == null || (Array.isArray(value.alternate_sources) && value.alternate_sources.length <= 5
      && value.alternate_sources.every(s => record(s) && nonempty(s.site_name,128) && safeSourceUrl(s.source_url))));
}
function parseSearch(value: unknown): SearchResult | undefined {
  if (value == null) return undefined;
  if (!record(value) || !['found','empty','not_linked','no_sites','unavailable'].includes(String(value.status))
      || (value.kind != null && !['search','refine','details','current','history','reason'].includes(String(value.kind)))
      || (value.synthetic != null && typeof value.synthetic !== 'boolean')
      || typeof value.limited !== 'boolean' || !Array.isArray(value.items) || value.items.length > 5
      || !value.items.every(noticeHit) || (value.status === 'found') !== (value.items.length > 0)
      || new Set(value.items.map(i=>i.notice_id)).size !== value.items.length)
    throw Error('공지 검색 응답 형식이 올바르지 않습니다.');
  return { status: value.status as SearchResult['status'], items:value.items, limited:value.limited, ...(value.synthetic===true ? {synthetic:true} : {}), ...(value.kind ? {kind:value.kind as SearchResult['kind']} : {}) };
}
export function parseChatResponse(value: unknown): ChatResponse {
  if (!record(value) || !['ask', 'propose', 'no_change'].includes(String(value.decision))
    || !nonempty(value.assistant_message) || !Array.isArray(value.proposed_changes)
    || value.proposed_changes.length > 8 || !value.proposed_changes.every(changeOperation)) {
    throw Error('채팅 응답 형식이 올바르지 않습니다.');
  }
  const changes = value.proposed_changes as ChangeOperation[];
  if (value.decision === 'propose') {
    if (!changes.length || !nonempty(value.proposal_id, 128) || !version(value.base_preference_version)
      || value.clarification != null) throw Error('승인 가능한 변경안 ID 또는 기준 버전이 없습니다.');
  } else if (value.decision === 'ask') {
    if (changes.length || !nonempty(value.clarification, 500)) throw Error('추가 질문 응답이 올바르지 않습니다.');
  } else if (changes.length || value.clarification != null) {
    throw Error('일반 대화 응답에 잘못된 변경안이 포함됐습니다.');
  }
  const search = parseSearch(value.search_result);
  if (search && value.decision === 'ask') throw Error('추가 질문에 잘못된 검색 결과가 포함됐습니다.');
  if (value.replaced_proposal_id != null && (value.decision !== 'propose'
    || !nonempty(value.replaced_proposal_id,128) || value.replaced_proposal_id === value.proposal_id))
    throw Error('교체된 변경안 응답 형식이 올바르지 않습니다.');
  return {
    decision: value.decision as ChatResponse['decision'],
    ...(search ? {search_result:search} : {}),
    ...(typeof value.replaced_proposal_id === 'string' ? {replaced_proposal_id:value.replaced_proposal_id} : {}),
    assistant_message: value.assistant_message,
    clarification: typeof value.clarification === 'string' ? value.clarification : null,
    proposed_changes: changes,
    ...(value.decision === 'propose' ? {
      proposal_id: value.proposal_id as string, base_preference_version: value.base_preference_version as number,
    } : {}),
  };
}
/** Request must be supplied by the host auth session; unwrap must follow host CommonResponse. */
export function createHttpChatGateway({ requestApi, unwrap, basePath = CHAT_BASE }: {
  requestApi: RequestApi; unwrap: ResponseUnwrapper; basePath?: string;
}): ChatGateway {
  async function request(path: string, method: 'GET' | 'POST', data?: unknown, signal?: AbortSignal): Promise<unknown> {
    const response = await requestApi(basePath + path, {
      method, signal,
      ...(data === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
    });
    if (!response.ok) {
      await response.body?.cancel();
      if (response.status === 429) {
        const reason=response.headers.get('X-HaksaPick-Limit-Reason');
        if(reason==='user_daily_call_limit')throw Error('오늘 본인의 AI 이용 횟수를 모두 사용했어요. 내일 다시 이용할 수 있어요.');
        if(reason==='user_daily_cost_limit')throw Error('오늘 본인의 AI 이용 예산을 모두 사용했어요. 내일 다시 이용할 수 있어요.');
        if(reason==='daily_call_limit')throw Error('오늘의 AI 이용 횟수를 모두 사용했어요. 내일 다시 이용할 수 있어요.');
        if(reason==='daily_cost_limit'||reason==='local_session_budget')throw Error('오늘의 AI 이용 예산이 부족해요. 내일 다시 이용할 수 있어요.');
        throw Error('요청이 많아 처리하기 어려워요. 잠시 후 다시 시도해 주세요.');
      }
      if (response.status === 413) throw Error('대화가 너무 길어요. 요청을 줄이거나 새로고침해 주세요.');
      if (response.status === 409) throw Error('설정이 바뀌었어요. 최신 관심 조건을 다시 불러와 주세요.');
      if (response.status === 404 || response.status === 501) throw Error('채팅 기능이 아직 연결되지 않았어요.');
      throw Error('요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.');
    }
    const body: unknown = await response.json();
    return unwrap(body);
  }
  return {
    async getPreferences(signal) { return parsePreferences(await request('/preferences', 'GET', undefined, signal)); },
    async saveProfile(baseVersion, profile, signal) {
      if(!version(baseVersion) || parseProfile(profile)===null) throw Error('학적 정보를 확인해 주세요.');
      const saved=parsePreferences(await request('/preferences/profile','POST',{preference_version:baseVersion,academic_profile:profile},signal));
      if(saved.academic_profile==null) throw Error('학적 정보가 저장됐는지 확인하지 못했어요.');
      return saved;
    },
    async send(message, history, signal, context) {
      if (!nonempty(message)) throw Error('메시지를 1~2,000자 이내로 입력해 주세요.');
      const turns = history.slice(-12);
      if (!turns.every(t => ['user', 'assistant'].includes(t.role) && nonempty(t.content))) {
        throw Error('전달할 대화 기록이 올바르지 않습니다.');
      }
      if (context?.active_proposal_id !== undefined && !nonempty(context.active_proposal_id, 128)
        || context?.unresolved_question !== undefined && !nonempty(context.unresolved_question, 500)) {
        throw Error('대화 상태 정보가 올바르지 않습니다.');
      }
      const ids = context?.recent_notice_ids;
      if (ids && (ids.length > 8 || !ids.every(validNoticeId) || new Set(ids).size !== ids.length))
        throw Error('공지 검색 문맥이 올바르지 않습니다.');
      return parseChatResponse(await request('/chat', 'POST',
        { message, recent_history: turns,
          ...(context?.active_proposal_id ? { active_proposal_id: context.active_proposal_id } : {}),
          ...(context?.unresolved_question ? { unresolved_question: context.unresolved_question } : {}),
          ...(ids?.length ? {recent_notice_ids:ids} : {}) }, signal));
    },
    async getPending(proposalId,signal) {
      if(!nonempty(proposalId,128)) return null;
      const response=await requestApi(basePath+'/proposals/'+encodeURIComponent(proposalId),{method:'GET',signal});
      if(response.status===404 || response.status===410){await response.body?.cancel();return null;}
      if(!response.ok){await response.body?.cancel();throw Error('변경안을 확인하지 못했어요.');}
      const body=unwrap(await response.json());
      if(!record(body)||body.proposal_id!==proposalId)throw Error('변경안 응답 형식이 올바르지 않아요.');
      return parseChatResponse({decision:'propose',assistant_message:'검토 중인 변경안이에요. 확인 후 승인해 주세요.',
        proposed_changes:body.operations,proposal_id:body.proposal_id,base_preference_version:body.base_preference_version,clarification:null});
    },
    async approve(proposalId, signal) {
      if (!nonempty(proposalId, 128)) throw Error('승인할 변경안 ID가 올바르지 않습니다.');
      await request('/proposals/' + encodeURIComponent(proposalId) + '/approve', 'POST', undefined, signal);
    },
    async cancel(proposalId, signal) {
      if (!nonempty(proposalId, 128)) throw Error('취소할 변경안 ID가 올바르지 않습니다.');
      await request('/proposals/' + encodeURIComponent(proposalId) + '/cancel', 'POST', undefined, signal);
    },
  };
}
