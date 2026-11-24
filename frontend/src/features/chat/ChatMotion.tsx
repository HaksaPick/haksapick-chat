import { useRef, type PointerEvent, type ReactNode } from 'react';

/** Original lightweight CSS interpretation of a glass capsule character.
 * Decorative only: no input, network, or animation-frame loop.
 */
export function CobaltSprite({ size = 'hero', thinking = false, shared = false }: {
  size?: 'hero' | 'thinking'; thinking?: boolean; shared?: boolean;
}) {
  const frame = useRef<HTMLSpanElement>(null);
  function gaze(event: PointerEvent<HTMLSpanElement>) {
    const el = frame.current;
    if (!el || event.pointerType === 'touch') return;
    const rect = el.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const clamp = (n: number) => Math.max(-1, Math.min(1, n));
    el.style.setProperty('--gaze-x', clamp((event.clientX - rect.left) / rect.width * 2 - 1).toFixed(3));
    el.style.setProperty('--gaze-y', clamp((event.clientY - rect.top) / rect.height * 2 - 1).toFixed(3));
  }
  function reset() {
    frame.current?.style.removeProperty('--gaze-x');
    frame.current?.style.removeProperty('--gaze-y');
  }
  return (
    <span ref={frame} className={['hpc-cobalt-sprite', 'hpc-cobalt-sprite--' + size,
      shared ? 'hpc-sky-orb--shared' : ''].filter(Boolean).join(' ')}
      data-sprite-mode={thinking ? 'thinking' : 'idle'} aria-hidden="true"
      onPointerMove={gaze} onPointerLeave={reset}>
      <span className="hpc-cobalt-float">
        <span className="hpc-cobalt-glass">
          <span className="hpc-cobalt-creature">
            <span className="hpc-cobalt-eyes"><i/><i/></span>
          </span>
          <span className="hpc-cobalt-frost"/>
          <span className="hpc-cobalt-reflection"/>
        </span>
      </span>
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
