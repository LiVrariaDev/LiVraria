// カーリルの図書館の一覧と蔵書確認の結果を、画面に出す形に整える（画面の部品から切り離し、node --test で確かめる）。
//
// カーリルの蔵書確認は「システム」（例: ○○市立図書館）ごとに行い、結果の libkey に館（中央、東分館…）ごとの
// 状態が入る。図書館の選択肢はシステム単位で出し、貸出状況は館ごとに並べる。

import { calilBookUrl, calilLibraryUrl } from './calil.js';

/** 移動図書館（BM）。選択肢にも貸出状況にも出さない。 */
const MOBILE_CATEGORY = 'BM';

export const isUniversitySystem = (lib) =>
  lib.category === 'UNIV' || String(lib.systemid || '').startsWith('Univ_');

const isSpecialSystem = (lib) =>
  lib.category === 'SPECIAL' || String(lib.systemid || '').startsWith('Special_');

/**
 * カーリルの図書館 API の一覧から、選択肢にするシステムの一覧を作る。
 * - 移動図書館（category === 'BM'）と専門図書館（Special_）は除く
 * - 大学図書館（Univ_ / UNIV）は includeUniversity が true のときだけ含める
 * - 代表館の正式名称を表示名にする。並びは名前順
 *
 * @returns {{systemid: string, name: string, systemName: string, branchCount: number, label: string, isUniversity: boolean, libkeys: string[], mobileLibkeys: string[]}[]}
 */
export const buildLibrarySystems = (libs, { includeUniversity = false } = {}) => {
  const categoryRank = { LARGE: 0, MEDIUM: 1, SMALL: 2 };
  const compareBranches = (a, b) =>
    (categoryRank[a.category] ?? 3) - (categoryRank[b.category] ?? 3) ||
    Number((b.formal || '').includes('中央')) - Number((a.formal || '').includes('中央')) ||
    (a.formal || '').localeCompare(b.formal || '', 'ja') ||
    (a.systemname || '').localeCompare(b.systemname || '', 'ja');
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
