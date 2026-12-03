// 図書館の選択肢と貸出状況の整形の検証（node --test。依存なし）
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { buildLibrarySystems, summarizeAvailability, statusClass, availabilityPrecheck } from '../src/services/libraries.js';
import { toIsbn10, calilBookUrl, calilLibraryUrl } from '../src/services/calil.js';

// カーリルの図書館 API の形（必要な項目だけ）
const LIBS = [
  { systemid: 'Shizuoka_Numazu', systemname: '沼津市立図書館', libkey: '移動', formal: '沼津市立図書館 移動図書館', category: 'BM' },
  { systemid: 'Shizuoka_Numazu', systemname: '沼津市立図書館', libkey: '本館', formal: '沼津市立図書館', category: 'LARGE' },
  { systemid: 'Shizuoka_Numazu', systemname: '沼津市立図書館', libkey: '戸田', formal: '沼津市立図書館 戸田分館', category: 'SMALL' },
  { systemid: 'Shizuoka_Nagaizumi', systemname: '長泉町立図書館', libkey: '図書館', formal: '長泉町立図書館', category: 'MEDIUM' },
  { systemid: 'Shizuoka_Mobile', systemname: '移動だけの町', libkey: 'BM', formal: '移動図書館', category: 'BM' },
  { systemid: 'Univ_Shizuoka', systemname: '静岡大学', libkey: '附属図書館', formal: '静岡大学附属図書館', category: 'UNIV' },
  { systemid: 'Special_Shizuoka_X', systemname: '専門', libkey: 'X', formal: '専門図書館', category: 'SPECIAL' },
];

test('選択肢はシステム単位で、代表館の名前と補足を表示する', () => {
  const systems = buildLibrarySystems(LIBS);
  // 並びは localeCompare('ja')（漢字は読みではなく文字コード順になる。今までの一覧と同じ）
  assert.deepEqual(systems.map((s) => s.name), ['沼津市立図書館', '長泉町立図書館']);
  const numazu = systems.find((s) => s.systemid === 'Shizuoka_Numazu');
  assert.equal(numazu.name, '沼津市立図書館');
  assert.equal(numazu.systemName, '沼津市立図書館');
  assert.equal(numazu.branchCount, 2);
  assert.equal(numazu.label, '沼津市立図書館・ほか 1 館');
  assert.equal(systems.find((s) => s.systemid === 'Shizuoka_Nagaizumi').label, '長泉町立図書館');
  assert.deepEqual(numazu.libkeys, ['本館', '戸田']);
  assert.deepEqual(numazu.mobileLibkeys, ['移動']);
});

test('移動図書館だけのシステムと専門図書館は出さない', () => {
  const ids = buildLibrarySystems(LIBS).map((s) => s.systemid);
  assert.ok(!ids.includes('Shizuoka_Mobile'));
  assert.ok(!ids.includes('Special_Shizuoka_X'));
});

test('大学図書館は切り替えがオンのときだけ出す', () => {
  assert.ok(!buildLibrarySystems(LIBS).some((s) => s.isUniversity));
  const withUniv = buildLibrarySystems(LIBS, { includeUniversity: true });
  const univ = withUniv.find((s) => s.systemid === 'Univ_Shizuoka');
  assert.equal(univ.name, '静岡大学附属図書館');
  assert.equal(univ.isUniversity, true);
});

test('代表館は規模、中央、名前の順に選び、入力順に依存しない', () => {
  const branches = [
    { systemid: 'X', systemname: '自治体', libkey: '移動', formal: '中央移動図書館', category: 'BM' },
    { systemid: 'X', systemname: '自治体', libkey: '中', formal: '中央中規模図書館', category: 'MEDIUM' },
    { systemid: 'X', systemname: '自治体', libkey: '大', formal: '大型図書館', category: 'LARGE' },
    { systemid: 'X', systemname: '自治体', libkey: '中央B', formal: '中央図書館B', category: 'LARGE' },
    { systemid: 'X', systemname: '自治体', libkey: '中央A', formal: '中央図書館A', category: 'LARGE' },
  ];
  for (const input of [branches, [...branches].reverse()]) {
    const system = buildLibrarySystems(input)[0];
    assert.equal(system.name, '中央図書館A');
    assert.equal(system.branchCount, 4);
    assert.equal(system.label, '自治体・ほか 3 館');
  }
});

test('正式名称がない場合は自治体名、さらにない場合は systemid を使う', () => {
  const systems = buildLibrarySystems([
    { systemid: 'X', systemname: '自治体', libkey: 'X', formal: '', category: 'LARGE' },
    { systemid: 'Y', libkey: 'Y', category: 'LARGE' },
  ]);
  assert.equal(systems.find((s) => s.systemid === 'X').name, '自治体');
  assert.equal(systems.find((s) => s.systemid === 'Y').name, 'Y');
  assert.equal(systems.find((s) => s.systemid === 'Y').label, '');
});

test('貸出状況は館ごとに出し、移動図書館の館は除く', () => {
  const systems = buildLibrarySystems(LIBS);
  const bookData = {
    Shizuoka_Numazu: {
      status: 'OK',
      reserveurl: 'https://example.lib/reserve?isbn=9784101010014',
      libkey: { 本館: '貸出可', 戸田: '貸出中', 移動: '貸出可' },
    },
    Shizuoka_Nagaizumi: { status: 'OK', reserveurl: '', libkey: {} },
  };
  const rows = summarizeAvailability(bookData, systems, '9784101010014');

  const nagaizumi = rows.find((r) => r.systemid === 'Shizuoka_Nagaizumi');
  assert.equal(nagaizumi.state, 'none');
  assert.deepEqual(nagaizumi.branches, []);

  const numazu = rows.find((r) => r.systemid === 'Shizuoka_Numazu');
  assert.equal(numazu.name, '沼津市立図書館');
  assert.equal(numazu.state, 'found');
  assert.equal(numazu.reserveUrl, 'https://example.lib/reserve?isbn=9784101010014');
  assert.deepEqual(numazu.branches.map((b) => [b.libkey, b.status]), [['本館', '貸出可'], ['戸田', '貸出中']]);
  assert.equal(numazu.branches[0].url, 'https://calil.jp/library/search?s=Shizuoka_Numazu&k=%E6%9C%AC%E9%A4%A8');
  assert.equal(numazu.branches[0].class, statusClass('貸出可'));
  assert.equal(numazu.url, 'https://calil.jp/book/4101010013');
});

test('確認中・エラーのシステムと、結果がないシステム', () => {
  const systems = buildLibrarySystems(LIBS);
  const rows = summarizeAvailability({
    Shizuoka_Numazu: { status: 'Running', libkey: {} },
    Shizuoka_Nagaizumi: { status: 'Error' },
  }, systems, '9784101010014');
  assert.deepEqual(rows.map((r) => [r.systemid, r.state]), [['Shizuoka_Numazu', 'running'], ['Shizuoka_Nagaizumi', 'error']]);
  assert.deepEqual(summarizeAvailability(null, systems, 'x'), []);
});

test('ISBN-10 への変換とカーリルの URL', () => {
  assert.equal(toIsbn10('9780306406157'), '0306406152');
  assert.equal(toIsbn10('9784101010014'), '4101010013');
  assert.equal(toIsbn10('9791234567896'), null);
  assert.equal(calilBookUrl('9791234567896'), 'https://calil.jp/search?q=9791234567896');
  assert.equal(calilLibraryUrl('Tokyo_Pref', '', '9780306406157'), 'https://calil.jp/book/0306406152');
});

test('蔵書確認の前: 一覧がなければ取り直し、全部外していれば選んでもらう', () => {
  assert.equal(availabilityPrecheck({ rawCount: 0, selectedCount: 0 }), 'reload');
  // 一覧はあるのに利用者が全部外した: 勝手に選び直さない
  assert.equal(availabilityPrecheck({ rawCount: 193, selectedCount: 0 }), 'choose');
  assert.equal(availabilityPrecheck({ rawCount: 193, selectedCount: 2 }), 'ok');
});
