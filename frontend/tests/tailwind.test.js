// Tailwind をビルド時に作る方式（v4）にしたことを、ソースの文字列で確かめる
// CDN 版（v3）はブラウザの中で CSS を作り続けて重く、会場のネットワークがないと見た目が崩れるため使わない
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const root = new URL('..', import.meta.url).pathname;
const read = (p) => readFileSync(join(root, p), 'utf8');

const sourceFiles = (dir) => readdirSync(join(root, dir)).flatMap((name) => {
  const p = join(dir, name);
  if (statSync(join(root, p)).isDirectory()) return sourceFiles(p);
  return /\.(vue|js)$/.test(name) ? [p] : [];
});

test('index.html は Tailwind の CDN を読み込まない', () => {
  assert.ok(!read('index.html').includes('cdn.tailwindcss.com'));
});

test('CSS は v4 の書き方で Tailwind を読み込む', () => {
  const css = read('src/assets/main.css');
  assert.ok(css.includes('@import "tailwindcss";'));
  assert.ok(!css.includes('@tailwind '));
});

test('v3 にしかないクラス、v4 で意味が変わったクラスを使わない', () => {
  // v3 → v4: shadow-sm → shadow-xs、shadow → shadow-sm、rounded-sm → rounded-xs、rounded → rounded-sm、
  // backdrop-blur-sm → backdrop-blur-xs、backdrop-blur → backdrop-blur-sm、outline-none → outline-hidden、bg-opacity-* → bg-色/数値
  // shadow-sm などは v4 の名前と見分けがつかないため、v4 で消えたもの（*-opacity-*）と、
  // 名前が残って意味が変わったもの（outline-none: v3 は透明な枠線、v4 は枠線なし）だけを確かめる
  const removed = /(?<=[\s"'`:])(bg-opacity-\d+|text-opacity-\d+|border-opacity-\d+|outline-none)(?=[\s"'`])/;
  for (const file of sourceFiles('src')) {
    const m = read(file).match(removed);
    assert.equal(m, null, `${file}: ${m && m[1]}`);
  }
});
