<template>
  <!-- 外へのリンクを押したときに、ページを移らずに出す QR コード -->
  <Teleport to="body">
    <Transition name="fade">
      <div
        v-if="url"
        class="fixed inset-0 z-[70] flex items-center justify-center bg-black/80 backdrop-blur-sm p-4"
        @click.self="close"
        data-testid="external-link-qr"
      >
        <div class="bg-white rounded-3xl p-6 max-w-md w-full flex flex-col items-center text-center shadow-2xl">
          <p class="text-lg font-bold text-slate-800 mb-1">スマートフォンで読み取ってください</p>
          <p class="text-xs text-slate-500 mb-4">この端末ではほかのページに移れないため、QR コードで開いてください。</p>
          <img v-if="qrDataUrl" :src="qrDataUrl" alt="リンク先の QR コード" class="w-64 h-64 max-w-[70vw] max-h-[50vh] object-contain" />
          <p v-else class="text-slate-500 py-8">QR コードを作れませんでした。</p>
          <p class="mt-4 text-xs text-slate-600 break-all">{{ url }}</p>
          <button
            type="button"
            class="mt-6 w-full bg-slate-200 hover:bg-slate-300 text-slate-800 font-bold py-3 rounded-full transition-colors"
            @click="close"
          >
            閉じる
          </button>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup>
// 端末の画面は別のページに移ると戻れないため、自分のサーバー以外へのリンク（<a href>）を
// 押したときは移動を止め、その URL の QR コードを出す。リンクの HTML（楽天のクレジットなど）は
// 書き換えず、document の click を capture で受けて動きだけを変える。
import { ref, onMounted, onUnmounted } from 'vue';
import QRCode from 'qrcode';

const url = ref('');
const qrDataUrl = ref('');

/** 押された要素が外へのリンクなら、その URL を返す。そうでなければ null。 */
const externalUrlOf = (event) => {
  const target = event.target;
  const anchor = target && typeof target.closest === 'function' ? target.closest('a[href]') : null;
  if (!anchor) return null;
  let parsed;
  try {
    parsed = new URL(anchor.getAttribute('href'), window.location.href);
  } catch {
    return null;
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
  if (parsed.origin === window.location.origin) return null;  // アプリ内のリンクは今までどおり
  return parsed.href;
};

const onClick = async (event) => {
  const href = externalUrlOf(event);
  if (!href) return;
  event.preventDefault();
  url.value = href;
  qrDataUrl.value = '';
  try {
    qrDataUrl.value = await QRCode.toDataURL(href, { width: 512, margin: 1 });
  } catch (error) {
    console.error('QR Code generation failed:', error);
  }
};

const close = () => {
  url.value = '';
  qrDataUrl.value = '';
};

onMounted(() => document.addEventListener('click', onClick, true));
onUnmounted(() => document.removeEventListener('click', onClick, true));
</script>
