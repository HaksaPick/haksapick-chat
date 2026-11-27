import { useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { ChatPanel } from './ChatPanel.tsx';
import type { ChatGateway, ConfirmedSnapshot } from './chatApi.ts';
import { AcademicProfileForm } from './AcademicProfileForm.tsx';

type Page = 'notifications' | 'notices' | 'chat';
const PAGES: { page: Page; label: string }[] = [
  { page: 'notifications', label: '알림' },
  { page: 'notices', label: '맞춤 공지' },
  { page: 'chat', label: '채팅' },
];

/** The existing header is the only chat entry. No floating launcher or landing page. */
export function PreviewNavigation({ page, onNavigate }: {
  page: Page; onNavigate: (page: Page) => void;
}) {
  return (
    <nav className="hp-preview-nav" aria-label="시연용 상단 메뉴">
      {PAGES.map(item => (
        <button key={item.page} type="button"
          className={item.page === 'chat' ? 'hpc-nav-chat' : undefined}
          aria-current={page === item.page ? 'page' : undefined}
          onClick={() => onNavigate(item.page)}>
          <span>{item.label}</span>
        </button>
      ))}
    </nav>
  );
}

/**
 * Non-chat screens show the existing service's empty-state layout with
 * local preview data only. The C module owns the real notice/alert screens;
 * no notice services, authentication, or production routes are copied here.
 */
function NoticePreview({ page, onNavigate }: {
  page: 'notifications' | 'notices'; onNavigate: (page: Page) => void;
}) {
  const [unread, setUnread] = useState(false);
  const notifications = page === 'notifications';
  return (
    <section className="hp-base-preview" aria-label={notifications ? '알림' : '맞춤 공지'}>
      <h1>{notifications ? '알림' : '맞춤 공지'}</h1>
      <p className="hp-base-lead">{notifications
        ? '도착한 소식과 확인한 기록을 한곳에서 살펴보세요.'
        : '현재 관심 조건에 맞춰 모은 공지예요. 공지마다 게시일과 출처를 확인하세요.'}</p>
      <div className="hp-base-layout">
        <section className="hp-base-list" aria-label={notifications ? '알림 목록' : '맞춤 공지 목록'}>
          <div className="hp-base-toolbar">
            {notifications ? <div className="hp-base-filters" role="group" aria-label="알림 필터">
              <button type="button" aria-pressed={!unread} onClick={() => setUnread(false)}>전체</button>
              <button type="button" aria-pressed={unread} onClick={() => setUnread(true)}>미확인</button>
            </div> : <span>게시일 최신순</span>}
            <span>{notifications ? '알림' : '공지'} 0건</span>
          </div>
          <div className="hp-base-empty">
            <h2>{notifications ? (unread ? '미확인 알림이 없어요' : '아직 도착한 알림이 없어요') : '아직 맞는 공지가 없어요'}</h2>
            <p>{notifications ? (unread ? '도착한 알림을 모두 확인했어요.' : '관심 조건에 맞는 새 공지가 오면 여기에 알려드릴게요.') : '관심 조건을 살펴보거나 조금 뒤에 다시 확인해 주세요.'}</p>
            <button type="button" className="hp-base-action"
              onClick={() => notifications && unread ? setUnread(false) : onNavigate(notifications ? 'notices' : 'chat')}>
              {notifications ? (unread ? '전체 알림 보기' : '맞춤 공지 보기') : '관심 조건 살펴보기'}
            </button>
          </div>
        </section>
        <aside className="hp-base-side" aria-label="관심 조건 요약">
          <h2>내 관심 조건</h2>
          <p>채팅에서 현재 적용 중인 관심 조건을 확인할 수 있어요.</p>
          <button type="button" className="hp-base-link" onClick={() => onNavigate('chat')}>관심 조건 살펴보기 →</button>
        </aside>
      </div>
    </section>
  );
}

/** Standalone B preview only. The real host keeps its own header and routing. */
export function ChatExperience({ gateway, mode = 'preview', initialPage = 'notifications' }: {
  gateway: ChatGateway; mode?: 'live' | 'preview' | 'local' | 'local-claude'; initialPage?: Page;
}) {
  const [route, setRoute] = useState({ page: initialPage, chatVisited: initialPage === 'chat' });
  const contentRef = useRef<HTMLElement>(null);
  const [initialProfile,setInitialProfile]=useState<ConfirmedSnapshot|null>(null);
  const [profileLoaded,setProfileLoaded]=useState(!gateway.saveProfile);
  const [profileError,setProfileError]=useState(false);
  const [profileRetry,setProfileRetry]=useState(0);
  const profileSaveAbort=useRef<AbortController|null>(null);
  useEffect(()=>{
    if(!gateway.saveProfile){setProfileLoaded(true);return;}
    const controller=new AbortController();
    setInitialProfile(null);setProfileLoaded(false);setProfileError(false);
    gateway.getPreferences(controller.signal).then(value=>{
      if(!controller.signal.aborted){setInitialProfile(value);setProfileLoaded(true);}
    }).catch(()=>{if(!controller.signal.aborted)setProfileError(true);});
    return ()=>{controller.abort();profileSaveAbort.current?.abort();};
  },[gateway,profileRetry]);
  const needsProfile=Boolean(gateway.saveProfile && initialProfile && initialProfile.academic_profile==null);
  const profileGate=Boolean(gateway.saveProfile && (!profileLoaded || needsProfile));
  const focusOnChange = useRef(false);

  function navigate(page: Page) {
    if (page === route.page) return;
    focusOnChange.current = true;
    const update = () => setRoute(previous => ({
      page, chatVisited: previous.chatVisited || page === 'chat',
    }));
    const reduced = typeof window !== 'undefined'
      && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (!reduced && (route.page === 'chat' || page === 'chat')
      && typeof document !== 'undefined' && typeof document.startViewTransition === 'function') {
      document.startViewTransition(() => { flushSync(update); });
    } else {
      update();
    }
  }

  useEffect(() => {
    if (focusOnChange.current) contentRef.current?.focus({ preventScroll: true });
    focusOnChange.current = false;
  }, [route.page]);

  return (
    <div className="hp-preview">
      <header className="hp-preview-header">
        <div className="hp-preview-brand">
          <span className="hp-preview-mark">H</span>
          <span>HaksaPick<small>나에게 맞는 학교 소식</small></span>
        </div>
        <PreviewNavigation page={route.page} onNavigate={navigate} />
      </header>
      <main className="hp-preview-content" ref={contentRef} tabIndex={-1}>
        {profileGate ? <section className="hp-base-preview" aria-label="초기 학적 정보 설정">
          {profileError ? <><p role="alert">기본 정보를 불러오지 못했어요.</p><button type="button" className="hp-base-action" onClick={()=>setProfileRetry(v=>v+1)}>다시 조회</button></> :
            needsProfile && initialProfile ? <AcademicProfileForm key={initialProfile.preference_version} profile={null} disabled={false}
              save={async profile=>{
                const controller=new AbortController();
                profileSaveAbort.current=controller;
                const saved=await gateway.saveProfile!(initialProfile.preference_version,profile,controller.signal);
                if(!controller.signal.aborted)setInitialProfile(saved);
              }}/> : <p>기본 정보를 확인하는 중이에요.</p>}
        </section> : <>
          {route.page !== 'chat' && <NoticePreview key={route.page} page={route.page} onNavigate={navigate} />}
          {route.chatVisited && <div hidden={route.page !== 'chat'}>
            <ChatPanel gateway={gateway} mode={mode} />
          </div>}
        </>}
      </main>
      <footer className="hp-preview-footer">{(mode === "local" || mode === "local-claude") ? "B 파트 로컬 연결 · 채팅 조건은 임시 테스트 DB에 저장되며 알림·맞춤 공지는 예시 화면입니다." : "B 파트 화면 미리보기 · 알림·맞춤 공지는 예시 화면이며 실제 계정이나 서버 저장과 연결되어 있지 않습니다."}</footer>
    </div>
  );
}
