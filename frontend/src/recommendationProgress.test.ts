import test from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { parseRecommendationProgress, watchRecommendationProgress, recommendationMessage, type RecommendationProgress } from './recommendationProgress';
import { RecommendationProgress as ProgressView } from './components/RecommendationProgress';

const progress = (state: RecommendationProgress['state'], processedCount = 0): RecommendationProgress => ({
  state, reason: null, processedCount, failedCount: 0, preferenceVersion: 2, updatedAt: null,
});
const settle = () => new Promise(resolve => setImmediate(resolve));

test('malformed recommendation status is rejected', () => {
  for (const value of [{ ...progress('queued'), state: 'success-ish' }, { ...progress('processing'), processedCount: -1 },
    { ...progress('completed'), failedCount: 1 }, { ...progress('queued'), updatedAt: 'bad-date' }]) {
    assert.throws(() => parseRecommendationProgress(value));
  }
});

test('polling refreshes actual results and stops on completion without submitting paid work', async () => {
  const queue = [progress('queued'), progress('processing', 1), progress('completed', 2)];
  const statuses: string[] = []; let refreshes = 0; let scheduled: (() => void) | undefined;
  const stop = watchRecommendationProgress({ read: async () => queue.shift()!, onUpdate: p => statuses.push(p.state),
    onResults: async () => { refreshes++; }, onError: assert.fail,
    schedule: ((fn: () => void) => { scheduled = fn; return 1; }) as unknown as typeof setTimeout,
    unschedule: (() => {}) as typeof clearTimeout });
  await settle();
  assert.equal(refreshes, 0);
  let next = scheduled!; scheduled = undefined; next(); await settle();
  assert.equal(refreshes, 1);
  next = scheduled!; scheduled = undefined; next(); await settle();
  assert.deepEqual(statuses, ['queued', 'processing', 'completed']);
  assert.equal(refreshes, 2);
  assert.equal(scheduled, undefined);
  stop();
});

test('identity change aborts pending status and prevents stale user state or results', async () => {
  let finish!: (p: RecommendationProgress) => void; let signal!: AbortSignal;
  const stop = watchRecommendationProgress({ read: value => { signal = value; return new Promise(resolve => { finish = resolve; }); },
    onUpdate: () => assert.fail('stale status'), onResults: async () => assert.fail('stale results'), onError: () => assert.fail('stale error') });
  stop(); finish(progress('completed', 2)); await settle();
  assert.equal(signal.aborted, true);
});

test('blocked jobs and failed status requests stop polling instead of spinning forever', async () => {
  for (const { read, expectedErrors } of [
    { read: async () => ({ ...progress('blocked'), reason: 'worker_scope_mismatch' }), expectedErrors: 0 },
    { read: async (): Promise<RecommendationProgress> => { throw Error('offline'); }, expectedErrors: 1 },
  ]) {
    let errors = 0;
    const stop = watchRecommendationProgress({ read, onUpdate: () => {}, onResults: async () => {}, onError: () => { errors++; },
      schedule: (() => { assert.fail('terminal state must not poll'); }) as unknown as typeof setTimeout });
    await settle(); stop();
    assert.equal(errors, expectedErrors);
  }
});

test('long-running queue becomes unknown, never fabricated completed state', async () => {
  let clock = 0; let error = ''; const statuses: string[] = [];
  const stop = watchRecommendationProgress({ read: async () => { clock = 10; return progress('queued'); },
    onUpdate: p => statuses.push(p.state), onResults: async () => {}, onError: value => { error = value; }, maxWait: 5, now: () => clock,
    schedule: (() => { assert.fail('timed-out polling must stop'); }) as unknown as typeof setTimeout });
  await settle(); stop(); assert.deepEqual(statuses, ['queued']); assert.match(error, /오래/);
});

test('selected loader is exposed only for active work and stopped/completed states remain truthful', () => {
  const loading = renderToStaticMarkup(createElement(ProgressView, { progress: progress('processing') }));
  assert.match(loading, /role="status"/); assert.match(loading, /aria-live="polite"/); assert.match(loading, /hw-recommendation-loader/);
  for (const state of ['completed', 'blocked', 'failed', 'idle'] as const) {
    const p = { ...progress(state), reason: state === 'blocked' ? 'worker_scope_mismatch' : null };
    const html = renderToStaticMarkup(createElement(ProgressView, { progress: p }));
    assert.doesNotMatch(html, /hw-recommendation-loader/);
    if (state === 'blocked') assert.match(html, /처리 대상으로 설정되어 있지/);
  }
  const partial = recommendationMessage({ ...progress('completed', 3), failedCount: 1 });
  assert.match(partial.title, /일부/); assert.match(partial.detail, /1건은 분석하지 못/);
});
