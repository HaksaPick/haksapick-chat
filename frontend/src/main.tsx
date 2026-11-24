import React from 'react';
import { createRoot } from 'react-dom/client';
import { ChatExperience } from './features/chat/ChatExperience.tsx';
import { createPreviewGateway } from './features/chat/previewGateway.ts';
import type { ChatGateway } from './features/chat/chatApi.ts';
import './preview.css';
import './features/chat/chat.css';
import './features/chat/chatExperience.css';

/** Standalone preview only: show waiting animation without calling a real API. */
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
    <ChatExperience gateway={gateway} mode="preview" />
  </React.StrictMode>,
);
