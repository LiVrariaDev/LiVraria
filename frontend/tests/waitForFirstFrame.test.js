import { test } from 'node:test';
import assert from 'node:assert/strict';
import { waitForFirstFrame } from '../src/utils/waitForFirstFrame.js';

test('requestVideoFrameCallback のフレームを待つ', async () => {
  let callback;
  const video = {
    requestVideoFrameCallback(fn) { callback = fn; return 1; },
    cancelVideoFrameCallback() {},
  };
  let finished = false;
  const waiting = waitForFirstFrame(video).then(() => { finished = true; });
  await Promise.resolve();
  assert.equal(finished, false);
  callback();
  await waiting;
  assert.equal(finished, true);
});

test('requestVideoFrameCallback がなければ playing を待つ', async () => {
  let callback;
  const video = {
    addEventListener(name, fn, options) {
      assert.equal(name, 'playing');
      assert.deepEqual(options, { once: true });
      callback = fn;
    },
    removeEventListener(name, fn) {
      assert.equal(name, 'playing');
      assert.equal(fn, callback);
    },
  };
  let finished = false;
  const waiting = waitForFirstFrame(video).then(() => { finished = true; });
  await Promise.resolve();
  assert.equal(finished, false);
  callback();
  await waiting;
  assert.equal(finished, true);
});

test('フレームもイベントも来なければタイムアウトする', async () => {
  let removed = false;
  const video = {
    addEventListener() {},
    removeEventListener() { removed = true; },
  };
  await waitForFirstFrame(video, 10);
  assert.equal(removed, true);
});
