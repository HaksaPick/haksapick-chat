import { useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { ChatPanel } from './ChatPanel.tsx';
import type { ChatGateway } from './chatApi.ts';
import { SkyOrb } from './SkyOrb.tsx';

/**
 * Optional full-page entry shell: one shared orb morphs from the chat
 * launcher into ChatPanel's centered greeting using the browser's View
 * Transitions API. The regular ChatPanel remains directly reusable by C.
 */
export function ChatExperience({ gateway, mode = 'live' }: {
  gateway: ChatGateway;
  mode?: 'live' | 'preview';
}) {
  const [opened, setOpened] = useState(false);
  const launcherRef = useRef<HTMLButtonElement>(null);
  const pageRef = useRef<HTMLElement>(null);
  const hasOpened = useRef(false);

  function navigate(open: boolean) {
    // Native shared-element animation: supported Chrome/Edge; fallback works everywhere.
    const reduced = typeof window !== 'undefined'
      && typeof window.matchMedia === 'function'
      && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!reduced && typeof document !== 'undefined'
      && typeof document.startViewTransition === 'function') {
      document.startViewTransition(() => { flushSync(() => setOpened(open)); });
    } else {
      setOpened(open);
    }
  }

  useEffect(() => {
    if (opened) {
      hasOpened.current = true;
      pageRef.current?.focus({ preventScroll: true });
    } else if (hasOpened.current) {
      launcherRef.current?.focus({ preventScroll: true });
    }
  }, [opened]);

  return (
    <div className="hpc-experience">
      {opened ? (
        <section className="hpc-experience-page" ref={pageRef} tabIndex={-1} aria-label="HaksaPick AI 채팅 페이지">
          <button className="hpc-experience-back" type="button" onClick={() => navigate(false)}>
            <span aria-hidden="true">←</span> 이전 화면으로
          </button>
          <ChatPanel gateway={gateway} mode={mode} />
        </section>
      ) : (
        <div className="hpc-experience-standby">
          <div className="hpc-experience-copy">
            <span className="hpc-experience-eyebrow">PERSONALIZED CAMPUS NOTICES</span>
            <h1>나에게 필요한 학교 소식을,<br/>조금 더 쉽게 찾는 방법.</h1>
            <p>관심 있는 공지와 원하지 않는 알림을 HaksaPick AI와 대화하며 정리해 보세요.</p>
            {mode === 'preview' && (
              <span className="hpc-experience-demo-label">
                화면 시연 모드 · 실제 계정이나 DB에 저장되지 않습니다
              </span>
            )}
          </div>
          <div className="hpc-experience-guide" aria-hidden="true">
            <span>나를 위한 AI 도우미</span>
            <span className="hpc-experience-guide-line"/>
            <span>오른쪽 아래 하늘색 원을 눌러 대화를 시작해 보세요</span>
          </div>
          <button
            ref={launcherRef}
            type="button"
            className="hpc-experience-launcher"
            aria-label="HaksaPick AI 채팅 열기"
            aria-expanded={false}
            onClick={() => navigate(true)}
          >
            <SkyOrb size="launcher" shared />
            <span className="hpc-experience-launcher-label">AI 채팅</span>
          </button>
        </div>
      )}
    </div>
  );
}
