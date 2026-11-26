import React from 'react';
import { createRoot } from 'react-dom/client';
import { ChatExperience } from './features/chat/ChatExperience.tsx';
import { createPreviewGateway } from './features/chat/previewGateway.ts';
import { createHttpChatGateway, type ChatGateway } from './features/chat/chatApi.ts';
import './preview.css';
import './features/chat/chat.css';
import './features/chat/chatExperience.css';

/** Standalone preview only: show waiting animation without calling a real API. */
const fixture = createPreviewGateway();
const preview: ChatGateway = {
  ...fixture,
  async send(message, history, signal, context) {
    await new Promise<void>(resolve => setTimeout(resolve, 1400));
    if (signal?.aborted) throw new Error('preview_request_aborted');
    return fixture.send(message, history, signal, context);
  },
};

// Only the explicit local Vite launcher enables this transport; production host injects its own session.
const claude = import.meta.env.DEV && import.meta.env.MODE === 'connected-claude';
const connected = claude || (import.meta.env.DEV && import.meta.env.MODE === 'connected');
const gateway = connected ? createHttpChatGateway({
  requestApi: async (url, options) => {
    // Standalone connected development only; never log payloads or authorization.
    const chat = url.endsWith('/chat');
    const started = performance.now();
    if (chat) console.info('[Frontend]', { stage: 'chat_request', status: 'start' });
    try {
      const response = await fetch(url, { ...options, credentials: 'omit', cache: 'no-store' });
      if (chat) console.info('[Frontend]', { stage: 'chat_response', trace_id: response.headers.get('X-HaksaPick-Trace-Id'),
        http_status: response.status, duration_ms: Math.round(performance.now() - started) });
      return response;
    } catch (error) {
      if (chat) console.info('[Frontend]', { stage: 'chat_response', status: 'transport_error',
        duration_ms: Math.round(performance.now() - started) });
      throw error;
    }
  },
  unwrap: body => body, // standalone B Spring returns its DTO directly; not the host CommonResponse contract
}) : preview;

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ChatExperience gateway={gateway} mode={claude ? "local-claude" : connected ? "local" : "preview"} />
  </React.StrictMode>,
);
