// ログイン画面の見た目がメイン画面と合っていることを、ソースの文字列で確かめる（Vue は node --test で描画できないため）
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const login = readFileSync(new URL('../src/components/Login.vue', import.meta.url), 'utf8');

test('ログイン画面は紫〜ピンクのグラデーションとぼかした丸を使わない', () => {
  for (const s of ['animate-blob', 'from-indigo', 'via-purple', 'to-pink', '@keyframes blob']) {
    assert.ok(!login.includes(s), s);
  }
});

test('ログイン画面の背景はメイン画面と同じ写真に濃い紺の半透明を重ねる', () => {
  assert.ok(login.includes("url('/bg.jpg"));
  assert.ok(login.includes('rgba(10, 20, 40, 0.6)'));
});
