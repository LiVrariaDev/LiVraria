// 会話の推薦の本の分け方（node --test。依存なし）
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { splitRecommendedBooks } from '../src/services/books.js';

test('枠付きの本を選書、枠のない本をほかに見つかった本にする', () => {
  const books = [
    { title: 'A', recommendation_slot: 'ど真ん中' },
    { title: 'B', recommendation_slot: '少し外す' },
    { title: 'C', recommendation_slot: '意外な1冊' },
    { title: 'D', recommendation_slot: null },
    { title: 'E', recommendation_slot: null },
  ];
  const { picks, others } = splitRecommendedBooks(books);
  assert.deepEqual(picks.map((b) => b.title), ['A', 'B', 'C']);
  assert.deepEqual(others.map((b) => b.title), ['D', 'E']);
});

test('枠のない本だけ（v1）のときは、全部を選書として今までどおり出す', () => {
  const { picks, others } = splitRecommendedBooks([{ title: 'A' }, { title: 'B' }]);
  assert.deepEqual(picks.map((b) => b.title), ['A', 'B']);
  assert.deepEqual(others, []);
});

test('空や不正な値', () => {
  assert.deepEqual(splitRecommendedBooks(undefined), { picks: [], others: [] });
  assert.deepEqual(splitRecommendedBooks([]), { picks: [], others: [] });
});
