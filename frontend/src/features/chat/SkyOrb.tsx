import { useEffect, useRef } from 'react';
import { drawSkyOrb } from './drawSkyOrb.ts';
import type { OrbSize } from './orbGeometry.ts';

export type SkyOrbSize = OrbSize;

/**
 * HaksaPick's friendly orbiting-particle orb.
 * Canvas 2D keeps the 36px launcher lightweight; its CSS fallback still draws
 * a static globe when Canvas/animation APIs are unavailable.
 */
export function SkyOrb({ size = 'hero', thinking = false, shared = false }: {
  size?: SkyOrbSize;
  thinking?: boolean;
  shared?: boolean;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const phaseRef = useRef(0);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return;

    const media = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    let animationFrame = 0;
    let lastTimestamp = 0;
    let diameter = 0;
    let disposed = false;

    function paint() {
      if (!ctx || diameter <= 0) return;
      drawSkyOrb(ctx, diameter, phaseRef.current, size, thinking);
    }

    function resize() {
      if (!canvas || !ctx) return;
      const bounds = canvas.getBoundingClientRect();
      diameter = Math.min(bounds.width, bounds.height);
      if (diameter <= 0) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const px = Math.max(1, Math.round(diameter * dpr));
      if (canvas.width !== px || canvas.height !== px) {
        canvas.width = px;
        canvas.height = px;
      }
      ctx.setTransform(px / diameter, 0, 0, px / diameter, 0, 0);
      paint();
    }

    function tick(timestamp: number) {
      if (disposed) return;
      if (lastTimestamp !== 0) {
        const elapsed = Math.min((timestamp - lastTimestamp) / 1000, 0.05);
        // Faster when waiting for a reply, without resetting the orbit phase.
        phaseRef.current += elapsed * (thinking ? 1.09 : 0.31);
      }
      lastTimestamp = timestamp;
      paint();
      animationFrame = window.requestAnimationFrame(tick);
    }

    function syncAnimation() {
      window.cancelAnimationFrame(animationFrame);
      animationFrame = 0;
      lastTimestamp = 0;
      resize(); // Static frame stays visible for reduced motion / hidden tabs.
      if (!document.hidden && !media?.matches && diameter > 0) {
        animationFrame = window.requestAnimationFrame(tick);
      }
    }

    const observer = typeof ResizeObserver !== 'undefined'
      ? new ResizeObserver(() => { syncAnimation(); }) : null;
    observer?.observe(canvas);
    window.addEventListener('resize', syncAnimation);
    document.addEventListener('visibilitychange', syncAnimation);
    media?.addEventListener?.('change', syncAnimation);
    syncAnimation();

    return () => {
      disposed = true;
      window.cancelAnimationFrame(animationFrame);
      observer?.disconnect();
      window.removeEventListener('resize', syncAnimation);
      document.removeEventListener('visibilitychange', syncAnimation);
      media?.removeEventListener?.('change', syncAnimation);
    };
  }, [size, thinking]);

  return (
    <span
      className={[
        'hpc-sky-orb',
        'hpc-sky-orb--' + size,
        thinking ? 'hpc-sky-orb--active' : '',
        shared ? 'hpc-sky-orb--shared' : '',
      ].filter(Boolean).join(' ')}
      data-orb-mode={thinking ? 'thinking' : 'idle'}
      data-renderer="canvas-particles"
      aria-hidden="true"
    >
      <span className="hpc-sky-orb__fallback" />
      <canvas className="hpc-sky-orb__canvas" ref={canvasRef} />
    </span>
  );
}
