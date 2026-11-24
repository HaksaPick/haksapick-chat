import test from 'node:test';
import assert from 'node:assert/strict';
import { createSpriteRenderer } from './cobaltRenderer.ts';

const frame = { time: 0, thinking: false, gazeX: 0, gazeY: 0 };
function fakeContext(options: { compile?: boolean; link?: boolean; drawThrows?: boolean; lost?: boolean } = {}) {
  const deleted: string[] = [];
  let draws = 0;
  const noop = () => undefined;
  const gl = {
    VERTEX_SHADER: 1, FRAGMENT_SHADER: 2, COMPILE_STATUS: 3, LINK_STATUS: 4,
    ARRAY_BUFFER: 5, STATIC_DRAW: 6, FLOAT: 7, TRIANGLE_STRIP: 8,
    createShader: () => ({}), createProgram: () => ({}), createBuffer: () => ({}),
    deleteShader: () => { deleted.push('shader'); }, deleteProgram: () => { deleted.push('program'); },
    deleteBuffer: () => { deleted.push('buffer'); },
    shaderSource: noop, compileShader: noop, getShaderParameter: () => options.compile !== false,
    attachShader: noop, linkProgram: noop, getProgramParameter: () => options.link !== false,
    useProgram: noop, bindBuffer: noop, bufferData: noop, getAttribLocation: () => 0,
    enableVertexAttribArray: noop, vertexAttribPointer: noop, getUniformLocation: () => ({}),
    viewport: noop, uniform2f: noop, uniform1f: noop,
    isContextLost: () => Boolean(options.lost),
    drawArrays: () => { if (options.drawThrows) throw Error('GPU failure'); draws++; },
  };
  const canvas = { width: 112, height: 112, getContext: () => gl } as unknown as HTMLCanvasElement;
  return { canvas, deleted, draws: () => draws };
}

test('unsupported or throwing context creation returns a safe fallback', () => {
  for (const getContext of [() => null, () => { throw Error('GPU disabled'); }]) {
    assert.equal(createSpriteRenderer({ getContext } as unknown as HTMLCanvasElement), null);
  }
});
test('failed shader compilation or linking frees allocated GPU resources', () => {
  for (const options of [{ compile: false }, { link: false }]) {
    const gpu = fakeContext(options);
    assert.equal(createSpriteRenderer(gpu.canvas), null);
    assert.deepEqual(gpu.deleted.sort(), ['buffer', 'program', 'shader', 'shader']);
  }
});
test('draw and cleanup succeed; repeated disposal cannot delete twice', () => {
  const gpu = fakeContext();
  const renderer = createSpriteRenderer(gpu.canvas);
  assert.ok(renderer);
  assert.equal(renderer.draw(frame), true);
  assert.equal(gpu.draws(), 1);
  renderer.dispose();
  renderer.dispose();
  assert.equal(renderer.draw(frame), false);
  assert.deepEqual(gpu.deleted.sort(), ['buffer', 'program', 'shader', 'shader']);
});
test('lost context or draw exception is not reported as a successful frame', () => {
  for (const options of [{ lost: true }, { drawThrows: true }]) {
    const gpu = fakeContext(options);
    const renderer = createSpriteRenderer(gpu.canvas);
    assert.ok(renderer);
    assert.equal(renderer.draw(frame), false);
    renderer.dispose();
    assert.equal(gpu.deleted.length, 4);
  }
});
