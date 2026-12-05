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

サブ画面（`/?view=secondary`）の司書の動画は `public/video720/*.mp4`（H.264・1280×720・30fps・音声なし。背景の `bg.jpg` と黒 40% の重ねを焼き込んである）を使う。元は `public/webm/*.webm`（透過付きの VP9）で、透過付きの VP9 はラズパイではハードウェアで再生できず CPU を大きく使うため変換している。

webm や `bg.jpg` を変えたら、リポジトリのルートで作り直す。ffmpeg（ffprobe を含む）が必要。

```bash
scripts/encode_videos.sh            # すべて
scripts/encode_videos.sh idle_loop  # 名前を指定
```

## ビルド

```bash
pnpm run build
```

生成物は `frontend/dist/` です。本番での配信方針は [デプロイ方針](../docs/deployment.md) を参照してください。
