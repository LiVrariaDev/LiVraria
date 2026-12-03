<script setup>
import { ref, onMounted, computed, nextTick, watch } from 'vue';
import { getAuth } from 'firebase/auth';
import { api } from '../services/api';
import QrCode from './QrCode.vue';
import { calilBookUrl } from '../services/calil';
import {
    buildLibrarySystems,
    summarizeAvailability,
    availabilityPrecheck,
    MESSAGE_CHOOSE_LIBRARY,
    MESSAGE_NO_LIBRARIES,
    MESSAGE_STOCK_FAILED,
} from '../services/libraries';

// 既存の変数...
const query = ref(''); // 初期値は空にする（onMountedで設定）
const semanticSearch = ref(false);
const books = ref([]);
const loading = ref(false);
const error = ref(null);

// 図書館関連の変数（カーリルの「システム」単位。例: ○○市立図書館。分館や移動図書館は選択肢に出さない）
const LIBRARY_FETCH_LIMIT = 2000; // 県内の図書館（館単位）をまとめて取る
const INITIAL_SYSTEMS = 5;        // 最初に検索対象にしておくシステムの数
const rawLibraries = ref([]);     // カーリルの図書館 API の結果（館単位）
const includeUniversity = ref(false); // 大学図書館も選択肢に出すか（既定はオフ）
const myLibraries = ref([]); // 【検索対象】に選ばれたシステムのリスト
// 【県内の全】システムのリスト（ここから選ぶ）
const allLibraries = computed(() => buildLibrarySystems(rawLibraries.value, { includeUniversity: includeUniversity.value }));

const availability = ref(null);
const checkingStock = ref(false);
const selectedBook = ref(null);
const stockMessage = ref(''); // 蔵書確認ができなかったときの画面内のメッセージ（alert は端末で閉じにくい）

// 図書館設定モーダル用の変数
const showLibModal = ref(false); // 設定画面の開閉
const libFilter = ref(''); // 図書館検索用のキーワード

// 設定画面で表示する図書館リスト（検索＋ソート）
const filteredAllLibraries = computed(() => {
    let libs = allLibraries.value;
    
    // キーワードで絞り込み（並びは buildLibrarySystems で名前順になっている）
    if (libFilter.value) {
        const k = libFilter.value.toLowerCase();
        libs = libs.filter(lib => lib.name.toLowerCase().includes(k));
    }
    return libs;
});

// 大学図書館の表示をオフにしたら、選んでいた大学図書館も検索対象から外す
watch(includeUniversity, (on) => {
    if (!on) myLibraries.value = myLibraries.value.filter(lib => !lib.isUniversity);
});

// 都道府県の図書館を取り、システム単位の選択肢にする。検索対象が空なら先頭のいくつかを入れておく
const loadLibraries = async (pref, token) => {
    const libs = await api.searchLibraries(pref, LIBRARY_FETCH_LIMIT, token);
    rawLibraries.value = Array.isArray(libs) ? libs : [];
    if (myLibraries.value.length === 0) {
        myLibraries.value = allLibraries.value.filter(lib => !lib.isUniversity).slice(0, INITIAL_SYSTEMS);
    }
};

// 図書館の選択・解除を切り替える関数
const toggleLibrary = (lib) => {
    const index = myLibraries.value.findIndex(l => l.systemid === lib.systemid);
    if (index >= 0) {
        myLibraries.value.splice(index, 1); // 登録解除
    } else {
        myLibraries.value.push(lib); // 登録
    }
};

// その図書館が選択済みかどうか判定する関数
const isSelected = (lib) => {
    return myLibraries.value.some(l => l.systemid === lib.systemid);
};

// ----- 大学図書館（CiNii Books） -----
const userPref = ref('東京都');
const uniBook = ref(null);       // 対象の本（楽天の検索結果）
const uniRecord = ref({});       // CiNii の書誌
const uniHolders = ref([]);      // 居住都道府県の所蔵館
const uniLoading = ref(false);
const uniError = ref('');

const closeUniversity = () => {
  uniBook.value = null;
};

const checkUniversity = async (book) => {
  uniBook.value = book;
  uniRecord.value = {};
  uniHolders.value = [];
  uniError.value = '';
  uniLoading.value = true;

  try {
    const user = getAuth().currentUser;
    if (!user) throw new Error('ログインが必要です');
    const token = await user.getIdToken();

    const records = await api.searchUniversityBooks({ isbn: book.isbn }, token);
    if (!records.length || !records[0].ncid) {
      uniError.value = '大学図書館の所蔵が見つかりませんでした。';
      return;
    }
    // 版違いなどで複数ヒットした場合は所蔵館数が最も多いものを使う
    const record = records.reduce((a, b) => ((b.owner_count || 0) > (a.owner_count || 0) ? b : a));
    uniRecord.value = record;
    uniHolders.value = await api.searchUniversityHolders(record.ncid, userPref.value, token);
  } catch (e) {
    console.error('University library search failed:', e);
    uniError.value = e.status === 503
      ? '大学図書館検索は現在利用できません（サーバー設定が必要です）。'
      : '大学図書館の検索に失敗しました。時間をおいてお試しください。';
  } finally {
    uniLoading.value = false;
  }
};

// ユーザーの居住地を取得してリストを準備
onMounted(async () => {
  console.log("BookSearch component mounted.");
  
  // SessionStorageから初期クエリを取得
  const initialQ = sessionStorage.getItem('livraria_search_query');
  
  if (initialQ) {
      query.value = initialQ;
      // 読み込んだら消す（リロード時などに残らないように）
      sessionStorage.removeItem('livraria_search_query');
  }

  try {
    const auth = getAuth();
    // ... (認証待ちのロジックはそのまま) ...
    await new Promise(resolve => {
        const unsubscribe = auth.onAuthStateChanged(user => {
            if (user) resolve(user);
            else resolve(null);
            unsubscribe();
        });
    });

    // 認証完了後に検索を実行 (初期クエリがある場合のみ)
    // 自動検索は行わない（ユーザー要望）
    /*
    if (query.value) {
        console.log("BookSearch executing initial search for:", query.value);
        searchBooks(); // awaitしない（並列実行）
    }
    */

    const user = auth.currentUser;
    if (user) {
        const token = await user.getIdToken();
        const userData = await api.getUser(user.uid, token);
        const pref = userData.personal?.live_pref || userData.personal?.address || userData.personal?.prefecture || '東京都'; 
        userPref.value = pref;
        
        console.log(`User prefecture: ${pref}`);

        await loadLibraries(pref, token);
    }
  } catch (e) {
    console.error("Setup failed:", e);
  }
});

// 本を検索する関数
const searchBooks = async () => {
  if (!query.value) return;
  
  loading.value = true;
  error.value = null;
  books.value = [];
  availability.value = null;
  selectedBook.value = null;

  try {
    // 現在のユーザーを取得してトークンを発行する
    const auth = getAuth();
    const user = auth.currentUser;
    if (!user) {
        throw new Error("ログインが必要です");
    }
    const token = await user.getIdToken();

    // APIを呼び出して本を検索
    const result = await api.searchBooks(query.value, token, semanticSearch.value);
    
    // コンソールで中身を見てみる（F12のConsoleタブで確認してね）
    console.log("検索結果の生データ:", result);

    // データの構造に合わせて取り出し方を変える
    if (Array.isArray(result)) {
        // パターンA: Python側ですでにリストに整形されている場合（こっちの可能性が高い）
        books.value = result;
    } else if (result.Items) {
        // パターンB: 楽天APIの生の構造の場合
        books.value = result.Items.map(item => item.Item);
    } else {
        // パターンC: それ以外（エラーなど）
        console.warn("予期しないデータ形式です", result);
        books.value = [];
    }

    if (books.value.length === 0) {
        error.value = "本が見つかりませんでした。";
    }

  } catch (e) {
    console.error(e);
    error.value = "検索に失敗しました。";
  } finally {
    loading.value = false;
  }
};

// 特定の本の図書館在庫を確認する関数
const checkAvailability = async (book) => {
  stockMessage.value = '';
  const precheck = () => availabilityPrecheck({
      rawCount: rawLibraries.value.length,
      selectedCount: myLibraries.value.length,
  });

  // 図書館の一覧がまだ取れていないときだけ、ここで取り直す
  if (precheck() === 'reload') {
      console.log("図書館リストが空のため、再取得を試みます...");
      try {
          const auth = getAuth();
          const user = auth.currentUser;
          if (user) {
              const token = await user.getIdToken();
              const userData = await api.getUser(user.uid, token);
              // 都道府県の場所が合っているか確認（address か prefecture か live_pref か）
              const pref = userData.personal?.live_pref || userData.personal?.address || userData.personal?.prefecture || '東京都';
              
              console.log(`Retry fetching libraries for: ${pref}`);
              
              // 最初の読み込みと同じ絞り込み（システム単位、移動図書館を除く）
              await loadLibraries(pref, token);
          }
      } catch (e) {
          console.error("再取得に失敗:", e);
      }
  }

  const next = precheck();
  // 取り直しても一覧が取れなかった
  if (next === 'reload') {
    stockMessage.value = MESSAGE_NO_LIBRARIES;
    return;
  }
  // 一覧はあるのに利用者が全部外した。勝手に選び直さず、図書館の設定を開く
  if (next === 'choose') {
    stockMessage.value = MESSAGE_CHOOSE_LIBRARY;
    showLibModal.value = true;
    return;
  }

  selectedBook.value = book;
  checkingStock.value = true;
  availability.value = null;

  try {
    const auth = getAuth();
    const user = auth.currentUser;
    // ...以下、既存のコードのまま（トークン取得など）...
    if (!user) throw new Error("ログインが必要です");
    const token = await user.getIdToken();

    const systemIds = myLibraries.value.map(lib => lib.systemid).join(',');
    
    const result = await api.checkBookAvailability(book.isbn, systemIds, token);
    
    // カーリルのレスポンスを、選んだシステムごと・館ごとの表示にする（移動図書館の館は除く）
    const bookData = result.books ? result.books[book.isbn] : result[book.isbn];
    availability.value = summarizeAvailability(bookData, myLibraries.value, book.isbn);

  } catch (e) {
    console.error(e);
    stockMessage.value = MESSAGE_STOCK_FAILED;
  } finally {
    checkingStock.value = false;
  }
};
</script>

<template>
  <div class="p-6 max-w-4xl mx-auto">
    <h1 class="text-3xl font-bold mb-6 text-gray-800 flex items-center gap-2">
        蔵書検索
    </h1>

    <div class="bg-white p-6 rounded-lg shadow-md mb-8">
        <div class="flex gap-2 mb-4">
            <input 
            v-model="query" 
            @keyup.enter="searchBooks"
            type="text" 
            placeholder="本のタイトル、著者など" 
            class="flex-1 p-3 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <button 
            @click="searchBooks" 
            :disabled="loading"
            class="bg-blue-600 text-white px-6 py-3 rounded-lg hover:bg-blue-700 disabled:opacity-50 transition-colors font-bold"
            >
            {{ loading ? '検索中...' : '検索' }}
            </button>
        </div>
 
        <div class="flex items-center justify-between bg-blue-50 p-3 rounded text-sm text-blue-800">
            <div>
                <span class="font-bold">検索対象の図書館:</span>
                <span v-if="myLibraries.length > 0" class="ml-2">
                    {{ myLibraries[0].name }}<span v-if="myLibraries[0].label" class="text-xs text-gray-500">（{{ myLibraries[0].label }}）</span> など {{ myLibraries.length }}館
                </span>
                <span v-else class="ml-2 text-red-500 font-bold">
                    選択されていません
                </span>
            </div>
            <button 
                @click="showLibModal = true"
                class="text-blue-600 underline hover:text-blue-800 cursor-pointer font-bold"
            >
                設定を変更
            </button>
        </div>
        <p v-if="stockMessage && !selectedBook && !showLibModal" class="mt-2 p-3 bg-red-50 border-l-4 border-red-400 text-sm text-red-700 rounded" role="alert" data-testid="stock-message">
            {{ stockMessage }}
        </p>
    </div>

    <div v-if="error" class="bg-red-100 border-l-4 border-red-500 text-red-700 p-4 mb-6" role="alert">
      <p>{{ error }}</p>
    </div>
    <div v-if="books.length > 0" class="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div v-for="book in books" :key="book.isbn" class="bg-white rounded-lg shadow-sm hover:shadow-md transition-shadow p-4 flex gap-4 border border-gray-100">
             <div class="w-24 flex-shrink-0">
                <img :src="book.mediumImageUrl || 'https://placehold.co/100x150?text=No+Image'" alt="表紙" class="w-full rounded shadow-sm">
            </div>
            <div class="flex-1 flex flex-col justify-between">
                <div>
                    <h3 class="font-bold text-lg leading-tight mb-1 line-clamp-2">{{ book.title }}</h3>
                    <p class="text-sm text-gray-600 mb-2">{{ book.author }}</p>
                </div>
                <div class="mt-3 flex gap-2">
                    <button 
                        @click="checkAvailability(book)"
                        class="flex-1 bg-emerald-500 text-white py-2 px-2 rounded-md text-sm font-bold hover:bg-emerald-600 transition-colors flex items-center justify-center gap-1"
                    >
                        図書館で探す
                    </button>
                    <button 
                        v-if="book.isbn"
                        @click="checkUniversity(book)"
                        class="flex-1 bg-indigo-500 text-white py-2 px-2 rounded-md text-sm font-bold hover:bg-indigo-600 transition-colors flex items-center justify-center gap-1"
                    >
                        大学図書館で探す
                    </button>
                </div>
            </div>
        </div>
    </div>


    <div v-if="showLibModal" class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4" @click.self="showLibModal = false">
        <div class="bg-white rounded-xl shadow-2xl max-w-2xl w-full h-[80vh] flex flex-col animate-fade-in-up">
            <div class="p-4 border-b flex justify-between items-center bg-gray-50 rounded-t-xl">
                <h3 class="font-bold text-lg">検索する図書館を選ぶ</h3>
                <button @click="showLibModal = false" class="text-gray-400 hover:text-gray-600" aria-label="閉じる"><svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path></svg></button>
            </div>

            <div class="p-4 border-b bg-white">
                <p v-if="stockMessage && myLibraries.length === 0" class="mb-3 p-3 bg-red-50 border-l-4 border-red-400 text-sm text-red-700 rounded" role="alert">
                    {{ stockMessage }}
                </p>
                <input
                    v-model="libFilter"
                    type="text" 
                    placeholder="図書館名で絞り込み（例: 長泉、沼津...）" 
                    class="w-full p-2 border border-gray-300 rounded focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
                <label class="mt-3 flex items-center gap-2 text-sm text-gray-700 cursor-pointer select-none">
                    <input v-model="includeUniversity" type="checkbox" class="w-4 h-4 accent-blue-600" data-testid="include-university" />
                    大学図書館も表示する
                </label>
            </div>

            <div class="flex-1 overflow-y-auto p-4 bg-gray-50">
                <div v-if="filteredAllLibraries.length === 0" class="text-center text-gray-500 py-8">
                    該当する図書館が見つかりません
                </div>
                <div v-else class="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <div 
                        v-for="lib in filteredAllLibraries" 
                        :key="lib.systemid"
                        @click="toggleLibrary(lib)"
                        class="p-3 rounded border cursor-pointer transition-colors flex items-center justify-between"
                        :class="isSelected(lib) ? 'bg-blue-100 border-blue-500 text-blue-900' : 'bg-white border-gray-200 hover:bg-gray-100'"
                    >
                        <span class="text-sm font-medium">
                            {{ lib.name }}
                            <span v-if="lib.label" class="text-xs text-gray-500">（{{ lib.label }}）</span>
                            <span v-if="lib.isUniversity" class="ml-1 text-xs text-indigo-600">（大学）</span>
                        </span>
                        <span v-if="isSelected(lib)"><svg class="w-5 h-5 text-blue-600" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-label="選択済み"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"></path></svg></span>
                    </div>
                </div>
            </div>

            <div class="p-4 border-t bg-white rounded-b-xl flex justify-between items-center">
                <span class="text-sm text-gray-600">
                    現在 {{ myLibraries.length }} 件の図書館を選択中
                </span>
                <button 
                    @click="showLibModal = false" 
                    class="px-6 py-2 bg-blue-600 text-white font-bold rounded hover:bg-blue-700"
                >
                    完了
                </button>
            </div>
        </div>
    </div>

    <div v-if="selectedBook" class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4" @click.self="selectedBook = null">
        <div class="bg-white rounded-xl shadow-2xl max-w-lg w-full max-h-[85vh] overflow-y-auto animate-fade-in-up">
            <div class="p-6">
                <div v-if="checkingStock" class="flex flex-col items-center justify-center py-8">
                    <div class="animate-spin rounded-full h-10 w-10 border-b-2 border-emerald-500 mb-2"></div>
                    <p class="text-gray-500">図書館の棚を確認中...</p>
                </div>

                <div v-else-if="availability && availability.length > 0" class="space-y-3">
                    <p class="text-sm text-gray-500 mb-2">あなたの地域の図書館状況:</p>
                    <!-- システム（○○市立図書館）ごとに、館ごとの状態を並べる。館名はカーリルの館のページへのリンク（押すと QR） -->
                    <div v-for="system in availability" :key="system.systemid" class="p-3 bg-gray-50 rounded border border-gray-100" data-testid="availability-system">
                        <div class="flex justify-between items-center gap-2">
                            <a :href="system.url" class="font-medium text-blue-700 underline underline-offset-2">{{ system.name }}</a>
                            <span v-if="system.state === 'none'" class="text-gray-400">蔵書なし</span>
                            <span v-else-if="system.state === 'running'" class="text-yellow-600">確認中...</span>
                            <span v-else-if="system.state === 'error'" class="text-gray-400">確認できませんでした</span>
                        </div>
                        <ul v-if="system.branches.length" class="mt-2 space-y-1">
                            <li v-for="branch in system.branches" :key="branch.libkey" class="flex justify-between items-center pl-3 text-sm">
                                <a :href="branch.url" class="text-blue-700 underline underline-offset-2">{{ branch.libkey }}</a>
                                <span :class="branch.class">{{ branch.status }}</span>
                            </li>
                        </ul>
                        <p v-if="system.reserveUrl && system.state === 'found'" class="mt-2 pl-3 text-sm">
                            <a :href="system.reserveUrl" class="text-blue-700 underline underline-offset-2">予約のページ</a>
                        </p>
                    </div>
                </div>

                    <div v-else-if="stockMessage" class="text-center py-6 text-red-600" role="alert">
                        <p>{{ stockMessage }}</p>
                    </div>
                    <div v-else class="text-center py-6 text-gray-500">
                        <p>この地域の図書館には蔵書情報が見つかりませんでした。</p>
                    </div>
                    <!-- カーリル API の利用条件: 図書館名・貸出状況を出すときはカーリルへのリンクを貼る -->
                    <p v-if="!checkingStock && availability" class="mt-4 text-xs text-gray-500 text-right" data-testid="calil-credit">
                        図書館の蔵書情報:
                        <a :href="calilBookUrl(selectedBook.isbn)" class="text-blue-700 underline underline-offset-2">カーリル</a>
                    </p>
                </div>
            </div>
        </div>
    </div>
    <!-- 大学図書館（CiNii Books）の所蔵 -->
    <div v-if="uniBook" class="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4" @click.self="closeUniversity">
        <div class="bg-white rounded-xl shadow-2xl max-w-2xl w-full max-h-[85vh] flex flex-col animate-fade-in-up">
            <div class="p-4 border-b flex justify-between items-start bg-indigo-50 rounded-t-xl">
                <div>
                    <p class="text-xs text-indigo-600 font-bold">大学図書館の所蔵（CiNii Books）</p>
                    <h3 class="font-bold text-lg leading-tight line-clamp-2">{{ uniBook.title }}</h3>
                </div>
                <button @click="closeUniversity" class="text-gray-400 hover:text-gray-600 ml-4" aria-label="閉じる"><svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path></svg></button>
            </div>

            <div class="flex-1 overflow-y-auto p-4">
                <div v-if="uniLoading" class="flex flex-col items-center justify-center py-8">
                    <div class="animate-spin rounded-full h-10 w-10 border-b-2 border-indigo-500 mb-2"></div>
                    <p class="text-gray-500">大学図書館の所蔵を確認中...</p>
                </div>

                <div v-else-if="uniError" class="text-center py-6 text-gray-500">
                    <p>{{ uniError }}</p>
                </div>

                <div v-else>
                    <div class="flex gap-4 items-start mb-4">
                        <div class="flex-1 text-sm text-gray-600 space-y-1">
                            <p>全国 <span class="font-bold text-indigo-700 text-lg">{{ uniRecord.owner_count ?? '-' }}</span> の大学図書館などが所蔵しています。</p>
                            <p><span class="font-bold">{{ userPref }}</span> の所蔵館: {{ uniHolders.length }} 館</p>
                            <p class="text-xs text-gray-400">利用条件（学外者の利用可否など）は各図書館のWebサイトでご確認ください。</p>
                        </div>
                        <!-- CiNii のページの QR とリンク（リンクを押すと ExternalLinkQr の大きな QR が出る） -->
                        <div v-if="uniRecord.url" class="text-center flex-shrink-0">
                            <QrCode :url="uniRecord.url" :size="96" alt="CiNii Books のページのQRコード" />
                            <a :href="uniRecord.url" class="text-xs text-blue-700 underline underline-offset-2">CiNii Books のページ</a>
                        </div>
                    </div>

                    <div v-if="uniHolders.length === 0" class="text-center py-4 text-gray-500 bg-gray-50 rounded">
                        {{ userPref }}内の大学図書館では所蔵が見つかりませんでした。
                    </div>
                    <div v-else class="space-y-2">
                        <div v-for="lib in uniHolders" :key="lib.fano" class="p-3 bg-gray-50 rounded border border-gray-100">
                            <p class="font-medium text-gray-800">{{ lib.name }}</p>
                            <p v-if="lib.address" class="text-xs text-gray-500">〒{{ lib.postal_code }} {{ lib.address }}</p>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
</template>

<style scoped>
.line-clamp-2 {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  line-clamp: 2; /* Standard property added */
  overflow: hidden;
}
@keyframes fade-in-up {
    from { opacity: 0; transform: translateY(10px); }
    to { opacity: 1; transform: translateY(0); }
}
.animate-fade-in-up {
    animation: fade-in-up 0.3s ease-out;
}
</style>
