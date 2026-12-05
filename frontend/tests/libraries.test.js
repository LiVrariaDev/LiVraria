// 図書館の選択肢と貸出状況の整形の検証（node --test。依存なし）
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { buildLibrarySystems, summarizeAvailability, statusClass, availabilityPrecheck, municipalityName, describeSelectedLibraries } from '../src/services/libraries.js';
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

// 12: 実際のカーリルの図書館 API（2026-12-04）で、同じ category の館が並ぶシステムの例
const realSystem = (systemid, systemname, city, branches) =>
  branches.map(([category, formal]) => ({ systemid, systemname, city, libkey: formal, formal, category }));

const REAL = [
  // 「中央」で始まる館を、「清水中央」より先に
  ...realSystem('Shizuoka_Shizuoka', '静岡県静岡市', '静岡市', [
    ['BM', '静岡市移動図書館'], ['MEDIUM', '静岡市立北部図書館'], ['MEDIUM', '静岡市立清水中央図書館'],
    ['MEDIUM', '静岡市立中央図書館'], ['MEDIUM', '静岡市立中央図書館美和分館'],
  ]),
  // 「○○市立図書館」そのものを、地区の館より先に
  ...realSystem('Shizuoka_Numazu', '静岡県沼津市', '沼津市', [
    ['SMALL', '沼津市今沢地区センター図書室'], ['MEDIUM', '沼津市立戸田図書館'], ['MEDIUM', '沼津市立図書館'],
  ]),
  // 自治体名で始まる館
  ...realSystem('Tokyo_Nerima', '東京都練馬区', '練馬区', [
    ['MEDIUM', '練馬区立光が丘図書館'], ['MEDIUM', '練馬区立稲荷山図書館'], ['MEDIUM', '練馬区立練馬図書館'],
  ]),
  // 「区立」のない館があっても、自治体名を除いて比べる
  ...realSystem('Tokyo_Koto', '東京都江東区', '江東区', [
    ['MEDIUM', '江東区有明こども図書館'], ['MEDIUM', '江東区立亀戸図書館'], ['MEDIUM', '江東区立江東図書館'],
  ]),
  // 分館は「図書館」で始まっても本館扱いしない
  ...realSystem('Tokyo_Akishima', '東京都昭島市', '昭島市', [
    ['MEDIUM', '昭島市立図書館東部分館'], ['MEDIUM', '昭島市民図書館'],
  ]),
  // 「本館」を含む館
  ...realSystem('Hokkaido_Eniwa', '北海道恵庭市', '恵庭市', [
    ['MEDIUM', '恵庭市立図書館島松分館'], ['MEDIUM', '恵庭市立図書館（恵み野本館）'], ['MEDIUM', '恵庭市立図書館恵庭分館'],
  ]),
];

// 13 で自治体のシステムは「○○市の図書館」になったので、代表の館の選び方は広域のシステム名にして確かめる
const REAL_WIDE = REAL.map((lib) => ({ ...lib, systemname: `${lib.systemname}図書館情報システム` }));

test('代表の館（広域など）: 実データの例で、本館らしい館が選ばれ、入力の並びに依存しない', () => {
  const expected = {
    Shizuoka_Shizuoka: '静岡市立中央図書館',
    Shizuoka_Numazu: '沼津市立図書館',
    Tokyo_Nerima: '練馬区立練馬図書館',
    Tokyo_Koto: '江東区立江東図書館',
    Tokyo_Akishima: '昭島市民図書館',
    Hokkaido_Eniwa: '恵庭市立図書館（恵み野本館）',
  };
  for (const input of [REAL_WIDE, [...REAL_WIDE].reverse()]) {
    const names = Object.fromEntries(buildLibrarySystems(input).map((s) => [s.systemid, s.name]));
    assert.deepEqual(names, expected);
  }
  const shizuoka = buildLibrarySystems(REAL_WIDE).find((s) => s.systemid === 'Shizuoka_Shizuoka');
  assert.equal(shizuoka.label, '静岡県静岡市図書館情報システム・ほか 3 館');
});

test('13: 「都道府県＋市区町村」のシステムで館が2つ以上なら「○○市の図書館」、補足は館の数', () => {
  for (const input of [REAL, [...REAL].reverse()]) {
    const byId = Object.fromEntries(buildLibrarySystems(input).map((s) => [s.systemid, s]));
    assert.equal(byId.Shizuoka_Shizuoka.name, '静岡市の図書館');
    assert.equal(byId.Shizuoka_Shizuoka.label, '4館'); // 移動図書館は数えない
    assert.equal(byId.Tokyo_Nerima.name, '練馬区の図書館');
    assert.equal(byId.Hokkaido_Eniwa.name, '恵庭市の図書館');
  }
});

test('13: 館が1つなら館の正式名称、県立・大学・広域は代表の館の正式名称', () => {
  const libs = [
    { systemid: 'Shizuoka_Shimoda', systemname: '静岡県下田市', libkey: '図書館', formal: '下田市立図書館', category: 'MEDIUM' },
    { systemid: 'Shizuoka_Pref', systemname: '静岡県立図書館', libkey: '中央', formal: '静岡県立中央図書館', category: 'LARGE' },
    { systemid: 'Hokkaido_Nishiiburi', systemname: '西いぶり広域図書館情報システム', libkey: '伊達', formal: '伊達市立図書館', category: 'MEDIUM' },
    { systemid: 'Hokkaido_Nishiiburi', systemname: '西いぶり広域図書館情報システム', libkey: '室蘭', formal: '室蘭市図書館', category: 'SMALL' },
    { systemid: 'Univ_Shizuoka', systemname: '静岡大学', libkey: '本館', formal: '静岡大学附属図書館', category: 'UNIV' },
    { systemid: 'Univ_Shizuoka', systemname: '静岡大学', libkey: '浜松', formal: '静岡大学附属図書館浜松分館', category: 'UNIV' },
  ];
  const byId = Object.fromEntries(buildLibrarySystems(libs, { includeUniversity: true }).map((s) => [s.systemid, s]));
  assert.equal(byId.Shizuoka_Shimoda.name, '下田市立図書館');
  assert.equal(byId.Shizuoka_Shimoda.label, '静岡県下田市');
  assert.equal(byId.Shizuoka_Pref.name, '静岡県立中央図書館');
  assert.equal(byId.Hokkaido_Nishiiburi.name, '伊達市立図書館');
  assert.equal(byId.Hokkaido_Nishiiburi.label, '西いぶり広域図書館情報システム・ほか 1 館');
  assert.equal(byId.Univ_Shizuoka.name, '静岡大学附属図書館');
});

test('13: システム名から市区町村名を取り出す', () => {
  assert.equal(municipalityName('静岡県静岡市'), '静岡市');
  assert.equal(municipalityName('東京都世田谷区'), '世田谷区');
  assert.equal(municipalityName('北海道札幌市'), '札幌市');
  assert.equal(municipalityName('京都府京都市'), '京都市');
  assert.equal(municipalityName('東京都檜原村'), '檜原村');
  assert.equal(municipalityName('静岡県立図書館'), null);
  assert.equal(municipalityName('国立国会図書館'), null);
  assert.equal(municipalityName('西いぶり広域図書館情報システム'), null);
  assert.equal(municipalityName('北海道釧路町・せちり図書室'), null);
  assert.equal(municipalityName('静岡県'), null);
  assert.equal(municipalityName(''), null);
});

test('13: 検索対象の欄は表示名を2つまで並べ、残りは「ほか N か所」', () => {
  const s = (name) => ({ name });
  assert.equal(describeSelectedLibraries([s('静岡市の図書館')]), '静岡市の図書館');
  assert.equal(describeSelectedLibraries([s('静岡市の図書館'), s('浜松市の図書館')]), '静岡市の図書館、浜松市の図書館');
  assert.equal(
    describeSelectedLibraries([s('静岡市の図書館'), s('浜松市の図書館'), s('下田市立図書館'), s('静岡県立中央図書館'), s('沼津市の図書館')]),
    '静岡市の図書館、浜松市の図書館 ほか3か所',
  );
  assert.equal(describeSelectedLibraries([]), '');
});

test('13: 貸出状況の見出しは選択肢と同じ表示名', () => {
  const systems = buildLibrarySystems(REAL).filter((s) => s.systemid === 'Shizuoka_Shizuoka');
  const [entry] = summarizeAvailability({ Shizuoka_Shizuoka: { status: 'OK', libkey: { 静岡市立中央図書館: '貸出可' } } }, systems, '9784101010014');
  assert.equal(entry.name, '静岡市の図書館');
  assert.equal(entry.branches[0].libkey, '静岡市立中央図書館');
});
