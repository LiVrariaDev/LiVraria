#!/usr/bin/env bash
# サブ画面の司書の動画（透過付き VP9 の webm）を、背景を焼き込んだ H.264・1280x720・30fps・音声なしの mp4 にする。
#
# 見た目は以前のサブ画面と同じ: 背景（bg.jpg）を画面いっぱいに中央で切り抜き、黒 40% を重ね、その上に司書。
# 透過付きの VP9 は Chromium ではハードウェアで再生できず、ラズパイでは CPU を大きく使うため、
# ラズパイ 4 のハードウェアデコーダーで再生できる H.264 にする。
#
# 使い方（リポジトリのルートで。ffmpeg（ffprobe を含む）が必要）:
#   scripts/encode_videos.sh            # frontend/public/webm/*.webm をすべて変換
#   scripts/encode_videos.sh idle_loop  # 名前を指定して変換
#
# 入力:  frontend/public/webm/<名前>.webm（作り直しの元として残しておく）
# 背景:  frontend/public/bg.jpg（環境変数 BG で変えられる）
# 出力:  frontend/public/video720/<名前>.mp4
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC_DIR="$ROOT/frontend/public/webm"
OUT_DIR="$ROOT/frontend/public/video720"
BG="${BG:-$ROOT/frontend/public/bg.jpg}"
WIDTH=1280
HEIGHT=720
FPS=30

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

# 背景は FPS で繰り返し、司書のフレームも FPS の刻みに並べ直して 1 対 1 で重ねる。
# （背景を既定の 25fps のまま overlay=shortest=1 で重ねると、司書の動きが 25fps に間引かれ、末尾のフレームも落ちた）
FILTER="[0:v]scale=${WIDTH}:${HEIGHT}:force_original_aspect_ratio=increase,crop=${WIDTH}:${HEIGHT},drawbox=c=black@0.4:t=fill[bg];"
FILTER+="[1:v]scale=${WIDTH}:${HEIGHT},format=yuva420p,setpts=N/${FPS}/TB[fg];"
FILTER+="[bg][fg]overlay=eof_action=repeat,format=yuv420p"

for input in "${inputs[@]}"; do
  if [ ! -f "$input" ]; then
    echo "見つかりません: $input" >&2
    exit 1
  fi
  name="$(basename "$input" .webm)"
  output="$OUT_DIR/$name.mp4"
  # 元と同じフレーム数だけ書き出す（長さとループのつなぎ目を変えない）
  frames="$(ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of csv=p=0 "$input")"
  echo "変換: $name（${frames} フレーム）"
  # 透過を読むため、入力の webm には libvpx-vp9 のデコーダーを指定する（ffmpeg 内蔵の vp9 は透過を捨てる）
  ffmpeg -hide_banner -loglevel error -y \
    -loop 1 -framerate "$FPS" -i "$BG" \
    -c:v libvpx-vp9 -i "$input" \
    -filter_complex "$FILTER" \
    -frames:v "$frames" \
    -an -c:v libx264 -profile:v high -level 4.0 -preset slow -crf 23 -movflags +faststart \
    "$output"
done

echo "完了: $OUT_DIR"
