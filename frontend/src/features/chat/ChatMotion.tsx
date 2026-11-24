import { useEffect, useRef, useState, type ReactNode } from 'react';
import { createSpriteRenderer } from './cobaltRenderer.ts';
import { advancePose, neutral, pointerPose, poseMoving } from './cobaltMotion.ts';

/** Decorative 3D sprite; the chat surface owns the interaction region. */
export function CobaltSprite({ size = 'hero', thinking = false, shared = false }: {
  size?: 'hero' | 'thinking'; thinking?: boolean; shared?: boolean;
}) {
  const canvasRef=useRef<HTMLCanvasElement>(null);
  const spriteRef=useRef<HTMLSpanElement>(null);
  const currentThinking=useRef(thinking);
  const [generation,setGeneration]=useState(0);
  useEffect(()=>{currentThinking.current=thinking;},[thinking]);
  useEffect(()=>{
    const canvas=canvasRef.current,sprite=spriteRef.current;
    if(!canvas||!sprite)return;
    let renderer:ReturnType<typeof createSpriteRenderer>=null;
    try{renderer=createSpriteRenderer(canvas);}catch{/* CSS fallback remains interactive */}
    const area=sprite.closest('.hpc-chat-surface') ?? sprite;
    const media=window.matchMedia('(prefers-reduced-motion: reduce)');
    let active=false,clientX=0,clientY=0,dirty=true,visible=false,disposed=false;
    let target={...neutral},pose={...neutral},clock=0,raf=0,last=0,lastDraw=-Infinity,lastMove=-Infinity;
    const reveal=()=>{sprite.dataset.renderState=renderer?'webgl':'fallback';};
    reveal();
    const schedule=()=>{
      if(!disposed&&!raf&&visible&&!document.hidden)raf=requestAnimationFrame(tick);
    };
    const pointer=(event:Event)=>{
      const e=event as PointerEvent;
      if(e.pointerType==='touch')return;
      clientX=e.clientX;clientY=e.clientY;active=true;dirty=true;lastMove=performance.now();schedule();
    };
    const reset=()=>{active=false;dirty=true;schedule();};
    const scroll=()=>{dirty=true;schedule();};
    const draw=()=>{
      const reduced=media.matches;
      if(renderer&&!renderer.draw({time:reduced?0:clock,thinking:currentThinking.current,
        gazeX:pose.faceX,gazeY:pose.faceY,leanX:pose.glassX,leanY:pose.glassY})){
        renderer.dispose();renderer=null;delete canvas.dataset.ready;reveal();
      }
      if(renderer)canvas.dataset.ready='true';
      // Preserve the same interaction even on machines without a usable GPU.
      sprite.style.setProperty('--cobalt-face-x',String(pose.faceX));
      sprite.style.setProperty('--cobalt-face-y',String(pose.faceY));
      sprite.style.setProperty('--cobalt-glass-x',String(pose.glassX));
      sprite.style.setProperty('--cobalt-glass-y',String(pose.glassY));
      const reach=reduced?0:(size==='hero'?10:5);
      const translate=`translate(${(pose.faceX*reach).toFixed(2)}px,${(-pose.faceY*reach).toFixed(2)}px)`;
      canvas.style.transform=translate;
      // Observable pose/status, not user data. Used by actual app CI and local diagnosis.
      sprite.dataset.gazeX=pose.faceX.toFixed(3);sprite.dataset.gazeY=pose.faceY.toFixed(3);
      sprite.dataset.leanX=pose.glassX.toFixed(3);sprite.dataset.leanY=pose.glassY.toFixed(3);
      sprite.dataset.motion=media.matches?'reduced':'normal';
    };
    const tick=(stamp:number)=>{
      raf=0;
      if(disposed||!visible||document.hidden){last=0;return;}
      const dt=last?Math.min((stamp-last)/1000,.1):1/60;
      last=stamp;
      if(dirty){
        const r=sprite.getBoundingClientRect(),frame=area.getBoundingClientRect();
        const inside=active&&clientX>=frame.left&&clientX<=frame.right&&clientY>=frame.top&&clientY<=frame.bottom;
        target=inside?pointerPose(clientX-r.left-r.width/2,r.top+r.height/2-clientY,Math.min(r.width,r.height)*.46):{...neutral};
        dirty=false;
      }
      if(!media.matches)clock+=dt;
      pose=advancePose(pose,target,dt);
      const moving=poseMoving(pose,target);
      if(!moving)pose={...target};
      const interval=moving||stamp-lastMove<300?1000/60:1000/30;
      if(stamp-lastDraw>=interval-4||!moving&&media.matches){draw();lastDraw=stamp;}
      // Accessibility: no autonomous drift/blink when reduced; pointer-directed pose still works.
      if(!media.matches||moving||dirty)schedule();else last=0;
    };
    const sync=()=>{
      cancelAnimationFrame(raf);raf=0;last=0;
      const rect=sprite.getBoundingClientRect();
      visible=rect.width>0&&rect.height>0;dirty=true;
      if(!visible||document.hidden)return;
      const px=Math.min(320,Math.max(1,Math.round(Math.min(rect.width,rect.height)*Math.min(devicePixelRatio||1,2))));
      if(canvas.width!==px||canvas.height!==px){canvas.width=px;canvas.height=px;}
      draw();schedule();
    };
    const lost=(event:Event)=>{
      event.preventDefault();renderer?.dispose();renderer=null;
      delete canvas.dataset.ready;reveal();schedule();
    };
    const restored=()=>setGeneration(n=>n+1);
    const observer=typeof ResizeObserver!=='undefined'?new ResizeObserver(sync):null;
    observer?.observe(sprite);
    area.addEventListener('pointerenter',pointer);
    area.addEventListener('pointermove',pointer);
    area.addEventListener('pointerleave',reset);
    window.addEventListener('blur',reset);
    window.addEventListener('scroll',scroll,true);
    canvas.addEventListener('webglcontextlost',lost);
    canvas.addEventListener('webglcontextrestored',restored);
    document.addEventListener('visibilitychange',sync);
    window.addEventListener('resize',sync);
    media.addEventListener?.('change',sync);
    sync();
    return ()=>{
      disposed=true;cancelAnimationFrame(raf);observer?.disconnect();
      area.removeEventListener('pointerenter',pointer);
      area.removeEventListener('pointermove',pointer);
      area.removeEventListener('pointerleave',reset);
      window.removeEventListener('blur',reset);window.removeEventListener('scroll',scroll,true);
      canvas.removeEventListener('webglcontextlost',lost);
      canvas.removeEventListener('webglcontextrestored',restored);
      document.removeEventListener('visibilitychange',sync);
      window.removeEventListener('resize',sync);
      media.removeEventListener?.('change',sync);
      renderer?.dispose();delete canvas.dataset.ready;canvas.style.transform='';
    };
  },[size,generation]);
  return (
    <span ref={spriteRef} className={['hpc-cobalt-sprite','hpc-cobalt-sprite--'+size,
      shared?'hpc-sky-orb--shared':''].filter(Boolean).join(' ')}
      data-sprite-mode={thinking?'thinking':'idle'} data-renderer="webgl-ray-spheres"
      aria-hidden="true">
      <span className="hpc-cobalt-fallback"><span className="hpc-cobalt-fallback-body"><i/><i/></span></span>
      <canvas ref={canvasRef} className="hpc-cobalt-canvas"/>
    </span>
  );
}

/** Sample explicit visible geometry rather than animating normalized SVG dash offsets. */
function rimSegment(track: SVGRectElement, length: number, end: number, fraction: number) {
  const span = length * fraction;
  const steps = Math.max(2, Math.ceil(span / 5));
  const points: string[] = [];
  for (let i = 0; i <= steps; i++) {
    const distance = ((end - span + span * i / steps) % length + length) % length;
    const point = track.getPointAtLength(distance);
    points.push((i ? 'L' : 'M') + point.x.toFixed(2) + ' ' + point.y.toFixed(2));
  }
  return points.join(' ');
}

/** One traveling light around the existing composer. Keeps all controls native. */
export function ComposerLight({ active, children }: { active: boolean; children: ReactNode }) {
  const host = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const track = useRef<SVGRectElement>(null);
  const bloom = useRef<SVGPathElement>(null);
  const tail = useRef<SVGPathElement>(null);
  const head = useRef<SVGPathElement>(null);
  useEffect(() => {
    const wrapper = host.current, overlay = svg.current, guide = track.current;
    const glow = bloom.current, trail = tail.current, tip = head.current;
    if (!wrapper || !overlay || !guide || !glow || !trail || !tip) return;
    let raf = 0, start: number | null = null, length = 0, width = 0, height = 0;
    let disposed = false;
    const stop = () => {
      cancelAnimationFrame(raf); raf = 0; start = null;
      overlay.dataset.rimRunning = 'false';
    };
    const running = () => !disposed && !document.hidden &&
      wrapper.dataset.composerWaiting === 'true';
    const draw = (stamp: number) => {
      raf = 0;
      if (!running()) { stop(); return; }
      const w = overlay.clientWidth, h = overlay.clientHeight;
      if (w < 4 || h < 4) { stop(); return; }
      if (w !== width || h !== height || !length) {
        width = w; height = h;
        guide.setAttribute('width', String(w - 2));
        guide.setAttribute('height', String(h - 2));
        guide.setAttribute('rx', String(Math.min(23, (w - 2) / 2, (h - 2) / 2)));
        length = guide.getTotalLength();
      }
      if (!Number.isFinite(length) || length <= 0) { stop(); return; }
      start ??= stamp;
      const end = ((stamp - start) % 4500) / 4500 * length + length * .24;
      glow.setAttribute('d', rimSegment(guide, length, end, .24));
      trail.setAttribute('d', rimSegment(guide, length, end, .19));
      tip.setAttribute('d', rimSegment(guide, length, end, .07));
      overlay.dataset.rimRunning = 'true';
      schedule();
    };
    const schedule = () => { if (running() && !raf) raf = requestAnimationFrame(draw); };
    const sync = () => { if (running()) schedule(); else stop(); };
    // Observe only the existing waiting state, including local diagnostic toggles.
    const observer = new MutationObserver(sync);
    observer.observe(wrapper, { attributes: true, attributeFilter: ['data-composer-waiting'] });
    const resize = new ResizeObserver(sync);
    resize.observe(overlay);
    document.addEventListener('visibilitychange', sync);
    sync();
    return () => {
      disposed = true; stop(); observer.disconnect(); resize.disconnect();
      document.removeEventListener('visibilitychange', sync);
    };
  }, []);
  return (
    <div ref={host} className="hpc-composer-light" data-composer-waiting={active}>
      {children}
      <svg ref={svg} className="hpc-composer-rim" aria-hidden="true" focusable="false">
        <rect ref={track} x="1" y="1" width="0" height="0" rx="23" fill="none" stroke="none"/>
        <path ref={bloom} className="hpc-rim-bloom"/>
        <path ref={tail} className="hpc-rim-tail"/>
        <path ref={head} className="hpc-rim-head"/>
      </svg>
    </div>
  );
}
