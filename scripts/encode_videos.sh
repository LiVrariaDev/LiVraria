#!/usr/bin/env bash
# サブ画面の司書の動画（透過付き VP9 の webm）を、背景を焼き込んだ H.264・音声なしの mp4 にする。
#
# 見た目は以前のサブ画面と同じ: 背景を画面いっぱいに中央で切り抜き、黒 40% を重ね、その上に司書。
# 透過付きの VP9 は Chromium ではハードウェアで再生できず、ラズパイでは CPU を大きく使うため、透過のない H.264 にする。
#
# 使い方（リポジトリのルートで。ffmpeg（ffprobe と libvpx を含む）が必要）:
#   scripts/encode_videos.sh                         # frontend/public/webm/*.webm をすべて変換
#   scripts/encode_videos.sh idle_loop               # 名前を指定して変換
#   FPS=15 scripts/encode_videos.sh idle_loop        # その動画だけフレームレートを変える
#   SIZE=1600x900 CRF=20 scripts/encode_videos.sh    # 解像度と圧縮の強さを変える
#
# 環境変数（省略すると既定値）:
#   SIZE  出力の解像度 <幅>x<高さ>（既定 1920x1080）。偶数にする
#   CRF   x264 の画質（既定 18。小さいほど高画質でファイルが大きい）
#   FPS   出力のフレームレート（既定 30。元の動画は 30fps。下げても動画の長さは変わらない）。
#         H.264 の level 4.1 に収めるため、1920x1080 なら 30 以下にする
#   BG    背景の画像（既定 assets-src/bg_original.jpg。縮めた frontend/public/bg.jpg ではなく、元の写真から切り抜いて画質を保つ）
#
# 入力:  frontend/public/webm/<名前>.webm（作り直しの元として残しておく）
# 出力:  frontend/public/video/<名前>.mp4
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC_DIR="$ROOT/frontend/public/webm"
OUT_DIR="$ROOT/frontend/public/video"
BG="${BG:-$ROOT/assets-src/bg_original.jpg}"
SIZE="${SIZE:-1920x1080}"
CRF="${CRF:-18}"
FPS="${FPS:-30}"

if ! [[ "$SIZE" =~ ^([0-9]+)x([0-9]+)$ ]]; then
  echo "SIZE は <幅>x<高さ> で指定してください（例: 1920x1080）: $SIZE" >&2
  exit 1
fi
WIDTH="${BASH_REMATCH[1]}"
HEIGHT="${BASH_REMATCH[2]}"
if (( WIDTH % 2 || HEIGHT % 2 )); then
  echo "SIZE の幅と高さは偶数にしてください（yuv420p のため）: $SIZE" >&2
  exit 1
fi
if ! [[ "$CRF" =~ ^[0-9]+$ ]] || (( CRF > 51 )); then
  echo "CRF は 0〜51 の整数で指定してください: $CRF" >&2
  exit 1
fi
if ! [[ "$FPS" =~ ^[0-9]+$ ]] || (( FPS < 1 )); then
  echo "FPS は 1 以上の整数で指定してください: $FPS" >&2
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  echo "ffmpeg と ffprobe が見つかりません。インストールしてください（例: sudo apt install ffmpeg）" >&2
  exit 1
fi
if [ ! -f "$BG" ]; then
  echo "背景の画像がありません: $BG" >&2
  exit 1
fi

mkdir -p "$OUT_DIR"

if [ "$#" -gt 0 ]; then
  inputs=()
  for name in "$@"; do inputs+=("$SRC_DIR/${name%.webm}.webm"); done
else
  inputs=("$SRC_DIR"/*.webm)
fi

echo "設定: ${WIDTH}x${HEIGHT}・CRF ${CRF}・${FPS}fps（背景: $BG）"

for input in "${inputs[@]}"; do
  if [ ! -f "$input" ]; then
    echo "見つかりません: $input" >&2
    exit 1
  fi
  name="$(basename "$input" .webm)"
  output="$OUT_DIR/$name.mp4"

  # 元のフレーム数とフレームレート（例: 30/1）
  frames="$(ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of csv=p=0 "$input")"
  src_fps="$(ffprobe -v error -select_streams v:0 -show_entries stream=r_frame_rate -of csv=p=0 "$input")"
  # 書き出すフレーム数: 元と同じ長さになるように FPS に合わせる（元と同じ FPS なら元と同じ数）
  out_frames="$(awk -v n="$frames" -v r="$src_fps" -v f="$FPS" 'BEGIN { split(r, a, "/"); printf "%d", n * f * a[2] / a[1] + 0.5 }')"
  echo "変換: $name（元 ${frames} フレーム・${src_fps}fps → ${out_frames} フレーム）"

  # 背景と司書は元のフレームレートの刻みで 1 対 1 に重ね、最後に FPS に変える。
  # （背景を既定の 25fps のまま重ねると、司書の動きが 25fps に間引かれ、末尾のフレームも落ちた）
  # 重ねるのは RGB で行い、最後に BT.709（テレビの範囲）の YUV にする。ラズパイのハードウェアの H.264 デコーダーは
  # 色の情報がない動画を受け付けないため、出力には色の情報（bt709）を書き込む。
  filter="[0:v]scale=${WIDTH}:${HEIGHT}:force_original_aspect_ratio=increase:flags=lanczos,crop=${WIDTH}:${HEIGHT},format=rgb24,drawbox=c=black@0.4:t=fill[bg];"
  filter+="[1:v]scale=${WIDTH}:${HEIGHT}:flags=lanczos,format=rgba,setpts=N/(${src_fps})/TB[fg];"
  filter+="[bg][fg]overlay=eof_action=repeat:format=rgb,fps=${FPS},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"

  # 透過を読むため、入力の webm には libvpx-vp9 のデコーダーを指定する（ffmpeg 内蔵の vp9 は透過を捨てる）
  ffmpeg -hide_banner -loglevel error -y \
    -loop 1 -framerate "$src_fps" -i "$BG" \
    -c:v libvpx-vp9 -i "$input" \
    -filter_complex "$filter" \
    -frames:v "$out_frames" \
    -an -c:v libx264 -profile:v high -level 4.1 -preset slow -crf "$CRF" \
    -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv \
    -movflags +faststart \
    "$output"
done

echo "完了: $OUT_DIR"
