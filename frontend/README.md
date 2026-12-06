# フロントエンド

Vue 3 と Vite による Web クライアントです。Firebase Authentication を使用し、バックエンド API は画面と同じ場所（相対パス）に問い合わせ、Vite の `proxy` が `http://localhost:8000` へ転送します。

## セットアップと起動

リポジトリルートから実行します。

```bash
pnpm run install:front
pnpm run dev:front
```

または `frontend/` で直接実行できます。

```bash
pnpm install
pnpm run dev
```

Vite の開発サーバーは外部アクセスを許可する設定（`vite --host`）です。通常の開発 URL は `http://localhost:5173` です。

## 設定

Vite はリポジトリルートを環境変数の読込先に設定しています。Firebase Authentication を利用するには、ルート `.env` に `VITE_FIREBASE_*` の値を設定します。

`VITE_API_BASE_URL` は通常は書きません。未設定のとき、画面は API を相対パスで呼び、Vite（開発用のサーバーと `vite preview`）の `proxy` がバックエンドへ転送します。画面とバックエンドを別の場所から配るときだけ、バックエンドの URL を書き、バックエンド側の `ALLOWED_ORIGINS` も合わせてください。

詳細は [設定](../docs/configuration.md) と [開発ガイド](../docs/development.md) を参照してください。

## サブ画面の動画

サブ画面（`/?view=secondary`）の司書の動画は `public/video/*.mp4`（H.264 High・1920×1080・30fps・CRF 18・音声なし・色の情報は BT.709。背景の写真と黒 40% の重ねを焼き込んである）を使う。元は `public/webm/*.webm`（透過付きの VP9）で、透過付きの VP9 はラズパイではハードウェアで再生できず CPU を大きく使うため変換している。背景は、縮めた `bg.jpg` ではなく元の写真 `assets-src/bg_original.jpg` から切り抜いて画質を保つ。

webm や背景の写真を変えたら、リポジトリのルートで作り直す。ffmpeg（ffprobe と libvpx を含む）が必要。

```bash
scripts/encode_videos.sh                       # すべて
scripts/encode_videos.sh idle_loop             # 名前を指定
FPS=15 scripts/encode_videos.sh idle_loop      # その動画だけフレームレートを変える（長さは変わらない）
SIZE=1600x900 CRF=20 scripts/encode_videos.sh  # 解像度と画質を変える
```

環境変数 `SIZE`（既定 `1920x1080`）、`CRF`（既定 `18`。小さいほど高画質）、`FPS`（既定 `30`）、`BG`（背景の画像）で変えられる。

## ビルド

```bash
pnpm run build
```

生成物は `frontend/dist/` です。本番での配信方針は [デプロイ方針](../docs/deployment.md) を参照してください。
