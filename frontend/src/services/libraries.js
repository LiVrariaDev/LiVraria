// カーリルの図書館の一覧と蔵書確認の結果を、画面に出す形に整える（画面の部品から切り離し、node --test で確かめる）。
//
// カーリルの蔵書確認は「システム」（例: ○○市立図書館）ごとに行い、結果の libkey に館（中央、東分館…）ごとの
// 状態が入る。図書館の選択肢はシステム単位で出し、貸出状況は館ごとに並べる。

import { calilBookUrl, calilLibraryUrl } from './calil.js';
import { PREFECTURES } from './prefectures.js';

/** 移動図書館（BM）。選択肢にも貸出状況にも出さない。 */
const MOBILE_CATEGORY = 'BM';

export const isUniversitySystem = (lib) =>
  lib.category === 'UNIV' || String(lib.systemid || '').startsWith('Univ_');

const isSpecialSystem = (lib) =>
  lib.category === 'SPECIAL' || String(lib.systemid || '').startsWith('Special_');

const CATEGORY_RANK = { LARGE: 0, MEDIUM: 1, SMALL: 2 };

/**
 * 正式名称から「○○市立」などを除いた館の名前。
 * 「静岡市立中央図書館」→「中央図書館」、「江東区有明こども図書館」→「有明こども図書館」、「沼津市立図書館」→「図書館」
 */
const branchName = (lib) => {
  const formal = String(lib.formal || '');
  const stripped = formal.replace(/^.*?[都道府県市区町村]立/, '');
  if (stripped !== formal) return stripped;
  for (const prefix of [lib.city, lib.pref]) {
    if (prefix && formal.startsWith(prefix)) return formal.slice(prefix.length);
  }
  return formal;
};

/** 自治体名の語幹（「静岡市」→「静岡」）。 */
const cityStem = (lib) => String(lib.city || '').replace(/[市区町村]$/, '');

/**
 * システムの代表の館を選ぶための順位（小さいほど先）。API の並び順には頼らない。
 * 1. category: LARGE → MEDIUM → SMALL → それ以外
 * 2. 館の名前が「中央」で始まる → 「中央」を含む → 含まない（「清水中央図書館」より「中央図書館」）
 * 3. 本館らしい名前: 分館・分室でなく、館の名前が「図書館」で始まるか「本館」を含む（「沼津市立図書館」「恵庭市立図書館（恵み野本館）」）
 *    → 自治体名（2文字以上）で始まる（練馬区の「練馬図書館」）→ それ以外
 * 同じならば正式名称の名前順。実際のカーリルのデータ（静岡県・東京都・北海道）で確かめた。
 */
const branchRankKey = (lib) => {
  const name = branchName(lib);
  const stem = cityStem(lib);
  let own = 2;
  const isBranchOffice = /分館|分室/.test(name);
  if (!isBranchOffice && (name.startsWith('図書館') || name.includes('本館'))) own = 0;
  else if (stem.length >= 2 && name.startsWith(stem)) own = 1;
  return [
    CATEGORY_RANK[lib.category] ?? 3,
    name.startsWith('中央') ? 0 : name.includes('中央') ? 1 : 2,
    own,
  ];
};

/**
 * システム名が「都道府県名＋市区町村名」（静岡県静岡市、東京都世田谷区）なら市区町村名（静岡市）、
 * そうでなければ（県立、国立国会図書館、大学、広域のシステムなど）null。
 */
export const municipalityName = (systemname) => {
  const name = String(systemname || '');
  const pref = PREFECTURES.find((p) => name.startsWith(p));
  if (!pref) return null;
  const rest = name.slice(pref.length);
  return /^[^・\s]+[市区町村]$/.test(rest) ? rest : null;
};

/**
 * カーリルの図書館 API の一覧から、選択肢にするシステムの一覧を作る。
 * - 移動図書館（category === 'BM'）と専門図書館（Special_）は除く
 * - 大学図書館（Univ_ / UNIV）は includeUniversity が true のときだけ含める
 * - 表示名（蔵書確認の単位はシステムなので、代表の館は選ばずに自治体の名前で出す）:
 *   - システム名が「都道府県名＋市区町村名」で館が2つ以上 →「静岡市の図書館」、補足は「12館」
 *   - 館が1つ → その館の正式名称、補足はシステム名
 *   - それ以外（県立、大学、広域など）→ 代表館の正式名称、補足は「システム名・ほか N 館」
 * - 並びは名前順
 *
 * @returns {{systemid: string, name: string, systemName: string, branchCount: number, label: string, isUniversity: boolean, libkeys: string[], mobileLibkeys: string[]}[]}
 */
export const buildLibrarySystems = (libs, { includeUniversity = false } = {}) => {
  const compareBranches = (a, b) => {
    const ka = branchRankKey(a);
    const kb = branchRankKey(b);
    for (let i = 0; i < ka.length; i += 1) {
      if (ka[i] !== kb[i]) return ka[i] - kb[i];
    }
    return (a.formal || '').localeCompare(b.formal || '', 'ja') ||
      (a.systemname || '').localeCompare(b.systemname || '', 'ja');
  };
  const systems = new Map();
  for (const lib of Array.isArray(libs) ? libs : []) {
    if (!lib || !lib.systemid || isSpecialSystem(lib)) continue;
    if (isUniversitySystem(lib) && !includeUniversity) continue;
    let system = systems.get(lib.systemid);
    if (!system) {
      system = {
        systemid: lib.systemid,
        isUniversity: isUniversitySystem(lib),
        libkeys: [],
        mobileLibkeys: [],
        branches: [],
      };
      systems.set(lib.systemid, system);
    }
    const target = lib.category === MOBILE_CATEGORY ? system.mobileLibkeys : system.libkeys;
    if (lib.libkey && !target.includes(lib.libkey)) target.push(lib.libkey);
    if (lib.category !== MOBILE_CATEGORY) system.branches.push(lib);
  }
  // 移動図書館しかないシステムは選択肢に出さない
  return Array.from(systems.values())
    .filter((s) => s.libkeys.length > 0)
    .map(({ branches, ...system }) => {
      const representative = branches.sort(compareBranches)[0];
      const systemName = representative.systemname || '';
      const branchCount = system.libkeys.length;
      const municipality = municipalityName(systemName);
      if (municipality && branchCount >= 2) {
        return { ...system, name: `${municipality}の図書館`, systemName, branchCount, label: `${branchCount}館` };
      }
      return {
        ...system,
        name: representative.formal || systemName || system.systemid,
        systemName,
        branchCount,
        label: [systemName, branchCount >= 2 ? `ほか ${branchCount - 1} 館` : ''].filter(Boolean).join('・'),
      };
    })
    .sort((a, b) => a.name.localeCompare(b.name, 'ja'));
};

/**
 * 検索対象の欄の文言。表示名を max 個まで「、」で並べ、残りは「ほか N か所」。
 * 「静岡市の図書館、浜松市の図書館 ほか3か所」
 */
export const describeSelectedLibraries = (systems, max = 2) => {
  const list = Array.isArray(systems) ? systems : [];
  const names = list.slice(0, max).map((s) => s.name).join('、');
  const rest = list.length - max;
  return rest > 0 ? `${names} ほか${rest}か所` : names;
};

export const MESSAGE_CHOOSE_LIBRARY = '確認する図書館を選んでください。';
export const MESSAGE_NO_LIBRARIES = '地域の図書館情報が取得できませんでした。ユーザー設定の「居住地」が正しく登録されているか確認してください。';
export const MESSAGE_STOCK_FAILED = '在庫確認に失敗しました。';

/**
 * 蔵書確認を押したときに、確認の前にすること。
 * - 'reload': 図書館の一覧がまだ取れていない。一覧を取り直す
 * - 'choose': 一覧はあるが、利用者が図書館を全部外した。確認せずに選んでもらう（勝手に選び直さない）
 * - 'ok': そのまま確認する
 *
 * @returns {'reload'|'choose'|'ok'}
 */
export const availabilityPrecheck = ({ rawCount, selectedCount }) => {
  if (selectedCount > 0) return 'ok';
  return rawCount > 0 ? 'choose' : 'reload';
};

/** 館の状態の表示の色。 */
export const statusClass = (status) => {
  if (status === '貸出可') return 'text-green-600 font-bold';
  if (status === '館内のみ') return 'text-amber-600';
  if (status === '貸出中' || status === '予約中' || status === '準備中') return 'text-red-500';
  return 'text-gray-500';
};

/**
 * 蔵書確認の結果（books[isbn]）から、選んだシステムごとの表示を作る。
 * 移動図書館の館は除き、館ごとの状態をカーリルの館のページへのリンク付きで並べる。
 *
 * @returns {{systemid, name, url, state: 'found'|'none'|'running'|'error', reserveUrl: string, branches: {libkey, status, class, url}[]}[]}
 */
export const summarizeAvailability = (bookData, systems, isbn) => {
  const result = [];
  for (const system of systems) {
    const entry = bookData ? bookData[system.systemid] : null;
    if (!entry) continue;
    const libkeys = entry.libkey && typeof entry.libkey === 'object' ? entry.libkey : {};
    const mobile = new Set(system.mobileLibkeys || []);
    const branches = Object.entries(libkeys)
      .filter(([libkey]) => !mobile.has(libkey))
      .map(([libkey, status]) => ({
        libkey,
        status,
        class: statusClass(status),
        url: calilLibraryUrl(system.systemid, libkey, isbn),
      }));
    let state = branches.length > 0 ? 'found' : 'none';
    if (entry.status === 'Running') state = 'running';
    else if (entry.status === 'Error') state = 'error';
    result.push({
      systemid: system.systemid,
      name: system.name,
      url: calilBookUrl(isbn),
      state,
      reserveUrl: entry.reserveurl || '',
      branches,
    });
  }
  return result;
};
