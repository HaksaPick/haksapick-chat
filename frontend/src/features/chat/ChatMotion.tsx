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
