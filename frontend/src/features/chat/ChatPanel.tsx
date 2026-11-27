import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { ArrowRight, Check, CheckCircle2, CircleHelp, Info, LoaderCircle, MessageSquareText, Pencil, RotateCcw, Send, ShieldCheck, Sparkles, X } from './icons.tsx';
import { AcademicProfileForm } from './AcademicProfileForm.tsx';
import type { ChangeOperation, ChatGateway, ChatResponse, ChatTurn, ConfirmedSnapshot, SearchResult } from './chatApi.ts';
import { CobaltSprite, ComposerLight } from './ChatMotion.tsx';
import { attachBoundaryWheel } from './scrollBoundary.ts';
import { shouldResurfacePendingProposal } from './proposalPresentation.ts';

export interface ChatPanelProps {
  gateway: ChatGateway;
  mode?: 'live' | 'preview' | 'local' | 'local-claude';
}
type ProposalStatus = 'pending' | 'approved' | 'cancelled' | 'superseded' | 'verification-needed';
type Entry = {
  id: number; role: 'user' | 'assistant'; text: string;
  answer?: ChatResponse; proposalStatus?: ProposalStatus; proposalDisplayAt?: number;
};
const PROMPTS = [
  'AI 인턴이랑 현장실습 공지를 받고 싶어', '최근 장학금 공지 찾아줘', '현장실습 모집 공지를 관심 조건에 추가해줘',
];
function strengthLabel(condition: { polarity: 'include' | 'exclude'; strength: 'preferred' | 'required' }): string {
  if (condition.polarity === 'include') return condition.strength === 'required' ? '꼭 알려주기' : '우선 추천';
  return condition.strength === 'required' ? '추천 제외' : '가급적 제외';
}
function describeChange(change: ChangeOperation, current: ConfirmedSnapshot | null): string {
  if (change.operation === 'add') return '조건 추가';
  if (change.operation === 'update') return '조건 수정';
  const existing = current?.conditions.find(c => c.condition_id === change.target_condition_id);
  return existing ? '조건 삭제 · ' + existing.text : '조건 삭제 · ' + change.target_condition_id;
}
export function ChangeCard({ answer, status, busy, snapshot, onApprove, onCancel, onEdit }: {
  answer: ChatResponse; status: ProposalStatus; busy: boolean; snapshot: ConfirmedSnapshot | null;
  onApprove: (id: string) => void; onCancel: (id: string) => void; onEdit: () => void;
}) {
  const proposalId = answer.proposal_id!;
  return (
    <section className="hpc-proposal" aria-label="관심 조건 변경안">
      <div className="hpc-proposal-head">
        <span className="hpc-proposal-title"><ShieldCheck size={17} aria-hidden="true"/> 조건 변경안</span>
        <span className="hpc-proposal-status">
          {status === 'pending' ? '검토 대기' : status === 'approved' ? '승인 확인' : status === 'cancelled' ? '취소됨' : status === 'superseded' ? '새 변경안으로 교체됨' : '서버 재확인 필요'}
        </span>
      </div>
      <p className="hpc-proposal-explainer">
        {status === 'pending' ? '아직 확정된 설정에 반영되지 않은 제안입니다.'
          : status === 'approved' ? '승인한 변경안입니다.'
          : status === 'cancelled' ? '취소한 변경안입니다.'
          : status === 'superseded' ? '새로운 변경안으로 교체되어 더 이상 승인할 수 없습니다.' : '승인 후 서버 상태를 확인하지 못한 변경안입니다.'}
      </p>
      <ul className="hpc-proposal-rows">
        {answer.proposed_changes.map((change, index) => (
          <li key={proposalId + '-' + index}>
            <span className={'hpc-change-tag hpc-change-' + change.operation}>{describeChange(change, snapshot)}</span>
            {change.condition ? (
              <div className="hpc-proposal-detail">
                <strong>{change.condition.text}</strong>
                <span>{change.condition.polarity === 'include' ? '포함' : '제외'} · {strengthLabel(change.condition)} · {change.condition.scope}</span>
              </div>
            ) : <span className="hpc-proposal-detail">확정 조건에서 제외 요청</span>}
          </li>
        ))}
      </ul>
      {status === 'pending' ? (
        <div className="hpc-proposal-actions">
          <button type="button" className="hpc-btn hpc-btn-primary" disabled={busy} onClick={() => onApprove(proposalId)}><Check size={15} aria-hidden="true"/> {answer.search_result ? '앞으로도 받아보기' : '승인하고 적용'}</button>
          <button type="button" className="hpc-btn" disabled={busy} onClick={onEdit}><Pencil size={14} aria-hidden="true"/> 수정 요청</button>
          <button type="button" className="hpc-btn hpc-btn-subtle" disabled={busy} onClick={() => onCancel(proposalId)}><X size={15} aria-hidden="true"/> {answer.search_result ? '이번에만 보기' : '취소'}</button>
        </div>
      ) : <p className="hpc-proposal-ended">
        {status === 'approved' ? '서버에서 확정 조건을 다시 조회해 반영했습니다.'
          : status === 'cancelled' ? '변경안을 취소했으며 확정 조건에는 반영하지 않았습니다.'
          : status === 'superseded' ? '가장 최근 변경안을 확인해 주세요.' : '승인 요청 결과를 확인하려면 최신 조건을 다시 조회하세요.'}
      </p>}
    </section>
  );
}

/** Plain text source excerpts only; no model-generated HTML or unverified eligibility badges. */
export function SearchCards({result,busy,onDetails}: {result:SearchResult;busy:boolean;onDetails:(id:string)=>void}) {
  if(result.status!=='found') return null;
  return <section className="hpc-search-results" aria-label="공지 검색 결과">
    <div className="hpc-search-heading"><strong>{result.synthetic?'가상 공지 · ':''}{result.kind==='current'?'맞춤 공지':result.kind==='history'?'과거 추천':result.kind==='reason'?'추천 판단 기록':'찾은 공지'} {result.items.length}건</strong><span>{result.limited ? '일부 검색 결과' : '검색 범위 내 결과'}</span></div>
    {result.items.map(item => <article className="hpc-source-card" key={item.notice_id}>
      <div className="hpc-source-meta">{item.site_name || item.site_id} · 게시일 {item.posted_at}</div>
      {result.synthetic ? <strong className="hpc-source-title">{item.title}</strong> : <a className="hpc-source-title" href={item.source_url} target="_blank" rel="noopener noreferrer">{item.title}</a>}
      <p className="hpc-source-excerpt">{item.excerpt}</p>
      <div className="hpc-source-actions">
        {result.synthetic ? <span>가상 원문 · 실제 링크 없음</span> : <a href={item.source_url} target="_blank" rel="noopener noreferrer">공지 원문 <ArrowRight size={14}/></a>}
        <button type="button" disabled={busy} onClick={()=>onDetails(item.notice_id)}>이 공지 자세히 보기</button>
      </div>
      {!result.synthetic && !!item.alternate_sources?.length && <div className="hpc-source-meta">
        유사 게시 공지: {item.alternate_sources.map((source,i)=><span key={source.source_url+i}>{i>0?' · ':''}<a href={source.source_url} target="_blank" rel="noopener noreferrer">{source.site_name}</a></span>)}
      </div>}
    </article>)}
    <p className="hpc-search-note">{['current','history','reason'].includes(result.kind??'') ? '저장된 추천 판단입니다. 신청 가능 여부는 최신 원문을 확인해 주세요.' : '수집된 공지의 원문 일부입니다. 모집 중 여부와 지원 자격은 원문을 확인해 주세요.'}</p>
  </section>;
}
export function ChatPanel({ gateway, mode = 'live' }: ChatPanelProps) {
  const [snapshot, setSnapshot] = useState<ConfirmedSnapshot | null>(null);
  const [loadError, setLoadError] = useState('');
  const [loading, setLoading] = useState(true);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  // This is deliberately separate from approval/cancel busy states.
  const [waitingForReply, setWaitingForReply] = useState(false);
  const [error, setError] = useState('');
  const nextId = useRef(1);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const chatScroll = useRef<HTMLDivElement>(null);
  const requestAbort = useRef<AbortController | null>(null);
  const isPreview = mode === 'preview';

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setLoadError('');
    setSnapshot(null);
    setEntries([]);
    setDraft('');
    setError('');
    setBusy(false);
    setWaitingForReply(false);
    nextId.current = 1;
    gateway.getPreferences(controller.signal).then(value => {
      if (active) setSnapshot(value);
    }).catch(() => {
      if (active) setLoadError('확정 조건을 불러오지 못했습니다. 연결 상태를 확인해 주세요.');
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; controller.abort(); requestAbort.current?.abort(); };
  }, [gateway]);

  useEffect(() => {
    // Scroll the message viewport only. scrollIntoView also scrolls outer ancestors.
    const viewport = chatScroll.current;
    if (viewport && (entries.length || busy)) {
      viewport.scrollTo({ top: viewport.scrollHeight,
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
    }
  }, [entries, busy]);

  useEffect(() => {
    const viewport = chatScroll.current;
    if (viewport) return attachBoundaryWheel(viewport);
  }, []);

  async function refresh() {
    setLoading(true);
    setLoadError('');
    try { setSnapshot(await gateway.getPreferences()); }
    catch { setSnapshot(null); setLoadError('확정 조건을 다시 불러오지 못했습니다.'); }
    finally { setLoading(false); }
  }
  async function submit(message: string, explicitNoticeIds?: string[]) {
    const clean = message.trim();
    if (!clean || busy || !snapshot || (gateway.saveProfile && snapshot.academic_profile==null) || clean.length > 2000) return;
    const history: ChatTurn[] = entries.map(entry => {
      const sources=entry.answer?.search_result?.items.map(item=>`[공지 ID ${item.notice_id}] ${item.title}`).join('\n') ?? '';
      return {role:entry.role, content:(entry.text+(sources?'\n'+sources:'')).slice(0,2000)};
    }).slice(-12);
    const latestSearch=[...entries].reverse().find(entry=>entry.answer?.search_result)?.answer?.search_result;
    // Use this tab's visible pending card, not an arbitrary proposal from another session.
    const latestAssistant = [...entries].reverse().find(entry => entry.role === 'assistant');
    const activeProposal = [...entries].reverse().find(entry => entry.proposalStatus === 'pending'
      && entry.answer?.base_preference_version === snapshot.preference_version);
    const context = {
      active_proposal_id: activeProposal?.answer?.proposal_id,
      recent_notice_ids: explicitNoticeIds ?? latestSearch?.items.map(item=>item.notice_id),
      unresolved_question: latestAssistant?.answer?.decision === 'ask'
        ? latestAssistant.answer.clarification ?? undefined : undefined,
    };
    const controller = new AbortController();
    requestAbort.current = controller;
    setDraft('');
    setError('');
    setBusy(true);
    setWaitingForReply(true);
    const userId = nextId.current++;
    setEntries(prev => [...prev, { id: userId, role: 'user', text: clean }]);
    try {
      const answer = await gateway.send(clean, history, controller.signal, context);
      if (controller.signal.aborted) return;
      const assistantId = nextId.current++;
      setEntries(prev => [...prev.map(entry=>{
        if (answer.replaced_proposal_id && entry.answer?.proposal_id===answer.replaced_proposal_id)
          return {...entry,proposalStatus:'superseded' as const};
        // Retain the original card during unrelated search/detail/ordinary replies.
        if (entry.id===activeProposal?.id && entry.proposalStatus==='pending'
          && shouldResurfacePendingProposal(clean, answer, (entry.proposalDisplayAt ?? entry.id)===latestAssistant?.id))
          return {...entry,proposalDisplayAt:assistantId};
        return entry;
      }), {
        id: assistantId, role: 'assistant', text: answer.assistant_message, answer,
        ...(answer.decision === 'propose' ? { proposalStatus: 'pending' as const } : {}),
      }]);
    } catch (err) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : '채팅 요청에 실패했습니다.');
    } finally {
      if (!controller.signal.aborted) {
        setBusy(false);
        setWaitingForReply(false);
      }
      if (requestAbort.current === controller) requestAbort.current = null;
    }
  }
  async function act(proposalId: string, action: 'approve' | 'cancel') {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      if (action === 'cancel') {
        await gateway.cancel(proposalId);
        setEntries(prev => prev.map(entry =>
          entry.answer?.proposal_id === proposalId ? { ...entry, proposalStatus: 'cancelled' } : entry));
      } else {
        await gateway.approve(proposalId);
        setEntries(prev => prev.map(entry =>
          entry.answer?.proposal_id === proposalId ? { ...entry, proposalStatus: 'verification-needed' } : entry));
        try {
          const latest = await gateway.getPreferences();
          setSnapshot(latest);
          setLoadError('');
          setEntries(prev => prev.map(entry =>
            entry.answer?.proposal_id === proposalId ? { ...entry, proposalStatus: 'approved' } : entry));
        } catch {
          setLoadError('승인 요청은 처리됐지만 최신 확정 조건을 조회하지 못했습니다. 재조회해 주세요.');
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '요청을 완료하지 못했습니다.');
    } finally { setBusy(false); }
  }
  function editProposal() {
    setDraft('이 변경안을 다음과 같이 수정해줘: ');
    textarea.current?.focus();
  }
  function onSubmit(event: FormEvent) { event.preventDefault(); void submit(draft); }
  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
      event.preventDefault(); void submit(draft);
    }
  }
  const profileRequired=Boolean(gateway.saveProfile && snapshot && snapshot.academic_profile==null);
  const available = Boolean(snapshot) && !busy && !loading && !profileRequired;
  const pendingReview = snapshot && [...entries].reverse().find(entry => entry.proposalStatus==='pending'
    && entry.answer?.base_preference_version===snapshot.preference_version);
  const lastReply = [...entries].reverse().find(entry => entry.role==='assistant');
  function reviewPending() {
    if (!pendingReview || !lastReply || busy) return;
    setEntries(prev => prev.map(entry => entry.id===pendingReview.id && entry.proposalStatus==='pending'
      ? {...entry,proposalDisplayAt:lastReply.id} : entry));
  }

  return (
    <section className="hpc-root" aria-label="HaksaPick 채팅">
      <div className="hpc-heading">
        <div><span className="hpc-eyebrow">MY HAKSAPICK</span><h1>채팅</h1><p>관심 있는 학교 소식을 대화로 정리하고, 확인한 뒤 적용하세요.</p></div>
        <span className="hpc-heading-pill"><Sparkles size={14} aria-hidden="true"/> 관심 조건 맞춤 설정</span>
      </div>
      {(mode === 'local' || mode === 'local-claude') && <div className="hpc-preview-banner" role="status"><Info size={16} aria-hidden="true"/> <span>{mode === 'local-claude' ? '로컬 서버 연결 모드입니다. 실제 Claude Haiku API를 호출하며 비용이 발생합니다. 테스트 데이터만 입력하세요.' : '로컬 서버 연결 모드입니다. 실제 Backend와 테스트 DB를 사용하며 AI 응답은 개발용 Mock입니다. 실제 계정 정보는 입력하지 마세요.'}</span></div>}
      {isPreview && <div className="hpc-preview-banner" role="status"><Info size={16} aria-hidden="true"/> <span>UI 시연 모드입니다. 모든 조건과 대화는 임시 예시이며 실제 서버나 계정에 저장되지 않습니다.</span></div>}
      <div className="hpc-layout">
        <div className="hpc-chat-surface">
          <div className="hpc-chat-header">
            <div className="hpc-agent-logo"><MessageSquareText size={20} aria-hidden="true"/></div>
            <div className="hpc-agent-title"><strong>HaksaPick AI</strong><span>학사 소식을 위한 개인화 도우미</span></div>
            <span className="hpc-status"><span className="hpc-status-dot"/> {isPreview ? '시연 모드' : mode === 'local-claude' ? 'Claude 연결' : mode === 'local' ? '로컬 연결' : '공지 탐색 및 관심 설정'}</span>
          </div>
          <div ref={chatScroll} className="hpc-chat-scroll" role="log" aria-label="채팅 대화" aria-live="polite">
            <div className="hpc-intro">
              <div className="hpc-intro-icon hpc-intro-icon--orb"><CobaltSprite size="hero" shared /></div>
              <h2>어떤 학교 소식이 필요하세요?</h2>
              <p>필요한 공지를 찾아보거나 관심 있는 주제를 말씀해 주세요.
                <br className="hpc-desktop-break"/> 앞으로도 받고 싶은 소식은 확인 후 관심 조건으로 저장할 수 있어요.</p>
              <div className="hpc-prompt-list" aria-label="예시 질문">
                {PROMPTS.map(prompt =>
                  <button type="button" key={prompt} disabled={!available} onClick={() => void submit(prompt)}>
                    {prompt}<ArrowRight size={14} aria-hidden="true"/>
                  </button>)}
              </div>
            </div>
            {entries.map(entry => (
              <div className={'hpc-message-row hpc-message-' + entry.role} key={entry.id}>
                {entry.role === 'assistant' && <span className="hpc-mini-avatar" aria-hidden="true"><Sparkles size={13}/></span>}
                <div className="hpc-message-body">
                  <div className="hpc-bubble">{entry.role==='assistant' ? entry.text.replace(/\*\*([^*\n]+)\*\*/g,'$1') : entry.text}</div>
                  {entry.answer?.decision === 'ask' &&
                    <p className="hpc-message-hint"><CircleHelp size={15} aria-hidden="true"/> 추가 확인이 필요한 질문입니다. 아직 어떤 조건도 바꾸지 않았어요.</p>}
                  {entry.answer?.search_result && <SearchCards result={entry.answer.search_result} busy={busy}
                    onDetails={id=>void submit('공지 ID '+id+'의 원문을 자세히 보여줘.',[id])}/>}
                  {entries.filter(proposal => proposal.answer?.decision==='propose' && proposal.proposalStatus
                    && (proposal.proposalDisplayAt ?? proposal.id)===entry.id).map(proposal =>
                    <ChangeCard key={proposal.answer!.proposal_id} answer={proposal.answer!} status={proposal.proposalStatus!} snapshot={snapshot} busy={busy}
                      onApprove={id => void act(id, 'approve')} onCancel={id => void act(id, 'cancel')} onEdit={editProposal}/>)}
                </div>
              </div>
            ))}
            {waitingForReply ? (
              <div className="hpc-thinking hpc-thinking-with-orb" role="status" aria-live="polite">
                <CobaltSprite size="thinking" thinking />
                <span>HaksaPick이 답변을 정리하고 있어요…</span>
              </div>
            ) : busy && (
              <div className="hpc-thinking" role="status"><LoaderCircle size={15} className="hpc-spin" aria-hidden="true"/> 변경 요청을 처리하고 있어요…</div>
            )}
          </div>
          <div className="hpc-composer-wrap">
            {error && <div className="hpc-error" role="alert">{error}</div>}
            {pendingReview && <div className="hpc-pending-strip" aria-label="검토 대기 중인 관심 조건">
              <ShieldCheck size={18} aria-hidden="true"/>
              <div className="hpc-pending-copy"><strong>관심 조건 변경안 1건</strong><small>아직 저장되지 않았어요.</small></div>
              <button type="button" className="hpc-btn hpc-review-pending" disabled={!available}
                onClick={reviewPending}>변경안 확인 <ArrowRight size={14} aria-hidden="true"/></button>
            </div>}
            <ComposerLight active={waitingForReply}>
            <form className="hpc-composer" onSubmit={onSubmit} aria-busy={waitingForReply}>
              <label className="hpc-sr-only" htmlFor="hpc-message-input">채팅 메시지</label>
              <textarea id="hpc-message-input" ref={textarea} value={draft} rows={2} maxLength={2000}
                disabled={!snapshot || loading || busy || profileRequired} onChange={e => setDraft(e.target.value)} onKeyDown={onKeyDown}
                placeholder={loading ? '조건을 확인하는 중입니다…' : !snapshot ? '연결을 확인해 주세요' : '관심 조건 설정 또는 공지 조회 요청을 입력하세요…'}/>
              <button type="submit" aria-label="메시지 전송" title="메시지 전송" disabled={!available || !draft.trim()}><Send size={18} aria-hidden="true"/></button>
            </form>
            </ComposerLight>
            <p className="hpc-composer-note">
              <span><ShieldCheck size={13} aria-hidden="true"/> 명시적으로 승인한 조건만 적용됩니다.</span>
              <span>Enter 전송 · Shift+Enter 줄바꿈</span>
            </p>
          </div>
        </div>
        <aside className="hpc-aside" aria-label="확정 관심 조건">
          {snapshot && gateway.saveProfile && <AcademicProfileForm key={snapshot.preference_version} profile={snapshot.academic_profile??null}
            disabled={busy || loading} save={async profile=>{
              const controller=new AbortController();
              requestAbort.current=controller;
              setBusy(true);
              try { const saved=await gateway.saveProfile!(snapshot.preference_version,profile,controller.signal);
                if(!controller.signal.aborted) {
                  setSnapshot(saved);
                  if(saved.preference_version!==snapshot.preference_version)
                    setEntries(prev=>prev.map(entry=>entry.proposalStatus==='pending'?{...entry,proposalStatus:'superseded'}:entry));
                }
              } finally { if(!controller.signal.aborted) setBusy(false); }
            }}/>}
          <div className="hpc-side-card">
            <div className="hpc-side-head">
              <span className="hpc-side-icon"><CheckCircle2 size={18} aria-hidden="true"/></span>
              <span><strong>내 관심 조건</strong><small>확정된 설정만 표시합니다</small></span>
            </div>
            {loading ? <p className="hpc-side-placeholder">조건을 불러오는 중…</p> : snapshot ? <>
              <div className="hpc-count-line"><strong>{snapshot.conditions.length}<span>개</span></strong><span>설정 버전 {snapshot.preference_version}</span></div>
              {snapshot.conditions.length ?
                <ul className="hpc-confirmed-list">
                  {snapshot.conditions.map(c =>
                    <li key={c.condition_id}>
                      <span className={'hpc-chip hpc-chip-' + c.polarity}>{c.polarity === 'include' ? '포함' : '제외'}</span>
                      <div><strong>{c.text}</strong><small>{strengthLabel(c)} · {c.scope}</small></div>
                    </li>)}
                </ul> : <div className="hpc-zero-state">
                  <MessageSquareText size={22} aria-hidden="true"/>
                  <strong>아직 확정된 조건이 없어요</strong>
                  <p>대화에서 원하는 소식을 정리하고 변경안을 승인하면 이곳에서 확인할 수 있어요.</p>
                </div>}
            </> : <div className="hpc-side-failure" role="alert">
              <p>{loadError || '확정 조건을 확인할 수 없습니다.'}</p>
              <button type="button" className="hpc-btn" onClick={() => void refresh()}><RotateCcw size={14} aria-hidden="true"/> 다시 조회</button>
            </div>}
            {snapshot && loadError && <div className="hpc-side-failure" role="alert">
              <p>{loadError}</p>
              <button type="button" className="hpc-btn" onClick={() => void refresh()}><RotateCcw size={14} aria-hidden="true"/> 다시 조회</button>
            </div>}
          </div>
          <div className="hpc-side-tip">
            <div><Info size={16} aria-hidden="true"/><strong>알아두세요</strong></div>
            <p>채팅에서 “응”, “좋아”라고 답해도 조건이 자동 저장되지 않습니다. 변경안을 확인하고 <b>승인하고 적용</b>을 눌러야 합니다.</p>
          </div>
        </aside>
      </div>
    </section>
  );
}
