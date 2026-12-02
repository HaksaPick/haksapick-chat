import { createRoot } from 'react-dom/client';
import { flushSync } from 'react-dom';
import { ChatPanel } from '../src/features/chat/ChatPanel.tsx';
import { CobaltSprite } from '../src/features/chat/ChatMotion.tsx';
import { createSpriteRenderer } from '../src/features/chat/cobaltRenderer.ts';
import { createPreviewGateway } from '../src/features/chat/previewGateway.ts';
import type { ChatGateway, ChatResponse } from '../src/features/chat/chatApi.ts';
import '../src/features/chat/chat.css';

const results: string[] = [];
function check(value: unknown, label: string): asserts value {
  if (!value) throw Error(label);
  results.push(label);
}
const pause = (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms));
async function until(predicate: () => unknown, label: string) {
  const end = performance.now() + 8000;
  while (performance.now() < end) {
    if (predicate()) { results.push(label); return; }
    await pause(25);
  }
  throw Error(label);
}
const rootElement = document.getElementById('root')!;
const root = createRoot(rootElement);
const mount = (element: React.ReactNode) => flushSync(() => root.render(element));
const ready = () => rootElement.querySelector<HTMLCanvasElement>('.hpc-cobalt-canvas[data-ready="true"]');

async function run() {
  // Real GPU/SwiftShader compilation and nontransparent output, not visual quality.
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 112;
  const renderer = createSpriteRenderer(canvas);
  check(renderer, 'WebGL shader compiles and links');
  check(renderer.draw({ time: 0, thinking: false, gazeX: 0, gazeY: 0 }), 'WebGL draws a frame');
  const gl = canvas.getContext('webgl')!;
  const pixel = new Uint8Array(4);
  gl.readPixels(56, 56, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
  check(pixel[3] > 200 && pixel[2] > pixel[0], 'center pixel is opaque and blue');
  gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
  check(pixel[3] === 0, 'outside sphere stays transparent');
  check(gl.getError() === gl.NO_ERROR, 'WebGL reports no errors');
  renderer.dispose();

  // Context disabled: real React mounts fallback and chat remains usable.
  const original = HTMLCanvasElement.prototype.getContext;
  Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', {
    configurable: true, writable: true,
    value: function(this: HTMLCanvasElement, kind: string, ...args: unknown[]) {
      if (kind === 'webgl') return null;
      return Reflect.apply(original, this, [kind, ...args]);
    },
  });
  let rejectSend: ((error: Error) => void) | undefined;
  const fixture = createPreviewGateway();
  const gateway: ChatGateway = { ...fixture, send: () => new Promise<ChatResponse>((_, reject) => { rejectSend = reject; }) };
  try {
    mount(<ChatPanel gateway={gateway} mode="preview" />);
    const prompt = () => rootElement.querySelector<HTMLButtonElement>('.hpc-prompt-list button');
    await until(() => prompt() && !prompt()!.disabled, 'chat usable without WebGL');
    check(!ready(), 'unavailable WebGL does not claim a rendered frame');
    const fallback = rootElement.querySelector('.hpc-cobalt-fallback')!;
    check(getComputedStyle(fallback).visibility !== 'hidden', 'fallback visible');
    prompt()!.click();
    await until(() => rootElement.querySelector('[data-composer-waiting="true"]') && rejectSend, 'pending request enables composer loader');
    const overlay = rootElement.querySelector<SVGSVGElement>('.hpc-composer-rim')!;
    check(getComputedStyle(overlay).pointerEvents === 'none', 'composer light does not intercept input');
    await until(() => overlay.dataset.rimRunning === 'true', 'waiting indicator starts');
    rejectSend!(Error('smoke-network-failure'));
    await until(() => rootElement.querySelector('[data-composer-waiting="false"]') &&
      rootElement.querySelector('.hpc-error')?.textContent?.includes('smoke-network-failure') &&
      !rootElement.querySelector<HTMLTextAreaElement>('#hpc-message-input')?.disabled &&
      !!rootElement.querySelector('.hpc-message-hint button'),
      'failed reply clears loader, reports error and enables sending and retry');
    await until(() => overlay.dataset.rimRunning === 'false' && Number(getComputedStyle(overlay).opacity) < .01,
      'waiting indicator stops and hides after failure');
    check((await gateway.getPreferences()).conditions.length === 0, 'failed reply does not alter confirmed conditions');
    mount(null);
  } finally {
    Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', { configurable: true, writable: true, value: original });
  }

  // Instrument actual GPU resource cleanup and hidden animation behavior.
  let deletes = 0, draws = 0;
  const prototype = WebGLRenderingContext.prototype;
  const deleteProgram = prototype.deleteProgram;
  const drawArrays = prototype.drawArrays;
  prototype.deleteProgram = function(program) { deletes++; return deleteProgram.call(this, program); };
  prototype.drawArrays = function(mode, first, count) { draws++; return drawArrays.call(this, mode, first, count); };
  try {
    mount(<div id="sprite-container"><div className="hpc-chat-surface" style={{width:600,height:240,display:'grid',placeItems:'center'}}><CobaltSprite /></div></div>);
    await until(ready, 'React sprite initializes real WebGL');
    await until(() => draws >= 3, 'animation executes real draw calls');
    const wrapper = document.getElementById('sprite-container')!;
    wrapper.hidden = true;
    await pause(250);
    const hiddenDraws = draws;
    await pause(180);
    check(draws === hiddenDraws, 'hidden chat stops GPU draw loop');
    wrapper.hidden = false;
    await until(() => draws > hiddenDraws, 'visible chat resumes draw loop');
    mount(null);
    check(deletes > 0, 'unmount releases GPU program');
    const afterUnmount = draws;
    await pause(180);
    check(draws === afterUnmount, 'unmount stops all subsequent draw calls');
  } finally {
    prototype.deleteProgram = deleteProgram;
    prototype.drawArrays = drawArrays;
  }
}
run().then(() => {
  document.getElementById('result')!.textContent = results.join('\n');
  document.documentElement.dataset.smoke = 'pass';
}).catch(error => {
  document.getElementById('result')!.textContent = [...results, String(error)].join('\n');
  document.documentElement.dataset.smoke = 'fail';
}).finally(() => root.unmount());
