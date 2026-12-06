// 見えていない <video> を止め、読み込んだ動画を手放す。
// pause だけではデコーダーとバッファが残るため、src を外して load() し、空の状態に戻す。
// （src="" にすると「対応していない形式」のエラーになるので、属性ごと外す）
export function releaseVideo(video) {
  if (!video) return;
  video.pause();
  video.removeAttribute('src');
  video.load();
}
