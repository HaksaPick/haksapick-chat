import test from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { readFileSync } from 'node:fs';
import { ChatExperience } from './ChatExperience.tsx';
import { ChatPanel } from './ChatPanel.tsx';
import { SkyOrb } from './SkyOrb.tsx';
import { CobaltSprite, ComposerLight } from './ChatMotion.tsx';
import { createPreviewGateway } from './previewGateway.ts';

test('default page preserves the normal header and alert layout; chat button is text only', () => {
  const html = renderToStaticMarkup(createElement(ChatExperience, {
    gateway: createPreviewGateway(), mode: 'preview',
  }));
  assert.match(html, /hp-preview-header/);
  assert.match(html, /알림 목록/);
  assert.match(html, /아직 도착한 알림이 없어요/);
  assert.match(html, /<button[^>]*class="hpc-nav-chat"[^>]*><span>채팅<\/span><\/button>/);
  assert.doesNotMatch(html, /hpc-sky-orb--launcher|hpc-cobalt-canvas/);
  assert.equal((html.match(/hpc-sky-orb--shared/g) ?? []).length, 0);
  assert.doesNotMatch(html, /hpc-experience-standby|hpc-experience-launcher|PERSONALIZED CAMPUS NOTICES/);
  assert.doesNotMatch(html, /hpc-chat-surface/);
  assert.match(html, /실제 계정이나 서버 저장과 연결되어 있지 않습니다/);
});

test('chat is opened from the same header without a duplicate shared orb or standalone landing', () => {
  const html = renderToStaticMarkup(createElement(ChatExperience, {
    gateway: createPreviewGateway(), mode: 'preview', initialPage: 'chat',
  }));
  assert.match(html, /hp-preview-header/);
  assert.match(html, /<button[^>]*class="hpc-nav-chat"[^>]*aria-current="page"/);
  assert.match(html, /hpc-chat-surface/);
  assert.match(html, /hpc-intro-icon--orb/);
  assert.match(html, /내 관심 조건/);
  assert.equal((html.match(/hpc-sky-orb--shared/g) ?? []).length, 1);
  assert.doesNotMatch(html, /hpc-sky-orb--launcher|hpc-experience-back|hpc-experience-standby/);
});

test('matched notices retain the normal list page and header chat entry', () => {
  const html = renderToStaticMarkup(createElement(ChatExperience, {
    gateway: createPreviewGateway(), initialPage: 'notices',
  }));
  assert.match(html, /맞춤 공지 목록/);
  assert.match(html, /아직 맞는 공지가 없어요/);
  assert.match(html, /hpc-nav-chat/);
  assert.doesNotMatch(html, /hpc-experience-standby|hpc-chat-surface/);
});

test('open chat panel provides the center shared hero orb without touching stored conditions', () => {
  const html = renderToStaticMarkup(createElement(ChatPanel, {
    gateway: createPreviewGateway(), mode: 'preview',
  }));
  assert.match(html, /hpc-intro-icon--orb/);
  assert.match(html, /hpc-cobalt-sprite--hero/);
  assert.match(html, /data-composer-waiting="false"/);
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


test('cobalt sprite uses decorative eyes, shared identity and distinct thinking state', () => {
  const html = renderToStaticMarkup(createElement(CobaltSprite, { size: 'thinking', thinking: true, shared: true }));
  assert.match(html, /hpc-cobalt-sprite--thinking/);
  assert.match(html, /data-sprite-mode="thinking"/);
  assert.match(html, /data-renderer="webgl-ray-spheres"/);
  assert.match(html, /hpc-cobalt-canvas/);
  assert.match(html, /aria-hidden="true"/);
  assert.match(html, /hpc-sky-orb--shared/);
});
test('composer light only activates for response pending and leaves a simple submit control', () => {
  const child = createElement('button', { type: 'submit' }, '전송');
  const active = renderToStaticMarkup(createElement(ComposerLight, { active: true, children: child }));
  const idle = renderToStaticMarkup(createElement(ComposerLight, { active: false, children: child }));
  assert.match(active, /data-composer-waiting="true"/);
  assert.match(idle, /data-composer-waiting="false"/);
  assert.match(active, /<path class="hpc-rim-tail"/);
  assert.equal((active.match(/<button/g) ?? []).length, 1);
  const styles = readFileSync(new URL('./chatMotion.css', import.meta.url), 'utf8');
  assert.match(styles, /\.hpc-composer-rim path/);
  assert.doesNotMatch(styles, /stroke-dashoffset/);
  assert.match(styles, /prefers-reduced-motion:\s*reduce/);
});

test('3D renderer has a spherical shell, body and two round eye spheres', () => {
  const styles = readFileSync(new URL('./chatMotion.css', import.meta.url), 'utf8');
  const shader = readFileSync(new URL('./cobaltRenderer.ts', import.meta.url), 'utf8');
  assert.match(styles, /width:var\(--sprite-size\);height:var\(--sprite-size\);aspect-ratio:1 \/ 1/);
  assert.match(shader, /const float SHELL=\.92/);
  assert.match(shader, /const float BODY=\.54/);
  assert.match(shader, /sphereHit\(ro,rd,e1,eyeRadius\)/);
  assert.match(shader, /sphereHit\(ro,rd,e2,eyeRadius\)/);
  assert.match(shader, /refract\(d,n,1\.\/1\.46\)/);
  assert.match(shader, /reflect\(d,n\)/);
  assert.match(shader, /getContext\('webgl'/);
});
