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
  // Compare actual pixels, not just draw calls. Require visible changes in the blue body.
  function blueCenter(time: number, gazeX: number) {
    check(renderer!.draw({ time, thinking:false, gazeX, gazeY:0 }), 'motion sample drawn');
    const pixels=new Uint8Array(112*112*4);
    gl.readPixels(0,0,112,112,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
    let count=0, x=0,y=0;
    for(let i=0;i<pixels.length;i+=4){
      if(pixels[i+3]>240 && pixels[i+2]>pixels[i]+65 && pixels[i+2]>pixels[i+1]+45){
        const index=i/4;count++;x+=index%112;y+=Math.floor(index/112);
      }
    }
    if(count<100)throw Error('blue body not visible');
    return {x:x/count,y:y/count};
  }
  const low=blueCenter(2.35,0), high=blueCenter(.78,0);
  check(high.y-low.y>6, 'idle animation moves rendered blue body by more than 6px');
  const left=blueCenter(0,-1), right=blueCenter(0,1);
  check(right.x-left.x>5, 'gaze moves rendered blue body left and right');
  // On the clear shell, the tilted equator changes the alpha pattern
  // even outside the inner blue body. Compare left/right gaze at the same time.
  function shellPixels(gazeX:number) {
    check(renderer!.draw({time:0,thinking:false,gazeX,gazeY:0}), 'shell tilt sample drawn');
    const pixels=new Uint8Array(112*112*4);
    gl.readPixels(0,0,112,112,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
    return pixels;
  }
  const shellLeft=shellPixels(-1),shellRight=shellPixels(1);
  let changedShellPixels=0;
  for(let y=15;y<97;y++)for(let x=5;x<107;x++){
    const distance=Math.hypot(x-56,y-56);
    if(distance<40||distance>49)continue;
    const i=(y*112+x)*4;
    if(Math.abs(shellLeft[i+3]-shellRight[i+3])>35)changedShellPixels++;
  }
  check(changedShellPixels>40,'glass shell equator tilts with pointer, outside blue body');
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
    const fallbackSprite=fallback.parentElement!;
    const fbRect=fallbackSprite.getBoundingClientRect();
    const fbArea=fallback.closest('.hpc-chat-surface')!;
    fbArea.dispatchEvent(new PointerEvent('pointermove',{clientX:fbRect.right+50,clientY:fbRect.top+10,pointerType:'mouse',bubbles:true}));
    await until(()=>Number(fallbackSprite.dataset.gazeX)>.3,'fallback still tracks cursor without GPU');
    prompt()!.click();
    await until(() => rootElement.querySelector('[data-composer-waiting="true"]') && rejectSend, 'pending request enables composer loader');
    const rim = rootElement.querySelector<SVGPathElement>('.hpc-rim-tail')!;
    const overlay = rootElement.querySelector<SVGSVGElement>('.hpc-composer-rim')!;
    check(getComputedStyle(overlay).pointerEvents === 'none', 'composer light does not intercept input');
    await until(() => overlay.dataset.rimRunning === 'true' && rim.getAttribute('d'), 'waiting rim animation is running');
    const before = rim.getAttribute('d');
    await until(() => rim.getAttribute('d') !== before, 'actual SVG path geometry advances during a pending request');
    rejectSend!(Error('smoke-network-failure'));
    await until(() => rootElement.querySelector('[data-composer-waiting="false"]') &&
      rootElement.querySelector('.hpc-error')?.textContent?.includes('smoke-network-failure') &&
      !prompt()!.disabled, 'failed reply clears loader, reports error and enables sending');
    await until(() => Number(getComputedStyle(overlay).opacity) < .01, 'waiting rim disappears after request failure');
    check((await gateway.getPreferences()).conditions.length === 0, 'failed reply does not alter confirmed conditions');
    mount(null);
  } finally {
    Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', { configurable: true, writable: true, value: original });
  }

  // Instrument actual GPU resource cleanup and hidden animation behavior.
  let deletes = 0, draws = 0, gazeX=0;
  const prototype = WebGLRenderingContext.prototype;
  const deleteProgram = prototype.deleteProgram;
  const drawArrays = prototype.drawArrays;
  const uniform2f=prototype.uniform2f;
  prototype.uniform2f=function(location,x,y){
    // The real pose is exposed on the sprite; distinguish face from the new glass uniform.
    if(Math.abs(x)<=1&&Math.abs(y)<=1)gazeX=Number(rootElement.querySelector<HTMLElement>('.hpc-cobalt-sprite')?.dataset.gazeX??0);
    return uniform2f.call(this,location,x,y);
  };
  prototype.deleteProgram = function(program) { deletes++; return deleteProgram.call(this, program); };
  prototype.drawArrays = function(mode, first, count) { draws++; return drawArrays.call(this, mode, first, count); };
  try {
    mount(<div id="sprite-container"><div className="hpc-chat-surface" style={{width:600,height:240,display:'grid',placeItems:'center'}}><CobaltSprite /></div></div>);
    await until(ready, 'React sprite initializes real WebGL');
    await until(() => draws >= 3, 'animation executes real draw calls');
    const wrapper = document.getElementById('sprite-container')!;
    const bounds=ready()!.getBoundingClientRect();
    const area=wrapper.querySelector('.hpc-chat-surface')!;
    area.dispatchEvent(new PointerEvent('pointermove',{clientX:bounds.right+120,clientY:bounds.top+10,pointerType:'mouse',bubbles:true}));
    await until(()=>gazeX>.5,'pointer outside sprite moves gaze inside chat');
    const shift=()=>new DOMMatrixReadOnly(getComputedStyle(ready()!).transform).m41;
    await until(()=>shift()>5,'entire capsule visibly follows pointer to the right');
    area.dispatchEvent(new PointerEvent('pointermove',{clientX:bounds.left-120,clientY:bounds.top+10,pointerType:'mouse',bubbles:true}));
    await until(()=>gazeX<-.5&&shift()<-5,'entire capsule reverses toward left pointer');
    area.dispatchEvent(new PointerEvent('pointerleave',{pointerType:'mouse'}));
    await until(()=>Math.abs(gazeX)<.05&&Math.abs(shift())<.5,'pointer leave resets gaze and capsule position');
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
    prototype.uniform2f=uniform2f;
  }
}
// A controlled pending promise avoids racing the preview's short fixed delay.
// Both media modes exercise the real ChatPanel and its actual imported CSS.
async function runComposerMotion(expectedMode: string) {
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  check(reduced === (expectedMode === 'reduced'), 'requested browser motion preference is active');
  for (const failed of [false, true]) {
    const fixture = createPreviewGateway();
    let release: (() => void) | undefined;
    const gateway: ChatGateway = {
      ...fixture,
      send: (message, history, signal) => new Promise<ChatResponse>((resolve, reject) => {
        release = () => {
          if (failed) reject(Error('controlled-reply-failure'));
          else fixture.send(message, history, signal).then(resolve, reject);
        };
      }),
    };
    mount(<ChatPanel gateway={gateway} mode="preview" />);
    const prompt = () => rootElement.querySelector<HTMLButtonElement>('.hpc-prompt-list button');
    await until(() => prompt() && !prompt()!.disabled, 'controlled reply can be requested');
    prompt()!.click();
    await until(() => release && rootElement.querySelector('[data-composer-waiting="true"]'),
      'controlled reply remains pending');
    const rim = rootElement.querySelector<SVGPathElement>('.hpc-rim-tail')!;
    const overlay = rootElement.querySelector<SVGSVGElement>('.hpc-composer-rim')!;
    await until(() => overlay.dataset.rimRunning === 'true' && rim.getAttribute('d'),
      'actual rim animation runs (' + expectedMode + ')');
    const first = rim.getBBox();
    await until(() => {
      const next = rim.getBBox();
      return Math.abs(next.x - first.x) + Math.abs(next.y - first.y) +
        Math.abs(next.width - first.width) + Math.abs(next.height - first.height) > 20 &&
        Number(getComputedStyle(overlay).opacity) > .9;
    }, 'actual visible rim geometry moves more than 20px (' + expectedMode + ')');
    if (!failed) {
      // CDP captures real rendered pixels while the controlled response is pending.
      document.documentElement.dataset.rimCapture = 'ready';
      await until(() => document.documentElement.dataset.rimCapture === 'done', 'rendered pixel evidence captured');
    }
    check(rootElement.querySelector('[data-composer-waiting="true"]'), 'movement occurred while request was pending');
    release!();
    await until(() => rootElement.querySelector('[data-composer-waiting="false"]') &&
      (failed ? rootElement.querySelector('.hpc-error')?.textContent?.includes('controlled-reply-failure')
        : rootElement.querySelector('.hpc-proposal')) && !prompt()!.disabled,
      'controlled ' + (failed ? 'failure' : 'success') + ' ends waiting state');
    await until(() => Number(getComputedStyle(overlay).opacity) < .01 &&
      overlay.dataset.rimRunning === 'false', 'rim is hidden and paused after completion');
    const stopped = rim.getAttribute('d');
    await pause(150);
    check(rim.getAttribute('d') === stopped, 'stopped rim geometry does not change');
    check((await gateway.getPreferences()).conditions.length === 0, 'chat does not commit confirmed conditions');
    mount(null);
  }
}

const motionMode = new URLSearchParams(location.search).get('composer-motion');
(motionMode === 'normal' || motionMode === 'reduced' ? runComposerMotion(motionMode) : run()).then(() => {
  document.getElementById('result')!.textContent = results.join('\n');
  document.documentElement.dataset.smoke = 'pass';
}).catch(error => {
  document.getElementById('result')!.textContent = [...results, String(error)].join('\n');
  document.documentElement.dataset.smoke = 'fail';
}).finally(() => root.unmount());
