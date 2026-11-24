import test from 'node:test';
import assert from 'node:assert/strict';
import { createSpriteRenderer } from './cobaltRenderer.ts';
import { advancePose, neutral, pointerPose, poseMoving } from './cobaltMotion.ts';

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

test('direction is angle-based, bounded and independent for face and glass', () => {
  const right=pointerPose(200,0,50), left=pointerPose(-200,0,50), up=pointerPose(0,200,50);
  assert.equal(right.faceX,1);assert.equal(left.faceX,-1);assert.equal(up.faceY,1);
  assert.deepEqual(pointerPose(0,0,50),neutral);
  assert.deepEqual(pointerPose(1,1,0),neutral);
  const step=advancePose(neutral,right,.09);
  assert.ok(step.faceX>step.glassX && step.faceX>.6 && step.glassX<.3);
  assert.ok(poseMoving(step,right));
  let result=step;
  for(let i=0;i<100;i++)result=advancePose(result,neutral,.05);
  assert.equal(poseMoving(result,neutral),false);
});
