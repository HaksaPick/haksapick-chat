import { orbParticles, orbitPoint, projectOrbPoint, type OrbSize, type OrbPoint } from './orbGeometry.ts';

const BEAD_COLORS = ['#85d9ff', '#58baf4', '#f8ffff'] as const;

/**
 * Draw a soft translucent center and three tilted orbits, then draw each
 * particle as a round pearl. Back-to-front ordering suggests real 3D depth.
 */
export function drawSkyOrb(
  ctx: CanvasRenderingContext2D,
  diameter: number,
  phase: number,
  size: OrbSize,
  thinking: boolean,
): void {
  if (diameter <= 0) return;
  const mid = diameter / 2;
  const coreRadius = diameter * 0.234;
  ctx.clearRect(0, 0, diameter, diameter);

  const halo = ctx.createRadialGradient(mid, mid, coreRadius * 0.25, mid, mid, coreRadius * 1.95);
  halo.addColorStop(0, thinking ? 'rgba(136,218,255,.19)' : 'rgba(159,226,255,.13)');
  halo.addColorStop(1, 'rgba(122,198,250,0)');
  ctx.beginPath();
  ctx.arc(mid, mid, coreRadius * 1.94, 0, Math.PI * 2);
  ctx.fillStyle = halo;
  ctx.fill();

  drawOrbitPaths(ctx, diameter, phase, false);
  const dots = orbParticles(phase, size).sort((a, b) => a.z - b.z);
  for (const dot of dots) if (dot.z < 0) drawPearl(ctx, diameter, dot, thinking);

  const ball = ctx.createRadialGradient(
    mid - coreRadius * 0.33, mid - coreRadius * 0.36, coreRadius * 0.07,
    mid, mid, coreRadius * 1.05,
  );
  ball.addColorStop(0, '#ffffff');
  ball.addColorStop(0.25, '#ecfbff');
  ball.addColorStop(0.57, '#c0efff');
  ball.addColorStop(0.86, thinking ? '#72c8f5' : '#8dd5fb');
  ball.addColorStop(1, '#5aacec');
  ctx.save();
  ctx.shadowColor = thinking ? 'rgba(76,172,248,.43)' : 'rgba(85,174,240,.24)';
  ctx.shadowBlur = diameter * (thinking ? 0.16 : 0.095);
  ctx.beginPath();
  ctx.arc(mid, mid, coreRadius, 0, Math.PI * 2);
  ctx.fillStyle = ball;
  ctx.fill();
  ctx.restore();

  ctx.beginPath();
  ctx.arc(mid, mid, coreRadius - 0.35, 0, Math.PI * 2);
  ctx.strokeStyle = 'rgba(255,255,255,.68)';
  ctx.lineWidth = Math.max(0.45, diameter * 0.008);
  ctx.stroke();

  ctx.save();
  ctx.translate(mid - coreRadius * 0.27, mid - coreRadius * 0.35);
  ctx.rotate(-0.5);
  ctx.scale(1.15, 0.56);
  ctx.beginPath();
  ctx.arc(0, 0, coreRadius * 0.45, 0, Math.PI * 2);
  const shine = ctx.createRadialGradient(0, 0, 0, 0, 0, coreRadius * 0.45);
  shine.addColorStop(0, 'rgba(255,255,255,.80)');
  shine.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = shine;
  ctx.fill();
  ctx.restore();

  drawOrbitPaths(ctx, diameter, phase, true);
  for (const dot of dots) if (dot.z >= 0) drawPearl(ctx, diameter, dot, thinking);
}

function drawOrbitPaths(
  ctx: CanvasRenderingContext2D,
  diameter: number,
  phase: number,
  front: boolean,
): void {
  for (let orbit = 0; orbit < 3; orbit++) {
    ctx.beginPath();
    let drawing = false;
    const steps = 90;
    for (let step = 0; step <= steps; step++) {
      const dot = orbitPoint(orbit, step / steps, phase);
      const inHalf = front ? dot.z >= 0 : dot.z < 0;
      if (!inHalf) { drawing = false; continue; }
      const p = projectOrbPoint(dot, diameter);
      if (!drawing) ctx.moveTo(p.x, p.y);
      else ctx.lineTo(p.x, p.y);
      drawing = true;
    }
    ctx.strokeStyle = orbit === 1
      ? (front ? 'rgba(84,175,241,.27)' : 'rgba(111,190,238,.13)')
      : (front ? 'rgba(140,214,248,.31)' : 'rgba(162,221,247,.12)');
    ctx.lineWidth = Math.max(0.48, diameter * (front ? 0.009 : 0.006));
    ctx.lineCap = 'round';
    ctx.stroke();
  }
}

function drawPearl(
  ctx: CanvasRenderingContext2D,
  diameter: number,
  dot: OrbPoint,
  thinking: boolean,
): void {
  const p = projectOrbPoint(dot, diameter);
  const radius = p.radius * (thinking ? 1.11 : 1);
  ctx.save();
  ctx.globalAlpha = p.alpha;
  ctx.shadowBlur = radius * (thinking ? 3.7 : 2.2);
  ctx.shadowColor = thinking ? '#63bdf9' : '#9cdeff';
  ctx.beginPath();
  ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
  ctx.fillStyle = BEAD_COLORS[dot.tint] ?? BEAD_COLORS[0];
  ctx.fill();
  ctx.shadowBlur = 0;
  if (radius > 0.9) {
    ctx.beginPath();
    ctx.arc(p.x - radius * 0.28, p.y - radius * 0.28, Math.max(0.24, radius * 0.30), 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(255,255,255,.82)';
    ctx.fill();
  }
  ctx.restore();
}
