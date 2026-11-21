import React from 'react';
import { createRoot } from 'react-dom/client';
import { ChatPanel } from './features/chat/ChatPanel.tsx';
import { createPreviewGateway } from './features/chat/previewGateway.ts';
import './preview.css';
import './features/chat/chat.css';

/** Standalone UI demo. Main HaksaPick integrates ChatPanel only. */
const gateway = createPreviewGateway();
createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <div className="hp-preview">
      <header className="hp-preview-header">
        <div className="hp-preview-brand"><span className="hp-preview-mark">H</span><span>HaksaPick<small>나에게 맞는 학교 소식</small></span></div>
        <nav className="hp-preview-nav" aria-label="시연용 상단 메뉴">
          <span>알림</span><span>맞춤 공지</span><strong aria-current="page">채팅</strong>
        </nav>
      </header>
      <main className="hp-preview-content"><ChatPanel gateway={gateway} mode="preview"/></main>
      <footer className="hp-preview-footer">B 파트 화면 미리보기 · 실제 계정이나 서버 저장과 연결되어 있지 않습니다.</footer>
    </div>
  </React.StrictMode>,
);
