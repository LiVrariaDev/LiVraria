// ログインのエラー文（node --test。依存なし）
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { authErrorMessage, LOGIN_FAILED } from '../src/services/authErrors.js';

const err = (code) => Object.assign(new Error(`Firebase: Error (${code}).`), { code });

test('メールアドレスかパスワードが違うときは同じ文にする', () => {
  for (const code of ['auth/invalid-credential', 'auth/wrong-password', 'auth/user-not-found', 'auth/invalid-email']) {
    assert.equal(authErrorMessage(err(code)), 'メールアドレスまたはパスワードが違います。', code);
  }
});

test('そのほかの知っているコード', () => {
  assert.equal(authErrorMessage(err('auth/too-many-requests')), 'ログインの失敗が続いたため、しばらく待ってからお試しください。');
  assert.equal(authErrorMessage(err('auth/network-request-failed')), 'ネットワークにつながりません。');
  assert.equal(authErrorMessage(err('auth/email-already-in-use')), 'このメールアドレスはすでに登録されています。');
  assert.equal(authErrorMessage(err('auth/weak-password')), 'パスワードは6文字以上にしてください。');
});

test('知らないコードやコードのないエラーは、Firebase の文を出さない', () => {
  assert.equal(authErrorMessage(err('auth/internal-error')), LOGIN_FAILED);
  assert.equal(authErrorMessage(new Error('Failed to fetch')), LOGIN_FAILED);
  assert.equal(authErrorMessage(undefined), LOGIN_FAILED);
  assert.equal(LOGIN_FAILED, 'ログインできませんでした。');
  assert.ok(!authErrorMessage(err('auth/internal-error')).includes('auth/'));
});
