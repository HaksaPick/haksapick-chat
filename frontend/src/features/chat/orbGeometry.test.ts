import test from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { drawSkyOrb } from './drawSkyOrb.ts';
import { orbitPoint, orbParticles, projectOrbPoint } from './orbGeometry.ts';
import { SkyOrb } from './SkyOrb.tsx';

test('3D pearl orbits continuously rotate rather than moving a static gradient', () => {
  const before = orbitPoint(0, 0.125, 0);
  const after = orbitPoint(0, 0.125, 0.5);
  assert.ok(Math.hypot(before.x - after.x, before.y - after.y, before.z - after.z) > 0.05);
  assert.notDeepEqual(orbParticles(0, 'hero'), orbParticles(1, 'hero'));
});

test('the small launcher has fewer particles than the center and loading orbs', () => {
  assert.equal(orbParticles(0, 'launcher').length, 38);
  assert.equal(orbParticles(0, 'hero').length, 93);
  assert.equal(orbParticles(0, 'thinking').length, 93);
});

test('3D projection is finite, bounded and nearer pearls appear larger/brighter', () => {
  for (const phase of [0, 1.2, 23.4, 100]) {
    for (const size of ['launcher', 'hero', 'thinking'] as const) {
      const diameter = size === 'launcher' ? 35 : 112;
      for (const particle of orbParticles(phase, size)) {
        const p = projectOrbPoint(particle, diameter);
        assert.ok(Number.isFinite(p.x) && Number.isFinite(p.y));
        assert.ok(p.x >= 0 && p.x <= diameter, 'x remains in orb canvas');
        assert.ok(p.y >= 0 && p.y <= diameter, 'y remains in orb canvas');
        assert.ok(p.radius > 0 && p.alpha > 0 && p.alpha <= 1);
      }
    }
  }
  const front = projectOrbPoint({ ...orbitPoint(0, 0, 0), z: 0.3 }, 112);
  const back = projectOrbPoint({ ...orbitPoint(0, 0, 0), z: -0.3 }, 112);
  assert.ok(front.radius > back.radius);
  assert.ok(front.alpha > back.alpha);
});

test('real Canvas renderer draws orbital paths and dozens of circular pearls', () => {
  let arcs = 0;
  let strokes = 0;
  const gradient = { addColorStop: () => undefined };
  const ctx = new Proxy<Record<string, unknown>>({}, {
    get(_, name) {
      if (name === 'createRadialGradient') return () => gradient;
      if (name === 'arc') return () => { arcs++; };
      if (name === 'stroke') return () => { strokes++; };
      return () => undefined;
    },
    set() { return true; },
  }) as unknown as CanvasRenderingContext2D;
  drawSkyOrb(ctx, 112, 0.4, 'hero', true);
  assert.ok(arcs > 90, 'renderer paints the core and individual beads');
  assert.equal(strokes, 7, 'six orbit half-paths plus the glass outline');
});

test('SkyOrb includes a lightweight canvas, fallback and stable transition marker', () => {
  const html = renderToStaticMarkup(createElement(SkyOrb, {
    size: 'thinking', thinking: true, shared: true,
  }));
  assert.match(html, /data-renderer="canvas-particles"/);
  assert.match(html, /<canvas[^>]*class="hpc-sky-orb__canvas"/);
  assert.match(html, /hpc-sky-orb__fallback/);
  assert.match(html, /hpc-sky-orb--active/);
  assert.match(html, /hpc-sky-orb--shared/);
  assert.match(html, /aria-hidden="true"/);
});
