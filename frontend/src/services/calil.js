// カーリルへのリンク。API 仕様書の「カーリルへのリンク」により、API で得た図書館名や
// 貸出状況を表示するときは、カーリルのページへのリンクを貼る。
// https://calil.jp/doc/api_ref.html

const CALIL_BASE = 'https://calil.jp';

/**
 * ISBN-13（978 で始まるもの）を ISBN-10 にする。ISBN-10 はそのまま返す。
 * 変換できない（979 で始まる、形が不正）ときは null。
 */
export const toIsbn10 = (isbn) => {
  const digits = String(isbn || '').replace(/[^0-9Xx]/g, '').toUpperCase();
  if (/^\d{9}[\dX]$/.test(digits)) return digits;
  if (!/^978\d{10}$/.test(digits)) return null;
  const body = digits.slice(3, 12);
  const sum = body.split('').reduce((acc, d, i) => acc + Number(d) * (10 - i), 0);
  const check = (11 - (sum % 11)) % 11;
  return body + (check === 10 ? 'X' : String(check));
};

/** 本のページ。ISBN-10 にできなければ、カーリルの検索結果のページ。 */
export const calilBookUrl = (isbn) => {
  const isbn10 = toIsbn10(isbn);
  if (isbn10) return `${CALIL_BASE}/book/${isbn10}`;
  return `${CALIL_BASE}/search?q=${encodeURIComponent(String(isbn || ''))}`;
};

/** 図書館（館）のページ。libkey（館の名前）がなければ本のページ。 */
export const calilLibraryUrl = (systemId, libkey, isbn) => {
  if (systemId && libkey) {
    return `${CALIL_BASE}/library/search?s=${encodeURIComponent(systemId)}&k=${encodeURIComponent(libkey)}`;
  }
  return calilBookUrl(isbn);
};
