import test from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { readFileSync } from 'node:fs';
import { ChatExperience } from './ChatExperience.tsx';
import { ChatPanel } from './ChatPanel.tsx';
import { SkyOrb } from './SkyOrb.tsx';
import { createPreviewGateway } from './previewGateway.ts';

test('closed preview has a keyboard-accessible chat button with a small, shared sky orb', () => {
  const html = renderToStaticMarkup(createElement(ChatExperience, {
    gateway: createPreviewGateway(), mode: 'preview',
  }));
  assert.match(html, /<button[^>]*aria-label="HaksaPick AI 채팅 열기"/);
  assert.match(html, /hpc-sky-orb--launcher/);
  assert.match(html, /hpc-sky-orb--shared/);
  assert.doesNotMatch(html, /hpc-chat-surface/);
  assert.match(html, /실제 계정이나 DB에 저장되지 않습니다/);
});

test('open chat panel provides the center shared hero orb without touching stored conditions', () => {
  const html = renderToStaticMarkup(createElement(ChatPanel, {
    gateway: createPreviewGateway(), mode: 'preview',
  }));
  assert.match(html, /hpc-intro-icon--orb/);
  assert.match(html, /hpc-sky-orb--hero/);
  assert.match(html, /hpc-sky-orb--shared/);
  assert.match(html, /명시적으로 승인한 조건만 적용/);
});

test('thinking orb is distinguishable from the calm orb while remaining decorative', () => {
  const thinking = renderToStaticMarkup(createElement(SkyOrb, {
    size: 'thinking', thinking: true,
  }));
  const calm = renderToStaticMarkup(createElement(SkyOrb, {
    size: 'launcher',
  }));
  assert.match(thinking, /hpc-sky-orb--thinking/);
  assert.match(thinking, /hpc-sky-orb--active/);
  assert.match(thinking, /data-orb-mode="thinking"/);
  assert.match(thinking, /aria-hidden="true"/);
  assert.doesNotMatch(calm, /hpc-sky-orb--active/);
  assert.match(calm, /data-orb-mode="idle"/);
});

test('native morph has reduced-motion fallback and motion-safe response loader classes', () => {
  const styles = readFileSync(new URL('./skyOrb.css', import.meta.url), 'utf8');
  assert.match(styles, /view-transition-name:\s*haksapick-chat-orb/);
  assert.match(styles, /prefers-reduced-motion:\s*reduce/);
  assert.match(styles, /animation:\s*none\s*!important/);
});
