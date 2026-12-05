// Firebase の認証エラーを、利用者に見せる日本語の文にする。
// Firebase の文（「(auth/invalid-credential)」など）は画面に出さず、呼び出し側でコンソールにだけ出す。

const WRONG_CREDENTIAL = 'メールアドレスまたはパスワードが違います。';

const MESSAGES = {
  'auth/invalid-credential': WRONG_CREDENTIAL,
  'auth/wrong-password': WRONG_CREDENTIAL,
  'auth/user-not-found': WRONG_CREDENTIAL,
  'auth/invalid-email': WRONG_CREDENTIAL,
  'auth/too-many-requests': 'ログインの失敗が続いたため、しばらく待ってからお試しください。',
  'auth/network-request-failed': 'ネットワークにつながりません。',
  'auth/email-already-in-use': 'このメールアドレスはすでに登録されています。',
  'auth/weak-password': 'パスワードは6文字以上にしてください。',
};

export const LOGIN_FAILED = 'ログインできませんでした。';

/** Firebase の認証エラー（error.code）を日本語の文にする。知らないコードやコードがなければ LOGIN_FAILED。 */
export const authErrorMessage = (error) => {
  const code = error && typeof error === 'object' ? error.code : undefined;
  return (code && MESSAGES[code]) || LOGIN_FAILED;
};
