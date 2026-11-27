import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

test('SVG verification accepts CRLF but rejects changed graph data', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'evidence-svg-'));
  try {
    fs.mkdirSync(path.join(tmp, 'scripts'));
    fs.copyFileSync(path.join(root, 'scripts/render_evidence.mjs'),
      path.join(tmp, 'scripts/render_evidence.mjs'));
    fs.mkdirSync(path.join(tmp, 'docs'));
    fs.cpSync(path.join(root, 'docs/experiments'), path.join(tmp, 'docs/experiments'), { recursive: true });
    fs.cpSync(path.join(root, 'docs/figures'), path.join(tmp, 'docs/figures'), { recursive: true });
    const check = () => spawnSync(process.execPath,
      [path.join(tmp, 'scripts/render_evidence.mjs'), '--check'], { encoding: 'utf8' });
    const initial = check();
    assert.equal(initial.status, 0, initial.stderr);
    const svg = path.join(tmp, 'docs/figures/dialogue-development.svg');
    const lf = fs.readFileSync(svg, 'utf8').replace(/\r\n/g, '\n');
    fs.writeFileSync(svg, lf.replace(/\n/g, '\r\n'), 'utf8');
    const crlf = check();
    assert.equal(crlf.status, 0, crlf.stderr);
    assert.ok(lf.includes('93.8% (15/16)'));
    fs.writeFileSync(svg, lf.replace('93.8% (15/16)', '90.0% (15/16)'), 'utf8');
    const changed = check();
    assert.notEqual(changed.status, 0);
    assert.match(changed.stderr, /stale_figure:dialogue-development/);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});
