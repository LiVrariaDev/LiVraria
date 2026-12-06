# 画像の元データ

ビルドに含まれない、作り直し用の元データを置く。

- `bg_original.jpg`: 背景の元の写真（4000×5600）。`frontend/public/bg.jpg` は、これを 16:9 に中央で切り抜いて 1920×1080・品質 85 にしたもの（画面ではどれも中央で切り抜いて表示しているため、見える範囲は同じ）

```bash
convert assets-src/bg_original.jpg -gravity center -crop 4000x2250+0+0 +repage \
  -resize 1920x1080 -quality 85 -strip -interlace JPEG frontend/public/bg.jpg
```

サブ画面の動画（`scripts/encode_videos.sh`）は、`bg.jpg` ではなく `bg_original.jpg` から背景を切り抜いて作る。写真を変えたら、動画も作り直す（[frontend/README.md](../frontend/README.md)）。
