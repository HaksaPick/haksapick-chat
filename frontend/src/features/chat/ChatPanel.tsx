import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type RefObject } from 'react';
import { ArrowRight, Check, CheckCircle2, CircleHelp, Info, LoaderCircle, MessageSquareText, Pencil, RotateCcw, Send, ShieldCheck, Sparkles, X } from './icons.tsx';
import { AcademicProfileForm } from './AcademicProfileForm.tsx';
import { academicProfileSummary, newerSnapshot } from './profileOnboardingState.ts';
import type { ChangeOperation, ChatGateway, ChatResponse, ChatTurn, ConfirmedSnapshot, SearchResult } from './chatApi.ts';
import { CobaltSprite, ComposerLight } from './ChatMotion.tsx';
import { attachBoundaryWheel } from './scrollBoundary.ts';
import { shouldResurfacePendingProposal } from './proposalPresentation.ts';
import { loadChatSession, saveChatSession, clearChatSession } from './chatSession.ts';

export interface ChatPanelProps {
  gateway: ChatGateway;
  /** Standalone B preview label; host identity is supplied through owner. */
  mode?: 'live' | 'preview' | 'local' | 'local-claude';
  headingRef?:RefObject<HTMLHeadingElement>;
  onSnapshot?:(value:ConfirmedSnapshot)=>void;
  externalSnapshot?:ConfirmedSnapshot|null;
  onEditProfile?:()=>void;
  onActivityChange?:(busy:boolean)=>void;
  profileOpen?:boolean;
  owner?:string;
  visible?:boolean;
}
type ProposalStatus = 'pending' | 'approved' | 'cancelled' | 'superseded' | 'verification-needed';
export type Entry = {
  id: number; role: 'user' | 'assistant'; text: string;
  answer?: ChatResponse; proposalStatus?: ProposalStatus; proposalDisplayAt?: number;
  targetLabels?:Record<string,string>; failed?:boolean;
};
const PROMPTS = [
  'AI 인턴이랑 현장실습 공지를 받고 싶어', '최근 장학금 공지 찾아줘', '현장실습 모집 공지를 관심 조건에 추가해줘',
];
function strengthLabel(condition: { polarity: 'include' | 'exclude'; strength: 'preferred' | 'required' }): string {
  if (condition.polarity === 'include') return condition.strength === 'required' ? '꼭 알려주기' : '우선 추천';
  return condition.strength === 'required' ? '추천 제외' : '가급적 제외';
}
function describeChange(change: ChangeOperation): string {
  if (change.operation === 'add') return '조건 추가';
  if (change.operation === 'update') return '조건 수정';
  return '조건 삭제';
}
export function ChangeCard({ answer, status, busy, snapshot, targetLabels, onApprove, onCancel, onEdit }: {
  answer: ChatResponse; status: ProposalStatus; busy: boolean; snapshot: ConfirmedSnapshot | null;
  targetLabels?:Record<string,string>;
  onApprove: (id: string) => void; onCancel: (id: string) => void; onEdit: () => void;
}) {
  const proposalId = answer.proposal_id!;
  return (
    <section className="hpc-proposal" aria-label="관심 조건 변경안">
      <div className="hpc-proposal-head">
        <span className="hpc-proposal-title"><ShieldCheck size={17} aria-hidden="true"/> 조건 변경안</span>
        <span className="hpc-proposal-status">
          {status === 'pending' ? '검토 대기' : status === 'approved' ? '승인 확인' : status === 'cancelled' ? '취소됨' : status === 'superseded' ? '변경안 교체됨' : '확인 필요'}
        </span>
      </div>
      <p className="hpc-proposal-explainer">
        {status === 'pending' ? '아직 저장하지 않은 변경안이에요.'
          : status === 'approved' ? '변경안을 승인했어요.'
          : status === 'cancelled' ? '변경안을 취소했어요.'
          : status === 'superseded' ? '새 변경안이 있어요. 이전 변경안은 적용할 수 없어요.' : '승인 결과를 아직 확인하지 못했어요.'}
      </p>
      <ul className="hpc-proposal-rows">
        {answer.proposed_changes.map((change, index) => (
          <li key={proposalId + '-' + index}>
            <span className={'hpc-change-tag hpc-change-' + change.operation}>{describeChange(change)}</span>
            {change.condition ? (
              <div className="hpc-proposal-detail">
                <strong>{change.condition.text}</strong>
                <span>{change.condition.polarity === 'include' ? '포함' : '제외'} · {strengthLabel(change.condition)}</span>
              </div>
            ) : <div className="hpc-proposal-detail"><strong>{targetLabels?.[change.target_condition_id] ?? snapshot?.conditions.find(c=>c.condition_id===change.target_condition_id)?.text ?? '선택한 관심 조건'}</strong><span>저장한 조건에서 삭제</span></div>}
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
        {status === 'approved' ? '저장된 관심 조건을 확인했어요.'
          : status === 'cancelled' ? '기존 관심 조건은 그대로 유지돼요.'
          : status === 'superseded' ? '새 변경안을 확인해 주세요.' : '저장 결과를 확인하려면 조건을 다시 불러와 주세요.'}
      </p>}
    </section>
  );
}

/** Plain text source excerpts only; no model-generated HTML or unverified eligibility badges. */
export function SearchCards({result,busy,onDetails}: {result:SearchResult;busy:boolean;onDetails:(id:string)=>void}) {
  if(result.status!=='found') return null;
  return <section className="hpc-search-results" aria-label="공지 검색 결과">
    <div className="hpc-search-heading"><strong>{result.synthetic?'가상 공지 · ':''}{result.kind==='current'?'맞춤 공지':result.kind==='history'?'과거 추천':result.kind==='reason'?'추천 판단 기록':'찾은 공지'} {result.items.length}건</strong><span>{result.limited ? '일부 검색 결과' : '검색 결과'}</span></div>
    {result.items.map(item => <article className="hpc-source-card" key={item.notice_id}>
      <div className="hpc-source-meta">{item.site_name || item.site_id} · 게시일 {item.posted_at}</div>
      {result.synthetic ? <strong className="hpc-source-title">{item.title}</strong> : <a className="hpc-source-title" href={item.source_url} target="_blank" rel="noopener noreferrer">{item.title}</a>}
      <p className="hpc-source-excerpt">{item.excerpt}</p>
      <div className="hpc-source-actions">
        {result.synthetic ? <span>테스트 공지 · 원문 링크 없음</span> : <a href={item.source_url} target="_blank" rel="noopener noreferrer">공지 원문 <ArrowRight size={14}/></a>}
        <button type="button" disabled={busy} onClick={()=>onDetails(item.notice_id)}>이 공지 자세히 보기</button>
      </div>
      {!result.synthetic && !!item.alternate_sources?.length && <div className="hpc-source-meta">
        비슷한 공지: {item.alternate_sources.map((source,i)=><span key={source.source_url+i}>{i>0?' · ':''}<a href={source.source_url} target="_blank" rel="noopener noreferrer">{source.site_name}</a></span>)}
      </div>}
    </article>)}
    <p className="hpc-search-note">{['current','history','reason'].includes(result.kind??'') ? '저장된 추천 결과예요. 신청할 수 있는지는 최신 원문을 확인해 주세요.' : '공지 원문의 일부를 보여드려요. 모집 여부와 지원 자격은 원문에서 확인해 주세요.'}</p>
  </section>;
}
export function ChatPanel({ gateway,mode='live',headingRef,onSnapshot,externalSnapshot,onEditProfile,onActivityChange,profileOpen=false,owner,visible=true }: ChatPanelProps) {
  const [snapshot, setSnapshot] = useState<ConfirmedSnapshot | null>(null);
  const snapshotCallback=useRef(onSnapshot);snapshotCallback.current=onSnapshot;
  const externalSnapshotRef=useRef(externalSnapshot);externalSnapshotRef.current=externalSnapshot;
  useEffect(()=>{if(snapshot)snapshotCallback.current?.(snapshot);},[snapshot]);
  const [loadError, setLoadError] = useState('');
  const [loading, setLoading] = useState(true);
  const [entries, setEntries] = useState<Entry[]>(()=>loadChatSession(owner));
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  // This is deliberately separate from approval/cancel busy states.
  const [waitingForReply, setWaitingForReply] = useState(false);
  const [error, setError] = useState('');
  const nextId = useRef(Math.max(0,...entries.map(e=>e.id))+1);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const chatScroll = useRef<HTMLDivElement>(null);
  const requestAbort = useRef<AbortController | null>(null);
  const sessionReady=useRef(false);
  useEffect(()=>{if(sessionReady.current)saveChatSession(owner,entries);},[entries,owner]);

  // 외부 학적 정보 패널과 채팅은 같은 설정 버전을 사용한다.
  useEffect(()=>{
    if(externalSnapshot) setSnapshot(previous=>newerSnapshot(previous,externalSnapshot));
  },[externalSnapshot]);
  useEffect(()=>{
    if(snapshot) setEntries(previous=>previous.map(entry=>entry.proposalStatus==='pending'
      && entry.answer?.base_preference_version!==snapshot.preference_version ? {...entry,proposalStatus:'superseded'}:entry));
  },[snapshot]);
  useEffect(()=>{onActivityChange?.(busy||loading);},[busy,loading,onActivityChange]);
  useEffect(()=>()=>onActivityChange?.(false),[onActivityChange]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setLoadError('');
    setSnapshot(externalSnapshotRef.current??null);
    sessionReady.current=false;
    const restored=loadChatSession(owner);
    setEntries(restored);
    setDraft('');
    setError('');
    setBusy(false);
    setWaitingForReply(false);
    nextId.current = Math.max(0,...restored.map(e=>e.id))+1;
    gateway.getPreferences(controller.signal).then(async value => {
      if (!active) return;
      setSnapshot(previous=>newerSnapshot(externalSnapshotRef.current?newerSnapshot(previous,externalSnapshotRef.current):previous,value));
      // Never trust a cached pending card as an active proposal without owner/version verification.
      const checked=await Promise.all(restored.map(async entry=>{
        if(entry.proposalStatus!=='pending'||!entry.answer?.proposal_id)return entry;
        if(entry.answer.base_preference_version!==value.preference_version||!gateway.getPending)
          return {...entry,proposalStatus:'superseded' as const};
        try{
          const pending=await gateway.getPending(entry.answer.proposal_id,controller.signal);
          return pending&&pending.base_preference_version===value.preference_version
            ? {...entry,answer:{...entry.answer,proposed_changes:pending.proposed_changes}}
            : {...entry,proposalStatus:'verification-needed' as const};
        }catch{return {...entry,proposalStatus:'verification-needed' as const};}
      }));
      if(active){sessionReady.current=true;setEntries(checked);saveChatSession(owner,checked);}
    }).catch(() => {
      if (active) {
        setEntries(restored.map(e=>e.proposalStatus==='pending'?{...e,proposalStatus:'verification-needed' as const}:e));
        setLoadError('관심 조건을 불러오지 못했어요. 연결을 확인하고 다시 시도해 주세요.');
      }
    }).finally(() => { if (active){sessionReady.current=true;setLoading(false);} });
    return () => { active = false; controller.abort(); requestAbort.current?.abort(); };
  }, [gateway,owner]);

  useEffect(() => {
    // Scroll the message viewport only. scrollIntoView also scrolls outer ancestors.
    const viewport = chatScroll.current;
    if (visible && viewport && (entries.length || busy)) {
      viewport.scrollTo({ top: viewport.scrollHeight,
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
    }
  }, [entries, busy, visible]);

  useEffect(() => {
    const viewport = chatScroll.current;
    if (viewport) return attachBoundaryWheel(viewport);
  }, []);

  async function refresh() {
    setLoading(true);
    setLoadError('');
    const controller=new AbortController();requestAbort.current=controller;
    try { const value=await gateway.getPreferences(controller.signal);if(!controller.signal.aborted)setSnapshot(previous=>newerSnapshot(previous,value)); }
    catch { if(!controller.signal.aborted){setSnapshot(null);setLoadError('관심 조건을 불러오지 못했어요.');} }
    finally { if(!controller.signal.aborted)setLoading(false);if(requestAbort.current===controller)requestAbort.current=null; }
  }
  async function submit(message: string, explicitNoticeIds?: string[]) {
    const clean = message.trim();
    if (!clean || busy || requestAbort.current || !snapshot || profileOpen || clean.length > 2000) return;
    const history: ChatTurn[] = entries.filter(entry=>!entry.failed).map(entry => {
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
    const retryEntry=entries.at(-1);
    const userId=retryEntry?.failed&&retryEntry.text===clean?retryEntry.id:nextId.current++;
    setEntries(prev => [...prev.filter(e=>e.id!==userId), { id: userId, role: 'user', text: clean,failed:true }]);
    try {
      const answer = await gateway.send(clean, history, controller.signal, context);
      if (controller.signal.aborted) return;
      const assistantId = nextId.current++;
      setEntries(prev => [...prev.map(entry=>{
        if(entry.id===userId)return {...entry,failed:false};
        if (answer.replaced_proposal_id && entry.answer?.proposal_id===answer.replaced_proposal_id)
          return {...entry,proposalStatus:'superseded' as const};
        // Retain the original card during unrelated search/detail/ordinary replies.
        if (entry.id===activeProposal?.id && entry.proposalStatus==='pending'
          && shouldResurfacePendingProposal(clean, answer, (entry.proposalDisplayAt ?? entry.id)===latestAssistant?.id))
          return {...entry,proposalDisplayAt:assistantId};
        return entry;
      }), {
        id: assistantId, role: 'assistant', text: answer.assistant_message, answer,
        ...(answer.decision === 'propose' ? { proposalStatus: 'pending' as const, targetLabels:Object.fromEntries(snapshot.conditions.map(c=>[c.condition_id,c.text])) } : {}),
      }]);
    } catch (err) {
      if (!controller.signal.aborted) {setDraft(clean);setError(err instanceof TypeError ? '인터넷 연결을 확인하고 다시 시도해 주세요.' : err instanceof Error ? err.message : '답변을 받지 못했어요. 다시 시도해 주세요.');}
    } finally {
      if (!controller.signal.aborted) {
        setBusy(false);
        setWaitingForReply(false);
      }
      if (requestAbort.current === controller) requestAbort.current = null;
    }
  }
  async function act(proposalId: string, action: 'approve' | 'cancel') {
    if (busy || requestAbort.current || profileOpen) return;
    setBusy(true);
    setError('');
    const controller=new AbortController();requestAbort.current=controller;
    try {
      if (action === 'cancel') {
        await gateway.cancel(proposalId,controller.signal);
        if(controller.signal.aborted)return;
        setEntries(prev => prev.map(entry =>
          entry.answer?.proposal_id === proposalId ? { ...entry, proposalStatus: 'cancelled' } : entry));
      } else {
        await gateway.approve(proposalId,controller.signal);
        if(controller.signal.aborted)return;
        setEntries(prev => prev.map(entry =>
          entry.answer?.proposal_id === proposalId ? { ...entry, proposalStatus: 'verification-needed' } : entry));
        try {
          const latest = await gateway.getPreferences(controller.signal);
          if(controller.signal.aborted)return;
          setSnapshot(previous=>newerSnapshot(previous,latest));
          setLoadError('');
          setEntries(prev => prev.map(entry =>
            entry.answer?.proposal_id === proposalId ? { ...entry, proposalStatus: 'approved' } : entry));
        } catch {
          if(!controller.signal.aborted)setLoadError('승인 요청은 처리됐지만 저장 결과를 확인하지 못했어요. 관심 조건을 다시 불러와 주세요.');
        }
      }
    } catch (err) {
      if(!controller.signal.aborted)setError(err instanceof TypeError ? '인터넷 연결을 확인하고 다시 시도해 주세요.' : err instanceof Error ? err.message : '요청을 완료하지 못했어요. 다시 시도해 주세요.');
    } finally { if(!controller.signal.aborted)setBusy(false);if(requestAbort.current===controller)requestAbort.current=null; }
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
  const available = Boolean(snapshot) && !busy && !loading && !profileOpen;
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
        <div><span className="hpc-eyebrow">MY HAKSAPICK</span><h1 ref={headingRef} tabIndex={-1}>채팅</h1><p>필요한 공지를 찾고, 앞으로 받을 소식을 설정해 보세요.</p></div>
        <button type="button" className="hpc-btn" disabled={!available||Boolean(pendingReview)} onClick={()=>{clearChatSession(owner);setEntries([]);setDraft('');setError('');nextId.current=1;}}>새 대화</button>
      </div>
      {(mode === 'local' || mode === 'local-claude') && <div className="hpc-preview-banner" role="status"><Info size={16} aria-hidden="true"/> <span>{mode === 'local-claude' ? '로컬 서버 연결 모드입니다. 실제 Claude Haiku API를 호출하며 비용이 발생합니다. 테스트 데이터만 입력하세요.' : '로컬 서버 연결 모드입니다. 실제 Backend와 테스트 DB를 사용하며 AI 응답은 개발용 Mock입니다. 실제 계정 정보는 입력하지 마세요.'}</span></div>}
      {mode === 'preview' && <div className="hpc-preview-banner" role="status"><Info size={16} aria-hidden="true"/> <span>UI 시연 모드입니다. 모든 조건과 대화는 임시 예시이며 실제 서버나 계정에 저장되지 않습니다.</span></div>}
      <div className="hpc-layout">
        <div className="hpc-chat-surface">
          <div className="hpc-chat-header">
            <div className="hpc-agent-logo"><MessageSquareText size={20} aria-hidden="true"/></div>
            <div className="hpc-agent-title"><strong>HaksaPick AI</strong><span>학교 소식 도우미</span></div>
            <span className="hpc-status"><span className="hpc-status-dot"/> 공지 검색 · 관심 설정</span>
          </div>
          <div ref={chatScroll} className="hpc-chat-scroll" role="log" aria-label="채팅 대화" aria-live="polite">
            {entries.length===0 && <div className="hpc-intro">
              <div className="hpc-intro-icon hpc-intro-icon--orb"><CobaltSprite size="hero" shared /></div>
              <h2>어떤 소식을 찾고 있나요?</h2>
              <p>장학금, 인턴, 학교 행사처럼 관심 있는 소식을 알려주세요.
                <br className="hpc-desktop-break"/> 계속 받고 싶은 소식은 관심 조건으로 저장할 수 있어요.</p>
              <div className="hpc-prompt-list" aria-label="예시 질문">
                {PROMPTS.map(prompt =>
                  <button type="button" key={prompt} disabled={!available} onClick={() => void submit(prompt)}>
                    {prompt}<ArrowRight size={14} aria-hidden="true"/>
                  </button>)}
              </div>
            </div>}
            {entries.map(entry => (
              <div className={'hpc-message-row hpc-message-' + entry.role} key={entry.id}>
                {entry.role === 'assistant' && <span className="hpc-mini-avatar" aria-hidden="true"><Sparkles size={13}/></span>}
                <div className="hpc-message-body">
                  <div className="hpc-bubble">{entry.role==='assistant' ? entry.text.replace(/\*\*([^*\n]+)\*\*/g,'$1') : entry.text}</div>
                  {entry.failed && !waitingForReply && <p className="hpc-message-hint">답변을 받지 못했어요. {entry.id===entries.at(-1)?.id && <button type="button" className="hpc-btn" disabled={!available} onClick={()=>void submit(entry.text)}>다시 시도</button>}</p>}
                  {entry.answer?.decision === 'ask' &&
                    <p className="hpc-message-hint"><CircleHelp size={15} aria-hidden="true"/> 조금 더 알려주세요. 관심 조건은 아직 바꾸지 않았어요.</p>}
                  {entry.answer?.search_result && <SearchCards result={entry.answer.search_result} busy={busy}
                    onDetails={id=>void submit('공지 ID '+id+'의 원문을 자세히 보여줘.',[id])}/>}
                  {entries.filter(proposal => proposal.answer?.decision==='propose' && proposal.proposalStatus
                    && (proposal.proposalDisplayAt ?? proposal.id)===entry.id).map(proposal =>
                    <ChangeCard key={proposal.answer!.proposal_id} answer={proposal.answer!} status={proposal.proposalStatus!} snapshot={snapshot} targetLabels={proposal.targetLabels} busy={!available}
                      onApprove={id => void act(id, 'approve')} onCancel={id => void act(id, 'cancel')} onEdit={editProposal}/>)}
                </div>
              </div>
            ))}
            {waitingForReply ? (
              <div className="hpc-thinking hpc-thinking-with-orb" role="status" aria-live="polite">
                <CobaltSprite size="thinking" thinking />
                <span>답변을 준비하고 있어요…</span>
              </div>
            ) : busy && (
              <div className="hpc-thinking" role="status"><LoaderCircle size={15} className="hpc-spin" aria-hidden="true"/> 요청을 처리하고 있어요…</div>
            )}
          </div>
          <div className="hpc-composer-wrap">
            {error && <div className="hpc-error" role="alert">{error}</div>}
            {pendingReview && <div className="hpc-pending-strip" aria-label="검토 대기 중인 관심 조건">
              <ShieldCheck size={18} aria-hidden="true"/>
              <div className="hpc-pending-copy"><strong>검토할 변경안 1건</strong><small>아직 저장되지 않았어요.</small></div>
              <button type="button" className="hpc-btn hpc-review-pending" disabled={!available}
                onClick={reviewPending}>변경안 확인 <ArrowRight size={14} aria-hidden="true"/></button>
            </div>}
            <ComposerLight active={waitingForReply}>
            <form className="hpc-composer" onSubmit={onSubmit} aria-busy={waitingForReply}>
              <label className="hpc-sr-only" htmlFor="hpc-message-input">채팅 메시지</label>
              <textarea id="hpc-message-input" ref={textarea} value={draft} rows={2} maxLength={2000}
                disabled={!available} onChange={e => setDraft(e.target.value)} onKeyDown={onKeyDown}
                placeholder={loading ? '관심 조건을 불러오는 중…' : !snapshot ? '연결을 확인해 주세요' : '찾고 싶은 소식이나 관심 조건을 알려주세요…'}/>
              <button type="submit" aria-label="메시지 전송" title="메시지 전송" disabled={!available || !draft.trim()}><Send size={18} aria-hidden="true"/></button>
            </form>
            </ComposerLight>
            <p className="hpc-composer-note">
              <span><ShieldCheck size={13} aria-hidden="true"/> 승인한 조건만 저장돼요.</span>
              <span>Enter 전송 · Shift+Enter 줄바꿈</span>
            </p>
          </div>
        </div>
        <aside className="hpc-aside" aria-label="확정 관심 조건">
          {snapshot && !onEditProfile && gateway.saveProfile && <AcademicProfileForm key={snapshot.preference_version} profile={snapshot.academic_profile??null}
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
          {snapshot && onEditProfile && <section className="hpc-side-card hw-chat-profile" aria-label="기본 학적 정보">
            <div className="hw-chat-profile-heading"><strong>내 정보</strong><span>선택</span></div>
            <p>{academicProfileSummary(snapshot.academic_profile)}</p>
            <button type="button" className="hpc-btn" disabled={busy||loading||profileOpen} onClick={onEditProfile}>
              {snapshot.academic_profile ? '내 정보 수정' : '내 정보 설정'}
            </button>
          </section>}
          <div className="hpc-side-card">
            <div className="hpc-side-head">
              <span className="hpc-side-icon"><CheckCircle2 size={18} aria-hidden="true"/></span>
              <span><strong>내 관심 조건</strong><small>저장한 조건만 표시해요</small></span>
            </div>
            {loading ? <p className="hpc-side-placeholder">조건을 불러오는 중…</p> : snapshot ? <>
              <div className="hpc-count-line" data-preference-version={snapshot.preference_version}><strong>{snapshot.conditions.length}<span>개</span></strong><span>저장된 조건</span></div>
              {snapshot.conditions.length ?
                <ul className="hpc-confirmed-list">
                  {snapshot.conditions.map(c =>
                    <li key={c.condition_id}>
                      <span className={'hpc-chip hpc-chip-' + c.polarity}>{c.polarity === 'include' ? '포함' : '제외'}</span>
                      <div><strong>{c.text}</strong><small>{strengthLabel(c)}</small></div>
                    </li>)}
                </ul> : <div className="hpc-zero-state">
                  <MessageSquareText size={22} aria-hidden="true"/>
                  <strong>아직 저장한 관심 조건이 없어요</strong>
                  <p>받고 싶은 소식을 알려주세요. 변경안을 승인하면 여기에 표시돼요.</p>
                </div>}
            </> : <div className="hpc-side-failure" role="alert">
              <p>{loadError || '관심 조건을 불러오지 못했어요.'}</p>
              <button type="button" className="hpc-btn" onClick={() => void refresh()}><RotateCcw size={14} aria-hidden="true"/> 다시 불러오기</button>
            </div>}
            {snapshot && loadError && <div className="hpc-side-failure" role="alert">
              <p>{loadError}</p>
              <button type="button" className="hpc-btn" onClick={() => void refresh()}><RotateCcw size={14} aria-hidden="true"/> 다시 불러오기</button>
            </div>}
          </div>
          <div className="hpc-side-tip">
            <div><Info size={16} aria-hidden="true"/><strong>알아두세요</strong></div>
            <p>채팅에서 동의해도 조건은 자동 저장되지 않아요. 변경안을 확인하고 <b>승인하고 적용</b>을 눌러 주세요.</p>
          </div>
        </aside>
      </div>
    </section>
  );
}
