import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react';
import { createSpriteRenderer } from './cobaltRenderer.ts';

/** Real-time ray-traced spherical glass character. No external assets. */
export function CobaltSprite({ size = 'hero', thinking = false, shared = false }: {
  size?: 'hero' | 'thinking'; thinking?: boolean; shared?: boolean;
}) {
  const canvasRef=useRef<HTMLCanvasElement>(null);
  const gaze=useRef({ x:0,y:0 });
  const time=useRef(0);
  const currentThinking=useRef(thinking);
  const [generation,setGeneration]=useState(0);
  useEffect(()=>{currentThinking.current=thinking;},[thinking]);
  function pointer(event: PointerEvent<HTMLSpanElement>) {
    if(event.pointerType==='touch')return;
    const rect=event.currentTarget.getBoundingClientRect();
    if(!rect.width||!rect.height)return;
    const clamp=(n:number)=>Math.max(-1,Math.min(1,n));
    gaze.current={x:clamp((event.clientX-rect.left)/rect.width*2-1),
      y:clamp(1-(event.clientY-rect.top)/rect.height*2)};
  }
  useEffect(()=>{
    const canvas=canvasRef.current;
    if(!canvas)return;
    let renderer: ReturnType<typeof createSpriteRenderer>=null;
    try{renderer=createSpriteRenderer(canvas);}catch{return;}
    if(!renderer)return;
    const media=window.matchMedia('(prefers-reduced-motion: reduce)');
    let raf=0,last=0,stopped=false,x=0,y=0,visible=false;
    const draw=()=>{
      const rendered=renderer?.draw({time:media.matches?0:time.current,thinking:currentThinking.current,
        gazeX:media.matches?0:x,gazeY:media.matches?0:y});
      if (!rendered) {
        stopped=true;cancelAnimationFrame(raf);delete canvas.dataset.ready;
        renderer?.dispose();return false;
      }
      canvas.dataset.ready='true';return true;
    };
    const tick=(stamp:number)=>{
      if(stopped)return;
      if(last)time.current+=Math.min((stamp-last)/1000,.05);
      last=stamp;x+=(gaze.current.x-x)*.13;y+=(gaze.current.y-y)*.13;
      if(draw())raf=requestAnimationFrame(tick);
    };
    const sync=()=>{
      cancelAnimationFrame(raf);last=0;
      const rect=canvas.getBoundingClientRect();
      visible=rect.width>0&&rect.height>0;
      if(stopped||!visible)return;
      const px=Math.min(320,Math.max(1,Math.round(Math.min(rect.width,rect.height)*Math.min(devicePixelRatio||1,2))));
      if(canvas.width!==px||canvas.height!==px){canvas.width=px;canvas.height=px;}
      if(!draw())return;
      if(!document.hidden&&!media.matches)raf=requestAnimationFrame(tick);
    };
    const lost=(event:Event)=>{
      event.preventDefault();stopped=true;cancelAnimationFrame(raf);delete canvas.dataset.ready;
    };
    const restored=()=>setGeneration(n=>n+1);
    const observer=typeof ResizeObserver!=='undefined'?new ResizeObserver(sync):null;
    observer?.observe(canvas);
    canvas.addEventListener('webglcontextlost',lost);
    canvas.addEventListener('webglcontextrestored',restored);
    document.addEventListener('visibilitychange',sync);
    window.addEventListener('resize',sync);
    media.addEventListener?.('change',sync);
    sync();
    return ()=>{
      stopped=true;cancelAnimationFrame(raf);observer?.disconnect();
      canvas.removeEventListener('webglcontextlost',lost);
      canvas.removeEventListener('webglcontextrestored',restored);
      document.removeEventListener('visibilitychange',sync);
      window.removeEventListener('resize',sync);
      media.removeEventListener?.('change',sync);
      renderer?.dispose();delete canvas.dataset.ready;
    };
  },[size,generation]);
  return (
    <span className={['hpc-cobalt-sprite','hpc-cobalt-sprite--'+size,
      shared?'hpc-sky-orb--shared':''].filter(Boolean).join(' ')}
      data-sprite-mode={thinking?'thinking':'idle'} data-renderer="webgl-ray-spheres"
      aria-hidden="true" onPointerMove={pointer} onPointerLeave={()=>{gaze.current={x:0,y:0};}}>
      <span className="hpc-cobalt-fallback"><span className="hpc-cobalt-fallback-body"><i/><i/></span></span>
      <canvas ref={canvasRef} className="hpc-cobalt-canvas"/>
    </span>
  );
}

/** One traveling light around the existing composer. Keeps all controls native. */
export function ComposerLight({ active, children }: { active: boolean; children: ReactNode }) {
  return (
    <div className="hpc-composer-light" data-composer-waiting={active}>
      {children}
      <svg className="hpc-composer-rim" aria-hidden="true" focusable="false">
        <rect className="hpc-rim-bloom" pathLength="100" rx="23" strokeDasharray="24 76"/>
        <rect className="hpc-rim-tail" pathLength="100" rx="23" strokeDasharray="19 81"/>
        <rect className="hpc-rim-head" pathLength="100" rx="23" strokeDasharray="7 93"/>
      </svg>
    </div>
  );
}
