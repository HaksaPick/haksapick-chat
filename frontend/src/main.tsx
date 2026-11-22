import React from 'react';
import { createRoot } from 'react-dom/client';
import { ChatExperience } from './features/chat/ChatExperience.tsx';
import { createPreviewGateway } from './features/chat/previewGateway.ts';
import type { ChatGateway } from './features/chat/chatApi.ts';
import './preview.css';
import './features/chat/chat.css';
import './features/chat/skyOrb.css';
import './features/chat/chatExperience.css';

/**
 * Standalone preview only: add artificial latency so the 'thinking' orb
 * is visibly animated. Production gateway never adds this demo delay.
 */
const fixture = createPreviewGateway();
const gateway: ChatGateway = {
  ...fixture,
  async send(message, history, signal) {
    await new Promise<void>(resolve => setTimeout(resolve, 1400));
    if (signal?.aborted) throw new Error('preview_request_aborted');
    return fixture.send(message, history, signal);
  },
};

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <div className="hp-preview">
      <header className="hp-preview-header">
        <div className="hp-preview-brand">
          <span className="hp-preview-mark">H</span>
          <span>HaksaPick<small>나에게 맞는 학교 소식</small></span>
        </div>
        <nav className="hp-preview-nav" aria-label="시연용 상단 메뉴">
          <span>알림</span><span>맞춤 공지</span><strong>AI 채팅</strong>
        </nav>
      </header>
      <main className="hp-preview-content"><ChatExperience gateway={gateway} mode="preview" /></main>
      <footer className="hp-preview-footer">B 파트 채팅 애니메이션 시연 · 실제 계정이나 서버 저장과 연결되어 있지 않습니다.</footer>
    </div>
  </React.StrictMode>,
);
