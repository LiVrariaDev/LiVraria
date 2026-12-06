import { test } from 'node:test';
import assert from 'node:assert/strict';
import { releaseVideo } from '../src/utils/releaseVideo.js';

test('止めてから src を外し、load で空にする', () => {
  const calls = [];
  const video = {
    pause() { calls.push('pause'); },
    removeAttribute(name) { calls.push(`remove:${name}`); },
    load() { calls.push('load'); },
  };
  releaseVideo(video);
  assert.deepEqual(calls, ['pause', 'remove:src', 'load']);
});

test('video がなければ何もしない', () => {
  assert.doesNotThrow(() => releaseVideo(null));
});
