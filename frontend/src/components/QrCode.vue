<template>
  <!-- URL の QR コード。本の詳細、CiNii の書誌、外へのリンクの QR で共通に使う -->
  <img
    v-if="dataUrl"
    :src="dataUrl"
    :alt="alt"
    :width="size"
    :height="size"
    :style="{ width: `${size}px`, height: `${size}px` }"
    class="max-w-full object-contain"
    data-testid="qr-code"
  />
</template>

<script setup>
import { ref, watch } from 'vue';
import QRCode from 'qrcode';

const props = defineProps({
  url: { type: String, required: true },
  size: { type: Number, default: 160 },
  alt: { type: String, default: 'QRコード' },
});

const dataUrl = ref('');
let requestId = 0;

// url か大きさが変わったら作り直す。作れなかったら何も出さない
watch(
  () => [props.url, props.size],
  async ([url, size]) => {
    const id = ++requestId;
    dataUrl.value = '';
    if (!url) return;
    try {
      // 高精細の画面でもぼやけないよう、表示の2倍の大きさで作る
      const made = await QRCode.toDataURL(url, { width: size * 2, margin: 1 });
      if (id === requestId) dataUrl.value = made;
    } catch (error) {
      console.error('QR Code generation failed:', error);
    }
  },
  { immediate: true },
);
</script>
