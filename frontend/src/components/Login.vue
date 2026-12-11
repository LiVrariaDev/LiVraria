<template>
  <main data-theme="login" class="section-page flex min-h-screen items-center justify-center px-4 py-8 font-sans">
    <section class="login-panel w-full max-w-lg rounded-2xl border border-t-4 bg-white px-6 py-7 sm:px-8"
             aria-labelledby="login-wordmark">
      <!-- ヘッダー -->
      <div class="text-center mb-8">
        <h1 id="login-wordmark" class="section-ink text-4xl font-black tracking-tight">LiVraria</h1>
        <p class="mt-2 text-sm text-gray-600">
          {{ isRegisterMode ? 'アカウントを作成して始める' : 'AI司書との対話へようこそ' }}
        </p>
      </div>
      
      <!-- エラーメッセージ -->
      <div v-if="errorMessage" class="mb-6 p-4 text-sm text-red-700 bg-red-100 border-l-4 border-red-500 rounded" role="alert">
        <p class="font-bold">エラー</p>
        <p>{{ errorMessage }}</p>
      </div>

      <!-- フォーム -->
      <form @submit.prevent="handleSubmit" class="space-y-5">
        
        <!-- ログイン/登録 共通項目 -->
        <div class="space-y-4">
          <div>
            <label for="login-email" class="block text-sm font-medium text-gray-700 mb-1">メールアドレス</label>
            <input id="login-email" v-model="email" type="email" autocomplete="email" required placeholder="name@example.com"
                   class="w-full px-4 py-3 section-page border section-field rounded-lg transition-colors">
          </div>
          <div>
            <label for="login-password" class="block text-sm font-medium text-gray-700 mb-1">パスワード</label>
            <input id="login-password" v-model="password" type="password" :autocomplete="isRegisterMode ? 'new-password' : 'current-password'" required placeholder="••••••••"
                   class="w-full px-4 py-3 section-page border section-field rounded-lg transition-colors">
          </div>
        </div>

        <!-- 新規登録モードのみ表示する追加項目 -->
        <div v-if="isRegisterMode" class="space-y-4 pt-2 animate-fade-in">
          <div class="border-t border-gray-200 pt-4">
            <p class="text-xs text-gray-500 mb-4 text-center">- プロフィール情報 -</p>
          </div>

          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">お名前 (ニックネーム可)</label>
            <input v-model="profile.name" type="text" required placeholder="例: 読書 太郎"
                   class="w-full px-4 py-3 section-page border section-field rounded-lg transition-colors">
          </div>

          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">性別</label>
              <select v-model="profile.gender" required class="w-full px-4 py-3 section-page border section-field rounded-lg transition-colors">
                <option value="" disabled>選択してください</option>
                <option value="male">男性</option>
                <option value="female">女性</option>
                <option value="other">その他</option>
                <option value="none">回答しない</option>
              </select>
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">年齢</label>
              <input v-model="profile.age" type="number" required min="0" max="120" placeholder="20"
                     class="w-full px-4 py-3 section-page border section-field rounded-lg transition-colors">
            </div>
          </div>

          <div class="grid grid-cols-2 gap-4">
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">お住まいの都道府県</label>
              <select v-model="profile.live_pref" required class="w-full px-4 py-3 section-page border section-field rounded-lg transition-colors">
                <option value="" disabled>選択</option>
                <option v-for="pref in prefectures" :key="pref" :value="pref">{{ pref }}</option>
              </select>
            </div>
            <div>
              <label class="block text-sm font-medium text-gray-700 mb-1">市区町村 (任意)</label>
              <input v-model="profile.live_city" type="text" placeholder="例: 千代田区"
                     class="w-full px-4 py-3 section-page border section-field rounded-lg transition-colors">
            </div>
          </div>
        </div>
        
        <!-- アクションボタン -->
        <div class="pt-2 flex flex-col space-y-4">
          <!-- 1. 通常のログイン/登録ボタン -->
          <button type="submit"
                :disabled="isLoading"
                class="section-primary w-full px-4 py-3 text-lg font-bold rounded-lg transition-colors disabled:cursor-not-allowed">
            <span v-if="isLoading">処理中...</span>
            <span v-else>{{ isRegisterMode ? '登録してはじめる' : 'ログイン' }}</span>
          </button>
        
          <!-- 2. NFCログインボタン (ログインモード時のみ表示) -->
          <div v-if="!isRegisterMode" class="w-full pt-2">
            <div class="relative flex items-center justify-center mb-4">
              <div class="w-full border-t border-gray-300"></div>
              <span class="absolute px-3 bg-white text-xs text-slate-600">または</span>
            </div>

            <button
              type="button"
              @click="startNfcLogin"
              :disabled="isLoading || isReadingNfc"
              class="section-secondary w-full px-4 py-3 text-lg font-bold rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <span v-if="!isReadingNfc">NFCでログイン</span>
              <span v-else class="animate-pulse">カードをかざしてください...</span>
            </button>
          </div>

          <!-- 3. 新規登録/ログイン切り替えリンク (一番下) -->
          <div class="pt-2">
             <button type="button" @click="toggleMode"
                  class="w-full text-sm section-link font-semibold underline text-center">
              {{ isRegisterMode ? 'すでにアカウントをお持ちの方はログイン' : 'アカウントをお持ちでない方は新規登録' }}
            </button>
          </div>
        </div>
      </form>
    </section>
  </main>
</template>

<script setup>
import { ref, reactive } from 'vue';
import { createUserWithEmailAndPassword, signInWithEmailAndPassword } from "firebase/auth";
import { auth } from '../firebaseConfig'; 
import { api } from '../services/api'; 
import { authErrorMessage, LOGIN_FAILED } from '../services/authErrors';

const isRegisterMode = ref(false); 
const isLoading = ref(false);
const errorMessage = ref('');

const email = ref('');
const password = ref('');

const profile = reactive({
  name: '',
  gender: '',
  age: null,
  live_pref: '',
  live_city: ''
});

const isReadingNfc = ref(false);

import { readNfcCard } from '../services/nfc';
import { signInWithCustomToken } from "firebase/auth";

const startNfcLogin = async () => {
  errorMessage.value = '';
  isReadingNfc.value = true;

  try {
    // 0. カードを読み取る（読み取り完了で resolve される）
    let idm = null;
    await readNfcCard((value) => { idm = value; });
    isReadingNfc.value = false;

    // 1. バックエンドでNFC認証 -> Custom Token取得
    // （以前はコールバック内で await していたため、ここでの失敗が catch に届かなかった）
    const result = await api.authenticateNfc(idm);
    if (!result.custom_token) {
      throw new Error('認証トークンの取得に失敗しました');
    }

    // 2. FirebaseにCustom Tokenでログイン
    await signInWithCustomToken(auth, result.custom_token);
    console.log('NFCログイン完了');
  } catch (error) {
    console.error('NFCログインエラー:', error);
    if (error.status === 404) {
      errorMessage.value = 'このカードは未登録です。';
    } else if (error.status === 403 || error.status === 503) {
      errorMessage.value = 'この端末はNFCログインが許可されていません。管理者に連絡してください。';
    } else {
      // 内部の文は出さず、コンソールにだけ出す（上の console.error）
      errorMessage.value = LOGIN_FAILED;
    }
  } finally {
    isReadingNfc.value = false;
  }
};

const prefectures = [
  "北海道","青森県","岩手県","宮城県","秋田県","山形県","福島県",
  "茨城県","栃木県","群馬県","埼玉県","千葉県","東京都","神奈川県",
  "新潟県","富山県","石川県","福井県","山梨県","長野県","岐阜県",
  "静岡県","愛知県","三重県","滋賀県","京都府","大阪府","兵庫県",
  "奈良県","和歌山県","鳥取県","島根県","岡山県","広島県","山口県",
  "徳島県","香川県","愛媛県","高知県","福岡県","佐賀県","長崎県",
  "熊本県","大分県","宮崎県","鹿児島県","沖縄県"
];

const toggleMode = () => {
  isRegisterMode.value = !isRegisterMode.value;
  errorMessage.value = '';
};

const handleSubmit = async () => {
  if (isRegisterMode.value) {
    await signUp();
  } else {
    await signIn();
  }
};

const signUp = async () => {
  errorMessage.value = '';
  isLoading.value = true;
  
  try {
    const userCredential = await createUserWithEmailAndPassword(auth, email.value, password.value);
    const user = userCredential.user;
    const token = await user.getIdToken();

    const userData = {
        name: profile.name,
        gender: profile.gender,
        age: profile.age,
        live_pref: profile.live_pref,
        live_city: profile.live_city || 'unknown'
    };

    await api.createUser(userData, token);
    console.log('ユーザー登録完了');

  } catch (error) {
    console.error('Registration error:', error);
    if (String(error?.message || '').includes('Failed to create user')) {
        errorMessage.value = '認証には成功しましたが、プロフィールの保存に失敗しました。';
    } else {
        errorMessage.value = authErrorMessage(error);
    }
  } finally {
    isLoading.value = false;
  }
};

const signIn = async () => {
  errorMessage.value = '';
  isLoading.value = true;
  try {
    await signInWithEmailAndPassword(auth, email.value, password.value);
    console.log('ログイン完了');
  } catch (error) {
    console.error('Login error:', error);
    errorMessage.value = authErrorMessage(error);
  } finally {
    isLoading.value = false;
  }
};

</script>

<style scoped>
.animate-fade-in {
  animation: fadeIn 0.3s ease-out forwards;
}
@keyframes fadeIn {
  from { opacity: 0; transform: translateY(-10px); }
  to { opacity: 1; transform: translateY(0); }
}
</style>